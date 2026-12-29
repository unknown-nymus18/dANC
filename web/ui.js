// Building blocks: elements, forms made from the backend's field descriptions, tables and record cards.

import { all, api, fieldsOf, flatten } from "./api.js";

/** Make an element. Text is always added as text, so patient data can never run as HTML. */
export function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name === "class") node.className = value;
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name in node) node[name] = value;
    else node.setAttribute(name, value);
  }
  node.append(...children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

let hide;
export function notice(text, bad = false) {
  const box = document.getElementById("notice");
  box.textContent = text;
  box.className = bad ? "bad" : "";
  box.hidden = false;
  clearTimeout(hide);
  hide = setTimeout(() => (box.hidden = true), bad ? 9000 : 3000);
}

export const refresh = () => document.dispatchEvent(new CustomEvent("refresh"));

/** Which list each link field takes its choices from, and how a choice reads. */
const facility = ["facilities", (r) => [r.name, r.district].filter(Boolean).join(", ")];
const worker = ["health-workers", (r) => `${r.full_name} (${r.cadre})`];
const LINKS = {
  facility,
  referred_to_facility: facility,
  health_worker: worker,
  primary_health_worker: worker,
  attendant_worker: worker,
  item: ["checklist-items", (r) => `${r.name} (${r.category.replaceAll("_", " ")})`],
  topic: ["counselling-topics", (r) => r.name],
  test: ["lab-tests", (r) => (r.unit ? `${r.name} (${r.unit})` : r.name)],
};

const words = (name) => (name.charAt(0).toUpperCase() + name.slice(1)).replaceAll("_", " ");

/** Stored in months, but asked and shown in years and months. */
const DURATIONS = ["total_bf_months"];
const count = (number, unit) => `${number} ${unit}${number === 1 ? "" : "s"}`;
function durationText(total) {
  const [years, months] = [Math.floor(total / 12), total % 12];
  if (!years) return count(months, "month");
  return `${count(years, "year")}${months ? ` ${count(months, "month")}` : ""} (${count(total, "month")})`;
}

/** How a stored value reads on screen. */
export async function show(name, value, field) {
  if (value === null || value === undefined || value === "") return "–";
  if (value === true) return "Yes";
  if (value === false) return "No";
  if (DURATIONS.includes(name)) return durationText(value);
  if (LINKS[name]) {
    const [path, label] = LINKS[name];
    const record = (await all(path)).find((r) => r.id === value);
    return record ? label(record) : `#${value}`;
  }
  if (name === "option") {
    for (const test of await all("lab-tests")) {
      const option = test.options.find((o) => o.id === value);
      if (option) return option.option_code;
    }
  }
  if (Array.isArray(value)) return value.map((v) => v.option_code ?? v.full_name ?? v).join(", ") || "–";
  if (typeof value === "object") return Object.values(value).filter(Boolean).join(", ") || "–";
  return field?.choices?.find((c) => c.value === value)?.display_name ?? String(value);
}

// ---- forms

const select = (props, choices) =>
  h("select", props, h("option", { value: "" }, "–"), choices.map(([value, text]) => h("option", { value }, text)));

export async function control(name, field) {
  if (LINKS[name]) {
    const [path, label] = LINKS[name];
    return select({ name }, (await all(path)).map((r) => [r.id, label(r)]));
  }
  if (name === "option") return select({ name }, []);
  if (field.choices) return select({ name }, field.choices.map((c) => [c.value, c.display_name]));
  if (field.type === "boolean") return select({ name }, [["true", "Yes"], ["false", "No"]]);
  const type = { date: "date", datetime: "datetime-local", time: "time", integer: "number", decimal: "number" }[field.type];
  if (type) return h("input", { name, type, ...(type === "number" ? { step: "any" } : {}) });
  return field.max_length ? h("input", { name, maxLength: field.max_length }) : h("textarea", { name, rows: 2 });
}

function toInput(value, field) {
  if (value === null || value === undefined) return "";
  if (field.type === "datetime") return String(value).slice(0, 16);
  if (field.type === "time") return String(value).slice(0, 5);
  return String(value);
}

function fromInput(text, field) {
  if (text === "") return null;
  if (field.type === "boolean") return text === "true";
  return text;
}

/** Put each message next to its field, and the rest at the top. */
function showErrors(form, error) {
  form.querySelectorAll(".error").forEach((e) => ((e.textContent = ""), (e.hidden = true)));
  const rest = [];
  const data = error.data;
  if (data && typeof data === "object" && !Array.isArray(data)) {
    for (const [name, messages] of Object.entries(data)) {
      const place = form.querySelector(`[data-error="${name}"]`);
      const text = flatten(messages);
      if (place) {
        place.textContent = text;
        place.hidden = false;
      } else rest.push(["non_field_errors", "__all__", "detail"].includes(name) ? text : `${name}: ${text}`);
    }
  } else rest.push(error.message);
  if (rest.length) {
    const box = form.querySelector(".error.box");
    box.textContent = rest.join("\n");
    box.hidden = false;
  }
  form.querySelector(".error:not([hidden])")?.scrollIntoView({ block: "nearest" });
}

/** A form element whose button waits for `send`, and which shows what the backend refuses. */
export function makeForm(content, button, send, extra = null) {
  const submit = h("button", {}, button);
  const form = h("form", { noValidate: true }, h("p", { class: "error box", hidden: true, role: "alert" }), content, h("div", { class: "row" }, submit, extra));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    submit.disabled = true;
    try {
      await send(form);
    } catch (error) {
      showErrors(form, error);
    } finally {
      submit.disabled = false;
    }
  });
  return form;
}

export function labelled(name, text, input, help) {
  input.id = `field-${name}`;
  return h("div", {}, h("label", { htmlFor: input.id }, text), input, help && h("div", { class: "help" }, help), h("div", { class: "error", "data-error": name, hidden: true, role: "alert" }));
}

export function openDialog(title, form) {
  const dialog = document.getElementById("dialog");
  dialog.replaceChildren(h("h2", {}, title), form);
  dialog.showModal();
}
export const closeDialog = () => document.getElementById("dialog").close();
export const cancelButton = () => h("button", { type: "button", class: "plain", onclick: closeDialog }, "Cancel");

/** Who the emergency contact is, in words, when it is the spouse. */
export function spouseText(mother) {
  const spouse = mother?.spouses?.find((s) => s.is_current);
  if (!spouse) return "The spouse, but no current spouse is recorded yet. Add one under Spouses on the mother's page.";
  return `${spouse.full_name} (spouse), ${spouse.telephone || "no phone number recorded"}`;
}

/** When the contact is the spouse, show the spouse in place of the boxes for typing a name and number. */
function spouseContact(inputs, mother) {
  const choice = inputs.emergency_contact_is_spouse;
  const typed = [inputs.emergency_contact_name, inputs.emergency_contact_phone];
  const kept = typed.map(() => "");
  const spouse = h("div", { class: "spouse-contact", role: "status" });
  choice.parentElement.append(spouse);
  const update = () => {
    const isSpouse = choice.value === "true";
    typed.forEach((input, i) => {
      // The backend refuses a typed contact next to the spouse. Kept here in case the choice is changed back.
      if (isSpouse && input.value) [kept[i], input.value] = [input.value, ""];
      else if (!isSpouse && !input.value) [input.value, kept[i]] = [kept[i], ""];
      input.parentElement.hidden = isSpouse;
    });
    spouse.hidden = !isSpouse;
    spouse.textContent = isSpouse ? spouseText(mother) : "";
  };
  choice.addEventListener("change", update);
  update();
}

/** Ask for years and months in place of the total. The box for the total stays, hidden, and is what gets saved. */
function yearsAndMonths(total) {
  const part = (unit) => h("input", { type: "number", min: 0, step: 1, inputMode: "numeric", id: `${total.id}-${unit}` });
  const [years, months] = [part("years"), part("months")];
  const sum = h("div", { class: "help", role: "status" });
  const tell = () => (sum.textContent = /^\d+$/.test(total.value) ? `Saved as ${count(Number(total.value), "month")}` : "");
  if (total.value !== "") [years.value, months.value] = [Math.floor(total.value / 12), total.value % 12];
  const update = () => {
    const boxes = [years, months];
    // Anything but whole numbers is passed on as text, so that the backend refuses it at this field.
    if (boxes.some((box) => box.validity.badInput || !/^\d*$/.test(box.value))) total.value = "not a whole number";
    else total.value = boxes.every((box) => box.value === "") ? "" : Number(years.value) * 12 + Number(months.value);
    tell();
  };
  const label = total.parentElement.querySelector("label");
  label.id = `${total.id}-label`;
  label.htmlFor = years.id;
  total.type = "hidden";
  total.after(
    h("div", { class: "duration", role: "group", "aria-labelledby": label.id, oninput: update },
      h("label", {}, years, "years"), h("label", {}, months, "months")),
    sum,
  );
  tell();
}

/**
 * Add or edit a record. `fixed` holds the links that the page already knows, such as the mother.
 * `start` fills in a new record's boxes, to be checked before saving, and `note` says where that came from.
 */
async function editRecord({ title, path, id, record, fixed = {}, start = {}, note, saved }) {
  const fields = Object.entries(await fieldsOf(path)).filter(([name, f]) => !f.read_only && !(name in fixed));
  const inputs = {};
  const before = {};
  const boxes = [];
  for (const [name, field] of fields) {
    const input = (inputs[name] = await control(name, field));
    boxes.push(labelled(name, field.label + (field.required ? " *" : ""), input, field.help_text));
  }
  if (inputs.test && inputs.option) {
    // The possible results depend on the test
    const tests = await all("lab-tests");
    const fill = () => {
      const options = tests.find((t) => String(t.id) === inputs.test.value)?.options || [];
      inputs.option.replaceChildren(h("option", { value: "" }, "–"), ...options.map((o) => h("option", { value: o.id }, o.option_code)));
    };
    inputs.test.addEventListener("change", fill);
    inputs.test.value = toInput(record?.test, {});
    fill();
  }
  for (const [name, field] of fields) {
    if (record) inputs[name].value = toInput(record[name], field);
    else if (name in start) inputs[name].value = toInput(start[name], field);
    before[name] = inputs[name].value;
  }
  if (inputs.emergency_contact_is_spouse) spouseContact(inputs, record);
  for (const name of DURATIONS) if (inputs[name]) yearsAndMonths(inputs[name]);

  const send = async () => {
    const body = record ? {} : { ...fixed };
    for (const [name, field] of fields) {
      const text = inputs[name].value;
      if (inputs[name].validity.badInput) throw { data: { [name]: "Finish or clear this value." } };
      if (record ? text !== before[name] : text !== "") body[name] = fromInput(text, field);
    }
    const reply = await api(record ? "PATCH" : "POST", record ? `${path}/${encodeURIComponent(id)}` : path, { body });
    closeDialog();
    notice("Saved");
    if (saved) saved(reply);
    else refresh();
  };
  openDialog(title, makeForm(h("div", {}, note && h("p", { class: "soft" }, note), h("div", { class: "fields" }, boxes)), "Save", send, cancelButton()));
}

const attempt = (action) => async () => {
  try {
    await action();
  } catch (error) {
    notice(error.message, true);
  }
};

export const addButton = (text, options) =>
  h("button", { type: "button", onclick: attempt(() => editRecord({ title: text, ...options })) }, text);

const editButton = (options) =>
  h("button", { type: "button", class: "plain", onclick: attempt(() => editRecord({ title: "Edit", ...options })) }, "Edit");

const deleteButton = (path, id, after = refresh) =>
  h("button", {
    type: "button",
    class: "danger",
    onclick: attempt(async () => {
      if (!confirm("Delete this record?")) return;
      const address = `${path}/${encodeURIComponent(id)}`;
      try {
        await api("DELETE", address);
      } catch (error) {
        const { records, total } = error.data || {};
        if (!records) throw error;
        const list = Object.entries(records).map(([name, count]) => `${count} × ${name}`).join("\n");
        if (!confirm(`This also deletes:\n\n${list}\n\nThis cannot be undone here. Delete everything listed?`)) return;
        await api("DELETE", address, { params: { with_records: total } });
      }
      notice("Deleted");
      after();
    }),
  }, "Delete");

// ---- tables and cards

/**
 * A table of records with paging, and buttons to add, edit and delete.
 * columns: names of fields. open: gives the address of a record's own page.
 */
export async function table({ title, path, params = {}, columns, fixed = {}, pk = "id", open, add = "Add", start, saved, empty = "Nothing here yet." }) {
  const fields = await fieldsOf(path);
  const body = h("div");
  async function load(page) {
    const reply = await api("GET", path, { params: { ...params, page } });
    const rows = [];
    for (const record of reply.results) {
      const cells = [];
      for (const [i, name] of columns.entries()) {
        const text = await show(name, record[name], fields?.[name]);
        cells.push(h("td", {}, open && i === 0 ? h("a", { href: open(record) }, text) : text));
      }
      const id = record[pk];
      cells.push(h("td", { class: "actions" }, fields && [editButton({ path, id, record, fixed }), " ", deleteButton(path, id)]));
      rows.push(h("tr", {}, cells));
    }
    const heads = columns.map((name) => h("th", {}, fields?.[name]?.label || words(name)));
    const go = (text, to, on) =>
      h("button", { type: "button", class: "plain", disabled: !on, onclick: attempt(() => load(to)) }, text);
    body.replaceChildren(
      rows.length
        ? h("div", { class: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, heads, h("th"))), h("tbody", {}, rows)))
        : h("p", { class: "soft" }, empty),
    );
    if (reply.next || reply.previous) {
      body.append(h("div", { class: "row" }, go("Previous", page - 1, reply.previous), go("Next", page + 1, reply.next), h("span", { class: "soft" }, `Page ${page}, ${reply.count} in total`)));
    }
  }
  await load(1);
  return h("section", { class: "card" }, h("div", { class: "head" }, h("h2", {}, title), fields && add && addButton(add, { path, fixed, start, saved })), body);
}

/** One record with all its values. texts: what to show for a field in place of its value. */
export async function card({ title, path, id, record, fixed = {}, hidden = [], texts = {}, deleted }) {
  const fields = await fieldsOf(path);
  const items = [];
  for (const [name, value] of Object.entries(record)) {
    if (name === "id" || name in fixed || hidden.includes(name) || value === null) continue;
    items.push(h("div", {}, h("dt", {}, fields?.[name]?.label || words(name)), h("dd", {}, texts[name] ?? (await show(name, value, fields?.[name])))));
  }
  return h("section", { class: "card" },
    h("div", { class: "head" }, h("h2", {}, title), fields && h("div", { class: "row" }, editButton({ path, id, record, fixed }), deleteButton(path, id, deleted))),
    items.length ? h("dl", {}, items) : h("p", { class: "soft" }, "No details filled in."));
}
