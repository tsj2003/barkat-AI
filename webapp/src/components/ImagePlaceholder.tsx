type Props = {
  label?: string;
  aspect?: string;
  height?: number | string;
  className?: string;
};

/** Honest placeholder until final hero art is supplied. Never invent photos. */
export function ImagePlaceholder({
  label = "Image placeholder",
  aspect = "4 / 3",
  height,
  className,
}: Props) {
  return (
    <div
      className={className}
      role="img"
      aria-label={label}
      style={{
        width: "100%",
        height: height ?? undefined,
        aspectRatio: height ? undefined : aspect,
        borderRadius: "var(--radius-xl)",
        border: "1px dashed var(--line)",
        background:
          "repeating-linear-gradient(135deg, var(--bg-soft) 0 12px, var(--surface) 12px 24px)",
        display: "grid",
        placeItems: "center",
        color: "var(--ink-muted)",
        fontSize: 14,
        fontWeight: 500,
        textAlign: "center",
        padding: 16,
      }}
    >
      {label}
    </div>
  );
}
