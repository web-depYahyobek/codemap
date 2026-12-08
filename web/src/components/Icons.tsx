import type { SVGProps } from "react";

type P = SVGProps<SVGSVGElement> & { size?: number };

function Svg({ size = 18, children, ...rest }: P) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.7} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" {...rest}>
      {children}
    </svg>
  );
}

export const IconOverview = (p: P) => (
  <Svg {...p}>
    <rect x="3" y="3" width="7" height="9" rx="1.5" />
    <rect x="14" y="3" width="7" height="5" rx="1.5" />
    <rect x="14" y="12" width="7" height="9" rx="1.5" />
    <rect x="3" y="16" width="7" height="5" rx="1.5" />
  </Svg>
);
export const IconExplorer = (p: P) => (
  <Svg {...p}>
    <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
    <path d="M14 3v5h5" />
    <path d="M9 13h6M9 17h4" />
  </Svg>
);
export const IconMap = (p: P) => (
  <Svg {...p}>
    <circle cx="6" cy="6" r="2.5" />
    <circle cx="18" cy="7" r="2.5" />
    <circle cx="12" cy="18" r="2.5" />
    <path d="M8.3 7.1l7.3-.2M7.3 8.2l3.6 7.6M16.8 9.2l-3.6 6.7" />
  </Svg>
);
export const IconSearch = (p: P) => (
  <Svg {...p}>
    <circle cx="11" cy="11" r="6.5" />
    <path d="M20 20l-4.2-4.2" />
  </Svg>
);
export const IconDeps = (p: P) => (
  <Svg {...p}>
    <circle cx="6" cy="5" r="2" />
    <circle cx="6" cy="19" r="2" />
    <circle cx="18" cy="12" r="2" />
    <path d="M6 7v10M8 5.5c5 0 8 2.5 8.5 4.8M8 18.5c5 0 8-2.5 8.5-4.8" />
  </Svg>
);
export const IconChevron = (p: P) => (
  <Svg size={14} {...p}>
    <path d="M9 6l6 6-6 6" />
  </Svg>
);
export const IconClose = (p: P) => (
  <Svg size={16} {...p}>
    <path d="M6 6l12 12M18 6L6 18" />
  </Svg>
);
export const IconFit = (p: P) => (
  <Svg size={16} {...p}>
    <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />
  </Svg>
);
export const IconPlus = (p: P) => (
  <Svg size={16} {...p}>
    <path d="M12 5v14M5 12h14" />
  </Svg>
);
export const IconMinus = (p: P) => (
  <Svg size={16} {...p}>
    <path d="M5 12h14" />
  </Svg>
);
export const IconFolder = (p: P) => (
  <Svg size={14} {...p}>
    <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
  </Svg>
);
export const IconTarget = (p: P) => (
  <Svg size={14} {...p}>
    <circle cx="12" cy="12" r="7" />
    <circle cx="12" cy="12" r="2.5" />
  </Svg>
);
export const IconLogo = (p: P) => (
  <Svg {...p} strokeWidth={2}>
    <path d="M4 7l8-4 8 4v10l-8 4-8-4z" />
    <path d="M12 3v18M4 7l8 4 8-4" opacity="0.6" />
  </Svg>
);
