import { useId } from "react";

type Props = {
  size?: number;
  title?: string;
  className?: string;
};

/** Icon-only B-mark: stacked green/saffron bars + upward arrow. No wordmark. */
export function BarkatMark({ size = 32, title, className }: Props) {
  const uid = useId().replace(/:/g, "");
  const saffron = `${uid}-saffron`;
  const top = `${uid}-top`;
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      role={title ? "img" : "presentation"}
      aria-hidden={title ? undefined : true}
      aria-label={title}
    >
      {title ? <title>{title}</title> : null}
      <defs>
        <linearGradient id={top} x1="8" y1="10" x2="8" y2="26" gradientUnits="userSpaceOnUse">
          <stop stopColor="#22A87A" />
          <stop offset="1" stopColor="#0F7A59" />
        </linearGradient>
        <linearGradient id={saffron} x1="8" y1="28" x2="48" y2="16" gradientUnits="userSpaceOnUse">
          <stop stopColor="#FF9A3D" />
          <stop offset="1" stopColor="#FF7E1F" />
        </linearGradient>
      </defs>
      {/* Right B bowls — forest green, counters punched */}
      <path
        fill="#0F7A59"
        fillRule="evenodd"
        d="M34.2 8.5h8.6c9.8 0 17.2 5.4 17.2 13.9 0 5.6-3.5 10-9.6 12.3 7.4 2.1 12.6 7.5 12.6 15.4 0 9.4-8.2 15.4-19.6 15.4h-9.2V8.5Zm7.6 8.2v11.6h3.1c4.6 0 7.6-2.5 7.6-5.8s-3-5.8-7.6-5.8h-3.1Zm0 21.2v16.2h4.2c5.4 0 8.9-3.1 8.9-8.1s-3.5-8.1-8.9-8.1h-4.2Z"
      />
      {/* Left stacked bars (stem of the B) */}
      <rect x="6" y="12.5" width="24" height="10.2" rx="3.1" fill={`url(#${top})`} />
      <rect x="6" y="25.6" width="26.5" height="10.2" rx="3.1" fill={`url(#${saffron})`} />
      <rect x="6" y="38.7" width="24" height="10.2" rx="3.1" fill="#15966E" />
      {/* Growth arrow through the upper bowl */}
      <path
        fill={`url(#${saffron})`}
        d="M30.5 25.6h9.2L51.2 12.2l4.2 3.2-9.6 13.4H30.5z"
      />
      <path fill="#FF7E1F" d="M48.8 10.8 58 15.2 49.6 22.4 47 18.2z" />
    </svg>
  );
}
