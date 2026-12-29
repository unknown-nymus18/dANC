// The pages. The part of the address after # says which one is open.

import { alertsCard } from "./alerts.js";
import { all, api, fieldsOf, login, setLogin } from "./api.js";
import { obstetricHistory } from "./history.js";
import { importCard, previousCare } from "./import.js";
import { addButton, cancelButton, card, closeDialog, h, labelled, makeForm, notice, openDialog, refresh, spouseText, table } from "./ui.js";

const LISTS = {
  facilities: ["Facilities", ["name", "facility_type", "region", "district"]],
  "health-workers": ["Health workers", ["full_name", "cadre", "facility", "telephone"]],
  "lab-tests": ["Lab tests", ["name", "code", "result_type", "unit", "options"]],
  "checklist-items": ["Checklist items", ["name", "category"]],
  "counselling-topics": ["Counselling topics", ["name", "trimesters"]],
  "bmi-categories": ["BMI categories", ["name", "bmi_from", "min_gain_kg", "max_gain_kg"]],
};

const heading = (text, ...links) => h("div", {}, links.length ? h("div", { class: "small" }, links.flatMap((l, i) => (i ? [" / ", l] : [l]))) : null, h("h1", {}, text));
const link = (href, text) => h("a", { href }, text);
const go = (address) => {
  if (location.hash === address) refresh();
  else location.hash = address;
};

// ---- logins

function loginPage() {
  const username = h("input", { name: "username", autocomplete: "username" });
  const password = h("input", { name: "password", type: "password", autocomplete: "current-password" });
  const form = makeForm(
    h("div", { class: "fields" }, labelled("username", "Username", username), labelled("password", "Password", password)),
    "Log in",
    async () => {
      const reply = await api("POST", "login", { body: { username: username.value, password: password.value } });
      setLogin({ kind: "staff", token: reply.token, name: reply.username, worker: reply.health_worker, expires: reply.expires_at });
      go("#/mothers");
    },
  );
  return [h("section", { class: "card narrow" }, h("h1", {}, "Staff login"), form, h("p", {}, link("#/mother-login", "I am a mother")))];
}

function motherLoginPage() {
  const telephone = h("input", { name: "telephone", type: "tel", autocomplete: "tel" });
  const code = h("input", { name: "code", inputMode: "numeric", autocomplete: "one-time-code", maxLength: 6 });
  const second = makeForm(h("div", { class: "fields" }, labelled("code", "6-digit code", code, "It works for 2 minutes.")), "Log in", async () => {
    const reply = await api("POST", "mother/login", { body: { telephone: telephone.value, code: code.value } });
    setLogin({ kind: "mother", token: reply.token, name: reply.mother.full_name, expires: reply.expires_at });
    go("#/me");
  });
  second.hidden = true;
  const first = makeForm(
    h("div", { class: "fields" }, labelled("telephone", "Phone number", telephone, "The number on the mother's record.")),
    "Text me a code",
    async () => {
      const reply = await api("POST", "mother/request-code", { body: { telephone: telephone.value } });
      notice(reply.detail);
      second.hidden = false;
      code.focus();
    },
  );
  return [
    h("section", { class: "card narrow" }, h("h1", {}, "Login for mothers"), first,
      h("p", { class: "small soft" }, "Testing: if the backend has an mNotify key, this sends a real, paid text. Without a key, the code is printed in the backend's terminal."),
      second, h("p", {}, link("#/login", "Staff login"))),
  ];
}

async function mePage() {
  const me = await api("GET", "mother/me");
  return [
    h("section", { class: "card narrow" }, h("h1", {}, `Hello, ${me.full_name}`),
      h("p", {}, `Your phone number: ${me.telephone}`),
      h("p", { class: "soft small" }, `Logged in until ${new Date(login.expires).toLocaleString()}. The backend does not offer mothers more than this yet.`)),
  ];
}

async function logout() {
  try {
    await api("POST", login.kind === "mother" ? "mother/logout" : "logout");
  } catch (error) {
    if (login) return notice(`Not logged out: ${error.message}`, true);
  }
  const address = login?.kind === "mother" ? "#/mother-login" : "#/login";
  setLogin(null);
  go(address);
}

// ---- mothers

async function mothersPage(query) {
  const search = query.get("search") || "";
  const input = h("input", { name: "search", type: "search", value: search });
  const form = h("form", { class: "card row", onsubmit: (e) => (e.preventDefault(), go(`#/mothers?search=${encodeURIComponent(input.value)}`)) },
    h("div", { style: "flex:1" }, labelled("search", "Find a mother", input, "Name, NHIS number, telephone, serial number or registration number")), h("button", {}, "Search"));
  return [
    heading("Mothers"), form,
    await table({
      title: search ? `Results for "${search}"` : "All mothers", path: "mothers", params: { search }, add: "Add mother",
      columns: ["full_name", "age", "telephone", "nhis_no", "district"], open: (r) => `#/mothers/${r.id}`,
      saved: (r) => go(`#/mothers/${r.id}`), empty: search ? "No mother matches." : "No mothers yet.",
    }),
  ];
}

async function motherPage(_, id) {
  const mother = await api("GET", `mothers/${id}`);
  const of = { params: { mother: id }, fixed: { mother: mother.id } };
  const next = Math.max(0, ...(await all("pregnancies", { mother: id })).map((p) => p.pregnancy_no)) + 1;
  return [
    heading(mother.full_name, link("#/mothers", "Mothers")),
    await alertsCard(mother),
    await card({ title: "Details", path: "mothers", id, record: mother, hidden: ["spouses", "emergency_contact_is_spouse", "emergency_contact_name", "emergency_contact_phone"],
      texts: mother.emergency_contact_is_spouse ? { emergency_contact: spouseText(mother) } : {}, deleted: () => go("#/mothers") }),
    await table({ title: "Pregnancies", empty: "None yet. Add the current pregnancy first, also when she has had others. Her earlier pregnancies are filled in there, under Obstetric history.", path: "pregnancies", ...of, add: "Add current pregnancy", start: { pregnancy_no: next }, columns: ["pregnancy_no", "is_registered", "pregnancy_problems"], open: (r) => `#/pregnancies/${r.id}`, saved: (r) => go(`#/pregnancies/${r.id}`) }),
    await table({ title: "Spouses", path: "spouses", ...of, add: "Add spouse", columns: ["full_name", "is_current", "telephone", "occupation"] }),
    await table({ title: "Td vaccinations", path: "td-vaccinations", ...of, add: "Add dose", columns: ["dose_no", "given_on", "batch_no"] }),
  ].filter(Boolean);
}

// ---- pregnancy

async function pregnancyPage(_, id) {
  const pregnancy = await api("GET", `pregnancies/${id}`);
  const mother = await api("GET", `mothers/${pregnancy.mother}`);
  const own = { pregnancy: pregnancy.id };
  const page = [heading(`Pregnancy ${pregnancy.pregnancy_no}`, link("#/mothers", "Mothers"), link(`#/mothers/${mother.id}`, mother.full_name))];

  const care = await previousCare(pregnancy);
  if (pregnancy.is_registered) {
    const registration = await api("GET", `registrations/${id}`);
    const of = { params: { registration: id }, fixed: { registration: pregnancy.id } };
    page.push(
      await summaryCard(id),
      care && (await importCard(pregnancy, care)),
      await card({ title: "Registration (MCH book)", path: "registrations", id, record: registration, fixed: own, hidden: ["mother"] }),
      await table({ title: "Visits", path: "visits", ...of, add: "Add visit", columns: ["visit_date", "visit_type", "anc_no", "gestation_weeks", "weight_kg", "bp_systolic", "bp_diastolic", "ipt_dose_no", "next_visit_date"], open: (r) => `#/visits/${r.id}`, saved: (r) => go(`#/visits/${r.id}`) }),
      await table({ title: "Lab results", path: "lab-results", ...of, add: "Add lab result", columns: ["test", "sampled_on", "option", "numeric_value", "is_pending", "is_abnormal"] }),
      await table({ title: "Scans", path: "scans", ...of, add: "Add scan", columns: ["scanned_on", "gestational_age_days", "presentation", "placenta_location", "abnormality"] }),
      await checklist(pregnancy.id, of),
    );
  } else {
    page.push(await missing("Registration (MCH book)", care ? `This pregnancy is not registered. ${care.note}` : "This pregnancy is not registered.", "Register pregnancy", "registrations", own, care ? { start: care.start, note: care.note } : {}));
  }
  page.splice(pregnancy.is_registered ? 2 : 1, 0, await obstetricHistory(pregnancy));

  const [delivery] = (await api("GET", "deliveries", { params: { pregnancy__mother: mother.id } })).results.filter((d) => d.pregnancy === pregnancy.id);
  if (delivery) {
    page.push(
      await card({ title: "Delivery", path: "deliveries", id, record: delivery, fixed: own, hidden: ["babies"] }),
      await table({ title: "Babies", path: "babies", params: { delivery: id }, fixed: { delivery: pregnancy.id }, add: "Add baby", columns: ["baby_no", "outcome", "outcome_date", "sex", "birth_weight_kg", "delivery_mode"] }),
    );
  } else {
    page.push(await missing("Delivery", "No birth or other outcome recorded.", "Add delivery", "deliveries", own));
  }
  return page.filter(Boolean);
}

async function missing(title, text, button, path, fixed, options = {}) {
  return h("section", { class: "card" }, h("div", { class: "head" }, h("h2", {}, title), (await fieldsOf(path)) && addButton(button, { path, fixed, ...options })), h("p", { class: "soft" }, text));
}

async function summaryCard(id) {
  const { edd, booking_bmi: bmi, coc_card: coc } = await api("GET", `registrations/${id}/summary`);
  const items = {
    "Due date": edd || "Unknown",
    "BMI at booking": bmi ? `${bmi.bmi}${bmi.category ? ` (${bmi.category})` : ""}` : "Not available",
    "Desired weight at due date": bmi?.desired_weight_min_kg ? `${bmi.desired_weight_min_kg} to ${bmi.desired_weight_max_kg} kg` : "Not available",
    "Routine visits": coc.anc_visits,
    "First visit by 12 weeks": coc.anc1_by_12_weeks ? "Yes" : "No",
    "IPTp doses": coc.ipt_doses,
    "Td doses": coc.td_doses,
    "Hb tests": coc.hb_tests,
    "HIV tests": coc.hiv_tests,
  };
  return h("section", { class: "card" }, h("div", { class: "head" }, h("h2", {}, "Summary")), h("dl", {}, Object.entries(items).map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, String(v))))));
}

/** Answers are sent as one list, which the backend saves in full or not at all. */
async function checklist(registration, of) {
  const section = await table({ title: "First-visit checklist", path: "checklist-answers", ...of, add: null, columns: ["item", "is_flagged", "details"] });
  const answered = new Set((await all("checklist-answers", { registration })).map((a) => a.item));
  const open = (await all("checklist-items")).filter((item) => !answered.has(item.id));
  if (!open.length || !(await fieldsOf("checklist-answers"))) return section;

  const ask = () => {
    const rows = open.map((item) => ({
      item,
      answer: h("select", { "aria-label": item.name }, h("option", { value: "" }, "–"), h("option", { value: "false" }, "No / normal"), h("option", { value: "true" }, "Yes / abnormal")),
      details: h("input", { "aria-label": `${item.name}: details`, placeholder: "Details" }),
    }));
    const groups = [...new Set(open.map((item) => item.category))].map((category) => [
      h("h3", {}, category.replaceAll("_", " ")),
      h("table", {}, rows.filter((r) => r.item.category === category).map((r) => h("tr", {}, h("td", {}, r.item.name), h("td", {}, r.answer), h("td", {}, r.details)))),
    ]);
    const form = makeForm(h("div", {}, groups), "Save answers", async () => {
      const body = rows.filter((r) => r.answer.value).map((r) => ({ registration, item: r.item.id, is_flagged: r.answer.value === "true", details: r.details.value || null }));
      if (!body.length) throw { data: { detail: "Answer at least one item." } };
      await api("POST", "checklist-answers", { body });
      closeDialog();
      notice("Saved");
      refresh();
    }, cancelButton());
    openDialog("First-visit checklist", form);
  };
  section.querySelector(".head").append(h("button", { type: "button", onclick: ask }, "Fill in checklist"));
  return section;
}

// ---- visits

async function visitsPage(query) {
  const names = [["next_visit_date__gte", "Next visit from"], ["next_visit_date__lte", "Next visit to"], ["visit_date__gte", "Visited from"], ["visit_date__lte", "Visited to"]];
  const params = Object.fromEntries(names.map(([name]) => [name, query.get(name) || ""]));
  const inputs = names.map(([name, text]) => labelled(name, text, h("input", { type: "date", name, value: params[name] })));
  const form = h("form", { class: "card row", onsubmit: (e) => (e.preventDefault(), go(`#/visits?${new URLSearchParams(new FormData(form))}`)) }, inputs, h("button", {}, "Filter"));
  return [heading("Visits"), form, await table({ title: "All mothers", path: "visits", params, add: null, columns: ["visit_date", "facility", "health_worker", "gestation_weeks", "next_visit_date"], open: (r) => `#/visits/${r.id}` })];
}

async function visitPage(_, id) {
  const visit = await api("GET", `visits/${id}`);
  const pregnancy = await api("GET", `pregnancies/${visit.registration}`);
  const mother = await api("GET", `mothers/${pregnancy.mother}`);
  const nutrition = (await all("nutrition-counselling", { visit__registration: visit.registration })).find((n) => n.visit === visit.id);
  const back = `#/pregnancies/${pregnancy.id}`;
  const own = { visit: visit.id };
  return [
    heading(`Visit of ${visit.visit_date}`, link("#/mothers", "Mothers"), link(`#/mothers/${mother.id}`, mother.full_name), link(back, `Pregnancy ${pregnancy.pregnancy_no}`)),
    await card({ title: "Visit", path: "visits", id, record: visit, fixed: { registration: visit.registration }, deleted: () => go(back) }),
    await table({ title: "Progress notes", path: "progress-notes", params: own, fixed: own, add: "Add note", columns: ["note", "health_worker"] }),
    nutrition
      ? await card({ title: "Nutrition counselling", path: "nutrition-counselling", id, record: nutrition, fixed: own })
      : await missing("Nutrition counselling", "None recorded at this visit.", "Add nutrition counselling", "nutrition-counselling", own),
    await counselling(visit),
  ];
}

/** Ticks added are sent as one list. A tick taken away is deleted. */
async function counselling(visit) {
  const topics = await all("counselling-topics");
  const done = new Map((await all("visit-counselling", { visit: visit.id })).map((c) => [c.topic, c.id]));
  const may = await fieldsOf("visit-counselling");
  const boxes = topics.map((topic) => ({ topic, box: h("input", { type: "checkbox", checked: done.has(topic.id), disabled: !may }) }));
  const list = boxes.map(({ topic, box }) =>
    h("label", { class: "tick" }, box, h("span", {}, topic.name, topic.trimesters.length ? h("span", { class: "soft" }, ` (trimester ${topic.trimesters.join(", ")})`) : null)));
  const section = h("section", { class: "card" }, h("div", { class: "head" }, h("h2", {}, "Counselling topics covered")));
  if (!may) section.append(...list);
  else {
    section.append(makeForm(h("div", { style: "margin-bottom:.75rem" }, list), "Save topics", async () => {
      const added = boxes.filter(({ topic, box }) => box.checked && !done.has(topic.id));
      const removed = boxes.filter(({ topic, box }) => !box.checked && done.has(topic.id));
      if (added.length) {
        const saved = await api("POST", "visit-counselling", { body: added.map(({ topic }) => ({ visit: visit.id, topic: topic.id })) });
        saved.forEach((c) => done.set(c.topic, c.id)); // so that trying again does not send them twice
      }
      for (const { topic } of removed) {
        await api("DELETE", `visit-counselling/${done.get(topic.id)}`);
        done.delete(topic.id);
      }
      notice(added.length || removed.length ? "Saved" : "Nothing changed");
    }));
  }
  return section;
}

// ---- lists

async function listPage(_, name) {
  if (!LISTS[name]) throw new Error("There is no such list.");
  const [title, columns] = LISTS[name];
  return [
    heading("Lists"),
    h("div", { class: "row" }, Object.entries(LISTS).map(([path, [text]]) => (path === name ? h("strong", {}, text) : link(`#/lists/${path}`, text)))),
    h("p", { class: "soft small", style: "margin:0" }, "Only an administrator can change these."),
    await table({ title, path: name, columns, pk: name === "bmi-categories" ? "name" : "id" }),
  ];
}

// ---- routing

const ROUTES = [
  [/^\/mothers$/, mothersPage],
  [/^\/mothers\/(\d+)$/, motherPage],
  [/^\/pregnancies\/(\d+)$/, pregnancyPage],
  [/^\/visits$/, visitsPage],
  [/^\/visits\/(\d+)$/, visitPage],
  [/^\/lists\/([a-z-]+)$/, listPage],
];

function drawNav() {
  const nav = document.getElementById("nav");
  if (!login) return nav.replaceChildren();
  const links = login.kind === "staff" ? [link("#/mothers", "Mothers"), link("#/visits", "Visits"), link("#/lists/facilities", "Lists")] : [];
  nav.replaceChildren(...links, h("span", { class: "who" }, login.name), h("button", { type: "button", class: "plain", onclick: logout }, "Log out"));
}

let latest = 0;
let shown = null;
async function route() {
  const mine = ++latest;
  const main = document.getElementById("main");
  const [path, query] = (location.hash.slice(1) || "/").split("?");
  if (document.getElementById("dialog").open) closeDialog();
  drawNav();
  main.setAttribute("aria-busy", "true");
  let page;
  try {
    if (!login) page = path === "/mother-login" ? motherLoginPage() : loginPage();
    else if (login.kind === "mother") page = await mePage();
    else {
      const [pattern, make] = ROUTES.find(([p]) => p.test(path)) || [/^/, mothersPage];
      page = await make(new URLSearchParams(query), path.match(pattern)[1]);
    }
  } catch (error) {
    page = [h("section", { class: "card" }, h("h1", {}, "This page could not be opened"), h("p", { class: "error box" }, error.message), h("button", { type: "button", onclick: refresh }, "Try again"))];
  }
  if (mine !== latest) return; // another page was opened in the meantime
  main.replaceChildren(...page);
  main.removeAttribute("aria-busy");
  if (shown !== location.hash) scrollTo(0, 0);
  shown = location.hash;
}

addEventListener("hashchange", route);
document.addEventListener("refresh", route);
document.addEventListener("login-ended", () => {
  notice("Your login has ended. Log in again.", true);
  route();
});

// ---- the list of API calls at the bottom

const SECRET = new Set(["password", "token", "code"]);
const pretty = (data) => JSON.stringify(data, (key, value) => (SECRET.has(key) && typeof value === "string" ? "***" : value), 2);
let calls = 0;
document.addEventListener("api-call", ({ detail: call }) => {
  const list = document.getElementById("log-list");
  document.getElementById("log-count").textContent = ++calls;
  const failed = call.status < 200 || call.status > 299;
  list.prepend(
    h("details", {}, h("summary", { class: failed ? "failed" : "" }, `${call.status || "no answer"} ${call.method} ${call.url} (${call.ms} ms)`),
      call.body !== undefined && h("pre", {}, `Sent: ${pretty(call.body)}`), h("pre", {}, `Reply: ${pretty(call.data)}`)));
  while (list.children.length > 60) list.lastChild.remove();
});

route();
