// What the mother should know about dangers, in words for her. They come from antenatal/mother_dangers.py.

import { day } from "../fields.js";
import { placeAddress, PlaceLink } from "../place.jsx";

// Shown always, because a danger can start at home, after the last visit
const SIGNS = [
  "Bleeding from the vagina", "A very bad headache, or you cannot see clearly", "Fits (convulsions) or fainting",
  "Swelling of your face or hands", "Fever", "Strong pain in your belly, or contractions before your time",
  "Water leaking from the vagina", "Your baby moves less, or not at all", "Trouble breathing",
];

/** The book that the danger is written in, opened there. Empty when it is in none of them. */
function addressOf(danger, books) {
  const { section, pregnancy } = danger;
  const [latest] = books;
  if (section === "mothers") return placeAddress(latest ? `#/me/${latest.id}` : "#/", danger);
  if (!latest) return null;
  const earlier = latest.history.previous_pregnancies.some((past) => past.id === pregnancy);
  if (section === "history" || (["pregnancies", "deliveries", "babies"].includes(section) && earlier)) return placeAddress(`#/me/${latest.id}`, danger);
  return books.some((book) => book.id === pregnancy) ? placeAddress(`#/me/${pregnancy}`, danger) : null;
}

function Danger({ danger, books, plain }) {
  const address = addressOf(danger, books);
  const reading = [danger.value, danger.unit].filter(Boolean).join(" ");
  return (
    <li className={plain ? "" : danger.level}>
      {reading && <span className="value">{reading}</span>}
      <strong>{address ? <PlaceLink address={address}>{danger.title}</PlaceLink> : danger.title}</strong>
      {danger.text && <p>{danger.text}</p>}
      {danger.date && <p className="small">{day(danger.date)}</p>}
    </li>
  );
}

export default function Dangers({ dangers, books }) {
  const now = dangers.filter((danger) => danger.group === "now");
  const history = dangers.filter((danger) => danger.group === "history");
  const serious = now.filter((danger) => danger.level === "danger").length;
  const heading = serious ? `${serious} ${serious === 1 ? "danger" : "dangers"} in this pregnancy` : now.length ? "Things to watch in this pregnancy" : "Dangers";
  return (
    <section className={`dangers ${serious ? "high" : ""}`} aria-label="Dangers">
      <h2>{heading}</h2>
      {serious > 0 && <p><strong>If nobody has treated you for this or told you what to do, go to the health facility today.</strong></p>}
      {now.length > 0
        ? <ul>{now.map((danger, i) => <Danger key={i} danger={danger} books={books} />)}</ul>
        : <p>No dangers in this pregnancy are written in your book. If you feel unwell, do not wait for your next visit.</p>}
      {history.length > 0 && (
        <details>
          <summary>{`Why you may need extra care (${history.length})`}</summary>
          <ul>{history.map((danger, i) => <Danger key={i} danger={danger} books={books} plain />)}</ul>
        </details>
      )}
      <details>
        <summary>When to go to the health facility at once</summary>
        <ul className="signs">{SIGNS.map((sign) => <li key={sign}>{sign}</li>)}</ul>
      </details>
    </section>
  );
}
