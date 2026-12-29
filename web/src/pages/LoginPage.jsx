import { api, setLogin } from "../api.js";
import { Field, Form } from "../components/Form.jsx";
import { useApp } from "../context.js";

export default function LoginPage() {
  const app = useApp();
  const logIn = async (form) => {
    const { username, password } = Object.fromEntries(new FormData(form));
    const reply = await api("POST", "login", { body: { username, password } });
    setLogin({ kind: "staff", token: reply.token, name: reply.username, worker: reply.health_worker, expires: reply.expires_at });
    app.go("#/mothers");
  };
  return (
    <section className="card narrow">
      <h1>Staff login</h1>
      <Form button="Log in" send={logIn}>
        <div className="fields">
          <Field name="username" label="Username"><input id="field-username" name="username" autoComplete="username" /></Field>
          <Field name="password" label="Password"><input id="field-password" name="password" type="password" autoComplete="current-password" /></Field>
        </div>
      </Form>
      <p><a href="#/mother-login">I am a mother</a></p>
    </section>
  );
}
