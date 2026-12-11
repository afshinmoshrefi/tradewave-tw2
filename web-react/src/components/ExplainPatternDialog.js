import React, { useEffect, useMemo, useState } from 'react'
import { Chart } from 'chart.js'
import { buildPatternArticle, patternArticleText } from './patternArticle'
import { chartCanvasAtScale } from './publishExport'
import './styles/ExplainPatternDialog.css'

// The chart pictures for the article: the bar chart and the trend chart exactly as they
// are drawn now (the trend chart keeps its zoom), redrawn once at 2x for sharpness.
const chartImage = (canvas) => {
  try {
    const copy = canvas && Chart.getChart(canvas) ? chartCanvasAtScale(canvas, 2) : null
    return copy ? copy.toDataURL('image/png') : ''
  } catch (e) {
    return ''
  }
}
const biggestChartCanvas = (root) => {
  if (!root) return null
  const canvases = [...root.querySelectorAll('canvas')].filter(canvas => Chart.getChart(canvas))
  return canvases.sort((a, b) => (b.width * b.height) - (a.width * a.height))[0] || null
}
export const captureArticleImages = () => {
  const zoom = document.querySelector('select[aria-label="Trend chart zoom"]')
  const trendRoot = zoom ? (zoom.closest('.swiper-slide') || zoom.closest('.seasonal-chart-parent')) : null
  return {
    bar: chartImage(biggestChartCanvas(document.querySelector('.seasonal-barchart-parent'))),
    trend: chartImage(biggestChartCanvas(trendRoot)),
  }
}

export const ExplainPatternDialog = ({ UITheme, onClose, symbol, company, startDate, daysOut, rows, stats, benchmarkReturn, named }) => {
  const article = useMemo(
    () => buildPatternArticle({ symbol, company, startDate, daysOut, rows, stats, benchmarkReturn, named }),
    [symbol, company, startDate, daysOut, rows, stats, benchmarkReturn, named],
  )
  const [images, setImages] = useState({})
  const [copied, setCopied] = useState('')
  useEffect(() => { if (article) setImages(captureArticleImages()) }, [article])
  useEffect(() => {
    const onKey = event => { if (event.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])

  const copy = () => {
    const done = () => setCopied('Copied.')
    const text = patternArticleText(article)
    if (navigator.clipboard?.writeText) navigator.clipboard.writeText(text).then(done, () => setCopied('Copy did not work in this browser.'))
    else setCopied('Copy did not work in this browser.')
  }

  return (
    <div className="tw-explain-cover" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <div className={`tw-explain-dialog tw-explain-${UITheme === 'light' ? 'light' : 'dark'}`} role="dialog" aria-modal="true" aria-label="Explain This Pattern">
        <div className="tw-explain-top">
          <span className="tw-explain-tag">Explain This Pattern</span>
          <button type="button" className="tw-explain-close" aria-label="Close" onClick={onClose}>×</button>
        </div>
        {!article ? (
          <p className="tw-explain-empty">Load a pattern first. The explanation uses the pattern on the screen.</p>
        ) : (
          <article className="tw-explain-body">
            <h2>{article.headline}</h2>
            {article.alert && <p className={`tw-explain-alert tw-explain-alert--${article.alert.level}`} role="note">{article.alert.text}</p>}
            {article.sections.map(section => (
              <section key={section.id}>
                <h3>{section.heading}</h3>
                {section.image && images[section.image] && (
                  <img className="tw-explain-chart" src={images[section.image]} alt={`${section.image === 'bar' ? 'Bar chart' : 'Trend chart'} for ${String(symbol).toUpperCase()}`} />
                )}
                {section.paragraphs.map(text => <p key={text}>{text}</p>)}
              </section>
            ))}
            <p className="tw-explain-footer">{article.footer}</p>
          </article>
        )}
        {article && (
          <div className="tw-explain-actions">
            {copied && <span className="tw-explain-copied" aria-live="polite">{copied}</span>}
            <button type="button" className="tw-explain-secondary" onClick={copy}>Copy Text</button>
            <button type="button" className="tw-explain-primary" onClick={onClose}>Close</button>
          </div>
        )}
      </div>
    </div>
  )
}

export default ExplainPatternDialog
