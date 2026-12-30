import { all, api, fieldsOf, login } from "../api.js";
import { openRecordForm } from "../components/RecordForm.jsx";
import { Card, Heading } from "../components/records.jsx";
import { useApp, useLoad } from "../context.js";
import { lookUp } from "../fields.js";

const LOGIN = { none: "No login yet", waiting: "Has not chosen a password yet", active: "Can log in", removed: "Access removed" };

/** Everyone who works here. One form adds a person and their login. */
export default function StaffPage() {
  const app = useApp();
  const people = useLoad("staff", async () => {
    const fields = await fieldsOf("staff");
    return Promise.all((await all("staff")).map(async (person) => ({
      person, job: await lookUp("cadre", person.cadre, fields?.cadre), place: await lookUp("facility", person.facility, fields?.facility),
    })));
  });

  const add = () => openRecordForm(app, {
    title: "Add a health worker", path: "staff", start: { in_charge: false },
    note: "They choose their own password: on the login page, under \"First time here\", with a code that is texted to this number.",
  });
  const edit = (person) => openRecordForm(app, { title: person.login === "none" ? "Give a login" : "Edit", path: "staff", id: person.id, record: person,
    // Whoever gets the texts can take over the login, so the backend lets only administrators change the number
    ...(!login?.seesEveryone && person.login !== "none" && { fixed: { telephone: person.telephone }, note: `Phone number: ${person.telephone || "none"}. Only an administrator can change it.` }),
  });
  const change = async (person, action, done) => {
    await api("POST", `staff/${person.id}/${action}`);
    app.notify(done);
    app.refresh();
  };
  const remove = async (person) => {
    if (confirm(`Remove access for ${person.full_name}?\n\nThey are logged out at once. What they recorded stays.`)) await change(person, "remove-access", "Access removed");
  };
  const button = (text, action, kind = "plain") => <button type="button" className={kind} onClick={() => app.attempt(action)}>{text}</button>;

  return (
    <>
      <Heading text="Staff" />
      <Card title="Who can log in" buttons={button("Add a health worker", add, "")}>
        {people.length ? (
          <div className="scroll">
            <table>
              <thead><tr><th>Name</th><th>Job</th><th>Facility</th><th>Phone number</th><th>Login</th><th /></tr></thead>
              <tbody>
                {people.map(({ person, job, place }) => (
                  <tr key={person.id}>
                    <td>{person.full_name}{person.in_charge && <span className="soft small"> (in charge)</span>}</td>
                    <td>{job}</td>
                    <td>{place}</td>
                    <td>{person.telephone || "–"}</td>
                    <td>{LOGIN[person.login]}</td>
                    <td className="actions">
                      {button(person.login === "none" ? "Give a login" : "Edit", () => edit(person))}{" "}
                      {person.login === "removed" && button("Give access again", () => change(person, "give-access", "They can choose a new password now"))}
                      {["waiting", "active"].includes(person.login) && person.id !== login?.worker && button("Remove access", () => remove(person), "danger")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="soft">Nobody yet. Add the first health worker.</p>}
      </Card>
      <p className="soft small">
        {login?.seesEveryone
          ? <>People see the mothers of their own facility. Is a facility missing from the form? <a href="#/lists/facilities">Add it to the list of facilities</a> first.</>
          : "You see the staff of your own facility. Only an administrator can change a phone number or move someone to another facility."}
      </p>
    </>
  );
}
