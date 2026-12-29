import { login } from "../api.js";
import { Field } from "../components/Form.jsx";
import OpenElsewhere from "../components/OpenElsewhere.jsx";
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
      {login?.facility === null && !login?.seesEveryone && (
        <p className="error box">Your login has no facility yet, so you see no mothers. Ask an administrator to add it under Staff.</p>
      )}
      <RecordTable
        title={search ? `Results for "${search}"` : login?.facilityName && !login?.seesEveryone ? `Mothers of ${login?.facilityName}` : "All mothers"} path="mothers" params={{ search }} add="Add mother"
        columns={["full_name", "age", "telephone", "nhis_no", "district"]} open={(r) => `#/mothers/${r.id}`}
        saved={(r) => app.go(`#/mothers/${r.id}`)} extra={login && !login.seesEveryone && <OpenElsewhere number={/\d/.test(search) ? search : ""} />}
        empty={!search ? "No mothers yet." : login?.seesEveryone ? "No mother matches." : "No mother matches at your facility. If she comes from another one, press \"Mother from another facility\"."}
      />
    </>
  );
}
