// The danger alerts at the top of a mother's page. The rules are in the backend, in antenatal/alerts.py.
// The MCH Record Book has abnormal results circled with a red pen, and so are the dangerous readings here.

import { api } from "./api.js";
import { h } from "./ui.js";

const SVG = "http://www.w3.org/2000/svg";
// Three hand-drawn rings, so that a column of them does not look stamped
const RINGS = [
  "M58 5C28 2 4 14 4 31c0 17 24 26 50 25 27-1 43-12 42-28C95 12 72 3 40 7",
  "M44 6C18 7 3 19 5 34c2 15 26 23 50 21 26-2 42-14 40-29C93 11 68 2 34 9",
  "M66 7C38 0 7 9 4 27c-3 18 20 30 48 29 25-1 45-11 44-27C95 14 78 6 50 5",
];

function ring(index) {
  const svg = document.createElementNS(SVG, "svg");
  const path = document.createElementNS(SVG, "path");
  svg.setAttribute("viewBox", "0 0 100 60");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", RINGS[index % RINGS.length]);
  svg.append(path);
  return svg;
}

const day = (date) => new Date(`${date}T00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

function title(alert) {
  const address = alert.visit ? `#/visits/${alert.visit}` : alert.pregnancy ? `#/pregnancies/${alert.pregnancy}` : null;
  return address ? h("a", { href: address }, alert.title) : h("strong", {}, alert.title);
}
const level = (alert) => h("span", { class: "level" }, alert.level === "high" ? "Danger" : "Watch");

/** The reading comes first, in a red ring when it is a danger. */
function finding(alert, index) {
  const high = alert.level === "high";
  return h("li", { class: alert.level },
    h("div", { class: "reading" }, (alert.value || high) && h("span", { class: "mark" }, h("b", {}, alert.value || "!"), high && ring(index)), alert.unit && h("span", { class: "unit" }, alert.unit)),
    h("div", { class: "meaning" }, title(alert), alert.detail && h("p", {}, alert.detail)),
    h("div", { class: "when" }, level(alert), alert.date && h("time", { dateTime: alert.date }, day(alert.date))));
}

/** Her history is quieter: where it comes from, then what it was. */
function past(alert, current) {
  const reading = [alert.value, alert.unit].filter(Boolean).join(" ");
  const source = !alert.pregnancy ? "Mother" : alert.pregnancy === current ? "First visit" : `Pregnancy ${alert.pregnancy_no}`;
  return h("li", { class: alert.level }, h("div", { class: "source" }, source),
    h("div", { class: "meaning" }, title(alert), " ", reading && h("span", { class: "figure" }, reading), alert.detail && h("p", {}, alert.detail)),
    h("div", { class: "when" }, level(alert)));
}

export async function alertsCard(mother) {
  let reply;
  try {
    reply = await api("GET", `mothers/${mother.id}/alerts`);
  } catch (error) {
    // Her page must still open, but nobody may think that there are no alerts
    return h("section", { class: "alerts high", role: "alert" }, h("h2", {}, "Alerts could not be loaded"), h("p", {}, `${error.message} Check her records yourself.`));
  }
  const { alerts, not_checked: gaps, current_pregnancy: current } = reply;
  if (!alerts.length && !gaps.length && !current) return null; // nothing is recorded that could give an alert
  const now = alerts.filter((a) => a.group === "now");
  const history = alerts.filter((a) => a.group === "history");
  const serious = alerts.filter((a) => a.level === "high").length;
  const heading = serious ? `${serious} danger ${serious === 1 ? "alert" : "alerts"}` : alerts.length ? "No danger alerts, but things to watch" : "No alerts in what is recorded";
  return h("section", { class: `alerts ${serious ? "high" : alerts.length ? "watch" : "calm"}`, "aria-label": "Alerts" },
    h("h2", {}, heading),
    now.length > 0 && [h("h3", {}, "This pregnancy"), h("ul", { class: "findings" }, now.map(finding))],
    history.length > 0 && [h("h3", {}, "Her history"), h("ul", { class: "history" }, history.map((a) => past(a, current)))],
    gaps.length > 0 && h("div", { class: "gaps" }, h("h3", {}, "Not recorded yet"), h("ul", {}, gaps.map((gap) => h("li", {}, h("span", {}, gap.charAt(0).toUpperCase() + gap.slice(1)))))));
}
