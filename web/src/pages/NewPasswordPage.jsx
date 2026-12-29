import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { Field, Form } from "../components/Form.jsx";
import { useApp } from "../context.js";
import { startStaffLogin } from "./LoginPage.jsx";

/** For staff, the first time or when the password is forgotten: a texted code, and then a password of their own. */
export default function NewPasswordPage() {
  const app = useApp();
  const [telephone, setTelephone] = useState("");
  const [asked, setAsked] = useState(0); // how many times a code was requested
  const [shown, setShown] = useState(false);
  const code = useRef(null);

  useEffect(() => {
    if (asked) code.current.focus();
  }, [asked]);

  const requestCode = async () => {
    const reply = await api("POST", "login/request-code", { body: { telephone } });
    app.notify(reply.detail);
    setAsked((times) => times + 1);
  };
  const save = async (form) => {
    const { code, password } = Object.fromEntries(new FormData(form));
    startStaffLogin(await api("POST", "login/set-password", { body: { telephone, code, password } }));
    app.notify("Password saved. You are logged in.");
    app.go("#/mothers");
  };

  return (
    <section className="card narrow">
      <h1>Choose your password</h1>
      <Form button={asked ? "Text me a new code" : "Text me a code"} send={requestCode}>
        <div className="fields">
          <Field name="telephone" label="Phone number" help="The number that the person in charge added for you.">
            <input id="field-telephone" name="telephone" type="tel" autoComplete="username" value={telephone} onChange={(e) => setTelephone(e.target.value)} />
          </Field>
        </div>
      </Form>
      {asked > 0 && (
        <Form button="Save and log in" send={save}>
          <div className="fields">
            <Field name="code" label="6-digit code" help="It works for 10 minutes.">
              <input id="field-code" name="code" ref={code} inputMode="numeric" autoComplete="one-time-code" maxLength={6} />
            </Field>
            <Field name="password" label="New password" help="At least 8 characters, and not only numbers.">
              <input id="field-password" name="password" type={shown ? "text" : "password"} autoComplete="new-password" />
            </Field>
            <label className="tick"><input type="checkbox" checked={shown} onChange={(e) => setShown(e.target.checked)} /> Show password</label>
          </div>
        </Form>
      )}
      <p><a href="#/login">Back to login</a></p>
    </section>
  );
}
