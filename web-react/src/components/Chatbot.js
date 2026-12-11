import React, { useState, useEffect, useRef, useContext } from 'react';
import { UserContext } from './UserContext';
import { appserverURL, themeColors, getSelectedIDFromSecuritiesList2, setCookie } from './Common';
import TrendScorePopup from './TrendScorePopup';
import SharpeRatioPopup from './SharpeRatioPopup';
import SeasonalPatternsPopup from './SeasonalPatternsPopup';
import TrendChartPopup from './TrendChartPopup';
import BarChartPopup from './BarChartPopup';
import ProjectionPopup from './ProjectionPopup';
import PECyclePopup from './PECyclePopup';
import MFEMAEPopup from './MFEMAEPopup';
import TWRPopup from './TWRPopup';
import WatchlistPopup from './WatchlistPopup';
import OppTablePopup from './OppTablePopup';
import GettingStartedPopup from './GettingStartedPopup';
import DaysOutPopup from './DaysOutPopup';
import TimingCheckGuidePopup from './TimingCheckGuidePopup';
import YearsRangePopup from './YearsRangePopup';
import FilteringPopup from './FilteringPopup';
import AIScoresPopup from './AIScoresPopup';
import TaraFormatA, { validateTaraParts } from './TaraFormatA';
import TaraLoadingSteps from './TaraLoadingSteps';
import { MOBILE_SLIDES_WITH_AI } from './bottomSlides';
import { registerTaraChatReader, consumeRestoredTaraChat } from './taraRotationHandoff';
import { taraRowFromElement } from './taraListRows';
import TaraPortfolioConfirm from './TaraPortfolioConfirm';
import {
  nextTaraListedRows,
  normalizeTaraListedRows,
  normalizeTaraPortfolioConfirm,
  taraPortfolioAddOutcome,
  TARA_SAVE_CANCELLED,
  TARA_SAVE_UNCONFIRMED,
} from './taraPortfolioConfirm';
import { botHtmlToPlainText } from './taraPlainText';
import { namedViewSnapshot, NAMED_PERIOD_PRESETS } from './namedPeriod';
import './styles/Chatbot.css';
import {
  buildChatbotScreenContext,
  buildOpportunityTableContext,
  deriveDirectionFromBars,
  parseOptionalNumber,
} from './chatbotScreenContext';
import { VIEWER_CYCLE_CHANGE_EVENT, isViewerCycle } from './viewerCycleState';
import {
  containsInternalToolMarkup,
  taraTrendFailureHasPrimaryData,
  taraViewKey,
} from './taraActionContract';
import {
  formatTaraPatternLabel,
  normalizeTaraPatternContext,
  taraConversationHasUserWork,
  taraPatternChangeWasChatDriven,
  taraPatternContextKey,
  taraPatternResetMessage,
} from './taraConversationContext';
import {
  normalizeTaraGuidedQuestions,
  withStudyCard,
  taraIntroQuestions,
  taraRetryQuestions,
} from './taraGuidedQuestions';
import { sanitizeBotHtml } from './taraHtmlSanitizer';

// Owner 2026-12-04: no Guided button. The greeting offers one tap ("What can I ask?") and
// Tara's own suggestions show right under her latest answer.
const TARA_INTRO_MESSAGE = "Hi, I'm <b>Tara</b>. Ask me anything.";

const CHATBOT_DERIVED_STAT_KEYS = [
  'Trade Dir', 'Num Winners', 'Num Losers', 'Percent Profitable',
  'Avg Profit - All', 'Avg Profit', 'Avg Loss', 'Median Profit',
  'Annualized Return', 'Cumulative Return', 'Std Dev', 'Sharpe Ratio',
  'Sharpe Ratio2', 'Trend Long', 'Trend Short', 'Trend Long1', 'Trend Short1',
  'Trend Score Available', 'next_earnings_est', 'days_to_earnings',
];

//--------------------------------------------------------------------------------------------------------
// The bot reply is server/model-generated HTML rendered via dangerouslySetInnerHTML.
// sanitizeBotHtml (taraHtmlSanitizer.js) is the allowlist that makes that safe; it keeps the
// formatting vocabulary, the tara-analysis div/class structure and Tara's answer tables.

// A Tara view action that redraws the bar chart (the first phone page). A market, list,
// tooltip or panel-only action does not, so it must not pull the phone carousel there.
const TARA_BAR_CHART_FIELDS = ['symbol', 'entry_date', 'days_out', 'years', 'pe_cycle', 'show_mfe', 'show_mae'];
export const taraActionsRedrawBarChart = (actions) => Array.isArray(actions) && actions.some(action => (
  action && action.spec && typeof action.spec === 'object'
  && TARA_BAR_CHART_FIELDS.some(field => Object.prototype.hasOwnProperty.call(action.spec, field))
));

// What Tara says after the viewer confirms her action. The phone has one chart above the
// chat and the table under it, so its words differ; desktop text is unchanged.
// A phone held sideways shows the chat in a side panel: the chart is beside it and the
// table is a page of its own, so "above" and "under" would be wrong there.
export const taraActionConfirmation = (state, compact, sidePanel = false) => {
  const requested = state?.requested_spec || {};
  const symbol = state?.target?.symbol;
  if (compact && sidePanel) {
    if (state?.requires_chart_data) return symbol ? `<b>${symbol}</b> is on the chart.` : 'It is on the chart.';
    if (requested.published_list) return 'List selected in the table.';
    if (requested.market) return 'Market switched in the table.';
    return 'The chart is updated.';
  }
  if (!compact) {
    return state?.requires_chart_data
      ? `${symbol ? `<b>${symbol}</b> ` : ''}pattern and seasonal graph loaded in the Wave Viewer.`
      : (requested.published_list ? 'Securities list selected in the dropdown.'
        : (requested.market ? 'Market selection updated.' : 'View settings updated.'));
  }
  if (state?.requires_chart_data) {
    return symbol ? `<b>${symbol}</b> is on the chart above.` : 'It is on the chart above.';
  }
  if (requested.published_list) return 'List selected. The table is under this chat.';
  if (requested.market) return 'Market switched. The table is under this chat.';
  return 'The chart above is updated.';
};

// Phone sheet: where to scroll the chat so a new answer starts at the top of the sheet
// (a few pixels of the line above stay in view). The browser clamps the value, so a short
// answer that already fits simply rests at the bottom.
export const taraAnswerScrollTop = (scrollTop, boxTop, answerTop) => (
  Math.max(0, Math.round((Number(scrollTop) || 0) + (Number(answerTop) || 0) - (Number(boxTop) || 0) - 6))
);

const taraFailureDetail = (reason, compact) => {
  if (reason === 'rate_limited') return 'the chart service is temporarily rate-limited';
  if (reason === 'not_enough_data') return 'there is not enough history for that setup';
  if (reason === 'empty_or_malformed_chart_data') return 'the server returned no usable chart data';
  if (reason === 'server_normalized_or_unverified_request') {
    return 'the server adjusted the requested date or lookback';
  }
  if (reason === 'view_superseded') return 'the view changed before the request finished';
  if (reason === 'chart_load_timeout') return 'the chart request timed out';
  if (reason === 'network_error') return 'the chart service could not be reached';
  if (String(reason || '').startsWith('trend_')) {
    return compact ? 'the trend chart could not be verified' : 'the lower seasonal graph could not be verified';
  }
  if (String(reason || '').startsWith('http_')) return 'the chart service returned an error';
  return 'the chart request did not complete';
};

//--------------------------------------------------------------------------------------------------------
function Chatbot(props) {
  const { token } = useContext(UserContext);
  const tc = themeColors(props.UITheme);
  const asURL = appserverURL();
  const baseURL = `${asURL}/chatbot/chat`;

  // Phone: the conversation that was on screen before a rotation reloaded the page
  // (taraRotationHandoff.js). Handed out once, to the first phone Chatbot that mounts.
  const restoredChatRef = useRef(undefined);
  if (restoredChatRef.current === undefined) {
    restoredChatRef.current = props.compact ? consumeRestoredTaraChat() : null;
  }
  const restoredChat = restoredChatRef.current;
  const [messages, setMessages] = useState(() => (restoredChat ? restoredChat.messages : []));     // { role, text } for display
  const [history, setHistory] = useState(() => (restoredChat ? restoredChat.history : []));        // { role, content } for API context
  const [userInput, setUserInput] = useState('');
  const [guidedQuestions, setGuidedQuestions] = useState(() => (
    restoredChat && restoredChat.guided.length ? restoredChat.guided : taraIntroQuestions()));
  const [isLoading, setIsLoading] = useState(false);
  const [pendingViewTransaction, setPendingViewTransaction] = useState(null);
  const [previousChat, setPreviousChat] = useState(null);
  const [showPreviousChat, setShowPreviousChat] = useState(false);
  const [showTrendPopup, setShowTrendPopup] = useState(false);
  const [showSharpePopup, setShowSharpePopup] = useState(false);
  const [showSeasonalPopup, setShowSeasonalPopup] = useState(false);
  const [showTrendChartPopup, setShowTrendChartPopup] = useState(false);
  const [showBarChartPopup, setShowBarChartPopup] = useState(false);
  const [showProjectionPopup, setShowProjectionPopup] = useState(false);
  const [showPECyclePopup, setShowPECyclePopup] = useState(false);
  const [showMFEMAEPopup, setShowMFEMAEPopup] = useState(false);
  const [showTWRPopup, setShowTWRPopup] = useState(false);
  const [showWatchlistPopup, setShowWatchlistPopup] = useState(false);
  const [showOppTablePopup, setShowOppTablePopup] = useState(false);
  const [showGettingStartedPopup, setShowGettingStartedPopup] = useState(false);
  const [showDaysOutPopup, setShowDaysOutPopup] = useState(false);
  const [showTimingGuide, setShowTimingGuide] = useState(false);
  const [showYearsRangePopup, setShowYearsRangePopup] = useState(false);
  const [showFilteringPopup, setShowFilteringPopup] = useState(false);
  const [showAIScoresPopup, setShowAIScoresPopup] = useState(false);
  const chatboxRef = useRef(null);
  const actionAuditAfterRenderRef = useRef(null);
  const activeChatRequestRef = useRef(null);
  const conversationGenerationRef = useRef(0);
  const lastPatternKeyRef = useRef('');
  const lastPatternContextRef = useRef(null);
  const taraDrivenPatternKeyRef = useRef('');
  const lastReportExplainRequestRef = useRef('');
  // The exact setups of the last list Tara showed (server field `listed_rows`). Sent back
  // with the next message so "add the second one to my Swing list" names an exact
  // pattern; the server validates them again and shows the pattern on the Add card.
  const listedRowsRef = useRef([]);
  const activeReportIdRef = useRef('');
  const activeReportTitleRef = useRef('');
  const messagesRef = useRef(messages);
  const historyRef = useRef(history);
  messagesRef.current = messages;
  historyRef.current = history;
  const guidedQuestionsRef = useRef(guidedQuestions);
  guidedQuestionsRef.current = guidedQuestions;
  const isLoadingRef = useRef(isLoading);
  isLoadingRef.current = isLoading;
  // After a rotation reload the pattern comes back from the URL in steps (market, then
  // symbol and dates). None of those steps is the user picking another chart, so for a
  // short while they must not start a clean chat over the restored one.
  const restoreGuardRef = useRef(restoredChat ? { key: restoredChat.patternKey, until: Date.now() + 20000 } : null);

  // Phone: let App read this conversation at the moment a rotation reloads the page.
  // A question still waiting for its answer is left out: the request dies with the page.
  useEffect(() => {
    if (!props.compact) return undefined;
    return registerTaraChatReader(() => {
      const shown = messagesRef.current || [];
      const last = shown[shown.length - 1];
      // An Add card (its signed token) is never written to storage: the card is dropped.
      const kept = (isLoadingRef.current && last && last.role === 'user' ? shown.slice(0, -1) : shown)
        .map(({ confirm, ...message }) => message);
      return {
        messages: kept,
        history: historyRef.current || [],
        guided: isLoadingRef.current ? [] : (guidedQuestionsRef.current || []),
        patternKey: lastPatternKeyRef.current || '',
      };
    });
  }, [props.compact]);

  const patternMarketIdRaw = getSelectedIDFromSecuritiesList2(
    props.securityTypeList || [],
    props.selectedSecurity || '',
  );
  const currentPatternContext = normalizeTaraPatternContext({
    market: (
      patternMarketIdRaw !== undefined
      && patternMarketIdRaw !== null
      && String(patternMarketIdRaw) !== '-1'
    ) ? String(patternMarketIdRaw) : '',
    symbol: props.symbol,
    entry_date: props.startDate,
    days_out: props.daysOut,
    years: props.seasonalYears,
    pe_cycle: props.PEselected,
    cut_off_year: props.trimYear,
  });

  // In named-period mode (Santa Claus Rally) the view is keyed like Tara's named_period
  // action (taraViewKey's named form), so a rally Tara loads is recognised as Tara's own
  // change and her answer is kept (2026-12-11: it reset the chat and dropped the answer).
  const namedPeriodId = props.namedPeriod && props.namedPeriod.id ? String(props.namedPeriod.id) : '';
  const currentPatternKey = namedPeriodId && currentPatternContext
    ? taraViewKey(namedViewSnapshot({
      id: namedPeriodId,
      market: currentPatternContext.market,
      symbol: props.symbol,
      seasonalYears: props.seasonalYears,
      PEselected: props.PEselected,
      leadIn: props.namedPeriod.leadIn,
      leadMonth: props.namedPeriod.leadMonth,
    }))
    : taraPatternContextKey(currentPatternContext);

  // Intro greeting on first open (not over a conversation restored after a rotation).
  useEffect(() => {
    if (restoredChat) return;
    setMessages([{ role: 'bot', text: TARA_INTRO_MESSAGE }]);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // A Tara conversation belongs to one analysis-defining chart. A manual
  // symbol/date/days/years/cycle change starts a clean, beginner-friendly chat,
  // while a chart change requested by Tara keeps the conversation that explains it.
  useEffect(() => {
    if (!currentPatternKey || !currentPatternContext) return;
    const restoreGuard = restoreGuardRef.current;
    if (restoreGuard) {
      if (Date.now() <= restoreGuard.until) {
        lastPatternKeyRef.current = currentPatternKey;
        lastPatternContextRef.current = currentPatternContext;
        if (currentPatternKey === restoreGuard.key) restoreGuardRef.current = null;
        return;
      }
      restoreGuardRef.current = null;
    }
    const previousKey = lastPatternKeyRef.current;
    if (!previousKey) {
      lastPatternKeyRef.current = currentPatternKey;
      lastPatternContextRef.current = currentPatternContext;
      return;
    }
    if (previousKey === currentPatternKey) {
      lastPatternContextRef.current = currentPatternContext;
      return;
    }

    const chatDroveChange = taraPatternChangeWasChatDriven({
      currentKey: currentPatternKey,
      pendingTargetKey: taraDrivenPatternKeyRef.current,
      actionState: props.taraActionState,
    });
    lastPatternKeyRef.current = currentPatternKey;
    const previousContext = lastPatternContextRef.current;
    lastPatternContextRef.current = currentPatternContext;

    if (chatDroveChange) {
      if (taraDrivenPatternKeyRef.current === currentPatternKey) {
        taraDrivenPatternKeyRef.current = '';
      }
      return;
    }

    if (taraConversationHasUserWork(messagesRef.current, historyRef.current)) {
      setPreviousChat({
        label: activeReportIdRef.current
          ? (activeReportTitleRef.current || 'Previous report')
          : (formatTaraPatternLabel(previousContext, true) || 'Previous chart'),
        messages: [...messagesRef.current],
      });
    }
    setShowPreviousChat(false);
    if (activeChatRequestRef.current) {
      activeChatRequestRef.current.abort();
      activeChatRequestRef.current = null;
    }
    conversationGenerationRef.current += 1;
    listedRowsRef.current = [];
    const namedPreset = namedPeriodId ? NAMED_PERIOD_PRESETS.find(preset => preset.id === namedPeriodId) : null;
    setMessages([{ role: 'bot', text: namedPreset
      ? `<b>New chart loaded:</b> ${namedPreset.label} · ${String(props.symbol || '').toUpperCase()} · ${props.seasonalYears} years.<br>Ask Tara about this chart.`
      : taraPatternResetMessage(currentPatternContext) }]);
    setGuidedQuestions(taraIntroQuestions());
    setHistory([]);
    activeReportIdRef.current = '';
    activeReportTitleRef.current = '';
    if (props.SetActiveAnalysisReport) props.SetActiveAnalysisReport(null);
    if (props.SetTaraReportExplainRequest) props.SetTaraReportExplainRequest(null);
    setUserInput('');
    setIsLoading(false);
  }, [currentPatternKey, props.taraActionState]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => () => {
    if (activeChatRequestRef.current) activeChatRequestRef.current.abort();
  }, []);

  // A cycle button ("Only midterm years") switches the chart; once the new chart's data is
  // ready, Tara answers for it (owner 2026-12-03: the switch alone left Tara silent).
  const pendingCycleAskRef = useRef(null);
  useEffect(() => {
    const pending = pendingCycleAskRef.current;
    if (!pending) return;
    if (Date.now() - pending.at > 60000) { pendingCycleAskRef.current = null; return; }
    if ((props.PEselected || 'cons') !== pending.cycle
      || String(props.symbol || '').toUpperCase() !== pending.symbol) return;
    if (!buildWaveViewerContext().view_ready || isLoading) return;
    pendingCycleAskRef.current = null;
    handleSend(`Analyze ${pending.symbol}'s current seasonal pattern`, { guided: true });
  }); // eslint-disable-line react-hooks/exhaustive-deps

  // Consume a pending tip (daily onboarding card / legacy tip) WHENEVER one is set - keyed on
  // the prop, not a one-shot []-deps mount effect, so a tip set while the chat is already open
  // is appended and cleared. (A mount-only effect stranded it -> the launcher icon blinks forever.)
  useEffect(() => {
    if (props.chatbotPendingTip) {
      setMessages(prev => [...prev, { role: 'bot', text: props.chatbotPendingTip }]);
      if (props.SetChatbotPendingTip) props.SetChatbotPendingTip(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.chatbotPendingTip]);

  // Home-page "ask Tara" prefill: when App passes props.chatbotPrefill (from the ?ask=
  // deep link), echo it into the input and auto-send it ONCE so the user bubble appears
  // under the greeting. Gated on token so the POST in handleSend has its auth; fired once
  // via prefillFiredRef, then cleared in App so it can't re-fire.
  const prefillFiredRef = useRef(false);
  useEffect(() => {
    if (prefillFiredRef.current) return;
    const q = props.chatbotPrefill;
    if (q && typeof q === 'string' && q.trim() && token && token.length > 0) {
      prefillFiredRef.current = true;
      setUserInput(q);              // visible echo in the input
      handleSend(q, { fromHome: true });
      if (props.SetChatbotPrefill) props.SetChatbotPrefill(null); // clear so it can't re-fire
    }
  }, [props.chatbotPrefill, token]);  // eslint-disable-line react-hooks/exhaustive-deps

  // Auto-scroll when new messages arrive. Desktop: to the bottom, as always. Phone sheet:
  // a new answer is brought to its START (taraAnswerScrollTop), because the sheet is
  // short and jumping to the end skipped the first cards of a list.
  useEffect(() => {
    const box = chatboxRef.current;
    if (!box) return;
    const last = messages[messages.length - 1];
    if (props.compact && !isLoading && last && last.role === 'bot') {
      const answers = box.querySelectorAll('.tara-chat-message-bot');
      const answer = answers[answers.length - 1];
      if (answer) {
        box.scrollTop = taraAnswerScrollTop(
          box.scrollTop, box.getBoundingClientRect().top, answer.getBoundingClientRect().top);
        return;
      }
    }
    box.scrollTop = box.scrollHeight;
  }, [messages, isLoading]);  // eslint-disable-line react-hooks/exhaustive-deps

  //--------------------------------------------------------------------------------------------------------
  const displayMessage = (role, text, parts, note, extra) => {
    const msg = { role, text };
    if (parts && validateTaraParts(parts)) { msg.parts = parts; if (note) msg.note = note; }
    if (extra && extra.showTableLink) msg.showTableLink = true;
    if (extra && extra.confirm) msg.confirm = extra.confirm;
    setMessages((prev) => [...prev, msg]);
  };

  // Tara's "Add to <list>" card. The pattern is saved only here, by the user's own click
  // on Add: the signed confirm goes to the server, which verifies it (this user, this
  // exact pattern, this list, not expired) and saves through the app's own route.
  const updatePortfolioConfirm = (confirmToken, change) => {
    setMessages((prev) => prev.map((message) => (
      message.confirm && message.confirm.token === confirmToken
        ? { ...message, confirm: { ...message.confirm, ...change } }
        : message)));
  };
  const handlePortfolioAdd = (confirmToken) => {
    if (!confirmToken || !token) return;
    updatePortfolioConfirm(confirmToken, { status: 'saving', result: '' });
    fetch(`${asURL}/chatbot/portfolio_add`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token, confirm: confirmToken }),
    })
      .then((response) => response.json().catch(() => null))
      .then((data) => {
        const outcome = taraPortfolioAddOutcome(data);
        updatePortfolioConfirm(confirmToken, { status: outcome.status, result: outcome.result });
        if (outcome.saved) {
          // Same follow-up as the + icon: the saved count moves (the Remind me pill and
          // the limit check read it) and the Portfolio Manager reloads its list.
          if (typeof props.SetNumReportsCreated === 'function' && Number.isInteger(props.numReportsCreated)
              && props.numReportsCreated >= 0) {
            props.SetNumReportsCreated(props.numReportsCreated + 1);
          }
          if (typeof props.SetReportsList === 'function') props.SetReportsList([]);
        }
      })
      // No answer reached the browser: the server may have saved. Say so, and leave the
      // card open (a second tap is safe: the server answers "already in the list" or
      // "already used", it never writes a second copy).
      .catch(() => updatePortfolioConfirm(confirmToken, { status: 'ready', result: TARA_SAVE_UNCONFIRMED }));
  };
  const handlePortfolioCancel = (confirmToken) => {
    updatePortfolioConfirm(confirmToken, { status: 'cancelled', result: TARA_SAVE_CANCELLED });
    // Spend the signed confirm on the server too, so a cancelled card cannot be used
    // afterwards. Best effort: an unreachable server leaves it to expire (15 minutes).
    if (!confirmToken || !token) return;
    fetch(`${asURL}/chatbot/portfolio_add`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token, confirm: confirmToken, cancel: true }),
      keepalive: true,
    }).catch(() => {});
  };

  const postActionResult = (pending, actionState, status, reason, displayedResponse) => {
    const payload = {
      token,
      turn_id: pending.turnId,
      actions: pending.actionProofs,
      status,
      reason: reason || '',
      observed_view: actionState?.observed_view || null,
      data_points: actionState?.data_points || 0,
      displayed_response: displayedResponse || '',
    };
    const send = (attempt) => {
      fetch(`${asURL}/chatbot/action_result`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        keepalive: true,
      }).then(response => {
        if (response.ok) return;
        const err = new Error(`HTTP ${response.status}`);
        err.retryable = response.status === 429 || response.status >= 500;
        throw err;
      }).catch(err => {
        if (attempt < 2 && err?.retryable !== false) {
          setTimeout(() => send(attempt + 1), 750 * (attempt + 1));
          return;
        }
        // The chart result remains authoritative even if audit transport fails.
        console.warn('Tara action audit failed:', err?.message || err);
      });
    };
    send(0);
  };

  // Post only after React has committed the sanitized reply into Tara's
  // message list. Keeping Chatbot mounted while hidden guarantees this effect
  // also runs when the user closes the panel mid-load.
  useEffect(() => {
    const queued = actionAuditAfterRenderRef.current;
    if (!queued) return;
    actionAuditAfterRenderRef.current = null;
    postActionResult(
      queued.pending,
      queued.actionState,
      queued.status,
      queued.reason,
      queued.displayedResponse,
    );
  }, [messages]); // eslint-disable-line react-hooks/exhaustive-deps

  // The model's prose is held back while a view action is pending. Only this
  // client-side terminal state may append a completion statement.
  useEffect(() => {
    if (!pendingViewTransaction || !props.taraActionState) return;
    const state = props.taraActionState;
    const sameActions = (
      Array.isArray(state.action_ids)
      && state.action_ids.join('|') === pendingViewTransaction.actionIds.join('|')
    );
    if (!sameActions || !['succeeded', 'failed'].includes(state.status)) return;

    // The user may have manually loaded another chart while a Tara-driven
    // chart transaction was still finishing. Audit that terminal result, but
    // never let its old prose reappear in the new chart's clean conversation.
    if (pendingViewTransaction.sessionGeneration !== conversationGenerationRef.current) {
      postActionResult(
        pendingViewTransaction,
        state,
        state.status,
        state.reason || 'view_superseded',
        '',
      );
      setPendingViewTransaction(null);
      return;
    }

    let finalReply;
    let finalParts = null;
    let finalNote = '';
    let showTableLink = false;
    let auditStatus;
    if (state.status === 'succeeded') {
      const requested = state.requested_spec || {};
      const symbol = state.target?.symbol;
      const confirmation = taraActionConfirmation(state, props.compact === true, props.sidePanel === true);
      // Phone: a market or list change shows in the table, which Tara's sheet covers.
      showTableLink = props.compact === true && !state.requires_chart_data
        && Boolean(requested.published_list || requested.market)
        && typeof props.SetTaraSheetOpen === 'function';
      finalReply = `${pendingViewTransaction.reply || ''}${pendingViewTransaction.reply ? '<br><br>' : ''}${confirmation}`;
      finalParts = pendingViewTransaction.replyParts || null;
      finalNote = confirmation;
      auditStatus = 'succeeded';
      // Server suggestions keep "Study SYMBOL" first (owner 2026-12-03). With none
      // (format-A answers carry their own buttons), nothing is shown under the answer.
      const loadedGuided = pendingViewTransaction.guidedQuestions || [];
      setGuidedQuestions(loadedGuided.length
        ? withStudyCard(loadedGuided, symbol || currentPatternContext?.symbol)
        : []);
    } else {
      const symbol = state.target?.symbol;
      const detail = taraFailureDetail(state.reason, props.compact === true);
      finalReply = taraTrendFailureHasPrimaryData(state)
        ? (
          `The pattern data for${symbol ? ` <b>${symbol}</b>` : ' that view'} arrived, `
          + `but ${detail}. I have not marked the full view as loaded; please try again.`
        )
        : (
          `I couldn't load${symbol ? ` <b>${symbol}</b>` : ' that view'} because ${detail}. `
          + 'I have not marked it as loaded; please try again.'
        );
      auditStatus = 'failed';
      setGuidedQuestions(taraRetryQuestions(
        symbol,
        pendingViewTransaction.userPrompt,
      ));
    }

    const plainReply = botHtmlToPlainText(finalReply);
    actionAuditAfterRenderRef.current = {
      pending: pendingViewTransaction,
      actionState: state,
      status: auditStatus,
      reason: state.reason || '',
      displayedResponse: plainReply,
    };
    displayMessage('bot', finalReply, finalParts, finalNote, { showTableLink });
    setHistory([
      ...pendingViewTransaction.updatedHistory,
      { role: 'assistant', content: plainReply },
    ]);
    setPendingViewTransaction(null);
    setIsLoading(false);
  }, [pendingViewTransaction, props.taraActionState]); // eslint-disable-line react-hooks/exhaustive-deps

  //--------------------------------------------------------------------------------------------------------
  // Build wave viewer context from props
  const buildWaveViewerContext = () => {
    const isArbitraryWindow = props.rowIndexClicked === -1;
    const direction = isArbitraryWindow
      ? deriveDirectionFromBars(props.seasonalBarChartData, props.barChartLongOrShort)
      : (props.barChartLongOrShort || 'long');
    const marketIdRaw = getSelectedIDFromSecuritiesList2(
      props.securityTypeList || [],
      props.selectedSecurity || ''
    );
    const currentView = {
      market: (
        marketIdRaw !== undefined
        && marketIdRaw !== null
        && String(marketIdRaw) !== '-1'
      ) ? String(marketIdRaw) : '',
      symbol: String(props.symbol || '').toUpperCase(),
      entry_date: props.startDate || '',
      days_out: parseInt(props.daysOut, 10),
      years: parseInt(props.seasonalYears, 10),
      pe_cycle: props.PEselected || 'cons',
      cut_off_year: Number(props.trimYear || 0),
    };
    const viewReady = (
      props.viewerDataState
      && props.viewerDataState.status === 'succeeded'
      && props.viewerDataState.request_key === taraViewKey(currentView)
    );
    const ctx = {
      market: currentView.market,
      symbol: props.symbol || '',
      start_date: props.startDate || '',
      entry_date: props.startDate || '',
      days_out: props.daysOut || '',
      years: props.seasonalYears || '',
      pe_cycle: props.PEselected || 'cons',
      direction,
      selection_origin: isArbitraryWindow ? 'user_defined' : 'scanner',
      mfe_enabled: props.showMFE === true,
      mae_enabled: props.showMAE === true,
      view_ready: viewReady,
      view_request_key: viewReady ? props.viewerDataState.request_key : '',
    };
    // Include last known price for the security
    if (viewReady && props.company) ctx.company = props.company;
    if (
      viewReady
      && Array.isArray(props.lastPrice)
      && props.lastPriceIdentity === `${currentView.market}|${currentView.symbol}`
      && props.lastPrice[0]
      && props.lastPrice[1]
    ) {
      ctx.last_price = props.lastPrice[1];
      ctx.last_price_date = props.lastPrice[0];
    }
    // Include stats if available (tradeDetailData is an object with keys like
    // 'Percent Profitable', 'Avg Profit', 'Sharpe Ratio', etc.)
    if (viewReady && props.tradeDetailData && Object.keys(props.tradeDetailData).length > 0) {
      const selectedStats = {};
      CHATBOT_DERIVED_STAT_KEYS.forEach(key => {
        const value = props.tradeDetailData[key];
        if (value !== undefined && value !== null && value !== '') {
          selectedStats[key] = value;
        }
      });
      if (Object.keys(selectedStats).length > 0) ctx.stats = selectedStats;
    }
    // Include year-by-year bar chart data so the bot can discuss specific years
    if (viewReady && Array.isArray(props.seasonalBarChartData) && props.seasonalBarChartData.length > 0) {
      ctx.yearly_results = props.seasonalBarChartData.map(r => {
        const plist = String(r['pct'] || '').split(',');
        return {
          year: r['year'],
          // ChartData4 bars are underlying price moves. They are deliberately NOT
          // direction-adjusted trade P&L: a negative/red year wins for a short setup.
          underlying_return_pct: parseOptionalNumber(plist[0]),
          // Preserve a real zero but keep missing/invalid path data as null. Turning
          // missing excursions into 0% would falsely claim that a trade had no heat.
          upside_excursion_pct: parseOptionalNumber(plist[1]),
          downside_excursion_pct: parseOptionalNumber(plist[2]),
        };
      });
    }
    return ctx;
  };

  //--------------------------------------------------------------------------------------------------------
  // Build a trimmed snapshot of the rows the user actually sees (max 50, key fields only).
  // TableBox publishes its filtered/sorted order; before that first snapshot, fall back to
  // the raw normal/active list so a command sent immediately after load still has context.
  const buildOppTableContext = () => {
    const fallbackRows = props.showActiveOpps ? props.activeOpportunities : props.opportunities;
    return buildOpportunityTableContext(props.visibleOpportunities, fallbackRows);
  };

  //--------------------------------------------------------------------------------------------------------
  const handleSend = (textArg, opts = {}) => {
    // textArg lets a caller (e.g. the home-page prefill) pass the message explicitly;
    // normal typing calls handleSend() with no args and uses the userInput state.
    const text = (typeof textArg === 'string' ? textArg : userInput);
    if (!text.trim() || (isLoading && !opts.replaceConversation)) return;

    setUserInput('');

    // Clear command
    if (text.trim().toLowerCase() === 'clear') {
      if (activeChatRequestRef.current) activeChatRequestRef.current.abort();
      activeChatRequestRef.current = null;
      conversationGenerationRef.current += 1;
      listedRowsRef.current = [];
      setMessages([{ role: 'bot', text: TARA_INTRO_MESSAGE }]);
      setGuidedQuestions(taraIntroQuestions());
      setHistory([]);
      setPreviousChat(null);
      setShowPreviousChat(false);
      activeReportIdRef.current = '';
      activeReportTitleRef.current = '';
      if (props.SetActiveAnalysisReport) props.SetActiveAnalysisReport(null);
      if (props.SetTaraReportExplainRequest) props.SetTaraReportExplainRequest(null);
      setIsLoading(false);
      return;
    }

    // Hide stale paths while Tara is answering. For chart actions, the new
    // suggestions are revealed only after the viewer confirms success.
    setGuidedQuestions([]);

    const requestGeneration = conversationGenerationRef.current;
    const requestController = new AbortController();
    activeChatRequestRef.current = requestController;
    const finishRequest = () => {
      if (activeChatRequestRef.current === requestController) {
        activeChatRequestRef.current = null;
      }
    };

    displayMessage('user', text);

    // Cold-start gate REMOVED 2026-06-21: it predated Tara's tool loop and was
    // intercepting market-wide / scan / pick questions ("what's the best tech
    // setup today?") with a client-side "Click an opportunity in the table"
    // block before they ever reached the server. The server now answers those
    // cold (find_best_opportunities + a blank-message guard), so every non-empty
    // message goes straight through - the server decides whether to load, list,
    // or answer, and it never tells the user to click a row. (opts.fromHome kept
    // for the home-page prefill path.)

    // Add user message to history
    const baseHistory = Array.isArray(opts.historyOverride) ? opts.historyOverride : history;
    const updatedHistory = [...baseHistory, { role: 'user', content: text }];

    // Which market/group the opportunity table is CURRENTLY showing. Tara needs this to know
    // whether the table already matches the group the user is asking about ("which tech
    // stocks ..."): if it does, she answers FROM the passed rows (an exact match to what's on
    // screen); if not, she fires update_view(market) to switch the table to that group. Without
    // it she ran an independent, divergent scan whose names didn't match the visible table.
    const oppMarketName = props.selectedSecurity || '';
    const oppMarketIdRaw = getSelectedIDFromSecuritiesList2(props.securityTypeList || [], oppMarketName);
    const oppMarketId = (
      oppMarketIdRaw !== undefined
      && oppMarketIdRaw !== null
      && String(oppMarketIdRaw) !== '-1'
    ) ? String(oppMarketIdRaw) : '';

    const postData = {
      message: text,
      history: updatedHistory.slice(-20), // send last 20 turns max
      wave_viewer: buildWaveViewerContext(),
      screen_context: { ...buildChatbotScreenContext(props), device: props.compact ? 'phone' : 'desktop' },
      opportunities: buildOppTableContext(),
      opp_table_length: props.oppTableLength,
      opp_table_market: oppMarketId,
      opp_table_market_name: oppMarketName,
      opp_table_years: props.oppTableYears,
      opp_table_pe_cycle: props.PEselected || 'cons',
      analysis_report: opts.analysisReport || props.activeAnalysisReport || null,
      token: token,
      // Phone sheet only: the server shapes and words the answer for a phone. Desktop
      // sends no surface, so its request and its answers are unchanged.
      ...(props.compact ? { surface: 'phone' } : {}),
      // A tapped list row or "Load #1" card: the exact setup goes back as data. The
      // server validates it and answers with the normal signed chart action.
      ...(opts.rowLoad ? { row_load: opts.rowLoad } : {}),
      // Tara and the user's portfolios: the list the + icon would save to, and the rows
      // of the last list Tara showed ("add the second one"). Both are only hints: the
      // server reads the lists itself and saves nothing without a tap on its Add card.
      ...(typeof props.selectedPortfolio === 'string' && props.selectedPortfolio
        ? { current_portfolio: props.selectedPortfolio.slice(0, 120) } : {}),
      ...(listedRowsRef.current.some(Boolean) ? { listed_rows: listedRowsRef.current } : {}),
    };

    setIsLoading(true);

    fetch(baseURL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(postData),
      signal: requestController.signal,
    })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP error! Status: ${response.status}`);
        return response.json();
      })
      .then(async (data) => {
        if (requestGeneration !== conversationGenerationRef.current) return;
        const reply = data.reply || '';
        const nextGuidedQuestions = normalizeTaraGuidedQuestions(data.suggestions);
        // The Add card comes from this structured field only, never from reply markup.
        const portfolioConfirm = normalizeTaraPortfolioConfirm(data.portfolio_confirm);
        // A new list replaces the remembered one, an Add card keeps it, and any other
        // answer clears it.
        listedRowsRef.current = nextTaraListedRows(
          listedRowsRef.current, normalizeTaraListedRows(data.listed_rows), !!portfolioConfirm);
        if (containsInternalToolMarkup(reply)) {
          const safeReply = (
            "I couldn't produce a valid chart action, so I haven't changed the chart. "
            + 'Please try that request again.'
          );
          displayMessage('bot', safeReply);
          setGuidedQuestions(taraRetryQuestions('', text));
          setHistory([...updatedHistory, { role: 'assistant', content: safeReply }]);
          setIsLoading(false);
          finishRequest();
          return;
        }
        // Tara -> Ask a Question: a what-if study opens the Study screen with the text.
        const studyText = data.open_study && typeof data.open_study.text === 'string' ? data.open_study.text : '';
        if (studyText && typeof props.OpenStudyQuestion === 'function') props.OpenStudyQuestion(studyText);
        // Tara -> Timing Check: a now-or-wait answer opens the Timing Check screen with the
        // same result (no second request, so no second free check is spent).
        const timingBody = data.open_timing && data.open_timing.body && Array.isArray(data.open_timing.body.weeks)
          ? data.open_timing.body : null;
        if (timingBody && typeof props.OpenTimingCheck === 'function') props.OpenTimingCheck(timingBody);
        // Phone only: "show the bar chart" / "show cumulative return" name a chart page
        // that has no desktop panel. Tara's answer carries the page; swipe to it.
        const phonePage = props.compact && typeof data.phone_page === 'string'
          && MOBILE_SLIDES_WITH_AI.includes(data.phone_page) ? data.phone_page : '';
        if (phonePage && typeof props.chartTo === 'function') props.chartTo(phonePage);
        // Guides never open by themselves (owner 2026-12-05, desktop and phone): a guide
        // covered the answer the user had just asked for. Tara ends the answer with a
        // gold "Open the ... guide" link instead (runViewerAction opens it on a click).
        const viewActions = Array.isArray(data.actions)
          ? data.actions.filter(action => action && action.type === 'set_view')
          : [];
        if (viewActions.length > 0) {
          if (typeof props.BeginTaraViewAction !== 'function') {
            const safeReply = "I couldn't connect that request to the chart, so nothing was marked as loaded.";
            displayMessage('bot', safeReply);
            setGuidedQuestions(taraRetryQuestions('', text));
            setHistory([...updatedHistory, { role: 'assistant', content: safeReply }]);
            setIsLoading(false);
            finishRequest();
            return;
          }
          const accepted = await props.BeginTaraViewAction(viewActions, data.turn_id || '');
          // Phone: the chart sits above the chat and shows one page at a time. Anything
          // that redraws the bar chart (a pattern, days, years, cycle, MFE/MAE) brings the
          // bar chart into view, unless Tara asked for a specific panel (MobileLayoutP
          // handles that request). A market, list or tooltip action changes no chart, so
          // the user's current page stays put.
          if (props.compact && accepted?.ok && typeof props.chartTo === 'function'
              && taraActionsRedrawBarChart(viewActions)
              && !viewActions.some(action => action.spec && action.spec.bottom_slide)) {
            props.chartTo('bar_chart');
          }
          if (!accepted || !accepted.ok) {
            const safeReply = "I couldn't validate that chart request, so I haven't changed the chart.";
            if (accepted?.audit) {
              actionAuditAfterRenderRef.current = {
                pending: {
                  turnId: accepted.audit.turn_id,
                  actionProofs: accepted.audit.action_proofs,
                },
                actionState: null,
                status: 'failed',
                reason: accepted.reason || 'client_validation_failed',
                displayedResponse: botHtmlToPlainText(safeReply),
              };
            }
            displayMessage('bot', safeReply);
            setGuidedQuestions(taraRetryQuestions('', text));
            setHistory([...updatedHistory, { role: 'assistant', content: safeReply }]);
            setIsLoading(false);
            finishRequest();
            return;
          }
          taraDrivenPatternKeyRef.current = (
            accepted.transaction.request_key !== currentPatternKey
              ? accepted.transaction.request_key
              : ''
          );
          setPendingViewTransaction({
            turnId: data.turn_id || '',
            actionIds: accepted.transaction.action_ids,
            actionProofs: accepted.transaction.action_proofs,
            reply,
            replyParts: data.reply_parts || null,
            guidedQuestions: nextGuidedQuestions,
            userPrompt: text,
            updatedHistory,
            sessionGeneration: requestGeneration,
          });
          finishRequest();
          // Keep the loading indicator active. The terminal ChartData4 result
          // effect displays either the model prose + deterministic success, or
          // a deterministic failure with no success language.
          return;
        }

        displayMessage('bot', reply, data.reply_parts, undefined,
          portfolioConfirm ? { confirm: portfolioConfirm } : undefined);
        // A list or pick answer sends the complete set of cards for it (load the first
        // row, compare the top): the "Study <loaded symbol>" card would point at the
        // chart behind the answer, so it is not put in front of them.
        setGuidedQuestions(data.suggestions_exact === true
          ? nextGuidedQuestions
          : (nextGuidedQuestions.length
            ? withStudyCard(nextGuidedQuestions, currentPatternContext?.symbol)
            : []));
        // Keep history in plain text (strip HTML tags for history context)
        const plainReply = botHtmlToPlainText(reply);
        setHistory([...updatedHistory, { role: 'assistant', content: plainReply }]);
        setIsLoading(false);
        finishRequest();
      })
      .catch((err) => {
        finishRequest();
        if (
          err?.name === 'AbortError'
          || requestGeneration !== conversationGenerationRef.current
        ) return;
        displayMessage('bot', `Error: ${err.message}`);
        setGuidedQuestions(taraRetryQuestions('', text));
        setHistory(updatedHistory);
        setIsLoading(false);
      });
  };

  // A report explanation is an atomic command: the unique request, immutable
  // snapshot, and prompt are consumed together. This is separate from the
  // lifetime one-shot home-page prefill path.
  useEffect(() => {
    const request = props.taraReportExplainRequest;
    if (!request || !request.request_id || !request.snapshot || !token) return;
    if (lastReportExplainRequestRef.current === request.request_id) return;
    lastReportExplainRequestRef.current = request.request_id;

    if (taraConversationHasUserWork(messagesRef.current, historyRef.current)) {
      setPreviousChat({
        label: activeReportIdRef.current
          ? (activeReportTitleRef.current || 'Previous report')
          : (formatTaraPatternLabel(currentPatternContext, true) || 'Previous chart'),
        messages: [...messagesRef.current],
      });
    }
    if (activeChatRequestRef.current) {
      activeChatRequestRef.current.abort();
      activeChatRequestRef.current = null;
    }
    conversationGenerationRef.current += 1;
    listedRowsRef.current = [];
    activeReportIdRef.current = request.snapshot.report_id;
    activeReportTitleRef.current = request.snapshot.title || 'TradeWave report';
    setShowPreviousChat(false);
    setHistory([]);
    setMessages([{
      role: 'bot',
      text: `I’m looking at <b>${request.snapshot.title || 'this TradeWave report'}</b>. I’ll explain the report’s supplied results without changing the Wave Viewer.`,
    }]);
    setGuidedQuestions([]);
    setUserInput('');
    setIsLoading(false);
    handleSend(request.prompt || 'Explain this report in plain language.', {
      analysisReport: request.snapshot,
      historyOverride: [],
      replaceConversation: true,
    });
    if (props.SetTaraReportExplainRequest) props.SetTaraReportExplainRequest(null);
  }, [props.taraReportExplainRequest, token]); // eslint-disable-line react-hooks/exhaustive-deps

  const exitAnalysisReport = () => {
    if (taraConversationHasUserWork(messagesRef.current, historyRef.current)) {
      setPreviousChat({
        label: activeReportTitleRef.current || 'Previous report',
        messages: [...messagesRef.current],
      });
    }
    if (activeChatRequestRef.current) {
      activeChatRequestRef.current.abort();
      activeChatRequestRef.current = null;
    }
    conversationGenerationRef.current += 1;
    listedRowsRef.current = [];
    activeReportIdRef.current = '';
    activeReportTitleRef.current = '';
    if (props.SetActiveAnalysisReport) props.SetActiveAnalysisReport(null);
    if (props.SetTaraReportExplainRequest) props.SetTaraReportExplainRequest(null);
    setShowPreviousChat(false);
    setHistory([]);
    setMessages([{
      role: 'bot',
      text: `Report closed. I’m back to the <b>${formatTaraPatternLabel(currentPatternContext, true) || 'current pattern'}</b> in the Wave Viewer.`,
    }]);
    setGuidedQuestions(taraIntroQuestions());
    setUserInput('');
    setIsLoading(false);
  };

  //--------------------------------------------------------------------------------------------------------
  const handleKeyDown = (event) => {
    if (event.key === 'Enter') handleSend();
  };

  //--------------------------------------------------------------------------------------------------------
  // Loads opportunity to the wave-viewer operated from the chatbot
  // There is deliberately NO direct chart load from reply markup. An old handler loaded
  // the chart from a table row's data-rid/data-symbol attributes; with tables allowed in
  // replies again, that would let reply HTML move the viewer with no server validation.
  // A row loads only through row_load (taraListRows.js) and the server's signed action.

  //--------------------------------------------------------------------------------------------------------
  const runViewerAction = (action, cycleArg) => {
    if (action === 'open-sharpe-popup') setShowSharpePopup(true);
    else if (action === 'open-trend-popup') setShowTrendPopup(true);
    else if (action === 'open-seasonal-popup') setShowSeasonalPopup(true);
    else if (action === 'open-trendchart-popup') setShowTrendChartPopup(true);
    else if (action === 'open-barchart-popup') setShowBarChartPopup(true);
    else if (action === 'open-projection-popup') setShowProjectionPopup(true);
    else if (action === 'open-pecycle-popup') setShowPECyclePopup(true);
    else if (action === 'open-mfemae-popup') setShowMFEMAEPopup(true);
    else if (action === 'open-twr-popup') setShowTWRPopup(true);
    else if (action === 'open-watchlist-popup') setShowWatchlistPopup(true);
    else if (action === 'open-opptable-popup') setShowOppTablePopup(true);
    else if (action === 'open-gettingstarted-popup') setShowGettingStartedPopup(true);
    else if (action === 'open-daysout-popup') setShowDaysOutPopup(true);
    else if (action === 'open-years-popup') setShowYearsRangePopup(true);
    else if (action === 'open-filtering-popup') setShowFilteringPopup(true);
    else if (action === 'open-aiscores-popup') setShowAIScoresPopup(true);
    else if (action === 'open-timingcheck-popup') setShowTimingGuide(true);
    else if (action === 'switch-viewer-cycle') {
      const nextCycle = cycleArg;
      if (isViewerCycle(nextCycle)) {
        const symbol = String(props.symbol || '').toUpperCase();
        if (symbol) pendingCycleAskRef.current = { cycle: nextCycle, symbol, at: Date.now() };
        // Phone: the cycle redraws the bar chart, so bring that page into view.
        if (props.compact && typeof props.chartTo === 'function') props.chartTo('bar_chart');
        window.dispatchEvent(new CustomEvent(VIEWER_CYCLE_CHANGE_EVENT, {
          detail: { cycle: nextCycle },
        }));
      }
    }
  };

  const handleRowClick = (event) => {
    // Handle action links (e.g. open-sharpe-popup, open-trend-popup)
    const actionLink = event.target.closest('[data-action]');
    if (actionLink) {
      event.preventDefault();
      runViewerAction(actionLink.dataset.action, actionLink.dataset.cycle);
      return;
    }

    // A row of a list Tara showed: send its exact setup back to the server, which
    // validates it and loads it through the signed chart action. Never a direct load.
    const listRow = taraRowFromElement(event.target);
    if (listRow) {
      event.preventDefault();
      handleSend(listRow.prompt, { guided: true, rowLoad: listRow.row });
      return;
    }
  };

  // A list row is role="button" and focusable, so Enter and Space activate it like a tap.
  const handleRowKeyDown = (event) => {
    if (event.key !== 'Enter' && event.key !== ' ' && event.key !== 'Spacebar') return;
    if (!event.target || typeof event.target.matches !== 'function'
      || !event.target.matches('[data-tara-row]')) return;
    const listRow = taraRowFromElement(event.target);
    if (!listRow) return;
    event.preventDefault();                 // Space must not scroll the chat
    handleSend(listRow.prompt, { guided: true, rowLoad: listRow.row });
  };

  //--------------------------------------------------------------------------------------------------------
  const userLabelColor  = props.UITheme === 'dark' ? '#6aadff' : '#1a6bb5';
  const botLabelColor   = props.UITheme === 'dark' ? '#6fcc8a' : '#2a7a3b';
  const mutedColor      = tc.textSecondary;

  return (
    <div
      id="tradewave-chatbot-container"
      style={{
        display: 'flex',
        flexDirection: 'column',
        width: '100%',
        height: '100%',
        boxSizing: 'border-box',
        backgroundColor: tc.panelBg,
      }}
    >
      {/* Chatbox Display */}
      <div
        ref={chatboxRef}
        id="chatbox"
        style={{
          flex: 1,
          border: '1px solid ' + tc.inputBorder,
          overflowY: 'auto',
          padding: '10px',
          boxSizing: 'border-box',
          fontSize: props.compact ? '14px' : '0.85vw',
          color: tc.text,
          backgroundColor: tc.statValueBg,
          colorScheme: props.UITheme === 'dark' ? 'dark' : 'light',
        }}
        onClick={handleRowClick}
        onKeyDown={handleRowKeyDown}
      >
        {props.activeAnalysisReport && (
          <div
            style={{
              marginBottom: '8px',
              border: '1px solid ' + tc.inputBorder,
              borderLeft: '4px solid #6f8dff',
              borderRadius: '4px',
              padding: '6px 8px',
              color: tc.text,
              backgroundColor: tc.panelBg,
              fontSize: props.compact ? '12px' : '0.72vw',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <span style={{ flex: 1 }}>
                <strong>Explaining:</strong> {props.activeAnalysisReport.title}
                {props.activeAnalysisReport.context?.years_used
                  ? ` · ${props.activeAnalysisReport.context.years_used} ${['range_comparison', 'date_range_comparison'].includes(props.activeAnalysisReport.report_type) ? 'completed years compared' : 'historical years'}`
                  : ''}
              </span>
              <button
                type="button"
                onClick={exitAnalysisReport}
                style={{
                  border: '1px solid ' + tc.inputBorder,
                  borderRadius: '4px',
                  padding: '2px 6px',
                  cursor: 'pointer',
                  color: tc.text,
                  backgroundColor: tc.statValueBg,
                  whiteSpace: 'nowrap',
                }}
              >Back to pattern</button>
            </div>
          </div>
        )}
        {previousChat && (
          <div
            style={{
              marginBottom: '8px',
              border: '1px solid ' + tc.inputBorder,
              borderRadius: '4px',
              backgroundColor: tc.panelBg,
            }}
          >
            <button
              type="button"
              aria-expanded={showPreviousChat}
              onClick={(event) => {
                event.stopPropagation();
                setShowPreviousChat(value => !value);
              }}
              style={{
                width: '100%',
                padding: '5px 7px',
                textAlign: 'left',
                border: 0,
                backgroundColor: 'transparent',
                color: tc.textSecondary,
                cursor: 'pointer',
                fontSize: props.compact ? '12px' : '0.72vw',
              }}
            >
              {showPreviousChat ? 'Hide previous chat' : `Previous chat: ${previousChat.label}`}
            </button>
            {showPreviousChat && (
              <div
                aria-label={`Previous Tara chat for ${previousChat.label}`}
                style={{
                  maxHeight: '220px',
                  overflowY: 'auto',
                  padding: '7px',
                  borderTop: '1px solid ' + tc.inputBorder,
                  opacity: 0.82,
                }}
              >
                <div
                  style={{
                    marginBottom: '7px',
                    fontWeight: 600,
                    color: tc.textSecondary,
                  }}
                >
                  Previous chat: {previousChat.label} (read only)
                </div>
                {previousChat.messages.map((msg, index) => (
                  <div key={index} style={{ marginBottom: '6px' }}>
                    <strong style={{ color: msg.role === 'user' ? userLabelColor : botLabelColor }}>
                      {msg.role === 'user' ? 'You' : 'Tara'}:
                    </strong>
                    <div
                      style={{ pointerEvents: 'none' }}
                      dangerouslySetInnerHTML={{ __html: sanitizeBotHtml(msg.text) }}
                    />
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
        {messages.map((msg, index) => (
          <div
            key={index}
            className={msg.role === 'bot' ? 'tara-chat-message tara-chat-message-bot' : 'tara-chat-message tara-chat-message-user'}
            style={{
              marginBottom: '6px',
              '--tara-analysis-accent': botLabelColor,
              '--tara-analysis-bg': tc.panelBg,
              '--tara-analysis-border': tc.inputBorder,
              '--tara-analysis-muted': mutedColor,
            }}
          >
            <strong style={{ color: msg.role === 'user' ? userLabelColor : botLabelColor }}>
              {msg.role === 'user' ? 'You' : 'Tara'}:
            </strong>
            {msg.parts && validateTaraParts(msg.parts) ? (
              <div className="tara-message-body">
                <TaraFormatA
                  parts={msg.parts}
                  theme={props.UITheme}
                  isLoading={isLoading}
                  onAsk={(prompt) => handleSend(prompt, { guided: true })}
                  onCycle={(cycle) => runViewerAction('switch-viewer-cycle', cycle)}
                  onStudy={typeof props.OpenStudyQuestion === 'function' ? props.OpenStudyQuestion : undefined}
                  onPopup={(id) => runViewerAction(id)}
                />
                {msg.note && <div dangerouslySetInnerHTML={{ __html: sanitizeBotHtml(msg.note) }} />}
              </div>
            ) : (
              <div className="tara-message-body" dangerouslySetInnerHTML={{ __html: sanitizeBotHtml(msg.text) }} />
            )}
            {msg.confirm && (
              <TaraPortfolioConfirm
                card={msg.confirm}
                compact={!!props.compact}
                onAdd={handlePortfolioAdd}
                onCancel={handlePortfolioCancel}
              />
            )}
            {msg.showTableLink && typeof props.SetTaraSheetOpen === 'function' && (
              <button
                type="button"
                className="tara-show-table"
                onClick={(event) => { event.stopPropagation(); props.SetTaraSheetOpen(false); }}
                style={{ color: botLabelColor, borderColor: botLabelColor }}
              >
                Show the table
              </button>
            )}
          </div>
        ))}
        {isLoading && (
          <TaraLoadingSteps color={mutedColor} />
        )}
        {!isLoading && guidedQuestions.length > 0 && (
          <div
            aria-label="Suggested questions for Tara"
            className={props.compact ? 'tara-inline-ideas tara-inline-ideas-phone' : 'tara-inline-ideas'}
            style={props.compact
              // Phone: the cards wrap, so every card is whole on a 320px screen (one row
              // that scrolled sideways cut the third card with no sign it could scroll).
              // A new answer is scrolled to its start, so a second row cannot push it away.
              ? { display: 'flex', flexWrap: 'wrap', gap: '6px', margin: '2px 0 6px' }
              : { display: 'flex', flexWrap: 'wrap', gap: '5px', margin: '2px 0 6px' }}
          >
            {guidedQuestions.map((question) => (
              <button
                key={`${question.label}|${question.prompt}`}
                type="button"
                onClick={() => handleSend(question.prompt, { guided: true, rowLoad: question.row })}
                aria-label={question.label}
                title={question.prompt}
                style={{
                  padding: '3px 9px',
                  cursor: 'pointer',
                  fontWeight: 600,
                  fontSize: props.compact ? '13px' : 'clamp(11px, 0.68vw, 13px)',
                  ...(props.compact ? { padding: '6px 10px', borderRadius: '14px', flex: 'none', whiteSpace: 'nowrap', maxWidth: '100%', overflow: 'hidden', textOverflow: 'ellipsis' } : {}),
                  color: botLabelColor,
                  backgroundColor: tc.statValueBg,
                  border: '1px solid ' + tc.inputBorder,
                  borderRadius: '12px',
                }}
              >
                {question.label}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Input Field and Button */}
      <div
        style={{
          display: 'flex',
          padding: '6px',
          boxSizing: 'border-box',
          gap: '6px',
          backgroundColor: tc.panelBg,
        }}
      >
        <input
          type="text"
          placeholder={props.compact
            ? 'Ask Tara...'
            : currentPatternContext
            ? `Ask Tara about ${currentPatternContext?.symbol} or today's opportunities...`
            : 'Ask about the current pattern or opportunities...'}
          style={{
            flex: 1,
            padding: props.compact ? '8px 10px' : '5px',
            // 16px on phones: smaller input text makes iOS zoom the page on focus.
            fontSize: props.compact ? '16px' : '0.8vw',
            ...(props.compact ? { borderRadius: '18px', minWidth: 0 } : {}),
            backgroundColor: tc.selectBg,
            color: tc.selectText,
            border: '1px solid ' + tc.inputBorder,
          }}
          value={userInput}
          onChange={(e) => setUserInput(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isLoading}
        />
        {typeof props.OpenStudyQuestion === 'function' && (
          <button
            type="button"
            className="tara-what-if-button"
            onClick={() => props.OpenStudyQuestion('')}
            title={`Test a what-if, like "When ${currentPatternContext?.symbol || 'SPX'} was down in November, what did ${currentPatternContext?.symbol || 'SPX'} do in December?"`}
            style={{
              // Phones: same height as the input, 16px text, rounded like the input.
              padding: props.compact ? '0 14px' : '5px 10px',
              fontSize: props.compact ? '16px' : '0.8vw',
              ...(props.compact ? { minHeight: '40px', borderRadius: '20px' } : {}),
              fontWeight: 700,
              backgroundColor: props.UITheme === 'dark' ? '#b48cff' : '#6b3fc4',
              color: props.UITheme === 'dark' ? '#1a1030' : '#ffffff',
              border: '1px solid ' + (props.UITheme === 'dark' ? '#b48cff' : '#6b3fc4'),
              cursor: 'pointer',
              whiteSpace: 'nowrap',
            }}
          >
            What-if
          </button>
        )}
        <button
          type="button"
          aria-label="Send"
          title="Send (Enter)"
          style={{
            width: props.compact ? '44px' : '34px',
            padding: '3px 0',
            fontSize: '16px',
            fontWeight: 700,
            lineHeight: 1,
            // Phones: a round button with a thick drawn arrow (a text arrow was too thin to read).
            ...(props.compact ? { minHeight: '40px', borderRadius: '20px', display: 'flex', alignItems: 'center', justifyContent: 'center' } : {}),
            backgroundColor: tc.closeBtnBg,
            color: tc.text,
            border: '1px solid ' + tc.inputBorder,
            cursor: isLoading ? 'default' : 'pointer',
          }}
          onClick={handleSend}
          disabled={isLoading}
        >
          {/* Return (Enter) arrow: Enter sends, so the button shows the Enter key. */}
          <svg width={props.compact ? 22 : 16} height={props.compact ? 22 : 16} viewBox="0 0 24 24" aria-hidden="true" focusable="false" style={{ verticalAlign: 'middle' }}>
            <path d="M19 5v7a3 3 0 0 1-3 3H5M10 10l-5 5 5 5" fill="none" stroke="currentColor" strokeWidth={props.compact ? 3 : 2.5} strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </div>

      {showTrendPopup && <TrendScorePopup onClose={() => setShowTrendPopup(false)} iconRect={null} />}
      {showSharpePopup && <SharpeRatioPopup onClose={() => setShowSharpePopup(false)} iconRect={null} />}
      {showSeasonalPopup && <SeasonalPatternsPopup onClose={() => setShowSeasonalPopup(false)} iconRect={null} />}
      {showTrendChartPopup && <TrendChartPopup onClose={() => setShowTrendChartPopup(false)} iconRect={null} />}
      {showBarChartPopup && <BarChartPopup onClose={() => setShowBarChartPopup(false)} iconRect={null} />}
      {showProjectionPopup && <ProjectionPopup onClose={() => setShowProjectionPopup(false)} iconRect={null} />}
      {showPECyclePopup && <PECyclePopup onClose={() => setShowPECyclePopup(false)} iconRect={null} />}
      {showMFEMAEPopup && <MFEMAEPopup onClose={() => setShowMFEMAEPopup(false)} iconRect={null} />}
      {showTWRPopup && <TWRPopup onClose={() => setShowTWRPopup(false)} iconRect={null} />}
      {showWatchlistPopup && <WatchlistPopup onClose={() => setShowWatchlistPopup(false)} iconRect={null} />}
      {showOppTablePopup && <OppTablePopup onClose={() => setShowOppTablePopup(false)} iconRect={null} />}
      {showGettingStartedPopup && <GettingStartedPopup onClose={() => setShowGettingStartedPopup(false)} iconRect={null} />}
      {showDaysOutPopup && <DaysOutPopup onClose={() => setShowDaysOutPopup(false)} iconRect={null} />}
      {showTimingGuide && <TimingCheckGuidePopup onClose={() => setShowTimingGuide(false)} />}
      {showYearsRangePopup && <YearsRangePopup onClose={() => setShowYearsRangePopup(false)} iconRect={null} />}
      {showFilteringPopup && <FilteringPopup onClose={() => setShowFilteringPopup(false)} iconRect={null} />}
      {showAIScoresPopup && <AIScoresPopup onClose={() => setShowAIScoresPopup(false)} iconRect={null} />}
    </div>
  );
}

export default Chatbot;
