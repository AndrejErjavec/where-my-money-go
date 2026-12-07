import { cn } from "cn"

// Decorative color marker; the adjacent text always carries the meaning.
export function ColorDot({
  color,
  className,
}: {
  color?: string | null
  className?: string
}) {
  return (
    <span
      aria-hidden="true"
      data-slot="color-dot"
      className={cn(
        "inline-block size-2.5 shrink-0 rounded-full",
        !color && "border border-dashed border-muted-foreground",
        className
      )}
      style={color ? { backgroundColor: color } : undefined}
    />
  )
}
