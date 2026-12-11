// "What's New in TradeWave 2.0" release notes (owner 2026-12-11).
//
// Shown once after sign-in when a new release id is published, and any time from Help.
// The user can turn the automatic opening off and back on with the checkbox in the window.
// The preference uses lsGet/lsSet (Common.js), which scope it to the signed-in account.
//
// To publish the next release notes: change WHATS_NEW_RELEASE.id and the groups. Everyone
// whose setting is on sees the new list once.

export const WHATS_NEW_STORAGE_KEY = 'tw_whats_new';
// Opens the window from anywhere (Help panel, phone help): window.dispatchEvent(new Event(...)).
export const OPEN_WHATS_NEW_EVENT = 'tw-open-whats-new';

export const WHATS_NEW_RELEASE = {
  id: 'tradewave-2.0',
  title: "What's New in TradeWave 2.0",
  intro: 'Here is everything we added since October. Every result still comes from real past prices.',
  groups: [
    {
      title: 'Tara, Your AI Research Assistant',
      items: [
        { title: 'Short, Colored Answers', text: 'Tara answers with the result first, then the numbers and how she found them, with a what-if button you can tap.', star: true },
        { title: 'Tara on Your Phone', text: 'Ask Tara from your phone. She can load charts, change settings and show tappable lists.', star: true },
        { title: 'Test Your Own Belief', text: 'Tell Tara what you believe about a market, like "stocks rise after a down month", and she checks it against history.' },
        { title: 'Tara Reads Your Portfolios', text: 'Tara can list your portfolios and add a pattern to one after you confirm.' },
        { title: 'Reasons for Missing AI Scores', text: 'When an AI score is not available, the table now tells you why.' },
      ],
    },
    {
      title: 'Ask a Question',
      items: [
        { title: 'Ask Your Own Market Questions', text: 'Type a question like "crude up in September, then Exxon in December" and see the answer year by year, on any market, over 2 to 100 years.', star: true },
        { title: 'Save, Compare and Share', text: 'Save your questions, compare them side by side, download a PDF or CSV, and share a link.' },
      ],
    },
    {
      title: 'Wave Viewer',
      items: [
        { title: 'Seasonal Periods', text: 'Santa Claus Rally, Sell in May, Best Six Months and more are now in the Presets menu. Tara can load them too.', star: true },
        { title: 'Redesigned Pattern Stats', text: 'Wave Stats is now Pattern Stats: two clear tables (Pattern Stats and Pattern Details) and a Cumulative Return chart that compares the pattern with S&P 500 buy and hold.', star: true },
        { title: 'Timing Check', text: 'Planning to buy or sell? See if waiting a few weeks helped in past years.', star: true },
        { title: 'Explain This Pattern', text: 'Get a plain-English article about the pattern you have loaded.' },
        { title: 'Trend Chart Zoom', text: 'Zoom in on the pattern window. The start and end dates show while you drag an edge.' },
        { title: 'Enhanced Picture Downloads', text: 'Download sharp, publish-ready pictures of the screen, bar chart, trend chart, stats or price chart, on a white or black background, with titles.', star: true },
        { title: 'Buy and Hold Across Time', text: 'Compare buying and holding across many past years.' },
        { title: 'Shared Report Links', text: 'A shared report link opens the exact same pattern for the person you send it to.' },
      ],
    },
    {
      title: 'Opportunities Table',
      items: [
        { title: 'Choose 2026 or 2027', text: 'Switch the analytics year to see the full 2027 opportunities now.', star: true },
        { title: 'Cleaner Controls', text: 'Shorter sort labels, a smaller filter box and better lined-up controls.' },
        { title: 'Opens on Today’s Market Date', text: 'The table opens on the current New York market day.' },
        { title: 'Published Lists', text: 'Lists published by TradeWave show for everyone, and Tara can pick them for you.' },
      ],
    },
    {
      title: 'Phones',
      items: [
        { title: 'Phone Redesign', text: 'Drag the trend window with big handles, get help on every page, use landscape, and undo a drag.', star: true },
        { title: 'Tap a Bar for That Year', text: 'Tap a bar to open that year’s price chart. Press and hold to read its numbers.' },
        { title: 'Ask a Question on Phones', text: 'Ask a Question and its results fit your phone screen.' },
      ],
    },
    {
      title: 'Learning and Reliability',
      items: [
        { title: 'Learn Library with Videos', text: 'Learn is now a bigger library of guides and videos.' },
        { title: 'Faster and Steadier', text: 'Faster loading and many fixes for blank charts and stuck controls.' },
      ],
    },
  ],
};

const readPrefs = (lsGet) => {
  const value = lsGet(WHATS_NEW_STORAGE_KEY, null);
  return value && typeof value === 'object' ? value : {};
};

// true when the window should open by itself: the setting is on (the default) and this
// release has not been shown yet.
export function shouldAutoShowWhatsNew(lsGet, releaseId = WHATS_NEW_RELEASE.id) {
  const prefs = readPrefs(lsGet);
  return prefs.show !== false && prefs.seen !== releaseId;
}

export function whatsNewAutoShowEnabled(lsGet) {
  return readPrefs(lsGet).show !== false;
}

export function markWhatsNewSeen(lsGet, lsSet, releaseId = WHATS_NEW_RELEASE.id) {
  lsSet(WHATS_NEW_STORAGE_KEY, { ...readPrefs(lsGet), seen: releaseId });
}

export function setWhatsNewAutoShow(lsGet, lsSet, show) {
  lsSet(WHATS_NEW_STORAGE_KEY, { ...readPrefs(lsGet), show: Boolean(show) });
}

export const openWhatsNew = () => {
  if (typeof window !== 'undefined') window.dispatchEvent(new Event(OPEN_WHATS_NEW_EVENT));
};
