// How the backend's fields are named, read and filled in.

import { all } from "./api.js";

/** Which list each link field takes its choices from, and how a choice reads. */
const facility = ["facilities", (r) => [r.name, r.district].filter(Boolean).join(", ")];
const worker = ["health-workers", (r) => `${r.full_name} (${r.cadre})`];
const LINKS = {
  facility,
  added_by_facility: facility,
  referred_to_facility: facility,
  health_worker: worker,
  primary_health_worker: worker,
  attendant_worker: worker,
  item: ["checklist-items", (r) => `${r.name} (${r.category.replaceAll("_", " ")})`],
  topic: ["counselling-topics", (r) => r.name],
  test: ["lab-tests", (r) => (r.unit ? `${r.name} (${r.unit})` : r.name)],
};

/** Stored in months, but asked and shown in years and months. */
export const DURATIONS = ["total_bf_months"];

/** Outcomes without a child, for which nothing is asked about the baby. */
export const LOSS = ["miscarriage", "induced_abortion"];

export const words = (name) => (name.charAt(0).toUpperCase() + name.slice(1)).replaceAll("_", " ");
export const count = (number, unit) => `${number} ${unit}${number === 1 ? "" : "s"}`;

export function durationText(total) {
  const [years, months] = [Math.floor(total / 12), total % 12];
  if (!years) return count(months, "month");
  return `${count(years, "year")}${months ? ` ${count(months, "month")}` : ""} (${count(total, "month")})`;
}

/** A date such as 2026-12-22 as 22 Dec 2026. */
export const day = (date) => new Date(`${date}T00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

/** How a stored value reads on screen. */
export function textOf(name, value, field) {
  if (value === null || value === undefined || value === "") return "–";
  if (value === true) return "Yes";
  if (value === false) return "No";
  if (DURATIONS.includes(name)) return durationText(value);
  if (Array.isArray(value)) return value.map((v) => v.option_code ?? v.full_name ?? v).join(", ") || "–";
  if (typeof value === "object") return Object.values(value).filter(Boolean).join(", ") || "–";
  return field?.choices?.find((c) => c.value === value)?.display_name ?? String(value);
}

/** The same, for a value that can be the number of another record. That record is looked up. */
export async function lookUp(name, value, field) {
  if (typeof value === "number") {
    if (LINKS[name]) {
      const [path, label] = LINKS[name];
      const record = (await all(path)).find((r) => r.id === value);
      return record ? label(record) : `#${value}`;
    }
    if (name === "option") {
      const option = (await all("lab-tests")).flatMap((test) => test.options).find((o) => o.id === value);
      if (option) return option.option_code;
    }
  }
  return textOf(name, value, field);
}

/** The choices of every link among these fields, as [value, text]. */
export async function linkChoices(names) {
  const found = {};
  for (const name of names.filter((n) => LINKS[n])) {
    const [path, label] = LINKS[name];
    found[name] = (await all(path)).map((r) => [r.id, label(r)]);
  }
  return found;
}

export function toInput(value, field) {
  if (value === null || value === undefined) return "";
  if (field.type === "datetime") return String(value).slice(0, 16);
  if (field.type === "time") return String(value).slice(0, 5);
  return String(value);
}

export function fromInput(text, field) {
  if (text === "") return null;
  if (field.type === "boolean") return text === "true";
  return text;
}
