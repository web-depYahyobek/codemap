import "@testing-library/jest-dom/vitest";
import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { createRef } from "react";
import { renderWithApp } from "../test/renderWithApp";
import { SearchPanel, type SearchHandle } from "./SearchPanel";

describe("SearchPanel", () => {
  it("lists results ranked exact > prefix > substring", async () => {
    renderWithApp(<SearchPanel query="user" languages={["python"]} />);
    const list = await screen.findByRole("listbox", { name: "Search results" });
    await waitFor(() => expect(list.querySelectorAll("[role=option]").length).toBeGreaterThan(2));
    const labels = [...list.querySelectorAll("[role=option]")].map((o) => o.querySelector(".mono")?.textContent);
    expect(labels[0]?.toLowerCase()).toBe("user");
  });

  it("moves between results with arrows and j/k and opens with Enter", async () => {
    const { actions } = renderWithApp(<SearchPanel query="models" languages={[]} />);
    const list = await screen.findByRole("listbox", { name: "Search results" });
    await waitFor(() => expect(list.querySelectorAll("[role=option]").length).toBeGreaterThan(2));
    expect(list).toHaveAttribute("aria-activedescendant", "search-row-0");
    fireEvent.keyDown(list, { key: "ArrowDown" });
    expect(list).toHaveAttribute("aria-activedescendant", "search-row-1");
    fireEvent.keyDown(list, { key: "j" });
    expect(list).toHaveAttribute("aria-activedescendant", "search-row-2");
    fireEvent.keyDown(list, { key: "k" });
    expect(list).toHaveAttribute("aria-activedescendant", "search-row-1");
    expect(list.querySelectorAll("[role=option]")[1]).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(list, { key: "Enter" });
    expect(actions.select).toHaveBeenCalledTimes(1);
  });

  it("exposes focus/open handles for the top-bar search box", async () => {
    const handle = createRef<SearchHandle>();
    const { actions } = renderWithApp(<SearchPanel query="billing.py" languages={[]} handle={handle} />);
    const list = await screen.findByRole("listbox", { name: "Search results" });
    await waitFor(() => expect(list.querySelectorAll("[role=option]").length).toBeGreaterThan(0));
    act(() => handle.current!.focusResults());
    expect(document.activeElement).toBe(list);
    act(() => handle.current!.openActive());
    expect(actions.select).toHaveBeenCalledWith("file:src/app/services/billing.py");
  });

  it("filters by kind", async () => {
    renderWithApp(<SearchPanel query="user" languages={[]} />);
    const list = await screen.findByRole("listbox", { name: "Search results" });
    await waitFor(() => expect(list.querySelectorAll("[role=option]").length).toBeGreaterThan(0));
    fireEvent.click(screen.getByRole("button", { name: "Files" }));
    fireEvent.click(screen.getByRole("button", { name: "Imports" }));
    await waitFor(() => {
      const glyphs = [...list.querySelectorAll("[role=option] [title]")].map((e) => e.getAttribute("title"));
      expect(glyphs.length).toBeGreaterThan(0);
      expect(glyphs.filter((t) => t === "Files" || t === "Imports")).toEqual([]);
    });
  });
});
