/** Outline icons for New Bill — no emoji. */
type P = { size?: number; className?: string };

const base = (size = 20) => ({
  width: size,
  height: size,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 2,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  "aria-hidden": true as const,
});

export function IconBack({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M15 18l-6-6 6-6" />
    </svg>
  );
}

export function IconSave({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M5 4h11l3 3v13H5V4z" />
      <path d="M8 4v5h8M8 20v-7h8v7" />
    </svg>
  );
}

export function IconMore({ size }: P) {
  return (
    <svg {...base(size)}>
      <circle cx="12" cy="5" r="1.5" fill="currentColor" stroke="none" />
      <circle cx="12" cy="12" r="1.5" fill="currentColor" stroke="none" />
      <circle cx="12" cy="19" r="1.5" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function IconUser({ size }: P) {
  return (
    <svg {...base(size)}>
      <circle cx="12" cy="8" r="3.5" />
      <path d="M5 20c1.5-3.5 4-5 7-5s5.5 1.5 7 5" />
    </svg>
  );
}

export function IconEdit({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M4 20h4l10-10-4-4L4 16v4z" />
      <path d="M13 7l4 4" />
    </svg>
  );
}

export function IconMic({ size }: P) {
  return (
    <svg {...base(size)}>
      <rect x="9" y="2" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0014 0M12 18v3" />
    </svg>
  );
}

export function IconWave({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M4 12h2M8 8v8M12 5v14M16 9v6M20 12h0" />
    </svg>
  );
}

export function IconCamera({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M4 8h3l2-2h6l2 2h3v11H4V8z" />
      <circle cx="12" cy="13" r="3.5" />
    </svg>
  );
}

export function IconPlus({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M12 5v14M5 12h14" />
    </svg>
  );
}

export function IconBox({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M4 8l8-4 8 4v8l-8 4-8-4V8z" />
      <path d="M12 12v8M4 8l8 4 8-4" />
    </svg>
  );
}

export function IconTrash({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M5 7h14M10 7V5h4v2M8 7v12h8V7" />
    </svg>
  );
}

export function IconScan({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M4 8V5h3M16 5h3v3M20 16v3h-3M8 19H5v-3M4 12h16" />
    </svg>
  );
}

export function IconSearch({ size }: P) {
  return (
    <svg {...base(size)}>
      <circle cx="11" cy="11" r="6" />
      <path d="M16 16l4 4" />
    </svg>
  );
}

export function IconDoc({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M7 3h8l4 4v14H7V3z" />
      <path d="M15 3v5h5M9 13h6M9 17h4" />
    </svg>
  );
}

export function IconNote({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M6 4h9l3 3v13H6V4z" />
      <path d="M9 12h6M9 16h4" />
    </svg>
  );
}
