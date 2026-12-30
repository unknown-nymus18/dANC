// When was this computer last used? Shared by all tabs with the same login, so that work in one tab keeps the others open.

export const IDLE_LIMIT = 15 * 60_000;
const KEY = "danc-active";

const read = () => {
  try {
    return JSON.parse(localStorage.getItem(KEY)) || {};
  } catch {
    return {};
  }
};

/** How long nobody has touched a page of this login, in milliseconds. */
export function idleFor(login) {
  const { login: id, at } = read();
  return id === login.expires ? Math.max(0, Date.now() - at) : Infinity;
}

/** Somebody is here. The time at which a login ends names it, because that is no secret. */
export const markActive = (login) => localStorage.setItem(KEY, JSON.stringify({ login: login.expires, at: Date.now() }));
