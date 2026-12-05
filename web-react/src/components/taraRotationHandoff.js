// Tara's chat across a phone rotation.
// App.js reloads the page on `orientationchange` (legacy, kept), which used to erase the
// chat and close Tara. Just before that reload the open flag and the conversation are
// written to sessionStorage; the reloaded app reads them back once.
// Rules (owner 2026-12-06): never kept across sessions (sessionStorage, read once, ignored
// after a minute), only for the same signed-in user, bounded in size, cleared on logout.
// Only finished messages travel: a question still waiting for its answer is not replayed.

const KEY = 'tw_tara_rotation';
const MAX_AGE_MS = 60000;
export const TARA_HANDOFF_MAX_MESSAGES = 40;
export const TARA_HANDOFF_MAX_CHARS = 150000;

const sessionStore = () => {
  try { return window.sessionStorage; } catch (e) { return null; }
};

const signedInUser = (userId) => {
  const id = userId === undefined || userId === null ? '' : String(userId);
  return id && id !== '0' ? id : '';
};

const isPlainList = (value) => Array.isArray(value) && value.every(item => item && typeof item === 'object');

// The newest messages that fit the cap, oldest dropped first.
export const boundTaraChat = (chat, maxMessages = TARA_HANDOFF_MAX_MESSAGES, maxChars = TARA_HANDOFF_MAX_CHARS) => {
  const source = chat && typeof chat === 'object' ? chat : {};
  let messages = isPlainList(source.messages) ? source.messages.slice(-maxMessages) : [];
  let history = isPlainList(source.history) ? source.history.slice(-maxMessages) : [];
  const guided = isPlainList(source.guided) ? source.guided.slice(0, 6) : [];
  const patternKey = typeof source.patternKey === 'string' ? source.patternKey.slice(0, 300) : '';
  const size = () => JSON.stringify({ messages, history, guided, patternKey }).length;
  while (size() > maxChars && (messages.length > 1 || history.length > 0)) {
    if (history.length > messages.length || messages.length <= 1) history = history.slice(1);
    else messages = messages.slice(1);
  }
  if (size() > maxChars) return null;
  return { messages, history, guided, patternKey };
};

// The mounted phone Chatbot registers how to read its conversation; App calls it at the
// moment of the reload. Returns the function that unregisters it.
let readChat = null;
export const registerTaraChatReader = (reader) => {
  readChat = typeof reader === 'function' ? reader : null;
  return () => { if (readChat === reader) readChat = null; };
};

export const clearTaraReloadHandoff = (storage = sessionStore()) => {
  try { if (storage) storage.removeItem(KEY); } catch (e) { /* nothing to clear */ }
};

export const saveTaraForReload = ({ userId, open }, storage = sessionStore(), now = Date.now()) => {
  try {
    if (!storage) return false;
    const user = signedInUser(userId);
    let chat = null;
    try { chat = readChat ? boundTaraChat(readChat()) : null; } catch (e) { chat = null; }
    // Nothing worth carrying: Tara is closed and was never talked to.
    const talked = !!(chat && chat.history.length > 0);
    if (!user || (!open && !talked)) { storage.removeItem(KEY); return false; }
    storage.setItem(KEY, JSON.stringify({ user, at: now, open: open === true, chat: talked ? chat : null }));
    return true;
  } catch (e) {
    clearTaraReloadHandoff(storage);   // a full store must not leave a stale chat behind
    return false;
  }
};

// Read once at start-up. Anything stale, malformed or written by another user is dropped.
export const takeTaraAfterReload = (userId, storage = sessionStore(), now = Date.now()) => {
  try {
    if (!storage) return null;
    const raw = storage.getItem(KEY);
    storage.removeItem(KEY);
    if (!raw) return null;
    const saved = JSON.parse(raw);
    const user = signedInUser(userId);
    const age = now - Number(saved && saved.at);
    if (!saved || !user || saved.user !== user || !(age >= 0 && age <= MAX_AGE_MS)) return null;
    const chat = saved.chat ? boundTaraChat(saved.chat) : null;
    return { open: saved.open === true, chat: chat && chat.messages.length > 0 ? chat : null };
  } catch (e) {
    return null;
  }
};

// The restored conversation waits here until the phone Chatbot mounts (it is lazy: it
// mounts when Tara first opens). Handed out once.
let restoredChat = null;
export const holdRestoredTaraChat = (chat) => { restoredChat = chat || null; };
export const consumeRestoredTaraChat = () => {
  const chat = restoredChat;
  restoredChat = null;
  return chat;
};
