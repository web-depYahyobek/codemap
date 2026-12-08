// Cytoscape stylesheet. Parsed edges are solid, heuristic edges dashed.
export const COLORS = {
  bg: "#1b1c23",
  text: "#c9ccd8",
  muted: "#7d8194",
  compoundBg: "#23242e",
  compoundBorder: "#343748",
  edge: "#525873",
  accent: "#9d8cff",
  nav: "#5aa2ff",
  ok: "#4ec98b",
  warn: "#e5b454",
  danger: "#ef6b6b",
};

// Loose type: the Cytoscape typings for stylesheets are stricter than needed here.
export type Stylesheet = { selector: string; style: Record<string, unknown> }[];

export function buildStylesheet(large: boolean): Stylesheet {
  return [
    {
      selector: "node",
      style: {
        label: "data(label)",
        "font-family": "Inter, Segoe UI, system-ui, sans-serif",
        "font-size": 10,
        color: COLORS.text,
        "text-valign": "bottom",
        "text-margin-y": 4,
        "min-zoomed-font-size": large ? 9 : 6,
        "text-max-width": "120px",
        "text-wrap": "ellipsis",
        width: 18,
        height: 18,
        "background-color": "data(color)",
        "border-width": 1,
        "border-color": "#0f1015",
      },
    },
    { selector: "node.symbol", style: { shape: "round-rectangle", width: 14, height: 14 } },
    { selector: "node.module", style: { shape: "diamond", "background-color": "#3a3d4f", "border-color": COLORS.muted, "border-style": "dashed", color: COLORS.muted } },
    {
      selector: "node.compound",
      style: {
        shape: "round-rectangle",
        "background-color": COLORS.compoundBg,
        "background-opacity": 0.55,
        "border-color": COLORS.compoundBorder,
        "border-width": 1,
        "text-valign": "top",
        "text-halign": "center",
        "text-margin-y": -4,
        "font-size": 11,
        "font-weight": 600,
        color: COLORS.muted,
        padding: "12px",
      },
    },
    { selector: "node.file.compound", style: { "background-color": "#2a2c38" } },
    // flags: shape/border cues so status is not conveyed by colour only
    { selector: "node.entry", style: { shape: "star", width: 22, height: 22, "border-color": COLORS.ok, "border-width": 2 } },
    { selector: "node.cycle", style: { "border-color": COLORS.warn, "border-width": 3, "border-style": "double" } },
    { selector: "node.unused", style: { "background-opacity": 0.35, "border-style": "dotted", "border-color": COLORS.muted, "border-width": 2 } },
    { selector: "node.secrets", style: { "outline-color": COLORS.danger, "outline-width": 2, "outline-offset": 2 } },
    {
      selector: "edge",
      style: {
        width: 1.2,
        "line-color": COLORS.edge,
        "target-arrow-color": COLORS.edge,
        "target-arrow-shape": "triangle",
        "arrow-scale": 0.7,
        "curve-style": large ? "haystack" : "bezier",
        opacity: 0.85,
      },
    },
    { selector: "edge.parsed", style: { "line-style": "solid" } },
    { selector: "edge.heuristic", style: { "line-style": "dashed", "line-dash-pattern": [5, 4] } },
    { selector: "edge.calls", style: { "line-color": "#6a7396", "target-arrow-color": "#6a7396" } },
    { selector: "edge.extends", style: { "line-color": "#8b80c9", "target-arrow-color": "#8b80c9", "target-arrow-shape": "triangle-backcurve" } },
    { selector: "edge.contains", style: { "line-color": "#3b3e50", "target-arrow-shape": "none", "line-style": "dotted" } },
    // selection & neighbourhood highlighting
    { selector: ".faded", style: { opacity: 0.12, "text-opacity": 0.2 } },
    { selector: "node.compound.faded", style: { opacity: 0.45 } },
    { selector: "edge.hl-out", style: { "line-color": COLORS.nav, "target-arrow-color": COLORS.nav, width: 2, opacity: 1, "z-index": 10 } },
    { selector: "edge.hl-in", style: { "line-color": COLORS.accent, "target-arrow-color": COLORS.accent, width: 2, opacity: 1, "z-index": 10 } },
    { selector: "node.impact", style: { "underlay-color": COLORS.warn, "underlay-opacity": 0.35, "underlay-padding": 6 } },
    { selector: "node.cursor", style: { "underlay-color": COLORS.nav, "underlay-opacity": 0.5, "underlay-padding": 8 } },
    {
      selector: "node.selected",
      style: { "border-color": "#ffffff", "border-width": 3, "underlay-color": COLORS.accent, "underlay-opacity": 0.45, "underlay-padding": 8, "z-index": 20, "font-weight": 700 },
    },
  ];
}
