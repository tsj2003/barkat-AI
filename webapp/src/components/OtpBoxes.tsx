import type { InputHTMLAttributes, KeyboardEvent } from "react";

type Props = {
  value: string;
  onChange: (code: string) => void;
  length?: number;
  disabled?: boolean;
};

export function OtpBoxes({ value, onChange, length = 6, disabled }: Props) {
  const digits = Array.from({ length }, (_, i) => value[i] || "");

  function setAt(index: number, char: string) {
    const next = digits.slice();
    next[index] = char;
    onChange(next.join("").slice(0, length));
  }

  function onKey(index: number, e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Backspace" && !digits[index] && index > 0) {
      const prev = document.querySelector<HTMLInputElement>(
        `input[name="otp-${index - 1}"]`,
      );
      prev?.focus();
    }
  }

  function onInput(index: number, raw: string) {
    const cleaned = raw.replace(/\D/g, "");
    if (cleaned.length > 1) {
      // paste
      onChange(cleaned.slice(0, length));
      return;
    }
    setAt(index, cleaned);
    if (cleaned && index < length - 1) {
      const el = document.querySelector<HTMLInputElement>(
        `input[name="otp-${index + 1}"]`,
      );
      el?.focus();
    }
  }

  const shared: InputHTMLAttributes<HTMLInputElement> = {
    inputMode: "numeric",
    autoComplete: "one-time-code",
    maxLength: 1,
    disabled,
    className: "otp-cell",
    "aria-label": "OTP digit",
  };

  return (
    <div className="otp-row" role="group" aria-label="OTP">
      {digits.map((d, i) => (
        <input
          key={i}
          name={`otp-${i}`}
          value={d}
          onChange={(e) => onInput(i, e.target.value)}
          onKeyDown={(e) => onKey(i, e)}
          {...shared}
        />
      ))}
    </div>
  );
}
