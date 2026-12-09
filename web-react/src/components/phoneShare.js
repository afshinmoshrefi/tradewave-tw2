// Phone "Share chart" (owner 2026-12-09): one tap makes one publish-quality picture of
// the chart page on screen and hands it to the phone's share screen (X, messages,
// Photos). No share screen (most desktop browsers): the picture downloads instead.
// Display only: every number is what the page already shows.

import { Chart } from 'chart.js'
import { captureDom, chartCanvasAtScale, composePublishImage, downloadCanvasPng, publishFileName, publishTitles } from './publishExport'
import { phonePageName } from './PhonePageIndicator'

// Phone slide name -> the publish part used for titles and file names.
const PART_OF = { bar_chart: 'bar', seasonal_chart: 'trend', trade_detail: 'stats', price_chart: 'price' }

export const phoneShareTitle = (info, slide) => {
  const titles = publishTitles(info)
  const part = PART_OF[slide]
  if (part) return titles[part]
  const who = info.company ? `${info.company} (${info.symbol})` : String(info.symbol || '')
  return { title: `${who}: ${phonePageName(slide) || 'Chart'}`, sub: titles.bar.sub }
}

export const phoneSharePart = (slide) => PART_OF[slide] || String(slide || 'chart').replace(/_/g, '-')

// The biggest drawn Chart.js canvas on the slide, or null (a table page).
const chartCanvasOn = (element) => {
  const canvases = [...element.querySelectorAll('canvas')].filter(canvas => Chart.getChart(canvas) && canvas.width > 0)
  return canvases.sort((a, b) => (b.width * b.height) - (a.width * a.height))[0] || null
}

// The picture of one slide: a chart page uses its canvas, any other page its HTML.
export const makePhoneShareImage = async (slideElement, info, slide, background) => {
  if (!slideElement) return null
  const title = phoneShareTitle(info, slide)
  const canvas = chartCanvasOn(slideElement)
  const source = canvas ? chartCanvasAtScale(canvas) : await captureDom(slideElement, background)
  return source ? composePublishImage(source, title, background) : null
}

// A PNG File from a canvas without waiting, so the share screen opens inside the tap
// (iPhone Safari refuses a share that starts after an await).
export const canvasPngFile = (canvas, fileName) => {
  const data = canvas.toDataURL('image/png')
  const bytes = atob(data.split(',')[1])
  const array = new Uint8Array(bytes.length)
  for (let i = 0; i < bytes.length; i += 1) array[i] = bytes.charCodeAt(i)
  return new File([array], fileName, { type: 'image/png' })
}

export const canShareFile = (file) => {
  try { return Boolean(navigator.canShare && navigator.share && navigator.canShare({ files: [file] })) } catch (e) { return false }
}

// 'shared' | 'cancelled' | 'needs_tap' (the browser wants a fresh tap) | 'downloaded' | 'failed'
export const shareOrDownload = async (canvas, file, title) => {
  if (canShareFile(file)) {
    try {
      await navigator.share({ files: [file], title })
      return 'shared'
    } catch (error) {
      if (error && error.name === 'AbortError') return 'cancelled'
      if (error && error.name === 'NotAllowedError') return 'needs_tap'
    }
  }
  return (await downloadCanvasPng(canvas, file.name)) ? 'downloaded' : 'failed'
}

export const phoneShareFileName = (info, slide, background) => publishFileName(info, phoneSharePart(slide), background)
