import { createContext, useContext } from "react";
import type { CodemapApi } from "../api/client";

export interface AppActions {
  api: CodemapApi;
  projectId: number | null;
  /** Bumped after every completed scan so views refetch. */
  dataVersion: number;
  selectedId: string | null;
  select(id: string | null): void;
  showInMap(id: string): void;
  setImpact(rootId: string | null, ids: string[]): void;
}

export const AppContext = createContext<AppActions | null>(null);

export function useApp(): AppActions {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp must be used inside AppContext");
  return ctx;
}
