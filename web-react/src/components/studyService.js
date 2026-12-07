import { appserverURL } from './Common'
import { twFetch } from './twFetch'

// TradeWave Study: "when SYMBOL was down/up in window A, what did it do in
// window B?" The appserver /Study endpoint owns every return and statistic;
// this module only builds the request and maps transport errors to messages.

export class StudyError extends Error {
  constructor(message, status = 0, upgrade = false) {
    super(message)
    this.name = 'StudyError'
    this.status = status
    this.upgrade = upgrade // the free belief checks for this week are used up
  }
}

const FALLBACK_MESSAGES = {
  400: 'That question could not be read. Check the dates and try again.',
  401: 'Sign in to ask a question.',
  403: 'This question is not available on your plan.',
  422: 'There is not enough history to answer this question.',
  429: 'Too many requests. Wait a moment and try again.',
}
const GENERIC_MESSAGE = 'The answer could not be loaded. Please try again.'

export const studyQueryParams = ({ resourceID, symbol, thenResourceID, thenSymbol, condition, whenStart, whenDays, thenStart, thenDays, years, pe, since, minMove, preview, token, twoConditions, andSymbol, andResourceID, andCondition, andStart, andDays, andMinMove }) => (
  new URLSearchParams({
    // The optional second condition: a year matches only when both held.
    ...(twoConditions ? {
      and_resourceID: String(andResourceID ?? resourceID),
      and_symbol: String(andSymbol || symbol || '').trim().toUpperCase(),
      and_condition: andCondition,
      and_start: andStart,
      and_days: String(andDays),
      ...(andMinMove ? { and_min_move: String(andMinMove) } : {}),
    } : {}),
    ...(since ? { since: String(since) } : {}),
    // Size limit ("down more than 5%"); absent = any loss or gain.
    ...(minMove ? { min_move: String(minMove) } : {}),
    // preview: a saved-study card refresh. The server never spends a free check on it.
    ...(preview ? { preview: '1' } : {}),
    resourceID: String(resourceID),
    symbol: String(symbol || '').trim().toUpperCase(),
    then_resourceID: String(thenResourceID ?? resourceID),
    then_symbol: String(thenSymbol || symbol || '').trim().toUpperCase(),
    condition,
    when_start: whenStart,
    when_days: String(whenDays),
    then_start: thenStart,
    then_days: String(thenDays),
    years: String(years),
    pe,
    token: token || '',
  })
)

export const fetchStudy = async (request, signal) => {
  const response = await twFetch(`${appserverURL()}/Study?${studyQueryParams(request)}`, { signal })
  let body = null
  try { body = await response.json() } catch (_) { body = null }
  if (!response.ok) {
    const serverMessage = typeof body?.error === 'string' && body.error.trim() ? body.error.trim() : ''
    throw new StudyError(serverMessage || FALLBACK_MESSAGES[response.status] || GENERIC_MESSAGE, response.status, body?.upgrade === true)
  }
  if (!body || !Array.isArray(body.pairs) || !body.request || !body.summary) {
    throw new StudyError('The answer service returned an invalid response.', response.status)
  }
  return body
}

// A typed question -> a study. Tara's model only reads the words; the reply is a
// validated study ({ ok, study }) or a plain message with an optional suggestion
// ({ ok: false, message, suggestion }). No number comes from this call.
export const askStudyQuestion = async ({ text, symbol, resourceID, previous, token }, signal) => {
  const response = await twFetch(`${appserverURL()}/StudyQuestion?${new URLSearchParams({ token: token || '' })}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, symbol, resourceID: String(resourceID), previous: previous || null }),
    signal,
  })
  let body = null
  try { body = await response.json() } catch (_) { body = null }
  if (!response.ok) {
    const serverMessage = typeof body?.error === 'string' && body.error.trim() ? body.error.trim() : ''
    throw new StudyError(serverMessage || FALLBACK_MESSAGES[response.status] || GENERIC_MESSAGE, response.status)
  }
  if (!body || (body.ok && !body.study) || (!body.ok && typeof body.message !== 'string')) {
    throw new StudyError('The answer service returned an invalid response.', response.status)
  }
  return body
}

// Saved studies (Redis db2 on the appserver). A saved study holds no numbers:
// running it always calls /Study fresh.
const savedRequest = async (path, token, options = {}) => {
  const response = await twFetch(`${appserverURL()}/StudySaved${path}?${new URLSearchParams({ token: token || '' })}`, options)
  let body = null
  try { body = await response.json() } catch (_) { body = null }
  if (!response.ok) {
    const serverMessage = typeof body?.error === 'string' && body.error.trim() ? body.error.trim() : ''
    throw new StudyError(serverMessage || FALLBACK_MESSAGES[response.status] || GENERIC_MESSAGE, response.status)
  }
  if (!body || !Array.isArray(body.studies)) throw new StudyError('The saved studies could not be read.', response.status)
  return body
}
export const listSavedStudies = (token, signal) => savedRequest('', token, { signal })
export const saveStudy = ({ question, study, token }) => savedRequest('', token, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ question, study }),
})
export const deleteSavedStudy = ({ id, token }) => savedRequest(`/${encodeURIComponent(id)}`, token, { method: 'DELETE' })

// Shared studies: the appserver runs /Study again, freezes the engine's numbers and
// its own sentences, and the web tier writes a public page at /s/<id>/ (noindex).
const shareRequest = async (path, token, options = {}) => {
  const response = await twFetch(`${appserverURL()}/StudyShare${path}?${new URLSearchParams({ token: token || '' })}`, options)
  let body = null
  try { body = await response.json() } catch (_) { body = null }
  if (!response.ok) {
    const serverMessage = typeof body?.error === 'string' && body.error.trim() ? body.error.trim() : ''
    throw new StudyError(serverMessage || FALLBACK_MESSAGES[response.status] || GENERIC_MESSAGE, response.status)
  }
  if (!body || !(body.share?.url || Array.isArray(body.shares))) throw new StudyError('The share link could not be made.', response.status)
  return body
}
export const shareStudy = ({ study, token }) => shareRequest('', token, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ study }),
})
export const deleteSharedStudy = ({ id, token }) => shareRequest(`/${encodeURIComponent(id)}`, token, { method: 'DELETE' })
