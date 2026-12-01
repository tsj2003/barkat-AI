/** Bright category icons for business-type onboarding. */
export function TypeIcon({ id }: { id: string }) {
  const common = { width: 40, height: 40, viewBox: "0 0 48 48", "aria-hidden": true as const };

  switch (id) {
    case "kirana":
      return (
        <svg {...common}>
          <rect x="8" y="14" width="32" height="26" rx="4" fill="#C4A574" />
          <path d="M14 14c0-6 4-10 10-10s10 4 10 10" stroke="#2F9E44" strokeWidth="3" fill="none" />
          <circle cx="24" cy="8" r="3" fill="#7AC74F" />
          <rect x="18" y="22" width="12" height="10" rx="2" fill="#E8F5E9" />
        </svg>
      );
    case "electronics":
      return (
        <svg {...common}>
          <rect x="6" y="10" width="36" height="26" rx="3" fill="#3B82F6" />
          <rect x="10" y="14" width="28" height="18" rx="1" fill="#BFDBFE" />
          <rect x="18" y="36" width="12" height="4" fill="#1E40AF" />
          <rect x="14" y="40" width="20" height="3" rx="1" fill="#1E3A8A" />
        </svg>
      );
    case "hardware":
      return (
        <svg {...common}>
          <path
            d="M18 8l6 6-3 3 8 8 3-3 6 6-8 8-6-6-3 3-8-8 3-3-6-6 8-8z"
            fill="#F59E0B"
          />
          <circle cx="34" cy="14" r="5" fill="#FBBF24" />
        </svg>
      );
    case "garments":
      return (
        <svg {...common}>
          <path
            d="M16 12l8-4 8 4 4 6v4l-6-2v16H18V20l-6 2v-4l4-6z"
            fill="#EF4444"
          />
          <path d="M20 28h8v10h-8z" fill="#FCA5A5" />
        </svg>
      );
    case "medical":
      return (
        <svg {...common}>
          <rect x="10" y="12" width="28" height="24" rx="4" fill="#22C55E" />
          <rect x="21" y="18" width="6" height="14" rx="1" fill="#fff" />
          <rect x="16" y="23" width="16" height="6" rx="1" fill="#fff" />
        </svg>
      );
    case "restaurant":
      return (
        <svg {...common}>
          <path d="M16 8v20c0 4 3 6 8 6s8-2 8-6V8" stroke="#F97316" strokeWidth="4" fill="none" />
          <path d="M16 14h16" stroke="#F97316" strokeWidth="3" />
          <path d="M24 34v6" stroke="#EA580C" strokeWidth="3" strokeLinecap="round" />
          <circle cx="16" cy="10" r="2.5" fill="#FB923C" />
          <circle cx="32" cy="10" r="2.5" fill="#FB923C" />
        </svg>
      );
    case "mobile":
      return (
        <svg {...common}>
          <rect x="14" y="6" width="20" height="36" rx="4" fill="#2563EB" />
          <rect x="17" y="10" width="14" height="24" rx="1" fill="#93C5FD" />
          <circle cx="24" cy="38" r="2" fill="#fff" />
        </svg>
      );
    case "auto":
      return (
        <svg {...common}>
          <path d="M8 28l4-10h24l4 10v8H8v-8z" fill="#DC2626" />
          <rect x="12" y="20" width="10" height="6" rx="1" fill="#FECACA" />
          <rect x="26" y="20" width="10" height="6" rx="1" fill="#FECACA" />
          <circle cx="14" cy="36" r="4" fill="#1F2937" />
          <circle cx="34" cy="36" r="4" fill="#1F2937" />
        </svg>
      );
    case "furniture":
      return (
        <svg {...common}>
          <path d="M10 24c0-8 6-12 14-12s14 4 14 12v4H10v-4z" fill="#F97316" />
          <rect x="8" y="28" width="32" height="6" rx="2" fill="#EA580C" />
          <rect x="12" y="34" width="4" height="8" fill="#C2410C" />
          <rect x="32" y="34" width="4" height="8" fill="#C2410C" />
        </svg>
      );
    case "stationery":
      return (
        <svg {...common}>
          <rect x="12" y="8" width="24" height="32" rx="2" fill="#E5E7EB" />
          <rect x="16" y="12" width="16" height="3" fill="#9CA3AF" />
          <rect x="16" y="18" width="16" height="3" fill="#9CA3AF" />
          <path d="M28 28l8-4 2 4-8 4-2-4z" fill="#F59E0B" />
          <path d="M28 28l-2 10 4-2 6-8-8 0z" fill="#FBBF24" />
        </svg>
      );
    case "trade":
      return (
        <svg {...common}>
          <rect x="8" y="28" width="32" height="12" fill="#78716C" />
          <rect x="12" y="18" width="8" height="10" fill="#A8A29E" />
          <rect x="22" y="12" width="8" height="16" fill="#D6D3D1" />
          <rect x="32" y="20" width="6" height="8" fill="#A8A29E" />
          <path d="M6 28h36" stroke="#F59E0B" strokeWidth="3" />
        </svg>
      );
    case "service":
      return (
        <svg {...common}>
          <path
            d="M14 10l4 4-8 8 6 6 8-8 4 4 4-10-10 4-4-4-8 8-2-2 8-8z"
            fill="#3B82F6"
          />
          <path d="M28 30l8 8" stroke="#1D4ED8" strokeWidth="3" strokeLinecap="round" />
        </svg>
      );
    case "other":
    default:
      return (
        <svg {...common}>
          <circle cx="24" cy="24" r="16" fill="#E5E7EB" />
          <circle cx="16" cy="24" r="3" fill="#374151" />
          <circle cx="24" cy="24" r="3" fill="#374151" />
          <circle cx="32" cy="24" r="3" fill="#374151" />
        </svg>
      );
  }
}
