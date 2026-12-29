import { useState } from "react";
import { all, api, fieldsOf } from "../api.js";
import { useApp, useLoad } from "../context.js";
import { Form } from "./Form.jsx";
import { RecordTable } from "./records.jsx";

/** The first-visit checklist: the answers so far, and a button to fill in the rest. */
export default function Checklist({ registration, params, fixed }) {
  const app = useApp();
  const open = useLoad("open checklist items", async () => {
    const answered = new Set((await all("checklist-answers", { registration })).map((a) => a.item));
    const items = (await all("checklist-items")).filter((item) => !answered.has(item.id));
    return (await fieldsOf("checklist-answers")) ? items : [];
  });
  const ask = () => app.openDialog("First-visit checklist", <ChecklistForm registration={registration} items={open} />);
  return (
    <RecordTable
      title="First-visit checklist" path="checklist-answers" params={params} fixed={fixed} add={null} columns={["item", "is_flagged", "details"]} covered={["is_flagged", "details"]}
      extra={open.length > 0 && <button type="button" onClick={ask}>Fill in checklist</button>}
    />
  );
}

/** Answers are sent as one list, which the backend saves in full or not at all. */
function ChecklistForm({ registration, items }) {
  const app = useApp();
  const [answers, setAnswers] = useState({});
  const send = async () => {
    const body = items.filter((item) => answers[item.id]?.answer)
      .map((item) => ({ registration, item: item.id, is_flagged: answers[item.id].answer === "true", details: answers[item.id].details || null }));
    if (!body.length) throw { data: { detail: "Answer at least one item." } };
    await api("POST", "checklist-answers", { body });
    app.closeDialog();
    app.notify("Saved");
    app.refresh();
  };
  return (
    <Form button="Save answers" send={send} cancel>
      <AnswerTables items={items} answers={answers} setAnswers={setAnswers} choices={[["", "–"], ["false", "No / normal"], ["true", "Yes / abnormal"]]} />
    </Form>
  );
}

/** Checklist items per category, each with an answer and details. answers: { item id: { answer, details } }. */
export function AnswerTables({ items, answers, setAnswers, choices }) {
  const change = (id, part) => setAnswers((old) => ({ ...old, [id]: { ...old[id], ...part } }));
  return [...new Set(items.map((item) => item.category))].map((category) => (
    <div key={category}>
      <h3>{category.replaceAll("_", " ")}</h3>
      <table>
        <tbody>
          {items.filter((item) => item.category === category).map((item) => (
            <tr key={item.id}>
              <td>{item.name}</td>
              <td>
                <select aria-label={item.name} value={answers[item.id]?.answer ?? ""} onChange={(e) => change(item.id, { answer: e.target.value })}>
                  {choices.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
                </select>
              </td>
              <td>
                <input aria-label={`${item.name}: details`} placeholder="Details" value={answers[item.id]?.details ?? ""} onChange={(e) => change(item.id, { details: e.target.value })} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  ));
}
