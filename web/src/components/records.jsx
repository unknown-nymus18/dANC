// Tables of records and single records, with their buttons to add, edit and delete.

import { useState } from "react";
import { api, fieldsOf, mayDelete } from "../api.js";
import { useApp, useLoad } from "../context.js";
import { lookUp, words } from "../fields.js";
import { usePlace } from "../place.jsx";
import Private, { isPrivate } from "./Private.jsx";
import { openRecordForm } from "./RecordForm.jsx";

export function AddButton({ text, ...options }) {
  const app = useApp();
  return <button type="button" onClick={() => app.attempt(() => openRecordForm(app, { title: text, ...options }))}>{text}</button>;
}

function EditButton(options) {
  const app = useApp();
  return <button type="button" className="plain" onClick={() => app.attempt(() => openRecordForm(app, { title: "Edit", ...options }))}>Edit</button>;
}

function DeleteButton({ path, id, deleted }) {
  const app = useApp();
  const remove = async () => {
    if (!confirm("Delete this record?")) return;
    const address = `${path}/${encodeURIComponent(id)}`;
    try {
      await api("DELETE", address);
    } catch (error) {
      const { records, total } = error.data || {};
      if (!records) throw error;
      const list = Object.entries(records).map(([name, number]) => `${number} × ${name}`).join("\n");
      if (!confirm(`This also deletes:\n\n${list}\n\nThis cannot be undone here. Delete everything listed?`)) return;
      await api("DELETE", address, { params: { with_records: total } });
    }
    app.notify("Deleted");
    (deleted || app.refresh)();
  };
  return <button type="button" className="danger" onClick={() => app.attempt(remove)}>Delete</button>;
}

/** A white block with a title, and buttons on the right. id: the section's name, for links that open the page there. */
export function Card({ id, title, buttons, children }) {
  const { mark } = usePlace();
  return (
    <section id={id} className={`card ${id ? mark(id) : ""}`}>
      <div className="head"><h2>{title}</h2>{buttons}</div>
      {children}
    </section>
  );
}

/**
 * A table of records with paging, and buttons to add, edit and delete.
 * columns: names of fields. open: gives the address of a record's own page. add: null for no button. extra: one more button.
 * covered: the columns that stay covered in rows about HIV.
 */
export function RecordTable({ title, path, params = {}, columns, fixed = {}, pk = "id", open, add = "Add", start, saved, extra, covered = [], empty = "Nothing here yet." }) {
  const app = useApp();
  const place = usePlace();
  const load = async (page) => {
    const [fields, deletes] = [await fieldsOf(path), await mayDelete(path)];
    const reply = await api("GET", path, { params: { ...params, page } });
    const rows = [];
    for (const record of reply.results) {
      const texts = [];
      for (const name of columns) texts.push(await lookUp(name, record[name], fields?.[name]));
      rows.push({ record, texts });
    }
    return { page, fields, deletes, reply, rows };
  };
  const first = useLoad(`table ${path} ${JSON.stringify(params)}`, async () => {
    let shown = await load(1);
    // A link to one record opens the page of the table that it is on
    const isHere = () => shown.rows.some(({ record }) => record[pk] === place.record);
    if (place.section !== path || !place.record || isHere()) return shown;
    const start = shown;
    while (shown.reply.next && !isHere()) shown = await load(shown.page + 1);
    return isHere() ? shown : start;
  });
  const [{ page, fields, deletes, reply, rows }, setShown] = useState(first);
  const turn = (to) => app.attempt(async () => setShown(await load(to)));

  return (
    <Card id={path} title={title} buttons={<>{fields && add && <AddButton text={add} {...{ path, fixed, start, saved }} />}{extra}</>}>
      {rows.length ? (
        <div className="scroll">
          <table>
            <thead>
              <tr>{columns.map((name) => <th key={name}>{fields?.[name]?.label || words(name)}</th>)}<th /></tr>
            </thead>
            <tbody>
              {rows.map(({ record, texts }) => (
                <tr key={record[pk]} className={place.mark(path, record[pk])}>
                  {texts.map((text, i) => (
                    <td key={columns[i]}>
                      {open && i === 0 ? <a href={open(record)}>{text}</a> : covered.includes(columns[i]) && isPrivate(texts[0]) ? <Private>{text}</Private> : text}
                    </td>
                  ))}
                  <td className="actions">
                    {fields && <EditButton {...{ path, record, fixed }} id={record[pk]} />} {deletes && <DeleteButton path={path} id={record[pk]} />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="soft">{empty}</p>}
      {(reply.next || reply.previous) && (
        <div className="row">
          <button type="button" className="plain" disabled={!reply.previous} onClick={() => turn(page - 1)}>Previous</button>
          <button type="button" className="plain" disabled={!reply.next} onClick={() => turn(page + 1)}>Next</button>
          <span className="soft">{`Page ${page}, ${reply.count} in total`}</span>
        </div>
      )}
    </Card>
  );
}

/** Names and values next to each other. items: [name, value, field], where field is only needed to mark one. */
export const Details = ({ items, marked }) => <dl>{items.map(([name, value, field]) => <div key={name} className={marked && field === marked ? "found" : ""}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>;

/** One record with all its values. texts: what to show for a field in place of its value. */
export function RecordCard({ title, path, id, record, fixed = {}, hidden = [], texts = {}, deleted }) {
  const place = usePlace();
  const { fields, deletes, items } = useLoad(`card ${path} ${id}`, async () => {
    const fields = await fieldsOf(path);
    const items = [];
    for (const [name, value] of Object.entries(record)) {
      if (name === "id" || name in fixed || hidden.includes(name) || value === null) continue;
      items.push([fields?.[name]?.label || words(name), texts[name] ?? (await lookUp(name, value, fields?.[name])), name]);
    }
    return { fields, deletes: await mayDelete(path), items };
  });
  const buttons = fields && <div className="row"><EditButton {...{ path, id, record, fixed }} />{deletes && <DeleteButton {...{ path, id, deleted }} />}</div>;
  return <Card id={path} title={title} buttons={buttons}>{items.length ? <Details items={items} marked={place.section === path ? place.field : null} /> : <p className="soft">No details filled in.</p>}</Card>;
}

/** In place of a record that is not there yet: what is missing, and the button to add it. */
export function MissingRecord({ title, text, button, path, ...options }) {
  const fields = useLoad(`fields ${path}`, () => fieldsOf(path));
  return <Card title={title} buttons={fields && <AddButton text={button} path={path} {...options} />}><p className="soft">{text}</p></Card>;
}

/** The title of a page, below links to the pages above it. links: [address, text] pairs. */
export function Heading({ text, links = [] }) {
  return (
    <div>
      {links.length > 0 && <div className="small">{links.map(([address, name], i) => <span key={address}>{i > 0 && " / "}<a href={address}>{name}</a></span>)}</div>}
      <h1>{text}</h1>
    </div>
  );
}
