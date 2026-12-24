import type { Theme } from '@/shared/theme'

export const mapPalette = {
  light: {
    background: '#f4f7fb',
    clusterOutline: '#42618450',
    clusterLabel: '#304b68',
    selected: '#183e60',
  },
  dark: {
    background: '#070a12',
    clusterOutline: '#9eb5e735',
    clusterLabel: '#c2d1ed',
    selected: '#ffffff',
  },
} satisfies Record<Theme, Record<string, string>>
