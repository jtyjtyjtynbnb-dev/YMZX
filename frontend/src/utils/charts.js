export const PALETTE = ['#3fc1d4', '#3ddc97', '#f0b64b', '#f26d6d', '#8b9df0', '#c792ea']

const GRID = 'rgba(30, 50, 68, .5)'
const TICK = { color: '#5f7688', font: { size: 10 } }
const TOOLTIP = {
  backgroundColor: '#122232',
  borderColor: '#2b465c',
  borderWidth: 1,
  titleColor: '#e7f1f8',
  bodyColor: '#cfe0ec',
  padding: 10
}

export function lineOptions(unit) {
  return {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { mode: 'index', intersect: false },
    plugins: {
      legend: { labels: { color: '#8ea6b8', boxWidth: 10, boxHeight: 10, font: { size: 11 } } },
      tooltip: TOOLTIP
    },
    scales: {
      x: { grid: { color: GRID }, ticks: { maxTicksLimit: 8, ...TICK } },
      y: {
        grid: { color: GRID },
        ticks: TICK,
        title: unit ? { display: true, text: unit, color: '#5f7688', font: { size: 10 } } : undefined
      }
    }
  }
}

export function barOptions(unit, horizontal = false) {
  return {
    responsive: true,
    maintainAspectRatio: false,
    indexAxis: horizontal ? 'y' : 'x',
    plugins: { legend: { display: false }, tooltip: TOOLTIP },
    scales: horizontal
      ? {
          x: { grid: { color: GRID }, ticks: TICK, title: unit ? { display: true, text: unit, color: '#5f7688', font: { size: 10 } } : undefined },
          y: { grid: { color: GRID }, ticks: TICK }
        }
      : {
          x: { grid: { color: GRID }, ticks: TICK },
          y: { grid: { color: GRID }, ticks: TICK, title: unit ? { display: true, text: unit, color: '#5f7688', font: { size: 10 } } : undefined }
        }
  }
}

export function donutOptions() {
  return {
    responsive: true,
    maintainAspectRatio: false,
    cutout: '62%',
    plugins: {
      legend: { position: 'bottom', labels: { color: '#8ea6b8', boxWidth: 9, boxHeight: 9, font: { size: 11 } } },
      tooltip: TOOLTIP
    }
  }
}
