import { useEffect, useRef } from 'react';
import { resolveTaraMobileSlideIndex } from './bottomSlides';
import { liveSwiper } from './swiperInstance';

// Tara asked for a chart panel (show the price chart, AI Scores, the stats). The phone
// carousel has its own page names; bottomSlides.js maps Tara's desktop panel names to
// them. The request is retried when the carousel or the AI Scores page becomes available
// (a rotation swaps the Swiper; a market switch in the same action adds the AI page),
// because an unanswered request leaves Tara waiting until her timeout. Each request
// moves the carousel once, and only an applied move is reported back. `pending` is true
// while that same Tara action is still waiting: a request that already finished or timed
// out is never replayed later (for example when the user changes market by hand).
export const taraPanelRequestIsPending = (request, actionState) => Boolean(
  request && actionState
  && actionState.status === 'loading'
  && typeof request.turn_id === 'string'
  && actionState.turn_id === request.turn_id
);

// `resolveIndex` maps Tara's panel name to a carousel index; it defaults to the portrait
// page order, and the landscape layout passes its own (the table is its first page).
export const useTaraPhonePanelRequest = ({ request, pending, swiper, hasAIScores, onApplied, resolveIndex = resolveTaraMobileSlideIndex }) => {
  const appliedTurn = useRef('');
  const phoneSwiper = liveSwiper(swiper);
  useEffect(() => {
    if (!request || typeof request.turn_id !== 'string' || typeof request.slide !== 'string') return;
    if (!pending || appliedTurn.current === request.turn_id) return;
    const index = resolveIndex(request.slide, { hasAIScores });
    if (index < 0 || !phoneSwiper) return;
    appliedTurn.current = request.turn_id;
    phoneSwiper.slideTo(index);
    if (typeof onApplied === 'function') onApplied(request.turn_id, request.slide);
  }, [request, pending, phoneSwiper, hasAIScores]); // eslint-disable-line react-hooks/exhaustive-deps
};
