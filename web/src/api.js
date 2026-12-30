// Talks to the backend, and keeps the login.

import { IDLE_LIMIT, idleFor, markActive } from "./idle.js";

const KEY = "danc-login";
const DEVICE = "danc-device";
export let login = JSON.parse(sessionStorage.getItem(KEY) || "null"); // ends when the tab closes

export function setLogin(value) {
  login = value;
  if (value) sessionStorage.setItem(KEY, JSON.stringify(value));
  else sessionStorage.removeItem(KEY);
  if (value?.kind === "staff") markActive(value);
  metaCache.clear();
  listCache.clear();
  document.dispatchEvent(new CustomEvent("login-changed"));
}

/** Forget the login here at once, and end it on the backend too, without waiting for the answer. */
export function endLogin() {
  const { kind, token } = login;
  setLogin(null);
  const path = kind === "mother" ? "mother/logout" : "logout";
  fetch(`/api/${path}/`, { method: "POST", keepalive: true, headers: { Authorization: `${kind === "mother" ? "Mother" : "Token"} ${token}` } }).catch(() => {});
}

/** Asks for a login or a code. The backend knows this browser by `device`, so that strangers cannot use up its tries. */
export async function loginCall(path, body) {
  const device = localStorage.getItem(DEVICE);
  const reply = await api("POST", path, { body: device ? { ...body, device } : body });
  if (reply.device) localStorage.setItem(DEVICE, reply.device);
  return reply;
}

export class ApiError extends Error {
  constructor(status, data) {
    super(typeof data === "string" ? data : data?.detail || flatten(data) || `The server answered ${status}`);
    this.status = status;
    this.data = data;
  }
}

/** Error replies are nested lists and objects. Turn one into readable text. */
export function flatten(data) {
  if (data === null || data === undefined) return "";
  if (Array.isArray(data)) {
    return data
      .map((item, i) => (item && typeof item === "object" && flatten(item) ? `Entry ${i + 1}: ${flatten(item)}` : flatten(item)))
      .filter(Boolean)
      .join("\n");
  }
  if (typeof data === "object") return Object.entries(data).map(([k, v]) => `${k}: ${flatten(v)}`).join("\n");
  return String(data);
}

export async function api(method, path, { params, body } = {}) {
  const query = new URLSearchParams(Object.entries(params || {}).filter(([, v]) => v !== "" && v != null)).toString();
  const url = `/api/${path}/${query ? `?${query}` : ""}`;
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (login) headers.Authorization = `${login.kind === "mother" ? "Mother" : "Token"} ${login.token}`;
  let status = 0;
  let data;
  try {
    const reply = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
    status = reply.status;
    const text = await reply.text();
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = `The server answered ${status} with a page instead of data. Look in the backend's terminal.`;
    }
  } catch {
    data = "The website's own server (npm run dev) does not answer.";
  }
  if (status < 200 || status > 299) {
    if (status === 401 && login) {
      setLogin(null);
      document.dispatchEvent(new CustomEvent("login-ended"));
    }
    throw new ApiError(status, data);
  }
  if (!["GET", "OPTIONS"].includes(method)) listCache.clear();
  return data;
}

const metaCache = new Map();
const listCache = new Map();

function remember(cache, key, load) {
  if (!cache.has(key)) {
    const promise = load();
    promise.catch(() => cache.delete(key));
    cache.set(key, promise);
  }
  return cache.get(key);
}

const metaOf = (path) => remember(metaCache, path, () => api("OPTIONS", path));

/** The fields of an endpoint as the backend describes them, or null when this user may not add records. */
export const fieldsOf = async (path) => (await metaOf(path)).actions?.POST || null;

/** Whether this user may delete records of an endpoint. */
export const mayDelete = async (path) => Boolean((await metaOf(path)).can_delete);

/** Every record of a short list, such as the facilities. The API gives 50 at a time. */
export const all = (path, params = {}) =>
  remember(listCache, path + JSON.stringify(params), async () => {
    const found = [];
    for (let page = 1; ; page++) {
      const reply = await api("GET", path, { params: { ...params, page } });
      found.push(...reply.results);
      if (!reply.next) return found;
    }
  });

// A tab that is opened again, or a computer that was off, must not show the patients of whoever left long ago
if (login?.kind === "staff" && idleFor(login) >= IDLE_LIMIT) endLogin();
