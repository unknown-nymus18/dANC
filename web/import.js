// Taking over what is still true from the mother's previous pregnancy in the system. Everything is shown first, so that
// the health worker can check it with her. Tests that are repeated in every pregnancy are never taken over.

import { all, api, fieldsOf } from "./api.js";
import { cancelButton, closeDialog, h, makeForm, notice, openDialog, refresh } from "./ui.js";

const LOSS = ["miscarriage", "induced_abortion"];
const LASTING_TESTS = ["BLOOD_GROUP", "RH", "SICKLING", "G6PD"];
const SAME = ["facility", "primary_health_worker", "height_cm"];
const FEEDING = ["last_child_breastfed", "last_child_exclusive_bf", "exclusive_bf_months", "exclusive_bf_short_reason", "total_bf_months"];

/** The last pregnancy before this one that was cared for in the system, or null. */
export async function previousCare(pregnancy) {
  const earlier = (await all("pregnancies", { mother: pregnancy.mother })).filter((p) => p.pregnancy_no < pregnancy.pregnancy_no);
  const from = earlier.filter((p) => p.is_registered).sort((a, b) => b.pregnancy_no - a.pregnancy_no)[0];
  if (!from) return null;
  const registration = await api("GET", `registrations/${from.id}`);
  const deliveries = await all("deliveries", { pregnancy__mother: pregnancy.mother });

  // The answers on infant feeding are about the last child. They only still hold when no child was born since.
  const since = Array.from({ length: pregnancy.pregnancy_no - from.pregnancy_no }, (_, i) => from.pregnancy_no + i);
  const allLost = since.every((number) => {
    const p = earlier.find((e) => e.pregnancy_no === number);
    const babies = deliveries.find((d) => d.pregnancy === p?.id)?.babies || [];
    return babies.length > 0 && babies.every((b) => LOSS.includes(b.outcome));
  });
  const names = allLost ? [...SAME, ...FEEDING] : SAME;
  const start = Object.fromEntries(names.filter((name) => registration[name] !== null).map((name) => [name, registration[name]]));
  const ended = deliveries.some((d) => d.pregnancy === from.id);
  const note = [
    `Facility, midwife or doctor and height are filled in from pregnancy ${from.pregnancy_no}. Check them before you save.`,
    allLost ? "Infant feeding is also filled in, because no child was born since." : "Ask about the feeding of her last child.",
    ended ? "" : `How pregnancy ${from.pregnancy_no} ended is not recorded yet. Add its delivery too.`,
  ].filter(Boolean).join(" ");
  return { from, start, note };
}

/** The card with the import button, or null when there is nothing left to take over. */
export async function importCard(pregnancy, { from }) {
  if (!(await fieldsOf("checklist-answers")) || !(await fieldsOf("lab-results"))) return null;
  const [items, tests] = [await all("checklist-items"), await all("lab-tests")];
  const [oldAnswers, answers] = [await all("checklist-answers", { registration: from.id }), await all("checklist-answers", { registration: pregnancy.id })];
  const [oldResults, results] = [await all("lab-results", { registration: from.id }), await all("lab-results", { registration: pregnancy.id })];
  const testOf = (result) => tests.find((t) => t.id === result.test);

  const history = items
    .filter((item) => item.category !== "physical_exam" && !answers.some((a) => a.item === item.id))
    .map((item) => ({ item, old: oldAnswers.find((a) => a.item === item.id) }))
    .filter(({ item, old }) => old && (item.name !== "HIV infection" || old.is_flagged)); // a negative HIV status can change
  const lasting = LASTING_TESTS.filter((code) => !results.some((r) => testOf(r)?.code === code))
    .map((code) => oldResults.filter((r) => testOf(r)?.code === code && !r.is_pending).sort((a, b) => b.sampled_on.localeCompare(a.sampled_on))[0])
    .filter(Boolean);
  if (!history.length && !lasting.length) return null;

  const what = [history.length && `${history.length} history answers`, lasting.length && `${lasting.length} lab results that do not change`].filter(Boolean).join(" and ");
  return h("section", { class: "card" },
    h("div", { class: "head" }, h("h2", {}, `Import from pregnancy ${from.pregnancy_no}`), h("button", { type: "button", onclick: () => ask(pregnancy, from, history, lasting, testOf) }, "Review and import")),
    h("p", { class: "soft" }, `${what} can be taken over.`));
}

function ask(pregnancy, from, history, lasting, testOf) {
  const rows = history.map(({ item, old }) => ({
    item,
    answer: h("select", { "aria-label": item.name }, [["", "Do not import"], ["false", "No"], ["true", "Yes"]].map(([value, text]) => h("option", { value }, text))),
    details: h("input", { "aria-label": `${item.name}: details`, placeholder: "Details", value: old.details || "" }),
    old,
  }));
  rows.forEach((r) => (r.answer.value = String(r.old.is_flagged)));
  const ticks = lasting.map((result) => ({ result, box: h("input", { type: "checkbox", checked: true }) }));

  const groups = [...new Set(rows.map((r) => r.item.category))].map((category) => [
    h("h3", {}, category.replaceAll("_", " ")),
    h("table", {}, rows.filter((r) => r.item.category === category).map((r) => h("tr", {}, h("td", {}, r.item.name), h("td", {}, r.answer), h("td", {}, r.details)))),
  ]);
  const labs = ticks.map(({ result, box }) => {
    const test = testOf(result);
    const option = test.options.find((o) => o.id === result.option)?.option_code.replaceAll("_", " ");
    return h("label", { class: "tick" }, box, `${test.name}: ${option}, sample of ${result.sampled_on}`);
  });

  const saved = new Set(); // so that trying again after an error does not send anything twice
  const send = async () => {
    const answers = rows.filter((r) => r.answer.value && !saved.has(r));
    const results = ticks.filter((t) => t.box.checked && !saved.has(t));
    if (!answers.length && !results.length && !saved.size) throw { data: { detail: "Choose at least one item." } };
    if (answers.length) {
      await api("POST", "checklist-answers", {
        body: answers.map((r) => ({ registration: pregnancy.id, item: r.item.id, is_flagged: r.answer.value === "true", details: r.details.value || null })),
      });
      answers.forEach((r) => saved.add(r));
    }
    for (const tick of results) {
      const { test, option, sampled_on, details } = tick.result;
      await api("POST", "lab-results", { body: { registration: pregnancy.id, test, option, sampled_on, details: details || `Taken over from pregnancy ${from.pregnancy_no}` } });
      saved.add(tick);
    }
    closeDialog();
    notice("Imported");
    refresh();
  };
  openDialog(`Import from pregnancy ${from.pregnancy_no}`, makeForm(h("div", {},
    h("p", {}, "Check each answer with the mother and correct what has changed."), groups,
    labs.length ? [h("h3", {}, "Lab results that do not change"), labs] : null,
    h("p", { class: "soft" }, "Not imported: the physical examination, and tests that are repeated in every pregnancy, such as Hb, HIV, syphilis and hepatitis B.")),
  "Import", send, cancelButton()));
}
