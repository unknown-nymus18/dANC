import { useState } from "react";
import { count, day } from "../fields.js";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

// Dates are text, such as 2026-12-22, and months a number: 12 a year. So time zones cannot move a visit to another day.
const pad = (number) => String(number).padStart(2, "0");
const monthOf = (date) => Number(date.slice(0, 4)) * 12 + Number(date.slice(5, 7)) - 1;
const dateIn = (month, number) => `${Math.floor(month / 12)}-${pad((month % 12) + 1)}-${pad(number)}`;
const todayText = () => {
  const now = new Date();
  return dateIn(now.getFullYear() * 12 + now.getMonth(), now.getDate());
};

/** The days of a month in weeks from Monday, with null for the places before and after it. */
function weeksOf(month) {
  const [year, index] = [Math.floor(month / 12), month % 12];
  const before = (new Date(year, index, 1).getDay() + 6) % 7;
  const days = new Date(year, index + 1, 0).getDate();
  const places = [...Array(before).fill(null), ...Array.from({ length: days }, (_, i) => i + 1)];
  while (places.length % 7) places.push(null);
  return Array.from({ length: places.length / 7 }, (_, i) => places.slice(i * 7, i * 7 + 7));
}

/** The visits she made, and the date of her next one. onOpen gets the id of a visit that she taps. */
export default function VisitCalendar({ visits, next, onOpen }) {
  const today = todayText();
  const made = new Map(visits.map((visit) => [visit.visit_date, visit]));
  const last = visits.at(-1)?.visit_date;
  const [month, setMonth] = useState(monthOf(next || last || today));
  const months = [today, next, ...made.keys()].filter(Boolean).map(monthOf);
  const title = new Date(Math.floor(month / 12), month % 12, 1).toLocaleDateString("en-GB", { month: "long", year: "numeric" });

  const here = visits.filter((visit) => monthOf(visit.visit_date) === month);
  const nextHere = next && monthOf(next) === month;
  const nameOf = (visit) => (visit.anc_no ? `Visit ${visit.anc_no}` : `${visit.visit_type} visit`);

  const cell = (number) => {
    const date = dateIn(month, number);
    const now = date === today ? " today" : "";
    const visit = made.get(date);
    if (visit) return <button type="button" className={`came${now}`} aria-label={`${day(date)}, ${nameOf(visit)}`} onClick={() => onOpen(visit.id)}>{number}</button>;
    if (date === next) return <span className={`planned${now}`} role="img" aria-label={`${day(date)}, your next visit`}>{number}</span>;
    return <span className={now.trim()}>{number}</span>;
  };

  return (
    <section className="calendar">
      <h2>Your visits</h2>
      <div className="head">
        <button type="button" className="plain" disabled={month <= Math.min(...months)} onClick={() => setMonth(month - 1)} aria-label="Earlier month">Earlier</button>
        <h3 aria-live="polite">{title}</h3>
        <button type="button" className="plain" disabled={month >= Math.max(...months)} onClick={() => setMonth(month + 1)} aria-label="Later month">Later</button>
      </div>
      <table aria-label={title}>
        <thead><tr>{WEEKDAYS.map((name) => <th key={name} scope="col">{name}</th>)}</tr></thead>
        <tbody>
          {weeksOf(month).map((week, i) => (
            <tr key={i}>{week.map((number, j) => <td key={j} aria-current={number && dateIn(month, number) === today ? "date" : undefined}>{number && cell(number)}</td>)}</tr>
          ))}
        </tbody>
      </table>
      <p className="legend">
        <span><i className="key came" />Visit you made</span>
        <span><i className="key planned" />Next visit</span>
        <span><u>Today</u></span>
      </p>
      {here.length > 0 || nextHere ? (
        <ul className="lines">
          {here.map((visit) => <li key={visit.id}><span>{day(visit.visit_date)}</span><strong>{nameOf(visit)}{visit.gestation_weeks !== null && `, ${count(visit.gestation_weeks, "week")}`}</strong></li>)}
          {nextHere && <li><span>{day(next)}</span><strong>{next < today ? "Planned visit, this date has passed" : "Your next visit"}</strong></li>}
        </ul>
      ) : <p className="soft">No visits in this month.</p>}
    </section>
  );
}
