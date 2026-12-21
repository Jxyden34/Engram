"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export const defaults = { compact: false, showGraph: true, hideRecent: false, labels: false };
const key = "engram.display.v1";
type Preferences = typeof defaults;

const Display = createContext({
  ...defaults,
  loaded: false,
  temporary: false,
  update: (_changes: Partial<Preferences>) => {},
});
export const useDisplay = () => useContext(Display);

export function DisplayProvider({ children }: { children: ReactNode }) {
  const [prefs, set] = useState(defaults);
  const [loaded, setLoaded] = useState(false);
  const [temporary, setTemporary] = useState(false);
  useEffect(() => {
    function restore() {
      try {
        const stored = JSON.parse(localStorage.getItem(key) || "{}");
        const next = { ...defaults };
        for (const prop of Object.keys(defaults) as (keyof Preferences)[]) {
          if (typeof stored?.[prop] === "boolean") next[prop] = stored[prop];
        }
        set(next);
      } catch {
        setTemporary(true);
      }
      setLoaded(true);
    }
    restore();
    const sync = (e: StorageEvent) => {
      if (e.key === key || e.key === null) restore();
    };
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);
  function update(changes: Partial<Preferences>) {
    const next = { ...prefs, ...changes };
    set(next);
    try {
      localStorage.setItem(key, JSON.stringify(next));
      setTemporary(false);
    } catch {
      setTemporary(true);
    }
  }
  return <Display.Provider value={{ ...prefs, loaded, temporary, update }}>{children}</Display.Provider>;
}
