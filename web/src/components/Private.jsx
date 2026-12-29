import { useState } from "react";

/** HIV results stay covered until someone asks for them, because others can often see the screen. */
export const isPrivate = (text) => /\bHIV\b/.test(text);

/** Shows a button in place of the children until it is pressed. wrap: puts something around that button. */
export default function Private({ wrap = (button) => button, children }) {
  const [shown, setShown] = useState(false);
  if (shown) return children;
  return wrap(<button type="button" className="plain show" aria-label="Show the private result" onClick={() => setShown(true)}>Show</button>);
}
