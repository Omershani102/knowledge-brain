// The reviewer's name (app/spec.md U-2, UT-7): typed once, kept by the browser, sent as `who`.
// Not a login: anyone can type any name.
import { createContext, useContext, useState, type ReactNode } from "react";

const STORAGE_KEY = "kb.name";

type NameState = { name: string; setName: (name: string) => void };

// A context is a value every component below the provider can read, without passing it
// down by hand: the menu writes the name, and every action button reads it.
const NameContext = createContext<NameState>({ name: "", setName: () => {} });

export function NameProvider({ children }: { children: ReactNode }) {
  const [name, setNameState] = useState(() => localStorage.getItem(STORAGE_KEY) ?? "");

  function setName(value: string) {
    setNameState(value);
    localStorage.setItem(STORAGE_KEY, value);
  }

  return <NameContext.Provider value={{ name, setName }}>{children}</NameContext.Provider>;
}

export function useName(): NameState {
  return useContext(NameContext);
}
