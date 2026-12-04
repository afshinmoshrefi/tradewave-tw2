import React from 'react'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import {
  StudyDialog, shareTargets, addToSession, autoThenWindow, csvCell, studyCsv, studySessionEntry, buildStudyQuery, customWindow, lastCompletedMonth, lastCompletedQuarter,
  quarterWindow, resolveWindow, savedStudyOf, studyFollowUps, studyToQuery, studyChartData, studyChartGroups, studyChartRange, studyLiveLine, studyMeaning, studyPathLine, studySentence, studyVerdict, studyViewerLink, studyYearsLabel,
} from './StudyDialog'
import { twFetch } from './twFetch'
import { deleteSavedStudy, deleteSharedStudy, listSavedStudies, saveStudy, shareStudy } from './studyService'

jest.mock('react-chartjs-2', () => {
  const React = require('react')
  return {
    Bar: ({ data, options }) => (
      <canvas
        data-testid="study-chart"
        data-labels={data.labels.join(',')}
        data-colors={data.datasets[0].backgroundColor.join('|')}
        data-tooltip={options.plugins.tooltip.callbacks.label({ dataIndex: 0 })}
        data-tick={options.scales.y.ticks.callback(5)}
        onClick={() => options.onClick({}, [{ index: 0 }])}
      />
    ),
  }
})
jest.mock('./twFetch', () => ({ twFetch: jest.fn() }))
jest.mock('./studyService', () => ({
  ...jest.requireActual('./studyService'),
  listSavedStudies: jest.fn(async () => ({ studies: [] })),
  saveStudy: jest.fn(),
  deleteSavedStudy: jest.fn(),
  shareStudy: jest.fn(),
  deleteSharedStudy: jest.fn(),
}))
const pdfDoc = { texts: [] }
jest.mock('jspdf', () => ({
  jsPDF: jest.fn().mockImplementation(() => {
    pdfDoc.texts = []
    pdfDoc.saved = ''
    return {
      internal: { pageSize: { getWidth: () => 612, getHeight: () => 792 } },
      setFont: () => {}, setFontSize: () => {}, setTextColor: () => {}, setDrawColor: () => {}, setFillColor: () => {},
      line: () => {}, rect: () => {}, addPage: () => {},
      splitTextToSize: text => [text],
      text: (value) => { pdfDoc.texts.push([].concat(value).join(' ')) },
      save: (name) => { pdfDoc.saved = name },
    }
  }),
}), { virtual: false })

const DEC_1_2026 = new Date('2026-12-01T15:00:00Z')
const stats = (count, up, pctUp, average, median) => ({ count, up, down: count - up, pct_up: pctUp, average, median })
const fixture = {
  request: { resourceID: '7', symbol: 'CL', condition: 'down', pe: 'cons', years: 20, when_start: '2026-11-01', when_days: 30, then_start: '2026-12-01', then_days: 31, year_offset: 0 },
  pairs: [
    { when_year: 2007, then_year: 2007, when_return: -5.11, then_return: 7.47, then_mfe: 9.64, then_mae: -3.91, matched: true },
    { when_year: 2008, then_year: 2008, when_return: 3.2, then_return: -2.5, then_mfe: 1.1, then_mae: -6.02, matched: false },
  ],
  live: { when_year: 2026, then_year: 2026, when_state: 'done', when_return: -14.28, condition_met: true, then_state: 'waiting', then_return: null },
  summary: { matching: stats(13, 6, 46.15, -1.78, -0.85), others: stats(7, 5, 71.43, 2.31, 1.9), all: stats(20, 11, 55, -0.35, 0.42) },
  matched_count: 13,
  pair_count: 20,
  small_sample: false,
  small_sample_years: 8,
  conventions: 'Returns and statistics are TradeWave engine values. History only, not a forecast.',
}
const ok = body => ({ ok: true, status: 200, json: async () => body })
const renderDialog = (props = {}) => render(
  <StudyDialog onClose={() => {}} UITheme="dark" resourceID="7" symbol="CL" marketLabel="Futures" token="test-token" now={DEC_1_2026} {...props} />,
)
const studyCalls = () => twFetch.mock.calls.filter(call => call[0].includes('/Study?'))
const lastParams = () => new URLSearchParams(twFetch.mock.calls[twFetch.mock.calls.length - 1][0].split('?')[1])

afterEach(() => { jest.clearAllMocks(); window.sessionStorage.clear() })
beforeEach(() => { listSavedStudies.mockResolvedValue({ studies: [] }) })

const STUDY_KEYS = { resourceID: '7', symbol: 'CL', then_resourceID: '7', then_symbol: 'CL' }
const typedStudy = (extra = {}) => ({
  condition: 'down', when: { mode: 'month', month: 11 }, then: null, years: '20', pe: 'cons',
  when_symbol: 'CL', when_resourceID: '7', when_label: 'Crude Oil',
  when_options: [{ resourceID: '7', label: 'Futures', name: 'Crude Oil' }, { resourceID: '2', label: 'US stocks', name: 'Colgate-Palmolive Company' }],
  then_symbol: 'XOM', then_resourceID: '2', then_label: 'Exxon Mobil Corp',
  then_options: [{ resourceID: '2', label: 'US stocks', name: 'Exxon Mobil Corp' }],
  ...extra,
})
const ask = (text) => {
  fireEvent.change(screen.getByLabelText('Type your question'), { target: { value: text } })
  fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
}

test('the question box has focus and a ready question runs November -> December with no AI call', async () => {
  twFetch.mockResolvedValue(ok(fixture))
  renderDialog()
  expect(screen.getByRole('dialog', { name: 'Ask a Question' })).toBeInTheDocument()
  expect(screen.getByLabelText('Type your question')).toHaveFocus()
  expect(screen.queryByText('Auto')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Ask' })).toBeDisabled()
  fireEvent.click(screen.getByRole('button', { name: 'When CL was down in November, what did CL do in December?' }))
  await waitFor(() => expect(twFetch).toHaveBeenCalledTimes(1))
  expect(twFetch.mock.calls[0][0]).toMatch(/^\/appserver\/Study\?/)
  expect(Object.fromEntries(lastParams())).toEqual({
    ...STUDY_KEYS, condition: 'down', when_start: '11-01', when_days: '30',
    then_start: '12-01', then_days: '31', years: '20', pe: 'cons', token: 'test-token',
  })
  expect(await screen.findByText('When CL was down in November, what did CL do in December?')).toBeInTheDocument()
  expect(screen.getByText('Your question')).toBeInTheDocument()
  expect(screen.getByText('Looking back 20 years')).toBeInTheDocument()
  await screen.findAllByTestId('study-chart')
  expect(screen.getByLabelText('Ask a follow-up')).toBeInTheDocument()
  // Quick follow-ups change one thing and run without the AI.
  const chips = within(screen.getByRole('group', { name: 'Quick follow-ups' })).getAllByRole('button').map(b => b.textContent)
  expect(chips).toEqual(['What if CL November was up?', 'One month later: CL December, then CL January', 'Election years only', 'Look back 30 years'])
  fireEvent.click(screen.getByRole('button', { name: 'One month later: CL December, then CL January' }))
  expect(await screen.findByText('When CL was down in December, what did CL do in January?', { selector: '.tw-study-question-text' })).toBeInTheDocument()
  expect(screen.getByText('Your new question')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Election years only' }))
  expect(await screen.findByText('When CL was down in December, what did CL do in January? (election years only)', { selector: '.tw-study-question-text' })).toBeInTheDocument()
  expect(twFetch.mock.calls.filter(call => call[0].includes('/StudyQuestion'))).toHaveLength(0)
  // A cycle uses all the history there is; the user can shorten it.
  expect(twFetch.mock.calls[twFetch.mock.calls.length - 1][0]).toMatch(/years=100&pe=pe0/)
  expect(within(screen.getByRole('group', { name: 'Quick follow-ups' })).getByRole('button', { name: 'Only the last 5 election years' })).toBeInTheDocument()
  // Start over goes back to the first screen.
  fireEvent.click(screen.getByRole('button', { name: 'Start over' }))
  expect(screen.getByLabelText('Type your question')).toHaveValue('')
  // The ready question and this session's list both show it.
  expect(screen.getAllByRole('button', { name: 'When CL was down in November, what did CL do in December?' })).toHaveLength(2)
  expect(screen.queryByTestId('study-chart')).not.toBeInTheDocument()
  expect(screen.queryByText('Your new question')).not.toBeInTheDocument()
})

test('a typed two-symbol question is read by /StudyQuestion, then answered by /Study', async () => {
  twFetch.mockImplementation(async url => (url.includes('/StudyQuestion')
    ? ok({ ok: true, study: typedStudy() })
    : ok({ ...fixture, request: { ...fixture.request, then_symbol: 'XOM', then_resourceID: '2' } })))
  renderDialog()
  // The question box is two lines tall; Enter asks (it does not add a new line).
  fireEvent.change(screen.getByLabelText('Type your question'), { target: { value: 'if crude was down in November\nhow did Exxon do in December' } })
  fireEvent.keyDown(screen.getByLabelText('Type your question'), { key: 'Enter' })
  await waitFor(() => expect(studyCalls()).toHaveLength(1))
  const [questionUrl, questionInit] = twFetch.mock.calls[0]
  expect(questionUrl).toBe('/appserver/StudyQuestion?token=test-token')
  expect(questionInit.method).toBe('POST')
  expect(JSON.parse(questionInit.body)).toEqual({ text: 'if crude was down in November how did Exxon do in December', symbol: 'CL', resourceID: '7', previous: null })
  expect(Object.fromEntries(lastParams())).toMatchObject({ resourceID: '7', symbol: 'CL', then_resourceID: '2', then_symbol: 'XOM' })
  expect(await screen.findByText(/When CL was down in November, what did XOM do in December\?/)).toBeInTheDocument()
  expect(screen.getByText('CL November was down in 13 of 20 years. In those 13 years, XOM December rose 6 times (46%), average -1.78%.')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Open XOM December in Wave Viewer' })).toHaveAttribute('href', `/app/?o=${window.btoa('2|XOM|2026-12-01|31|20')}`)
  expect(screen.getByLabelText('Ask a follow-up').value).toBe('')
})

test('the market list overrides a market and reruns without the AI; a follow-up sends the previous study', async () => {
  twFetch.mockImplementation(async url => (url.includes('/StudyQuestion')
    ? ok({ ok: true, study: typedStudy({ pe: 'pe0' }) })
    : ok(fixture)))
  renderDialog()
  ask('crude down in november, exxon in december?')
  await screen.findAllByTestId('study-chart')
  fireEvent.change(screen.getByLabelText('CL market'), { target: { value: '2' } })
  await waitFor(() => expect(studyCalls()).toHaveLength(2))
  expect(Object.fromEntries(lastParams())).toMatchObject({ resourceID: '2', symbol: 'CL', then_resourceID: '2', then_symbol: 'XOM', pe: 'pe0' })
  expect(screen.queryByLabelText('XOM market')).not.toBeInTheDocument()   // one market only: no list
  await screen.findAllByTestId('study-chart')
  fireEvent.change(screen.getByLabelText('Ask a follow-up'), { target: { value: 'what about all years?' } })
  fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
  await waitFor(() => expect(twFetch.mock.calls.filter(call => call[0].includes('/StudyQuestion'))).toHaveLength(2))
  const previous = JSON.parse(twFetch.mock.calls.filter(call => call[0].includes('/StudyQuestion'))[1][1].body).previous
  expect(previous).toMatchObject({ when_symbol: 'CL', when_resourceID: '2', then_symbol: 'XOM', pe: 'pe0' })
})

test('an unclear ticker asks which one, and an unsupported question offers the closest one', async () => {
  const choice = typedStudy()
  twFetch.mockResolvedValueOnce(ok({
    ok: false, message: 'CL is more than one security. Which one did you mean?', suggestion: null,
    choices: [{ text: 'Crude Oil (Futures)', study: choice }, { text: 'Colgate-Palmolive Company (US stocks)', study: typedStudy({ when_resourceID: '2' }) }],
  }))
  renderDialog()
  ask('CL down in November, XOM in December?')
  expect(await screen.findByText('CL is more than one security. Which one did you mean?')).toBeInTheDocument()
  expect(studyCalls()).toHaveLength(0)
  twFetch.mockResolvedValueOnce(ok(fixture))
  fireEvent.click(screen.getByRole('button', { name: 'Crude Oil (Futures)' }))
  await waitFor(() => expect(studyCalls()).toHaveLength(1))
  expect(lastParams().get('resourceID')).toBe('7')
  await screen.findAllByTestId('study-chart')

  twFetch.mockResolvedValueOnce(ok({ ok: false, message: 'Size limits are coming later.', choices: [],
    suggestion: { text: 'When CL was down in Q3, what did CL do in Q4?', study: typedStudy({ when: { mode: 'quarter', quarter: 3 }, then_symbol: 'CL', then_resourceID: '7' }) } }))
  fireEvent.change(screen.getByLabelText('Ask a follow-up'), { target: { value: 'down more than 5% in Q3?' } })
  fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
  expect(await screen.findByText('Size limits are coming later.')).toBeInTheDocument()
  twFetch.mockResolvedValueOnce(ok(fixture))
  fireEvent.click(screen.getByRole('button', { name: 'When CL was down in Q3, what did CL do in Q4?' }))
  await waitFor(() => expect(studyCalls()).toHaveLength(2))
  expect(lastParams().get('when_start')).toBe('07-01')
})

test('quarter and custom windows resolve, THEN follows WHEN, and the clock picks the last finished period', () => {
  expect(lastCompletedMonth(DEC_1_2026)).toBe(11)
  expect(lastCompletedQuarter(DEC_1_2026)).toBe(3)
  // 03:00 UTC on Jan 1 is still Dec 31 in New York.
  expect(lastCompletedMonth(new Date('2027-01-01T03:00:00Z'))).toBe(11)
  expect(lastCompletedMonth(new Date('2027-01-01T15:00:00Z'))).toBe(12)
  expect(lastCompletedQuarter(new Date('2027-01-15T15:00:00Z'))).toBe(4)
  expect(buildStudyQuery({ condition: 'down', when: quarterWindow(4), then: null, years: '20', pe: 'cons' }))
    .toMatchObject({ whenStart: '10-01', whenDays: 92, thenStart: '01-01', thenDays: 90, whenPhrase: 'in Q4', thenPhrase: 'in Q1' })
  expect([1, 2, 3, 4].map(q => resolveWindow(quarterWindow(q)).days)).toEqual([90, 91, 92, 92])
  const when = customWindow(11, 15, 12, 20)
  expect(resolveWindow(when)).toMatchObject({ start: '11-15', days: 36, phrase: 'from Nov 15 to Dec 20' })
  expect(autoThenWindow(when)).toEqual(customWindow(12, 21, 1, 25))
  expect(resolveWindow(customWindow(12, 15, 1, 10)).days).toBe(27)
  expect(autoThenWindow(customWindow(2, 1, 2, 28))).toEqual(customWindow(3, 1, 3, 28))
  const query = buildStudyQuery({ condition: 'up', when, then: null, years: '10', pe: 'pe2', whenSymbol: 'gc', whenResourceID: '7' })
  expect(studySentence('GC', query)).toBe('When GC was up from Nov 15 to Dec 20, what did GC do from Dec 21 to Jan 25? (midterm years only)')
  expect(query).toMatchObject({ thenSymbol: 'GC', thenResourceID: '7', twoSymbols: false })
})

test('answer renders the verdict, table, live line, chart and detail from server numbers only', async () => {
  twFetch.mockResolvedValue(ok({ ...fixture, small_sample: true, matched_count: 13 }))
  renderDialog()
  fireEvent.click(screen.getByRole('button', { name: 'When CL was down in November, what did CL do in December?' }))
  expect(await screen.findByText('CL November was down in 13 of 20 years. In those 13 years, CL December rose 6 times (46%), average -1.78%.')).toBeInTheDocument()
  expect(screen.getByText('In the other 7 years, CL December rose 5 times (71%).')).toBeInTheDocument()
  expect(screen.getByText('When CL November was down, CL December was weaker than usual: it rose 46% of the time, against 71% in the other years. One group has only 7 years, so this is a weak signal.')).toBeInTheDocument()
  expect(screen.getByText('CL November was not down')).toBeInTheDocument()
  expect(screen.getByText('CL November was down (1 year)')).toBeInTheDocument()
  expect(screen.getByText('CL November was not down (1 year)')).toBeInTheDocument()
  expect(screen.getByText('Only 13 years matched. Treat this with care.')).toBeInTheDocument()
  expect(screen.getByText('2026: CL November was down (-14.28%). CL December has not started yet.')).toBeInTheDocument()
  const matching = screen.getByRole('row', { name: /Matching years/ })
  expect(matching).toHaveTextContent('Matching years13646.15%-1.78%-0.85%')
  expect(screen.getByRole('row', { name: /Other years/ })).toHaveTextContent('Other years7571.43%+2.31%+1.90%')
  expect(screen.getByRole('row', { name: /All years/ })).toHaveTextContent('All years201155.00%-0.35%+0.42%')
  const [matchingChart, otherChart] = screen.getAllByTestId('study-chart')
  expect(matchingChart).toHaveAttribute('data-labels', '2007')
  expect(matchingChart).toHaveAttribute('data-colors', 'rgb(232, 137, 40)')
  expect(otherChart).toHaveAttribute('data-labels', '2008')
  expect(otherChart).toHaveAttribute('data-colors', 'rgba(150, 150, 150, 0.75)')
  expect(otherChart).toHaveAttribute('data-tooltip', '2008 - CL November +3.20%, CL December -2.50%')
  expect(matchingChart).toHaveAttribute('data-tick', '5%')
  fireEvent.click(otherChart)
  expect(screen.getByText(/^2008: CL November \+3\.20%\. CL December -2\.50%/)).toBeInTheDocument()
  fireEvent.click(matchingChart)
  expect(screen.getByText('2007: CL November -5.11%. CL December +7.47%, best point +9.64%, worst point -3.91%.')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Open CL December in Wave Viewer' })).toHaveAttribute('href', `/app/?o=${window.btoa('7|CL|2026-12-01|31|20')}`)
  expect(screen.getByText(fixture.conventions)).toBeInTheDocument()
  expect(document.body.textContent).not.toMatch(/—/)
})

test('verdict, live line and viewer link helpers cover the empty, running and PE cases', () => {
  const query = buildStudyQuery({ condition: 'down', when: { mode: 'month', month: 11 }, then: null, years: '20', pe: 'pe2' })
  expect(studyVerdict({ ...fixture, summary: { matching: null, others: fixture.summary.all, all: fixture.summary.all }, matched_count: 0 }, query))
    .toEqual(['November was never down in these years.'])
  expect(studyLiveLine(null, query)).toBe('')
  const cons = buildStudyQuery({ condition: 'down', when: { mode: 'month', month: 11 }, then: null, years: '50', pe: 'cons' })
  expect(studyYearsLabel({ pair_count: 42, first_year: 1984 }, cons)).toBe('42 years since 1984 (all the history there is)')
  expect(studyYearsLabel({ pair_count: 50, first_year: 1976 }, cons)).toBe('50 years since 1976')
  expect(studyYearsLabel(null, cons)).toBe('50 years')
  // A cycle says how many cycle years were used and from when.
  const midterm = buildStudyQuery({ condition: 'down', when: { mode: 'month', month: 11 }, then: null, years: '100', pe: 'pe2' })
  expect(studyYearsLabel({ pair_count: 15, first_year: 1966 }, midterm)).toBe('15 midterm years since 1966 (all the history there is)')
  expect(studyYearsLabel({ pair_count: 6, first_year: 2006 }, { ...midterm, years: 6 })).toBe('6 midterm years since 2006')
  const since = buildStudyQuery({ condition: 'down', when: { mode: 'month', month: 11 }, then: null, years: '100', pe: 'pe2', since: 2000 })
  expect(studyYearsLabel({ pair_count: 6, first_year: 2002 }, since)).toBe('6 midterm years since 2002')
  expect(studySentence('CL', since)).toBe('When CL was down in November, what did CL do in December? (midterm years only, since 2000)')
  const group = (count, pct_up) => ({ count, up: 0, pct_up, average: 0, median: 0 })
  expect(studyMeaning({ summary: { matching: group(10, 70), others: group(10, 50) } }, query))
    .toBe('When November was down, December was stronger than usual: it rose 70% of the time, against 50% in the other years.')
  expect(studyMeaning({ summary: { matching: group(10, 55), others: group(10, 50) } }, query)).toMatch(/did about the same as usual/)
  expect(studyMeaning({ summary: { matching: group(10, 55), others: null } }, query)).toBe('')
  expect(studyLiveLine({ when_year: 2026, when_state: 'running' }, query)).toBe('2026: November is still under way.')
  expect(studyLiveLine({ when_year: 2026, when_state: 'done', when_return: -14.28, condition_met: true, then_state: 'running', then_return: 1.2 }, query))
    .toBe('2026: November was down (-14.28%). December is under way (+1.20% so far).')
  expect(studyViewerLink('7', 'cl', { ...fixture.request, pe: 'pe2' })).toBe(`/app/?o=${window.btoa('7|CL|2026-12-01|31|pe2-20')}`)
  const light = studyChartData(fixture.pairs, { barGreen: 'green', barRed: 'red', text: 'black' }, 1)
  expect(light.datasets[0].data).toEqual([-5.11, 3.2])
  expect(light.datasets[0].backgroundColor).toEqual(['rgb(232, 137, 40)', 'rgba(150, 150, 150, 0.75)'])
  expect(light.datasets[1].backgroundColor).toEqual(['green', 'red'])
  expect(light.datasets[1].borderWidth).toEqual([0, 2])
  expect(studyChartGroups(fixture.pairs)).toEqual([{ key: 'matching', indexes: [0] }, { key: 'others', indexes: [1] }])
  expect(studyChartGroups([fixture.pairs[0]])).toEqual([{ key: 'matching', indexes: [0] }])
  expect(studyChartRange(fixture.pairs)).toEqual({ min: -10, max: 10, step: 5 })
  expect(studyChartRange([{ when_return: -22.9, then_return: 14.1 }])).toEqual({ min: -30, max: 20, step: 10 })
})

test('server errors are shown, a missing token never requests, and Escape closes', async () => {
  twFetch.mockResolvedValue({ ok: false, status: 422, json: async () => ({ error: 'Not enough history for CL to answer this question.' }) })
  const onClose = jest.fn()
  const first = renderDialog({ onClose })
  fireEvent.click(screen.getByRole('button', { name: 'When CL was down in November, what did CL do in December?' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Not enough history for CL to answer this question.')
  expect(screen.queryByTestId('study-chart')).not.toBeInTheDocument()
  fireEvent.keyDown(window, { key: 'Escape' })
  expect(onClose).toHaveBeenCalledTimes(1)
  first.unmount()
  jest.clearAllMocks()
  renderDialog({ token: '' })
  expect(screen.getByText(/Sign in to ask a question/)).toBeInTheDocument()
  expect(twFetch).not.toHaveBeenCalled()
})


test('every study stays in a session list to compare, show again, print and download', async () => {
  twFetch.mockResolvedValue(ok(fixture))
  window.print = jest.fn()
  const view = renderDialog()
  fireEvent.click(screen.getByRole('button', { name: 'When CL was down in November, what did CL do in December?' }))
  await screen.findAllByTestId('study-chart')
  expect(screen.queryByRole('region', { name: 'Your studies this session' })).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'What if CL November was up?' }))
  const region = await screen.findByRole('region', { name: 'Your studies this session' })
  expect(within(region).getByText('Your Studies This Session (2)')).toBeInTheDocument()
  const first = within(region).getByRole('button', { name: 'When CL was down in November, what did CL do in December?' })
  expect(within(region).getByRole('button', { name: 'When CL was up in November, what did CL do in December?' })).toBeDisabled()
  expect(within(region).getAllByText('13 of 20')).toHaveLength(2)
  // Showing an earlier study again uses its kept answer: no new request.
  const calls = twFetch.mock.calls.length
  fireEvent.click(first)
  expect(screen.getByText('When CL was down in November, what did CL do in December?', { selector: '.tw-study-question-text' })).toBeInTheDocument()
  expect(twFetch.mock.calls.length).toBe(calls)
  // Print shows only the print view, with both studies.
  fireEvent.click(screen.getByRole('button', { name: 'Print' }))
  await waitFor(() => expect(window.print).toHaveBeenCalledTimes(1))
  expect(document.body.classList.contains('tw-study-printing')).toBe(true)
  expect(screen.getByRole('heading', { name: '1. When CL was down in November, what did CL do in December?' })).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: '2. When CL was up in November, what did CL do in December?' })).toBeInTheDocument()
  window.dispatchEvent(new Event('afterprint'))
  expect(document.body.classList.contains('tw-study-printing')).toBe(false)
  // Start over keeps the list on the first screen; it survives closing the dialog.
  fireEvent.click(screen.getByRole('button', { name: 'Start over' }))
  expect(screen.getByRole('region', { name: 'Your studies this session' })).toBeInTheDocument()
  view.unmount()
  renderDialog()
  expect(screen.getByText('Your Studies This Session (2)')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Clear list' }))
  expect(screen.queryByRole('region', { name: 'Your studies this session' })).not.toBeInTheDocument()
})

test('the CSV has one row per year of each study and plain-text cells', () => {
  const query = buildStudyQuery({ condition: 'down', when: { mode: 'month', month: 11 }, then: null, years: '20', pe: 'pe2', whenSymbol: 'CL', whenResourceID: '7' })
  const entry = studySessionEntry({}, query, fixture)
  expect(addToSession([entry], entry)).toHaveLength(1)
  const lines = studyCsv([entry]).split('\r\n')
  expect(lines[0]).toBe('Question,Looking back,When symbol,When window,Then symbol,Then window,Condition,Years,When year,Then year,When return %,Then return %,Matched,Then best gain %,Then worst drop %,Size limit %')
  expect(lines).toHaveLength(3)
  expect(lines[1]).toBe('"When CL was down in November, what did CL do in December? (midterm years only)",20 midterm years,CL,November,CL,December,down,Midterm years (PE+2),2007,2007,-5.11,7.47,yes,9.64,-3.91,')
  expect(csvCell('=HYPERLINK("x")')).toBe(`"'=HYPERLINK(""x"")"`)
  expect(csvCell(-2.5)).toBe('-2.5')
})

test('a question Tara hands over is asked at once, and the first screen offers Ask Tara', async () => {
  twFetch.mockImplementation(async url => (url.includes('/StudyQuestion') ? ok({ ok: true, study: typedStudy() }) : ok(fixture)))
  const onAskTara = jest.fn()
  renderDialog({ onAskTara })
  fireEvent.click(screen.getByRole('button', { name: 'Ask Tara' }))
  expect(onAskTara).toHaveBeenCalledTimes(1)
  renderDialog({ initialQuestion: { text: 'When CL was down in November, what did XOM do in December?', id: 1 } })
  await waitFor(() => expect(twFetch.mock.calls.some(call => call[0].includes('/StudyQuestion'))).toBe(true))
  const sent = JSON.parse(twFetch.mock.calls.find(call => call[0].includes('/StudyQuestion'))[1].body)
  expect(sent.text).toBe('When CL was down in November, what did XOM do in December?')
  expect(await screen.findByText('When CL was down in November, what did XOM do in December?', { selector: '.tw-study-question-text' })).toBeInTheDocument()
})

test('a study can be removed from the list, and print and CSV use only what is left', async () => {
  twFetch.mockResolvedValue(ok(fixture))
  window.print = jest.fn()
  renderDialog()
  fireEvent.click(screen.getByRole('button', { name: 'When CL was down in November, what did CL do in December?' }))
  await screen.findAllByTestId('study-chart')
  fireEvent.click(screen.getByRole('button', { name: 'What if CL November was up?' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Remove: When CL was down in November, what did CL do in December?' }))
  // One study left, and it is on screen: the list hides.
  expect(screen.queryByRole('region', { name: 'Your studies this session' })).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Print' }))
  await waitFor(() => expect(window.print).toHaveBeenCalledTimes(1))
  expect(screen.queryByRole('heading', { name: /^1\. / })).not.toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'When CL was up in November, what did CL do in December?' })).toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'When CL was down in November, what did CL do in December?' })).not.toBeInTheDocument()
  // Removing the last one turns Print and CSV off.
  fireEvent.click(screen.getByRole('button', { name: 'Start over' }))
  fireEvent.click(screen.getByRole('button', { name: 'Remove: When CL was up in November, what did CL do in December?' }))
  expect(screen.queryByRole('region', { name: 'Your studies this session' })).not.toBeInTheDocument()
})


test('Download PDF saves a real PDF file of every study in the list', async () => {
  twFetch.mockResolvedValue(ok(fixture))
  renderDialog()
  fireEvent.click(screen.getByRole('button', { name: 'When CL was down in November, what did CL do in December?' }))
  await screen.findAllByTestId('study-chart')
  fireEvent.click(screen.getByRole('button', { name: 'What if CL November was up?' }))
  await screen.findByRole('region', { name: 'Your studies this session' })
  fireEvent.click(screen.getByRole('button', { name: 'Download PDF' }))
  await waitFor(() => expect(pdfDoc.saved).toMatch(/^tradewave-study-\d{4}-\d{2}-\d{2}\.pdf$/))
  expect(pdfDoc.texts).toContain('1. When CL was down in November, what did CL do in December?')
  expect(pdfDoc.texts).toContain('2. When CL was up in November, what did CL do in December?')
  expect(pdfDoc.texts).toContain('CL November was down in 13 of 20 years. In those 13 years, CL December rose 6 times (46%), average -1.78%.')
  expect(pdfDoc.texts).toContain('+7.47%')
  expect(pdfDoc.texts).toContain('13 of 20')
  expect(screen.getByRole('button', { name: 'Download PDF' })).toBeEnabled()
})


test('saved studies: Save the answer, see it on the first screen with this year, Run and Delete', async () => {
  const record = {
    id: 'st_0123456789ab', created: '2026-12-02T16:40:00Z', alert: false,
    question: 'When CL was down in November, what did CL do in December?',
    study: { when_symbol: 'CL', when_resourceID: '7', when_label: '', then_symbol: 'CL', then_resourceID: '7', then_label: '',
      condition: 'down', when: { mode: 'month', month: 11 }, then: null, years: '20', since: null, pe: 'cons' },
  }
  twFetch.mockResolvedValue(ok(fixture))
  saveStudy.mockResolvedValue({ saved: record, already: false, studies: [record] })
  const { unmount: closeFirst } = renderDialog()
  fireEvent.click(screen.getByRole('button', { name: 'When CL was down in November, what did CL do in December?' }))
  await screen.findAllByTestId('study-chart')
  fireEvent.click(screen.getByRole('button', { name: '☆ Save' }))
  expect(await screen.findByRole('button', { name: '★ Saved' })).toBeDisabled()
  expect(saveStudy.mock.calls[0][0].study).toEqual({
    when_symbol: 'CL', when_resourceID: '7', when_label: '', then_symbol: 'CL', then_resourceID: '7', then_label: '',
    condition: 'down', when: { mode: 'month', month: 11 }, then: null, years: '20', since: null, pe: 'cons',
  })
  expect(saveStudy.mock.calls[0][0].question).toBe('When CL was down in November, what did CL do in December?')

  closeFirst()
  // A new dialog: the saved study is listed and run fresh, with this year's state.
  window.sessionStorage.clear()
  listSavedStudies.mockResolvedValueOnce({ studies: [record] })
  twFetch.mockClear()
  const view = renderDialog()
  const region = await screen.findByRole('region', { name: 'Your saved studies' })
  expect(await within(region).findByText(/rose 46% of the time then, against 71% in the other years/)).toBeInTheDocument()
  expect(within(region).getByText(/^Condition met this year\. 2026: CL November was down/)).toBeInTheDocument()
  expect(twFetch).toHaveBeenCalledTimes(1)
  // The card refresh is a preview: the server never spends a free belief check on it.
  expect(lastParams().get('preview')).toBe('1')
  fireEvent.click(within(region).getByRole('button', { name: 'Run' }))
  expect(await screen.findByText('When CL was down in November, what did CL do in December?', { selector: '.tw-study-question-text' })).toBeInTheDocument()
  expect(twFetch).toHaveBeenCalledTimes(1)
  expect(screen.getByRole('button', { name: '★ Saved' })).toBeInTheDocument()
  view.unmount()

  // Delete asks once more before it deletes.
  listSavedStudies.mockResolvedValueOnce({ studies: [record] })
  deleteSavedStudy.mockResolvedValue({ studies: [] })
  renderDialog()
  fireEvent.click(await screen.findByRole('button', { name: `Delete: ${record.question}` }))
  expect(deleteSavedStudy).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: `Yes, delete: ${record.question}` }))
  await waitFor(() => expect(deleteSavedStudy).toHaveBeenCalledWith({ id: record.id, token: 'test-token' }))
  await waitFor(() => expect(screen.queryByRole('region', { name: 'Your saved studies' })).not.toBeInTheDocument())
})

test('Share makes a frozen link, shows the card and where to post it, and Stop sharing deletes it', async () => {
  const made = { id: 'a1b2c3d4e5f6', created: '2026-12-02T18:05:00Z', sentence: 'When CL was down in November, what did CL do in December?',
    url: 'https://tw2-dev.trxstat.com/s/a1b2c3d4e5f6/', image_url: 'https://tw2-dev.trxstat.com/s/a1b2c3d4e5f6/card.png' }
  twFetch.mockResolvedValue(ok(fixture))
  shareStudy.mockResolvedValue({ share: made, already: false })
  deleteSharedStudy.mockResolvedValue({ shares: [] })
  renderDialog()
  fireEvent.click(screen.getByRole('button', { name: 'When CL was down in November, what did CL do in December?' }))
  await screen.findAllByTestId('study-chart')
  fireEvent.click(screen.getByRole('button', { name: 'Share' }))
  const region = await screen.findByRole('region', { name: 'Share this study' })
  // Only the study is sent: the server runs it again and writes its own words.
  expect(shareStudy).toHaveBeenCalledTimes(1)
  expect(Object.keys(shareStudy.mock.calls[0][0])).toEqual(['study', 'token'])
  expect(shareStudy.mock.calls[0][0].study.when).toEqual({ mode: 'month', month: 11 })
  expect(within(region).getByRole('img')).toHaveAttribute('src', made.image_url)
  expect(within(region).getByLabelText('Share link')).toHaveValue(made.url)
  const x = within(region).getByRole('link', { name: 'X' })
  expect(x).toHaveAttribute('href', expect.stringContaining('https://x.com/intent/post?text='))
  expect(x).toHaveAttribute('href', expect.stringContaining(`url=${encodeURIComponent(made.url)}`))
  expect(x).toHaveAttribute('target', '_blank')
  expect(within(region).getByRole('link', { name: 'Reddit' })).toHaveAttribute('href', expect.stringContaining('reddit.com/submit?url='))
  // Share again: the same link, no second call.
  fireEvent.click(screen.getByRole('button', { name: 'Share' }))
  expect(screen.queryByRole('region', { name: 'Share this study' })).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Share' }))
  expect(shareStudy).toHaveBeenCalledTimes(1)
  // Stop sharing asks once more.
  fireEvent.click(within(screen.getByRole('region', { name: 'Share this study' })).getByRole('button', { name: 'Stop sharing' }))
  expect(deleteSharedStudy).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Yes, delete the shared page' }))
  await waitFor(() => expect(deleteSharedStudy).toHaveBeenCalledWith({ id: made.id, token: 'test-token' }))
  expect(await screen.findByText('The shared page was deleted. The link no longer works.')).toBeInTheDocument()
})

test('share targets carry the question and the link', () => {
  const targets = shareTargets('https://t.test/s/a1b2c3d4e5f6/', 'When CL was down in November, what did CL do in December?')
  expect(targets.map(t => t.label)).toEqual(['X', 'StockTwits', 'Reddit', 'Email'])
  const stocktwits = decodeURIComponent(targets[1].href.split('body=')[1])
  expect(stocktwits).toBe('When CL was down in November, what did CL do in December? Here is what history says: https://t.test/s/a1b2c3d4e5f6/')
  expect(targets[3].href.startsWith('mailto:?subject=When%20CL')).toBe(true)
})

test('a worst-dip question adds the engine MAE of each matching year, and the deepest one', () => {
  const when = { mode: 'month', month: 11 }
  const pairs = [
    { when_year: 2018, then_year: 2018, when_return: -2.1, then_return: -9.18, then_mfe: 1.2, then_mae: -15.71, matched: true },
    { when_year: 2019, then_year: 2019, when_return: 3.4, then_return: 2.86, then_mfe: 3.1, then_mae: -30.5, matched: false },
    { when_year: 2021, then_year: 2021, when_return: -0.83, then_return: 4.36, then_mfe: 4.9, then_mae: -3.02, matched: true },
  ]
  const mae = buildStudyQuery({ condition: 'down', when, then: null, years: '20', pe: 'cons', whenSymbol: 'SPX', whenResourceID: '5', focus: 'mae' })
  expect(studyPathLine({ pairs }, mae)).toBe('SPX December worst dip in those years: 2018 -15.71%, 2021 -3.02%. The deepest dip was -15.71% in 2018.')
  expect(studyVerdict({ ...fixture, pairs }, mae).slice(-1)[0]).toMatch(/^SPX December worst dip/)
  const mfe = buildStudyQuery({ condition: 'down', when, then: null, years: '20', pe: 'cons', whenSymbol: 'SPX', whenResourceID: '5', focus: 'mfe' })
  expect(studyPathLine({ pairs }, mfe)).toBe('SPX December best gain in those years: 2018 +1.20%, 2021 +4.90%. The biggest gain was +4.90% in 2021.')
  const plain = buildStudyQuery({ condition: 'down', when, then: null, years: '20', pe: 'cons', whenSymbol: 'SPX', focus: 'bogus' })
  expect(studyPathLine({ pairs }, plain)).toBe('')
})

test('a free belief check shows how many are left, and a used-up week shows the plans link', async () => {
  twFetch.mockResolvedValueOnce(ok({ ...fixture, access: { mode: 'free_check', free_checks_left: 2, free_checks_per_week: 3 } }))
  renderDialog()
  fireEvent.click(screen.getByRole('button', { name: 'When CL was down in November, what did CL do in December?' }))
  expect(await screen.findByText('Free belief checks left this week: 2 of 3.')).toBeInTheDocument()
  expect(lastParams().get('preview')).toBeNull()

  twFetch.mockResolvedValueOnce({ ok: false, status: 403, json: async () => ({
    error: 'You used your 3 free belief checks this week. Upgrade for unlimited checks.',
    free_checks_left: 0, free_checks_per_week: 3, upgrade: true,
  }) })
  fireEvent.click(screen.getByRole('button', { name: 'Election years only' }))
  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('You used your 3 free belief checks this week. Upgrade for unlimited checks.')
  const link = within(alert).getByRole('link', { name: 'See plans' })
  expect(link).toHaveAttribute('href', '/pricing')
  expect(screen.queryByText(/Free belief checks left this week/)).not.toBeInTheDocument()
})

test('a paid plan answer shows no free-checks line, and other errors get no plans link', async () => {
  twFetch.mockResolvedValueOnce(ok({ ...fixture, access: { mode: 'any_market', free_checks_left: null, free_checks_per_week: 3 } }))
  renderDialog()
  fireEvent.click(screen.getByRole('button', { name: 'When CL was down in November, what did CL do in December?' }))
  await screen.findAllByTestId('study-chart')
  expect(screen.queryByText(/Free belief checks left this week/)).not.toBeInTheDocument()
  twFetch.mockResolvedValueOnce({ ok: false, status: 503, json: async () => ({ error: 'Free belief checks are not available right now. Please try again in a minute.' }) })
  fireEvent.click(screen.getByRole('button', { name: 'Election years only' }))
  const alert = await screen.findByRole('alert')
  expect(within(alert).queryByRole('link')).not.toBeInTheDocument()
})

test('with no chart loaded, the dialog still asks and uses AAPL only as the default', () => {
  renderDialog({ symbol: '', resourceID: undefined, marketLabel: '' })
  expect(screen.queryByText(/Load a symbol in the Wave Viewer first/i)).not.toBeInTheDocument()
  expect(screen.getByText(/ready question about AAPL/i)).toBeInTheDocument()
})

test('with no chart loaded, an answered question hands its study to the chart loader', async () => {
  const onStudyAnswered = jest.fn()
  twFetch.mockResolvedValueOnce(ok({ ok: true, study: typedStudy() }))
  twFetch.mockResolvedValueOnce(ok(fixture))
  renderDialog({ symbol: '', resourceID: undefined, marketLabel: '', onStudyAnswered })
  ask('if CL was down in July how did Exxon do in December')
  await waitFor(() => expect(onStudyAnswered).toHaveBeenCalledTimes(1))
  expect(onStudyAnswered.mock.calls[0][0]).toMatchObject({ when_symbol: 'CL', then_symbol: 'XOM' })
})

test('a size limit ("down more than 5%") shows in the sentence, verdict, meaning, live line and follow-ups', () => {
  const sized = buildStudyQuery({ condition: 'down', when: { mode: 'month', month: 11 }, then: null, years: '20', pe: 'cons', whenSymbol: 'CL', whenResourceID: '7', thenSymbol: 'XOM', thenResourceID: '2', minMove: 5 })
  const plain = buildStudyQuery({ condition: 'down', when: { mode: 'month', month: 11 }, then: null, years: '20', pe: 'cons', whenSymbol: 'CL', whenResourceID: '7', thenSymbol: 'XOM', thenResourceID: '2' })
  expect(studySentence('CL', sized)).toBe('When CL was down more than 5% in November, what did XOM do in December?')
  expect(studySentence('CL', plain)).toBe('When CL was down in November, what did XOM do in December?')
  expect(studyVerdict({ ...fixture, matched_count: 6 }, sized)[0]).toBe('CL November was down more than 5% in 6 of 20 years. In those 13 years, XOM December rose 6 times (46%), average -1.78%.')
  expect(studyVerdict(fixture, plain)[0]).toBe('CL November was down in 13 of 20 years. In those 13 years, XOM December rose 6 times (46%), average -1.78%.')
  expect(studyVerdict({ ...fixture, summary: { matching: null } }, sized)).toEqual(['CL November was never down more than 5% in these years.'])
  expect(studyMeaning(fixture, sized)).toMatch(/^When CL November was down more than 5%, XOM December was weaker than usual/)
  expect(studyLiveLine(fixture.live, sized)).toBe('2026: CL November was down more than 5% (-14.28%). XOM December has not started yet.')
  expect(studySentence('CL', buildStudyQuery({ condition: 'up', when: { mode: 'quarter', quarter: 3 }, years: '20', pe: 'cons', whenSymbol: 'SPX', minMove: 2.5 })))
    .toBe('When SPX was up more than 2.5% in Q3, what did SPX do in Q4?')
  // An entry kept in this tab by an older build has no conditionText.
  const { conditionText, minMove, ...oldQuery } = plain
  expect(studySentence('CL', oldQuery)).toBe('When CL was down in November, what did XOM do in December?')

  const study = typedStudy({ min_move: 5 })
  const query = studyToQuery(study)
  expect(query.minMove).toBe(5)
  const followUps = studyFollowUps(study, query)
  expect(followUps.find(item => item.id === 'flip').text).toBe('What if CL November was up more than 5%?')
  expect(followUps.find(item => item.id === 'size')).toMatchObject({ text: 'Any loss at all', study: { min_move: null } })
  expect(studyFollowUps(typedStudy(), studyToQuery(typedStudy())).find(item => item.id === 'size')).toBeUndefined()
  expect(savedStudyOf(study).min_move).toBe(5)
  expect('min_move' in savedStudyOf(typedStudy())).toBe(false)
})

test('a typed size-limited question sends min_move to /Study and keeps the small-sample note prominent', async () => {
  twFetch.mockImplementation(async url => (url.includes('/StudyQuestion')
    ? ok({ ok: true, study: typedStudy({ min_move: 5 }) })
    : ok({ ...fixture, matched_count: 4, small_sample: true, request: { ...fixture.request, then_symbol: 'XOM', then_resourceID: '2', min_move: 5 } })))
  renderDialog()
  ask('when CL was down more than 5% in November, what did XOM do in December?')
  await waitFor(() => expect(studyCalls()).toHaveLength(1))
  expect(lastParams().get('min_move')).toBe('5')
  expect(await screen.findByText('When CL was down more than 5% in November, what did XOM do in December?', { selector: '.tw-study-question-text' })).toBeInTheDocument()
  expect(screen.getByText(/^CL November was down more than 5% in 4 of 20 years\./)).toBeInTheDocument()
  expect(screen.getByRole('note')).toHaveTextContent('Only 4 years matched (CL November down more than 5%). Treat this with care.')
})

test('a study without a size limit never sends min_move', async () => {
  twFetch.mockImplementation(async url => (url.includes('/StudyQuestion') ? ok({ ok: true, study: typedStudy() }) : ok(fixture)))
  renderDialog()
  ask('when CL was down in November, what did XOM do in December?')
  await waitFor(() => expect(studyCalls()).toHaveLength(1))
  expect(lastParams().has('min_move')).toBe(false)
})
