import { useState } from "react";
import { all, api, fieldsOf } from "../api.js";
import { useApp } from "../context.js";
import { LOSS } from "../fields.js";
import { ControlField } from "./Control.jsx";
import { Form, refuseHalfTyped } from "./Form.jsx";

/** Open the form for one earlier pregnancy: a new one, or `past` to complete one that is in the system. */
export async function openPreviousPregnancy(app, pregnancy, history, past = null) {
  const fields = { pregnancy: await fieldsOf("pregnancies"), delivery: await fieldsOf("deliveries"), baby: await fieldsOf("babies") };
  const known = past ? await facts(past) : [];
  app.openDialog(past ? `Import pregnancy ${past.pregnancy_no}` : "Add previous pregnancy", <PreviousPregnancyForm {...{ pregnancy, history, past, fields, known }} />);
}

/** What the record of an earlier pregnancy says, to help fill in its problems and complications. */
async function facts(past) {
  if (!past.is_registered) return [];
  const params = { registration: past.id };
  const registration = await api("GET", `registrations/${past.id}`);
  const visits = await all("visits", params);
  const results = await all("lab-results", params);
  const tests = await all("lab-tests");
  const notes = await all("progress-notes", { visit__registration: past.id });
  const found = [];
  if (registration.edd) found.push(`Due date: ${registration.edd}`);
  const last = [...visits].sort((a, b) => b.visit_date.localeCompare(a.visit_date))[0];
  if (last) found.push(`Last visit: ${last.visit_date}${last.gestation_weeks === null ? "" : `, at ${last.gestation_weeks} weeks`}`);
  for (const v of visits.filter((v) => v.bp_systolic >= 140 || v.bp_diastolic >= 90)) found.push(`High blood pressure on ${v.visit_date}: ${v.bp_systolic}/${v.bp_diastolic}`);
  for (const r of results.filter((r) => r.is_abnormal)) {
    const test = tests.find((t) => t.id === r.test);
    const value = r.numeric_value ?? test?.options.find((o) => o.id === r.option)?.option_code.replaceAll("_", " ");
    found.push(`${test?.name} on ${r.sampled_on}: ${value}${test?.unit ? ` ${test.unit}` : ""}`);
  }
  for (const v of visits.filter((v) => v.complaints_remarks)) found.push(`Complaints or remarks on ${v.visit_date}: ${v.complaints_remarks}`);
  for (const n of notes) found.push(`Note on ${visits.find((v) => v.id === n.visit)?.visit_date}: ${n.note}`);
  if (past.delivery?.blood_loss_ml) found.push(`Blood loss at delivery: ${past.delivery.blood_loss_ml} ml`);
  return found;
}

const BABY = [["outcome", "Outcome *"], ["delivery_mode", "Mode of delivery"], ["sex", "Sex"], ["birth_weight_kg", "Birth weight (kg)"], ["present_health", "Child's present health"]];
const OF_A_CHILD = ["sex", "birth_weight_kg", "present_health"];
const MAX_BABIES = 10;

/** What the boxes hold at first: text, "" when nothing is known. */
const textsOf = (names, record) => Object.fromEntries(names.map((name) => [name, String(record?.[name] ?? "")]));

// Which boxes do not apply to what is filled in
const hiddenInDelivery = (delivery) => (name) => name === "place_other" && "place_type" in delivery && delivery.place_type !== "other";
const hiddenInBaby = (baby) => (name) => OF_A_CHILD.includes(name) && LOSS.includes(baby.outcome);
const never = () => false;

/** What is filled in, for a new record. */
const filled = (values, hidden = never) => Object.fromEntries(Object.entries(values).filter(([name, value]) => !hidden(name) && value !== ""));

/** What is different from the start, for a record that is completed. A box emptied is sent as null. */
function changed(values, first, hidden = never) {
  const found = {};
  for (const [name, typed] of Object.entries(values)) {
    const value = name === "place_other" && hidden(name) ? "" : typed;
    if (value !== first[name] && (!hidden(name) || value === "")) found[name] = value || null;
  }
  return found;
}

function PreviousPregnancyForm({ pregnancy, history, past, fields, known }) {
  const app = useApp();
  const stored = past?.delivery?.babies || [];
  // What is filled in at first is remembered, so that completing a pregnancy only sends what was changed
  const [first] = useState(() => {
    // The first number that is free. When there is none, she had one more than she said and this pregnancy moves up.
    const taken = new Set(history.previous_pregnancies.map((p) => p.pregnancy_no));
    let number = 1;
    while (taken.has(number)) number++;
    // A listed facility already says what kind of place it is
    const place = past?.delivery?.facility ? [] : ["place_type", "place_other"];
    return {
      top: past ? textsOf(["pregnancy_problems"], past) : { pregnancy_no: String(number), pregnancy_problems: "" },
      date: String(stored[0]?.outcome_date ?? ""),
      delivery: textsOf([...place, "reported_gestation_weeks", "complications"], past?.delivery),
      babies: (stored.length ? stored : [null]).map((baby) => textsOf(BABY.map(([name]) => name), baby)),
    };
  });
  const [top, setTop] = useState(first.top);
  const [date, setDate] = useState(first.date);
  const [delivery, setDelivery] = useState(first.delivery);
  const [babies, setBabies] = useState(first.babies);

  const send = async (form) => {
    refuseHalfTyped(form);
    const placed = hiddenInDelivery(delivery);
    const newBaby = (baby) => ({ ...filled(baby, hiddenInBaby(baby)), ...(date ? { outcome_date: date } : {}) });
    const storedBaby = (baby, i) => ({
      ...changed(baby, first.babies[i], hiddenInBaby(baby)),
      ...(baby.outcome ? { outcome: baby.outcome } : {}),
      ...(date === first.date ? {} : { outcome_date: date || null }),
    });
    const body = past
      ? {
          pregnancy: past.id, ...changed(top, first.top), delivery: changed(delivery, first.delivery, placed),
          babies: babies.map((baby, i) => (i < stored.length ? storedBaby(baby, i) : newBaby(baby))),
        }
      : { ...filled(top), delivery: filled(delivery, placed), babies: babies.map(newBaby) };
    try {
      await api("POST", `pregnancies/${pregnancy.id}/history`, { body });
    } catch (error) {
      throw { message: error.message, data: byField(error.data) };
    }
    app.closeDialog();
    app.notify(past ? "Imported" : "Saved");
    app.refresh();
  };

  /** A box for one value of `values`, or nothing when this form does not ask for it. */
  const box = (values, setValues, field, name, label, help) => name in values && (
    <ControlField
      name={name} label={label} help={help} field={field[name]} hidden={values === delivery && hiddenInDelivery(delivery)(name)}
      value={values[name]} onChange={(value) => setValues((old) => ({ ...old, [name]: value }))}
    />
  );
  const ofTop = (...about) => box(top, setTop, fields.pregnancy, ...about);
  const ofDelivery = (...about) => box(delivery, setDelivery, fields.delivery, ...about);

  return (
    <Form button="Save" send={send} cancel>
      {known.length > 0 && (
        <details open>
          <summary>{`From her record of pregnancy ${past.pregnancy_no}`}</summary>
          <ul>{known.map((text, i) => <li key={i}>{text}</li>)}</ul>
        </details>
      )}
      <div className="fields">
        {ofTop("pregnancy_no", "Which pregnancy was it? *", `1 for her first, 2 for her second. If you give ${pregnancy.pregnancy_no}, this pregnancy becomes number ${pregnancy.pregnancy_no + 1}.`)}
        <ControlField name="outcome_date" label="Date of delivery or loss" help="Leave empty when she does not know it." field={fields.baby.outcome_date} value={date} onChange={setDate} />
        {ofDelivery("place_type", "Place of birth")}
        {ofDelivery("place_other", "Which other place?")}
        {ofDelivery("reported_gestation_weeks", "Weeks of pregnancy at birth or loss", past?.is_registered && "Worked out from the due date when the date of birth is filled in.")}
        {ofTop("pregnancy_problems", "Problems during pregnancy", "For example PIH or APH")}
        {ofDelivery("complications", "Labour or postpartum complications", "For example prolonged labour or PPH")}
      </div>
      {babies.map((baby, i) => (
        <BabyFields
          key={i} index={i} baby={baby} fields={fields.baby}
          onChange={(name, value) => setBabies((old) => old.map((b, at) => (at === i ? { ...b, [name]: value } : b)))}
          // Only the last baby can be removed, so that the others keep their numbers
          onRemove={i > 0 && i >= stored.length && i === babies.length - 1 && (() => setBabies((old) => old.slice(0, -1)))}
        />
      ))}
      <p>
        <button type="button" className="plain" hidden={babies.length >= MAX_BABIES} onClick={() => setBabies((old) => [...old, textsOf(BABY.map(([name]) => name), null)])}>
          Add another baby (twins or more)
        </button>
      </p>
    </Form>
  );
}

function BabyFields({ index, baby, fields, onChange, onRemove }) {
  return (
    <div className="baby">
      <div className="head">
        <h3>{index ? `Baby ${index + 1}` : "Baby or outcome"}</h3>
        {onRemove && <button type="button" className="plain" onClick={onRemove}>Remove</button>}
      </div>
      <div className="fields">
        {BABY.map(([name, label]) => (
          <ControlField
            key={name} id={`${name}-${index}`} name={name} label={label} field={fields[name]} hidden={hiddenInBaby(baby)(name)}
            value={baby[name]} onChange={(value) => onChange(name, value)}
          />
        ))}
      </div>
    </div>
  );
}

/** The backend files errors under delivery and babies. Give each the name of its box in the form. */
function byField(data) {
  if (!data || typeof data !== "object" || Array.isArray(data)) return data;
  const { delivery, babies, ...errors } = data;
  if (delivery) Object.assign(errors, delivery);
  // Per baby, under its place in the list: { 1: { outcome: [...] } }
  for (const [i, baby] of Object.entries(babies || {})) {
    if (!/^\d+$/.test(i) || typeof baby !== "object") {
      errors.babies = babies; // about the list as a whole
      break;
    }
    for (const [name, text] of Object.entries(baby)) {
      errors[name === "outcome_date" ? name : name === "non_field_errors" ? `Baby ${Number(i) + 1}` : `${name}-${i}`] = text;
    }
  }
  return errors;
}
