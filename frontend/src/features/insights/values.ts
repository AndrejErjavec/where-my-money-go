// Presentation helpers. Money stays exact (BigInt cents); only drawing ratios
// become floating-point numbers.
export function cents(amount: string): bigint {
  return BigInt(amount.replace(".", ""))
}

export function fromCents(value: bigint): string {
  const size = value < 0n ? -value : value
  return `${value < 0n ? "-" : ""}${size / 100n}.${String(size % 100n).padStart(2, "0")}`
}

/** `+12.00`, `-12.00` or `0.00`. */
export function signed(amount: string): string {
  return cents(amount) > 0n ? `+${amount}` : amount
}

export function difference(left: string, right: string): string {
  return fromCents(cents(left) - cents(right))
}

const monthNames = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
]

/** `2026-03` as `Mar 2026`, or `Mar 26` for axis labels. */
export function monthLabel(month: string, short = false): string {
  const [year, number] = month.split("-")
  return `${monthNames[Number(number) - 1]} ${short ? year.slice(2) : year}`
}

export function monthRange(month: string) {
  const [year, number] = month.split("-").map(Number)
  const last = new Date(Date.UTC(year, number, 0)).getUTCDate()
  return { date_from: `${month}-01`, date_to: `${month}-${last}` }
}

/** Round axis values, in whole currency units, covering `low`..`high` and zero. */
export function axisTicks(low: number, high: number): number[] {
  const bottom = Math.min(0, low)
  const top = Math.max(0, high)
  const rough = (top - bottom || 1) / 4
  const scale = 10 ** Math.floor(Math.log10(rough))
  const step = [1, 2, 5, 10].find((item) => item * scale >= rough)! * scale
  const ticks = []
  for (
    let index = Math.floor(bottom / step);
    index <= Math.ceil(top / step);
    index++
  ) {
    ticks.push(index * step)
  }
  return ticks.length > 1 ? ticks : [0, step]
}

export function tickLabel(value: number): string {
  return Math.abs(value) >= 10_000
    ? `${value / 1000}K`
    : value.toLocaleString("en-US")
}
