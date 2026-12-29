import { all, api } from "../api.js";
import Alerts from "../components/Alerts.jsx";
import { spouseText } from "../components/RecordForm.jsx";
import { Heading, RecordCard, RecordTable } from "../components/records.jsx";
import { useApp, useLoad } from "../context.js";

export default function MotherPage({ id }) {
  const app = useApp();
  const mother = useLoad("mother", () => api("GET", `mothers/${id}`));
  const pregnancies = useLoad("pregnancies", () => all("pregnancies", { mother: id }));
  const next = Math.max(0, ...pregnancies.map((p) => p.pregnancy_no)) + 1;
  const hers = { params: { mother: id }, fixed: { mother: mother.id } };
  return (
    <>
      <Heading text={mother.full_name} links={[["#/mothers", "Mothers"]]} />
      <Alerts mother={mother} />
      <RecordCard
        title="Details" path="mothers" id={id} record={mother} deleted={() => app.go("#/mothers")}
        hidden={["spouses", "emergency_contact_is_spouse", "emergency_contact_name", "emergency_contact_phone"]}
        texts={mother.emergency_contact_is_spouse ? { emergency_contact: spouseText(mother) } : {}}
      />
      <RecordTable
        title="Pregnancies" path="pregnancies" {...hers} add="Add current pregnancy" start={{ pregnancy_no: next }}
        columns={["pregnancy_no", "is_registered", "pregnancy_problems"]}
        open={(r) => `#/pregnancies/${r.id}`} saved={(r) => app.go(`#/pregnancies/${r.id}`)}
        empty="None yet. Add the current pregnancy first, also when she has had others. Her earlier pregnancies are filled in there, under Obstetric history."
      />
      <RecordTable title="Spouses" path="spouses" {...hers} add="Add spouse" columns={["full_name", "is_current", "telephone", "occupation"]} />
      <RecordTable title="Td vaccinations" path="td-vaccinations" {...hers} add="Add dose" columns={["dose_no", "given_on", "batch_no"]} />
    </>
  );
}
