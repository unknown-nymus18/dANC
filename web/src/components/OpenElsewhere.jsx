import { api } from "../api.js";
import { useApp } from "../context.js";
import { Field, Form } from "./Form.jsx";

/** Opens the record of a mother from another facility. number: what was searched for, when it can be her number. */
export default function OpenElsewhere({ number }) {
  const app = useApp();
  const ask = () => app.openDialog("Mother from another facility", <OpenForm number={number} />);
  return <button type="button" className="plain" onClick={ask}>Mother from another facility</button>;
}

function OpenForm({ number }) {
  const app = useApp();
  const send = async (form) => {
    const reply = await api("POST", "mothers/open", { body: Object.fromEntries(new FormData(form)) });
    const until = new Date(reply.open_until).toLocaleString("en-GB", { weekday: "long", hour: "2-digit", minute: "2-digit" });
    app.closeDialog();
    app.notify(`You can see her record until ${until}`);
    app.go(`#/mothers/${reply.id}`);
  };
  return (
    <Form button="Open record" send={send} cancel>
      <p>Her record opens at once, for you only, for 24 hours. Your name and reason are saved. When you record a visit here, your facility keeps access.</p>
      <div className="fields">
        <Field name="number" label="Her phone or NHIS number *" help="The whole number, exactly.">
          <input id="field-number" name="number" defaultValue={number} maxLength={50} />
        </Field>
        <Field name="reason" label="Why do you need her record? *" help="Such as: referred to us, or came as an emergency.">
          <input id="field-reason" name="reason" maxLength={500} />
        </Field>
      </div>
    </Form>
  );
}
