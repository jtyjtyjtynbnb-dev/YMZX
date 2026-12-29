export function fmt(value, unit = '') {
  if (value === null || value === undefined || value === '') return '—'
  return unit ? `${value} ${unit}` : String(value)
}

export function statusTone(status) {
  return {
    运行: 'normal',
    检修: 'attention',
    报警: 'critical',
    停机: 'unknown'
  }[status] || 'unknown'
}

export function severityClass(severity) {
  const s = String(severity || '').toLowerCase()
  if (s === 'critical' || s === '高') return 'sev-critical'
  if (s === 'high') return 'sev-high'
  if (s === 'medium' || s === 'warning' || s === '中') return 'sev-medium'
  return 'sev-low'
}

export function levelTone(level) {
  if (level === '高') return 'critical'
  if (level === '中') return 'attention'
  return 'unknown'
}

export function trendLabels(points = 24) {
  const labels = []
  for (let i = points - 1; i >= 0; i -= 1) {
    const d = new Date(Date.now() - i * 3600 * 1000)
    labels.push(`${String(d.getHours()).padStart(2, '0')}:00`)
  }
  return labels
}

export function trendSeries(base = 100, seed = 1, points = 24) {
  const out = []
  for (let i = 0; i < points; i += 1) {
    const wave = Math.sin((i + seed) / 3.1) * 0.08 + Math.sin((i + seed) / 7.3) * 0.05
    out.push(Math.max(0, Math.round(base * (1 + wave) * 100) / 100))
  }
  return out
}

export function countBy(items = [], keyFn) {
  return items.reduce((acc, item) => {
    const key = keyFn(item)
    acc[key] = (acc[key] || 0) + 1
    return acc
  }, {})
}
