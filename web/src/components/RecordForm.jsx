import { useEffect, useRef, useState } from "react";
import { all, api, fieldsOf, login } from "../api.js";
import { useApp } from "../context.js";
import { fromInput, linkChoices, toInput } from "../fields.js";
import { ControlField } from "./Control.jsx";
import { Field, Form, refuseHalfTyped } from "./Form.jsx";

/**
 * Open the form to add or edit a record. `fixed` holds the links that the page already knows, such as the mother.
 * `start` fills in a new record's boxes, to be checked before saving, and `note` says where that came from.
 */
export async function openRecordForm(app, { title, path, fixed = {}, start = {}, ...options }) {
  const fields = Object.entries(await fieldsOf(path)).filter(([name, f]) => !f.read_only && !(name in fixed));
  const names = fields.map(([name]) => name);
  const links = await linkChoices(names);
  const tests = names.includes("test") && names.includes("option") ? await all("lab-tests") : null;
  // Care that is recorded for the own facility is what keeps her record open to it
  if (["visits", "registrations"].includes(path) && login?.facility) start = { ...start, facility: login.facility };
  const hints = path === "visits" && fixed.registration ? await malariaHints(fixed.registration) : {};
  app.openDialog(title, <RecordForm {...{ path, fixed, start, fields, links, tests, hints }} {...options} />);
}

/** What to know before giving SP, shown at its box. */
async function malariaHints(registration) {
  const { malaria } = await api("GET", `registrations/${registration}/summary`);
  const g6pd = malaria.g6pd ? `G6PD: ${malaria.g6pd.replaceAll("_", " ")}` : "G6PD not tested";
  return { ipt_sp_given: `${g6pd}.${malaria.on_co_trimoxazole ? " She takes co-trimoxazole." : ""}` };
}

const TYPED_CONTACT = ["emergency_contact_name", "emergency_contact_phone"];

function RecordForm({ path, id, record, fixed, start, note, saved, fields, links, tests, hints }) {
  const app = useApp();
  const [before] = useState(() => Object.fromEntries(fields.map(([name, field]) => [name, toInput(record ? record[name] : start[name], field)])));
  const [values, setValues] = useState(before);
  const [cautions, setCautions] = useState([]); // what the backend finds unusual. It saves the record only with a reason
  const [reason, setReason] = useState("");

  // The backend refuses a typed contact next to the spouse. What was typed is kept, in case the choice is changed back.
  const contactIsSpouse = values.emergency_contact_is_spouse === "true";
  const isHidden = (name) => contactIsSpouse && TYPED_CONTACT.includes(name);
  const valueOf = (name) => (isHidden(name) ? "" : values[name]);

  const change = (name, value) =>
    setValues((old) => ({ ...old, [name]: value, ...(tests && name === "test" ? { option: "" } : {}) }));

  // The possible results depend on the test
  const choicesOf = (name) =>
    tests && name === "option"
      ? (tests.find((t) => String(t.id) === values.test)?.options || []).map((o) => [o.id, o.option_code])
      : name === "option" ? [] : links[name];

  const send = async (form) => {
    refuseHalfTyped(form);
    const body = record ? {} : { ...fixed };
    for (const [name, field] of fields) {
      const text = valueOf(name);
      if (record ? text !== before[name] : text !== "") body[name] = fromInput(text, field);
    }
    if (cautions.length) Object.assign(body, { confirmed_cautions: cautions, caution_reason: reason });
    let reply;
    try {
      reply = await api(record ? "PATCH" : "POST", record ? `${path}/${encodeURIComponent(id)}` : path, { body });
    } catch (error) {
      const found = error.data?.cautions;
      setCautions(found || []);
      if (!found) throw error;
      const same = found.every((text) => cautions.includes(text));
      throw { data: same ? { caution_reason: "Write a reason." } : { detail: "Not saved yet. Please check this first." } };
    }
    app.closeDialog();
    app.notify("Saved");
    if (saved) saved(reply);
    else app.refresh();
  };

  return (
    <Form button={cautions.length ? "Save anyway" : "Save"} send={send} cancel>
      {cautions.length > 0 && <Cautions {...{ cautions, reason, setReason }} />}
      {note && <p className="soft">{note}</p>}
      <div className="fields">
        {fields.map(([name, field]) => (
          <ControlField
            key={name} name={name} field={field} label={field.label + (field.required ? " *" : "")} help={hints[name] ?? field.help_text}
            choices={choicesOf(name)} value={valueOf(name)} onChange={(value) => change(name, value)} hidden={isHidden(name)}
            after={name === "emergency_contact_is_spouse" && (
              <div className="spouse-contact" role="status" hidden={!contactIsSpouse}>{contactIsSpouse && spouseText(record)}</div>
            )}
          />
        ))}
      </div>
    </Form>
  );
}

function Cautions({ cautions, reason, setReason }) {
  const box = useRef(null);
  useEffect(() => box.current.focus(), [cautions]);
  return (
    <div className="cautions">
      <ul>{cautions.map((text) => <li key={text}>{text}</li>)}</ul>
      <Field name="caution_reason" label="If this is right, why? *" help="Correct the record below, or write a reason and save anyway. The reason is kept.">
        <textarea id="field-caution_reason" ref={box} rows={2} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
    </div>
  );
}

/** Who the emergency contact is, in words, when it is the spouse. */
export function spouseText(mother) {
  const spouse = mother?.spouses?.find((s) => s.is_current);
  if (!spouse) return "The spouse, but no current spouse is recorded yet. Add one under Spouses on the mother's page.";
  return `${spouse.full_name} (spouse), ${spouse.telephone || "no phone number recorded"}`;
}
