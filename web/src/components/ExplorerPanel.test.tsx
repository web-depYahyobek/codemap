import "@testing-library/jest-dom/vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { MockApi } from "../mocks/mockApi";
import { renderWithApp } from "../test/renderWithApp";
import { ExplorerPanel, flattenTree } from "./ExplorerPanel";

describe("flattenTree", () => {
  it("shows only expanded directories without a filter", async () => {
    const tree = await new MockApi().getTree(1);
    const collapsed = flattenTree(tree, new Set(), "");
    expect(collapsed.every((r) => r.depth === 0)).toBe(true);
    expect(collapsed[0].entry.type).toBe("directory"); // directories first
    const open = flattenTree(tree, new Set(["dir:src"]), "");
    expect(open.some((r) => r.entry.path === "src/a.py" && r.depth === 1)).toBe(true);
  });

  it("filters files case-insensitively and keeps their ancestors", async () => {
    const tree = await new MockApi().getTree(1);
    const rows = flattenTree(tree, new Set(), "BILLING");
    expect(rows.map((r) => r.entry.path)).toEqual(["src", "src/app", "src/app/services", "src/app/services/billing.py"]);
  });
});

describe("ExplorerPanel", () => {
  it("filters the tree from the filter box and opens a file with Enter", async () => {
    const { actions } = renderWithApp(<ExplorerPanel />);
    await screen.findByText("config");
    fireEvent.change(screen.getByLabelText("Filter files"), { target: { value: "models" } });
    await waitFor(() => expect(screen.getByText("models.py")).toBeInTheDocument());
    expect(screen.queryByText("main.py")).not.toBeInTheDocument();
    expect(screen.getByText("test_models.py")).toBeInTheDocument();
    fireEvent.keyDown(screen.getByLabelText("Filter files"), { key: "Enter" });
    expect(actions.select).toHaveBeenCalledWith("file:src/app/models.py");
  });

  it("supports arrow/j/k navigation and expanding with the keyboard", async () => {
    const { actions } = renderWithApp(<ExplorerPanel />);
    const tree = await screen.findByRole("tree", { name: "Project files" });
    await screen.findByText("config");
    // first-level dirs are expanded: config, scripts, src, tests, web ...
    fireEvent.keyDown(tree, { key: "j" }); // -> settings.py (inside expanded config)
    expect(tree).toHaveAttribute("aria-activedescendant", "tree-row-1");
    fireEvent.keyDown(tree, { key: "Enter" });
    expect(actions.select).toHaveBeenCalledWith("file:config/settings.py");
    fireEvent.keyDown(tree, { key: "k" });
    fireEvent.keyDown(tree, { key: "ArrowLeft" }); // collapse config
    await waitFor(() => expect(screen.queryByText("settings.py")).not.toBeInTheDocument());
    fireEvent.keyDown(tree, { key: "ArrowRight" });
    await screen.findByText("settings.py");
  });
});
