import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import type { CodemapApi } from "../api/client";
import { MockApi } from "../mocks/mockApi";
import { AppContext, type AppActions } from "../state/AppContext";

/** Renders `ui` inside an AppContext backed by the mock API; actions are spies. */
export function renderWithApp(ui: ReactElement, overrides: Partial<AppActions> = {}) {
  const api: CodemapApi = overrides.api ?? new MockApi();
  const actions: AppActions = {
    api,
    projectId: 1,
    dataVersion: 0,
    selectedId: null,
    select: vi.fn(),
    showInMap: vi.fn(),
    setImpact: vi.fn(),
    ...overrides,
  };
  const utils = render(<AppContext.Provider value={actions}>{ui}</AppContext.Provider>);
  return { ...utils, actions, api };
}
