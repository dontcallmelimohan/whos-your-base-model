const englishNumber = new Intl.NumberFormat('en-US', { maximumFractionDigits: 20 })

export function formatNumber(value: number | null | undefined): string {
  return value == null ? '—' : englishNumber.format(value)
}
