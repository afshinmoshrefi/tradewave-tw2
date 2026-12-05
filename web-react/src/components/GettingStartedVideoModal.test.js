import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import GettingStartedVideoModal, { gettingStartedReopenHint } from './GettingStartedVideoModal';

describe('GettingStartedVideoModal', () => {
  test('renders the privacy-enhanced player without autoplay', () => {
    render(<GettingStartedVideoModal UITheme="dark" onClose={() => {}} />);

    const player = screen.getByTitle('TradeWave Getting Started video');
    expect(player).toHaveAttribute('src', expect.stringContaining('youtube-nocookie.com/embed/7ZQoj2e93oo'));
    expect(player.getAttribute('src')).not.toContain('autoplay=1');
  });

  test('closes from the primary action', () => {
    const onClose = jest.fn();
    render(<GettingStartedVideoModal UITheme="light" onClose={onClose} />);

    fireEvent.click(screen.getByRole('button', { name: 'Go to Wave Viewer' }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  test('tells a phone user how to reopen the guide without a toolbar', () => {
    render(<GettingStartedVideoModal UITheme="dark" onClose={() => {}} />);
    // jsdom is a desktop browser: the desktop wording is on screen.
    expect(screen.getByText('Use the video icon in the toolbar to watch this guide again.')).toBeInTheDocument();
    expect(gettingStartedReopenHint(true)).toBe('To watch this guide again, tap ? on any chart page, then Intro Video.');
    expect(gettingStartedReopenHint(true)).not.toMatch(/toolbar|icon/);
    expect(gettingStartedReopenHint(false)).toMatch(/video icon in the toolbar/);
  });
});
