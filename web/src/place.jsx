// A link to one place on a page, such as #/visits/7?at=visits&record=7&field=bp_systolic. The page opens at that section,
// and what the link is about is marked. The sections are named in the backend, in antenatal/alerts.py.

import { useContext, useLayoutEffect } from "react";
import { VisitContext } from "./context.js";

export function placeAddress(page, { section, record, field }) {
  const query = new URLSearchParams({ at: section });
  if (record) query.set("record", record);
  if (field) query.set("field", field);
  return `${page}?${query}`;
}

function readPlace(address) {
  const query = new URLSearchParams(address.split("?")[1]);
  return { section: query.get("at"), record: Number(query.get("record")) || null, field: query.get("field") };
}

/** The place that the open page was asked for. */
export function usePlace() {
  const place = readPlace(useContext(VisitContext)?.address ?? "");
  const isAt = (section, record) => place.section === section && place.record === record;
  return {
    ...place,
    /** The class for a section (without a record) or a record, when the link is about all of it. */
    mark: (section, record = null) => (isAt(section, record) && !place.field ? "found" : ""),
    /** The name of the field to mark in this record. */
    fieldOf: (section, record = null) => (isAt(section, record) ? place.field : null),
  };
}

function showPlace(address) {
  const { section } = readPlace(address);
  const box = section && document.getElementById(section);
  if (!box) return scrollTo(0, 0);
  box.scrollIntoView();
  box.querySelector(".found")?.scrollIntoView({ block: "nearest" }); // further down in a long section
  box.tabIndex = -1; // so that the keyboard and screen readers go on from here
  box.focus({ preventScroll: true });
}

/** Goes after the page's content. `last` is a ref: saving a record loads the page again, and must not move it. */
export function Arrive({ address, last }) {
  useLayoutEffect(() => {
    if (last.current === address) return;
    last.current = address;
    showPlace(address);
  }, [address, last]);
  return null;
}

/** The link covers the whole row that it is in, see .to-place in style.css. */
export function PlaceLink({ address, children }) {
  const open = (event) => {
    if (location.hash !== address) return;
    event.preventDefault(); // already there, but scrolled away
    showPlace(address);
  };
  return <a className="to-place" href={address} onClick={open}>{children}</a>;
}
