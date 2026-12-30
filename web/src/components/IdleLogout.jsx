import { useEffect, useState } from "react";
import { endLogin, login as currentLogin } from "../api.js";
import { useApp } from "../context.js";
import { IDLE_LIMIT, idleFor, markActive } from "../idle.js";

const WARN = 60_000; // before the end
const SIGNS = ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"];

/** Logs out someone on the staff who has walked away from the computer. Mothers stay logged in on their own phone. */
export default function IdleLogout() {
  const app = useApp();
  const [warn, setWarn] = useState(false);

  useEffect(() => {
    /** True while the login goes on. */
    const check = () => {
      const left = currentLogin?.kind === "staff" ? IDLE_LIMIT - idleFor(currentLogin) : null;
      setWarn(left > 0 && left <= WARN);
      if (left === null || left > 0) return left !== null;
      endLogin();
      app.notify("You were logged out, because nobody used this page for 15 minutes.", true);
      app.go("#/login");
      return false;
    };
    // Checked first: the first touch after a long time must not make it look as if nobody was away
    const active = () => {
      if (!check() || idleFor(currentLogin) < 1000) return;
      markActive(currentLogin);
      setWarn(false);
    };
    const timer = setInterval(check, 1000);
    document.addEventListener("visibilitychange", check);
    SIGNS.forEach((sign) => addEventListener(sign, active, { passive: true, capture: true }));
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
      SIGNS.forEach((sign) => removeEventListener(sign, active, { capture: true }));
    };
  }, [app]);

  // A popover, so that it also shows above an open form
  return (
    <div id="idle" role="alert" popover="manual" ref={(box) => { box?.togglePopover(warn); }}>
      {warn && "Still there? You will be logged out in less than a minute. Move the mouse or press a key to stay."}
    </div>
  );
}
