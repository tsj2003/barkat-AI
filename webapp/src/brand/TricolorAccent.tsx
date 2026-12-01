type Props = {
  className?: string;
};

/** Thin saffron–white–green rule. Accent only — not a government banner. */
export function TricolorAccent({ className }: Props) {
  return (
    <span className={`tricolor-accent${className ? ` ${className}` : ""}`} aria-hidden>
      <i className="band saffron" />
      <i className="band paper" />
      <i className="band green" />
    </span>
  );
}
