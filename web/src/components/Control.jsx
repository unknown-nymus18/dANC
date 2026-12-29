import { useRef } from "react";
import { count, DURATIONS } from "../fields.js";
import { boxId, Field } from "./Form.jsx";

const TYPES = { date: "date", datetime: "datetime-local", time: "time", integer: "number", decimal: "number" };

/**
 * The box that fits a field as the backend describes it. Its value is always text, "" when empty.
 * choices: [value, text] pairs, for a field that links to another record. name: when the box's id differs from it.
 */
export function Control({ id, name, field, choices, value, onChange }) {
  const props = { id, name, value, onChange: (event) => onChange(event.target.value) };
  const options = choices || field.choices?.map((c) => [c.value, c.display_name]) || (field.type === "boolean" && [["true", "Yes"], ["false", "No"]]);
  if (options) {
    return (
      <select {...props}>
        <option value="">–</option>
        {options.map(([option, text]) => <option key={option} value={option}>{text}</option>)}
      </select>
    );
  }
  const type = TYPES[field.type];
  if (type) return <input {...props} type={type} step={type === "number" ? "any" : undefined} />;
  return field.max_length ? <input {...props} maxLength={field.max_length} /> : <textarea {...props} rows={2} />;
}

/** A field with its label, box, help and error. */
export function ControlField({ id, name, label, field, help, hidden, after, ...control }) {
  const key = id || name;
  const Box = DURATIONS.includes(name) ? YearsAndMonths : Control;
  return (
    <Field name={key} label={label} labelFor={Box === YearsAndMonths ? `${boxId(key)}-years` : undefined} help={help} hidden={hidden} after={after}>
      <Box id={boxId(key)} name={name} field={field} {...control} />
    </Field>
  );
}

/** Asks for years and months in place of a total in months. The value stays the total. */
function YearsAndMonths({ id, name, value, onChange }) {
  const years = useRef(null);
  const months = useRef(null);
  const known = /^\d+$/.test(value);

  const update = () => {
    const boxes = [years.current, months.current];
    // Anything but whole numbers is passed on as text, so that the backend refuses it at this field
    if (boxes.some((box) => box.validity.badInput || !/^\d*$/.test(box.value))) onChange("not a whole number");
    else onChange(boxes.every((box) => box.value === "") ? "" : String(Number(boxes[0].value) * 12 + Number(boxes[1].value)));
  };
  const box = (unit, ref, first) => (
    <label><input id={`${id}-${unit}`} ref={ref} type="number" min={0} step={1} inputMode="numeric" defaultValue={known ? first(value) : ""} />{unit}</label>
  );

  return (
    <>
      <input type="hidden" id={id} name={name} value={value} />
      <div className="duration" role="group" aria-labelledby={`${id}-label`} onInput={update}>
        {box("years", years, (total) => Math.floor(total / 12))}
        {box("months", months, (total) => total % 12)}
      </div>
      <div className="help" role="status">{known && `Saved as ${count(Number(value), "month")}`}</div>
    </>
  );
}
