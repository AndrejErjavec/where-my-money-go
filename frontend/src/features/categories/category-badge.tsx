import { ColorDot } from "@/components/ui/color-dot"
import { useCategoryColors } from "./category-colors"

// The colored-dot chip used wherever a category is named.
export function CategoryBadge({
  name,
  color,
}: {
  name: string
  color?: string
}) {
  const { colorOf } = useCategoryColors()
  return (
    <span className="category-chip" data-state="tagged">
      <ColorDot color={color ?? colorOf(name)} />
      {name}
    </span>
  )
}
