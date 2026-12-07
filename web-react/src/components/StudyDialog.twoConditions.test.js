// Two-condition Studies (owner 2026-12-07): "if crude went up in September and November,
// how did Exxon do in December?" The words match appserver study_text.py (test_study_text.py).
import { buildStudyQuery, monthWindow, notClause, savedStudyOf, studyChartData, studyCsv, studyFollowUps, studyLiveLine, studyMeaning, studySentence, studyToQuery, studyVerdict, whenClause } from './StudyDialog'
import { studyQueryParams } from './studyService'

const TWO = {
  condition: 'up', when: monthWindow(9), then: monthWindow(12), years: '20', since: null, pe: 'cons',
  when_symbol: 'CL', when_resourceID: '7', when_label: 'Crude Oil', when_options: [],
  then_symbol: 'XOM', then_resourceID: '2', then_label: 'Exxon Mobil Corp', then_options: [],
  and_symbol: 'CL', and_resourceID: '7', and_label: 'Crude Oil', and_options: [],
  and_condition: 'up', and_when: monthWindow(11),
}
const RESPONSE = {
  matched_count: 13, pair_count: 20, first_year: 2006, last_year: 2025,
  summary: {
    matching: { count: 13, up: 6, down: 7, pct_up: 46.15, average: -1.78, median: -0.85 },
    others: { count: 7, up: 5, down: 2, pct_up: 71.43, average: 2.96, median: 3.53 },
  },
}

test('the sentence, verdict and meaning name both conditions', () => {
  const query = studyToQuery(TWO)
  expect(studySentence('CL', query)).toBe('When CL was up in September and up in November, what did XOM do in December?')
  expect(whenClause(query)).toBe('CL September and CL November were both up')
  expect(notClause(query)).toBe('CL September and CL November did not both hold')
  expect(studyVerdict(RESPONSE, query)[0]).toMatch(/^CL September and CL November were both up in 13 of 20 years\./)
  expect(studyMeaning(RESPONSE, query)).toMatch(/^When CL September and CL November were both up, XOM December/)
})

test('different symbols and directions, and no matching year', () => {
  const query = studyToQuery({ ...TWO, and_symbol: 'XOM', and_resourceID: '2', and_condition: 'down', and_min_move: 2 })
  expect(studySentence('CL', query)).toBe('When CL was up in September and XOM was down more than 2% in November, what did XOM do in December?')
  expect(studyVerdict({ ...RESPONSE, summary: { matching: null, others: null } }, query))
    .toEqual(['CL September was up and XOM November was down more than 2% in none of these years.'])
})

test('the live line gives both conditions, like the server', () => {
  const live = { when_year: 2026, then_year: 2026, when_state: 'done', when_return: 2.5, condition_met: true,
    then_state: 'running', then_return: 1.0, and_year: 2026, and_state: 'done', and_return: -1.25, and_condition_met: false }
  expect(studyLiveLine(live, studyToQuery(TWO)))
    .toBe('2026: CL September was up (+2.50%). CL November was not up (-1.25%). XOM December is under way (+1.00% so far).')
})

test('the request carries the second condition; one-condition requests do not', () => {
  const query = studyToQuery({ ...TWO, and_min_move: 3 })
  const params = studyQueryParams({ ...query, resourceID: query.whenResourceID, symbol: query.whenSymbol, token: 't' })
  expect(params.get('and_symbol')).toBe('CL')
  expect(params.get('and_resourceID')).toBe('7')
  expect(params.get('and_start')).toBe('11-01')
  expect(params.get('and_days')).toBe('30')
  expect(params.get('and_min_move')).toBe('3')
  const one = buildStudyQuery({ condition: 'down', when: monthWindow(11), then: null, years: 20, pe: 'cons', whenSymbol: 'CL', whenResourceID: '7' })
  expect(one.twoConditions).toBeUndefined()
  expect(studyQueryParams({ ...one, resourceID: '7', symbol: 'CL' }).has('and_symbol')).toBe(false)
})

test('saved studies keep the second condition only when there is one', () => {
  expect(savedStudyOf(TWO)).toMatchObject({ and_symbol: 'CL', and_condition: 'up', and_when: monthWindow(11) })
  const { and_symbol: _a, and_resourceID: _b, and_label: _c, and_options: _d, and_condition: _e, and_when: _f, ...one } = TWO
  expect(Object.keys(savedStudyOf(one)).some(key => key.startsWith('and_'))).toBe(false)
})

test('the chart adds a bar for the second condition, and follow-ups offer each condition alone', () => {
  const pairs = [{ when_year: 2021, then_year: 2021, when_return: 2, and_return: 3, then_return: 1, matched: true }]
  const tc = { text: '#000', barGreen: 'green', barRed: 'red' }
  expect(studyChartData(pairs, tc, null).datasets.map(set => set.label)).toEqual(['when', 'and', 'then'])
  const query = studyToQuery(TWO)
  const ups = studyFollowUps(TWO, query)
  const dropAnd = ups.find(item => item.id === 'drop-and')
  const dropWhen = ups.find(item => item.id === 'drop-when')
  expect(dropAnd.text).toBe('Only CL September up')
  expect(Object.keys(dropAnd.study).some(key => key.startsWith('and_'))).toBe(false)
  expect(dropWhen.study.when).toEqual(monthWindow(11))
  expect(ups.some(item => item.id === 'flip')).toBe(false)
  const csv = studyCsv([{ sentence: 's', yearsLabel: 'y', query, response: { pairs: [{ ...pairs[0], and_year: 2021 }] } }])
  expect(csv.split('\r\n')[1].endsWith('CL,November,up,2021,3,')).toBe(true)
})
