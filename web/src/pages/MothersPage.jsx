import { Field } from "../components/Form.jsx";
import { Heading, RecordTable } from "../components/records.jsx";
import { useApp } from "../context.js";

export default function MothersPage({ query }) {
  const app = useApp();
  const search = query.get("search") || "";
  const find = (event) => {
    event.preventDefault();
    app.go(`#/mothers?search=${encodeURIComponent(new FormData(event.target).get("search"))}`);
  };
  return (
    <>
      <Heading text="Mothers" />
      <form className="card row" onSubmit={find}>
        <div style={{ flex: 1 }}>
          <Field name="search" label="Find a mother" help="Name, NHIS number, telephone, serial number or registration number">
            <input id="field-search" name="search" type="search" defaultValue={search} />
          </Field>
        </div>
        <button>Search</button>
      </form>
      <RecordTable
        title={search ? `Results for "${search}"` : "All mothers"} path="mothers" params={{ search }} add="Add mother"
        columns={["full_name", "age", "telephone", "nhis_no", "district"]} open={(r) => `#/mothers/${r.id}`}
        saved={(r) => app.go(`#/mothers/${r.id}`)} empty={search ? "No mother matches." : "No mothers yet."}
      />
    </>
  );
}
