import { api, setLogin } from "../api.js";
import { Field, Form } from "../components/Form.jsx";
import { useApp } from "../context.js";

/** Keeps the login of someone on the staff. reply: what the backend answers to a login. */
export function startStaffLogin(reply) {
  setLogin({
    kind: "staff", token: reply.token, name: reply.name, worker: reply.health_worker, managesStaff: reply.manages_staff, expires: reply.expires_at,
    facility: reply.facility, facilityName: reply.facility_name, seesEveryone: reply.sees_everyone,
  });
}

export default function LoginPage() {
  const app = useApp();
  const logIn = async (form) => {
    const { username, password } = Object.fromEntries(new FormData(form));
    startStaffLogin(await api("POST", "login", { body: { username, password } }));
    app.go("#/mothers");
  };
  return (
    <section className="card narrow">
      <h1>Staff login</h1>
      <Form button="Log in" send={logIn}>
        <div className="fields">
          <Field name="username" label="Phone number"><input id="field-username" name="username" autoComplete="username" /></Field>
          <Field name="password" label="Password"><input id="field-password" name="password" type="password" autoComplete="current-password" /></Field>
        </div>
      </Form>
      <p><a href="#/new-password">First time here, or forgot your password?</a></p>
      <p><a href="#/mother-login">I am a mother</a></p>
    </section>
  );
}
