// TradeWave Study: a real PDF file of this session's studies (TW-TASK-0038).
// Every number is a server value from /Study; this file only lays them out.
// jsPDF loads only when the user asks for a PDF, so the app does not grow.

const PAGE_TOP = 50
const MARGIN = 40
const GREEN = [46, 157, 79]
const RED = [208, 69, 58]
const GREY = [90, 90, 90]
const LINE = [205, 205, 205]

const isNumber = value => typeof value === 'number' && Number.isFinite(value)
const signed = value => (isNumber(value) ? `${value > 0 ? '+' : ''}${value.toFixed(2)}%` : '-')
const whole = value => (isNumber(value) ? `${Math.round(value)}%` : '-')

// entries: [{ sentence, yearsLabel, query, response }]; lines(entry) gives the
// verdict and meaning sentences already shown on screen.
export const buildStudyPdf = (JsPDF, entries, { lines, printedOn }) => {
  const doc = new JsPDF({ unit: 'pt', format: 'letter' })
  const pageW = doc.internal.pageSize.getWidth()
  const pageH = doc.internal.pageSize.getHeight()
  const width = pageW - MARGIN * 2
  let y = PAGE_TOP

  const ensure = (height) => {
    if (y + height > pageH - MARGIN) { doc.addPage(); y = PAGE_TOP }
  }
  const font = (size, bold = false, color = [0, 0, 0]) => {
    doc.setFont('helvetica', bold ? 'bold' : 'normal')
    doc.setFontSize(size)
    doc.setTextColor(...color)
  }
  const para = (text, { size = 10, bold = false, color, gap = 2 } = {}) => {
    font(size, bold, color)
    doc.splitTextToSize(String(text), width).forEach((line) => {
      ensure(size * 1.35)
      doc.text(line, MARGIN, y)
      y += size * 1.35
    })
    y += gap
  }
  const rule = () => {
    doc.setDrawColor(...LINE)
    doc.line(MARGIN, y, pageW - MARGIN, y)
  }

  para('TradeWave Study', { size: 18, bold: true, gap: 0 })
  para(`Made ${printedOn}`, { size: 9, color: GREY, gap: 8 })

  // The compare table when there is more than one study.
  if (entries.length > 1) {
    const cols = [MARGIN, MARGIN + 290, MARGIN + 350, MARGIN + 415, MARGIN + 475]
    font(8.5, true, GREY)
    ensure(24)
    ;['Question', 'Matched', '% Up when matched', '% Up other years', 'Average when matched'].forEach((label, i) => {
      doc.text(doc.splitTextToSize(label, i === 0 ? 280 : 58), cols[i], y)
    })
    y += 22
    entries.forEach((entry, number) => {
      const matching = entry.response.summary?.matching
      const others = entry.response.summary?.others
      font(9, true)
      const question = doc.splitTextToSize(`${number + 1}. ${entry.sentence}`, 280)
      const height = question.length * 12 + 14
      ensure(height)
      rule()
      y += 12
      doc.text(question, cols[0], y)
      font(9)
      doc.text(`${entry.response.matched_count} of ${entry.response.pair_count}`, cols[1], y)
      doc.text(whole(matching?.pct_up), cols[2], y)
      doc.text(whole(others?.pct_up), cols[3], y)
      doc.text(signed(matching?.average), cols[4], y)
      font(8, false, GREY)
      doc.text(entry.yearsLabel, cols[0], y + question.length * 12)
      y += height - 2
    })
    rule()
    y += 14
  }

  // Each study: question, verdict, meaning, then the years with bars.
  entries.forEach((entry, number) => {
    ensure(90)
    y += 8
    para(`${entries.length > 1 ? `${number + 1}. ` : ''}${entry.sentence}`, { size: 13, bold: true, gap: 0 })
    para(`Looking back ${entry.yearsLabel}`, { size: 9, color: GREY, gap: 4 })
    const { verdict, meaning } = lines(entry)
    verdict.forEach(line => para(line, { size: 10, bold: true }))
    if (meaning) para(`What this means: ${meaning}`, { size: 10, gap: 6 })

    const pairs = entry.response.pairs || []
    if (!pairs.length) return
    const cols = [MARGIN, MARGIN + 50, MARGIN + 150, MARGIN + 210, MARGIN + 300]
    const barWidth = pageW - MARGIN - cols[4]
    const scale = Math.max(1, ...pairs.map(pair => Math.abs(pair.then_return || 0)))
    const header = () => {
      font(8.5, true, GREY)
      ;['Year', entry.query.whenSubject, 'Matched', entry.query.thenSubject].forEach((label, i) => doc.text(String(label), cols[i], y))
      y += 6
      rule()
      y += 11
    }
    ensure(40)
    header()
    pairs.forEach((pair) => {
      if (y + 14 > pageH - MARGIN) { doc.addPage(); y = PAGE_TOP; header() }
      font(9)
      doc.text(String(pair.then_year), cols[0], y)
      doc.text(signed(pair.when_return), cols[1], y)
      doc.text(pair.matched ? 'yes' : '', cols[2], y)
      doc.text(signed(pair.then_return), cols[3], y)
      const size = (Math.abs(pair.then_return || 0) / scale) * barWidth
      if (size > 0) {
        doc.setFillColor(...(pair.then_return >= 0 ? GREEN : RED))
        doc.rect(cols[4], y - 7, size, 8, 'F')
      }
      y += 14
    })
    y += 4
  })

  const note = entries[0]?.response?.conventions
  if (note) { y += 6; para(note, { size: 8, color: GREY }) }
  return doc
}

// Load jsPDF on demand, build the file and save it.
export const downloadStudyPdf = async (entries, lines) => {
  const { jsPDF: JsPDF } = await import('jspdf')
  const today = new Date()
  const doc = buildStudyPdf(JsPDF, entries, { lines, printedOn: today.toLocaleDateString() })
  doc.save(`tradewave-study-${today.toISOString().slice(0, 10)}.pdf`)
}
