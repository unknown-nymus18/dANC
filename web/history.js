// The obstetric history of one pregnancy, as on page 4 of its MCH Record Book: the pregnancies before it. It is told by
// the mother, so nothing about them needs to be in the system already.

import { all, api, fieldsOf } from "./api.js";
import { cancelButton, closeDialog, control, h, labelled, makeForm, notice, openDialog, refresh, show } from "./ui.js";

const LOSS = ["miscarriage", "induced_abortion"];
const TOTALS = [["births", "births"], ["spontaneous_abortions", "spontaneous abortions"], ["induced_abortions", "induced abortions"]];
const HEADS = ["No.", "Date", "Place of birth", "Problems during pregnancy", "Weeks", "Mode of delivery", "Outcome", "Labour / postpartum complications", "Sex", "Birth weight (kg)", "Child's present health"];

export async function obstetricHistory(pregnancy) {
  const history = await api("GET", `pregnancies/${pregnancy.id}/history`);
  const fields = { delivery: (await fieldsOf("deliveries")) || {}, baby: (await fieldsOf("babies")) || {} };
  const may = (await fieldsOf("pregnancies")) && (await fieldsOf("deliveries")) && (await fieldsOf("babies"));

  const rows = [];
  for (const past of history.previous_pregnancies) {
    const delivery = past.delivery;
    if (!delivery) continue;
    for (const baby of delivery.babies.length ? delivery.babies : [{}]) {
      const cells = [
        h("a", { href: `#/pregnancies/${past.id}` }, String(past.pregnancy_no)),
        await show("outcome_date", baby.outcome_date),
        await show("place_type", delivery.place, fields.delivery.place_type),
        await show("pregnancy_problems", past.pregnancy_problems),
        await show("gestation_weeks", delivery.gestation_weeks),
        await show("delivery_mode", baby.delivery_mode, fields.baby.delivery_mode),
        await show("outcome", baby.outcome, fields.baby.outcome),
        await show("complications", delivery.complications),
        await show("sex", baby.sex, fields.baby.sex),
        await show("birth_weight_kg", baby.birth_weight_kg),
        await show("present_health", baby.present_health, fields.baby.present_health),
      ];
      rows.push(h("tr", {}, cells.map((cell) => h("td", {}, cell))));
    }
  }

  const { totals, recorded, not_recorded: unknown } = history;
  const counted = TOTALS.some(([name]) => pregnancy[name] === null);
  const over = TOTALS.filter(([name]) => recorded[name] > totals[name]).map(([name, text]) => `${recorded[name]} ${text}`);
  return h("section", { class: "card" },
    h("div", { class: "head" }, h("h2", {}, "Obstetric history"),
      may && h("div", { class: "row" },
        h("button", { type: "button", class: "plain", onclick: () => askTotals(pregnancy, totals).catch((e) => notice(e.message, true)) }, "Edit totals"),
        history.previous_pregnancies.length > 0 && h("button", { type: "button", onclick: () => importList(pregnancy, history) }, "Import previous pregnancies"),
        h("button", { type: "button", class: "plain", onclick: () => ask(pregnancy, history).catch((e) => notice(e.message, true)) }, "Add previous pregnancy"))),
    h("p", { class: "soft" }, `What came before pregnancy ${pregnancy.pregnancy_no}.`),
    h("p", {}, `Pregnancies, with this one: ${totals.pregnancies}. Births: ${totals.births}. Abortions: ${totals.spontaneous_abortions} spontaneous, ${totals.induced_abortions} induced.`),
    over.length ? h("p", { class: "error" }, `The pregnancies below include ${over.join(" and ")}, more than the totals say. Correct the totals.`) : null,
    unknown.length ? h("p", { class: "soft" }, `No details yet for pregnancy ${unknown.join(", ")}.${counted ? " Births and abortions may be too low. Ask her and use Edit totals." : ""}`) : null,
    rows.length
      ? h("div", { class: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, HEADS.map((text) => h("th", {}, text)))), h("tbody", {}, rows)))
      : h("p", { class: "soft" }, history.previous_pregnancies.length ? "The system has an earlier pregnancy without its outcome. Import it to complete it." : "No earlier pregnancies recorded. Add any earlier birth, miscarriage or abortion here, also when it happened elsewhere."));
}

/** The totals at the top of the book's page, stored on this pregnancy as the mother tells them. */
async function askTotals(pregnancy, totals) {
  const fields = await fieldsOf("pregnancies");
  const inputs = { pregnancy_no: await control("pregnancy_no", fields.pregnancy_no) };
  const boxes = [labelled("pregnancy_no", "Number of pregnancies *", inputs.pregnancy_no, "With this one, and with miscarriages and abortions")];
  inputs.pregnancy_no.value = totals.pregnancies;
  for (const [name] of TOTALS) {
    inputs[name] = await control(name, fields[name]);
    inputs[name].value = totals[name];
    boxes.push(labelled(name, fields[name].label, inputs[name], fields[name].help_text));
  }
  const send = async () => {
    const broken = Object.keys(inputs).find((name) => inputs[name].validity.badInput);
    if (broken) throw { data: { [broken]: "Finish or clear this value." } };
    const body = Object.fromEntries(Object.entries(inputs).map(([name, input]) => [name, input.value === "" ? null : Number(input.value)]));
    await api("PATCH", `pregnancies/${pregnancy.id}`, { body });
    closeDialog();
    notice("Saved");
    refresh();
  };
  openDialog("Obstetric history totals", makeForm(h("div", {},
    h("p", {}, "Fill these in as she tells you, also when she does not know the details. A box that you leave empty is counted from the pregnancies in the system."),
    h("div", { class: "fields" }, boxes)), "Save", send, cancelButton()));
}

/** What the book asks about an earlier pregnancy and the system does not have. */
function missingFrom({ delivery }) {
  if (!delivery?.babies.length) return ["how it ended"];
  const missing = [];
  if (!delivery.place) missing.push("place of birth");
  if (delivery.gestation_weeks === null) missing.push("weeks of pregnancy");
  const asked = { outcome_date: "date", delivery_mode: "mode of delivery", sex: "sex", birth_weight_kg: "birth weight", present_health: "child's present health" };
  for (const [name, text] of Object.entries(asked)) {
    const about = delivery.babies.filter((b) => name === "outcome_date" || !LOSS.includes(b.outcome));
    if (about.some((b) => b[name] === null)) missing.push(text);
  }
  return missing;
}

/** Every earlier pregnancy, with what is missing and a button to complete it. */
function importList(pregnancy, history) {
  const open = (past) => ask(pregnancy, history, past).catch((e) => (closeDialog(), notice(e.message, true)));
  const known = new Map(history.previous_pregnancies.map((p) => [p.pregnancy_no, p]));
  const rows = Array.from({ length: pregnancy.pregnancy_no - 1 }, (_, i) => i + 1).map((number) => {
    const past = known.get(number);
    const missing = past ? missingFrom(past) : [];
    const text = !past ? "Not in the system." : missing.length ? `Missing: ${missing.join(", ")}.` : "Complete, and in the history.";
    return h("tr", {}, h("td", {}, `Pregnancy ${number}`), h("td", {}, text),
      h("td", { class: "actions" }, h("button", { type: "button", class: missing.length || !past ? "" : "plain", onclick: () => open(past) }, !past ? "Add" : missing.length ? "Import and complete" : "Review")));
  });
  openDialog("Import previous pregnancies", h("div", {},
    h("p", {}, "What the system knows is filled in for you. Ask the mother for the rest."),
    h("table", {}, h("tbody", {}, rows)), h("div", { class: "row" }, cancelButton())));
}

/** What the record of an earlier pregnancy says, to help fill in its problems and complications. */
async function facts(past) {
  if (!past.is_registered) return [];
  const params = { registration: past.id };
  const registration = await api("GET", `registrations/${past.id}`);
  const visits = await all("visits", params);
  const results = await all("lab-results", params);
  const tests = await all("lab-tests");
  const notes = await all("progress-notes", { visit__registration: past.id });
  const found = [];
  if (registration.edd) found.push(`Due date: ${registration.edd}`);
  const last = [...visits].sort((a, b) => b.visit_date.localeCompare(a.visit_date))[0];
  if (last) found.push(`Last visit: ${last.visit_date}${last.gestation_weeks === null ? "" : `, at ${last.gestation_weeks} weeks`}`);
  for (const v of visits.filter((v) => v.bp_systolic >= 140 || v.bp_diastolic >= 90)) found.push(`High blood pressure on ${v.visit_date}: ${v.bp_systolic}/${v.bp_diastolic}`);
  for (const r of results.filter((r) => r.is_abnormal)) {
    const test = tests.find((t) => t.id === r.test);
    const value = r.numeric_value ?? test?.options.find((o) => o.id === r.option)?.option_code.replaceAll("_", " ");
    found.push(`${test?.name} on ${r.sampled_on}: ${value}${test?.unit ? ` ${test.unit}` : ""}`);
  }
  for (const v of visits.filter((v) => v.complaints_remarks)) found.push(`Complaints or remarks on ${v.visit_date}: ${v.complaints_remarks}`);
  for (const n of notes) found.push(`Note on ${visits.find((v) => v.id === n.visit)?.visit_date}: ${n.note}`);
  if (past.delivery?.blood_loss_ml) found.push(`Blood loss at delivery: ${past.delivery.blood_loss_ml} ml`);
  return found;
}

/** The form for one earlier pregnancy: a new one, or `past` to complete one that is in the system. */
async function ask(pregnancy, history, past = null) {
  const [ofPregnancy, ofDelivery, ofBaby] = [await fieldsOf("pregnancies"), await fieldsOf("deliveries"), await fieldsOf("babies")];
  const parts = { top: {}, delivery: {}, babies: [] };

  const box = async (store, name, field, text, help, id = name) => labelled(id, text, (store[name] = await control(name, field)), help);

  // The first number that is free. When there is none, she had one more than she said and this pregnancy moves up.
  const taken = new Set(history.previous_pregnancies.map((p) => p.pregnancy_no));
  let number = 1;
  while (taken.has(number)) number++;

  const known = past ? await facts(past) : [];
  const place_known = past?.delivery?.facility; // a listed facility already says what kind of place it is
  const shared = [
    !past && await box(parts.top, "pregnancy_no", ofPregnancy.pregnancy_no, "Which pregnancy was it? *", `1 for her first, 2 for her second. If you give ${pregnancy.pregnancy_no}, this pregnancy becomes number ${pregnancy.pregnancy_no + 1}.`),
    await box(parts, "date", ofBaby.outcome_date, "Date of delivery or loss", "Leave empty when she does not know it.", "outcome_date"),
    !place_known && await box(parts.delivery, "place_type", ofDelivery.place_type, "Place of birth"),
    !place_known && await box(parts.delivery, "place_other", ofDelivery.place_other, "Which other place?"),
    await box(parts.delivery, "reported_gestation_weeks", ofDelivery.reported_gestation_weeks, "Weeks of pregnancy at birth or loss", past?.is_registered ? "Worked out from the due date when the date of birth is filled in." : null),
    await box(parts.top, "pregnancy_problems", ofPregnancy.pregnancy_problems, "Problems during pregnancy", "For example PIH or APH"),
    await box(parts.delivery, "complications", ofDelivery.complications, "Labour or postpartum complications", "For example prolonged labour or PPH"),
  ];
  // What is filled in at first is remembered, so that completing a pregnancy only sends what was changed
  const fill = (inputs, record) => {
    for (const [name, input] of Object.entries(inputs)) input.value = input.first = String(record?.[name] ?? "");
  };
  fill(parts.top, past || { pregnancy_no: number });
  fill(parts.delivery, past?.delivery);
  const babies = past?.delivery?.babies || [];
  fill({ outcome_date: parts.date }, babies[0]);

  const other = parts.delivery.place_other;
  if (other) {
    const place = () => (other.parentElement.hidden = parts.delivery.place_type.value !== "other");
    parts.delivery.place_type.addEventListener("change", place);
    place();
  }

  const list = h("div");
  const names = [["outcome", "Outcome *"], ["delivery_mode", "Mode of delivery"], ["sex", "Sex"], ["birth_weight_kg", "Birth weight (kg)"], ["present_health", "Child's present health"]];
  async function addBaby() {
    const index = parts.babies.length;
    const inputs = {};
    parts.babies.push(inputs);
    const boxes = [];
    for (const [name, text] of names) boxes.push(await box(inputs, name, ofBaby[name], text, null, `${name}-${index}`));
    const update = () => {
      for (const name of ["sex", "birth_weight_kg", "present_health"]) inputs[name].parentElement.hidden = LOSS.includes(inputs.outcome.value);
    };
    inputs.outcome.addEventListener("change", update);
    fill(inputs, babies[index]);
    update();
    const remove = index > 0 && index >= babies.length && h("button", { type: "button", class: "plain", onclick: () => (parts.babies.pop(), group.remove(), buttons()) }, "Remove");
    const group = h("div", { class: "baby" }, h("div", { class: "head" }, h("h3", {}, index ? `Baby ${index + 1}` : "Baby or outcome"), remove), h("div", { class: "fields" }, boxes));
    list.append(group);
    buttons();
  }
  const more = h("button", { type: "button", class: "plain", onclick: addBaby }, "Add another baby (twins or more)");
  function buttons() {
    more.hidden = parts.babies.length >= 10;
    // Only the last baby can be removed, so that the others keep their numbers
    list.querySelectorAll(".baby .head button").forEach((b, i, bs) => (b.hidden = i < bs.length - 1));
  }
  do await addBaby();
  while (parts.babies.length < babies.length);

  const changed = (inputs) => Object.fromEntries(Object.entries(inputs)
    .map(([name, i]) => [name, name === "place_other" && i.parentElement.hidden ? "" : i.value, i])
    .filter(([, value, i]) => value !== i.first && (!i.parentElement.hidden || value === "")).map(([name, value]) => [name, value || null]));
  const filled = (inputs) => Object.fromEntries(Object.entries(inputs).filter(([, i]) => !i.parentElement.hidden && i.value !== "").map(([name, i]) => [name, i.value]));
  const send = async (form) => {
    const broken = [...form.querySelectorAll("input")].find((i) => !i.parentElement.hidden && i.validity.badInput);
    if (broken) throw { data: { [broken.id.replace("field-", "")]: "Finish or clear this value." } };
    const date = parts.date.value ? { outcome_date: parts.date.value } : {};
    const body = past
      ? {
          pregnancy: past.id, ...changed(parts.top), delivery: changed(parts.delivery),
          babies: parts.babies.map((b, i) => (i < babies.length
            ? { ...changed(b), ...(b.outcome.value ? { outcome: b.outcome.value } : {}), ...(parts.date.value === parts.date.first ? {} : { outcome_date: parts.date.value || null }) }
            : { ...filled(b), ...date })),
        }
      : { ...filled(parts.top), delivery: filled(parts.delivery), babies: parts.babies.map((b) => ({ ...filled(b), ...date })) };
    try {
      await api("POST", `pregnancies/${pregnancy.id}/history`, { body });
    } catch (error) {
      throw { message: error.message, data: byField(error.data) };
    }
    closeDialog();
    notice(past ? "Imported" : "Saved");
    refresh();
  };
  const from = known.length > 0 && h("details", { open: true }, h("summary", {}, `From her record of pregnancy ${past.pregnancy_no}`), h("ul", {}, known.map((text) => h("li", {}, text))));
  openDialog(past ? `Import pregnancy ${past.pregnancy_no}` : "Add previous pregnancy", makeForm(h("div", {}, from, h("div", { class: "fields" }, shared), list, h("p", {}, more)), "Save", send, cancelButton()));
}

/** The backend files errors under delivery and babies. Give each the name of its box in the form. */
function byField(data) {
  if (!data || typeof data !== "object" || Array.isArray(data)) return data;
  const { delivery, babies, ...errors } = data;
  if (delivery) Object.assign(errors, delivery);
  // Per baby, under its place in the list: { 1: { outcome: [...] } }
  for (const [i, baby] of Object.entries(babies || {})) {
    if (!/^\d+$/.test(i) || typeof baby !== "object") {
      errors.babies = babies; // about the list as a whole
      break;
    }
    for (const [name, text] of Object.entries(baby)) {
      errors[name === "outcome_date" ? name : name === "non_field_errors" ? `Baby ${Number(i) + 1}` : `${name}-${i}`] = text;
    }
  }
  return errors;
}
