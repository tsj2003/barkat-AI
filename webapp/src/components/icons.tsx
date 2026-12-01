/** Consistent outline icons — Lucide-style 24 viewBox, stroke 2. No emoji. */
type P = { size?: number; className?: string };

function base(size = 20) {
  return {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 2,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true as const,
  };
}

export function IconHome({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M4 10.5L12 4l8 6.5V20a1 1 0 01-1 1h-5v-6H10v6H5a1 1 0 01-1-1v-9.5z" />
    </svg>
  );
}

export function IconBill({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M7 3h8l4 4v14H7V3z" />
      <path d="M15 3v5h5M9 13h6M9 17h4" />
    </svg>
  );
}

export function IconStock({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M4 8l8-4 8 4v8l-8 4-8-4V8z" />
      <path d="M12 12v8M4 8l8 4 8-4" />
    </svg>
  );
}

export function IconUsers({ size }: P) {
  return (
    <svg {...base(size)}>
      <circle cx="9" cy="8" r="3" />
      <circle cx="16" cy="9" r="2.5" />
      <path d="M3 19c1-3 3.5-4.5 6-4.5S14 16 15 19" />
      <path d="M15 14.5c1.5 0 3.5.8 4.5 3.5" />
    </svg>
  );
}

export function IconMore({ size }: P) {
  return (
    <svg {...base(size)}>
      <circle cx="6" cy="12" r="1.5" fill="currentColor" stroke="none" />
      <circle cx="12" cy="12" r="1.5" fill="currentColor" stroke="none" />
      <circle cx="18" cy="12" r="1.5" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function IconMic({ size }: P) {
  return (
    <svg {...base(size)}>
      <rect x="9" y="2" width="6" height="11" rx="3" fill="currentColor" stroke="none" />
      <path d="M5 11a7 7 0 0014 0" />
      <path d="M12 18v3" />
    </svg>
  );
}

export function IconMenu({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M4 7h16M4 12h16M4 17h16" />
    </svg>
  );
}

export function IconBell({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M6 9a6 6 0 0112 0c0 7 3 7 3 9H3c0-2 3-2 3-9z" />
      <path d="M10 20a2 2 0 004 0" />
    </svg>
  );
}

export function IconSearch({ size }: P) {
  return (
    <svg {...base(size)}>
      <circle cx="11" cy="11" r="7" />
      <path d="M20 20l-3.5-3.5" />
    </svg>
  );
}

export function IconChevronDown({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M6 9l6 6 6-6" />
    </svg>
  );
}

export function IconBack({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M15 18l-6-6 6-6" />
    </svg>
  );
}

export function IconPencil({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M12 20h9" />
      <path d="M16.5 3.5a2.1 2.1 0 013 3L8 18l-4 1 1-4 11.5-11.5z" />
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

export function IconCash({ size }: P) {
  return (
    <svg {...base(size)}>
      <rect x="3" y="6" width="18" height="12" rx="2" />
      <path d="M3 10h18" />
      <circle cx="16" cy="14" r="1.5" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function IconBook({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M5 4h11a2 2 0 012 2v14l-3-2-3 2-3-2-3 2V6a2 2 0 012-2z" />
      <path d="M9 9h6M9 13h5" />
    </svg>
  );
}

export function IconChart({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M5 19V10M10 19V5M15 19v-7M20 19V8" />
    </svg>
  );
}

export function IconLeaf({ size }: P) {
  return (
    <svg {...base(size)} fill="none">
      <path d="M5 19c8-1 12-8 14-14-6 2-13 6-14 14z" fill="currentColor" stroke="none" />
      <path d="M7 17c3-3 7-6 10-8" stroke="#fff" strokeWidth="1.6" />
    </svg>
  );
}

export function IconCheck({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M5 12.5l5 5 9-11" />
    </svg>
  );
}

export function IconWhatsApp({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M4 19l1.2-4.2A8 8 0 1112 20H4z" />
      <path d="M9 11c.5 2 2 3.5 4 4" />
    </svg>
  );
}

export function IconGlobe({ size }: P) {
  return (
    <svg {...base(size)}>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18M12 3c3 3.5 3 14.5 0 18M12 3c-3 3.5-3 14.5 0 18" />
    </svg>
  );
}

export function IconSettings({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M4 7h16M4 12h16M4 17h16" />
      <circle cx="8" cy="7" r="2" fill="currentColor" />
      <circle cx="16" cy="12" r="2" fill="currentColor" />
      <circle cx="10" cy="17" r="2" fill="currentColor" />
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

export function IconWifiOff({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M2 8c4-4 10-4 14 0M5 11c3-3 8-3 11 0M8.5 14c1.5-1.5 4-1.5 5.5 0" />
      <path d="M12 18h.01M3 3l18 18" />
    </svg>
  );
}

export function IconLogout({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M10 7V5a2 2 0 012-2h7v18h-7a2 2 0 01-2-2v-2" />
      <path d="M3 12h11M10 9l-3 3 3 3" />
    </svg>
  );
}

export function IconFilter({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M4 6h16M7 12h10M10 18h4" />
    </svg>
  );
}

export function IconPlant({ size }: P) {
  return (
    <svg {...base(size)}>
      <path d="M12 14c4-8 8-8 8-8s0 6-6 8" />
      <path d="M12 14C8 6 4 6 4 6s0 6 6 8" />
      <path d="M12 14v6M9 22h6" />
    </svg>
  );
}
