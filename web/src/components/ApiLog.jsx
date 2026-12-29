// The list of API calls at the bottom of the screen

import { useSyncExternalStore } from "react";
import { login } from "../api.js";

const SECRET = new Set(["password", "token", "code"]);
const pretty = (data) => JSON.stringify(data, (key, value) => (SECRET.has(key) && typeof value === "string" ? "***" : value), 2);

// Kept outside the component, so that calls made before it is on screen are listed too
let log = { count: 0, calls: [] };
const watchers = new Set();
document.addEventListener("api-call", ({ detail }) => {
  const count = log.count + 1;
  log = { count, calls: [{ ...detail, no: count }, ...log.calls].slice(0, 60) };
  watchers.forEach((changed) => changed());
});
// The next person at this computer must not find the patients of the last one here
document.addEventListener("login-changed", () => {
  if (login) return;
  log = { count: 0, calls: [] };
  watchers.forEach((changed) => changed());
});
const watch = (changed) => {
  watchers.add(changed);
  return () => watchers.delete(changed);
};

export default function ApiLog() {
  const { count, calls } = useSyncExternalStore(watch, () => log);
  return (
    <details id="log">
      <summary>API calls <span id="log-count">{count}</span></summary>
      <div id="log-list">
        {calls.map((call) => (
          <details key={call.no}>
            <summary className={call.status < 200 || call.status > 299 ? "failed" : ""}>
              {`${call.status || "no answer"} ${call.method} ${call.url} (${call.ms} ms)`}
            </summary>
            {call.body !== undefined && <pre>{`Sent: ${pretty(call.body)}`}</pre>}
            <pre>{`Reply: ${pretty(call.data)}`}</pre>
          </details>
        ))}
      </div>
    </details>
  );
}
