import { all, api } from "../api.js";
import Counselling from "../components/Counselling.jsx";
import { Heading, MissingRecord, RecordCard, RecordTable } from "../components/records.jsx";
import { useApp, useLoad } from "../context.js";

export default function VisitPage({ id }) {
  const app = useApp();
  const visit = useLoad("visit", () => api("GET", `visits/${id}`));
  const pregnancy = useLoad("pregnancy", () => api("GET", `pregnancies/${visit.registration}`));
  const mother = useLoad("mother", () => api("GET", `mothers/${pregnancy.mother}`));
  const nutrition = useLoad("nutrition", async () =>
    (await all("nutrition-counselling", { visit__registration: visit.registration })).find((n) => n.visit === visit.id));
  const back = `#/pregnancies/${pregnancy.id}`;
  const own = { visit: visit.id };
  return (
    <>
      <Heading
        text={`Visit of ${visit.visit_date}`}
        links={[["#/mothers", "Mothers"], [`#/mothers/${mother.id}`, mother.full_name], [back, `Pregnancy ${pregnancy.pregnancy_no}`]]}
      />
      <RecordCard title="Visit" path="visits" id={id} record={visit} fixed={{ registration: visit.registration }} deleted={() => app.go(back)} />
      <RecordTable title="Progress notes" path="progress-notes" params={own} fixed={own} add="Add note" columns={["note", "health_worker", "staff_only"]} />
      {nutrition
        ? <RecordCard title="Nutrition counselling" path="nutrition-counselling" id={id} record={nutrition} fixed={own} />
        : <MissingRecord title="Nutrition counselling" text="None recorded at this visit." button="Add nutrition counselling" path="nutrition-counselling" fixed={own} />}
      <Counselling visit={visit} />
    </>
  );
}
