// The mother's own MCH Record Book, laid out like the paper one: two facing pages, and a tab for
// each part in the colour it has there. It is for reading only: there are no forms here, and
// the backend gives her login no way to change anything. What she gets is decided in antenatal/api/mother_book.py.

import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import Dangers from "../components/Dangers.jsx";
import { Details } from "../components/records.jsx";
import VisitCalendar from "../components/VisitCalendar.jsx";
import { useLoad } from "../context.js";
import { count, day, durationText } from "../fields.js";
import { usePlace } from "../place.jsx";

const yesNo = (value) => (value === null ? null : value ? "Yes" : "No");
const date = (value) => value && day(value);
const joined = (...parts) => parts.filter(Boolean).join(", ");
const withUnit = (value, unit) => (value === null || value === undefined ? null : `${Number(value)} ${unit}`);

/** Only what is filled in. items and marked: see Details. */
function Filled({ items, marked, empty = "Nothing is written here yet." }) {
  const found = items.filter(([, value]) => value !== null && value !== undefined && value !== "");
  return found.length ? <Details items={found} marked={marked} /> : <p className="soft">{empty}</p>;
}

/** id: the name of the section, for the dangers that open the book there. */
function Section({ id, title, children }) {
  const { mark } = usePlace();
  return <section id={id} className={id ? mark(id) : ""}><h2>{title}</h2>{children}</section>;
}

/** Two facing pages. On a phone the right one follows the left one. */
const Spread = ({ left, right }) => <div className="spread"><div className="leaf">{left}</div><div className="leaf">{right}</div></div>;

const PARTS = [["now", "Now"], ["you", "You"], ["visits", "Visits"], ["tests", "Tests"], ["health", "Health"], ["births", "Births"]];

// The part of the book that each section is in. The sections are named in antenatal/alerts.py.
const PART_OF = {
  mothers: "you", summary: "you", visits: "visits", "lab-results": "tests", scans: "tests", "checklist-answers": "health",
  history: "births", pregnancies: "births", deliveries: "births", babies: "births",
};

/** The part that is open, at first the one that the address asks for. It is kept in the browser's history, so that the phone's back button turns back to it. */
function usePart(parts) {
  const asked = PART_OF[usePlace().section];
  const read = () => [history.state?.part, asked].find((part) => parts.some(([id]) => id === part)) ?? parts[0][0];
  const [part, setPart] = useState(read);
  useEffect(() => {
    const turnBack = () => setPart(read());
    addEventListener("popstate", turnBack);
    return () => removeEventListener("popstate", turnBack);
  });
  const open = (id) => {
    if (id === part) return;
    history.pushState({ part: id }, "", location.hash.split("?")[0]); // no longer at the place that was asked for
    setPart(id);
  };
  return [part, open];
}

export default function BookPage({ login, id }) {
  const mother = useLoad("book", () => api("GET", "mother/book"));
  const { books } = mother;
  const book = books.find((b) => String(b.id) === id) || books[0];
  const latest = book === books[0];
  const parts = book ? PARTS : PARTS.slice(0, 2);
  const [part, openPart] = usePart(parts);
  const place = usePlace();
  const [visitId, setVisitId] = useState((place.section === "visits" && place.record) || book?.visits.at(-1)?.id);
  const sheet = useRef(null);

  const turnTo = (name) => {
    openPart(name);
    if (sheet.current.getBoundingClientRect().top < 0) sheet.current.scrollIntoView();
  };
  const openVisit = (visit) => {
    setVisitId(visit);
    turnTo("visits");
  };

  const pages = {
    now: () => (
      <>
        {book?.next_visit_date && <NextVisit on={book.next_visit_date} />}
        <Spread
          left={latest ? <Dangers dangers={mother.dangers} books={books} /> : <CareSoFar coc={book.coc_card} />}
          right={book
            ? <VisitCalendar key={book.id} visits={book.visits} next={book.next_visit_date} onOpen={openVisit} />
            : <Section title="No book yet"><p>The health facility opens your book at your first antenatal visit. After that you can read it here.</p></Section>}
        />
      </>
    ),
    you: () => <Spread left={<AboutYou mother={mother} />} right={book ? <><ThisPregnancy book={book} />{latest && <CareSoFar coc={book.coc_card} />}</> : <YourSpouse spouse={mother.spouse} />} />,
    visits: () => <Visits visits={book.visits} chosen={visitId} onChoose={setVisitId} />,
    tests: () => <Spread left={<LabResults results={book.lab_results} />} right={<><Scans scans={book.scans} /><Doses doses={book.td_vaccinations} /></>} />,
    health: () => <Health answers={book.checklist} />,
    births: () => (
      <Spread
        left={<History history={book.history} />}
        right={
          <>
            <Section id={place.record === book.id || book.delivery?.babies.some((baby) => baby.id === place.record) ? place.section : undefined} title="Birth of this pregnancy">{book.delivery ? <Delivery id={book.id} delivery={book.delivery} /> : <p className="soft">This is filled in after you give birth.</p>}</Section>
            <Feeding book={book} />
          </>
        }
      />
    ),
  };

  return (
    <div className="book" data-part={part}>
      <div className="book-title">
        <div>
          <h1>{mother.full_name}</h1>
          <p>{book ? `Your MCH Record Book, pregnancy ${book.pregnancy_no}` : "Your MCH Record Book"}</p>
        </div>
        {books.length > 1 && (
          <nav className="row" aria-label="Your books">
            {books.map((b) => <a key={b.id} href={`#/me/${b.id}`} className="book-link" aria-current={b === book ? "page" : undefined}>{`Pregnancy ${b.pregnancy_no}`}</a>)}
          </nav>
        )}
      </div>
      <Tabs parts={parts.map(([name, text]) => [name, name === "now" && !latest ? "Calendar" : text])} open={part} onOpen={turnTo} />
      <div className="sheet" ref={sheet} role="tabpanel" id="book-page" aria-labelledby={`tab-${part}`}>{pages[part]()}</div>
      <p className="book-foot soft small">
        {`You can read your book here, but not change it. If something is wrong or missing, tell your midwife at your next visit. Bring your paper book to every visit. You stay logged in on this phone until ${new Date(login.expires).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}. Log out if you share it.`}
      </p>
    </div>
  );
}

/** The coloured tabs on the edge of the book. The arrow keys move between them. */
function Tabs({ parts, open, onOpen }) {
  const move = (event) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const at = parts.findIndex(([name]) => name === open);
    const [name] = parts[(at + step + parts.length) % parts.length];
    onOpen(name);
    document.getElementById(`tab-${name}`).focus();
  };
  return (
    <div className="book-tabs" role="tablist" aria-label="Parts of your book" onKeyDown={move}>
      {parts.map(([name, text]) => (
        <button key={name} type="button" role="tab" id={`tab-${name}`} data-part={name} aria-selected={name === open} aria-controls="book-page" tabIndex={name === open ? 0 : -1} onClick={() => onOpen(name)}>{text}</button>
      ))}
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
  const { emergency_contact: contact } = mother;
  const { fieldOf } = usePlace();
  return (
    <Section id="mothers" title="About you">
      <Filled marked={fieldOf("mothers")} items={[
        ["Date of birth", mother.date_of_birth && `${day(mother.date_of_birth)}${mother.dob_is_estimated ? " (estimated)" : ""}`],
        ["Age", mother.age, "age"],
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
      <YourSpouse spouse={mother.books.length > 0 && mother.spouse} />
    </Section>
  );
}

function YourSpouse({ spouse }) {
  if (!spouse) return null;
  return (
    <>
      <h3>Your spouse</h3>
      <Filled items={[
        ["Name", spouse.full_name], ["Age", spouse.age], ["Phone", spouse.telephone], ["Address", joined(spouse.house_address, spouse.landmark)],
        ["Education", spouse.education_level], ["Occupation", spouse.occupation],
      ]} />
    </>
  );
}

function ThisPregnancy({ book }) {
  const { booking_bmi: bmi } = book;
  const { fieldOf } = usePlace();
  return (
    <Section id="summary" title="This pregnancy">
      <Filled marked={fieldOf("summary")} items={[
        ["Baby is due", date(book.edd), "edd"],
        ["Last menstrual period", date(book.lmp_date)],
        ["Health facility", book.facility],
        ["Midwife or doctor", book.primary_health_worker],
        ["Serial number", book.register_serial_no],
        ["Registration number", book.facility_registration_no],
        ["Book issued on", date(book.book_issued_on)],
        ["Your height", withUnit(book.height_cm, "cm")],
        ["BMI at first visit", bmi && joined(Number(bmi.bmi), bmi.category), "booking_bmi"],
        ["Weight to aim for by the due date", bmi?.desired_weight_min_kg && `${Number(bmi.desired_weight_min_kg)} to ${Number(bmi.desired_weight_max_kg)} kg`],
        ["Contraception before", book.prior_contraception],
        ["Problems in this pregnancy", book.pregnancy_problems],
      ]} />
    </Section>
  );
}

const CareSoFar = ({ coc }) => (
  <Section title="Care so far">
    <Filled items={[
      ["Routine visits", coc.anc_visits], ["Malaria medicine (IPTp) doses", coc.ipt_doses], ["Tetanus-diphtheria doses", coc.td_doses],
      ["Hb tests", coc.hb_tests], ["HIV tests", coc.hiv_tests],
    ]} />
  </Section>
);

function LabResults({ results }) {
  const { mark } = usePlace();
  return (
    <Section id="lab-results" title="Lab results">
      {results.length ? (
        <>
          <ul className="lines">
            {results.map((result) => (
              <li key={result.id} className={mark("lab-results", result.id)}>
                <span>{result.test}<span className="soft small">{joined(day(result.sampled_on), result.details)}</span></span>
                <strong className={result.is_abnormal ? "red-pen" : ""}>{result.result ?? "Not back yet"}</strong>
              </li>
            ))}
          </ul>
          {results.some((result) => result.is_abnormal) && <p className="soft small">Results in red are written in red pen in the paper book. Ask your midwife what they mean for you.</p>}
        </>
      ) : <p className="soft">No results are written here yet.</p>}
    </Section>
  );
}

function Scans({ scans }) {
  const { mark } = usePlace();
  return (
    <Section id="scans" title="Scans">
      {scans.length ? scans.map((scan) => (
        <div key={scan.id} className={`entry ${mark("scans", scan.id)}`}>
          <h3>{day(scan.scanned_on)}</h3>
          <Filled items={[
            ["Age of the pregnancy", scan.gestational_age_days !== null && joined(count(Math.floor(scan.gestational_age_days / 7), "week"), count(scan.gestational_age_days % 7, "day"))],
            ["How the baby lies", scan.presentation], ["Placenta", scan.placenta_location], ["Fluid around the baby", scan.amniotic_fluid], ["Anything unusual", scan.abnormality],
          ].map(([name, value]) => [name, value || null])} />
        </div>
      )) : <p className="soft">No scans are written here yet.</p>}
    </Section>
  );
}

function Doses({ doses }) {
  return (
    <Section title="Tetanus-diphtheria vaccinations">
      {doses.length ? (
        <ul className="lines">
          {doses.map((dose) => <li key={dose.dose_no}><span>{`Dose ${dose.dose_no}`}{dose.batch_no && <span className="soft small">{`Batch ${dose.batch_no}`}</span>}</span><strong>{date(dose.given_on) || "Date not known"}</strong></li>)}
        </ul>
      ) : <p className="soft">No doses are written here yet.</p>}
    </Section>
  );
}

/** The visits from the first to the last, and the one that is chosen. */
function Visits({ visits, chosen, onChoose }) {
  const strip = useRef(null);
  const visit = visits.find((v) => v.id === chosen);
  useEffect(() => {
    // Only sideways: the page itself stays where it is
    const button = strip.current?.querySelector("[aria-pressed=true]");
    if (button) strip.current.scrollLeft = button.offsetLeft - (strip.current.clientWidth - button.offsetWidth) / 2;
  }, [chosen]);
  if (!visit) return <Section title="Antenatal visits"><p className="soft">No visits are written here yet.</p></Section>;
  return (
    <>
      <div className="strip" ref={strip} role="group" aria-label="Your visits, from the first to the last">
        {visits.map((v) => (
          <button key={v.id} type="button" aria-pressed={v === visit} onClick={() => onChoose(v.id)}>
            <strong>{day(v.visit_date)}</strong>
            <span>{joined(v.anc_no ? `Visit ${v.anc_no}` : v.visit_type, v.gestation_weeks !== null && count(v.gestation_weeks, "week"))}</span>
          </button>
        ))}
      </div>
      <Visit visit={visit} />
    </>
  );
}

function Visit({ visit }) {
  const { nutrition } = visit;
  const { fieldOf } = usePlace();
  const readings = (
    <Section id="visits" title={visit.anc_no ? `Visit ${visit.anc_no}` : `${visit.visit_type} visit`}>
      <Filled marked={fieldOf("visits", visit.id)} items={[
        ["Weight", withUnit(visit.weight_kg, "kg")],
        ["Blood pressure", visit.bp_systolic && `${visit.bp_systolic}/${visit.bp_diastolic}`, "bp_systolic"],
        ["Protein in urine", visit.urine_protein, "urine_protein"],
        ["Sugar in urine", visit.urine_sugar, "urine_sugar"],
        ["Height of the womb", withUnit(visit.fundal_height_cm, "cm")],
        ["How the baby lies", visit.presentation, "presentation"],
        ["Descent", visit.descent_fifths !== null ? `${visit.descent_fifths}/5` : null],
        ["Baby's heartbeat", withUnit(visit.fetal_heart_rate, "a minute"), "fetal_heart_rate"],
        ["Iron and folic acid", visit.ifa_days_supplied !== null ? `For ${count(visit.ifa_days_supplied, "day")}` : null],
        ["Malaria medicine (IPTp)", visit.ipt_sp_given ? `Dose ${visit.ipt_dose_no}` : "Not given"],
        ["Worm medicine", visit.dewormer_given ? "Given" : "Not given"],
        ["Mosquito net", visit.llin_supplied ? "Given" : "Not given"],
        ["Complaints or remarks", visit.complaints_remarks, "complaints_remarks"],
        ["Next visit", date(visit.next_visit_date)],
        ["Health facility", visit.facility],
        ["Seen by", visit.health_worker],
      ]} />
    </Section>
  );
  const talk = (
    <Section title="Notes and advice">
      {!visit.progress_notes.length && !nutrition && !visit.counselling.length && <p className="soft">No notes were written at this visit.</p>}
      {visit.progress_notes.map((note) => <p key={note.id} className="note">{note.note}<span className="soft small">{note.health_worker}</span></p>)}
      {nutrition && (
        <>
          <h3>Food and nutrition</h3>
          <Filled items={[["What you eat", nutrition.feeding_history], ["What was found", nutrition.analysis], ["What you agreed to do", nutrition.agreed_actions], ["Remarks", nutrition.remarks], ["Talked with", nutrition.health_worker]]} />
        </>
      )}
      {visit.counselling.length > 0 && <><h3>What you talked about</h3><ul>{visit.counselling.map((topic) => <li key={topic}>{topic}</li>)}</ul></>}
    </Section>
  );
  return <Spread left={readings} right={talk} />;
}

function History({ history }) {
  const { totals, previous_pregnancies: previous } = history;
  const { section, record, mark } = usePlace();
  // The earlier pregnancy that a danger is about is opened. It is the section then, so that the page scrolls to it.
  const isAsked = (past) => (section === "babies" ? past.delivery?.babies.some((baby) => baby.id === record) : ["pregnancies", "deliveries"].includes(section) && past.id === record);
  return (
    <Section id="history" title="Earlier pregnancies">
      <Filled items={[
        ["Pregnancies, with this one", totals.pregnancies], ["Births", totals.births],
        ["Miscarriages", totals.spontaneous_abortions], ["Induced abortions", totals.induced_abortions],
      ]} />
      {previous.map((past) => (
        <details key={past.id} className="entry" id={isAsked(past) ? section : undefined} open={isAsked(past) || undefined}>
          <summary>
            <strong>{`Pregnancy ${past.pregnancy_no}`}</strong>
            <span className="soft">{past.delivery?.babies.map((baby) => joined(baby.outcome, date(baby.outcome_date))).join("; ")}</span>
          </summary>
          <div className={mark("pregnancies", past.id)}><Filled items={[["Problems", past.pregnancy_problems]]} empty={null} /></div>
          {past.delivery && <Delivery id={past.id} delivery={past.delivery} />}
        </details>
      ))}
    </Section>
  );
}

/** id: the number of its pregnancy. */
function Delivery({ id, delivery }) {
  const { mark, fieldOf } = usePlace();
  const { labour_duration_minutes: labour } = delivery;
  return (
    <>
      <Filled marked={fieldOf("deliveries", id)} items={[
        ["Place", delivery.place],
        ["Attended by", delivery.attendant],
        ["Weeks of pregnancy", delivery.gestation_weeks, "gestation_weeks"],
        ["Length of labour", labour !== null ? joined(labour >= 60 && count(Math.floor(labour / 60), "hour"), (labour % 60 > 0 || !labour) && count(labour % 60, "minute")) : null],
        ["Anaesthesia", delivery.anaesthesia],
        ["Blood loss", withUnit(delivery.blood_loss_ml, "ml"), "blood_loss_ml"],
        ["Blood transfusion", yesNo(delivery.blood_transfusion)],
        ["Placenta", delivery.placenta_state_other || delivery.placenta_state],
        ["Placenta delivered", delivery.placenta_delivered_at && new Date(delivery.placenta_delivered_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })],
        ["Placenta removed by hand", yesNo(delivery.placenta_manual_removal)],
        ["Perineum", delivery.perineum_state],
        ["Complications", delivery.complications, "complications"],
      ]} empty={null} />
      {delivery.babies.map((baby) => (
        <div key={baby.id} className={mark("babies", baby.id)}>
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

/** The first-visit questions and examination: her own health on the left, her family and the examination on the right. */
function Health({ answers }) {
  const { mark } = usePlace();
  const categories = [...new Set(answers.map((answer) => answer.category))];
  if (!categories.length) return <Section title="Your health at the first visit"><p className="soft">Nothing is written here yet.</p></Section>;
  const list = (category) => (
    <Section key={category} title={category}>
      <ul className="lines">
        {answers.filter((answer) => answer.category === category).map((answer) => (
          <li key={answer.id} className={mark("checklist-answers", answer.id)}><span>{answer.name}{answer.details && <span className="soft small">{answer.details}</span>}</span><strong>{answer.answer}</strong></li>
        ))}
      </ul>
    </Section>
  );
  const half = Math.ceil(categories.length / 2);
  return <div id="checklist-answers"><Spread left={categories.slice(0, half).map(list)} right={categories.slice(half).map(list)} /></div>;
}

function Feeding({ book }) {
  const fed = [
    ["Last child breastfed", yesNo(book.last_child_breastfed)],
    ["Only breast milk", yesNo(book.last_child_exclusive_bf)],
    ["Only breast milk for", book.exclusive_bf_months !== null ? count(Number(book.exclusive_bf_months), "month") : null],
    ["Reason for less than 6 months", book.exclusive_bf_short_reason],
    ["Breastfed in total", book.total_bf_months !== null ? durationText(book.total_bf_months) : null],
  ];
  return fed.some(([, value]) => value) && <Section title="Feeding your last child"><Filled items={fed} /></Section>;
}
