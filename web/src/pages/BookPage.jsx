// The mother's own MCH Record Book, in the order of the paper one. It is for reading only: there are no forms here, and
// the backend gives her login no way to change anything. What she gets is decided in antenatal/api/mother_book.py.

import { api } from "../api.js";
import { Details } from "../components/records.jsx";
import { useLoad } from "../context.js";
import { count, day, durationText } from "../fields.js";

const yesNo = (value) => (value === null ? null : value ? "Yes" : "No");
const date = (value) => value && day(value);
const joined = (...parts) => parts.filter(Boolean).join(", ");
const withUnit = (value, unit) => (value === null || value === undefined ? null : `${Number(value)} ${unit}`);

/** Only what is filled in. items: [name, value] pairs. */
function Filled({ items, empty = "Nothing is written here yet." }) {
  const found = items.filter(([, value]) => value !== null && value !== undefined && value !== "");
  return found.length ? <Details items={found} /> : <p className="soft">{empty}</p>;
}

const Section = ({ title, children }) => <section className="card"><h2>{title}</h2>{children}</section>;

export default function BookPage({ login, id }) {
  const mother = useLoad("book", () => api("GET", "mother/book"));
  const { books } = mother;
  const book = books.find((b) => String(b.id) === id) || books[0];
  return (
    <div className="book">
      <div>
        <h1>{mother.full_name}</h1>
        <p>{book ? `Your MCH Record Book, pregnancy ${book.pregnancy_no}` : "Your MCH Record Book"}</p>
      </div>
      {books.length > 1 && (
        <nav className="row" aria-label="Your books">
          {books.map((b) => <a key={b.id} href={`#/me/${b.id}`} className="book-tab" aria-current={b === book ? "page" : undefined}>{`Pregnancy ${b.pregnancy_no}`}</a>)}
        </nav>
      )}
      {book?.next_visit_date && <NextVisit on={book.next_visit_date} />}
      {!book && <Section title="No book yet"><p>The health facility opens your book at your first antenatal visit. After that you can read it here.</p></Section>}
      <AboutYou mother={mother} />
      {book && <Pregnancy book={book} doses={mother.td_vaccinations} />}
      <p className="soft small">
        {`You can read your book here, but not change it. If something is wrong or missing, tell your midwife at your next visit. Bring your paper book to every visit. You stay logged in on this phone until ${new Date(login.expires).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}. Log out if you share it.`}
      </p>
    </div>
  );
}

function NextVisit({ on }) {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const days = Math.round((new Date(`${on}T00:00`) - today) / 86_400_000);
  const when = days > 1 ? `In ${days} days` : days === 1 ? "Tomorrow" : days === 0 ? "Today" : "This date has passed. If you have not been, please go to the health facility.";
  return (
    <section className="next-visit">
      <h2>Your next visit</h2>
      <p className="next-date">{new Date(`${on}T00:00`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" })}</p>
      <p>{when}</p>
    </section>
  );
}

function AboutYou({ mother }) {
  const { emergency_contact: contact, spouse } = mother;
  return (
    <Section title="About you">
      <Filled items={[
        ["Date of birth", mother.date_of_birth && `${day(mother.date_of_birth)}${mother.dob_is_estimated ? " (estimated)" : ""}`],
        ["Age", mother.age],
        ["Phone", mother.telephone],
        ["NHIS number", mother.nhis_no],
        ["Address", joined(mother.house_address, mother.landmark)],
        ["Place", joined(mother.sub_district, mother.district, mother.region)],
        ["Marital status", mother.marital_status],
        ["Education", mother.education_level],
        ["Occupation", mother.occupation],
        ["Emergency contact", joined(contact.name, contact.phone)],
        ["Emergency transport", joined(mother.emergency_transport_name, mother.emergency_transport_phone)],
      ]} />
      {spouse && (
        <>
          <h3>Your spouse</h3>
          <Filled items={[
            ["Name", spouse.full_name], ["Age", spouse.age], ["Phone", spouse.telephone], ["Address", joined(spouse.house_address, spouse.landmark)],
            ["Education", spouse.education_level], ["Occupation", spouse.occupation],
          ]} />
        </>
      )}
    </Section>
  );
}

function Pregnancy({ book, doses }) {
  const { booking_bmi: bmi, coc_card: coc } = book;
  const visits = [...book.visits].reverse(); // the latest first
  return (
    <>
      <Section title="This pregnancy">
        <Filled items={[
          ["Baby is due", date(book.edd)],
          ["Last menstrual period", date(book.lmp_date)],
          ["Health facility", book.facility],
          ["Midwife or doctor", book.primary_health_worker],
          ["Serial number", book.register_serial_no],
          ["Registration number", book.facility_registration_no],
          ["Book issued on", date(book.book_issued_on)],
          ["Your height", withUnit(book.height_cm, "cm")],
          ["BMI at first visit", bmi && joined(Number(bmi.bmi), bmi.category)],
          ["Weight to aim for by the due date", bmi?.desired_weight_min_kg && `${Number(bmi.desired_weight_min_kg)} to ${Number(bmi.desired_weight_max_kg)} kg`],
          ["Contraception before", book.prior_contraception],
          ["Problems in this pregnancy", book.pregnancy_problems],
        ]} />
        <h3>Care so far</h3>
        <Filled items={[
          ["Routine visits", coc.anc_visits], ["Malaria medicine (IPTp) doses", coc.ipt_doses], ["Td doses", coc.td_doses],
          ["Hb tests", coc.hb_tests], ["HIV tests", coc.hiv_tests],
        ]} />
      </Section>

      <Section title="Antenatal visits">
        {visits.length ? visits.map((visit, i) => <Visit key={visit.id} visit={visit} open={i === 0} />) : <p className="soft">No visits are written here yet.</p>}
      </Section>

      <Section title="Lab results">
        {book.lab_results.length ? (
          <>
            <ul className="lines">
              {book.lab_results.map((result) => (
                <li key={result.id}>
                  <span>{result.test}<span className="soft small">{joined(day(result.sampled_on), result.details)}</span></span>
                  <strong className={result.is_abnormal ? "red-pen" : ""}>{result.result ?? "Not back yet"}</strong>
                </li>
              ))}
            </ul>
            {book.lab_results.some((result) => result.is_abnormal) && <p className="soft small">Results in red are written in red pen in the paper book. Ask your midwife what they mean for you.</p>}
          </>
        ) : <p className="soft">No results are written here yet.</p>}
      </Section>

      <Section title="Scans">
        {book.scans.length ? book.scans.map((scan) => (
          <div key={scan.id} className="entry">
            <h3>{day(scan.scanned_on)}</h3>
            <Filled items={[
              ["Age of the pregnancy", scan.gestational_age_days !== null && joined(count(Math.floor(scan.gestational_age_days / 7), "week"), count(scan.gestational_age_days % 7, "day"))],
              ["How the baby lies", scan.presentation], ["Placenta", scan.placenta_location], ["Fluid around the baby", scan.amniotic_fluid], ["Anything unusual", scan.abnormality],
            ].map(([name, value]) => [name, value || null])} />
          </div>
        )) : <p className="soft">No scans are written here yet.</p>}
      </Section>

      <Section title="Td vaccinations">
        {doses.length ? (
          <ul className="lines">
            {doses.map((dose) => <li key={dose.dose_no}><span>{`Dose ${dose.dose_no}`}{dose.batch_no && <span className="soft small">{`Batch ${dose.batch_no}`}</span>}</span><strong>{date(dose.given_on) || "Date not known"}</strong></li>)}
          </ul>
        ) : <p className="soft">No doses are written here yet.</p>}
      </Section>

      <History history={book.history} />
      <Health book={book} />
      {book.delivery && <Section title="Birth"><Delivery delivery={book.delivery} /></Section>}
    </>
  );
}

function Visit({ visit, open }) {
  const { nutrition } = visit;
  return (
    <details className="entry" open={open}>
      <summary>
        <strong>{day(visit.visit_date)}</strong>
        <span className="soft">{joined(visit.anc_no ? `Visit ${visit.anc_no}` : visit.visit_type, visit.gestation_weeks !== null && count(visit.gestation_weeks, "week"))}</span>
      </summary>
      <Filled items={[
        ["Weight", withUnit(visit.weight_kg, "kg")],
        ["Blood pressure", visit.bp_systolic && `${visit.bp_systolic}/${visit.bp_diastolic}`],
        ["Protein in urine", visit.urine_protein],
        ["Sugar in urine", visit.urine_sugar],
        ["Height of the womb", withUnit(visit.fundal_height_cm, "cm")],
        ["How the baby lies", visit.presentation],
        ["Descent", visit.descent_fifths !== null ? `${visit.descent_fifths}/5` : null],
        ["Baby's heartbeat", withUnit(visit.fetal_heart_rate, "a minute")],
        ["Iron and folic acid", visit.ifa_days_supplied !== null ? `For ${count(visit.ifa_days_supplied, "day")}` : null],
        ["Malaria medicine (IPTp)", visit.ipt_sp_given ? `Dose ${visit.ipt_dose_no}` : "Not given"],
        ["Worm medicine", visit.dewormer_given ? "Given" : "Not given"],
        ["Mosquito net", visit.llin_supplied ? "Given" : "Not given"],
        ["Complaints or remarks", visit.complaints_remarks],
        ["Next visit", date(visit.next_visit_date)],
        ["Health facility", visit.facility],
        ["Seen by", visit.health_worker],
      ]} />
      {visit.progress_notes.length > 0 && <><h3>Notes</h3>{visit.progress_notes.map((note) => <p key={note.id} className="note">{note.note}<span className="soft small">{note.health_worker}</span></p>)}</>}
      {nutrition && (
        <>
          <h3>Food and nutrition</h3>
          <Filled items={[["What you eat", nutrition.feeding_history], ["What was found", nutrition.analysis], ["What you agreed to do", nutrition.agreed_actions], ["Remarks", nutrition.remarks], ["Talked with", nutrition.health_worker]]} />
        </>
      )}
      {visit.counselling.length > 0 && <><h3>What you talked about</h3><ul>{visit.counselling.map((topic) => <li key={topic}>{topic}</li>)}</ul></>}
    </details>
  );
}

function History({ history }) {
  const { totals, previous_pregnancies: previous } = history;
  return (
    <Section title="Earlier pregnancies">
      <Filled items={[
        ["Pregnancies, with this one", totals.pregnancies], ["Births", totals.births],
        ["Miscarriages", totals.spontaneous_abortions], ["Induced abortions", totals.induced_abortions],
      ]} />
      {previous.map((past) => (
        <details key={past.id} className="entry">
          <summary>
            <strong>{`Pregnancy ${past.pregnancy_no}`}</strong>
            <span className="soft">{past.delivery?.babies.map((baby) => joined(baby.outcome, date(baby.outcome_date))).join("; ")}</span>
          </summary>
          <Filled items={[["Problems", past.pregnancy_problems]]} empty={null} />
          {past.delivery && <Delivery delivery={past.delivery} />}
        </details>
      ))}
    </Section>
  );
}

function Delivery({ delivery }) {
  const { labour_duration_minutes: labour } = delivery;
  return (
    <>
      <Filled items={[
        ["Place", delivery.place],
        ["Attended by", delivery.attendant],
        ["Weeks of pregnancy", delivery.gestation_weeks],
        ["Length of labour", labour !== null ? joined(labour >= 60 && count(Math.floor(labour / 60), "hour"), (labour % 60 > 0 || !labour) && count(labour % 60, "minute")) : null],
        ["Anaesthesia", delivery.anaesthesia],
        ["Blood loss", withUnit(delivery.blood_loss_ml, "ml")],
        ["Blood transfusion", yesNo(delivery.blood_transfusion)],
        ["Placenta", delivery.placenta_state_other || delivery.placenta_state],
        ["Placenta delivered", delivery.placenta_delivered_at && new Date(delivery.placenta_delivered_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })],
        ["Placenta removed by hand", yesNo(delivery.placenta_manual_removal)],
        ["Perineum", delivery.perineum_state],
        ["Complications", delivery.complications],
      ]} empty={null} />
      {delivery.babies.map((baby) => (
        <div key={baby.id}>
          <h3>{delivery.babies.length > 1 ? `Baby ${baby.baby_no}` : "Outcome"}</h3>
          <Filled items={[
            ["Outcome", baby.outcome],
            ["Date", joined(date(baby.outcome_date), baby.outcome_time?.slice(0, 5))],
            ["Kind of delivery", baby.delivery_mode_other || baby.delivery_mode],
            ["Reason", baby.mode_indication],
            ["Sex", baby.sex],
            ["Birth weight", withUnit(baby.birth_weight_kg, "kg")],
            ["Length", withUnit(baby.length_cm, "cm")],
            ["Head", withUnit(baby.head_circumference_cm, "cm")],
            ["APGAR after 1 minute", baby.apgar_1min],
            ["APGAR after 5 minutes", baby.apgar_5min],
            ["Helped to breathe", baby.resuscitation_type || yesNo(baby.resuscitated)],
            ["Birth defect", baby.malformation_diagnosis || yesNo(baby.congenital_malformation)],
            ["Complication", baby.complication_diagnosis || yesNo(baby.birth_complication)],
            ["Breastfed within 30 minutes", yesNo(baby.breastfed_within_30min)],
            ["Skin to skin", yesNo(baby.skin_to_skin)],
            ["Health now", baby.present_health],
          ]} />
        </div>
      ))}
    </>
  );
}

/** The first-visit questions and examination, and how her last child was fed. */
function Health({ book }) {
  const categories = [...new Set(book.checklist.map((answer) => answer.category))];
  const fed = [
    ["Last child breastfed", yesNo(book.last_child_breastfed)],
    ["Only breast milk", yesNo(book.last_child_exclusive_bf)],
    ["Only breast milk for", book.exclusive_bf_months !== null ? count(Number(book.exclusive_bf_months), "month") : null],
    ["Reason for less than 6 months", book.exclusive_bf_short_reason],
    ["Breastfed in total", book.total_bf_months !== null ? durationText(book.total_bf_months) : null],
  ];
  return (
    <Section title="Your health at the first visit">
      {!categories.length && <p className="soft">Nothing is written here yet.</p>}
      {categories.map((category) => (
        <div key={category}>
          <h3>{category}</h3>
          <ul className="lines">
            {book.checklist.filter((answer) => answer.category === category).map((answer) => (
              <li key={answer.id}><span>{answer.name}{answer.details && <span className="soft small">{answer.details}</span>}</span><strong>{answer.answer}</strong></li>
            ))}
          </ul>
        </div>
      ))}
      {fed.some(([, value]) => value) && <><h3>Feeding your last child</h3><Filled items={fed} /></>}
    </Section>
  );
}
