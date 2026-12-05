import { sanitizeBotHtml } from './taraHtmlSanitizer';

// Tara's reply as plain text, for the chat history sent back to the server and for the
// action audit. Block boundaries become line breaks and cell/row-part boundaries become
// a space: stripping the tags alone glued a list together ("Sharpe 4.312. FTS-PK",
// "(44 days)10/10 yrs"), so the next turn read numbers that were never shown.
export const botHtmlToPlainText = (html) => {
  const safe = sanitizeBotHtml(html)
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/(?:div|tr|table|thead|tbody)\s*>/gi, '\n')
    .replace(/<\/(?:td|th)\s*>/gi, ' ')
    // The parts of a phone list row are stacked spans: symbol line, stats, market.
    .replace(/<\/span\s*>(?=\s*<span\b)/gi, ' ');
  let text;
  if (typeof document !== 'undefined') {
    const node = document.createElement('div');
    node.innerHTML = safe;
    text = String(node.textContent || '');
  } else {
    text = safe.replace(/<[^>]*>/g, '');
  }
  return text
    .replace(/[ \t\u00a0]+/g, ' ')
    .replace(/ *\n */g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
};

export default botHtmlToPlainText;
