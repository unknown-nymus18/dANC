// The danger alerts at the top of a mother's page. The rules are in the backend, in antenatal/alerts.py.
// The MCH Record Book has abnormal results circled with a red pen, and so are the dangerous readings here.

import { api } from "../api.js";
import { useLoad } from "../context.js";
import { day } from "../fields.js";
import { placeAddress, PlaceLink } from "../place.jsx";
import Private, { isPrivate } from "./Private.jsx";

// Three hand-drawn rings, so that a column of them does not look stamped
const RINGS = [
  "M58 5C28 2 4 14 4 31c0 17 24 26 50 25 27-1 43-12 42-28C95 12 72 3 40 7",
  "M44 6C18 7 3 19 5 34c2 15 26 23 50 21 26-2 42-14 40-29C93 11 68 2 34 9",
  "M66 7C38 0 7 9 4 27c-3 18 20 30 48 29 25-1 45-11 44-27C95 14 78 6 50 5",
];
const Ring = ({ index }) => (
  <svg viewBox="0 0 100 60" preserveAspectRatio="none" aria-hidden="true"><path d={RINGS[index % RINGS.length]} /></svg>
);

/** Opens the record that the alert comes from. */
function Title({ alert, mother, current }) {
  const pregnancy = alert.pregnancy ?? current;
  let address;
  if (alert.section === "visits") address = placeAddress(`#/visits/${alert.record}`, alert);
  else if (["mothers", "pregnancies"].includes(alert.section)) address = placeAddress(`#/mothers/${mother.id}`, alert);
  else if (pregnancy) address = placeAddress(`#/pregnancies/${pregnancy}`, alert);
  else address = placeAddress(`#/mothers/${mother.id}`, { section: "pregnancies" }); // totals, without a current pregnancy
  return <PlaceLink address={address}>{alert.title}</PlaceLink>;
}
const Level = ({ alert }) => <span className="level">{alert.level === "high" ? "Danger" : "Watch"}</span>;

/** One alert as a line of a list. HIV is not named until someone asks. */
function Line({ as: Shown, alert, ...props }) {
  const line = <Shown alert={alert} {...props} />;
  if (!isPrivate(alert.title)) return line;
  return <Private wrap={(button) => <li className={alert.level}><div /><div className="meaning">A private result {button}</div><div className="when"><Level alert={alert} /></div></li>}>{line}</Private>;
}

/** The reading comes first, in a red ring when it is a danger. */
function Finding({ alert, index, ...where }) {
  const high = alert.level === "high";
  return (
    <li className={alert.level}>
      <div className="reading">
        {(alert.value || high) && <span className="mark"><b>{alert.value || "!"}</b>{high && <Ring index={index} />}</span>}
        {alert.unit && <span className="unit">{alert.unit}</span>}
      </div>
      <div className="meaning"><Title alert={alert} {...where} />{alert.detail && <p>{alert.detail}</p>}</div>
      <div className="when"><Level alert={alert} />{alert.date && <time dateTime={alert.date}>{day(alert.date)}</time>}</div>
    </li>
  );
}

/** Her history is quieter: where it comes from, then what it was. */
function Past({ alert, mother, current }) {
  const reading = [alert.value, alert.unit].filter(Boolean).join(" ");
  const source = !alert.pregnancy ? "Mother" : alert.pregnancy === current ? "First visit" : `Pregnancy ${alert.pregnancy_no}`;
  return (
    <li className={alert.level}>
      <div className="source">{source}</div>
      <div className="meaning"><Title alert={alert} mother={mother} current={current} /> {reading && <span className="figure">{reading}</span>}{alert.detail && <p>{alert.detail}</p>}</div>
      <div className="when"><Level alert={alert} /></div>
    </li>
  );
}

export default function Alerts({ mother }) {
  // Her page must still open when this fails, but nobody may think that there are no alerts
  const { alerts, not_checked: gaps, current_pregnancy: current, failed } = useLoad("alerts", () =>
    api("GET", `mothers/${mother.id}/alerts`).catch((error) => ({ failed: error.message })));
  if (failed) {
    return (
      <section className="alerts high" role="alert">
        <h2>Alerts could not be loaded</h2>
        <p>{`${failed} Check her records yourself.`}</p>
      </section>
    );
  }
  if (!alerts.length && !gaps.length && !current) return null; // nothing is recorded that could give an alert

  const now = alerts.filter((a) => a.group === "now");
  const history = alerts.filter((a) => a.group === "history");
  const serious = alerts.filter((a) => a.level === "high").length;
  const heading = serious ? `${serious} danger ${serious === 1 ? "alert" : "alerts"}` : alerts.length ? "No danger alerts, but things to watch" : "No alerts in what is recorded";
  return (
    <section className={`alerts ${serious ? "high" : alerts.length ? "watch" : "calm"}`} aria-label="Alerts">
      <h2>{heading}</h2>
      {now.length > 0 && <><h3>This pregnancy</h3><ul className="findings">{now.map((a, i) => <Line key={i} as={Finding} alert={a} index={i} mother={mother} current={current} />)}</ul></>}
      {history.length > 0 && <><h3>Her history</h3><ul className="history">{history.map((a, i) => <Line key={i} as={Past} alert={a} mother={mother} current={current} />)}</ul></>}
      {gaps.length > 0 && (
        <div className="gaps">
          <h3>Not recorded yet</h3>
          <ul>{gaps.map((gap) => <li key={gap}><span>{gap.charAt(0).toUpperCase() + gap.slice(1)}</span></li>)}</ul>
        </div>
      )}
    </section>
  );
}
