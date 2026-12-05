import {
  createPhonePageMemory, phoneSlideNames, activePhoneSlideName,
  savePhonePageForReload, takePhonePageAfterReload,
} from './phonePageMemory';

// A stand-in for a mounted Swiper: named slides, an active index, and its events.
const fakeSwiper = (names, activeIndex = 0) => {
  const handlers = {};
  const swiper = {
    params: {},
    destroyed: false,
    activeIndex,
    slides: names.map(name => ({ getAttribute: attr => (attr === 'data-phone-slide' ? name : null) })),
    on: (event, fn) => { (handlers[event] = handlers[event] || []).push(fn); },
    emit: event => (handlers[event] || []).forEach(fn => fn()),
    slideTo: jest.fn((index) => { swiper.activeIndex = index; swiper.emit('slideChange'); }),
  };
  return swiper;
};

const PORTRAIT = ['bar_chart', 'seasonal_chart', 'trade_detail', 'ai_scores', 'price_chart', 'cumulative_return'];
const LANDSCAPE = ['opp_table', ...PORTRAIT];

test('reads slide names and the active page from the carousel itself', () => {
  const swiper = fakeSwiper(PORTRAIT, 2);
  expect(phoneSlideNames(swiper)).toEqual(PORTRAIT);
  expect(activePhoneSlideName(swiper)).toBe('trade_detail');
  expect(phoneSlideNames(null)).toEqual([]);
  expect(activePhoneSlideName({ slides: [], activeIndex: 3 })).toBe('');
});

test('turning the phone and back keeps the page (the old reset to page 1)', () => {
  const memory = createPhonePageMemory();
  const portrait = fakeSwiper(PORTRAIT);
  memory.attach(portrait);
  portrait.slideTo(1);                       // user swipes to the Trend Chart
  expect(memory.get()).toBe('seasonal_chart');

  portrait.destroyed = true;                 // rotation: the portrait Swiper is destroyed
  const landscape = fakeSwiper(LANDSCAPE);
  memory.attach(landscape);
  expect(landscape.slideTo).toHaveBeenCalledWith(2, 0);   // same page, landscape index
  landscape.slideTo(5);                      // user swipes on to the Price Chart
  expect(memory.get()).toBe('price_chart');

  landscape.destroyed = true;                // rotate back
  const portraitAgain = fakeSwiper(PORTRAIT);
  memory.attach(portraitAgain);
  expect(portraitAgain.slideTo).toHaveBeenCalledWith(4, 0);
  expect(memory.get()).toBe('price_chart');
});

test('a page the new layout does not have leaves it on its own first page', () => {
  const memory = createPhonePageMemory();
  const landscape = fakeSwiper(LANDSCAPE);
  memory.attach(landscape);
  expect(memory.get()).toBe('opp_table');
  const portrait = fakeSwiper(PORTRAIT);     // portrait has no table page
  memory.attach(portrait);
  expect(portrait.slideTo).not.toHaveBeenCalled();
  expect(memory.get()).toBe('bar_chart');    // what portrait is showing now

  // AI Scores remembered, then a market with no AI page.
  portrait.slideTo(3);
  expect(memory.get()).toBe('ai_scores');
  const noAI = fakeSwiper(LANDSCAPE.filter(name => name !== 'ai_scores'));
  memory.attach(noAI);
  expect(noAI.slideTo).not.toHaveBeenCalled();
});

test('a carousel with no named slides (desktop, landscape tablet) is ignored and the page is kept', () => {
  const memory = createPhonePageMemory();
  const portrait = fakeSwiper(PORTRAIT);
  memory.attach(portrait);
  portrait.slideTo(2);
  const desktop = fakeSwiper(['', '', '']);
  expect(memory.attach(desktop)).toBe(false);
  expect(desktop.slideTo).not.toHaveBeenCalled();
  desktop.activeIndex = 1;
  desktop.emit('slideChange');               // never listened to
  expect(memory.get()).toBe('trade_detail');
});

test('a destroyed or missing Swiper is never called into (TW-BUG-0001)', () => {
  const memory = createPhonePageMemory();
  const dead = fakeSwiper(PORTRAIT);
  dead.destroyed = true;
  expect(memory.attach(dead)).toBe(false);
  expect(memory.attach(null)).toBe(false);
  expect(dead.slideTo).not.toHaveBeenCalled();
  expect(memory.get()).toBe('');
});

describe('the AI Scores page coming and going', () => {
  beforeEach(() => { jest.useFakeTimers(); });
  afterEach(() => { jest.useRealTimers(); });
  const settle = () => { jest.runOnlyPendingTimers(); };

  test('the user stays on the same page, not the same index', () => {
    const memory = createPhonePageMemory();
    const swiper = fakeSwiper(PORTRAIT, 0);
    memory.attach(swiper);
    swiper.slideTo(4);
    expect(memory.get()).toBe('price_chart');
    // The AI page is removed: the Price Chart is now index 3.
    swiper.slides.splice(3, 1);
    swiper.emit('slidesLengthChange');
    settle();
    expect(swiper.slideTo).toHaveBeenLastCalledWith(3, 0);
    expect(memory.get()).toBe('price_chart');
    // And back: the Price Chart is index 4 again.
    swiper.slides.splice(3, 0, { getAttribute: () => 'ai_scores' });
    swiper.emit('slidesLengthChange');
    settle();
    expect(swiper.slideTo).toHaveBeenLastCalledWith(4, 0);
    expect(memory.get()).toBe('price_chart');
  });

  test('the page on screen is removed: the page that takes its place is remembered', () => {
    const memory = createPhonePageMemory();
    const swiper = fakeSwiper(PORTRAIT, 0);
    memory.attach(swiper);
    swiper.slideTo(3);                                   // AI Scores
    const calls = swiper.slideTo.mock.calls.length;
    swiper.slides.splice(3, 1);
    swiper.emit('slidesLengthChange');
    settle();
    expect(swiper.slideTo.mock.calls.length).toBe(calls);
    expect(memory.get()).toBe('price_chart');
  });

  test('after the reload, a page restored before the AI page arrives is not left one page early', () => {
    const NO_AI = PORTRAIT.filter(name => name !== 'ai_scores');
    const memory = createPhonePageMemory('price_chart');
    const swiper = fakeSwiper(NO_AI);
    expect(memory.attach(swiper)).toBe(true);
    expect(swiper.slideTo).toHaveBeenLastCalledWith(3, 0);
    swiper.slides.splice(3, 0, { getAttribute: () => 'ai_scores' });   // the market arrives
    swiper.emit('slidesLengthChange');
    settle();
    expect(swiper.slideTo).toHaveBeenLastCalledWith(4, 0);
    expect(memory.get()).toBe('price_chart');
  });

  test('AI Scores itself is reopened when its page arrives, unless the user has started swiping', () => {
    const NO_AI = LANDSCAPE.filter(name => name !== 'ai_scores');
    const arrive = (swiper) => {
      swiper.slides.splice(4, 0, { getAttribute: () => 'ai_scores' });
      swiper.emit('slidesLengthChange');
      settle();
    };
    const memory = createPhonePageMemory('ai_scores');
    const swiper = fakeSwiper(NO_AI);
    expect(memory.attach(swiper)).toBe(false);
    arrive(swiper);
    expect(swiper.slideTo).toHaveBeenLastCalledWith(4, 0);
    expect(memory.get()).toBe('ai_scores');

    const touched = fakeSwiper(NO_AI);
    createPhonePageMemory('ai_scores').attach(touched);
    touched.emit('touchStart');
    arrive(touched);
    expect(touched.slideTo).not.toHaveBeenCalled();

    const late = fakeSwiper(NO_AI);
    createPhonePageMemory('ai_scores').attach(late);
    jest.advanceTimersByTime(16000);
    arrive(late);
    expect(late.slideTo).not.toHaveBeenCalled();
  });
});

// ---- The rotation reload (App.js reloads the page on orientationchange) ------------

const fakeStorage = () => {
  const data = {};
  return {
    getItem: key => (key in data ? data[key] : null),
    setItem: (key, value) => { data[key] = String(value); },
    removeItem: (key) => { delete data[key]; },
    data,
  };
};

test('the page survives the reload a rotation causes, exactly once', () => {
  const storage = fakeStorage();
  savePhonePageForReload('seasonal_chart', storage, 1000);
  expect(takePhonePageAfterReload(storage, 3000)).toBe('seasonal_chart');
  // One-shot: a later load in the same tab starts on its own first page.
  expect(takePhonePageAfterReload(storage, 3500)).toBe('');
  expect(Object.keys(storage.data)).toHaveLength(0);

  // The reloaded app starts from that page: landscape reopens the Trend Chart.
  const memory = createPhonePageMemory('seasonal_chart');
  const landscape = fakeSwiper(LANDSCAPE);
  expect(memory.attach(landscape)).toBe(true);
  expect(landscape.slideTo).toHaveBeenCalledWith(2, 0);
});

test('a stale, malformed or missing handoff is ignored', () => {
  const storage = fakeStorage();
  savePhonePageForReload('price_chart', storage, 1000);
  expect(takePhonePageAfterReload(storage, 1000 + 61000)).toBe('');      // older than a minute
  storage.setItem('tw_phone_page_rotation', '{not json');
  expect(takePhonePageAfterReload(storage, 2000)).toBe('');
  storage.setItem('tw_phone_page_rotation', JSON.stringify({ page: '<b>x</b>', at: 2000 }));
  expect(takePhonePageAfterReload(storage, 2000)).toBe('');
  savePhonePageForReload('', storage, 2000);                             // nothing to remember
  expect(takePhonePageAfterReload(storage, 2000)).toBe('');
  expect(takePhonePageAfterReload(null, 2000)).toBe('');
  expect(() => savePhonePageForReload('bar_chart', null)).not.toThrow();
  const broken = { getItem: () => { throw new Error('denied'); }, setItem: () => { throw new Error('denied'); }, removeItem: () => {} };
  expect(takePhonePageAfterReload(broken, 2000)).toBe('');
  expect(() => savePhonePageForReload('bar_chart', broken)).not.toThrow();
});

test('attach says whether the remembered page is back on screen', () => {
  expect(createPhonePageMemory().attach(fakeSwiper(LANDSCAPE))).toBe(false);          // nothing remembered
  expect(createPhonePageMemory('opp_table').attach(fakeSwiper(PORTRAIT))).toBe(false); // portrait has no table page
  const same = fakeSwiper(LANDSCAPE);
  expect(createPhonePageMemory('opp_table').attach(same)).toBe(true);                  // already on it
  expect(same.slideTo).not.toHaveBeenCalled();
});

