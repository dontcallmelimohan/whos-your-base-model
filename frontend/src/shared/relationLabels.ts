import type { RelationType } from './types'

export const relationLabels: Record<RelationType, string> = {
  finetune: 'Fine-tuning',
  adapter: 'Adapter',
  quantized: 'Quantization',
  merge: 'Merge',
  unknown: 'Unspecified',
}

export function relationLabel(value: string): string {
  return relationLabels[value as RelationType] ?? value
}
