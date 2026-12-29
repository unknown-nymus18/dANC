// Taking over what is still true from the mother's previous pregnancy in the system. Everything is shown first, so that
// the health worker can check it with her. Tests that are repeated in every pregnancy are never taken over.

import { useRef, useState } from "react";
import { all, api, fieldsOf } from "../api.js";
import { useApp, useLoad } from "../context.js";
import { AnswerTables } from "./Checklist.jsx";
import { Form } from "./Form.jsx";
import { Card } from "./records.jsx";

const LASTING_TESTS = ["BLOOD_GROUP", "RH", "SICKLING", "G6PD"];

/** The answers and lab results that `pregnancy` does not have yet, and that can be taken over. */
async function findCare(pregnancy, from) {
  if (!(await fieldsOf("checklist-answers")) || !(await fieldsOf("lab-results"))) return { history: [], lasting: [] };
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
    .filter(Boolean)
    .map((result) => ({ result, test: testOf(result) }));
  return { history, lasting };
}

/** The card with the import button. Nothing when there is nothing left to take over. */
export default function ImportCare({ pregnancy, from }) {
  const app = useApp();
  const { history, lasting } = useLoad("care to import", () => findCare(pregnancy, from));
  if (!history.length && !lasting.length) return null;
  const title = `Import from pregnancy ${from.pregnancy_no}`;
  const what = [history.length && `${history.length} history answers`, lasting.length && `${lasting.length} lab results that do not change`].filter(Boolean).join(" and ");
  const review = () => app.openDialog(title, <ImportForm {...{ pregnancy, from, history, lasting }} />);
  return (
    <Card title={title} buttons={<button type="button" onClick={review}>Review and import</button>}>
      <p className="soft">{`${what} can be taken over.`}</p>
    </Card>
  );
}

function ImportForm({ pregnancy, from, history, lasting }) {
  const app = useApp();
  const [answers, setAnswers] = useState(() =>
    Object.fromEntries(history.map(({ item, old }) => [item.id, { answer: String(old.is_flagged), details: old.details || "" }])));
  const [ticked, setTicked] = useState(() => new Set(lasting.map(({ result }) => result.id)));
  const tick = (id, on) => setTicked((old) => new Set(on ? [...old, id] : [...old].filter((other) => other !== id)));
  const saved = useRef(new Set()); // so that trying again after an error does not send anything twice

  const send = async () => {
    const chosen = history.map(({ item }) => item).filter((item) => answers[item.id].answer && !saved.current.has(item));
    const results = lasting.map(({ result }) => result).filter((result) => ticked.has(result.id) && !saved.current.has(result));
    if (!chosen.length && !results.length && !saved.current.size) throw { data: { detail: "Choose at least one item." } };
    if (chosen.length) {
      await api("POST", "checklist-answers", {
        body: chosen.map(({ id }) => ({ registration: pregnancy.id, item: id, is_flagged: answers[id].answer === "true", details: answers[id].details || null })),
      });
      chosen.forEach((item) => saved.current.add(item));
    }
    for (const result of results) {
      const { test, option, sampled_on, details } = result;
      await api("POST", "lab-results", { body: { registration: pregnancy.id, test, option, sampled_on, details: details || `Taken over from pregnancy ${from.pregnancy_no}` } });
      saved.current.add(result);
    }
    app.closeDialog();
    app.notify("Imported");
    app.refresh();
  };

  return (
    <Form button="Import" send={send} cancel>
      <p>Check each answer with the mother and correct what has changed.</p>
      <AnswerTables items={history.map(({ item }) => item)} answers={answers} setAnswers={setAnswers} choices={[["", "Do not import"], ["false", "No"], ["true", "Yes"]]} />
      {lasting.length > 0 && <h3>Lab results that do not change</h3>}
      {lasting.map(({ result, test }) => (
        <label key={result.id} className="tick">
          <input type="checkbox" checked={ticked.has(result.id)} onChange={(e) => tick(result.id, e.target.checked)} />
          {`${test.name}: ${test.options.find((o) => o.id === result.option)?.option_code.replaceAll("_", " ")}, sample of ${result.sampled_on}`}
        </label>
      ))}
      <p className="soft">Not imported: the physical examination, and tests that are repeated in every pregnancy, such as Hb, HIV, syphilis and hepatitis B.</p>
    </Form>
  );
}
