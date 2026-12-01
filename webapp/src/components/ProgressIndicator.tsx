import type { ReactNode } from "react";

type Props = {
  step: number;
  total: number;
  onBack?: () => void;
  backLabel?: string;
  end?: ReactNode;
};

export function ProgressIndicator({
  step,
  total,
  onBack,
  backLabel,
  end,
}: Props) {
  return (
    <div className="ob-progress">
      {onBack ? (
        <button
          type="button"
          className="ob-back"
          onClick={onBack}
          aria-label={backLabel || "Back"}
        >
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none">
            <path
              d="M15 18l-6-6 6-6"
              stroke="currentColor"
              strokeWidth="2.2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </button>
      ) : (
        <span className="ob-back-spacer" aria-hidden />
      )}
      <div
        className="ob-dots"
        role="progressbar"
        aria-valuenow={step}
        aria-valuemin={1}
        aria-valuemax={total}
      >
        {Array.from({ length: total }, (_, i) => {
          const n = i + 1;
          const done = n < step;
          const active = n === step;
          return (
            <span key={i} className="ob-dot-wrap">
              {i > 0 ? (
                <span
                  className={`ob-dot-line${done || active ? " on" : ""}`}
                  aria-hidden
                />
              ) : null}
              <span
                className={`ob-dot${done || active ? " on" : ""}${active ? " current" : ""}`}
              />
            </span>
          );
        })}
      </div>
      {end ?? <span className="ob-back-spacer" aria-hidden />}
    </div>
  );
}
