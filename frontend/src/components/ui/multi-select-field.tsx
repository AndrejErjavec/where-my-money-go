import { cn } from "cn"
import { ColorDot } from "./color-dot"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "./select"

interface MultiSelectOption {
  value: string
  label: string
  // Optional marker shown before the label, e.g. a category color. `null`
  // renders the dashed "no color" marker.
  color?: string | null
}

// Shared multiple-choice field: the popup stays open while options are toggled.
// The trigger summarises the selection; an empty selection shows `placeholder`.
export function MultiSelectField({
  value,
  onValueChange,
  options,
  placeholder,
  disabled,
  className,
  id,
  "aria-label": ariaLabel,
}: {
  value: readonly string[]
  onValueChange: (value: string[]) => void
  options: readonly MultiSelectOption[]
  placeholder: string
  disabled?: boolean
  className?: string
  id?: string
  "aria-label"?: string
}) {
  const selected = options.filter((option) => value.includes(option.value))
  return (
    <Select
      multiple
      items={options}
      value={value}
      onValueChange={(next) => onValueChange(next)}
      disabled={disabled}
    >
      <SelectTrigger
        id={id}
        aria-label={ariaLabel}
        className={cn("max-w-full min-w-0", className)}
      >
        <SelectValue className="min-w-0">
          {() =>
            selected.length === 0 ? (
              <span className="text-muted-foreground">{placeholder}</span>
            ) : selected.length === 1 ? (
              <>
                {selected[0].color !== undefined && (
                  <ColorDot color={selected[0].color} />
                )}
                <span className="truncate">{selected[0].label}</span>
              </>
            ) : (
              `${selected.length} selected`
            )
          }
        </SelectValue>
      </SelectTrigger>
      <SelectContent
        align="start"
        alignItemWithTrigger={false}
        className="max-w-[calc(100vw-2rem)]"
      >
        {options.map((option) => (
          <SelectItem key={option.value} value={option.value}>
            {option.color !== undefined && <ColorDot color={option.color} />}
            {option.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}
