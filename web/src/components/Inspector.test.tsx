import "@testing-library/jest-dom/vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithApp } from "../test/renderWithApp";
import { Inspector } from "./Inspector";

describe("Inspector", () => {
  it("shows incoming and outgoing dependencies and navigates on click", async () => {
    const { actions } = renderWithApp(<Inspector nodeId="file:src/app/users.py" onClose={() => {}} />);
    await screen.findByRole("heading", { name: "users.py" });

    const incoming = screen.getByText("Incoming (used by)").closest("details")!;
    const outgoing = screen.getByText("Outgoing (depends on)").closest("details")!;
    expect(within(incoming).getByText("src/app/main.py")).toBeInTheDocument();
    expect(within(incoming).getByText("src/app/services/auth.py")).toBeInTheDocument();
    expect(within(outgoing).getByText("src/app/models.py")).toBeInTheDocument();
    expect(within(outgoing).getByText("src/app/db.py")).toBeInTheDocument();

    fireEvent.click(within(incoming).getByText("src/app/main.py"));
    expect(actions.select).toHaveBeenCalledWith("file:src/app/main.py");
  });

  it("shows metrics, symbols with line ranges, imports with confidence, and source", async () => {
    renderWithApp(<Inspector nodeId="file:src/app/services/auth.py" onClose={() => {}} />);
    await screen.findByRole("heading", { name: "auth.py" });
    expect(screen.getByText("Fan-in")).toBeInTheDocument();
    const symbols = screen.getByText("Symbols").closest("details")!;
    expect(within(symbols).getByText("login")).toBeInTheDocument();
    expect(within(symbols).getByText("8–40")).toBeInTheDocument();
    const imports = screen.getByText("Imports").closest("details")!;
    expect(within(imports).getAllByText("heuristic").length).toBeGreaterThan(0);
    expect(within(imports).getAllByText("external").length).toBeGreaterThan(0);
    await waitFor(() => expect(screen.getByLabelText("Source of src/app/services/auth.py")).toBeInTheDocument());
  });

  it("shows findings by kind and line only, never a secret value", async () => {
    renderWithApp(<Inspector nodeId="file:config/settings.py" onClose={() => {}} />);
    await screen.findByRole("heading", { name: "settings.py" });
    const findings = screen.getByText("Findings").closest("details")!;
    expect(within(findings).getByText("aws_access_key")).toBeInTheDocument();
    expect(within(findings).getByText("line 12")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/1 redacted/)).toBeInTheDocument());
  });

  it("runs change impact and reports affected nodes to the map", async () => {
    const { actions } = renderWithApp(<Inspector nodeId="file:src/app/db.py" onClose={() => {}} />);
    await screen.findByRole("heading", { name: "db.py" });
    fireEvent.click(screen.getByRole("button", { name: "Show change impact" }));
    await screen.findByText(/Direct dependants/);
    expect(actions.setImpact).toHaveBeenCalled();
    const [root, ids] = (actions.setImpact as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(root).toBe("file:src/app/db.py");
    expect(ids).toContain("file:src/app/models.py");
    expect(ids).toContain("file:src/app/main.py"); // two hops
  });

  it("closes via the close button", async () => {
    const onClose = vi.fn();
    renderWithApp(<Inspector nodeId="file:src/app/db.py" onClose={onClose} />);
    fireEvent.click(screen.getByRole("button", { name: "Close inspector" }));
    expect(onClose).toHaveBeenCalled();
  });
});
