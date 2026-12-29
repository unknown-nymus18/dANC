import { useState } from "react";
import { all, api, fieldsOf } from "../api.js";
import { useApp, useLoad } from "../context.js";
import { Form } from "./Form.jsx";
import { Card } from "./records.jsx";

/** The topics covered at a visit. Ticks added are sent as one list. A tick taken away is deleted. */
export default function Counselling({ visit }) {
  const app = useApp();
  const { topics, may, done } = useLoad("counselling", async () => ({
    topics: await all("counselling-topics"),
    done: new Map((await all("visit-counselling", { visit: visit.id })).map((c) => [c.topic, c.id])), // topic: number of its record
    may: await fieldsOf("visit-counselling"),
  }));
  const [ticked, setTicked] = useState(() => new Set(done.keys()));
  const tick = (id, on) => setTicked((old) => new Set(on ? [...old, id] : [...old].filter((other) => other !== id)));

  const send = async () => {
    const added = topics.filter(({ id }) => ticked.has(id) && !done.has(id));
    const removed = topics.filter(({ id }) => !ticked.has(id) && done.has(id));
    if (added.length) {
      const saved = await api("POST", "visit-counselling", { body: added.map(({ id }) => ({ visit: visit.id, topic: id })) });
      saved.forEach((c) => done.set(c.topic, c.id)); // so that trying again does not send them twice
    }
    for (const { id } of removed) {
      await api("DELETE", `visit-counselling/${done.get(id)}`);
      done.delete(id);
    }
    app.notify(added.length || removed.length ? "Saved" : "Nothing changed");
  };

  const list = topics.map(({ id, name, trimesters }) => (
    <label key={id} className="tick">
      <input type="checkbox" checked={ticked.has(id)} disabled={!may} onChange={(e) => tick(id, e.target.checked)} />
      <span>{name}{trimesters.length > 0 && <span className="soft">{` (trimester ${trimesters.join(", ")})`}</span>}</span>
    </label>
  ));
  return (
    <Card title="Counselling topics covered">
      {may ? <Form button="Save topics" send={send}><div style={{ marginBottom: ".75rem" }}>{list}</div></Form> : list}
    </Card>
  );
}
