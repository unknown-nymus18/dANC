import { login } from "../api.js";
import { Field } from "../components/Form.jsx";
import { Heading, RecordTable } from "../components/records.jsx";
import { useApp } from "../context.js";

const FILTERS = [["next_visit_date__gte", "Next visit from"], ["next_visit_date__lte", "Next visit to"], ["visit_date__gte", "Visited from"], ["visit_date__lte", "Visited to"]];

export default function VisitsPage({ query }) {
  const app = useApp();
  const params = Object.fromEntries(FILTERS.map(([name]) => [name, query.get(name) || ""]));
  const filter = (event) => {
    event.preventDefault();
    app.go(`#/visits?${new URLSearchParams(new FormData(event.target))}`);
  };
  return (
    <>
      <Heading text="Visits" />
      <form className="card row" onSubmit={filter}>
        {FILTERS.map(([name, text]) => (
          <Field key={name} name={name} label={text}><input id={`field-${name}`} type="date" name={name} defaultValue={params[name]} /></Field>
        ))}
        <button>Filter</button>
      </form>
      <RecordTable
        title={login?.seesEveryone ? "All visits" : login?.managesStaff ? `Mothers of ${login.facilityName}` : "Your own visits"} path="visits" params={params} add={null}
        columns={["visit_date", "facility", "health_worker", "gestation_weeks", "next_visit_date"]} open={(r) => `#/visits/${r.id}`}
        empty={login?.managesStaff ? "No visits found." : "No visits of yours found. You can see visits by others on the page of the pregnancy."}
      />
    </>
  );
}
