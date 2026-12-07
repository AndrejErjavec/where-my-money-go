import { cn } from "cn"
import { ColorDot } from "./color-dot"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "./select"

interface SelectOption {
  value: string
  label: string
  disabled?: boolean
  // Optional marker shown before the label, e.g. a category color.
  color?: string
}

// Shared single-choice field keeps display labels available before the popup opens.
export function SelectField({
  value,
  onValueChange,
  options,
  disabled,
  className,
  id,
  "aria-label": ariaLabel,
}: {
  value: string
  onValueChange: (value: string) => void
  options: readonly SelectOption[]
  disabled?: boolean
  className?: string
  id?: string
  "aria-label"?: string
}) {
  return (
    <Select
      items={options}
      value={value}
      onValueChange={(next) => {
        if (next !== null) onValueChange(next)
      }}
      disabled={disabled}
    >
      <SelectTrigger
        id={id}
        aria-label={ariaLabel}
        className={cn("max-w-full min-w-0", className)}
      >
        <SelectValue>
          {(current: unknown) => {
            const option = options.find((item) => item.value === current)
            return (
              <>
                {option?.color && <ColorDot color={option.color} />}
                {option?.label ?? ""}
              </>
            )
          }}
        </SelectValue>
      </SelectTrigger>
      <SelectContent
        align="start"
        alignItemWithTrigger={false}
        className="max-w-[calc(100vw-2rem)]"
      >
        {options.map((option) => (
          <SelectItem
            key={option.value}
            value={option.value}
            disabled={option.disabled}
          >
            {option.color && <ColorDot color={option.color} />}
            {option.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}
