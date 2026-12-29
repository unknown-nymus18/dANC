import { Heading, RecordTable } from "../components/records.jsx";

const LISTS = {
  facilities: ["Facilities", ["name", "facility_type", "region", "district"]],
  "health-workers": ["Health workers", ["full_name", "cadre", "facility", "telephone"]],
  "lab-tests": ["Lab tests", ["name", "code", "result_type", "unit", "options"]],
  "checklist-items": ["Checklist items", ["name", "category"]],
  "counselling-topics": ["Counselling topics", ["name", "trimesters"]],
  "bmi-categories": ["BMI categories", ["name", "bmi_from", "min_gain_kg", "max_gain_kg"]],
};

export default function ListPage({ id: name }) {
  if (!LISTS[name]) throw new Error("There is no such list.");
  const [title, columns] = LISTS[name];
  return (
    <>
      <Heading text="Lists" />
      <div className="row">
        {Object.entries(LISTS).map(([path, [text]]) => (path === name ? <strong key={path}>{text}</strong> : <a key={path} href={`#/lists/${path}`}>{text}</a>))}
      </div>
      <p className="soft small" style={{ margin: 0 }}>Only an administrator can change these.</p>
      <RecordTable title={title} path={name} columns={columns} pk={name === "bmi-categories" ? "name" : "id"} />
    </>
  );
}
