// The obstetric history of one pregnancy, as on page 4 of its MCH Record Book: the pregnancies before it. It is told by
// the mother, so nothing about them needs to be in the system already.

import { useState } from "react";
import { api, fieldsOf } from "../api.js";
import { useApp, useLoad } from "../context.js";
import { LOSS, textOf } from "../fields.js";
import { ControlField } from "./Control.jsx";
import { CancelButton, Form, refuseHalfTyped } from "./Form.jsx";
import { openPreviousPregnancy } from "./PreviousPregnancyForm.jsx";
import { Card } from "./records.jsx";

const TOTALS = [["births", "births"], ["spontaneous_abortions", "spontaneous abortions"], ["induced_abortions", "induced abortions"]];
const HEADS = ["No.", "Date", "Place of birth", "Problems during pregnancy", "Weeks", "Mode of delivery", "Outcome", "Labour / postpartum complications", "Sex", "Birth weight (kg)", "Child's present health"];

export default function ObstetricHistory({ pregnancy }) {
  const app = useApp();
  const { history, fields } = useLoad("history", async () => ({
    history: await api("GET", `pregnancies/${pregnancy.id}/history`),
    fields: { pregnancy: await fieldsOf("pregnancies"), delivery: await fieldsOf("deliveries"), baby: await fieldsOf("babies") },
  }));
  const may = fields.pregnancy && fields.delivery && fields.baby;
  const { totals, recorded, not_recorded: unknown, previous_pregnancies: previous } = history;
  const counted = TOTALS.some(([name]) => pregnancy[name] === null);
  const over = TOTALS.filter(([name]) => recorded[name] > totals[name]).map(([name, text]) => `${recorded[name]} ${text}`);
  const ended = previous.filter((past) => past.delivery);

  const buttons = may && (
    <div className="row">
      <button type="button" className="plain" onClick={() => app.openDialog("Obstetric history totals", <TotalsForm pregnancy={pregnancy} totals={totals} fields={fields.pregnancy} />)}>Edit totals</button>
      {previous.length > 0 && <button type="button" onClick={() => app.openDialog("Import previous pregnancies", <ImportList pregnancy={pregnancy} history={history} />)}>Import previous pregnancies</button>}
      <button type="button" className="plain" onClick={() => app.attempt(() => openPreviousPregnancy(app, pregnancy, history))}>Add previous pregnancy</button>
    </div>
  );
  return (
    <Card id="history" title="Obstetric history" buttons={buttons}>
      <p className="soft">{`What came before pregnancy ${pregnancy.pregnancy_no}.`}</p>
      <p>{`Pregnancies, with this one: ${totals.pregnancies}. Births: ${totals.births}. Abortions: ${totals.spontaneous_abortions} spontaneous, ${totals.induced_abortions} induced.`}</p>
      {over.length > 0 && <p className="error">{`The pregnancies below include ${over.join(" and ")}, more than the totals say. Correct the totals.`}</p>}
      {unknown.length > 0 && <p className="soft">{`No details yet for pregnancy ${unknown.join(", ")}.${counted ? " Births and abortions may be too low. Ask her and use Edit totals." : ""}`}</p>}
      {ended.length ? (
        <div className="scroll">
          <table>
            <thead><tr>{HEADS.map((text) => <th key={text}>{text}</th>)}</tr></thead>
            <tbody>
              {ended.flatMap((past) => (past.delivery.babies.length ? past.delivery.babies : [{}]).map((baby, i) => (
                <HistoryRow key={`${past.id}-${i}`} past={past} baby={baby} fields={fields} />
              )))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="soft">{previous.length ? "The system has an earlier pregnancy without its outcome. Import it to complete it." : "No earlier pregnancies recorded. Add any earlier birth, miscarriage or abortion here, also when it happened elsewhere."}</p>
      )}
    </Card>
  );
}

function HistoryRow({ past, baby, fields }) {
  const { delivery } = past;
  const ofBaby = (name) => textOf(name, baby[name], fields.baby?.[name]);
  return (
    <tr>
      <td><a href={`#/pregnancies/${past.id}`}>{past.pregnancy_no}</a></td>
      <td>{ofBaby("outcome_date")}</td>
      <td>{textOf("place_type", delivery.place, fields.delivery?.place_type)}</td>
      <td>{textOf("pregnancy_problems", past.pregnancy_problems)}</td>
      <td>{textOf("gestation_weeks", delivery.gestation_weeks)}</td>
      <td>{ofBaby("delivery_mode")}</td>
      <td>{ofBaby("outcome")}</td>
      <td>{textOf("complications", delivery.complications)}</td>
      <td>{ofBaby("sex")}</td>
      <td>{ofBaby("birth_weight_kg")}</td>
      <td>{ofBaby("present_health")}</td>
    </tr>
  );
}

/** The totals at the top of the book's page, stored on this pregnancy as the mother tells them. */
function TotalsForm({ pregnancy, totals, fields }) {
  const app = useApp();
  const [values, setValues] = useState(() => ({ pregnancy_no: String(totals.pregnancies), ...Object.fromEntries(TOTALS.map(([name]) => [name, String(totals[name])])) }));
  const send = async (form) => {
    refuseHalfTyped(form);
    const body = Object.fromEntries(Object.entries(values).map(([name, value]) => [name, value === "" ? null : Number(value)]));
    await api("PATCH", `pregnancies/${pregnancy.id}`, { body });
    app.closeDialog();
    app.notify("Saved");
    app.refresh();
  };
  const box = (name, label, help) => (
    <ControlField key={name} name={name} label={label} help={help} field={fields[name]} value={values[name]} onChange={(value) => setValues((old) => ({ ...old, [name]: value }))} />
  );
  return (
    <Form button="Save" send={send} cancel>
      <p>Fill these in as she tells you, also when she does not know the details. A box that you leave empty is counted from the pregnancies in the system.</p>
      <div className="fields">
        {box("pregnancy_no", "Number of pregnancies *", "With this one, and with miscarriages and abortions")}
        {TOTALS.map(([name]) => box(name, fields[name].label, fields[name].help_text))}
      </div>
    </Form>
  );
}

/** What the book asks about an earlier pregnancy and the system does not have. */
function missingFrom({ delivery }) {
  if (!delivery?.babies.length) return ["how it ended"];
  const missing = [];
  if (!delivery.place) missing.push("place of birth");
  if (delivery.gestation_weeks === null) missing.push("weeks of pregnancy");
  const asked = { outcome_date: "date", delivery_mode: "mode of delivery", sex: "sex", birth_weight_kg: "birth weight", present_health: "child's present health" };
  for (const [name, text] of Object.entries(asked)) {
    const about = delivery.babies.filter((b) => name === "outcome_date" || !LOSS.includes(b.outcome));
    if (about.some((b) => b[name] === null)) missing.push(text);
  }
  return missing;
}

/** Every earlier pregnancy, with what is missing and a button to complete it. */
function ImportList({ pregnancy, history }) {
  const app = useApp();
  const open = (past) => openPreviousPregnancy(app, pregnancy, history, past).catch((error) => {
    app.closeDialog();
    app.notify(error.message, true);
  });
  const known = new Map(history.previous_pregnancies.map((p) => [p.pregnancy_no, p]));
  const rows = Array.from({ length: pregnancy.pregnancy_no - 1 }, (_, i) => i + 1).map((number) => {
    const past = known.get(number);
    const missing = past ? missingFrom(past) : [];
    if (!past) return { number, past, text: "Not in the system.", button: "Add" };
    if (missing.length) return { number, past, text: `Missing: ${missing.join(", ")}.`, button: "Import and complete" };
    return { number, past, text: "Complete, and in the history.", button: "Review" };
  });
  return (
    <>
      <p>What the system knows is filled in for you. Ask the mother for the rest.</p>
      <table>
        <tbody>
          {rows.map(({ number, past, text, button }) => (
            <tr key={number}>
              <td>{`Pregnancy ${number}`}</td>
              <td>{text}</td>
              <td className="actions"><button type="button" className={button === "Review" ? "plain" : ""} onClick={() => open(past)}>{button}</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="row"><CancelButton /></div>
    </>
  );
}
