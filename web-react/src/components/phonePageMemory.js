// Remembers which phone page is on screen so turning the phone reopens the same page.
// Portrait and landscape are two separate layouts, each with its own Swiper. A rotation
// swaps them, and on a real phone App.js also RELOADS the page on `orientationchange`
// (legacy, kept), so the page has to survive both a layout swap (kept in memory here)
// and a reload (handed across in sessionStorage by the two functions below). Either way
// the user used to land back on page 1.
// Pages are identified by the semantic data-phone-slide name each layout puts on its
// slides (bottomSlides.js), never by index: the two layouts number their pages
// differently (landscape has the table as its first page).
import { liveSwiper } from './swiperInstance';

// The data-phone-slide name of every slide, in carousel order ('' for an unnamed slide).
export const phoneSlideNames = (swiper) => {
  const slides = swiper && swiper.slides;
  if (!slides || typeof slides.length !== 'number') return [];
  const names = [];
  for (let i = 0; i < slides.length; i += 1) {
    const el = slides[i];
    names.push(el && typeof el.getAttribute === 'function' ? (el.getAttribute('data-phone-slide') || '') : '');
  }
  return names;
};

export const activePhoneSlideName = (swiper) => (
  swiper && Number.isInteger(swiper.activeIndex) ? (phoneSlideNames(swiper)[swiper.activeIndex] || '') : ''
);

// One-shot handoff across the rotation reload. Written just before the reload, read and
// removed at start-up, and ignored unless it is fresh, so a later visit in the same tab
// never reopens an old page.
const RELOAD_KEY = 'tw_phone_page_rotation';
const RELOAD_MAX_AGE_MS = 60000;
// How long a remembered page that is missing from a new carousel is still wanted.
const AWAIT_PAGE_MS = 15000;
const sessionStore = () => {
  try { return window.sessionStorage; } catch (e) { return null; }
};

export const savePhonePageForReload = (page, storage = sessionStore(), now = Date.now()) => {
  try {
    if (!storage) return;
    if (page) storage.setItem(RELOAD_KEY, JSON.stringify({ page, at: now }));
    else storage.removeItem(RELOAD_KEY);
  } catch (e) { /* private mode or a full store: the page simply is not remembered */ }
};

export const takePhonePageAfterReload = (storage = sessionStore(), now = Date.now()) => {
  try {
    if (!storage) return '';
    const raw = storage.getItem(RELOAD_KEY);
    storage.removeItem(RELOAD_KEY);
    if (!raw) return '';
    const saved = JSON.parse(raw);
    const age = now - Number(saved && saved.at);
    return saved && typeof saved.page === 'string' && /^[a-z_]{1,40}$/.test(saved.page)
      && age >= 0 && age <= RELOAD_MAX_AGE_MS ? saved.page : '';
  } catch (e) {
    return '';
  }
};

export const createPhonePageMemory = (initialPage = '') => {
  let page = typeof initialPage === 'string' ? initialPage : '';

  const record = (swiper) => {
    const live = liveSwiper(swiper);
    if (!live) return;
    const name = activePhoneSlideName(live);
    if (name) page = name;
  };

  return {
    get: () => page,
    // Called when a layout's Swiper registers. Returns true when the remembered page
    // exists in this carousel and is now on screen (so the layout should not apply its
    // own first-page default). A carousel with no named slides (the desktop and
    // landscape-tablet lower carousel) is left alone and the remembered page is kept,
    // so a tablet turned back upright still returns to its page.
    attach: (swiper) => {
      const live = liveSwiper(swiper);
      if (!live) return false;
      const names = phoneSlideNames(live);
      if (!names.some(Boolean)) return false;
      const index = page ? names.indexOf(page) : -1;
      // The remembered page is not in this carousel YET: after the rotation reload the
      // market, and with it the AI Scores page, arrives a moment after the first render.
      // Keep asking for it for a short while, unless the user starts swiping.
      let awaited = index < 0 ? page : '';
      const awaitedUntil = Date.now() + AWAIT_PAGE_MS;
      if (index >= 0 && index !== live.activeIndex) live.slideTo(index, 0);
      record(live);
      if (typeof live.on === 'function') {
        live.on('slideChange', () => record(live));
        live.on('touchStart', () => { awaited = ''; });
        // The AI Scores page comes and goes with the market, which renumbers the pages
        // after it. Stay on the same PAGE, not the same index (after the reload a page
        // restored before the AI page arrived used to end up one page early).
        live.on('slidesLengthChange', () => {
          const wanted = awaited && Date.now() <= awaitedUntil ? awaited : page;
          setTimeout(() => {
            const current = liveSwiper(live);
            if (!current) return;
            const at = wanted ? phoneSlideNames(current).indexOf(wanted) : -1;
            if (at >= 0) {
              if (wanted === awaited) awaited = '';
              if (at !== current.activeIndex) current.slideTo(at, 0);
            }
            record(current);
          }, 0);
        });
      }
      return index >= 0;
    },
  };
};
