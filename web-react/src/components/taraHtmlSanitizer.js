// Tara's reply is server/model-generated HTML rendered with dangerouslySetInnerHTML, and
// Tara is fed user-influenceable context, so a crafted prompt could try to emit active
// markup. This is an allowlist sanitizer: every tag is rebuilt from scratch.
//
//   - Only the formatting tags below survive; every other tag is removed (its text stays).
//   - Script/style/iframe/svg style blocks are removed together with their content.
//   - Attributes are re-emitted in one canonical form (name="value"), so parser tricks
//     such as <div/onclick=...> cannot smuggle a handler past a pattern match.
//   - Formatting tags keep only class, title, role, lang, dir, tabindex (0 or -1),
//     data-* and aria-*; links also keep href, target and rel. So no on* handlers, no
//     style, no id/name. (Tara's tappable list rows are a div with class, role,
//     tabindex and data-* - tara_phone_surface.phone_row_html.)
//   - No javascript:/data:/vbscript: links (entity-encoded schemes included).
//   - Table tags (Tara's compact answer tables) keep NO attributes except a plain class
//     and, on cells, colspan/rowspan.
//   - Any "<" that is not part of a rebuilt tag is escaped, so nothing unparsed is left.
//
// DOMPurify remains the gold-standard upgrade if the dependency is ever added.

const BLOCKS_REMOVED_WITH_CONTENT = 'script|style|iframe|object|embed|svg|math|link|meta';

const TEXT_TAGS = new Set(['b', 'br', 'i', 'a', 'span', 'div', 'small']);
const TABLE_TAGS = new Set(['table', 'thead', 'tbody', 'tr', 'th', 'td']);
const CELL_TAGS = new Set(['th', 'td']);

const GLOBAL_ATTRS = new Set(['class', 'title', 'role', 'lang', 'dir', 'tabindex']);
const LINK_ATTRS = new Set(['href', 'target', 'rel']);
const isAllowedAttr = (tag, name) => (
  !name.startsWith('on')
  && (GLOBAL_ATTRS.has(name) || /^(?:data|aria)-[a-z0-9_-]+$/.test(name) || (tag === 'a' && LINK_ATTRS.has(name)))
);

const TAG = /<\/?[a-zA-Z][^>]*>/g;
// name, then an optional "double", 'single' or bare value.
const ATTR = /([^\s"'<>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'<>`]+)))?/g;

const escapeAttr = (value) => String(value)
  .replace(/"/g, '&quot;')
  .replace(/</g, '&lt;')
  .replace(/>/g, '&gt;');

// Relative links, fragments and http(s)/mailto/tel are fine. Anything else that could be a
// scheme, including one hidden behind character references, is not.
const isSafeUrl = (value) => {
  // Browsers ignore whitespace and control characters inside a scheme.
  // eslint-disable-next-line no-control-regex
  const compact = String(value).replace(/[\u0000- \u007f-\u009f]+/g, '');
  const head = compact.split(/[/?#]/)[0];
  if (!head.includes(':') && !head.includes('&')) return true;
  return /^(?:https?|mailto|tel):/i.test(compact);
};

const safeClass = (value) => String(value)
  .split(/\s+/)
  .filter(token => /^[A-Za-z][A-Za-z0-9_-]{0,40}$/.test(token))
  .slice(0, 6)
  .join(' ');

const rebuildAttributes = (tag, source) => {
  const out = [];
  const seen = new Set();
  let hasTarget = false;
  let hasRel = false;
  let match;
  ATTR.lastIndex = 0;
  while ((match = ATTR.exec(source)) !== null) {
    const name = match[1].toLowerCase();
    const value = match[2] ?? match[3] ?? match[4] ?? '';
    if (!/^[a-z][a-z0-9_-]*$/.test(name) || seen.has(name)) continue;
    seen.add(name);

    if (TABLE_TAGS.has(tag)) {
      if (name === 'class') {
        const cls = safeClass(value);
        if (cls) out.push(`class="${cls}"`);
      } else if ((name === 'colspan' || name === 'rowspan') && CELL_TAGS.has(tag) && /^[1-9]\d?$/.test(value)) {
        out.push(`${name}="${value}"`);
      }
      continue;
    }

    if (!isAllowedAttr(tag, name)) continue;
    if (name === 'href') {
      out.push(`${name}="${isSafeUrl(value) ? escapeAttr(value) : '#'}"`);
      continue;
    }
    // Focusable (0) or scripted-focus only (-1); never a positive value that reorders tabbing.
    if (name === 'tabindex' && value !== '0' && value !== '-1') continue;
    if (name === 'target') hasTarget = true;
    if (name === 'rel') hasRel = true;
    out.push(`${name}="${escapeAttr(value)}"`);
  }
  // A link that opens a new tab must not hand the new page a handle on this one.
  if (tag === 'a' && hasTarget && !hasRel) out.push('rel="noopener noreferrer"');
  return out.length ? ' ' + out.join(' ') : '';
};

const rebuildTag = (raw) => {
  const match = raw.match(/^<(\/?)([a-zA-Z][a-zA-Z0-9]*)([\s\S]*)>$/);
  if (!match) return '';
  const closing = match[1] === '/';
  const tag = match[2].toLowerCase();
  if (!TEXT_TAGS.has(tag) && !TABLE_TAGS.has(tag)) return '';
  if (tag === 'br') return '<br>';
  if (closing) return `</${tag}>`;
  return `<${tag}${rebuildAttributes(tag, match[3])}>`;
};

export const sanitizeBotHtml = (html) => {
  if (typeof html !== 'string') return '';
  let s = html;
  s = s.replace(new RegExp(`<\\s*(${BLOCKS_REMOVED_WITH_CONTENT})[\\s\\S]*?<\\s*\\/\\s*\\1\\s*>`, 'gi'), '');
  s = s.replace(new RegExp(`<\\s*\\/?\\s*(${BLOCKS_REMOVED_WITH_CONTENT})\\b[^>]*>`, 'gi'), '');
  s = s.replace(/<!--[\s\S]*?-->/g, '');
  s = s.replace(/<[!?][^>]*>/g, '');

  let out = '';
  let last = 0;
  let match;
  TAG.lastIndex = 0;
  while ((match = TAG.exec(s)) !== null) {
    out += s.slice(last, match.index).replace(/</g, '&lt;');
    out += rebuildTag(match[0]);
    last = match.index + match[0].length;
  }
  out += s.slice(last).replace(/</g, '&lt;');
  return out;
};

export default sanitizeBotHtml;
