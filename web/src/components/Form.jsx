import { createContext, useContext, useEffect, useRef, useState } from "react";
import { flatten } from "../api.js";
import { useApp } from "../context.js";

const ErrorsContext = createContext({});
const GENERAL = ["non_field_errors", "__all__", "detail"];

/**
 * A form whose button waits for `send`, and which shows what the backend refuses: each message next to its field, and
 * the rest at the top. `send` gets the form element, and throws an error, or { data: { field: message } }.
 */
export function Form({ button, send, cancel = false, children }) {
  const form = useRef(null);
  const [sending, setSending] = useState(false);
  const [errors, setErrors] = useState({ fields: {}, rest: [] });

  useEffect(() => {
    form.current.querySelector(".error:not([hidden])")?.scrollIntoView({ block: "nearest" });
  }, [errors]);

  const place = (error) => {
    const found = { fields: {}, rest: [] };
    const data = error.data;
    if (data && typeof data === "object" && !Array.isArray(data)) {
      for (const [name, messages] of Object.entries(data)) {
        const text = flatten(messages);
        if (form.current?.querySelector(`[data-error="${CSS.escape(name)}"]`)) found.fields[name] = text;
        else found.rest.push(GENERAL.includes(name) ? text : `${name}: ${text}`);
      }
    } else found.rest.push(error.message);
    return found;
  };

  const submit = async (event) => {
    event.preventDefault();
    setSending(true);
    try {
      await send(form.current);
    } catch (error) {
      setErrors(place(error));
    } finally {
      setSending(false);
    }
  };

  return (
    <form ref={form} noValidate onSubmit={submit}>
      <p className="error box" hidden={!errors.rest.length} role="alert">{errors.rest.join("\n")}</p>
      <ErrorsContext value={errors.fields}>{children}</ErrorsContext>
      <div className="row">
        <button disabled={sending}>{button}</button>
        {cancel && <CancelButton />}
      </div>
    </form>
  );
}

export function CancelButton() {
  const { closeDialog } = useApp();
  return <button type="button" className="plain" onClick={closeDialog}>Cancel</button>;
}

/** The id that a field's box must have, so that its label belongs to it. */
export const boxId = (name) => `field-${name}`;

/** A label, its box (the children), a line of help, and the place for its error. */
export function Field({ name, label, labelFor = boxId(name), help, hidden = false, after, children }) {
  const error = useContext(ErrorsContext)[name];
  return (
    <div hidden={hidden}>
      <label id={`${boxId(name)}-label`} htmlFor={labelFor}>{label}</label>
      {children}
      {help && <div className="help">{help}</div>}
      <div className="error" data-error={name} hidden={!error} role="alert">{error}</div>
      {after}
    </div>
  );
}

/** Refuses a number or date that is typed halfway, which the browser would otherwise pass on as empty. */
export function refuseHalfTyped(form) {
  const broken = [...form.querySelectorAll("input")].find((input) => input.name && !input.closest("[hidden]") && input.validity.badInput);
  if (broken) throw { data: { [broken.id.replace("field-", "")]: "Finish or clear this value." } };
}
