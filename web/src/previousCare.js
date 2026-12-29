// What is still true from the mother's previous pregnancy in the system, to fill in when a new one is registered.

import { all, api, login } from "./api.js";
import { LOSS } from "./fields.js";

const SAME = ["facility", "primary_health_worker", "height_cm"]; // the first two only at the same facility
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
  const moved = Boolean(login?.facility) && login.facility !== registration.facility;
  const same = moved ? ["height_cm"] : SAME;
  const names = allLost ? [...same, ...FEEDING] : same;
  const start = Object.fromEntries(names.filter((name) => registration[name] !== null).map((name) => [name, registration[name]]));
  const ended = deliveries.some((d) => d.pregnancy === from.id);
  const note = [
    `${moved ? "Her height is" : "Facility, midwife or doctor and height are"} filled in from pregnancy ${from.pregnancy_no}. Check before you save.`,
    allLost ? "Infant feeding is also filled in, because no child was born since." : "Ask about the feeding of her last child.",
    ended ? "" : `How pregnancy ${from.pregnancy_no} ended is not recorded yet. Add its delivery too.`,
  ].filter(Boolean).join(" ");
  return { from, start, note };
}
