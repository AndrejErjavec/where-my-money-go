/** Formats an ISO `yyyy-MM-dd` date as `dd. MM. yyyy`; other text is returned unchanged. */
export function formatDate(value: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value)
  return match ? `${match[3]}. ${match[2]}. ${match[1]}` : value
}
