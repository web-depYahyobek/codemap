import cytoscape, { type Core } from "cytoscape";
import { memo, useEffect, useRef } from "react";
import type { CyElements } from "../../graph/elements";
import { layoutOptions, rendererOptions, type LayoutPlan } from "../../graph/layout";
import { buildStylesheet } from "../../graph/style";

export interface GraphCanvasProps {
  elements: CyElements;
  plan: LayoutPlan;
  onReady(cy: Core | null): void;
  onTap(id: string | null): void;
}

/**
 * Owns the Cytoscape instance. Re-created only when `elements` changes; selection and highlight
 * changes are applied imperatively by the parent through the instance, never via React props.
 */
function GraphCanvasImpl({ elements, plan, onReady, onTap }: GraphCanvasProps) {
  const ref = useRef<HTMLDivElement>(null);
  const onReadyRef = useRef(onReady);
  const onTapRef = useRef(onTap);
  onReadyRef.current = onReady;
  onTapRef.current = onTap;

  useEffect(() => {
    if (!ref.current) return;
    const cy = cytoscape({
      container: ref.current,
      style: buildStylesheet(plan.large) as unknown as cytoscape.StylesheetJson,
      layout: { name: "preset", fit: true, padding: 30 } as cytoscape.LayoutOptions,
      boxSelectionEnabled: false,
      selectionType: "single",
      autoungrabify: plan.large,
      wheelSensitivity: 0.3,
      ...rendererOptions(plan.large),
    } as cytoscape.CytoscapeOptions);
    cy.batch(() => {
      cy.add([...elements.nodes, ...elements.edges] as unknown as cytoscape.ElementDefinition[]);
    });
    if (plan.name === "cose") {
      cy.layout(layoutOptions(plan) as unknown as cytoscape.LayoutOptions).run();
    } else {
      cy.fit(undefined, 30);
    }
    cy.on("tap", (evt) => {
      const target = evt.target as cytoscape.SingularElementReturnValue | Core;
      if (target === cy) onTapRef.current(null);
      else if ((target as cytoscape.SingularElementReturnValue).isNode?.()) {
        const node = target as cytoscape.NodeSingular;
        if (!node.isParent() || node.data("kind") !== "directory") onTapRef.current(node.id());
      }
    });
    onReadyRef.current(cy);
    // Side panels / inspector change the container size without a window resize.
    let frame = 0;
    const ro =
      typeof ResizeObserver !== "undefined"
        ? new ResizeObserver(() => {
            cancelAnimationFrame(frame);
            frame = requestAnimationFrame(() => cy.resize());
          })
        : null;
    ro?.observe(ref.current);
    return () => {
      ro?.disconnect();
      cancelAnimationFrame(frame);
      onReadyRef.current(null);
      cy.destroy();
    };
  }, [elements, plan]);

  // Cytoscape forces `position: relative` on its container, which would cancel `absolute inset-0`
  // and collapse the canvas to 0px height. Keep the absolute box on a wrapper and size the
  // container explicitly.
  return (
    <div className="absolute inset-0">
      <div ref={ref} className="h-full w-full" data-testid="graph-canvas" />
    </div>
  );
}

export const GraphCanvas = memo(GraphCanvasImpl);
