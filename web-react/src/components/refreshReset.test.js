import { isReloadNavigation, searchAfterReload, resetViewOnReload } from './refreshReset';

const perf = (type) => ({ getEntriesByType: () => [{ type }] });

test('a reload is detected from the navigation entry', () => {
  expect(isReloadNavigation(perf('reload'))).toBe(true);
  expect(isReloadNavigation(perf('navigate'))).toBe(false);
  expect(isReloadNavigation(perf('back_forward'))).toBe(false);
  expect(isReloadNavigation({ navigation: { type: 1 } })).toBe(true);
  expect(isReloadNavigation(undefined)).toBe(false);
});

test('a refresh drops only the chosen year and keeps the loaded pattern', () => {
  expect(searchAfterReload('?o=abc&analytics_year=2027')).toBe('?o=abc');
  expect(searchAfterReload('?o=abc&direction=short&view=trend&analytics_year=2027')).toBe('?o=abc&direction=short&view=trend');
  expect(searchAfterReload('?o=abc&direction=short&view=trend')).toBeNull();
  expect(searchAfterReload('?analytics_year=2027&tara=1')).toBe('?tara=1');
});

test('a refresh keeps a signed shared report and URLs with no view state', () => {
  expect(searchAfterReload('?o=abc&s=sig&analytics_year=2027')).toBeNull();
  expect(searchAfterReload('')).toBeNull();
  expect(searchAfterReload('?tara=1')).toBeNull();
});

test('resetViewOnReload rewrites the URL only on a refresh', () => {
  const mk = (type) => ({
    performance: perf(type),
    location: { pathname: '/app/', search: '?o=abc&analytics_year=2027', hash: '' },
    history: { replaceState: jest.fn() },
  });
  const reload = mk('reload');
  expect(resetViewOnReload(reload)).toBe(true);
  expect(reload.history.replaceState).toHaveBeenCalledWith(null, '', '/app/?o=abc');
  const link = mk('navigate');
  expect(resetViewOnReload(link)).toBe(false);
  expect(link.history.replaceState).not.toHaveBeenCalled();
});
