import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import {
  WHATS_NEW_RELEASE, WHATS_NEW_STORAGE_KEY, OPEN_WHATS_NEW_EVENT, markWhatsNewSeen,
  openWhatsNew, setWhatsNewAutoShow, shouldAutoShowWhatsNew, whatsNewAutoShowEnabled,
} from './whatsNew';
import WhatsNewDialog from './WhatsNewDialog';
import { lsGet, lsSet } from './Common';

const memory = () => {
  const store = {};
  return {
    store,
    get: (key, fallback = null) => (key in store ? store[key] : fallback),
    set: (key, value) => { store[key] = value; },
  };
};

test('shows once per release while the setting is on', () => {
  const m = memory();
  expect(shouldAutoShowWhatsNew(m.get)).toBe(true);           // never seen, default on
  markWhatsNewSeen(m.get, m.set);
  expect(shouldAutoShowWhatsNew(m.get)).toBe(false);          // seen this release
  expect(shouldAutoShowWhatsNew(m.get, 'tradewave-2.1')).toBe(true);   // next release
});

test('turning it off stops the automatic opening; turning it on brings it back', () => {
  const m = memory();
  setWhatsNewAutoShow(m.get, m.set, false);
  expect(whatsNewAutoShowEnabled(m.get)).toBe(false);
  expect(shouldAutoShowWhatsNew(m.get, 'tradewave-2.1')).toBe(false);
  markWhatsNewSeen(m.get, m.set, 'tradewave-2.1');
  expect(m.store[WHATS_NEW_STORAGE_KEY]).toEqual({ show: false, seen: 'tradewave-2.1' });
  setWhatsNewAutoShow(m.get, m.set, true);
  expect(shouldAutoShowWhatsNew(m.get, 'tradewave-2.2')).toBe(true);
});

test('openWhatsNew fires the window event', () => {
  const handler = jest.fn();
  window.addEventListener(OPEN_WHATS_NEW_EVENT, handler);
  openWhatsNew();
  window.removeEventListener(OPEN_WHATS_NEW_EVENT, handler);
  expect(handler).toHaveBeenCalledTimes(1);
});

test('release notes content follows the copy rules', () => {
  const text = JSON.stringify(WHATS_NEW_RELEASE);
  expect(text).not.toMatch(/—/);                 // no em dash
  expect(text).not.toMatch(/\b(typical|median)\b/i);
  WHATS_NEW_RELEASE.groups.forEach((g) => g.items.forEach((item) => {
    expect(item.title.length).toBeGreaterThan(0);
    expect(item.text.length).toBeGreaterThan(0);
  }));
});

test('dialog lists every feature and the checkbox saves the setting', () => {
  lsSet(WHATS_NEW_STORAGE_KEY, null);
  const onClose = jest.fn();
  render(<WhatsNewDialog UITheme="dark" onClose={onClose} />);
  expect(screen.getByRole('dialog', { name: WHATS_NEW_RELEASE.title })).toBeInTheDocument();
  WHATS_NEW_RELEASE.groups.forEach((g) => g.items.forEach((item) => {
    expect(screen.getByText(item.text)).toBeInTheDocument();
  }));
  const box = screen.getByRole('checkbox');
  expect(box).toBeChecked();
  fireEvent.click(box);
  expect(box).not.toBeChecked();
  expect(whatsNewAutoShowEnabled(lsGet)).toBe(false);
  fireEvent.click(box);
  expect(whatsNewAutoShowEnabled(lsGet)).toBe(true);
});
