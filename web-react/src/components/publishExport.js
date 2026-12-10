// Publish-quality downloads (owner 2026-12-07): the Wave Viewer download icon offers
// the screen as viewed plus each chart on its own, sharp enough for an article or a
// blog, on a white or a black background. Display only: every number is what the
// charts already show. The trend chart keeps its zoom.
//
// Charts are Chart.js canvases. Each one is redrawn once at PUBLISH_SCALE x its
// pixels (Chart.js devicePixelRatio), copied, and put back, all in one synchronous
// step so React never sees the changed ratio. DOM parts (the screen, the stats
// Pattern Stats) go through html2canvas at the same scale.

import { Chart } from 'chart.js'

export const PUBLISH_SCALE = 3

// Every download is made at one fixed layout width (owner 2026-12-10). The screen as
// viewed can be narrow (opportunity panel open, small window), and then the control
// bar squeezes and its controls are cut off. 1440 CSS px is wider than the widest
// toolbar mode (full titles from 1360 px), so no control is ever cut, and the
// pictures look the same on every monitor.
export const CAPTURE_WIDTH = 1440
export const CAPTURE_MIN_HEIGHT = 900

// Lay the Wave Viewer out at CAPTURE_WIDTH for the duration of a download. The charts
// and the toolbar follow their containers, so they redraw at that width. Returns a
// function that puts back exactly the style values it changed.
export const widenForCapture = (element, width = CAPTURE_WIDTH) => {
  if (!element) return () => {}
  const rect = element.getBoundingClientRect()
  const set = {
    position: 'fixed', left: '0px', top: `${Math.max(0, Math.round(rect.top))}px`,
    width: `${width}px`, height: `${Math.max(Math.round(rect.height), CAPTURE_MIN_HEIGHT)}px`,
    flex: 'none', zIndex: '2990', // under the download dialog (3000)
  }
  const before = {}
  Object.keys(set).forEach((key) => { before[key] = element.style[key] })
  Object.assign(element.style, set)
  window.dispatchEvent(new Event('resize'))
  return () => {
    Object.assign(element.style, before)
    window.dispatchEvent(new Event('resize'))
  }
}
export const PUBLISH_BACKGROUNDS = {
  white: { fill: '#ffffff', title: '#111111', sub: '#555555', theme: 'light' },
  black: { fill: '#000000', title: '#f2f2f2', sub: '#b0b0b0', theme: 'dark' },
}
export const PUBLISH_ITEMS = [
  { id: 'screen', label: 'The screen as you see it' },
  { id: 'bar', label: 'Bar chart' },
  { id: 'trend', label: 'Trend chart (with its zoom)' },
  { id: 'stats', label: 'Pattern Stats' },
  { id: 'price', label: 'Price chart' },
]

const pad = n => String(n).padStart(2, '0')
const mmdd = iso => String(iso || '').slice(5, 10)
const addDays = (iso, days) => {
  const d = new Date(`${iso}T00:00:00Z`)
  if (Number.isNaN(d.getTime())) return ''
  d.setUTCDate(d.getUTCDate() + days)
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`
}

// "KO-07-15-to-08-11-28d-trend-white.png": the symbol, the window, the part, the background.
export const publishFileName = ({ symbol, startDate, daysOut }, part, background) => {
  const end = addDays(startDate, Number(daysOut) - 1)
  const sym = String(symbol || 'chart').replace(/[^A-Za-z0-9.^_-]/g, '')
  const window = startDate && end ? `-${mmdd(startDate)}-to-${mmdd(end)}-${Number(daysOut)}d` : ''
  return `${sym}${window}-${part}-${background}.png`
}

// Titles name the security, the window and the lookback, like every TradeWave label.
export const publishTitles = ({ symbol, company, startDate, daysOut, years }) => {
  const end = addDays(startDate, Number(daysOut) - 1)
  const who = company ? `${company} (${symbol})` : String(symbol || '')
  const window = startDate && end ? `${mmdd(startDate)} to ${mmdd(end)}, ${Number(daysOut)} days` : ''
  const lookback = years ? `${years}-Year ` : ''
  return {
    screen: { title: `${who}: ${lookback}Seasonal Pattern`, sub: window },
    bar: { title: `${who}: ${lookback}Returns by Year`, sub: window },
    trend: { title: `${who}: ${lookback}Trend Chart`, sub: window ? `Pattern window ${window}` : '' },
    stats: { title: `${who}: ${lookback}Pattern Stats`, sub: window },
    price: { title: `${who}: Price Chart`, sub: window ? `Pattern window ${window}` : '' },
  }
}

// One Chart.js canvas at `scale` x its pixels, as a new canvas (the chart is put back).
export const chartCanvasAtScale = (canvas, scale = PUBLISH_SCALE) => {
  const chart = canvas && Chart.getChart(canvas)
  if (!chart) return null
  const before = chart.options.devicePixelRatio
  const copy = document.createElement('canvas')
  try {
    chart.options.devicePixelRatio = scale
    chart.resize()
    chart.update('none')
    copy.width = chart.canvas.width
    copy.height = chart.canvas.height
    copy.getContext('2d').drawImage(chart.canvas, 0, 0)
  } finally {
    chart.options.devicePixelRatio = before
    chart.resize()
    chart.update('none')
  }
  return copy
}

// The picture on a plain background, with a title, a subtitle and the source line.
export const composePublishImage = (source, { title, sub }, background, scale = PUBLISH_SCALE) => {
  const colors = PUBLISH_BACKGROUNDS[background] || PUBLISH_BACKGROUNDS.white
  const s = scale
  const side = 24 * s
  const head = (sub ? 78 : 54) * s
  const foot = 34 * s
  const out = document.createElement('canvas')
  out.width = source.width + side * 2
  out.height = source.height + head + foot
  const ctx = out.getContext('2d')
  ctx.fillStyle = colors.fill
  ctx.fillRect(0, 0, out.width, out.height)
  ctx.textBaseline = 'alphabetic'
  ctx.fillStyle = colors.title
  ctx.font = `700 ${22 * s}px Arial, Helvetica, sans-serif`
  ctx.fillText(title, side, 34 * s)
  if (sub) {
    ctx.fillStyle = colors.sub
    ctx.font = `400 ${15 * s}px Arial, Helvetica, sans-serif`
    ctx.fillText(sub, side, 60 * s)
  }
  ctx.drawImage(source, side, head)
  ctx.fillStyle = colors.sub
  ctx.font = `400 ${13 * s}px Arial, Helvetica, sans-serif`
  ctx.textAlign = 'right'
  ctx.fillText('Source: TradeWave.ai', out.width - side, out.height - 12 * s)
  return out
}

export const downloadCanvasPng = (canvas, fileName) => new Promise((resolve) => {
  canvas.toBlob((blob) => {
    if (!blob) { resolve(false); return }
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = fileName
    document.body.appendChild(link)
    link.click()
    link.remove()
    setTimeout(() => URL.revokeObjectURL(url), 2000)
    resolve(true)
  }, 'image/png')
})

export const captureDom = async (element, background, scale = PUBLISH_SCALE) => {
  const module = await import('html2canvas')
  const html2canvas = module.default || module
  const rect = element.getBoundingClientRect()
  return html2canvas(element, {
    scale,
    // The widened viewer can reach past a small window; render the whole of it.
    windowWidth: Math.max(window.innerWidth, Math.ceil(rect.right)),
    windowHeight: Math.max(window.innerHeight, Math.ceil(rect.bottom)),
    backgroundColor: (PUBLISH_BACKGROUNDS[background] || PUBLISH_BACKGROUNDS.white).fill,
    useCORS: true,
    allowTaint: true,
    logging: false,
  })
}

export const wait = ms => new Promise(resolve => setTimeout(resolve, ms))
