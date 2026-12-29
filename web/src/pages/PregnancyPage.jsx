import { api } from "../api.js";
import Checklist from "../components/Checklist.jsx";
import ImportCare from "../components/ImportCare.jsx";
import ObstetricHistory from "../components/ObstetricHistory.jsx";
import { Card, Details, Heading, MissingRecord, RecordCard, RecordTable } from "../components/records.jsx";
import { useApp, useLoad } from "../context.js";
import { usePlace } from "../place.jsx";
import { previousCare } from "../previousCare.js";

export default function PregnancyPage({ id }) {
  const pregnancy = useLoad("pregnancy", () => api("GET", `pregnancies/${id}`));
  const mother = useLoad("mother", () => api("GET", `mothers/${pregnancy.mother}`));
  const care = useLoad("previous care", () => previousCare(pregnancy));
  const own = { pregnancy: pregnancy.id };
  return (
    <>
      <Heading text={`Pregnancy ${pregnancy.pregnancy_no}`} links={[["#/mothers", "Mothers"], [`#/mothers/${mother.id}`, mother.full_name]]} />
      {pregnancy.is_registered && <Summary id={id} />}
      <ObstetricHistory pregnancy={pregnancy} />
      {pregnancy.is_registered ? (
        <>
          {care && <ImportCare pregnancy={pregnancy} from={care.from} />}
          <Registered id={id} pregnancy={pregnancy} />
        </>
      ) : (
        <MissingRecord
          title="Registration (MCH book)" text={`This pregnancy is not registered.${care ? ` ${care.note}` : ""}`}
          button="Register pregnancy" path="registrations" fixed={own} start={care?.start} note={care?.note}
        />
      )}
      <RecordTable title="Tetanus-diphtheria vaccinations" path="td-vaccinations" params={own} fixed={own} add="Add dose" columns={["dose_no", "given_on", "batch_no"]} />
      <Delivery id={id} pregnancy={pregnancy} />
    </>
  );
}

function Summary({ id }) {
  const { fieldOf } = usePlace();
  const { edd, booking_bmi: bmi, coc_card: coc } = useLoad("summary", () => api("GET", `registrations/${id}/summary`));
  return (
    <Card id="summary" title="Summary">
      <Details marked={fieldOf("summary")} items={[
        ["Due date", edd || "Unknown", "edd"],
        ["BMI at booking", bmi ? `${bmi.bmi}${bmi.category ? ` (${bmi.category})` : ""}` : "Not available", "booking_bmi"],
        ["Desired weight at due date", bmi?.desired_weight_min_kg ? `${bmi.desired_weight_min_kg} to ${bmi.desired_weight_max_kg} kg` : "Not available"],
        ["Routine visits", coc.anc_visits],
        ["First visit by 12 weeks", coc.anc1_by_12_weeks ? "Yes" : "No"],
        ["IPTp doses", coc.ipt_doses],
        ["Tetanus-diphtheria doses", coc.td_doses],
        ["Hb tests", coc.hb_tests],
        ["HIV tests", coc.hiv_tests],
      ]} />
    </Card>
  );
}

/** Everything that hangs on the MCH book of this pregnancy. */
function Registered({ id, pregnancy }) {
  const app = useApp();
  const registration = useLoad("registration", () => api("GET", `registrations/${id}`));
  const its = { params: { registration: id }, fixed: { registration: pregnancy.id } };
  return (
    <>
      <RecordCard title="Registration (MCH book)" path="registrations" id={id} record={registration} fixed={{ pregnancy: pregnancy.id }} hidden={["mother"]} />
      <RecordTable
        title="Visits" path="visits" {...its} add="Add visit"
        columns={["visit_date", "visit_type", "anc_no", "gestation_weeks", "weight_kg", "bp_systolic", "bp_diastolic", "ipt_dose_no", "next_visit_date"]}
        open={(r) => `#/visits/${r.id}`} saved={(r) => app.go(`#/visits/${r.id}`)}
      />
      <RecordTable title="Lab results" path="lab-results" {...its} add="Add lab result" columns={["test", "sampled_on", "option", "numeric_value", "is_pending", "is_abnormal"]} covered={["option", "is_abnormal"]} />
      <RecordTable title="Scans" path="scans" {...its} add="Add scan" columns={["scanned_on", "gestational_age_days", "presentation", "placenta_location", "abnormality"]} />
      <Checklist registration={pregnancy.id} {...its} />
    </>
  );
}

function Delivery({ id, pregnancy }) {
  const delivery = useLoad("delivery", async () => {
    const reply = await api("GET", "deliveries", { params: { pregnancy__mother: pregnancy.mother } });
    return reply.results.find((d) => d.pregnancy === pregnancy.id);
  });
  const own = { pregnancy: pregnancy.id };
  if (!delivery) return <MissingRecord title="Delivery" text="No birth or other outcome recorded." button="Add delivery" path="deliveries" fixed={own} />;
  return (
    <>
      <RecordCard title="Delivery" path="deliveries" id={id} record={delivery} fixed={own} hidden={["babies"]} />
      <RecordTable
        title="Babies" path="babies" params={{ delivery: id }} fixed={{ delivery: pregnancy.id }} add="Add baby"
        columns={["baby_no", "outcome", "outcome_date", "sex", "birth_weight_kg", "delivery_mode"]}
      />
    </>
  );
}
