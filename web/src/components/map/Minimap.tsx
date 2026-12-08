import type { Core } from "cytoscape";
import { useCallback, useEffect, useRef, type KeyboardEvent, type PointerEvent } from "react";
import { minimapTransform, panToCenter, toMinimap, toModel, type MinimapTransform } from "../../graph/minimap";

const W = 200;
const H = 132;

/**
 * Overview of node positions with the current viewport rectangle. Nodes are drawn to a base
 * canvas only when positions change; the viewport rectangle is redrawn on pan/zoom (rAF-throttled).
 * Click or drag to move the viewport; arrow keys pan when focused.
 */
export function Minimap({ cy, revision }: { cy: Core | null; revision?: unknown }) {
  const baseRef = useRef<HTMLCanvasElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const tRef = useRef<MinimapTransform | null>(null);
  const dragging = useRef(false);

  const drawViewport = useCallback(() => {
    const c = overlayRef.current;
    const t = tRef.current;
    if (!c || !cy || !t) return;
    const ctx = c.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, W, H);
    const ext = cy.extent();
    const a = toMinimap(t, { x: ext.x1, y: ext.y1 });
    const b = toMinimap(t, { x: ext.x2, y: ext.y2 });
    ctx.fillStyle = "rgba(157,140,255,0.12)";
    ctx.strokeStyle = "#9d8cff";
    ctx.lineWidth = 1.5;
    const x = Math.max(0, a.x);
    const y = Math.max(0, a.y);
    const w = Math.min(W, b.x) - x;
    const h = Math.min(H, b.y) - y;
    ctx.fillRect(x, y, w, h);
    ctx.strokeRect(x + 0.5, y + 0.5, Math.max(2, w - 1), Math.max(2, h - 1));
  }, [cy]);

  const drawNodes = useCallback(() => {
    const c = baseRef.current;
    if (!c || !cy) return;
    const ctx = c.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, W, H);
    const leaves = cy.nodes().filter((n) => !n.isParent());
    if (leaves.length === 0) {
      tRef.current = null;
      return;
    }
    const bb = cy.elements().boundingBox({});
    const t = minimapTransform({ x1: bb.x1, y1: bb.y1, x2: bb.x2, y2: bb.y2 }, W, H);
    tRef.current = t;
    ctx.fillStyle = "rgba(120,126,150,0.18)";
    cy.nodes()
      .filter((n) => n.isParent())
      .forEach((n) => {
        const pb = n.boundingBox({});
        const p1 = toMinimap(t, { x: pb.x1, y: pb.y1 });
        const p2 = toMinimap(t, { x: pb.x2, y: pb.y2 });
        ctx.fillRect(p1.x, p1.y, p2.x - p1.x, p2.y - p1.y);
      });
    leaves.forEach((n) => {
      const p = toMinimap(t, n.position());
      ctx.fillStyle = n.hasClass("selected") ? "#ffffff" : (n.data("color") as string) || "#8c90a4";
      ctx.fillRect(p.x - 1, p.y - 1, 2, 2);
    });
    drawViewport();
  }, [cy, drawViewport]);

  useEffect(() => {
    if (!cy) return;
    let frame = 0;
    let nodesDirty = true;
    const schedule = (nodes: boolean) => {
      nodesDirty = nodesDirty || nodes;
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        if (nodesDirty) drawNodes();
        else drawViewport();
        nodesDirty = false;
      });
    };
    const onViewport = () => schedule(false);
    const onLayout = () => schedule(true);
    cy.on("viewport resize", onViewport);
    cy.on("layoutstop add remove free", onLayout);
    cy.on("select unselect", onLayout);
    schedule(true);
    return () => {
      cancelAnimationFrame(frame);
      cy.off("viewport resize", onViewport);
      cy.off("layoutstop add remove free", onLayout);
      cy.off("select unselect", onLayout);
    };
  }, [cy, drawNodes, drawViewport]);

  // Redraw node dots when the selection (or other caller-provided state) changes.
  useEffect(() => {
    if (cy) drawNodes();
  }, [cy, revision, drawNodes]);

  const moveTo = (e: PointerEvent<HTMLCanvasElement>) => {
    const t = tRef.current;
    if (!cy || !t) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const m = { x: ((e.clientX - rect.left) / rect.width) * W, y: ((e.clientY - rect.top) / rect.height) * H };
    cy.pan(panToCenter(toModel(t, m), cy.zoom(), cy.width(), cy.height()));
  };

  const onKeyDown = (e: KeyboardEvent) => {
    if (!cy) return;
    const step = 0.15;
    const dx = { ArrowLeft: 1, ArrowRight: -1 }[e.key as "ArrowLeft"] ?? 0;
    const dy = { ArrowUp: 1, ArrowDown: -1 }[e.key as "ArrowUp"] ?? 0;
    if (!dx && !dy) return;
    e.preventDefault();
    e.stopPropagation();
    cy.panBy({ x: dx * cy.width() * step, y: dy * cy.height() * step });
  };

  return (
    <div className="absolute right-3 bottom-3 overflow-hidden rounded-md border border-line-strong bg-bg-0/90 shadow-lg shadow-black/40" style={{ width: W, height: H }}>
      <canvas ref={baseRef} width={W} height={H} className="absolute inset-0" aria-hidden="true" />
      <canvas
        ref={overlayRef}
        width={W}
        height={H}
        className="absolute inset-0 cursor-crosshair"
        tabIndex={0}
        role="application"
        aria-label="Minimap. Click or drag to move the view; arrow keys pan."
        onPointerDown={(e) => {
          dragging.current = true;
          e.currentTarget.setPointerCapture?.(e.pointerId);
          moveTo(e);
        }}
        onPointerMove={(e) => dragging.current && moveTo(e)}
        onPointerUp={() => (dragging.current = false)}
        onPointerCancel={() => (dragging.current = false)}
        onKeyDown={onKeyDown}
      />
    </div>
  );
}
