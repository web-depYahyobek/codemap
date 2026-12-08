import "@testing-library/jest-dom/vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import cytoscape, { type Core } from "cytoscape";
import { useEffect } from "react";
import { DEFAULT_FILTERS } from "../../graph/elements";
import { renderWithApp } from "../../test/renderWithApp";
import { CodeMap, type MapStats } from "./CodeMap";
import type { GraphCanvasProps } from "./GraphCanvas";

// jsdom has no canvas: replace the Cytoscape mount with a headless instance.
const holder: { cy: Core | null; plans: string[] } = { cy: null, plans: [] };
vi.mock("./GraphCanvas", () => ({
  GraphCanvas: ({ elements, plan, onReady }: GraphCanvasProps) => {
    useEffect(() => {
      const cy = cytoscape({ headless: true, elements: [...elements.nodes, ...elements.edges] as unknown as cytoscape.ElementDefinition[] });
      holder.cy = cy;
      holder.plans.push(plan.name);
      onReady(cy);
      return () => {
        onReady(null);
        cy.destroy();
      };
    }, [elements, plan, onReady]);
    return <div data-testid="graph-canvas" />;
  },
}));
vi.mock("./Minimap", () => ({ Minimap: () => null }));

const settings = { level: "file" as const, filters: DEFAULT_FILTERS };

describe("CodeMap", () => {
  beforeEach(() => {
    holder.cy = null;
    holder.plans = [];
  });

  it("highlights the selected node's neighbourhood and steps through neighbours with Tab", async () => {
    const { actions } = renderWithApp(
      <CodeMap settings={settings} onSettings={() => {}} impactIds={["file:src/app/main.py"]} focus={null} onStats={() => {}} />,
      { selectedId: "file:src/app/users.py" },
    );
    await screen.findByText("4 neighbours · Tab to step");
    const cy = holder.cy!;
    expect(holder.plans).toEqual(["cose"]);
    await waitFor(() => expect(cy.getElementById("file:src/app/users.py").hasClass("selected")).toBe(true));
    expect(cy.getElementById("file:src/app/models.py").hasClass("faded")).toBe(false);
    expect(cy.getElementById("file:web/types.ts").hasClass("faded")).toBe(true);
    expect(cy.getElementById("file:src/app/main.py").hasClass("impact")).toBe(true);
    expect(cy.edges(".hl-out").length).toBe(2);
    expect(cy.edges(".hl-in").length).toBe(2);

    const map = screen.getByRole("application", { name: /Code map/ });
    fireEvent.keyDown(map, { key: "Tab" });
    expect(await screen.findByText(/depends on db\.py \(1\/4\)/)).toBeInTheDocument();
    expect(cy.getElementById("file:src/app/db.py").hasClass("cursor")).toBe(true);
    fireEvent.keyDown(map, { key: "Tab", shiftKey: true });
    fireEvent.keyDown(map, { key: "Tab", shiftKey: true });
    expect(await screen.findByText(/used by auth\.py \(3\/4\)/)).toBeInTheDocument();
    fireEvent.keyDown(map, { key: "Enter" });
    expect(actions.select).toHaveBeenCalledWith("file:src/app/services/auth.py");
  });

  it("uses the fast preset layout for the 1500-file project and reports stats", async () => {
    const onStats = vi.fn<(s: MapStats | null) => void>();
    renderWithApp(<CodeMap settings={settings} onSettings={() => {}} impactIds={[]} focus={null} onStats={onStats} />, { projectId: 2 });
    await waitFor(() => expect(holder.plans).toEqual(["preset"]), { timeout: 5000 });
    const last = onStats.mock.calls.filter((c) => c[0]).pop()![0]!;
    expect(last.nodes).toBe(1500);
    expect(last.large).toBe(true);
    expect(screen.getByText(/fast layout/)).toBeInTheDocument();
  });

  it("switches level through the toolbar", async () => {
    const onSettings = vi.fn();
    renderWithApp(<CodeMap settings={settings} onSettings={onSettings} impactIds={[]} focus={null} onStats={() => {}} />);
    fireEvent.click(screen.getByRole("radio", { name: "Symbols" }));
    expect(onSettings).toHaveBeenCalledWith({ ...settings, level: "symbol" });
  });
});
