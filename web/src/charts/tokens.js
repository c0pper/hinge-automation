const FALLBACKS = {
  surface: '#ffffff',
  surfaceAlt: '#eef0f8',
  text: '#191c24',
  muted: '#4b5565',
  border: '#cbd5e1',
  grid: '#e2e8f0',
  primary: '#4f46e5',
  onPrimary: '#ffffff',
  secondary: '#5e5c71',
  tertiary: '#b45309',
  success: '#059669',
  error: '#b91c1c',
  fontFamily: "Inter, system-ui, sans-serif",
}

const EXTRA_PALETTE = [
  '#8b5cf6',
  '#06b6d4',
  '#f59e0b',
  '#10b981',
  '#ec4899',
  '#6366f1',
  '#14b8a6',
]

export function readChartTokens() {
  if (typeof window === 'undefined' || typeof document === 'undefined') {
    return defaultChartTokens()
  }
  const styles = getComputedStyle(document.documentElement)
  const get = (name, fallback) =>
    styles.getPropertyValue(name).trim() || fallback
  const primary = get('--md-sys-color-primary', FALLBACKS.primary)
  const secondary = get('--md-sys-color-secondary', FALLBACKS.secondary)
  const tertiary = get('--md-sys-color-tertiary', FALLBACKS.tertiary)
  const success = get('--md-sys-color-success', FALLBACKS.success)
  const error = get('--md-sys-color-error', FALLBACKS.error)
  const palette = [primary, secondary, tertiary, success, ...EXTRA_PALETTE].filter(
    (color, index, list) => list.indexOf(color) === index,
  )
  return {
    surface: get('--md-sys-color-surface', FALLBACKS.surface),
    surfaceAlt: get(
      '--md-sys-color-surface-container',
      FALLBACKS.surfaceAlt,
    ),
    text: get('--md-sys-color-on-surface', FALLBACKS.text),
    muted: get('--md-sys-color-on-surface-variant', FALLBACKS.muted),
    border: get('--md-sys-color-outline', FALLBACKS.border),
    grid: get('--md-sys-color-outline-variant', FALLBACKS.grid),
    primary,
    onPrimary: get('--md-sys-color-on-primary', FALLBACKS.onPrimary),
    secondary,
    tertiary,
    success,
    error,
    palette,
    fontFamily: get('--font-sans', FALLBACKS.fontFamily),
  }
}

export function defaultChartTokens() {
  return {
    ...FALLBACKS,
    palette: [
      FALLBACKS.primary,
      FALLBACKS.secondary,
      FALLBACKS.tertiary,
      FALLBACKS.success,
      ...EXTRA_PALETTE,
    ],
  }
}

export function prefersReducedMotion() {
  try {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches
  } catch {
    return false
  }
}
