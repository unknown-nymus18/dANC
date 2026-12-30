import { useEffect, useRef, useState } from "react";
import { loginCall, setLogin } from "../api.js";
import { Field, Form } from "../components/Form.jsx";
import { useApp } from "../context.js";

export default function MotherLoginPage() {
  const app = useApp();
  const [telephone, setTelephone] = useState("");
  const [asked, setAsked] = useState(0); // how many times a code was requested
  const code = useRef(null);

  useEffect(() => {
    if (asked) code.current.focus();
  }, [asked]);

  const requestCode = async () => {
    const reply = await loginCall("mother/request-code", { telephone });
    app.notify(reply.detail);
    setAsked((times) => times + 1);
  };
  const logIn = async () => {
    const reply = await loginCall("mother/login", { telephone, code: code.current.value });
    setLogin({ kind: "mother", token: reply.token, name: reply.mother.full_name, expires: reply.expires_at });
    app.go("#/me");
  };

  return (
    <section className="card narrow">
      <h1>Login for mothers</h1>
      <Form button="Text me a code" send={requestCode}>
        <div className="fields">
          <Field name="telephone" label="Phone number" help="The number on the mother's record.">
            <input id="field-telephone" name="telephone" type="tel" autoComplete="tel" value={telephone} onChange={(e) => setTelephone(e.target.value)} />
          </Field>
        </div>
      </Form>
      {asked > 0 && (
        <Form button="Log in" send={logIn}>
          <div className="fields">
            <Field name="code" label="6-digit code" help="It works for 2 minutes.">
              <input id="field-code" name="code" ref={code} inputMode="numeric" autoComplete="one-time-code" maxLength={6} />
            </Field>
          </div>
        </Form>
      )}
      <p><a href="#/login">Staff login</a></p>
    </section>
  );
}
