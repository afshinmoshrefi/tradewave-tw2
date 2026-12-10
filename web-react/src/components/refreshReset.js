// refreshReset.js - a browser refresh opens a fresh Wave Viewer: today's date in the current
// analytics year.
//
// The viewer writes the open pattern (?o=...) and a chosen analytics year
// (?analytics_year=YYYY) into the URL, so links can be shared and back/forward walks the
// patterns. A refresh must not reopen them: it lands on the current year and today, the
// same as a new visit (owner decision 2026-12-10). Only a refresh is reset. Opening a link
// (article, report, Tara, MCP) and back/forward still open the exact pattern.
//
// Exception: a signed shared report link (&s=...) is kept on refresh, so a reader on any
// plan can still see the report they were sent.

export const VIEW_PARAMS = ['o', 'direction', 'view', 'analytics_year'];

export const isReloadNavigation = (perf = typeof window !== 'undefined' ? window.performance : undefined) => {
  try {
    const entries = perf && typeof perf.getEntriesByType === 'function' ? perf.getEntriesByType('navigation') : [];
    if (entries && entries.length) return entries[0].type === 'reload';
    return !!(perf && perf.navigation && perf.navigation.type === 1); // older browsers
  } catch (e) {
    return false;
  }
};

// The query string a refresh should land on, or null when nothing changes.
export const searchAfterReload = (search) => {
  const params = new URLSearchParams(search || '');
  if (params.has('s')) return null;
  if (!VIEW_PARAMS.some((name) => params.has(name))) return null;
  VIEW_PARAMS.forEach((name) => params.delete(name));
  const rest = params.toString();
  return rest ? '?' + rest : '';
};

// Run once, before the app reads the URL.
export const resetViewOnReload = (win = window) => {
  if (!isReloadNavigation(win.performance)) return false;
  const next = searchAfterReload(win.location.search);
  if (next === null) return false;
  win.history.replaceState(null, '', win.location.pathname + next + win.location.hash);
  return true;
};
