import { createContext, use, useContext } from "react";

/** What every component may ask of the app: notify, attempt, openDialog, closeDialog, refresh and go. See App.jsx. */
export const AppContext = createContext(null);
export const useApp = () => useContext(AppContext);

/** The page that is open, with everything loaded for it. Opening or refreshing a page starts with an empty cache. */
export const VisitContext = createContext(null);

/**
 * Load data for the page that is open. The page appears when all of its parts have loaded; until then the previous
 * one stays. `key` names the data, and is used once per page. When loading fails, the page shows the error.
 */
export function useLoad(key, load) {
  const { cache } = useContext(VisitContext);
  if (!cache.has(key)) cache.set(key, load());
  return use(cache.get(key));
}
