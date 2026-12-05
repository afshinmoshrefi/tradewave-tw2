import {
  boundTaraChat, clearTaraReloadHandoff, consumeRestoredTaraChat, holdRestoredTaraChat,
  registerTaraChatReader, saveTaraForReload, takeTaraAfterReload,
  TARA_HANDOFF_MAX_CHARS, TARA_HANDOFF_MAX_MESSAGES,
} from './taraRotationHandoff';

const fakeStorage = () => {
  const data = {};
  return {
    getItem: key => (key in data ? data[key] : null),
    setItem: (key, value) => { data[key] = String(value); },
    removeItem: (key) => { delete data[key]; },
    data,
  };
};

const CHAT = {
  messages: [
    { role: 'bot', text: "Hi, I'm <b>Tara</b>." },
    { role: 'user', text: 'How strong is AAPL?' },
    { role: 'bot', text: 'AAPL finished up in 13 of 20 years.', parts: { lead: 'x' }, showTableLink: true },
  ],
  history: [{ role: 'user', content: 'How strong is AAPL?' }, { role: 'assistant', content: 'AAPL finished up in 13 of 20 years.' }],
  guided: [{ label: 'Study AAPL', prompt: 'Study AAPL' }],
  patternKey: '2|AAPL|2026-12-08|30|20|cons|0',
};

let unregister = () => {};
afterEach(() => { unregister(); consumeRestoredTaraChat(); });

test('the open panel and the conversation survive the rotation reload, once', () => {
  const storage = fakeStorage();
  unregister = registerTaraChatReader(() => CHAT);
  expect(saveTaraForReload({ userId: 'u-1', open: true }, storage, 1000)).toBe(true);
  const back = takeTaraAfterReload('u-1', storage, 4000);
  expect(back.open).toBe(true);
  expect(back.chat).toEqual(CHAT);
  // Read once: nothing is left for a later load in the same tab.
  expect(Object.keys(storage.data)).toHaveLength(0);
  expect(takeTaraAfterReload('u-1', storage, 4500)).toBeNull();
});

test('a closed Tara keeps her conversation; a closed Tara nobody talked to stores nothing', () => {
  const storage = fakeStorage();
  unregister = registerTaraChatReader(() => CHAT);
  saveTaraForReload({ userId: 'u-1', open: false }, storage, 1000);
  expect(takeTaraAfterReload('u-1', storage, 2000)).toEqual({ open: false, chat: CHAT });

  unregister();
  unregister = registerTaraChatReader(() => ({ messages: [CHAT.messages[0]], history: [], guided: [], patternKey: '' }));
  expect(saveTaraForReload({ userId: 'u-1', open: false }, storage, 1000)).toBe(false);
  expect(Object.keys(storage.data)).toHaveLength(0);
  // Open with only the greeting: the panel reopens, with a fresh greeting.
  expect(saveTaraForReload({ userId: 'u-1', open: true }, storage, 1000)).toBe(true);
  expect(takeTaraAfterReload('u-1', storage, 2000)).toEqual({ open: true, chat: null });
});

test('never another user, never a signed-out user, never after a minute', () => {
  const storage = fakeStorage();
  unregister = registerTaraChatReader(() => CHAT);
  saveTaraForReload({ userId: 'u-1', open: true }, storage, 1000);
  expect(takeTaraAfterReload('u-2', storage, 2000)).toBeNull();
  expect(Object.keys(storage.data)).toHaveLength(0);       // dropped, not left for u-1 either

  saveTaraForReload({ userId: 'u-1', open: true }, storage, 1000);
  expect(takeTaraAfterReload('u-1', storage, 1000 + 61000)).toBeNull();

  for (const guest of ['0', 0, '', null, undefined]) {
    expect(saveTaraForReload({ userId: guest, open: true }, storage, 1000)).toBe(false);
    expect(Object.keys(storage.data)).toHaveLength(0);
  }
  saveTaraForReload({ userId: 'u-1', open: true }, storage, 1000);
  expect(takeTaraAfterReload('0', storage, 2000)).toBeNull();
});

test('logout clears it', () => {
  const storage = fakeStorage();
  unregister = registerTaraChatReader(() => CHAT);
  saveTaraForReload({ userId: 'u-1', open: true }, storage, 1000);
  clearTaraReloadHandoff(storage);
  expect(Object.keys(storage.data)).toHaveLength(0);
  expect(takeTaraAfterReload('u-1', storage, 2000)).toBeNull();
});

test('the stored chat is bounded: newest messages kept, oldest dropped', () => {
  const many = Array.from({ length: 90 }, (_, i) => ({ role: i % 2 ? 'bot' : 'user', text: `message ${i}` }));
  const bounded = boundTaraChat({ messages: many, history: many.map(m => ({ role: 'user', content: m.text })), guided: [], patternKey: 'k' });
  expect(bounded.messages).toHaveLength(TARA_HANDOFF_MAX_MESSAGES);
  expect(bounded.messages[bounded.messages.length - 1].text).toBe('message 89');
  expect(bounded.history).toHaveLength(TARA_HANDOFF_MAX_MESSAGES);

  const huge = Array.from({ length: 12 }, (_, i) => ({ role: 'bot', text: `${i}:` + 'x'.repeat(40000) }));
  const trimmed = boundTaraChat({ messages: huge, history: [], guided: [], patternKey: '' });
  expect(JSON.stringify(trimmed).length).toBeLessThanOrEqual(TARA_HANDOFF_MAX_CHARS + 100);
  expect(trimmed.messages[trimmed.messages.length - 1].text.startsWith('11:')).toBe(true);
  // One message larger than the whole cap: nothing is stored rather than a cut answer.
  expect(boundTaraChat({ messages: [{ role: 'bot', text: 'x'.repeat(TARA_HANDOFF_MAX_CHARS + 10) }], history: [] })).toBeNull();
  expect(boundTaraChat(null)).toEqual({ messages: [], history: [], guided: [], patternKey: '' });
  expect(boundTaraChat({ messages: 'nope', history: [1, 2] })).toEqual({ messages: [], history: [], guided: [], patternKey: '' });
});

test('malformed or unavailable storage is ignored, and a failed write leaves nothing stale', () => {
  const storage = fakeStorage();
  storage.setItem('tw_tara_rotation', '{not json');
  expect(takeTaraAfterReload('u-1', storage, 1000)).toBeNull();
  expect(takeTaraAfterReload('u-1', null, 1000)).toBeNull();
  expect(saveTaraForReload({ userId: 'u-1', open: true }, null, 1000)).toBe(false);

  const full = fakeStorage();
  full.setItem('tw_tara_rotation', 'old');
  full.setItem = () => { throw new Error('QuotaExceededError'); };
  unregister = registerTaraChatReader(() => CHAT);
  expect(saveTaraForReload({ userId: 'u-1', open: true }, full, 1000)).toBe(false);
  expect(full.getItem('tw_tara_rotation')).toBeNull();

  // A reader that throws does not stop the open flag from travelling.
  unregister();
  unregister = registerTaraChatReader(() => { throw new Error('unmounted'); });
  expect(saveTaraForReload({ userId: 'u-1', open: true }, storage, 1000)).toBe(true);
  expect(takeTaraAfterReload('u-1', storage, 1500)).toEqual({ open: true, chat: null });
});

test('the restored chat is handed to the Chatbot once', () => {
  holdRestoredTaraChat(CHAT);
  expect(consumeRestoredTaraChat()).toBe(CHAT);
  expect(consumeRestoredTaraChat()).toBeNull();
});
