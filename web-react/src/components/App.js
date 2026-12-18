// got rid of geo fetching from client side

// to change the userid and userlevel for testing, it needs to be changed in 2 places startss as if (debug) ...
// 1) line 1025 - changes level
// 2) line 1060 - changes userid
// 3) line 1163 - changes level



import React, { useState, useLayoutEffect, useEffect, useMemo, useRef, useCallback } from "react"
import ReactDOM from 'react-dom'
import { parseViewerPatternLink, linkedPatternDirection, linkedPatternShare } from './viewerPatternLink'
import {
  NAMED_PERIOD_PARAM, parseNamedPeriodLink, namedPeriodLinkSearch, searchWithoutNamedPeriod,
  planEnterNamedPeriod, planExitNamedPeriod, yearsSpec,
  planTaraNamedPeriodAction, namedViewSnapshot, isCalendarNamedPeriod, calendarPeriodWindow,
  isSameNamedView,
} from './namedPeriod'
import { monthsOptionsList, DarkBGColor, LightBGColor } from './Common'
import * as rdd from 'react-device-detect';
import LessonBox from './LessonBox'
import GettingStartedVideoModal from './GettingStartedVideoModal'
import SecuritiesMenuTip from './SecuritiesMenuTip'
import SecuritiesGroupSettings from './SecuritiesGroupSettings'
import SubscriptionWelcomeModal, { decideSubscriptionWelcome, markSubscriptionWelcomed } from './SubscriptionWelcomeModal'
import DaysRemainingPill from './DaysRemainingPill'
import TrialConversionCard from './TrialConversionCard'
import { getOnboardingDay, getTrialState, logEvent, hasWelcomed, setWelcomed, hasConversionShown, setConversionShown, isOnboardingArcActive, isAutoArcEligible, isEnrolled, enrollNow, isTipsDismissed, LEGACY_SEVEN_DAY_LESSONS_ENABLED } from './onboarding'
import DesktopLayout from './DesktopLayout'
import MobileLayoutP from './MobileLayoutP'
import MobileLayoutL from './MobileLayoutL'
import { BrowserView, MobileView } from 'react-device-detect';
import { UserContext } from './UserContext'
import 'tippy.js/dist/tippy.css';
import tippy from 'tippy.js';
import './styles/PhoneTouch.css';
import { createPhonePageMemory, savePhonePageForReload, takePhonePageAfterReload } from './phonePageMemory';
import { saveTaraForReload, takeTaraAfterReload, holdRestoredTaraChat, clearTaraReloadHandoff } from './taraRotationHandoff';
import { MdOndemandVideo } from 'react-icons/md';

// import { flaskServerIP } from './Common'   // for login
import { freeYears, startingSecurity, startingSecurityName } from './Common' // for free users
import { incrementDate } from './Common'
import { debug } from './Common';
import { appserverURL, securities_groups_default_years, default_years_pe, securities_groups_default_years_pe } from './Common'
import { getSelectedIDFromSecuritiesList2 } from './Common'
import { trend_chart_left_gap_days } from './Common'
import { maxYearsCap } from './Common'
import { userAccessToSelectedSecurity } from './Common'

import { getCookie, setCookie } from './Common'
import { lsGet, lsSet, lsRemove, clearUserStorage } from './Common'
import { twFetch, registerTwFetchAuth } from './twFetch'
import {
  addDaysIso, getAnalyticsTodayDate, keepAnalyticsYearInUrl, nyCurrentYear, readAnalyticsYearFromUrl,
  yearSwitchLandingDate,
  resolveEffectiveAnalyticsYear, setActiveAnalyticsYear, shiftDateByYears, urlWithAnalyticsYear,
  analyticsLimitNoteText, clampDateToAnalyticsLimit, clampTrendStartToAnalyticsLimit, clampViewToAnalyticsLimit,
  filterDaysOfMonthList, isPastAnalyticsLimit, lastEntryDateForYear, setActiveAnalyticsLastEntryDate,
} from './analyticsYear'
import ErrorBoundary from './ErrorBoundary'
import {
  resolveOpportunityRecurrence,
  resolveViewerDeepLinkOpportunityRecurrence,
} from './opportunityRecurrence'
import {
  advanceTaraActionFromViewerReport,
  advanceTaraViewerDataState,
  mergeTaraViewActions,
  taraActionRequiresChartData,
  taraRequestedSpecMatches,
  taraViewKey,
  TARA_ACTION_TIMEOUT_MS,
} from './taraActionContract'
import { createTaraLoadAborters } from './taraLoadAborters'
import { CHATBOT_OPEN_KEY, resolveChatbotOpen } from './leftPanelState'
import { TARA_PANEL_OPEN_KEY, hasTaraPanelLayout, initialTaraPanelOpen } from './taraPanelPreference'
import { normalizeBarChartExcursionStyle } from './barChartExcursion'
import { cleanProjectionPeriod } from './projectionPeriod'
import { LEGACY_TOOLTIP_ENABLED_KEY, TOOLTIP_ENABLED_KEY, initialTooltipsEnabled } from './tooltipPreference'
import { GETTING_STARTED_VIDEO_SEEN_KEY, shouldAutoOpenGettingStartedVideo } from './gettingStartedVideo'
import WhatsNewDialog from './WhatsNewDialog'
import { OPEN_WHATS_NEW_EVENT, markWhatsNewSeen, shouldAutoShowWhatsNew } from './whatsNew'
import {
  OPPORTUNITY_AI_COLUMN_DEFAULTS_VERSION_KEY,
  OPPORTUNITY_COLUMN_VISIBILITY_KEY,
  resolveOpportunityColumnVisibility,
} from './opportunityColumnPreferences'
import jwt_decode from 'jwt-decode'
//-------------------- swiper -----------------------------
// Import Swiper styles
import "swiper/swiper.min.css";
import "swiper/components/pagination/pagination.min.css"
import "swiper/components/navigation/navigation.min.css"
// import Swiper core and required modules
import SwiperCore, { Pagination, Navigation, Virtual } from 'swiper/core';
// import { waitForElementToBeRemoved } from "@testing-library/react";
// install Swiper modules
SwiperCore.use([Pagination, Navigation, Virtual]);
//-------------------- swiper -----------------------------

// Phones: a tap must do what the control does, not also pop its desktop hover tooltip
// (it opened on tap and sat over the chart). Tooltips now need a deliberate press and
// hold, and close when the finger lifts; every phone page has its own "?" help.
// No Tippy in the app is click-triggered or controlled, so this only affects hover help.
// Desktop and tablets keep the Tippy default.
if (rdd.isMobile && !rdd.isTablet) {
  tippy.setDefaultProps({ touch: ['hold', 500] });
}


// Analytics year (analyticsYear.js): the tab's explicitly chosen year rides on every URL the
// app writes, so pattern links, query scrubs, refresh and back/forward keep it.
let explicitAnalyticsYearForUrls = null
const historyReplace = (state, title, url) =>
  window.history.replaceState(state, title, keepAnalyticsYearInUrl(url, explicitAnalyticsYearForUrls))
const historyPush = (state, title, url) =>
  window.history.pushState(state, title, keepAnalyticsYearInUrl(url, explicitAnalyticsYearForUrls))

const App = () => {


  // if (debug) userid = '1'; // this is Tidal Yearly 
  // if (debug) userid = '19'; // this is free Ripple 
  // if (debug) userid = testUserID; // this is for testing Free Ripple level only
  // if (debug) userid = '17'; // this is me - this is basic - 15 is premium

  // if (debug) userid = '16'; // this is me - this is free registered
  // if (debug) userid = '0'; // testing non loggedin user

  // assinged only when debug === true
  const testUserLevel = '9'; // '0' is not loggedin 1 is free Ripple 2 is splash_monthly 4 is yearly 5 is surf_monthly 6 is yearly tidal 8 and 9
  const testUserID = '1';    // userid=0 is not_loggedin userid = 19 has free explorer 1 is strategist yearly 

  //############################# parameters ##############################
  // const debug = true;   // set to true to use port 3000 debugging 
  // const { qstr } = useParams(); // this is to get the querystring in react 5/8/2023 - didn't work - using windows funcs instead


  //-------- set to false not to display the disclosure box in app start
  const [infoBoxVisible, SetInfoBoxVisible] = useState(false); //default of next 3 should be false
  const [helpBoxVisible, SetHelpBoxVisible] = useState(false);
  const [videosBoxVisible, SetVideosBoxVisible] = useState(false);
  const [showGettingStartedVideo, SetShowGettingStartedVideo] = useState(false);
  const [showWhatsNew, SetShowWhatsNew] = useState(false); // TradeWave 2.0 release notes (whatsNew.js)
  const [reportsDashVisible, SetReportsDashVisible] = useState(false);
  const [sessionExpired, SetSessionExpired] = useState(false);

  const [dialogType, SetDialogType] = useState('terms-conditions');
  const [dialogProp, SetDialogProp] = useState({ title: 'init', contentText: 'none', button1Text: '', button2Text: 'Close', coverDivColor: 'rgb(222,222,222,0)' }) // this is used to pass properties for info-box dialog
  const [swiper, setSwiperInstance] = useState(null);
  // Phones: remember which carousel page is on screen so turning the phone (which swaps
  // the portrait and landscape layouts, each with its own Swiper) reopens the same page.
  const phonePageMemoryRef = useRef(null);
  if (!phonePageMemoryRef.current) phonePageMemoryRef.current = createPhonePageMemory(takePhonePageAfterReload());
  // Returns true when the page that was on screen before the rotation is back on screen.
  const setSwiper = useCallback((instance) => {
    setSwiperInstance(instance);
    return phonePageMemoryRef.current.attach(instance);
  }, []);

  const [browserH, SetBrowserH] = useState(window.innerHeight)
  const [browserW, SetBrowserW] = useState(window.innerWidth)

  const [globalTextSize, SetGlobalTextSize] = useState('1vw') // use this throughout the app to display text on various devices
  const [checkboxZoom, SetCheckboxZoom] = useState('1')
  const [tableTextSize, SetTableTextSize] = useState('1vw');
  const [tableTitleTextSize, SetTableTitleTextSize] = useState('1vw');
  const [infoTextSize, SetInfoTextSize] = useState('1vw');

  // reactpress sizing modifications code
  const [seasonalAppDivH, setSeasonalAppDivH] = useState(0)   //dekstop app height with react press with header and footer
  const [seasonalAppDivH2, setSeasonalAppDivH2] = useState(0) //dekstop app height with react press without header and footer

  // console.log(rdd.isMobile, browserH, browserW)

  const [seasonalBarChartData, SetSeasonalBarChartData] = useState([])
  const [tradeDetailData, SetTradeDetailData] = useState([])
  const [consolidatedSeasonalData, SetConsolidatedSeasonalData] = useState([])
  // Second projection line uses the full history the user is entitled to (min of
  // ticker's available years and the tier cap). Kept separate from consolidatedSeasonalData
  // so the primary "Proj Ny" line stays anchored to the user's chosen `sy`.
  const [maxYearsConsolidatedSeasonalData, SetMaxYearsConsolidatedSeasonalData] = useState([])
  const [maxAvailableYears, SetMaxAvailableYears] = useState(0)
  const [janDecDateRange, SetJanDecDateRange] = useState(false);

  // Analytics year: explicit only when the URL names one (?analytics_year=YYYY). The module
  // state is primed here, before any date below is derived from it.
  const [analyticsYear, SetAnalyticsYear] = useState(() => {
    const fromUrl = readAnalyticsYearFromUrl(window.location.search)
    explicitAnalyticsYearForUrls = fromUrl
    setActiveAnalyticsYear(fromUrl)
    return fromUrl
  })
  const [analyticsYearsInfo, SetAnalyticsYearsInfo] = useState(null) // /AnalyticsYears
  const effectiveAnalyticsYear = resolveEffectiveAnalyticsYear({ explicit: analyticsYear, info: analyticsYearsInfo })
  // Frozen release limit (analyticsYear.js): last valid entry date of the selected year, from
  // /AnalyticsYears. null = no limit (live release, or the release list is not loaded yet).
  const analyticsLastEntryDate = lastEntryDateForYear(analyticsYearsInfo, effectiveAnalyticsYear)
  // Layout effects run before every child's data effect, so each fetch sees the new year.
  useLayoutEffect(() => {
    explicitAnalyticsYearForUrls = analyticsYear
    setActiveAnalyticsYear(effectiveAnalyticsYear)
    setActiveAnalyticsLastEntryDate(analyticsLastEntryDate)
  }, [analyticsYear, effectiveAnalyticsYear, analyticsLastEntryDate])

  // A short note when the viewer lands on the last valid date instead of the requested one.
  const [analyticsLimitNote, SetAnalyticsLimitNote] = useState(null)

  // Every start-date write goes through the frozen-release clamp: arrows, drag, the date
  // input, table rows, copied links, Tara. A value past the limit lands on the limit and
  // says so; functional updates (the year switch) clamp silently and the switch says so.
  const [startDate, SetStartDateState] = useState(getAnalyticsTodayDate());
  const SetStartDate = useCallback((value) => {
    if (typeof value === 'function') {
      SetStartDateState((prev) => clampDateToAnalyticsLimit(value(prev)))
      return
    }
    if (isPastAnalyticsLimit(value)) SetAnalyticsLimitNote({ requested: value, at: Date.now() })
    SetStartDateState(clampDateToAnalyticsLimit(value))
  }, [])

  const [symbol, SetSymbol] = useState("");
  const [company, SetCompany] = useState("");
  const [daysOut, SetDaysOut] = useState("30");


  const [seasonalYears, SetSeasonalYears] = useState("10");
  const [monthsAndQtrs, SetMonthsAndQtrs] = useState('Months & Qtrs');

  const [oppTableLength, SetOppTableLength] = useState(0); // this is the number displayed in the bottom of opp table


  const [showMFE, setShowMFE] = useState(() => {
    let ret = true;
    let MFEdisp = getCookie('MFE');

    if (MFEdisp == null) ret = false; // default value
    else {
      if (MFEdisp === 'true') ret = true;
      else ret = false;
    }
    return ret;
  });
  const [showMAE, setShowMAE] = useState(() => {
    let ret = true;
    let MAEdisp = getCookie('MAE');

    if (MAEdisp == null) ret = false; // default value
    else {
      if (MAEdisp === 'true') ret = true;
      else ret = false;
    }
    return ret;
  });

  const [barChartExcursionStyle, SetBarChartExcursionStyle] = useState(() => (
    normalizeBarChartExcursionStyle(lsGet('barChartExcursionStyle'))
  ));
  const handleSetBarChartExcursionStyle = (style) => {
    const nextStyle = normalizeBarChartExcursionStyle(style);
    SetBarChartExcursionStyle(nextStyle);
    lsSet('barChartExcursionStyle', nextStyle);
  };
  // Bar chart: show this year's unfinished bar (the in-progress year, or the empty
  // placeholder before the window opens). View only; see barChartRows.js.
  const [showCurrentYearBar, SetShowCurrentYearBar] = useState(() => lsGet('showCurrentYearBar') !== false);
  const handleSetShowCurrentYearBar = (val) => {
    SetShowCurrentYearBar(!!val);
    lsSet('showCurrentYearBar', !!val);
  };

  const [helpEmailDisplay, SetHelpEmailDisplay] = useState('none'); // css display value for help dialog

  const [barChartLongOrShort, SetBarChartLongOrShort] = useState('long')
  const [lineChartYear, SetLineChartYear] = useState(0)

  const [tradeActive, SetTradeActive] = useState(false) // true if the latest trade is active 
  const [tradeDate0, SetTradeDate0] = useState('') //current linechart date0
  const [tradeDate1, SetTradeDate1] = useState('') //current linechart date1

  const [lastPrice, SetLastPrice] = useState(['', 0]); // last stock price to be shown in VisualTableDesc.js
  const [lastPriceIdentity, SetLastPriceIdentity] = useState('');

  const [token, SetToken] = useState('')

  const [securityTypeList, SetSecurityTypeList] = useState([])
  const [securityTypeList2, SetSecurityTypeList2] = useState([]) // 4/12/2022 new format - keeping

  const [selectedSecurity, SetSelectedSecurity] = useState(() => {
    // console.log('iiiiiiiiiinitialize setting selected security to blank')
    return '';
  });

  const [selectedSecurityType, SetSelectedSecurityType] = useState('F') //'F' or 'P' free or premium



  // 8/22/2021 moved it from oppTable 
  const [opportunities, SetOpportunities] = useState([])// opportinities table data
  // Exact filtered/sorted rows currently visible in TableBox. Tara uses this
  // snapshot for ordinal requests such as "load the third one" so its row
  // numbering always matches the user's screen.
  const [visibleOpportunities, SetVisibleOpportunities] = useState(null)
  const [activeOpportunities, SetActiveOpportunities] = useState([])// 5/2/2024
  const [showActiveOpps, SetShowActiveOpps] = useState(false); // 5/2/2024

  // The table opens on the market's today (New York), the same clock as the analytics year
  // and the server's date-lock. getAnalyticsTodayDate already maps Feb 29 to Mar 1.
  const [oppTableMonth, SetOppTableMonth] = useState(() =>
    monthsOptionsList[Number(getAnalyticsTodayDate().substring(5, 7)) - 1]['value'])
  const [oppTableYears, SetOppTableYears] = useState("12")


  const [oppTablePartialYears, SetOppTablePartialYears] = useState(-1)


  const [appliedFilter, SetAppliedFilter] = useState('no filter')

  const [rowIndexClicked, SetRowIndexClicked] = useState(-1);

  // user data
  const [loggedinUser, SetLoggedinUser] = useState('0')
  const [wpUserLevels, SetWpUserLevels] = useState([0]) // level 0 is for non logged-in users


  const [userDateRange, SetUserDateRange] = useState([]) // mainly for level 1 week


  // had to move here because when mobile orientation chagnes, there was an undefined bug
  const [statBoxCoordinates, SetStatBoxCoordinates] = useState(['13%', '4.5%', '25%', '30%'])


  //-------------------------------------------------------------------------------------------------------
  // this is for the day of the month textbox
  const [dayOfTheMonth, SetDayOfTheMonth] = useState(parseInt(getAnalyticsTodayDate().substring(8, 10)).toString())
  const [daysOfMonthList, SetDaysOfMonthList] = useState([]) // 4/30/2022 switching opp day to pull down
  //---------------------------------------------------------------


  // const [userGeoData, SetUserGeoData] = useState({ 'error': '!', 'IPv4': '' })

  const [allowedSymbols, SetAllowedSymbols] = useState({})


  // tooltip on/off
  const [tooltipSW, SetTooltipSW] = useState(() => initialTooltipsEnabled(
    lsGet(TOOLTIP_ENABLED_KEY),
    lsGet(LEGACY_TOOLTIP_ENABLED_KEY),
  ))
  useEffect(() => {
    lsSet(TOOLTIP_ENABLED_KEY, tooltipSW)
  }, [tooltipSW])
  const [showToolbarTitles, SetShowToolbarTitles] = useState(() => lsGet('tw_show_toolbar_titles') !== false)
  useEffect(() => {
    lsSet('tw_show_toolbar_titles', showToolbarTitles)
  }, [showToolbarTitles])


  //4/12/2022 - 
  const [resourceObj, SetResourceObj] = useState({})



  const [userFreeResources, SetUserFreeResources] = useState([])
  const [userPremResources, SetUserPremResources] = useState([])
  // const [userNonLoggedResources, SetUserNonLoggedResources] = useState([])



  const [yearsMetaData, SetYearsMetaData] = useState([]); // get all years and partial years based on data 
  const [yearsMetaDataPE, SetYearsMetaDataPE] = useState([]); // get all years and partial years based on data for PE years 
  const [showPEOpps, SetShowPEOpps] = useState(() => getCookie('showPEOpps') === 'true'); // when true, the presidential election opportunities are loaded
  const [PEOppsChecked, SetPEOppsChecked] = useState(false);

  const [stockScoreCurrent, SetStockScoreCurrent] = useState(true) // toggle between historical and current stockscore.  when historical, use the start date set on seasonalviewer


  const [exportImage, SetExportImage] = useState(false)

  const [numReportsAllowed, SetNumReportsAllowed] = useState(0); // this is the number of reports a user is allowed to generate
  const [numReportsCreated, SetNumReportsCreated] = useState(-1); // -1 means it has been loaded yet
  const [numPortfoliosAllowed, SetNumPortfoliosAllowed] = useState(0);
  const [reportsList, SetReportsList] = useState([]);

  const [upgradeMessage, SetUpgradeMessage] = useState('') // this is the message that is displayed when user is free ripple to upgrade
  const [promotionMessage, SetPromotionMessage] = useState('') // this is the message that is displayed when user is free ripple and has promotions
  const [promotionCouponCode, SetPromotionCouponCode] = useState('') // this is the message that is displayed when user is free ripple and has promotions
  const [showUpgradeBanner, SetShowUpgradeBanner] = useState(false) // this is the switch to display the upgrade banner
  const [promotionBackColor, SetPromotionBackColor] = useState('orange')

  const [addGCVisible, SetAddGCVisible] = useState(false);
  const [googleCalendarDict, SetGoogleCalendarDict] = useState({});

  const [multiPortfolios, SetMultiPortfolios] = useState(true); // switch to turn multi portfolios on and off
  const [showPortfolioSettings, SetShowPortfolioSettings] = useState(false);
  const [reportsDashRect, SetReportsDashRect] = useState(null);

  const [showSettings, SetShowSettings] = useState(false);

  // OppTable owns batch scoring and publishes only the selected pattern's
  // normalized AI view. Keeping this small state here lets the sibling lower
  // panel render the same values without duplicating scorer logic.
  const [opportunityAIState, SetOpportunityAIState] = useState({
    market: '',
    resolved: false,
    eligible: false,
    enabled: false,
    selected: null,
    loading: false,
    unavailableReason: '',
    bundle: null,
  });

  // AI columns start off so the table remains a quick historical scan. A
  // versioned, per-user migration resets the old Win%/PredR defaults once;
  // every explicit choice made after that is preserved.
  const columnVisibilityInitRef = useRef(null);
  if (columnVisibilityInitRef.current === null) {
    columnVisibilityInitRef.current = resolveOpportunityColumnVisibility({
      savedVisibility: lsGet(OPPORTUNITY_COLUMN_VISIBILITY_KEY),
      savedAIColumnDefaultsVersion: lsGet(OPPORTUNITY_AI_COLUMN_DEFAULTS_VERSION_KEY),
    });
  }
  const [columnVisibility, SetColumnVisibility] = useState(() => (
    columnVisibilityInitRef.current.visibility
  ));
  useEffect(() => {
    const initial = columnVisibilityInitRef.current;
    if (!initial || !initial.needsMigration) return;
    lsSet(OPPORTUNITY_COLUMN_VISIBILITY_KEY, initial.visibility);
    lsSet(OPPORTUNITY_AI_COLUMN_DEFAULTS_VERSION_KEY, initial.version);
  }, []);
  const handleSetColumnVisibility = (newVis) => {
    SetColumnVisibility(newVis);
    lsSet(OPPORTUNITY_COLUMN_VISIBILITY_KEY, newVis);
  };

  const DEFAULT_COL_ORDER = ['date', 'symbol', 'daysOut', 'lOrS', 'sharpe_ratio', 'avg_profit', 'avg_profit2', 'sharpe_ratio2', 'TL', 'price', 'ml_score', 'win_prob', 'pred_return', 'pred_mfe'];
  const [columnOrder, SetColumnOrder] = useState(() => {
    const parsed = lsGet('oppTableColumnOrder');
    if (Array.isArray(parsed)) {
      const validSet = new Set(DEFAULT_COL_ORDER);
      const result = parsed.filter(c => validSet.has(c));
      DEFAULT_COL_ORDER.forEach(c => { if (!result.includes(c)) result.push(c); });
      return result;
    }
    return [...DEFAULT_COL_ORDER];
  });
  const handleSetColumnOrder = (newOrder) => {
    SetColumnOrder(newOrder);
    lsSet('oppTableColumnOrder', newOrder);
  };

  const [showVolume, SetShowVolume] = useState(() => {
    const saved = lsGet('showVolume');
    return saved === null ? true : !!saved;
  });
  const handleSetShowVolume = (val) => {
    SetShowVolume(val);
    lsSet('showVolume', val);
  };

  const DEFAULT_MA_CONFIG = [
    { enabled: false, period: 20,  type: 'ema', color: '#e8a838', dash: 'solid' },
    { enabled: true,  period: 50,  type: 'sma', color: '#c850c8', dash: 'solid' },
    { enabled: false, period: 100, type: 'sma', color: '#38b8e8', dash: 'solid' },
    { enabled: false, period: 200, type: 'sma', color: '#48c848', dash: 'solid' },
  ];
  const [maConfig, SetMaConfig] = useState(() => {
    const saved = lsGet('maConfig');
    return saved || DEFAULT_MA_CONFIG;
  });
  const handleSetMaConfig = (val) => {
    SetMaConfig(val);
    lsSet('maConfig', val);
  };

  const DEFAULT_BB_CONFIG = {
    enabled: false,
    period: 20,
    multiplier: 2,
    color: '#e8a838',
    fill: true,
  };
  const [bbConfig, SetBbConfig] = useState(() => {
    const saved = lsGet('bbConfig');
    return saved || DEFAULT_BB_CONFIG;
  });
  const handleSetBbConfig = (val) => {
    SetBbConfig(val);
    lsSet('bbConfig', val);
  };

  const [showProjection, SetShowProjection] = useState(() => {
    const saved = lsGet('showProjection');
    return saved === null ? true : !!saved;
  });
  const handleSetShowProjection = (val) => {
    SetShowProjection(val);
    lsSet('showProjection', val);
  };

  const [showMaxProjection, SetShowMaxProjection] = useState(() => {
    const saved = lsGet('showMaxProjection');
    return saved === null ? true : !!saved;
  });
  const handleSetShowMaxProjection = (val) => {
    SetShowMaxProjection(val);
    lsSet('showMaxProjection', val);
  };

  const [projectionPeriod, SetProjectionPeriod] = useState(() => {
    // Old Settings values (14/30/60/90, string or number) stay valid; see projectionPeriod.js.
    return cleanProjectionPeriod(lsGet('projectionPeriod'));
  });
  // Snapshot of what the Price Chart is actually rendering. Tara is a sibling
  // of StockLineChart, so this small lifted contract lets "what am I looking
  // at?" describe the visible lower chart and projection lines without
  // guessing from settings that may currently be ineligible/hidden.
  const [priceChartContext, SetPriceChartContext] = useState({
    symbol: '',
    start_date: '',
    days_out: '',
    years: '',
    pe_cycle: 'cons',
    mode: 'current',
    projection_capable: false,
    selected_projection_visible: false,
    full_history_projection_visible: false,
  });
  const handleSetProjectionPeriod = (val) => {
    const next = cleanProjectionPeriod(val);
    SetProjectionPeriod(next);
    lsSet('projectionPeriod', next);
  };

  const [priceChartTimeframe, SetPriceChartTimeframe] = useState(() => {
    return lsGet('priceChartTimeframe') || 'daily';
  });
  const handleSetPriceChartTimeframe = (val) => {
    SetPriceChartTimeframe(val);
    lsSet('priceChartTimeframe', val);
  };

  const [showEarnings, SetShowEarnings] = useState(() => {
    const saved = lsGet('showEarnings');
    return saved === null ? true : !!saved;
  });
  const handleSetShowEarnings = (val) => {
    SetShowEarnings(val);
    lsSet('showEarnings', val);
  };

  const [chartRange, SetChartRange] = useState(() => {
    return lsGet('chartRange') || '6m';
  });
  const handleSetChartRange = (val) => {
    SetChartRange(val);
    lsSet('chartRange', val);
  };

  const [portfolios, SetPortfolios] = useState([]);

  const [selectedPortfolio, SetSelectedPortfolio] = useState(() => {

    let cookie = getCookie('selected_portfolio')

    if (cookie !== null) {
      return cookie.split(',')[1];
    }
    else return 'main';
  });
  const [selectedPortfolioID, SetSelectedPortfolioID] = useState(() => {
    let cookie = getCookie('selected_portfolio')

    if (cookie !== null) {
      return cookie.split(',')[0];
    }

    else return 0;
  });


  const [watchlists, SetWatchlists] = useState([]);
  const [defaultWatchlistName, SetDefaultWatchlistName] = useState('');
  const [defaultWatchlistItems, SetDefaultWatchlistItems] = useState([]);
  const [defaultWatchlistResourceId, SetDefaultWatchlistResourceId] = useState(-1); // resource id of the default watchlist
  const [numWatchlistsAllowed, SetNumWatchlistsAllowed] = useState(0);
  const [numWatchlistItemsAllowed, SetNumWatchlistItemsAllowed] = useState(0);
  const [showWatchlistSettings, SetShowWatchlistSettings] = useState(false);
  const [showWatchlistOnFocus, SetShowWatchlistOnFocus] = useState(() => {
    let saved = getCookie('show_watchlist_on_focus');
    return saved === null ? true : saved === 'true';
  });
  const [activeWatchlistFilter, SetActiveWatchlistFilter] = useState(null); // {name, resourceId, symbols: Set} when watchlist selected in securities dropdown

  const [publishedLists, SetPublishedLists] = useState([]);
  const [isAdmin, SetIsAdmin] = useState(false);
  const [userRoles, SetUserRoles] = useState(window.tw2_user_roles || ['user']);
  const [securitiesPrefs, SetSecuritiesPrefs] = useState({ hidden_groups: [], enabled_published: [] });
  const [showSecuritiesGroupSettings, SetShowSecuritiesGroupSettings] = useState(false);
  const [securitiesPrefsReady, SetSecuritiesPrefsReady] = useState(false);
  const [securitiesTipSeen, SetSecuritiesTipSeen] = useState(true);
  const [securitiesTipAnchor, SetSecuritiesTipAnchor] = useState(null);
  const [securitiesSettingsRequest, SetSecuritiesSettingsRequest] = useState(0);
  const securitiesTipTrigger = useRef(null);
  const showSecuritiesMenuTip = useCallback((event) => {
    securitiesTipTrigger.current = event.currentTarget;
    const rect = event.currentTarget.getBoundingClientRect();
    SetSecuritiesTipAnchor({ left: rect.left, bottom: rect.bottom });
  }, []);
  const onSecuritiesMenuOpen = useCallback((event) => {
    if (!securitiesPrefsReady || securitiesTipSeen || loggedinUser === '0') return;
    event.preventDefault();
    showSecuritiesMenuTip(event);
  }, [securitiesPrefsReady, securitiesTipSeen, loggedinUser, showSecuritiesMenuTip]);
  const dismissSecuritiesMenuTip = () => {
    SetSecuritiesTipAnchor(null);
    securitiesTipTrigger.current?.focus();
  };
  const acknowledgeSecuritiesMenuTip = async (customize) => {
    const response = await twFetch(`${appserverURL()}/acknowledge_securities_tip?token=${token}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
    });
    if (!response.ok || (await response.json()).securities_tip_seen !== true) throw new Error('tip_acknowledgment_failed');
    SetSecuritiesTipSeen(true);
    dismissSecuritiesMenuTip();
    if (customize) {
      if (rdd.isMobile) SetShowSecuritiesGroupSettings(true);
      else SetSecuritiesSettingsRequest(value => value + 1);
    }
  };


  const [qparams, SetQparams] = useState(''); // this is used to know if the session started with passed parameter
  const [showOppNote, SetShowOppNote] = useState(false);

  // selectedNote and selectedDRID are used for updating the note for the opp
  const [selectedNote, SetSelectedNote] = useState('');
  const [selectedDRID, SetSelectedDRID] = useState('');
  const [selectedPortfolioRec, SetSelectedPortfolioRec] = useState('');

  // this is used for comparing the current security to another - by default its S&P500 index 9/9/2023

  const [compareSecurity, SetCompareSecurity] = useState([5, 'SPX', '01-01', 366]); // last 2 are start date and num days for S&p500 



  const [compareSecurityBarChartData, SetCompareSecurityBarChartData] = useState([]);
  const [compareSecurityTradeDetailData, SetCompareSecurityTradeDetailData] = useState([]);
  const [compareSecurityLongOrShort, SetCompareSecurityLongOrShort] = useState('long');

  const [securityBHstats, SetSecurityBHstats] = useState([]);

  const [reverseDateSelected, SetReverseDateSelected] = useState(false); // this flag is used by consolidatedSeasonalChart to set a better initial date for the reversed chart

  // this used for the start date and end date of the trend chart
  // its initially set to the current opportunity start date - 14 days
  // if date range is reversed its again set to the reversed opportunity start date - 14
  // it does not   
  const [trendChartStartDate, SetTrendChartStartDateState] = useState('') // this used for the start date and end date of the trend chart
  // Paired with SetStartDate: never later than the limit minus the trend gap (analyticsYear.js).
  const SetTrendChartStartDate = useCallback((value) => {
    if (typeof value === 'function') {
      SetTrendChartStartDateState((prev) => clampTrendStartToAnalyticsLimit(value(prev), trend_chart_left_gap_days))
      return
    }
    SetTrendChartStartDateState(clampTrendStartToAnalyticsLimit(value, trend_chart_left_gap_days))
  }, [])

  const [initialWindowNum, SetInitialWindowNum] = useState(() => {
    let bottomWindowNumber = getCookie('WindowNumber');

    let queryString = window.location.search;
    if (queryString.length > 0 && queryString !== '?set=on') {
      const requestedView = new URLSearchParams(queryString).get('view');
      // MCP evidence links should land on the seasonal Trend Chart (slide 1).
      // Existing article/report links keep their historical price-chart default.
      bottomWindowNumber = requestedView === 'evidence' || requestedView === 'trend' ? 0 : 2;
    }

    if (bottomWindowNumber === null) return "1";
    return bottomWindowNumber;
  });

  // trim year is used to trim the oldest years for special years like odd, even, PE, PE1, PE2, PE3 - 
  // trimyear only effects those special years, regular years has no change by trim year
  const [trimYear, SetTrimYear] = useState(0); // used for setting the oldest year cut off - useful for cutting the 1928 ... in 95 year PE3 SPX for example

  const [autoTradePortfolioMonth, SetAutoTradePortfolioMonth] = useState('');

  // this is an array of display switches.  before everytime I created a new dialog I declared a new variable - now let's just use this as an array 11/18/2023
  // [0] = populate_portfolio dialog
  const [showPopulatePortfolio, SetShowPopulatePortfolio] = useState(false);
  const [showAutoTrade, SetShowAutoTrade] = useState(false);
  const [showTradeReport, SetShowTradeReport] = useState(false);

  const [showTradeInstrumentReport, SetShowTradeInstrumentReport] = useState(false);
  const [tradeInstrumentReportDict, SetTradeInstrumentReportDict] = useState({});

  const [showSR2, SetShowSR2] = useState(false); // this is to control the configuration of oppTable that display 2 additional columns for AP2 and SR2
  const [shortDates, SetShortDates] = useState(() => {
    const persisted = lsGet('tw_short_dates');
    return persisted === true || persisted === '1';
  });

  const [switchStreamingQuotes, SetSwitchStreamingQuotes] = useState(true); // this is to switch streaming quotes on and off
  const [switchStreamingAccount, SetSwitchStreamingAccount] = useState(true); // this is to switch streaming account on and off

  const [showWatermark, SetShowWatermark] = useState(false); // this is to show the watermark on the chart
  const [downloadImageName, SetDownloadImageName] = useState('initial.jpg');

  const taraPanelLayout = hasTaraPanelLayout({
    isMobile: rdd.isMobile,
    isTablet: rdd.isTablet,
    width: browserW,
    height: browserH,
  });
  const [showChatbot, SetShowChatbot] = useState(() => (
    resolveChatbotOpen(lsGet(CHATBOT_OPEN_KEY, null))
  ));
  const [chatbotEnabled, SetChatbotEnabled] = useState(false);
  const [chatbotIconBlink, SetChatbotIconBlink] = useState(false);
  const [chatbotPendingTip, SetChatbotPendingTip] = useState(null);
  const [chatbotPrefill, SetChatbotPrefill] = useState(null); // home-page "ask Tara" question to auto-send (desktop)
  const [studyRequest, SetStudyRequest] = useState(null); // Tara -> Ask a Question handoff: { text, id }
  const [timingRequest, SetTimingRequest] = useState(null); // Tara -> Timing Check: { body, id }
  const [activeAnalysisReport, SetActiveAnalysisReport] = useState(null);
  const [taraReportExplainRequest, SetTaraReportExplainRequest] = useState(null);
  // Phones: Tara opens as a sheet over the opportunity table (portrait) or as a side
  // panel (landscape). Separate from showChatbot so a phone never opens Tara on load or
  // overwrites the desktop choice.
  // A rotation reloads the page (refreshPage below). Tara's open panel and conversation
  // are handed across that one reload, for the same signed-in user only
  // (taraRotationHandoff.js); the phone Chatbot picks the conversation up when it mounts.
  const taraAfterRotationRef = useRef(undefined);
  if (taraAfterRotationRef.current === undefined) {
    const handed = rdd.isMobile ? takeTaraAfterReload(window.current_user_id) : null;
    taraAfterRotationRef.current = handed;
    holdRestoredTaraChat(handed ? handed.chat : null);
  }
  const [taraSheetOpen, SetTaraSheetOpen] = useState(() => !!(taraAfterRotationRef.current && taraAfterRotationRef.current.open));
  const taraSheetOpenRef = useRef(taraSheetOpen);
  taraSheetOpenRef.current = taraSheetOpen;
  // Tara actions are transactions, not setter calls. SeasonalBarChart is the
  // authority that marks chart-backed actions successful after ChartData4
  // returns current, non-empty data for this exact request key.
  const [taraActionState, SetTaraActionState] = useState(null);
  const [viewerDataState, SetViewerDataState] = useState({
    status: 'idle',
    request_key: '',
    view: null,
    data_points: 0,
    reason: '',
    source_states: {},
    source_points: {},
  });
  const [taraLoadGeneration, SetTaraLoadGeneration] = useState(0);
  const [taraBottomSlideRequest, SetTaraBottomSlideRequest] = useState(null);
  const [taraBottomSlideApplied, SetTaraBottomSlideApplied] = useState(null);
  const taraAbortersRef = useRef(createTaraLoadAborters());
  const chatbotTipTimerRef = useRef(null);
  const queryStringLoadedRef = useRef(false);
  const [queryStringApplied, SetQueryStringApplied] = useState(() => {
    const params = new URLSearchParams(window.location.search);
    return !params.has('o') && !params.has(NAMED_PERIOD_PARAM);
  });
  const [linkedPattern, SetLinkedPattern] = useState(null);
  // Named period mode (TW-TASK-0043, namedPeriod.js): { id } while on. Market, symbol,
  // years and PE filter stay the viewer's ordinary state. namedPeriodData = the loaded
  // response's { period, trend, request } (header + trading-day trend chart).
  const [namedPeriod, SetNamedPeriod] = useState(null);
  const [namedPeriodData, SetNamedPeriodData] = useState(null);
  const namedPeriodReturnRef = useRef(null);  // the normal pattern Exit goes back to
  const namedPeriodAnchorRef = useRef(null);  // start date / days / year when named mode began
  const enterNamedPeriodRef = useRef(null);
  const exitNamedPeriodRef = useRef(null);
  const askHandledRef = useRef(false);  // one-shot guard for home-page ?ask= deep-link
  const arrivedViaPatternLink = useRef((() => {
    // ?analytics_year=YYYY alone is a dataset choice, not a pattern link.
    const params = new URLSearchParams(window.location.search);
    params.delete('analytics_year');
    const rest = params.toString();
    return rest.length > 0 && rest !== 'set=on';
  })());
  const historyInitialized = useRef(false);  // true after first URL is written
  const isPopstateNav = useRef(false);       // true when navigating via back/forward
  const prevPatternKey = useRef('');          // tracks symbol|startDate to detect deliberate changes
  const companyReqRef = useRef(0);            // ordering guard: only the LATEST NameFromTicker response may SetCompany
  const loginInFlightRef = useRef(false);     // prevents the /login effect from double-firing (SetLoggedinUser re-runs it while token is still '')
  // Once an explicit opp-table selection (market, years, or minimum winning
  // years) owns the state, later token/bootstrap reruns must not restore an
  // older cookie/default over it.
  const oppYearsSelectionOwnedRef = useRef(false);

  // Used to manually trigger a refresh of the useEffect below.
  // Every time we increment refreshKey, the effect re-runs.
  // This is useful when external actions need to force a re-load or re-fetch,
  // even if dependencies haven't naturally changed.
  const [refreshKey, SetRefreshKey] = useState(0);

  const [showArticlePublish, SetShowArticlePublish] = useState(false);

  // Onboarding (new-user trial experience)
  const [convCard, setConvCard] = useState(null); // null=hidden | {nonConverter:bool}
  const [subWelcome, setSubWelcome] = useState(null); // {tier, event} for the subscription welcome modal | null
  const [askBanner, setAskBanner] = useState(false); // homepage "ask Tara" arrival banner
  const prevSecurityRef = useRef(null); // skip the default market in onboarding telemetry

  const [PEselected, SetPEselected] = useState('cons');

  const [UITheme, SetUITheme] = useState(() => localStorage.getItem('UITheme') || 'dark');

  const [backgroundColor, SetBackgroundColor] = useState(() => (localStorage.getItem('UITheme') || 'dark') === 'dark' ? DarkBGColor : LightBGColor)

  useEffect(() => {
    lsSet(CHATBOT_OPEN_KEY, showChatbot);
  }, [showChatbot]);

  // Force dark mode on mobile (non-tablet-landscape) - no toggle available
  useEffect(() => {
    if (rdd.isMobile && !(rdd.isTablet && window.innerWidth > window.innerHeight)) {
      SetUITheme('dark');
      SetBackgroundColor(DarkBGColor);
    }
  }, []);

  // ########################################################################################################################################################
  // #################################################################### End Declerations ##################################################################
  // ########################################################################################################################################################

  //--------create list for day of the month selectbox 4/30/2022-----------------------------------------------------------------------------------------------

  const dayOfMonthList = (m) => {

    // now create SetDaysOfMonthList  4/30/2022
    // get current opp_date before increment 
    // let monthNum = 0;
    let lastDayOfMonth = '';
    for (let i = 0; i < monthsOptionsList.length; i++) {
      if (monthsOptionsList[i]['label'] === m) {
        lastDayOfMonth = parseInt(monthsOptionsList[i]['range'][1].split('-')[1]) // get last day from common

        // console.log('found=',monthsOptionsList[i]['label'] , oppTableMonth)
        break;

      }
    }

    // console.log('lastDayOfMonth=', lastDayOfMonth, props.oppTableMonth)


    // console.log('xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx',process.env.REACT_APP_HELP_VIDEOS)

    let tmp = []

    for (let i = 1; i <= lastDayOfMonth; i++) {
      tmp.push({ id: i, value: i.toString(), label: i.toString() })
    }
    SetDaysOfMonthList(tmp) // 4/30/2022 for use with day of the month pulldown
  }


  //-------------------------------------------------------------------------------------------------------
  // Get saved oppTable years/pyears for a security group, falling back to Common.js defaults
  // Resolution: global default -> per-market override -> cookie. PE mode uses
  // a separate global default ([6,6]), separate override dict, and a separate
  // cookie slot so PE and cons selections persist independently. This is the
  // ONLY source of the years value on a market switch - the SeasonalBarChart
  // "max years" computation must never silently rewrite it (that produced the
  // jump-to-4 / empty-chart bug).
  const getOppYearsForGroup = (groupName, peMode = false) => {
    let [y1, y2] = peMode ? [...default_years_pe] : [10, 10];
    const overrideDict = peMode ? securities_groups_default_years_pe : securities_groups_default_years;
    if (groupName in overrideDict) {
      [y1, y2] = overrideDict[groupName];
    }
    const cookieKey = peMode ? 'oppYearsPerGroupPE' : 'oppYearsPerGroup';
    try {
      const saved = JSON.parse(getCookie(cookieKey) || '{}');
      if (saved[groupName]) {
        [y1, y2] = saved[groupName];
      }
    } catch (e) { }
    return [y1, y2];
  }

  const saveOppYearsForGroup = (groupName, y1, y2, peMode = false) => {
    const cookieKey = peMode ? 'oppYearsPerGroupPE' : 'oppYearsPerGroup';
    // Clamp min-profitable-years (y2) to the lookback window (y1). The Years
    // dropdown handler saves [newYears, currentPartialYears], so lowering Years
    // below a previously-set partial-years would otherwise persist an invalid
    // pair (e.g. [15,18]) for which no Monthly_Opp_<month>_<y1>_<y2> dataset
    // exists - the appserver then returns its -1 sentinel and the opp table
    // shows "Data temporarily unavailable".
    if (Number.isFinite(y1) && Number.isFinite(y2) && y2 > y1) y2 = y1;
    let saved = {};
    try { saved = JSON.parse(getCookie(cookieKey) || '{}'); } catch (e) { }
    saved[groupName] = [y1, y2];
    setCookie(cookieKey, JSON.stringify(saved), 300);
  }

  //-------------------------------------------------------------------------------------------------------

  //- increment decrement or set date to a new number - returns true if number has changed - otherwise false
  const incdecDay = (incnum, newnum) => {

    // get current opp_date before increment 
    var monthNum = 0;
    for (let i = 0; i < monthsOptionsList.length; i++) {
      if (monthsOptionsList[i]['label'] === oppTableMonth) {
        monthNum = monthsOptionsList[i]['id']; break;
      }
    }

    var tmp_dayOfTheMonth = parseInt(dayOfTheMonth)
    tmp_dayOfTheMonth = (tmp_dayOfTheMonth < 10 ? '0' : '') + tmp_dayOfTheMonth.toString()

    // console.log('dayofthemonth=', dayOfTheMonth, typeof (dayOfTheMonth))

    var opp_date = getAnalyticsTodayDate().substring(0, 4) + '-' + (monthNum < 10 ? '0' : '') + monthNum.toString() + '-' + tmp_dayOfTheMonth;
    var new_opp_date = incrementDate(opp_date, incnum)

    // Frozen release: the + button stops on the last valid entry date. (monthNum above is the
    // offset select id, so build the real table date from the month's position.)
    {
      const realMonth = monthsOptionsList.findIndex((m) => m.label === oppTableMonth || m.value === oppTableMonth) + 1
      const tableDate = getAnalyticsTodayDate().substring(0, 4) + '-' + (realMonth < 10 ? '0' : '') + realMonth
        + '-' + tmp_dayOfTheMonth
      const target = incnum !== 0 ? incrementDate(tableDate, incnum)
        : tableDate.substring(0, 8) + (parseInt(newnum) < 10 ? '0' : '') + parseInt(newnum)
      if (isPastAnalyticsLimit(target)) return false;
    }


    if (userDateRange.length === 2) { // this user has restrictions currenlty due to free registered.  
      if (new_opp_date < userDateRange[0] || new_opp_date > userDateRange[1]) {
        // this user does not have access to dates beyond userDateRange.  Show message
        // console.log('false')
        return false;
      }
    }

    // check if + or - was clicked at the first day or last days of the month
    // where month and day should change - change day and month for continuity
    if (opp_date.substring(5, 7) !== new_opp_date.substring(5, 7)) {

      var new_month_num = new_opp_date.substring(5, 7)
      new_month_num = parseInt(new_month_num)

      var newMonth = monthsOptionsList[new_month_num - 1].value
      var newDay = new_opp_date.substring(8, 10)

      SetDayOfTheMonth(parseInt(newDay))
      SetOppTableMonth(newMonth)
      dayOfMonthList(newMonth)  // 4/30/2022 - this is to create day of the month selectbox for opptable
      return true
    }


    let d = parseInt(dayOfTheMonth) // currently set dayofthemonth


    let orig_num = d;
    if (incnum !== 0) {
      d += incnum;
    }
    else {
      d = newnum
    }

    monthNum = 0;
    let range = []
    for (let i = 0; i < monthsOptionsList.length; i++) {
      if (monthsOptionsList[i]['label'] === oppTableMonth) {
        monthNum = monthsOptionsList[i]['id'];
        range = monthsOptionsList[i]['range']
        break;
      }
    }

    let maxMonthNum = parseInt(range[1].substring(3, 5))



    if (d > 0 && d <= maxMonthNum) {
      SetDayOfTheMonth(d)

      return true;
    }
    else {
      SetDayOfTheMonth(orig_num)
      return false;
    }
  }
  //---------------------------------------------------------------
  // this is event handler for increment and decrement of the day of the month 
  const dayIncrement = () => { // num should be 1 or -1


    if (loggedinUser === '0' || (wpUserLevels.length === 1 && wpUserLevels[0] === '1')) {  // removing the 1 week allowance for registered free
      SetDialogType('free-register')
      SetInfoBoxVisible(true);
      return;
    }


    // if selected security is Free, change the oppTable date to today
    let retArray = userAccessToSelectedSecurity(securityTypeList2, selectedSecurity)
    if (retArray[0] === 'F') {
      SetDialogType('free-register')
      SetInfoBoxVisible(true);
      return;
    }




    if (incdecDay(1, 0))
      SetOpportunities([]) //clear opportunties table becaues there will be a new fetch
  }
  //---------------------------------------------------------------
  const dayDecrement = () => { // num should be 1 or -1
    if (loggedinUser === '0' || (wpUserLevels.length === 1 && wpUserLevels[0] === '1')) {  // see above
      SetDialogType('free-register')
      SetInfoBoxVisible(true);
      return;
    }

    let retArray = userAccessToSelectedSecurity(securityTypeList2, selectedSecurity)
    if (retArray[0] === 'F') {
      SetDialogType('free-register')
      SetInfoBoxVisible(true);
      return;
    }


    if (incdecDay(-1, 0))
      SetOpportunities([]) //clear opportunties table becaues there will be a new fetch
  }
  //---------------------------------------------------------------
  const handleBlurInc = (event) => {
    // console.log('blur')
    if (loggedinUser === '0') {
      SetDialogType('free-register')
      SetInfoBoxVisible(true);
      return;
    }
    // if (wpUserLevels.length == 1 && wpUserLevels[0] == '1') return; //free registered can't type and press enter

    if (incdecDay(0, event.target.value)) // set to the number that was typed in
      SetOpportunities([]) //clear opportunties table becaues there will be a new fetch
  }
  //---------------------------------------------------------------
  const handleEnterInc = (event) => {
    if (event.key === 'Enter') {
      if (loggedinUser === '0') {
        SetDialogType('free-register')
        SetInfoBoxVisible(true);
        return;
      }
      // if (wpUserLevels.length == 1 && wpUserLevels[0] == '1') return; //free registered can't type and press enter

      if (incdecDay(0, event.target.value)) // set to the number that was typed in
        SetOpportunities([]) //clear opportunties table becaues there will be a new fetch
    }
  }
  //---------------------------------------------------------------
  const handleDayChange = (event) => {


    if (loggedinUser === '0') {
      SetDialogType('free-register')
      SetInfoBoxVisible(true);
      return;
    }
    if (wpUserLevels.length === 1 && wpUserLevels[0] === '1') return; //free registered can't type and press enter

    let retArray = userAccessToSelectedSecurity(securityTypeList2, selectedSecurity)
    if (retArray[0] === 'F') {
      SetDialogType('free-register')
      SetInfoBoxVisible(true);
      return;
    }

    if (incdecDay(0, event.target.value)) // set to the number that was typed in
      SetOpportunities([]) //clear opportunties table becaues there will be a new fetch
  }
  //---------------------------------------------------------------
  // switchMarket: the plain market-switch cascade, extracted verbatim from
  // selectboxChanged's securityTypeList 'else' branch so it can be reused
  // programmatically (cross-market symbol auto-switch). marketDisplayName is
  // the securities-group DISPLAY NAME (what selectedSecurity holds and
  // getSelectedIDFromSecuritiesList2 matches on). Does NOT gate access -
  // callers must switch only to an ENTITLED market.
  //---------------------------------------------------------------
  const switchMarket = (marketDisplayName) => {
    oppYearsSelectionOwnedRef.current = true;
    SetShowActiveOpps(false);
    const [y1, y2] = getOppYearsForGroup(marketDisplayName, showPEOpps);
    const sameGroup = marketDisplayName === selectedSecurity;
    SetSelectedSecurity(marketDisplayName);
    SetActiveWatchlistFilter(null);
    let retArray = userAccessToSelectedSecurity(securityTypeList2, marketDisplayName);
    SetOppTableYears(-1);
    SetOppTablePartialYears(-1);
    if (!sameGroup) {
      SetYearsMetaData([]);
      SetYearsMetaDataPE([]);
    }
    SetOppTableYears(-1);
    SetConsolidatedSeasonalData([]);
    SetSymbol('');
    if (retArray[0] === 'F') { // free market -> opp table pinned to today
      const nyToday = getAnalyticsTodayDate(); // market today, same clock as the server lock
      const nyMonth = monthsOptionsList[Number(nyToday.substring(5, 7)) - 1]['value'];
      SetOppTableMonth(nyMonth);
      dayOfMonthList(nyMonth);
      SetDayOfTheMonth(String(Number(nyToday.substring(8, 10))));
    }
    SetOppTableYears(y1.toString());
    SetOppTablePartialYears(y2.toString());
    SetSeasonalYears(y1.toString());
    setCookie('selectedSecurity', marketDisplayName, 300);
    SetLastPrice(['', 0]);
    SetSymbol('');
    SetSeasonalBarChartData([]);
    SetTradeDetailData([]);
    SetConsolidatedSeasonalData([]);
    SetMaxYearsConsolidatedSeasonalData([]);
    SetCompareSecurityBarChartData([]);
    SetCompany('');
    SetLineChartYear(0);
    SetRowIndexClicked(-1);
    if (window.location.search.length > 0) {
      historyReplace(null, '', window.location.pathname);
      queryStringLoadedRef.current = true;
      SetQueryStringApplied(true);
      historyInitialized.current = false;
    }
    SetOpportunities([]); // clear opp table; a new fetch follows for the new market
  };

  const marketIdForName = useMemo(() => (marketDisplayName) => {
    const match = Object.entries(resourceObj || {})
      .find(([, name]) => name === marketDisplayName);
    return match ? String(match[0]) : '';
  }, [resourceObj]);

  //-------------------------------------------------------------------------------
  // Named period mode (TW-TASK-0043). The one entry point for links, back/forward and
  // (phase 3) Tara's set_view: enterNamedPeriod({ id, market, symbol, years }).
  // Missing market/symbol = the period's default (S&P 500, SPX); missing years = the
  // viewer's own default for that market. Returns false when the request is invalid.
  //-------------------------------------------------------------------------------
  const enterNamedPeriod = (request) => {
    const currentMarket = marketIdForName(selectedSecurity);
    const plan = planEnterNamedPeriod(request, {
      namedPeriod, market: currentMarket, symbol, startDate, daysOut,
      seasonalYears, PEselected, trendChartStartDate,
    });
    if (!plan) return false;
    const marketName = resourceObj[plan.view.market];
    if (!marketName) return false;
    // The same named view picked again: nothing to load. Clearing the charts here left
    // them blank with "Loading..." because no fetch key changes (owner 2026-12-18).
    if (isSameNamedView(plan, { namedPeriod, market: currentMarket, symbol, seasonalYears, PEselected })) return true;
    // A calendar period ("sell in May") is an ordinary date range (owner 2026-12-11): no
    // named mode, no banner, and nothing disappears when the user moves on. A lead-in
    // condition still needs named mode because it filters the seasons.
    if (isCalendarNamedPeriod(plan.namedPeriod.id) && !plan.namedPeriod.leadIn) {
      const range = calendarPeriodWindow(plan.namedPeriod.id, getAnalyticsTodayDate());
      if (!range) return false;
      if (namedPeriod) exitNamedPeriod({ restore: false });
      ReactDOM.unstable_batchedUpdates(() => {
        if (marketName !== selectedSecurity) {
          switchMarket(marketName);
          setCookie('selectedSecurity', marketName, 300);
        }
        if (plan.view.symbol !== symbol) {
          companyReqRef.current += 1;
          SetCompany('');
          SetLastPrice(['', 0]);
        }
        SetSymbol(plan.view.symbol);
        if (plan.view.years) {
          SetSeasonalYears(plan.view.years);
          SetPEselected(plan.view.pe);
        }
        SetLinkedPattern(null);
        SetRowIndexClicked(-1);
        SetMonthsAndQtrs('Months & Qtrs');
        SetJanDecDateRange(false);
        // Same rule as the Presets menu: an unchanged start date is not set again, or
        // the trend chart blanks.
        if (range.startDate !== startDate) {
          SetTrendChartStartDate(incrementDate(range.startDate, -trend_chart_left_gap_days));
          SetStartDate(range.startDate);
          SetConsolidatedSeasonalData([]);
        }
        SetDaysOut(range.daysOut);
      });
      return true;
    }
    ReactDOM.unstable_batchedUpdates(() => {
      if (!plan.keepReturnTo) namedPeriodReturnRef.current = plan.returnTo;
      namedPeriodAnchorRef.current = { startDate, daysOut: String(daysOut), analyticsYear };
      if (marketName !== selectedSecurity) {
        switchMarket(marketName);
        setCookie('selectedSecurity', marketName, 300);
      }
      if (plan.view.symbol !== symbol) {
        companyReqRef.current += 1;
        SetCompany('');
        SetLastPrice(['', 0]);
      }
      SetSymbol(plan.view.symbol);
      if (plan.view.years) {
        SetSeasonalYears(plan.view.years);
        SetPEselected(plan.view.pe);
      }
      SetLinkedPattern(null);
      SetRowIndexClicked(-1);
      SetSeasonalBarChartData([]);
      SetTradeDetailData([]);
      SetConsolidatedSeasonalData([]);
      SetMaxYearsConsolidatedSeasonalData([]);
      SetLineChartYear(0);
      SetNamedPeriodData(null);
      SetNamedPeriod(plan.namedPeriod);
    });
    return true;
  };

  // Leave named mode. restore (default): back to the pattern that was open before, or the
  // normal viewer on the current market/symbol. { restore: false }: another pattern is
  // being loaded by the caller (opportunity row, Tara, Best Waves, back/forward).
  const exitNamedPeriod = (options = {}) => {
    if (!namedPeriod) return;
    const plan = planExitNamedPeriod(namedPeriodReturnRef.current, options);
    namedPeriodReturnRef.current = null;
    namedPeriodAnchorRef.current = null;
    ReactDOM.unstable_batchedUpdates(() => {
      SetNamedPeriod(plan.namedPeriod);
      SetNamedPeriodData(null);
      SetSeasonalBarChartData([]);
      SetTradeDetailData([]);
      SetLineChartYear(0);
      const back = plan.restoreView;
      if (back) {
        const marketName = resourceObj[back.market];
        if (marketName && marketName !== selectedSecurity) {
          switchMarket(marketName);
          setCookie('selectedSecurity', marketName, 300);
        }
        SetSymbol(back.symbol);
        SetStartDate(back.startDate);
        SetDaysOut(back.daysOut);
        SetSeasonalYears(back.seasonalYears);
        SetPEselected(back.PEselected);
        SetMonthsAndQtrs('Months & Qtrs');
        SetTrendChartStartDate(back.trendChartStartDate || incrementDate(back.startDate, -trend_chart_left_gap_days));
      }
    });
  };
  enterNamedPeriodRef.current = enterNamedPeriod;
  exitNamedPeriodRef.current = exitNamedPeriod;

  // Any start-date or days change while named mode is on is a normal pattern being loaded
  // (portfolio, report, Best Waves, ...): named mode ends. Named mode itself never moves
  // them; an analytics-year switch does and is not a pattern load.
  useEffect(() => {
    const anchor = namedPeriodAnchorRef.current;
    if (!namedPeriod || !anchor) return;
    if (anchor.analyticsYear !== analyticsYear) {
      namedPeriodAnchorRef.current = { startDate, daysOut: String(daysOut), analyticsYear };
      return;
    }
    if (anchor.startDate !== startDate || anchor.daysOut !== String(daysOut)) {
      exitNamedPeriod({ restore: false });
    }
  }, [startDate, daysOut, analyticsYear, namedPeriod]); // eslint-disable-line react-hooks/exhaustive-deps

  // requestKey scopes both calls to one transaction's own loads - see
  // taraLoadAborters.js for why the generation alone is not specific enough.
  const registerTaraLoadAbort = useCallback((generation, abortLoad, requestKey) => (
    taraAbortersRef.current.register(generation, abortLoad, requestKey)
  ), []);

  const cancelTaraLoadGeneration = useCallback((generation, requestKey) => {
    taraAbortersRef.current.cancel(generation, requestKey);
  }, []);

  // Accept and apply a server-validated Tara transaction. This function
  // returns "accepted", never "loaded"; SeasonalBarChart owns that terminal
  // decision after the exact ChartData4 request succeeds.
  const selectPublishedList = (pl) => {
        const parentGroupName = resourceObj[pl.resource_id] || '';

        oppYearsSelectionOwnedRef.current = true;
        SetShowActiveOpps(false);
        SetSelectedSecurity(parentGroupName);

        SetActiveWatchlistFilter({
          name: pl.name,
          resourceId: pl.resource_id,
          parentGroupName: parentGroupName,
          symbols: new Set(pl.symbols || [])
        });

        oppYearsSelectionOwnedRef.current = true;
        const [y1, y2] = getOppYearsForGroup(parentGroupName, showPEOpps);

        SetOppTableYears(-1);
        SetOppTablePartialYears(-1);
        SetConsolidatedSeasonalData([]);
        SetSymbol('');
        SetOppTableYears(y1.toString());
        SetOppTablePartialYears(y2.toString());
        setCookie('selectedSecurity', parentGroupName, 300);
        SetLastPrice(['', 0]);
        SetSeasonalBarChartData([]);
        SetLineChartYear(0);
        SetOpportunities([]);

        // Clear querystring so stale pattern URL doesn't snap back to the old group
        if (window.location.search.length > 0) {
          historyReplace(null, '', window.location.pathname);
          queryStringLoadedRef.current = true;
          SetQueryStringApplied(true);
          historyInitialized.current = false;
        }

  };

  // Tara's named-period view (TW-TASK-0043 phase 3): enter named mode through the one entry
  // point. The transaction waits for the /NamedPeriod response alone (named mode does not
  // fetch ChartData4 or the trend): SeasonalBarChart confirms it with the response echo
  // (period_id, market, symbol) and reports it as the 'primary' source.
  const beginTaraNamedPeriodAction = (requested, merged, normalizedTurnId, audit) => {
    const plan = planTaraNamedPeriodAction(requested, { seasonalYears });
    if (!plan) return { ok: false, reason: 'invalid_view_spec', audit };
    const nextLoadGeneration = taraLoadGeneration + 1;
    const transaction = {
      turn_id: normalizedTurnId,
      action_ids: merged.actionIds,
      action_proofs: merged.actionProofs,
      requested_spec: requested,
      target: plan.target,
      request_key: taraViewKey(plan.target),
      requires_chart_data: true,
      load_generation: nextLoadGeneration,
      required_sources: ['primary'],
      source_states: {},
      source_points: {},
      status: 'loading',
      chart_started: false,
      reason: '',
      started_at: Date.now(),
      finished_at: null,
      observed_view: null,
    };
    let entered = false;
    ReactDOM.unstable_batchedUpdates(() => {
      entered = enterNamedPeriod(plan.enter);
      if (!entered) return;
      SetViewerDataState({
        status: 'loading',
        request_key: transaction.request_key,
        load_generation: nextLoadGeneration,
        source: 'primary',
        view: plan.target,
        data_points: 0,
        reason: '',
        source_states: {},
        source_points: {},
      });
      SetTaraLoadGeneration(nextLoadGeneration);
      SetTaraActionState(transaction);
      // An identical repeat request is still a real new /NamedPeriod fetch.
      SetRefreshKey(prev => prev + 1);
    });
    if (!entered) return { ok: false, reason: 'unknown_or_unavailable_market', audit };
    return { ok: true, transaction };
  };

  const beginTaraViewAction = async (actions, turnId) => {
    const normalizedTurnId = typeof turnId === 'string' ? turnId.toLowerCase() : '';
    if (
      !/^[a-f0-9]{32}$/.test(normalizedTurnId)
      || !Array.isArray(actions)
      || actions.some(action => String(action?.turn_id || '').toLowerCase() !== normalizedTurnId)
    ) {
      return { ok: false, reason: 'invalid_action_turn' };
    }
    const merged = mergeTaraViewActions(actions);
    if (!merged.ok) return { ok: false, reason: merged.reason };
    const audit = {
      turn_id: normalizedTurnId,
      action_ids: merged.actionIds,
      action_proofs: merged.actionProofs,
    };

    const requested = merged.spec;
    if (requested.named_period) return beginTaraNamedPeriodAction(requested, merged, normalizedTurnId, audit);
    let requestedList = null;
    if (requested.published_list) {
      // Refresh the authenticated catalog, including revocations since this tab opened.
      try {
        const asURL = appserverURL();
        const [catalogResponse, prefsResponse] = await Promise.all([
          twFetch(`${asURL}/get_published_lists?token=${token}`),
          twFetch(`${asURL}/get_securities_prefs?token=${token}`),
        ]);
        if (!catalogResponse.ok || !prefsResponse.ok) throw new Error('list_catalog_unavailable');
        const catalog = await catalogResponse.json();
        const prefs = (await prefsResponse.json()).securities_prefs;
        const candidates = (catalog.published_lists || []).filter(pl => pl.name === requested.published_list);
        if (candidates.length !== 1) throw new Error('list_unavailable');
        requestedList = candidates[0];
        if (requestedList.enabled === false || String(requestedList.resource_id) !== requested.market
          || !Array.isArray(requestedList.symbols) || !requestedList.symbols.length
          || !securityTypeList.some(item => item.value === resourceObj[requested.market])) {
          throw new Error('list_unavailable');
        }
        if (!prefs || !Array.isArray(prefs.enabled_published) || !Array.isArray(prefs.hidden_groups)) {
          throw new Error('list_preferences_unavailable');
        }
        const updatedPrefs = { ...prefs, enabled_published: [...new Set([...prefs.enabled_published, requestedList.name])],
          hidden_published: (prefs.hidden_published || []).filter(name => name !== requestedList.name) };
        const saved = await twFetch(`${asURL}/set_securities_prefs?token=${token}`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(updatedPrefs),
        });
        if (!saved.ok) throw new Error('list_preferences_unavailable');
        const savedPrefs = (await saved.json()).securities_prefs;
        if (!savedPrefs?.enabled_published?.includes(requestedList.name) || savedPrefs?.hidden_published?.includes(requestedList.name)) throw new Error('list_preferences_unavailable');
        SetPublishedLists(catalog.published_lists);
        SetSecuritiesPrefs(savedPrefs);
      } catch (error) {
        return { ok: false, reason: 'published_list_unavailable', audit };
      }
    }
    const currentMarket = marketIdForName(selectedSecurity);
    const targetMarket = requested.market || currentMarket;
    const targetMarketName = targetMarket ? resourceObj?.[parseInt(targetMarket, 10)] : selectedSecurity;
    if (requested.market && !targetMarketName) {
      return { ok: false, reason: 'unknown_or_unavailable_market', audit };
    }

    const changingMarket = Boolean(
      requested.market && targetMarketName !== selectedSecurity
    );
    const changingSymbol = Boolean(
      requested.symbol
      && (
        requested.symbol !== String(symbol || '').toUpperCase()
        || changingMarket
      )
    );
    if (
      changingSymbol
      && (!requested.entry_date || !Number.isInteger(requested.days_out))
    ) {
      return { ok: false, reason: 'new_symbol_requires_resolved_setup', audit };
    }

    let targetYears = requested.years || parseInt(seasonalYears, 10);
    if (changingMarket && !requested.years) {
      const defaults = getOppYearsForGroup(targetMarketName, showPEOpps);
      targetYears = parseInt(defaults[0], 10);
    }
    const target = {
      market: targetMarket,
      symbol: requested.symbol || (
        (changingMarket || requestedList) ? '' : String(symbol || '').toUpperCase()
      ),
      entry_date: requested.entry_date || startDate,
      days_out: requested.days_out || parseInt(daysOut, 10),
      years: targetYears,
      pe_cycle: requested.pe_cycle || PEselected || 'cons',
      cut_off_year: Number(trimYear || 0),
    };
    if (
      target.symbol
      && (
        !target.market
        || !target.entry_date
        || !Number.isInteger(target.days_out)
        || !Number.isInteger(target.years)
      )
    ) {
      return { ok: false, reason: 'incomplete_target_view', audit };
    }

    const requiresChartData = taraActionRequiresChartData(requested, target);
    const nextLoadGeneration = requiresChartData ? taraLoadGeneration + 1 : null;
    const transaction = {
      turn_id: normalizedTurnId,
      action_ids: merged.actionIds,
      action_proofs: merged.actionProofs,
      requested_spec: requested,
      target,
      request_key: taraViewKey(target),
      requires_chart_data: requiresChartData,
      load_generation: nextLoadGeneration,
      required_sources: requiresChartData ? ['primary', 'trend'] : [],
      source_states: {},
      source_points: {},
      status: 'loading',
      chart_started: false,
      reason: '',
      started_at: Date.now(),
      finished_at: null,
      observed_view: null,
    };

    // Tara actions arrive inside a Promise callback. React 17 does not batch
    // those updates automatically, so without this boundary the chart effects
    // can observe a new symbol/date alongside an older trend-chart start.
    ReactDOM.unstable_batchedUpdates(() => {
      // A Tara view is a normal pattern: it ends named period mode (phase 3 adds a
      // named_period field that calls enterNamedPeriod instead).
      if (requiresChartData && namedPeriod) exitNamedPeriod({ restore: false });
      if (requiresChartData) {
        // Invalidate data surfaces only when this transaction actually requests
        // chart data. A redundant market-only action must not blank the viewer.
        SetSeasonalBarChartData([]);
        SetTradeDetailData([]);
        SetConsolidatedSeasonalData([]);
        SetMaxYearsConsolidatedSeasonalData([]);
        SetLineChartYear(0);
        SetViewerDataState({
          status: 'loading',
          request_key: transaction.request_key,
          load_generation: nextLoadGeneration,
          source: 'primary',
          view: target,
          data_points: 0,
          reason: '',
          source_states: {},
          source_points: {},
        });
        SetTaraLoadGeneration(nextLoadGeneration);
      }
      SetTaraActionState(transaction);

      if (requestedList) {
        selectPublishedList(requestedList);
      } else if (changingMarket) {
        switchMarket(targetMarketName);
      }
      if (changingSymbol) {
        companyReqRef.current += 1;
        SetCompany('');
        SetLastPrice(['', 0]);
      }
      if (requested.symbol) SetSymbol(requested.symbol);
      if (requested.entry_date) {
        SetStartDate(requested.entry_date);
        SetTrendChartStartDate(incrementDate(requested.entry_date, -trend_chart_left_gap_days));
      }
      if (requested.days_out) SetDaysOut(requested.days_out);
      if (requested.years) SetSeasonalYears(String(requested.years));
      if (requested.pe_cycle) SetPEselected(requested.pe_cycle);
      if (Object.prototype.hasOwnProperty.call(requested, 'show_mfe')) {
        setShowMFE(requested.show_mfe);
        setCookie('MFE', String(requested.show_mfe), 300);
      }
      if (Object.prototype.hasOwnProperty.call(requested, 'show_mae')) {
        setShowMAE(requested.show_mae);
        setCookie('MAE', String(requested.show_mae), 300);
      }
      if (Object.prototype.hasOwnProperty.call(requested, 'show_tooltips')) {
        SetTooltipSW(requested.show_tooltips);
      }
      if (requested.bottom_slide) {
        SetTaraBottomSlideApplied(null);
        SetTaraBottomSlideRequest({
          turn_id: normalizedTurnId,
          slide: requested.bottom_slide,
        });
      }

      if (requiresChartData) {
        // Also makes an identical same-spec "reload" a real new ChartData4
        // request instead of a no-op.
        SetRefreshKey(prev => prev + 1);
      }
    });
    return { ok: true, transaction };
  };

  const reportTaraBottomSlideApplied = useCallback((turnId, slide) => {
    if (
      typeof turnId !== 'string'
      || !/^[a-f0-9]{32}$/.test(turnId.toLowerCase())
      || !['trend_chart', 'wave_stats', 'ai_scores', 'price_chart'].includes(slide)
    ) return;
    SetTaraBottomSlideApplied({ turn_id: turnId.toLowerCase(), slide });
  }, []);

  const reportViewerDataState = (report) => {
    if (!report || typeof report !== 'object' || !report.request_key) return;
    const status = ['loading', 'succeeded', 'failed'].includes(report.status)
      ? report.status
      : 'failed';
    const next = {
      status,
      request_key: report.request_key,
      load_generation: Number.isInteger(report.load_generation)
        ? report.load_generation
        : -1,
      source: report.source === 'trend' ? 'trend' : 'primary',
      view: report.view || null,
      data_points: Number.isInteger(report.data_points) ? report.data_points : 0,
      reason: String(report.reason || '').slice(0, 160),
    };
    SetViewerDataState(prev => advanceTaraViewerDataState(prev, next));
    SetTaraActionState(prev => {
      if (!prev) return prev;
      const requested = prev.requested_spec || {};
      const observed = { ...(next.view || {}) };
      if (Object.prototype.hasOwnProperty.call(requested, 'show_mfe')) {
        observed.show_mfe = showMFE;
      }
      if (Object.prototype.hasOwnProperty.call(requested, 'show_mae')) {
        observed.show_mae = showMAE;
      }
      if (Object.prototype.hasOwnProperty.call(requested, 'show_tooltips')) {
        observed.show_tooltips = tooltipSW;
      }
      if (
        Object.prototype.hasOwnProperty.call(requested, 'bottom_slide')
        && taraBottomSlideApplied?.turn_id === prev.turn_id
      ) {
        observed.bottom_slide = taraBottomSlideApplied.slide;
      }
      const advanced = advanceTaraActionFromViewerReport(prev, { ...next, view: observed });
      if (
        advanced?.status === 'succeeded'
        && !taraRequestedSpecMatches(observed, requested)
      ) {
        return { ...advanced, status: 'loading', finished_at: null };
      }
      return advanced;
    });
  };

  // State-only actions (for example, switch the opportunity-table market with
  // no pattern loaded) can be confirmed from App state. Chart-backed actions
  // must wait for SeasonalBarChart's ChartData4 acknowledgement.
  useEffect(() => {
    if (!taraActionState || taraActionState.status !== 'loading' || taraActionState.requires_chart_data) return;
    const observed = {
      market: marketIdForName(selectedSecurity),
      published_list: activeWatchlistFilter?.name || '',
      symbol: String(symbol || '').toUpperCase(),
      entry_date: startDate,
      days_out: parseInt(daysOut, 10),
      years: parseInt(seasonalYears, 10),
      pe_cycle: PEselected || 'cons',
      cut_off_year: Number(trimYear || 0),
      show_mfe: showMFE,
      show_mae: showMAE,
      show_tooltips: tooltipSW,
      bottom_slide: (
        taraBottomSlideApplied?.turn_id === taraActionState.turn_id
          ? taraBottomSlideApplied.slide
          : ''
      ),
    };
    if (taraRequestedSpecMatches(observed, taraActionState.requested_spec)) {
      SetTaraActionState(prev => (
        prev && prev.status === 'loading'
          ? { ...prev, status: 'succeeded', finished_at: Date.now(), observed_view: observed }
          : prev
      ));
    }
  }, [
    taraActionState,
    marketIdForName,
    selectedSecurity,
    activeWatchlistFilter,
    securitiesPrefs,
    symbol,
    startDate,
    daysOut,
    seasonalYears,
    PEselected,
    trimYear,
    showMFE,
    showMAE,
    tooltipSW,
    taraBottomSlideApplied,
  ]);

  // Chart data can finish a moment before a requested state-only control
  // (for example, the lower slide) reports its applied state. Keep the
  // transaction pending until both the two chart sources and every requested
  // UI field match the signed spec.
  useEffect(() => {
    if (
      !taraActionState
      || taraActionState.status !== 'loading'
      || !taraActionState.requires_chart_data
      || !taraActionState.required_sources?.every(
        source => taraActionState.source_states?.[source] === 'succeeded'
      )
    ) return;
    const observed = {
      ...(taraActionState.observed_view || taraActionState.target || {}),
      show_mfe: showMFE,
      show_mae: showMAE,
      show_tooltips: tooltipSW,
      bottom_slide: (
        taraBottomSlideApplied?.turn_id === taraActionState.turn_id
          ? taraBottomSlideApplied.slide
          : ''
      ),
    };
    if (!taraRequestedSpecMatches(observed, taraActionState.requested_spec)) return;
    SetTaraActionState(prev => (
      prev && prev.status === 'loading'
        ? { ...prev, status: 'succeeded', finished_at: Date.now(), observed_view: observed }
        : prev
    ));
  }, [
    taraActionState,
    showMFE,
    showMAE,
    tooltipSW,
    taraBottomSlideApplied,
  ]);

  // Once the exact chart request has started, any manual change to its inputs
  // supersedes the Tara transaction immediately instead of leaving a spinner
  // until timeout or allowing a later response to cross-confirm it.
  useEffect(() => {
    if (
      !taraActionState
      || taraActionState.status !== 'loading'
      || !taraActionState.requires_chart_data
      || !taraActionState.chart_started
    ) return;
    const observed = namedPeriod
      ? namedViewSnapshot({
        id: namedPeriod.id,
        market: marketIdForName(selectedSecurity),
        symbol,
        seasonalYears,
        PEselected,
        leadIn: namedPeriod.leadIn,
        leadMonth: namedPeriod.leadMonth,
      })
      : {
        market: marketIdForName(selectedSecurity),
        symbol: String(symbol || '').toUpperCase(),
        entry_date: startDate,
        days_out: parseInt(daysOut, 10),
        years: parseInt(seasonalYears, 10),
        pe_cycle: PEselected || 'cons',
        cut_off_year: Number(trimYear || 0),
      };
    if (taraViewKey(observed) !== taraActionState.request_key) {
      SetTaraActionState(prev => (
        prev && prev.status === 'loading'
          ? {
            ...prev,
            status: 'failed',
            reason: 'view_superseded',
            finished_at: Date.now(),
            observed_view: observed,
          }
          : prev
      ));
    }
  }, [
    taraActionState,
    marketIdForName,
    selectedSecurity,
    symbol,
    startDate,
    daysOut,
    seasonalYears,
    PEselected,
    trimYear,
    namedPeriod,
  ]);

  // A missing terminal chart callback is a failure, never implied success.
  useEffect(() => {
    if (!taraActionState || taraActionState.status !== 'loading') return undefined;
    const generation = taraActionState.load_generation;
    const requestKey = taraActionState.request_key;
    const timer = setTimeout(() => {
      if (Number.isInteger(generation)) cancelTaraLoadGeneration(generation, requestKey);
      SetTaraActionState(prev => (
        prev && prev.status === 'loading'
          ? { ...prev, status: 'failed', reason: 'chart_load_timeout', finished_at: Date.now() }
          : prev
      ));
    }, TARA_ACTION_TIMEOUT_MS);
    return () => clearTimeout(timer);
  }, [taraActionState, cancelTaraLoadGeneration]);

  // A terminal failure cancels the sibling chart request too, so a late
  // response cannot populate a graph after Tara reported failure. Successful
  // transactions simply release their completed abort callbacks.
  useEffect(() => {
    if (
      !taraActionState
      || !['succeeded', 'failed'].includes(taraActionState.status)
      || !Number.isInteger(taraActionState.load_generation)
    ) return;
    if (taraActionState.status === 'failed') {
      cancelTaraLoadGeneration(
        taraActionState.load_generation,
        taraActionState.request_key,
      );
    } else {
      taraAbortersRef.current.release(taraActionState.load_generation);
    }
  }, [
    taraActionState,
    cancelTaraLoadGeneration,
  ]);

  //---------------------------------------------------------------
  // this serves oppTable selectboxes
  //---------------------------------------------------------------
  const selectboxChanged = (event) => {

    // console.log('...........event.......... selectboxchanged   ')

    if (wpUserLevels.length === 1 && wpUserLevels[0] === '1' && event.target.id !== 'filter' && event.target.id !== 'years' && event.target.id !== 'partialYears' && event.target.id !== 'securityTypeList') { //free registered
      SetDialogType('free-register')
      SetInfoBoxVisible(true);
      return;
    }

    // supressing non-loggedin users from changing the years in the opportunity table
    if (event.target.id === 'years' && loggedinUser === '0') {
      SetDialogType('free-register')
      SetInfoBoxVisible(true);
      return;
    }

    // 5/2/2024 turning off the active opps visible variable when these selectboxes change
    if (event.target.id === 'months' || event.target.id === 'day' || event.target.id === 'years' || event.target.id === 'partialYears') {
      SetShowActiveOpps(false); // 5/2/2024
    }


    if (event.target.id === 'months') {

      if (loggedinUser === '0') {
        SetDialogType('free-register')
        SetInfoBoxVisible(true);
        return;
      }

      // console.log('props.selectedSecurity=', selectedSecurity)
      // console.log('securityTypeList2=', securityTypeList2)

      // 4/13/2022 - check if the selected security is Free or Premium for this user
      let retArray = userAccessToSelectedSecurity(securityTypeList2, selectedSecurity)
      SetSelectedSecurityType(retArray[0])

      if (retArray[0] === 'F') {
        SetDialogType('free-register')
        SetInfoBoxVisible(true);
        return;
      }

      SetOppTableMonth(event.target.value)
      dayOfMonthList(event.target.value)  // 4/30/2022 - this is to create day of the month selectbox for opptable
      SetDayOfTheMonth('1')

    }
    else if (event.target.id === 'years') {

      // Years cap: an Explorer (10) / Navigator (15) picking deeper history gets an explaining
      // upgrade nudge instead of a silent server clamp. The option is also grayed in the dropdown;
      // this handler is what turns the click into the dialog (a disabled option couldn't).
      const _yrCap = maxYearsCap()
      if (_yrCap != null && parseInt(event.target.value, 10) > _yrCap) {
        SetDialogProp({ title: 'See More History', contentText: `Your plan shows ${_yrCap} years of history. Upgrade to Analyst or Strategist for the full record - decades of seasonal evidence behind every pattern.`, button1Text: 'See Plans', button2Text: 'Close', coverDivColor: 'rgb(222,222,222,0)' })
        SetDialogType('info-box')
        SetInfoBoxVisible(true)
        return
      }

      const activeMeta =
        showPEOpps && yearsMetaDataPE.length > 0
          ? yearsMetaDataPE
          : yearsMetaData
      const resolved = resolveOpportunityRecurrence(
        activeMeta,
        event.target.value,
        oppTablePartialYears,
        maxYearsCap(),
      )
      const nextYears = resolved ? resolved.years : String(event.target.value)
      const nextPartialYears = resolved ? resolved.partialYears : '-1'

      oppYearsSelectionOwnedRef.current = true
      SetOpportunities([])
      SetOppTableYears(nextYears)
      SetOppTablePartialYears(nextPartialYears)
      if (resolved) {
        saveOppYearsForGroup(
          selectedSecurity,
          parseInt(nextYears, 10),
          parseInt(nextPartialYears, 10),
          showPEOpps,
        )
      }
    }
    else if (event.target.id === 'partialYears') {
      oppYearsSelectionOwnedRef.current = true
      SetOpportunities([])
      SetOppTablePartialYears(event.target.value)
      saveOppYearsForGroup(selectedSecurity, parseInt(oppTableYears), parseInt(event.target.value), showPEOpps)
    }
    else if (event.target.id === 'day') {  // 4/30/2022 - changed day of the month to a pull down

      if (loggedinUser === '0') {
        SetDialogType('free-register')
        SetInfoBoxVisible(true);
        return;
      }

      let retArray = userAccessToSelectedSecurity(securityTypeList2, selectedSecurity)
      // the returned array consists of 3 items  
      // [0] = access type for selected security: 'F' or 'P'
      // [1] = premium access count
      // [2] = free access count
      if (retArray[0] === 'F') {
        SetDialogType('free-register')
        SetInfoBoxVisible(true);
        return;
      }

      // console.log('----------------x------------------------------',securityTypeList2)
      // console.log('selected_security=',selectedSecurity)


      SetDayOfTheMonth(event.target.value)



    }
    else if (event.target.id === 'filter') {

      if (showActiveOpps == false) { // no % filtering for active opps
        SetAppliedFilter(event.target.value)
        if (event.target.value !== 'no filter') {
          setShowMFE(true)
        }
      }
      else {
        SetDialogType('info-box');
        SetDialogProp({ title: 'Active Opportunities', contentText: 'Cannot Filter Active Opportunities!', button1Text: '', button2Text: 'Close', coverDivColor: 'rgb(222,222,222,0)' })
        SetInfoBoxVisible(true)
      }
    }


    else if (event.target.id === 'securityTypeList') {

      // Locked-market intercept (mirror of the years-cap nudge above): a locked
      // option is grayed in the dropdown; clicking it opens an upgrade dialog
      // instead of selecting it. Must run FIRST, before any SetSelectedSecurity.
      const _picked = securityTypeListCombined.find(o => o.value === event.target.value);
      if (_picked && _picked.locked) {
        // reverse-lookup the REAL resource id from the display name to pick the
        // message (resolve against resourceObj, the true id->name map).
        let _mktId = -1;
        for (const [rid, rname] of Object.entries(resourceObj || {})) {
          if (rname === event.target.value) { _mktId = parseInt(rid, 10); break; }
        }
        let _msg = 'Upgrade to see this market. It is on a higher plan.';
        if ([7, 8, 9, 16].includes(_mktId)) _msg = 'Upgrade to see futures, forex, and crypto. They are Strategist markets.';
        else if ([5, 6, 10, 12, 13].includes(_mktId)) _msg = 'Upgrade to see indices, foreign markets, and bonds. They are Strategist markets.';
        else if ([3, 4, 11].includes(_mktId)) _msg = 'Upgrade to see Russell 1000, Wilshire 5000, and ETFs. They are Analyst markets.';
        else if ([1, 2].includes(_mktId)) _msg = 'Upgrade to see NASDAQ 100 and the S&P 500. They are Navigator markets.';
        SetDialogProp({ title: 'Unlock This Market', contentText: _msg, button1Text: 'See Plans', button2Text: 'Close', coverDivColor: 'rgb(222,222,222,0)' });
        SetDialogType('info-box');
        SetInfoBoxVisible(true);
        return;
      }

      // show message to non-loggedin users to register to get more data
      if (event.target.value.includes('More..')) {
        SetDialogType('register');
        SetInfoBoxVisible(true)
      }

      // ignore separator click
      else if (event.target.value === '_sep_' || event.target.value === '_sep_pl_' || event.target.value === '_sep_locked_') {
        return;
      }

      // published list selected from securities dropdown
      else if (event.target.value.startsWith('pl:')) {
        const plName = event.target.value.slice(3);
        const pl = publishedLists.find(p => p.name === plName);
        if (!pl) return;

        selectPublishedList(pl);

        return;
      }

      // watchlist selected from securities dropdown
      else if (event.target.value.startsWith('wl:')) {
        if (loggedinUser === '0') {
          SetDialogType('free-register')
          SetInfoBoxVisible(true);
          return;
        }

        const wlName = event.target.value.slice(3);
        const wl = watchlists.find(w => w.name === wlName);
        if (!wl) return;

        // resolve the parent securities group display name from resourceObj
        const parentGroupName = resourceObj[wl.resourceId] || '';

        oppYearsSelectionOwnedRef.current = true;
        SetShowActiveOpps(false);
        SetSelectedSecurity(parentGroupName) // use real group name so all API calls resolve correctly

        // set filter immediately (without symbols) so OppTable can filter
        SetActiveWatchlistFilter({
          name: wlName,
          resourceId: wl.resourceId,
          parentGroupName: parentGroupName,
          symbols: null // will be populated after fetch
        });

        oppYearsSelectionOwnedRef.current = true;
        const [y1, y2] = getOppYearsForGroup(parentGroupName, showPEOpps);

        SetOppTableYears(-1)
        SetOppTablePartialYears(-1)
        SetConsolidatedSeasonalData([])
        SetSymbol('')

        SetOppTableYears(y1.toString())
        SetOppTablePartialYears(y2.toString())

        setCookie('selectedSecurity', parentGroupName, 300) // save the real group name

        SetLastPrice(['', 0])
        SetSymbol('')
        SetSeasonalBarChartData([])
        SetLineChartYear(0)

        // Clear querystring so stale pattern URL doesn't snap back to the old group
        if (window.location.search.length > 0) {
          historyReplace(null, '', window.location.pathname);
          queryStringLoadedRef.current = true;
          SetQueryStringApplied(true);
          historyInitialized.current = false;
        }

        // fetch watchlist items and update filter with symbols - triggers re-filter via opportunities refetch
        let asURL = appserverURL()
        twFetch(`${asURL}/get_user_watchlist_items/${wlName}?token=${token}`)
          .then(res => res.json())
          .then(data => {
            // Picking watchlist A then B before A's fetch resolves must not attach A's
            // symbols to B - only merge if the active filter is still A's (prev.name reflects
            // whichever watchlist was selected most recently, since selection sets it synchronously).
            SetActiveWatchlistFilter(prev => {
              if (!prev || prev.name !== wlName) return prev
              return { ...prev, symbols: new Set(data['watchlist_items'] || []) }
            });
            // re-trigger opp table fetch now that symbols are available
            SetOpportunities([]);
          })
          .catch(err => console.log('fetch watchlist filter items error:', err.message))

        return; // don't clear opportunities yet - will be cleared after watchlist items arrive
      }

      else {


        if (loggedinUser === '0') {
          SetDialogType('free-register')
          SetInfoBoxVisible(true);
          return;
        }

        // Cascade extracted to switchMarket() so cross-market symbol auto-switch
        // can reuse the exact same path (auto-switch === manual market select).
        switchMarket(event.target.value);

      }



    }
    SetOpportunities([]) //clear opportunties table becaues there will be a new fetch

  }

  //---------------------------------------------------------------

  // combine securities groups with watchlists and published lists, filtered by user prefs
  const securityTypeListCombined = useMemo(() => {
    if (!securityTypeList || securityTypeList.length === 0) return securityTypeList;

    // filter out hidden groups based on user prefs
    const hiddenSet = new Set(securitiesPrefs.hidden_groups || []);
    let base = securityTypeList.filter(item => !hiddenSet.has(item.value));

    // Published lists are visible by default; users may explicitly hide them.
    const hiddenPublished = securitiesPrefs.hidden_published || [];
    const plEntries = publishedLists
      .filter(pl => pl.enabled !== false && !hiddenPublished.includes(pl.name))
      .map((pl, i) => ({
        id: 8000 + i,
        value: `pl:${pl.name}`,
        label: pl.name,
        type: 'PL'
      }));

    if (plEntries.length > 0) {
      const moreIdx = base.findIndex(x => x.value === 'More...');
      const plSep = { id: 7999, value: '_sep_pl_', label: '── Published Lists ──', type: 'SEP' };
      if (moreIdx >= 0) {
        base.splice(moreIdx, 0, plSep, ...plEntries);
      } else {
        base.push(plSep, ...plEntries);
      }
    }

    // add user watchlists with addToSecurities enabled
    const wlEntries = watchlists
      .filter(w => w.addToSecurities)
      .map((w, i) => ({
        id: 9000 + i,
        value: `wl:${w.name}`,
        label: w.name,
        type: 'WL'
      }));

    if (wlEntries.length > 0) {
      const moreIdx = base.findIndex(x => x.value === 'More...');
      const separator = { id: 8999, value: '_sep_', label: '── Watchlists ──', type: 'SEP' };
      if (moreIdx >= 0) {
        base.splice(moreIdx, 0, separator, ...wlEntries);
      } else {
        base.push(separator, ...wlEntries);
      }
    }

    // Locked markets: every available resource (resourceObj is the full id->name
    // map) whose display NAME is not already an entitled row gets a grayed,
    // locked option. Clicking one opens an upgrade dialog (selectboxChanged
    // intercepts before any SetSelectedSecurity). value MUST be the display name
    // so selecting a real market still resolves. For Strategist nothing is
    // locked, so this appends nothing (no separator either).
    const entitledNames = new Set(securityTypeList.map(item => item.value));
    // id is the REAL market id: a signed report link may open one exact pattern in
    // a locked market, and every fetch resolves its market id from this list. A
    // placeholder id here made those fetches fail ("SPX is not found"). The server
    // still rejects every other request in the market (market_not_in_plan).
    const lockedEntries = Object.entries(resourceObj || {})
      .filter(([, name]) => !entitledNames.has(name))
      .map(([rid, name]) => ({
        id: parseInt(rid, 10),
        value: name,
        label: name + ' 🔒',
        type: 'P',
        locked: true
      }));

    if (lockedEntries.length > 0) {
      base.push({ id: 89999, value: '_sep_locked_', label: 'Locked Markets', type: 'SEP' }, ...lockedEntries);
    }

    return base;
  }, [securityTypeList, watchlists, publishedLists, securitiesPrefs, resourceObj]);

  // dropdown shows watchlist name when active, otherwise the real group name
  const selectedSecurityDisplay = activeWatchlistFilter
    ? (publishedLists.some(pl => pl.name === activeWatchlistFilter.name) ? `pl:${activeWatchlistFilter.name}` : `wl:${activeWatchlistFilter.name}`)
    : selectedSecurity;

  const requestTaraReportExplanation = (report) => {
    if (!report || !report.report_id) return;
    // The immutable snapshot and the command travel together, so a later
    // report cannot be explained with an earlier report's numbers.
    const snapshot = JSON.parse(JSON.stringify(report));
    SetActiveAnalysisReport(snapshot);
    SetTaraReportExplainRequest({
      request_id: `${snapshot.report_id}-${Date.now()}`,
      report_id: snapshot.report_id,
      snapshot,
      prompt: 'Explain this report in plain language.',
    });
    SetShowChatbot(true);
    SetChatbotIconBlink(false);
  };

  const linkedViewFields = {
    resource: selectedSecurity, symbol, date: startDate, days: daysOut,
    years: PEselected && PEselected !== 'cons' ? PEselected + '-' + seasonalYears : seasonalYears,
  };
  const chartDirection = linkedPatternDirection(linkedPattern, linkedViewFields);
  const sharedPatternAuth = linkedPatternShare(linkedPattern, linkedViewFields);
  //-------------------------------------------------------------------------------
  // Analytics year selector (analyticsYear.js). The installed releases come from the
  // appserver; the choice lives in the URL; switching keeps market, month/day, symbol and
  // lookback, moves the dates into the new year (Feb 29 -> Feb 28 when needed), clears the
  // old year's data and remounts the data panels (analyticsDataKey) so every request -
  // and twFetch's stale-response drop - runs against the new year.
  //-------------------------------------------------------------------------------
  useEffect(() => {
    if (!token || token.length === 0) return undefined
    let live = true
    twFetch(`${appserverURL()}/AnalyticsYears?token=${token}`)
      .then((res) => (res.ok ? res.json() : null))
      .then((info) => { if (live && info && Array.isArray(info.available_years)) SetAnalyticsYearsInfo(info) })
      .catch(() => { /* selector stays hidden; requests keep the server default */ })
    return () => { live = false }
  }, [token])

  const applyAnalyticsYear = (nextExplicit, { fromHistory = false } = {}) => {
    const next = nextExplicit ? Number(nextExplicit) : null
    if (next === analyticsYear) return
    const fromYear = effectiveAnalyticsYear
    const toYear = resolveEffectiveAnalyticsYear({ explicit: next, info: analyticsYearsInfo })
    explicitAnalyticsYearForUrls = next
    setActiveAnalyticsYear(toYear) // late responses for the old year are dropped from now on
    // The new year's entry-date limit applies to the date shift below (functional updates clamp).
    const toLimit = lastEntryDateForYear(analyticsYearsInfo, toYear)
    setActiveAnalyticsLastEntryDate(toLimit)
    const yearChanged = Boolean(fromYear && toYear && fromYear !== toYear)
    // Owner rule 2026-12-09: a year switch opens the new year at its start (first trading day
    // of January; back to the current year = today), not at the same month and day. A
    // date-locked (free) market keeps the shifted date: the server pins it to its lock date.
    const lockedMarket = userAccessToSelectedSecurity(securityTypeList2, selectedSecurity)[0] === 'F'
    const landing = yearChanged && !lockedMarket
      ? clampDateToAnalyticsLimit(yearSwitchLandingDate(toYear), toLimit) : null
    if (yearChanged && !landing && isPastAnalyticsLimit(shiftDateByYears(startDate, fromYear, toYear), toLimit)) {
      SetAnalyticsLimitNote({ requested: shiftDateByYears(startDate, fromYear, toYear), at: Date.now() })
    }
    // While a pattern is in the URL, the pattern-link effect pushes the history entry (the
    // year is part of its key). Otherwise push here so back/forward still walk the years.
    const patternOwnsHistory = historyInitialized.current && Boolean(symbol)
    if (!fromHistory && !patternOwnsHistory) {
      window.history.pushState({ twAnalyticsYear: next }, '', urlWithAnalyticsYear(window.location.href, next))
    }
    // Back/forward onto a pattern entry: the pattern popstate handler restores its dates.
    const datesRestoredByPattern = fromHistory && Boolean(window.history.state && window.history.state.tw)
    ReactDOM.unstable_batchedUpdates(() => {
      SetAnalyticsYear(next)
      if (fromYear && toYear && fromYear !== toYear) {
        if (!datesRestoredByPattern && landing) {
          SetStartDate(landing)
          SetTrendChartStartDate((d) => (d ? addDaysIso(landing, -trend_chart_left_gap_days) : d)) // keep the pair together
          const landingMonth = monthsOptionsList[Number(landing.substring(5, 7)) - 1].value
          SetOppTableMonth(landingMonth)
          dayOfMonthList(landingMonth)
          SetDayOfTheMonth(String(Number(landing.substring(8, 10))))
        } else if (!datesRestoredByPattern) {
          SetStartDate((d) => shiftDateByYears(d, fromYear, toYear))
          SetTrendChartStartDate((d) => (d ? shiftDateByYears(d, fromYear, toYear) : d)) // keep the pair together
        }
        if (!landing && String(dayOfTheMonth) === '29' && oppTableMonth === 'February') {
          const leap = (toYear % 4 === 0 && toYear % 100 !== 0) || toYear % 400 === 0
          if (!leap) SetDayOfTheMonth('28')
        }
        SetOpportunities([])
        SetActiveOpportunities([])
        SetSeasonalBarChartData([])
        SetTradeDetailData([])
        SetConsolidatedSeasonalData([])
        SetMaxYearsConsolidatedSeasonalData([])
        SetLineChartYear(0)
      }
    })
  }

  // An explicit year this server does not have: explain, then fall back to the default.
  useEffect(() => {
    if (!analyticsYearsInfo || !analyticsYear) return
    if (analyticsYearsInfo.available_years.indexOf(analyticsYear) !== -1) return
    const fallback = resolveEffectiveAnalyticsYear({ explicit: null, info: analyticsYearsInfo })
    SetDialogType('info-box')
    SetDialogProp({
      title: 'Analytics year',
      contentText: `Analytics year ${analyticsYear} is not available here. Showing ${fallback}.`,
      button1Text: '', button2Text: 'Close', coverDivColor: 'rgb(222,222,222,0)',
    })
    SetInfoBoxVisible(true)
    explicitAnalyticsYearForUrls = null
    window.history.replaceState(window.history.state, '', urlWithAnalyticsYear(window.location.href, null))
    applyAnalyticsYear(null, { fromHistory: true })
  }, [analyticsYearsInfo, analyticsYear]) // eslint-disable-line react-hooks/exhaustive-deps

  // Back/forward: the URL is the source of truth for this tab's year.
  useEffect(() => {
    const onPop = () => applyAnalyticsYear(readAnalyticsYearFromUrl(window.location.search), { fromHistory: true })
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  })

  // Opening (the release list arrives) or switching into a frozen year whose mapped table
  // day or chart start falls past the limit: land on the last valid date. A month change by
  // the user that keeps an invalid day is clamped silently.
  const prevAnalyticsLimitRef = useRef(null)
  useEffect(() => {
    const limit = analyticsLastEntryDate
    const limitChanged = prevAnalyticsLimitRef.current !== limit
    prevAnalyticsLimitRef.current = limit
    if (!limit || !effectiveAnalyticsYear) return
    const monthIndex = monthsOptionsList.findIndex((m) => m.value === oppTableMonth || m.label === oppTableMonth)
    const clamp = clampViewToAnalyticsLimit({
      startDate, trendChartStartDate, tableYear: effectiveAnalyticsYear,
      tableMonthNumber: monthIndex + 1, tableDay: parseInt(dayOfTheMonth, 10),
      gapDays: trend_chart_left_gap_days, limit,
    })
    if (!clamp.changed) return
    ReactDOM.unstable_batchedUpdates(() => {
      if (clamp.tableMonthNumber !== monthIndex + 1) {
        const month = monthsOptionsList[clamp.tableMonthNumber - 1].value
        SetOppTableMonth(month)
        dayOfMonthList(month)
      }
      if (String(clamp.tableDay) !== String(parseInt(dayOfTheMonth, 10))) SetDayOfTheMonth(String(clamp.tableDay))
      if (clamp.startDate !== startDate) SetStartDateState(clamp.startDate)
      if (clamp.trendChartStartDate !== trendChartStartDate) SetTrendChartStartDateState(clamp.trendChartStartDate)
      if (limitChanged) SetAnalyticsLimitNote({ requested: startDate, at: Date.now() })
    })
  }, [analyticsLastEntryDate, effectiveAnalyticsYear, oppTableMonth, dayOfTheMonth, startDate, trendChartStartDate]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!analyticsLimitNote || !analyticsLastEntryDate) return
    SetDialogType('info-box')
    SetDialogProp({
      title: 'Analytics year',
      contentText: analyticsLimitNoteText(effectiveAnalyticsYear, analyticsLastEntryDate),
      button1Text: '', button2Text: 'Close', coverDivColor: 'rgb(222,222,222,0)',
    })
    SetInfoBoxVisible(true)
  }, [analyticsLimitNote]) // eslint-disable-line react-hooks/exhaustive-deps

  const changeAnalyticsYear = (value) => applyAnalyticsYear(value)
  const analyticsDataKey = 'ay-' + (effectiveAnalyticsYear || nyCurrentYear())

  const chartProps = {
    analyticsYear: effectiveAnalyticsYear,
    analyticsYearsInfo,
    changeAnalyticsYear,
    analyticsDataKey,
    chartDirection,
    sharedPatternAuth,
    startDate,
    symbol,
    company,
    daysOut,
    seasonalYears,
    showMFE,
    showMAE,
    barChartExcursionStyle,
    showCurrentYearBar,
    barChartLongOrShort,
    lineChartYear,
    tradeActive,
    monthsAndQtrs,
    securityTypeList: securityTypeListCombined,
    selectedSecurity,
    selectedSecurityDisplay,
    opportunities,
    visibleOpportunities,
    oppTableMonth,
    oppTableYears,
    oppTablePartialYears,
    appliedFilter,
    rowIndexClicked,
    seasonalBarChartData,
    tradeDetailData,
    dayOfTheMonth,
    statBoxCoordinates,
    loggedinUser,
    infoBoxVisible,
    helpBoxVisible,
    tradeDate0,
    tradeDate1,
    dialogType,
    swiper,
    dialogProp,
    // allowedSymbols,
    tooltipSW,
    showToolbarTitles,
    yearsMetaData,
    yearsMetaDataPE,
    showPEOpps,
    PEOppsChecked,
    resourceObj,  //4/12/2022 - this is all resources object obtained by calling getResourcesObj API
    userFreeResources, //4/12/2022 - list of users free resource
    userPremResources, //4/12/2022 - list of users prem resource
    securityTypeList2,

    // Frozen release: no day past the last valid entry date is offered.
    daysOfMonthList: filterDaysOfMonthList(daysOfMonthList,
      monthsOptionsList.findIndex((m) => m.value === oppTableMonth || m.label === oppTableMonth) + 1,
      effectiveAnalyticsYear, analyticsLastEntryDate), // 4/30/2022 - switching day of the month to a pulldown
    analyticsLastEntryDate,
    stockScoreCurrent, // 5/17/2022 - true false - when false its historical
    exportImage, // 5/24/2022
    lastPrice, // 6/21/2022
    lastPriceIdentity,
    consolidatedSeasonalData, //7/17/2022
    maxYearsConsolidatedSeasonalData,
    maxAvailableYears,
    showMaxProjection,
    janDecDateRange, // 8/6/2022
    oppTableLength, // 8/28/2022
    videosBoxVisible, // 9/14/2022
    showGettingStartedVideo,
    reportsDashVisible, // 3/8/2023
    reportsList, // 3/10/2023
    numReportsCreated,
    numReportsAllowed,
    addGCVisible,
    googleCalendarDict,
    multiPortfolios,    // true or false - switches multi portfolio capability 
    showPortfolioSettings,
    reportsDashRect,
    showSettings,
    portfolios,
    selectedPortfolio,
    selectedPortfolioID,
    numPortfoliosAllowed,
    watchlists,
    defaultWatchlistName,
    defaultWatchlistItems,
    defaultWatchlistResourceId,
    numWatchlistsAllowed,
    numWatchlistItemsAllowed,
    showWatchlistSettings,
    showWatchlistOnFocus,
    qparams,
    showOppNote,
    selectedNote,
    selectedDRID,
    selectedPortfolioRec,
    helpEmailDisplay,
    compareSecurity, // 9/9/2023
    compareSecurityBarChartData, // 9/9/2023
    compareSecurityTradeDetailData, // 9/9/2023
    compareSecurityLongOrShort, // 9/9/2023
    initialWindowNum, // 9/26/2023
    securityBHstats, // 10/9/2023  - this is for getting the buy and hold of the current security for display
    reverseDateSelected, // used to correctly set the initial date of the reversed consolidated seasonal chart
    trendChartStartDate,
    trimYear, // this is for setting the trim year (oldest year we want) for special years such as odd, even, PE, PE1 PE2 PE3
    autoTradePortfolioMonth, // this is for generating a portoflio for audo trading for the month selected

    showPopulatePortfolio,
    showAutoTrade,
    showTradeReport,
    showTradeInstrumentReport,
    tradeInstrumentReportDict,
    showSR2, // this is for the configuration that oppTable shows SR, AP, SR2 & AP2
    switchStreamingQuotes,
    switchStreamingAccount,
    activeOpportunities,
    showActiveOpps,
    upgradeMessage,
    promotionMessage,
    promotionCouponCode,
    showUpgradeBanner,
    promotionBackColor,
    showWatermark,
    downloadImageName,
    showChatbot: chatbotEnabled && showChatbot,
    taraSheetOpen,
    chatbotEnabled,
    chatbotIconBlink,
    chatbotPendingTip,
    chatbotPrefill,
    studyRequest,
    timingRequest,
    activeAnalysisReport,
    taraReportExplainRequest,
    taraActionState,
    viewerDataState,
    taraLoadGeneration,
    taraBottomSlideRequest,
    refreshKey,
    showArticlePublish,
    PEselected,
    UITheme,
    backgroundColor,
    columnVisibility,
    columnOrder,
    activeWatchlistFilter,
    publishedLists,
    isAdmin,
    userRoles,
    securitiesPrefs,
    showSecuritiesGroupSettings,
    securitiesSettingsRequest,
    onSecuritiesMenuHelp: showSecuritiesMenuTip,
    showVolume,
    maConfig,
    bbConfig,
    showProjection,
    projectionPeriod,
    priceChartContext,
    priceChartTimeframe,
    showEarnings,
    chartRange,
    shortDates,
    opportunityAIState,
    namedPeriod,
    namedPeriodData,

  }

  const chartSetProps = {
    switchMarket,
    enterNamedPeriod,
    exitNamedPeriod,
    SetNamedPeriodData,
    SetStartDate,
    SetSymbol,
    SetCompany,
    SetDaysOut,
    SetSeasonalYears,
    setShowMFE,
    setShowMAE,
    SetBarChartLongOrShort,
    SetLineChartYear,
    SetTradeActive,
    SetMonthsAndQtrs,
    SetSecurityTypeList,
    SetSelectedSecurity,

    SetOpportunities,
    SetVisibleOpportunities,
    SetOppTableMonth,
    SetOppTableYears,
    SetOppTablePartialYears,
    selectboxChanged,
    SetAppliedFilter,
    GetOppYearsForGroup: getOppYearsForGroup,
    SaveOppYearsForGroup: saveOppYearsForGroup,
    SetRowIndexClicked,
    SetSeasonalBarChartData,
    SetTradeDetailData,
    SetDayOfTheMonth,

    dayIncrement,
    dayDecrement,

    handleEnterInc,
    handleBlurInc,
    handleDayChange,
    SetStatBoxCoordinates,
    SetLoggedinUser,
    SetInfoBoxVisible,
    SetHelpBoxVisible,
    SetTradeDate0,
    SetTradeDate1,
    SetDialogType,
    setSwiper,
    SetDialogProp,
    // SetAllowedSymbols,
    SetTooltipSW,
    SetShowToolbarTitles,
    SetYearsMetaData,
    SetYearsMetaDataPE,
    SetShowPEOpps,
    SetPEOppsChecked,
    SetPEselected,   // wave-viewer per-security PE selector (chat update_view actuation)
    SetPriceChartContext,

    SetResourceObj,  //4/12/2022 - this is all resources object obtained by calling getResourcesObj API
    SetUserFreeResources,
    SetUserPremResources,
    SetSecurityTypeList2,

    SetDaysOfMonthList, // 4/30/2022  switcdhing day of the month to a
    dayOfMonthList,     // 4/30/2022
    SetStockScoreCurrent,   // true = current , false = historical
    SetExportImage, // 5/24/2022 - true of false to signal exporting the visible div as jpg or png
    SetLastPrice, // 6/21/2022
    SetLastPriceIdentity,
    SetConsolidatedSeasonalData, //7/17/2022
    SetMaxYearsConsolidatedSeasonalData,
    SetMaxAvailableYears,
    SetShowMaxProjection: handleSetShowMaxProjection,
    SetJanDecDateRange, //8/6/2022
    SetOppTableLength, // 8/28/2022
    SetVideosBoxVisible, // 9/14/2022
    SetShowGettingStartedVideo,
    SetReportsDashVisible, // 3/8/2023
    SetReportsList, // 3/10/2023
    SetNumReportsCreated,
    SetNumReportsAllowed,
    SetAddGCVisible,       //3/25/2023
    SetGoogleCalendarDict,
    SetMultiPortfolios,
    SetShowPortfolioSettings,
    SetReportsDashRect,
    SetShowSettings,
    SetPortfolios,
    SetSelectedPortfolio,
    SetSelectedPortfolioID,
    SetNumPortfoliosAllowed,
    SetWatchlists,
    SetDefaultWatchlistName,
    SetDefaultWatchlistItems,
    SetNumWatchlistsAllowed,
    SetNumWatchlistItemsAllowed,
    SetShowWatchlistSettings,
    SetShowWatchlistOnFocus,
    SetQparams,
    SetShowOppNote,
    SetSelectedNote,
    SetSelectedDRID,
    SetSelectedPortfolioRec,
    SetHelpEmailDisplay,
    SetCompareSecurity, // 9/9/2023
    SetCompareSecurityBarChartData,  // 9/9/2023
    SetCompareSecurityTradeDetailData, // 9/9/2023
    SetCompareSecurityLongOrShort,  // 9/9/2023
    SetInitialWindowNum, // 9/26/2023
    SetSecurityBHstats, // 10/9/2023  - this is for getting the buy and hold of the current security for display
    SetReverseDateSelected, // used to correctly set the initial date of the reversed consolidated seasonal chart
    SetTrendChartStartDate,
    SetToken,
    SetTrimYear,
    SetAutoTradePortfolioMonth,

    SetShowPopulatePortfolio,
    SetShowAutoTrade,
    SetShowTradeReport,
    SetShowTradeInstrumentReport,
    SetTradeInstrumentReportDict,
    SetShowSR2,
    SetSwitchStreamingQuotes,
    SetSwitchStreamingAccount,
    SetActiveOpportunities,
    SetShowActiveOpps,
    SetUpgradeMessage,
    SetPromotionMessage,
    SetPromotionCouponCode,
    SetShowUpgradeBanner,
    SetPromotionBackColor,
    SetShowWatermark,
    SetDownloadImageName,
    SetShowChatbot,
    SetTaraSheetOpen,
    SetChatbotIconBlink,
    SetChatbotPendingTip,
    SetChatbotPrefill,
    OpenStudyQuestion: (text) => SetStudyRequest({ text, id: Date.now() }),
    OpenTimingCheck: (body) => SetTimingRequest({ body, id: Date.now() }),
    SetActiveAnalysisReport,
    SetTaraReportExplainRequest,
    RequestTaraReportExplanation: requestTaraReportExplanation,
    BeginTaraViewAction: beginTaraViewAction,
    ReportTaraBottomSlideApplied: reportTaraBottomSlideApplied,
    ReportViewerDataState: reportViewerDataState,
    RegisterTaraLoadAbort: registerTaraLoadAbort,
    SetTaraActionState,
    onChatbotIconClick: () => { SetChatbotIconBlink(false); },
    SetRefreshKey,
    SetShowArticlePublish,
    SetUITheme,
    SetBackgroundColor,
    SetBarChartExcursionStyle: handleSetBarChartExcursionStyle,
    SetShowCurrentYearBar: handleSetShowCurrentYearBar,
    SetColumnVisibility: handleSetColumnVisibility,
    SetColumnOrder: handleSetColumnOrder,
    SetActiveWatchlistFilter,
    SetPublishedLists,
    SetIsAdmin,
    SetSecuritiesPrefs,
    SetShowSecuritiesGroupSettings,
    SetShowVolume: handleSetShowVolume,
    SetMaConfig: handleSetMaConfig,
    SetBbConfig: handleSetBbConfig,
    SetShowProjection: handleSetShowProjection,
    SetProjectionPeriod: handleSetProjectionPeriod,
    SetPriceChartTimeframe: handleSetPriceChartTimeframe,
    SetShowEarnings: handleSetShowEarnings,
    SetChartRange: handleSetChartRange,
    SetShortDates,
    SetOpportunityAIState,
  }



  let resizeWindow = () => {
    // React 17 doesn't batch setState calls fired from a native event listener (this one isn't
    // a React event handler) - without this, each of the setStates below triggers its own
    // re-render. unstable_batchedUpdates folds them into a single re-render; behavior-identical.
    ReactDOM.unstable_batchedUpdates(() => {
    // console.log('resize window width',browserW,window.innerWidth)
    // console.log('resize window Height',browserH,window.innerHeight)

    if (rdd.isMobile && browserH !== window.innerHeight && browserW === window.innerWidth) { // condition that search box is clicked and height is reduced but with is the same
      return;
    }

    SetBrowserH(window.innerHeight);
    SetBrowserW(window.innerWidth);


    // const [browserH, SetBrowserH] = useState(window.innerHeight)
    // const [browserW, SetBrowserW] = useState(window.innerWidth)

    var headerDivH = document.getElementById('main-header')?.clientHeight ?? 0;
    //-- footer-bottom is the Id for the default footer -
    // var footerDivH = document.getElementById('footer-bottom').clientHeight;

    var footerDivH = 0;  // TW2: no footer on /app/
    if (!debug) {
      footerDivH = document.getElementsByClassName('et-l')[0]?.clientHeight ?? 0 // when using a custom footer
    }
    // console.log('heights=', window.innerHeight, headerDivH, footerDivH)

    setSeasonalAppDivH(window.innerHeight - headerDivH - footerDivH)
    if (rdd.isTablet) {
      if (window.innerHeight > window.innerWidth) setSeasonalAppDivH2(window.innerHeight); // don't show header and footer on portrait
      else setSeasonalAppDivH2(window.innerHeight - headerDivH - footerDivH); // show header and footer on landscape
    }
    else {
      setSeasonalAppDivH2(window.innerHeight)
    }



    // setSeasonalAppDivH2(window.innerHeight)

    var textsize = '0.9vw';
    var zoom = '1'; // zoom determines the size of the checkboxes
    var table_text_size = '1vw';
    var table_title_text_size = '1vw';
    var info_text_size = '1.1vw'



    if (rdd.isMobile && !rdd.isTablet && window.innerHeight > window.innerWidth) { // smartphone portrait
      // Floors and caps (not bare vw): at 320px wide 3.3vw is 10.5px, too small to read
      // and one cause of the cut-off rows. min(max()) is clamp() with wider Safari support.
      textsize = 'min(max(12px, 3.3vw), 15px)'; zoom = '1'; table_text_size = 'min(max(12px, 3.0vw), 14px)'; table_title_text_size = 'min(max(12px, 3.0vw), 14px)'; info_text_size = 'min(max(12px, 3.5vw), 16px)';
    }
    else if (rdd.isMobile && !rdd.isTablet && window.innerHeight < window.innerWidth) { //smartphone landscape
      textsize = 'min(max(12px, 2.0vw), 16px)'; zoom = '1'; table_text_size = 'min(max(12px, 2.0vw), 16px)'; table_title_text_size = 'min(max(12px, 2.0vw), 16px)'; info_text_size = 'min(max(12px, 2.2vw), 17px)';
    }
    else if (rdd.isMobile && rdd.isTablet && window.innerHeight > window.innerWidth) { // tablet portrait
      if (window.innerWidth < 1024) {
        textsize = '1.7vw'; zoom = '1.2'; table_text_size = '3.1vw'; table_title_text_size = '2.8vw'; info_text_size = '1.8vw';
      }
      else {
        textsize = '2.0vw'; zoom = '2'; table_text_size = '2.8vw'; table_title_text_size = '2.8vw'; info_text_size = '1.8vw'; //tablet landscape
      }
    }
    else if (rdd.isMobile && rdd.isTablet && window.innerHeight < window.innerWidth) { //tablet landscape
      if (window.innerHeight < 1024) {
        textsize = '1.0vw'; zoom = '1.4'; table_text_size = '1.2vw'; table_title_text_size = '0.9vw'; info_text_size = '1.2vw';
      }
      else {
        textsize = '1.0vw'; zoom = '1.4'; table_text_size = '1.3vw'; table_title_text_size = '0.9vw'; info_text_size = '1.2vw';
      }
    }
    else if (!rdd.isMobile) {                                       // desktop
      textsize = '0.95em'; table_text_size = '0.9vw'; table_title_text_size = '0.8vw'; info_text_size = '0.9vw';

      // console.log('......................rdd=',rdd)

      if (rdd.isSafari) {
        // console.log('-------------############################### its safari')
        info_text_size = '0.60vw';
      }
      else {
        info_text_size = '0.85vw';
      }
    }

    SetGlobalTextSize(textsize);
    SetCheckboxZoom(zoom);
    SetTableTextSize(table_text_size);
    SetTableTitleTextSize(table_title_text_size);
    SetInfoTextSize(info_text_size);

    });
  };

  //- end of resizeWindow() ----------------------------------------------------------------------------------------

  useLayoutEffect(() => {
    resizeWindow();
    window.addEventListener("resize", resizeWindow);
    return () => window.removeEventListener("resize", resizeWindow);
  }, [])

  // Phone-only CSS hangs off these classes on <html>. They follow the same device
  // detection and the same browserH/browserW the layouts use, so the stylesheet can
  // never disagree with the layout React picked (a CSS orientation query can, e.g.
  // while the on-screen keyboard is open). Never set on desktop or tablets.
  useLayoutEffect(() => {
    const root = document.documentElement;
    const phone = !!(rdd.isMobile && !rdd.isTablet);
    root.classList.toggle('tw-phone', phone);
    root.classList.toggle('tw-phone-portrait', phone && browserH > browserW);
    root.classList.toggle('tw-phone-landscape', phone && browserH < browserW);
    return () => root.classList.remove('tw-phone', 'tw-phone-portrait', 'tw-phone-landscape');
  }, [browserH, browserW])

  //-------------------------------------------------------------------------------
  // login handshake helpers - used by the login useEffect below AND by the
  // twFetch 401 re-login so a long-lived tab can self-heal at token expiry
  //-------------------------------------------------------------------------------
  const detectDevice = () => {
    let deviceType = '!';
    let deviceOS = '!';
    if (rdd.isDesktop) {
      deviceType = 'D'
      if (rdd.isMacOs) deviceOS = 'M';
      else if (rdd.isWindows) deviceOS = 'W';
      else if (rdd.osName === 'Linux') deviceOS = 'L'
      else deviceOS = rdd.osName
    }
    if (rdd.isTablet) {
      deviceType = 'T';
      if (rdd.isAndroid) deviceOS = 'A';
      else if (rdd.isIOS) deviceOS = 'I';
      else if (rdd.osName === 'Linux') deviceOS = 'L'
      else deviceOS = rdd.osName
    }
    if (!rdd.isTablet && rdd.isMobile) { //smartphone
      deviceType = 'S';
      if (rdd.isAndroid) deviceOS = 'A';
      else if (rdd.isIOS) deviceOS = 'I';
      else if (rdd.osName === 'Linux') deviceOS = 'L';
      else if (rdd.isWindows) deviceOS = 'W';
    }
    return [deviceType, deviceOS];
  };

  const effectiveUserLevel = () => {
    let lvl = window.current_user_level;

    //#######################################################################  need fixing ##########
    if (!lvl) lvl = '6'  // passing the user_level from the React to appserver here during login

    var numbers = lvl.split(",").map(Number); // convert array of strings to array of numbers
    var largestNumber = Math.max(...numbers); // find largest number in the array
    lvl = largestNumber.toString();

    if (window.current_user_level === '2,1,4,') lvl = '6' // this is a weird one - for admin I have to fix it in worpdress where userlevel is passed

    // settig user level for debug when free ripple user
    if (debug) lvl = testUserLevel; // this is for testing Free Ripple level only
    //#######################################################################

    return lvl;
  };

  // Re-derive the login handshake from the page credentials (window globals
  // re-minted by Flask on every /app/ load, legacy 'apsl' cookie fallback).
  // The signed LTK goes in a POST body, never in a URL/access-log path.
  const buildLoginRequest = () => {
    let cookie = null;
    if (window.current_user_id && window.ltk) cookie = `${window.current_user_id},${window.ltk}`;
    else cookie = getCookie('apsl');
    if (cookie === null) return null;

    let userid = cookie.split(',')[0];
    let loginToken = cookie.split(',')[1];
    if (debug) userid = testUserID;
    if (debug) loginToken = process.env.REACT_APP_DEBUG_LOGIN_TOKEN;

    const [deviceType, deviceOS] = detectDevice();
    return {
      url: `${appserverURL()}/login/session`,
      options: {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          wp_userid: userid,
          user_level: effectiveUserLevel(),
          country_code: deviceType,
          zip: deviceOS,
          skey: loginToken,
        }),
      },
    };
  };

  //-------------------------------------------------------------------------------
  // twFetch auth wiring: on a 401 from a data endpoint the wrapper re-runs the
  // login handshake once and replays the request with the fresh token; if the
  // handshake fails too (LTK expired), show the Session Expired overlay.
  //-------------------------------------------------------------------------------
  useEffect(() => {
    registerTwFetchAuth({
      relogin: () => {
        const loginRequest = buildLoginRequest();
        if (!loginRequest) return Promise.resolve(null);
        // twFetch (skipAuthRetry) so a transient 429/5xx during the ONE re-login
        // attempt retries with backoff instead of falsely latching sessionDead.
        return twFetch(loginRequest.url, { ...loginRequest.options, skipAuthRetry: true })
          .then((res) => {
            const contentType = res.headers.get("content-type");
            if (!res.ok || !contentType || contentType.indexOf("application/json") === -1) return null;
            return res.json().then((t) => (t && t['token']) ? t['token'] : null);
          })
          .then((newToken) => {
            if (newToken) SetToken(newToken); // effects refetch with the new token
            return newToken;
          })
          .catch(() => null);
      },
      onSessionExpired: () => SetSessionExpired(true),
    });
  }, [])

  //-------------------------------------------------------------------------------
  // start login useeffect - login
  //-------------------------------------------------------------------------------
  useEffect(() => {
    let tmp_selected_security = '';
    var tmp = window.current_user_level;  // thsi is in wordpress page for /seasonals source



    // ###########################################################################
    // if (debug) (tmp = '1,2,4,6,')// set levels here during DEBUG.  :3000 won't work otherwise
    // if (debug) (tmp = '1,2,') // testing basic monthly - remove
    // if (debug) (tmp = '6,')





    // ###########################################################################
    if (tmp.substr(-1) === ',') tmp = tmp.substring(0, tmp.length - 1);
    tmp = tmp.split(',')


    if (debug) tmp = [testUserLevel];  // this is for testing Free Ripple level only 

    // console.log('..................................................wpUserLevels=',tmp)

    SetWpUserLevels(tmp)


    if (tmp.length === 1 && tmp[0] === '1') { // get first and last day of the week
      var curr = new Date(); // get current date
      var curr2 = new Date();
      var first = curr.getDate() - curr.getDay(); // First day is the day of the month - the day of the week
      var last = first + 6; // last day is the first day + 6


      var d = new Date(curr.setDate(first))
      var d1 = d.getFullYear() + '-' + (d.getMonth() + 1 < 10 ? '0' : '') + (d.getMonth() + 1) + '-' + (d.getDate() < 10 ? '0' : '') + d.getDate()
      d = new Date(curr2.setDate(last))
      var d2 = d.getFullYear() + '-' + (d.getMonth() + 1 < 10 ? '0' : '') + (d.getMonth() + 1) + '-' + (d.getDate() < 10 ? '0' : '') + d.getDate()
      SetUserDateRange([d1, d2])
    }
    else SetUserDateRange([])

    // TW2: always prefer the freshly-injected window globals - Flask re-mints the
    // LTK on every /app/ load, so a page-reload picks up DB tier / legacy_level
    // changes immediately. Only fall back to legacy 'apsl' cookie if globals are
    // missing (TW1 / dev shim path).
    var userid = '0';
    var loginToken = 'no token';
    var cookie = null;
    if (window.current_user_id && window.ltk) {
      cookie = `${window.current_user_id},${window.ltk}`;
    } else {
      cookie = getCookie('apsl');
    }

    if (cookie === null) {
      console.log('missing cookie "apsl" and no window.current_user_id/window.ltk fallback')
    }
    else {
      userid = cookie.split(',')[0];

      // if (debug) userid = '1'; // this is Tidal Yearly 
      // if (debug) userid = '19'; // this is free Ripple 
      if (debug) userid = testUserID; // this is for testing Free Ripple level only
      // if (debug) userid = '17'; // this is me - this is basic - 15 is premium

      // if (debug) userid = '16'; // this is me - this is free registered
      // if (debug) userid = '0'; // testing non loggedin user

      loginToken = cookie.split(',')[1];

      // if (debug) loginToken = "b3976554cdd244e38c21d67f95dc0862"; // some reason port 3000 cookie doesn't work anymore - this works
      if (debug) loginToken = process.env.REACT_APP_DEBUG_LOGIN_TOKEN

      // console.log('ddddddddddddddddddddebug loginToken=',loginToken,userid)
      // as long as generate_key in crontab does not run 
      // this only works on dev

      SetLoggedinUser(userid)

      // Validate selected_portfolio cookie belongs to this user.
      // If it was set by a different account (e.g. a test account), reset to default.
      const portfolioUidCookie = getCookie('selected_portfolio_uid')
      if (portfolioUidCookie === null || portfolioUidCookie !== userid) {
        SetSelectedPortfolio('main')
        SetSelectedPortfolioID(0)
      }

      if (!oppYearsSelectionOwnedRef.current && userid === '0') {
        SetOppTableYears(freeYears[0].toString())  // set to 8 or 10
        SetOppTablePartialYears(freeYears[1].toString())
      }
      else if (userid !== '0') {
        if (tmp_selected_security === '') {
          tmp_selected_security = getCookie('selectedSecurity')

          if (tmp_selected_security === null) {

            // tmp_selected_security = securityTypeList[startingSecurity];
            tmp_selected_security = startingSecurityName;
          }

        }

        // console.log('.......................tmp_selected_security=',tmp_selected_security)

        if (!oppYearsSelectionOwnedRef.current) {
          const [y1, y2] = getOppYearsForGroup(tmp_selected_security, showPEOpps);
          SetOppTableYears(y1.toString())
          SetOppTablePartialYears(y2.toString())
        }
      }
    }

    // console.log('tttttttttttttttttttttttttttttttttttoken=',token)

    // this useEffect comes through twice, early mistake and react basics
    // second time, token is already establsihed, so we don't login again
    // if (true){
    // if (token && token.length === 0) {  // if token already obtained, this is the second pass, don't need to login again
    if ((!token || token.length === 0) && !loginInFlightRef.current) {  // 5/9/2025 - dev stopped working - I think the above line was the reason.  changed it to this
      // SetLoggedinUser (above) re-runs this effect on loggedinUser change while token is
      // still '' - loginInFlightRef stops that from firing the /login handshake twice.
      loginInFlightRef.current = true
      const [deviceType, deviceOS] = detectDevice();
      tmp = effectiveUserLevel();

      let url = `${appserverURL()}/login/session`
      let loginOptions = {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          wp_userid: userid,
          user_level: tmp,
          country_code: deviceType,
          zip: deviceOS,
          skey: loginToken,
        }),
        skipAuthRetry: true,
      }

      if (debug) console.log('login endpoint =', url)

      // console.log('.................login url =', url)
      console.log('.') ; // I think this helps make login work for non logged in with trxstat.com - it was crashing for some reason

      var stat = ''
      // login to appserver - twFetch retries transient 429/5xx with backoff;
      // skipAuthRetry because a 401 here means the LTK itself is dead
      twFetch(url, loginOptions)
        .then(res => {

          const contentType = res.headers.get("content-type");

          // console.log('res fetch returned:', res.status, res.statusText, contentType)

          if (contentType && contentType.indexOf("application/json") !== -1) {
            stat = 'OK'
            return res.json();
          }
          else if (res.status === 429) { // too many requests
            stat = 'rate-limit'
            SetDialogType('rate-limit'); //429
            SetInfoBoxVisible(true)
          }
          else {
            stat = 'unreachable'
            SetDialogType('info-box');
            SetDialogProp({ title: 'App Server Unreachable', contentText: 'Cannot communicate with the application server.  Try refreshing the browser or try accessing the Wave Viewer later. returned message:a-' + res.status, button1Text: '', button2Text: 'Close', coverDivColor: 'rgb(222,222,222,0)' })
            SetInfoBoxVisible(true)
          }

          // throw new Error('Network response was not ok.');
        })

        .then((t) => {
          // console.log('Login response:', t);  
          if (t && t['token']) SetToken(t['token']) //token is for flask and is passed with usecontext
        })
        .catch(err => {
          // console.log('stat=', stat)
          // console.log('catch login error=', err.message)
          if (stat === '') { // if stat is blank, rate-limit is not the reason for failure - its because appserver is not running or erroed out
            SetDialogType('info-box');
            let content = 'Cannot communicate with the application server.  Try refreshing the browser or try accessing Wave Viewer later.'
            if (err.message.includes('token')) content += 'status:T404';
            else if (err.message.includes('fetch')) content += 'status:A502';
            else content += 'message:' + err.message;
            SetDialogProp({ title: 'App Server Unreachable', contentText: content, button1Text: '', button2Text: 'Close', coverDivColor: 'rgb(222,222,222,0)' })
            SetInfoBoxVisible(true)
          }
        })
        .finally(() => { loginInFlightRef.current = false })

    }

    // console.log('token=', token)

    if (token.length > 0) {

      var decoded;
      try { decoded = jwt_decode(token); } catch (e) { console.error('jwt_decode failed in login effect:', e.message); return; }
      SetNumReportsAllowed(decoded['num_reports_allowed']);
      SetNumReportsCreated(decoded['num_reports_created']); // when logging in - the initial number created is loaded here
      SetNumPortfoliosAllowed(decoded['num_portfolios_allowed']);

      if (decoded['num_watchlists_allowed'] !== undefined)
        SetNumWatchlistsAllowed(decoded['num_watchlists_allowed']);
      if (decoded['num_watchlist_items_allowed'] !== undefined)
        SetNumWatchlistItemsAllowed(decoded['num_watchlist_items_allowed']);
      if (decoded['is_admin'] !== undefined)
        SetIsAdmin(decoded['is_admin']);

      if (decoded['roles'] !== undefined)
        SetUserRoles(decoded['roles']);

      if (decoded['upgrade_message']) {
        SetUpgradeMessage(decoded['upgrade_message']);
      }

      if (decoded['promotion_message']) {
        SetPromotionMessage(decoded['promotion_message']);
      }

      if (decoded['promotion_coupon_code']) {
        SetPromotionCouponCode(decoded['promotion_coupon_code']);
      }

      if (decoded['promotion_back_color']) {
        SetPromotionBackColor(decoded['promotion_back_color']);
      }

      if (decoded['upgrade_message'] !== '') {
        SetShowUpgradeBanner(true)
      }

      // get resources list for this user from the token 
      tmp = [];

      for (var i = 0; i < decoded['resource_disp'].length; i++) {
        tmp.push({ id: (decoded['lid'] && decoded['lid'][i] != null) ? parseInt(decoded['lid'][i]) : i, value: decoded['resource_disp'][i], label: decoded['resource_disp'][i] });
      }

      // add more ... to the bottom of the list for non logged-in users
      if (loggedinUser === '0') {
        tmp.push({ id: i + 1, value: 'More...', label: 'More...' })
      }

      SetSecurityTypeList(tmp) // securities type list for selection  

      if (userid === '0') {

        // this one sets the financial groups as s&p500
        tmp_selected_security = tmp[startingSecurity].value; // startingSecurity is the number on the list of securities for initial selected security
        // used to be 0 for dow 30 now we can set it on Common - trying s&p which is 2 11/18/2022

        if (!debug) {
          // non-logged-in pattern link visitors must sign up to see the pattern
        }

      }
      else {

        // Default-security fallback: the hard-coded startingSecurityName (or a
        // stale selectedSecurity cookie from a higher-access session, e.g. a
        // lapsed reverse trial) may not be in this user's resource_disp list.
        // A missing name used to resolve to id=-1 and the OppTable silently
        // skipped its OppList4 fetch (the Explorer blank-table bug) - fall
        // back to the first accessible security instead.
        if (tmp.length > 0 && !tmp.some(item => item.value === tmp_selected_security)) {
          tmp_selected_security = tmp[0].value;
        }

        // for every person that is logged-in show terms popup once and save it in a cookie so it won't show again
        let ta = getCookie('terms_accepted')

        if (ta == null || ta !== userid) {
          // console.log('222222222222222222222222',ta,userid)
          SetDialogType('terms-conditions')
          SetInfoBoxVisible(true); // show the dialog for terms and conditions
          setCookie('terms_accepted', userid, 365)
        }

      }

      if (tmp_selected_security !== '') {
        SetSelectedSecurity(tmp_selected_security) // pull down on the top left s&p dji commodities ...
      }
      let retArray = userAccessToSelectedSecurity(securityTypeList2, selectedSecurity)
      SetSelectedSecurityType(retArray[0]) // 'F' or 'P'  free or premium

    }
  }, [token, loggedinUser])
  //-------- end of login useEffect


  //---------------------------------------------------------------------------------
  // check if chatbot is enabled for this user
  useEffect(() => {
    if (token && token.length > 0) {
      let asURL = appserverURL()
      twFetch(`${asURL}/chatbot/chatbot_access?token=${token}`)
        .then(res => res.json())
        .then(data => {
          const allowed = data.allowed === true;
          SetChatbotEnabled(allowed);
        })
        .catch(() => { SetChatbotEnabled(false) })
    }
  }, [token])

  // Remember the user's explicit Tara panel choice. Mobile layouts do not
  // render Tara, so they must never overwrite the desktop preference.
  useEffect(() => {
    if (!chatbotEnabled || !taraPanelLayout) return;
    lsSet(TARA_PANEL_OPEN_KEY, showChatbot);
  }, [chatbotEnabled, showChatbot, taraPanelLayout])

  //---------------------------------------------------------------------------------
  // Tara onboarding tip system
  // Tips only pulse when chatbot is CLOSED. Timers start when chatbot closes.
  // If user opens chatbot before a tip fires, that tip is skipped (user already knows).
  //
  // localStorage keys:
  //   tw_tara_tip_index  - which tip is next (0-4, 4 = done)
  //   tw_tara_last_close - timestamp of last chatbot close (delays measured from this)
  //
  // Schedule:
  //   tip 0: 90s after login (only if user hasn't opened chatbot yet)
  //   tip 1: 10 min after chatbot closes
  //   tip 2: 1 day after chatbot closes
  //   tip 3: 4 days after chatbot closes, then done
  const TARA_TIPS = [
    "Hi, I'm <b>Tara</b>! Ask me for today's best setups, a stock's seasonal pattern, or a concept - I'll pull it up on the chart and explain it. Try <b>what's the best setup today?</b>",
    "<b>Tip:</b> You can ask me to explain anything you see - try asking <b>what is a sharpe ratio?</b> or <b>explain this pattern</b> after loading a ticker.",
    "<b>Tip:</b> Type <b>compare</b> to learn how to compare a pattern against a benchmark, or ask me <b>what are the best opportunities today?</b>",
    "<b>Tip:</b> You can filter opportunities with powerful commands in the search box - try <b>SR>2</b> or <b>AP>10</b>. Ask me <b>how do I filter?</b> to learn more."
  ];
  // Tip 0 delay is from login; tips 1-3 are from last chatbot close
  const TARA_TIP_DELAYS = [90 * 1000, 10 * 60 * 1000, 24 * 60 * 60 * 1000, 4 * 24 * 60 * 60 * 1000];

  const scheduleTaraTip = (tipIndex) => {
    if (tipIndex >= TARA_TIPS.length) return;
    const lastClose = parseInt(lsGet('tw_tara_last_close') || '0', 10);
    const elapsed = lastClose > 0 ? Date.now() - lastClose : 0;
    const delay = Math.max(TARA_TIP_DELAYS[tipIndex] - elapsed, 0);
    chatbotTipTimerRef.current = setTimeout(() => {
      lsSet('tw_tara_tip_index', (tipIndex + 1).toString());
      SetChatbotPendingTip(TARA_TIPS[tipIndex]);
      SetChatbotIconBlink(true);
    }, delay);
  };

  // On chatbot open/close transitions
  const prevShowChatbotRef = useRef(null);
  useEffect(() => {
    if (!chatbotEnabled) return;
    if (isOnboardingArcActive()) return; // onboarding daily cards own the launcher during the arc
    const tipIndex = parseInt(lsGet('tw_tara_tip_index') || '0', 10);

    if (showChatbot && prevShowChatbotRef.current === false) {
      // Chatbot just opened - cancel any pending tip timer
      if (chatbotTipTimerRef.current) { clearTimeout(chatbotTipTimerRef.current); chatbotTipTimerRef.current = null; }
      // If tip 0 hasn't fired yet, user found chatbot on their own - skip intro tip
      if (tipIndex === 0) {
        lsSet('tw_tara_tip_index', '1');
      }
      SetChatbotIconBlink(false);
    }

    if (!showChatbot && prevShowChatbotRef.current === true) {
      // Chatbot just closed - record close time and schedule next tip
      lsSet('tw_tara_last_close', Date.now().toString());
      const nextTip = parseInt(lsGet('tw_tara_tip_index') || '0', 10);
      scheduleTaraTip(nextTip);
    }

    prevShowChatbotRef.current = showChatbot;
  }, [showChatbot, chatbotEnabled])

  // On initial load (chatbot closed), schedule tip 0 or resume pending tip
  useEffect(() => {
    if (!chatbotEnabled || showChatbot) return;
    if (isOnboardingArcActive()) return; // onboarding daily cards own the launcher during the arc
    const tipIndex = parseInt(lsGet('tw_tara_tip_index') || '0', 10);
    if (tipIndex >= TARA_TIPS.length) return;
    if (tipIndex === 0) {
      // First time user - schedule intro pulse after 90s
      chatbotTipTimerRef.current = setTimeout(() => {
        lsSet('tw_tara_tip_index', '1');
        SetChatbotPendingTip(TARA_TIPS[0]);
        SetChatbotIconBlink(true);
      }, TARA_TIP_DELAYS[0]);
    } else {
      // Resume: schedule next tip based on time since last close
      scheduleTaraTip(tipIndex);
    }
    return () => { if (chatbotTipTimerRef.current) clearTimeout(chatbotTipTimerRef.current); };
  }, [chatbotEnabled])

  const closeGettingStartedVideo = useCallback(() => {
    lsSet(GETTING_STARTED_VIDEO_SEEN_KEY, true);
    SetShowGettingStartedVideo(false);
  }, []);

  // The video replaces the legacy lesson arc as the default onboarding surface.
  // The new versioned key intentionally starts empty for every existing and new
  // customer, while Common.js keeps the preference scoped to the signed-in account.
  useEffect(() => {
    if (loggedinUser === '0' || !token || token.length === 0) return;
    if (shouldAutoOpenGettingStartedVideo(lsGet(GETTING_STARTED_VIDEO_SEEN_KEY, null))) {
      SetShowGettingStartedVideo(true);
    }
  }, [loggedinUser, token]);

  // Release notes (owner 2026-12-11): once per release after sign-in, unless the user turned
  // it off in the window. A first-time user gets the Getting Started video instead; for
  // them the current release counts as seen, so the two never stack.
  useEffect(() => {
    if (loggedinUser === '0' || !token || token.length === 0) return;
    const firstVisit = shouldAutoOpenGettingStartedVideo(lsGet(GETTING_STARTED_VIDEO_SEEN_KEY, null));
    const show = !firstVisit && shouldAutoShowWhatsNew(lsGet);
    markWhatsNewSeen(lsGet, lsSet);
    if (show) SetShowWhatsNew(true);
  }, [loggedinUser, token]);

  // Help (desktop panel and phone help) opens the release notes with this event.
  useEffect(() => {
    const open = () => SetShowWhatsNew(true);
    window.addEventListener(OPEN_WHATS_NEW_EVENT, open);
    return () => window.removeEventListener(OPEN_WHATS_NEW_EVENT, open);
  }, []);

  // SubscriptionWelcomeModal and any future in-app entry point use the same event,
  // so the player has one owner and always unmounts when closed.
  useEffect(() => {
    const handleOpenGettingStartedVideo = () => SetShowGettingStartedVideo(true);
    window.addEventListener('tw-getting-started-video-open', handleOpenGettingStartedVideo);
    return () => window.removeEventListener('tw-getting-started-video-open', handleOpenGettingStartedVideo);
  }, []);

  // Legacy onboarding implementation (dormant while
  // LEGACY_SEVEN_DAY_LESSONS_ENABLED is false): auto-enroll a GENUINE new user
  // into the 7-day lesson arc on login (Gating v2, 2026-07-04 - see
  // onboarding.js). This replaced a blind
  // getOnboardingDay() call that seeded tw_onboard_started_at for ANY logged-in
  // user missing the key - which silently re-enrolled every pre-existing account
  // as a brand-new Day-1 user. Now: only a genuinely new account (server-injected
  // window.current_user_created_at <= 7 days old) that is not already enrolled
  // and has not muted tips gets auto-enrolled here. Existing users instead get a
  // one-time, non-blocking invite from LessonBox itself (never auto-opened).
  // We still mark "welcomed" to keep the conversion-card gate (which requires
  // hasWelcomed) firing. Homepage-Tara (?ask=) arrivals also get the arrival banner.
  useEffect(() => {
    if (loggedinUser === '0' || !token || token.length === 0) return;
    if (LEGACY_SEVEN_DAY_LESSONS_ENABLED && isAutoArcEligible() && !isEnrolled() && !isTipsDismissed()) {
      enrollNow();
    }
    setWelcomed();      // Keep the conversion-card gate alive while video onboarding owns first-run guidance
    const hasAsk = new URLSearchParams(window.location.search).get('ask');
    if (hasAsk) setAskBanner(true);
  }, [loggedinUser, token])

  // Subscription welcome dialog: the user's first screen after a subscribe / upgrade /
  // downgrade. Decides tier + event from the window globals (stage 1 = new-signup only,
  // until the tw2_user_tier_actual server global ships). Defensive: never throws.
  useEffect(() => {
    if (loggedinUser === '0' || !token) return;
    try {
      const d = decideSubscriptionWelcome();
      if (d && d.show) setSubWelcome({ tier: d.tier, event: d.event });
      else markSubscriptionWelcomed(); // silently record the current tier so a later change is detected (no spurious welcome for existing users)
    } catch (e) { /* noop */ }
  }, [loggedinUser, token])

  // Onboarding telemetry: log every market the USER navigates to (drives the trust-signal
  // rec). Skip the first/default programmatic selection (login defaults to S&P 500) so we
  // never count a market the user did not choose - that would up-sell off zero engagement.
  useEffect(() => {
    if (loggedinUser === '0' || !selectedSecurity) return;
    if (prevSecurityRef.current === null) { prevSecurityRef.current = selectedSecurity; return; }
    if (prevSecurityRef.current === selectedSecurity) return;
    prevSecurityRef.current = selectedSecurity;
    const id = getSelectedIDFromSecuritiesList2(securityTypeList, selectedSecurity);
    if (id != null && id !== -1) logEvent('market_opened', { market_id: String(id), market: selectedSecurity });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedSecurity])

  // (The old "one methodology card/day via the Tara launcher" effect was removed:
  // LessonBox is now the single teaching surface for the 7-day arc. The generic
  // post-arc Tara tips above still resume after day 7 via isOnboardingArcActive.)

  // Conversion card (Onboarding Lessons v2, 2026-07-04): the converter trigger is now
  // the TRIAL clock (getTrialState().onTrial && daysRemaining <= 1), not the lesson-day
  // counter - a late starter whose trial ends on lesson Day 5 gets the close at Day 5,
  // not silently carried to a Day-7 that may never arrive before the trial does. There
  // is deliberately NO lesson-day fallback for users without trial metadata: the old
  // code also never auto-fired without onTrial, and a day-based fallback would show a
  // sales card to PAYING subscribers taking the tour (they have no tw2_trial_ends_at).
  // Expired-trial users are covered by the lapsed-to-Explorer branch below, unchanged.
  // Show-once PER USER (hasConversionShown) still gates these AUTO fires; the explicit
  // 'tw-open-conversion-card' listener below intentionally bypasses it.
  useEffect(() => {
    if (loggedinUser === '0' || !token) return;
    if (hasConversionShown()) return;
    const ts = getTrialState();
    const trialClosing = ts.onTrial && ts.daysRemaining != null && ts.daysRemaining <= 1;
    if (trialClosing) { setConvCard({ nonConverter: false }); setConversionShown(); return; }
    // Lapsed-to-Explorer ONLY if they ACTUALLY had a trial - never tell a never-trialed
    // Explorer "your full access wrapped up".
    if (!ts.onTrial && window.tw2_user_tier === 'explorer' && window.tw2_trial_ever && hasWelcomed()) {
      setConvCard({ nonConverter: true }); setConversionShown();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loggedinUser, token])

  // Explicit hand-off from the LessonBox TRIAL_CLOSE_SCREEN CTA ("Show me my week,
  // measured" -> dispatches 'tw-open-conversion-card'). An explicit user click always
  // works, even if the auto-fire above already ran (hasConversionShown() true) - so
  // this listener does NOT check it - but still marks conversionShown after, so it
  // does not also cause a redundant AUTO-fire later.
  useEffect(() => {
    const onOpenConversionCard = () => {
      const ts = getTrialState();
      const nonConverter = !ts.onTrial && window.tw2_user_tier === 'explorer';
      setConvCard({ nonConverter });
      setConversionShown();
    };
    window.addEventListener('tw-open-conversion-card', onOpenConversionCard);
    return () => window.removeEventListener('tw-open-conversion-card', onOpenConversionCard);
  }, []);

  // NOTE: exit-intent / after-N-scans early conversion was removed for v1 - a
  // mouseleave-to-top listener false-fires constantly (cursor drifting to the
  // tabs). It needs real engagement-gating (N scans + dwell) before it returns.
  // The conversion card now fires ONLY on day 7 or a lapsed-to-Explorer trial.

  // fetch watchlist names and default watchlist items on login
  useEffect(() => {
    if (token && token.length > 0 && loggedinUser !== '0') {
      let asURL = appserverURL()
      twFetch(`${asURL}/get_user_watchlist_names?token=${token}`)
        .then(res => res.json())
        .then(data => {
          if (data['watchlist_names_list'] && Array.isArray(data['watchlist_names_list'])) {
            SetWatchlists(data['watchlist_names_list'])
            let defWL = data['watchlist_names_list'].find(w => w.isDefault === true)
            if (defWL) {
              SetDefaultWatchlistName(defWL.name)
              SetDefaultWatchlistResourceId(defWL.resourceId)
              twFetch(`${asURL}/get_user_watchlist_items/${defWL.name}?token=${token}`)
                .then(res2 => res2.json())
                .then(data2 => {
                  if (data2['watchlist_items'] && Array.isArray(data2['watchlist_items'])) {
                    SetDefaultWatchlistItems(data2['watchlist_items'])
                  }
                })
                .catch(err => console.log('fetch default watchlist items error:', err.message))
            }
          }
        })
        .catch(err => console.log('fetch watchlist names error:', err.message))
    }
  }, [token, loggedinUser])

  // fetch published securities lists and user securities preferences
  useEffect(() => {
    SetSecuritiesPrefsReady(false);
    SetSecuritiesTipAnchor(null);
    let cancelled = false;
    if (token && token.length > 0 && loggedinUser !== '0') {
      let asURL = appserverURL()
      twFetch(`${asURL}/get_published_lists?token=${token}`)
        .then(res => res.json())
        .then(data => {
          if (data['published_lists']) SetPublishedLists(data['published_lists'])
          if (data['is_admin'] !== undefined) SetIsAdmin(data['is_admin'])
        })
        .catch(err => console.log('fetch published lists error:', err.message))

      twFetch(`${asURL}/get_securities_prefs?token=${token}`)
        .then(res => res.json())
        .then(data => {
          if (!cancelled && data['securities_prefs']) {
            SetSecuritiesPrefs(data['securities_prefs']);
            SetSecuritiesTipSeen(data['securities_prefs'].securities_tip_seen === true);
            SetSecuritiesPrefsReady(true);
          }
        })
        .catch(err => console.log('fetch securities prefs error:', err.message))
    }
    return () => { cancelled = true; };
  }, [token, loggedinUser])

  //-------------------------------------------------------------------------------
  // Session expiry monitor - checks JWT exp and warns before session dies
  //-------------------------------------------------------------------------------
  useEffect(() => {
    if (!token || token.length === 0) return;
    let decoded;
    try { decoded = jwt_decode(token); } catch (e) { return; }
    if (!decoded || !decoded.exp) return;

    const checkExpiry = () => {
      const now = Math.floor(Date.now() / 1000);
      const remaining = decoded.exp - now;
      if (remaining <= 0) {
        SetSessionExpired(true);
      }
    };
    // Check every 60 seconds
    checkExpiry();
    const interval = setInterval(checkExpiry, 60000);
    return () => clearInterval(interval);
  }, [token])

  // get resources from appserver  4/12/2022
  // this is the create SetSecurityTypeList2 which is the new format
  //---------------------------------------------------------------------------------
  useEffect(() => {

    let asURL = appserverURL()
    let url = `${asURL}/getResourcesObj?token=${token}`

    if (token && token.length > 0) {
      twFetch(url)
        .then((res) => {
          return res.json();
        })
        .then((g) => {


          SetResourceObj(g['resources']) // added on 3/9/2023

          // console.log('rrrrrrrrrrrrrrrrrrrrr',typeof(g['resources']),g['resources'])


          let resourcesObj = g['resources']
          let freeObj = g['free']
          let premObj = g['prem']
          let nonlog = g['nonloggedin-resources'] // this is a list not an object

          let userFree = [];
          let userPrem = [];

          // console.log('g["free"]=', freeObj)
          // console.log('g["prem"]=', premObj)


          // console.log('wpUserLevels=', wpUserLevels)

          if (loggedinUser === '0') {
            userFree = nonlog; // set userFree list to the non loggedin resource list from server
          }
          else { // create userFree and userPrem list based on their access level
            for (let i = 0; i < wpUserLevels.length; i++) {
              if (freeObj[wpUserLevels[i]] !== undefined) userFree.push(...freeObj[wpUserLevels[i]]) //extending userFree with freeObj[i] list
              if (premObj[wpUserLevels[i]] !== undefined) userPrem.push(...premObj[wpUserLevels[i]])
            }
          }
          // get rid of duplicates in userFree and userPrem
          userFree = [...new Set(userFree)]
          userPrem = [...new Set(userPrem)]



          // remove items from userFree that are in userPrem
          userFree = userFree.filter((userFree) => !userPrem.includes(userFree));


          // console.log('111111111111111111 userFree=',userFree)
          // console.log('222222222222222222 userPrem=',userPrem)


          // console.log('resourcesObj=', resourcesObj)
          // now create a list of objects for the user based on free and prem 
          var tmp = []
          for (var i = 0; i < userPrem.length; i++) {
            tmp.push({ id: i, value: userPrem[i], label: resourcesObj[userPrem[i]], type: 'P' })
          }
          for (var j = 0; j < userFree.length; j++) {
            tmp.push({ id: i + j, value: userFree[j], label: resourcesObj[userFree[j]], type: 'F' })
          }
          if (loggedinUser === '0') {
            tmp.push({ id: i + j + 1, value: '', label: 'More...', type: '' })
          }


          // console.log('ttttttttttttttttttttmp=',tmp)

          SetSecurityTypeList2(tmp)
        })
        .catch(err => {
          // without the resources list the whole app is blank - surface it
          // (twFetch already retried transient failures with backoff)
          console.log('getResourcesObj error=', err.message)
          SetDialogType('info-box');
          SetDialogProp({ title: 'Data Temporarily Unavailable', contentText: 'The securities list could not be loaded. Please refresh the browser to try again.', button1Text: '', button2Text: 'Close', coverDivColor: 'rgb(222,222,222,0)' })
          SetInfoBoxVisible(true)
        })


    }


  }, [token, loggedinUser])


  //-------------------------------------------------------------------------------
  // Allowed Symbols after token is obtained
  //-------------------------------------------------------------------------------
  // useEffect(() => {

  //   //-------------------------------------------------------------------------------------------------------------
  //   // for some reason I don't know, when the selected security is one of the non US stocks, the selectedSecurity
  //   // variable become blank after refreshing the browser.  I don't know why but it caused problems loading
  //   // the correct allowedSymbols to determine the company name.  to fix this I added a condition to only
  //   // load allowedSymbols, if selectedSecurity.length > 0 to prevent this rogue loading of the wrong list
  //   // I don't know why its happending but adding this condition seems to fix the problem  8/19/2023
  //   //-------------------------------------------------------------------------------------------------------------
  //   if (selectedSecurity.length > 0) {
  //     let id = getSelectedIDFromSecuritiesList2(securityTypeList, selectedSecurity);


  //     let asURL = appserverURL()
  //     let url = `${asURL}/GetListSymbols/${id}?token=${token}`

  //     // SetAllowedSymbols
  //     if (token.length > 0) {
  //       fetch(url)
  //         .then((res) => {
  //           // console.log('--------------------------------------------------fetch allowed symbols')
  //           return res.json();
  //         })
  //         .then((g) => {
  //           // console.log('set allowed symbols is called with selectedSecurity=', selectedSecurity)
  //           // console.log('1111111111111111111111111set allowed symbols in main useEffect', selectedSecurity)
  //           SetAllowedSymbols(g['AllowedSymbols'])
  //         })
  //         .catch(err => {
  //           console.log('GetListSymbols error=', err.message)
  //         })
  //     }
  //   }
  // }, [token, selectedSecurity])


  //-------------------------------------------------------------------------------
  // capture the query string parameters
  //-------------------------------------------------------------------------------
  useEffect(() => {
    // <a target='_blank' href='{domain_root}seasonals?fg={financial_group_id}&s={symbol}&d={date1}&dh={days_hold}&y={history_years}'>Seasonal Viewer</a>

    // Home-page "ask Tara" deep link: ?ask=<plain url-encoded question>. The home page
    // uses encodeURIComponent (NOT base64, unlike ?o=), so URLSearchParams.get('ask')
    // already returns decoded plain text. Handled before the queryStringLoadedRef guard
    // and the pattern logic - it needs no token/resourceObj/opportunities (the chat itself
    // has the token). One-shot via askHandledRef; scrubbed from the URL so a refresh/back/
    // bookmark won't re-ask.
    if (!askHandledRef.current) {
      const askParams = new URLSearchParams(window.location.search);
      const ask = askParams.get('ask');
      if (ask && ask.trim()) {
        askHandledRef.current = true;
        // scrub only the ?ask= param, preserving any others (e.g. ?o=) so a refresh won't re-ask
        askParams.delete('ask');
        const remaining = askParams.toString();
        historyReplace({}, '', window.location.pathname + (remaining ? '?' + remaining : ''));
        if (!rdd.isMobile) {
          // desktop: open Tara and hand the question to the Chatbot to auto-send
          SetShowChatbot(true);
          SetChatbotPrefill(ask.trim());
        } else {
          // phone or tablet: open the Tara sheet (a side panel on a phone held sideways)
          // and auto-send the question
          SetTaraSheetOpen(true);
          SetChatbotPrefill(ask.trim());
        }
      }
    }

    if (queryStringLoadedRef.current) return; // pattern already loaded from querystring, don't re-apply

    let queryString = window.location.search;

    if (queryString.length > 0) {
      // console.log('qs=', queryString, window.current_user_id)

      if (queryString === '?set=on') { // with this querystring when tradewave-viewer is envoked, it automatically open settings window
        // remove the querystring 
        historyReplace(null, '', window.location.href.split('?')[0]);
        // turn on the settings window


        if (window.current_user_id == '0') { // userid 0 has to login to before can  get the settings window opened

          window.location.href = '/member-login';
        }
        else {
          const timeout = setTimeout(() => {
            //     SetShowSettings(true);
          }, 1000); // display the settings window after 2 seconds - gives time for SV to load
        }
      }

      else {
        SetQparams(queryString)

        let urlParams = new URLSearchParams(queryString);
        let b64 = urlParams.get('o');

        if (b64 === null && urlParams.has(NAMED_PERIOD_PARAM) && token && token.length > 0 && Object.keys(resourceObj).length > 0) {
          const namedLink = parseNamedPeriodLink(queryString, resourceObj);
          if (!namedLink || !enterNamedPeriodRef.current(namedLink)) {
            historyReplace(null, '', window.location.pathname + searchWithoutNamedPeriod(queryString));
          }
          queryStringLoadedRef.current = true;
          SetQueryStringApplied(true);
          return;
        }

        // A valid market catalog and authenticated session are sufficient. An
        // empty opportunity table is a normal state, not a chart dependency.
        if (token && b64 !== null && token.length > 0 && Object.keys(resourceObj).length > 0) {
          const link = parseViewerPatternLink(queryString, resourceObj);
          if (!link) {
            urlParams.delete('o');
            urlParams.delete('direction');
            const remaining = urlParams.toString();
            historyReplace(null, '', window.location.pathname + (remaining ? '?' + remaining : ''));
            queryStringLoadedRef.current = true;
            SetQueryStringApplied(true);
            return;
          }
          const resource_group = link.resource;
          const symbol = link.symbol;
          const date1 = link.date;
          const days_hold = link.days;
          const history_years = link.years;
          SetLinkedPattern(link);


          // SetStartDate(date1)
          // SetSymbol(symbol)
          // SetDaysOut(days_hold)
          // SetSeasonalYears(history_years)
          // SetMonthsAndQtrs('Months & Qtrs')

          SetStartDate(date1)
          SetSymbol(symbol)
          SetDaysOut(days_hold)

          // Parse PE years format: "pe2-10" -> PE cycle="pe2", years="10"
          let parsedPE = 'cons';
          let parsedYears = history_years;
          if (history_years.startsWith('pe') && history_years.includes('-')) {
            const [peType, yearCount] = history_years.split('-');
            parsedPE = peType;
            parsedYears = /^\d+$/.test(yearCount) ? yearCount : '10'; // guard against corrupted values
          } else if (history_years.startsWith('pe')) {
            parsedPE = history_years;
            parsedYears = '10';
          }
          SetPEselected(parsedPE);
          SetSeasonalYears(parsedYears);

          SetMonthsAndQtrs('Months & Qtrs')


          SetConsolidatedSeasonalData([]) //2022-09-27


          let trend_chart_start_date = incrementDate(date1, -trend_chart_left_gap_days); // set to 2 weeks before  - set in common
          SetTrendChartStartDate(trend_chart_start_date)

          SetSelectedSecurity(resource_group)
          setCookie('selectedSecurity', resource_group, 300) // sync cookie so refresh without querystring loads correct group

          // OppTable's settled-URL fetch guard makes the old one-second timing
          // workaround unnecessary. Apply the deep-link state now and claim
          // ownership so a later login/token rerun cannot restore an older
          // default after the user starts interacting.
          oppYearsSelectionOwnedRef.current = true;
          let [y1, y2] = getOppYearsForGroup(resource_group, showPEOpps);
          // The deep link describes the Wave Viewer only. Opportunity Table
          // recurrence is an independently persisted per-market preference and
          // must not inherit Viewer years after a reload.
          const deepLinkOppRecurrence = resolveViewerDeepLinkOpportunityRecurrence(
            parsedYears,
            y1,
            y2,
          )
          SetOppTableYears(deepLinkOppRecurrence.years)
          SetOppTablePartialYears(deepLinkOppRecurrence.partialYears)
          // Don't clear opportunities here: OppTable refetches whenever its
          // resolved URL changes (selectedSecurity / partialYears / oppTableYears
          // etc.). If the cookie already pointed at the pattern's market with
          // matching partial-years, the URL is identical and OppTable.js:317
          // dedupes the refetch; clearing here would leave the table stuck on
          // "Loading..." because the dedupe skips the (legitimately needed) refetch.


          // if (rdd.isMobile && !rdd.isTablet && browserH < browserW) {
          if (!rdd.isMobile) {
            const requestedView = urlParams.get('view');
            const requestedWindow = requestedView === 'evidence' || requestedView === 'trend' ? '0' : '2';
            setCookie('WindowNumber', requestedWindow, 300)
            SetInitialWindowNum(requestedWindow)
          }

          // Querystring loads (from articles/reports) show the current price chart
          // with projection and daily timeframe for first-time visitors
          SetShowProjection(true);
          SetProjectionPeriod('60');
          SetPriceChartTimeframe('daily');
          SetShowEarnings(true);

          // keep the querystring in the URL so users can share pattern links
          queryStringLoadedRef.current = true;
          SetQueryStringApplied(true);
        }
      }
    }

  }, [token, Object.keys(resourceObj).length])

  //-------------------------------------------------------------------------------
  // Keep URL querystring in sync with current pattern so the URL is always shareable
  // Uses pushState for deliberate pattern changes (symbol or startDate) so the
  // browser back button walks through previously viewed patterns.
  //-------------------------------------------------------------------------------
  useEffect(() => {
    if (!queryStringApplied) return;
    if (!symbol || !startDate || !selectedSecurity || !daysOut) return;
    if (Object.keys(resourceObj).length === 0) return;

    // reverse lookup: find resource ID from selectedSecurity name
    let fg_id = null;
    for (const [id, name] of Object.entries(resourceObj)) {
      if (name === selectedSecurity) { fg_id = id; break; }
    }
    if (fg_id === null) return;

    // encode years: consecutive = "10", PE = "pe2-10"
    // guard: seasonalYears must be numeric; if corrupted, don't write bad URL
    const safeYears = /^\d+$/.test(seasonalYears) ? seasonalYears : '10';
    const years_str = PEselected && PEselected !== 'cons'
      ? PEselected + '-' + safeYears
      : safeYears;

    const param_str = fg_id + '|' + symbol + '|' + startDate + '|' + daysOut + '|' + years_str;
    const b64 = window.btoa(param_str);
    // Preserve an explicit landing view while keeping legacy ?o= links unchanged.
    const requestedView = new URLSearchParams(window.location.search).get('view');
    const viewSuffix = requestedView ? '&view=' + encodeURIComponent(requestedView) : '';
    const directionSuffix = chartDirection ? '&direction=' + chartDirection : '';
    // Keep a report's share signature while the exact shared view is open, so a
    // browser refresh still opens it. It drops as soon as the view changes.
    const shareSuffix = sharedPatternAuth ? '&s=' + sharedPatternAuth.share : '';
    // Named period mode shows its own link (?np=...); leaving it writes ?o= again.
    const namedSearch = namedPeriod
      ? namedPeriodLinkSearch({ id: namedPeriod.id, market: fg_id, symbol, years: yearsSpec(seasonalYears, PEselected), leadIn: namedPeriod.leadIn, leadMonth: namedPeriod.leadMonth }, { view: requestedView })
      : '';
    const newUrl = namedPeriod
      ? window.location.pathname + namedSearch
      : window.location.pathname + '?o=' + encodeURIComponent(b64) + viewSuffix + directionSuffix + shareSuffix;
    const historyState = namedPeriod ? { twNamed: namedSearch } : { tw: b64 };

    const patternKey = namedPeriod  // a year switch is a new history entry
      ? 'np|' + namedPeriod.id + '|' + fg_id + '|' + symbol + '|' + (analyticsYear || '') + '|' + (namedPeriod.leadIn || '') + (namedPeriod.leadMonth ? ':' + namedPeriod.leadMonth : '')
      : symbol + '|' + startDate + '|' + (analyticsYear || '');

    // The URL already shows this exact view (e.g. back/forward restored the pattern and the
    // analytics year in two separate renders): never push a duplicate entry, because a push
    // here would erase the browser's forward history.
    const alreadyCurrent = historyInitialized.current
      && keepAnalyticsYearInUrl(newUrl, explicitAnalyticsYearForUrls) === window.location.pathname + window.location.search;

    if (!historyInitialized.current) {
      // first URL write: replace, don't add history entry
      historyReplace(historyState, '', newUrl);
      historyInitialized.current = true;
    } else if (alreadyCurrent) {
      isPopstateNav.current = false;
    } else if (isPopstateNav.current) {
      // back/forward navigation: don't push, just update URL to match state
      isPopstateNav.current = false;
    } else if (patternKey !== prevPatternKey.current && prevPatternKey.current !== '') {
      // deliberate pattern change (symbol or date changed): push new history entry
      historyPush(historyState, '', newUrl);
    } else {
      // minor tweak (days out, years, etc.): update current entry
      historyReplace(historyState, '', newUrl);
    }

    prevPatternKey.current = patternKey;
  }, [symbol, startDate, daysOut, seasonalYears, PEselected, selectedSecurity, Object.keys(resourceObj).length, queryStringApplied, chartDirection, sharedPatternAuth?.share, analyticsYear, namedPeriod?.id, namedPeriod?.leadIn, namedPeriod?.leadMonth])

  //-------------------------------------------------------------------------------
  // Handle browser back/forward button to restore previous patterns
  //-------------------------------------------------------------------------------
  useEffect(() => {
    const handlePopState = (event) => {
      const state = event.state;
      if (!state || (!state.tw && !state.twNamed)) return;
      if (!token || token.length === 0 || Object.keys(resourceObj).length === 0) return;
      if (state.twNamed) {
        // Back/forward onto a named period entry.
        const namedLink = parseNamedPeriodLink(window.location.search, resourceObj);
        if (!namedLink) return;
        isPopstateNav.current = true;
        prevPatternKey.current = 'np|' + namedLink.id + '|' + (namedLink.market || '') + '|' + (namedLink.symbol || '')
          + '|' + (readAnalyticsYearFromUrl(window.location.search) || '') + '|' + (namedLink.leadIn || '') + (namedLink.leadMonth ? ':' + namedLink.leadMonth : '');
        enterNamedPeriodRef.current(namedLink);
        return;
      }
      const restoredLink = parseViewerPatternLink(window.location.search, resourceObj);
      if (!restoredLink) return;
      // Back/forward onto a normal pattern ends named period mode.
      if (exitNamedPeriodRef.current) exitNamedPeriodRef.current({ restore: false });
      const resource_group = restoredLink.resource;
      const sym = restoredLink.symbol;
      const date1 = restoredLink.date;
      const days_hold = restoredLink.days;
      const history_years = restoredLink.years;

      isPopstateNav.current = true;
      prevPatternKey.current = sym + '|' + date1 + '|' + (readAnalyticsYearFromUrl(window.location.search) || '');

      ReactDOM.unstable_batchedUpdates(() => {
      SetLinkedPattern(restoredLink);
      SetStartDate(date1);
      SetSymbol(sym);
      SetDaysOut(days_hold);

      let parsedPE = 'cons';
      let parsedYears = history_years;
      if (history_years.startsWith('pe') && history_years.includes('-')) {
        const [peType, yearCount] = history_years.split('-');
        parsedPE = peType;
        parsedYears = /^\d+$/.test(yearCount) ? yearCount : '10';
      } else if (history_years.startsWith('pe')) {
        parsedPE = history_years;
        parsedYears = '10';
      }
      SetPEselected(parsedPE);
      SetSeasonalYears(parsedYears);

      SetMonthsAndQtrs('Months & Qtrs');
      SetConsolidatedSeasonalData([]);
      let trend_chart_start_date = incrementDate(date1, -trend_chart_left_gap_days);
      SetTrendChartStartDate(trend_chart_start_date);
      SetSelectedSecurity(resource_group);
      });
    };

    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, [token, Object.keys(resourceObj).length])

  //-------------------------------------------------------------------------------------
  useEffect(() => {
    if (selectedSecurity.length > 0 && token.length > 0 && symbol.length > 0) {
      let id = getSelectedIDFromSecuritiesList2(securityTypeList, selectedSecurity);

      let asURL = appserverURL()
      let url = `${asURL}/NameFromTicker/${id}/${symbol}?token=${token}`

      const reqId = ++companyReqRef.current
      twFetch(url)
        .then((res) => {
          return res.json();
        })
        .then((g) => {
          if (reqId !== companyReqRef.current) return // a newer symbol has since been requested - drop this stale response
          if (g && g['name']) SetCompany(g['name'])
        })
        .catch(err => {
          console.log('NameFromTicker error=', err.message)
        })


      // if (token && token.length > 0 && symbol.length > 0 && Object.keys(allowedSymbols).length > 0) {
      //   SetCompany(allowedSymbols[symbol])
      // }
      // else {
      //   SetCompany('');
      // }

    }

  }, [symbol, token])
  //------------------------------------------------------------------------------------------------------------------------------------------------------
  // refresh when mobile orientation changes
  //------------------------------------------------------------------------------------------------------------------------------------------------------
  const refreshPage = () => {
    // The reload drops React state; hand the phone page on screen across it so the
    // other layout reopens the same page (phonePageMemory.js).
    savePhonePageForReload(phonePageMemoryRef.current ? phonePageMemoryRef.current.get() : '');
    // ...and Tara's open panel and conversation (same user, this one reload only).
    saveTaraForReload({ userId: window.current_user_id, open: taraSheetOpenRef.current });
    window.location.reload();
  };
  //------------------------------------------------------------------------------------------------------------------------------------------------------
  // Add an event listener for the 'orientationchange' event and call the refreshPage function when it occurs.
  useEffect(() => {
    window.addEventListener('orientationchange', refreshPage);

    // Clean up the event listener when the component unmounts.
    return () => {
      window.removeEventListener('orientationchange', refreshPage);
    };
  }, []);
  //------------------------------------------------------------------------------------------------------------------------------------------------------
  // Logout: clear this user's localStorage entries before navigation.
  // The header renders a small <form method="POST" action="/logout"> in the
  // Flask-substituted nav, so we intercept on submit (form path) and on
  // anchor-click (legacy/fallback path).
  useEffect(() => {
    const matchLogout = (s) => s === '/logout' || s.endsWith('/logout') || s.indexOf('/logout?') !== -1;
    const handleClick = (ev) => {
      try {
        const a = ev.target && ev.target.closest && ev.target.closest('a[href]');
        if (!a) return;
        const href = a.getAttribute('href') || '';
        if (matchLogout(href)) {
          clearUserStorage();
          clearTaraReloadHandoff();
        }
      } catch (e) { /* never block navigation on a clear-storage error */ }
    };
    const handleSubmit = (ev) => {
      try {
        const f = ev.target && ev.target.closest && ev.target.closest('form');
        if (!f) return;
        const action = (f.getAttribute('action') || '');
        if (matchLogout(action)) {
          clearUserStorage();
          clearTaraReloadHandoff();
        }
      } catch (e) { /* never block navigation on a clear-storage error */ }
    };
    document.addEventListener('click', handleClick, true);
    document.addEventListener('submit', handleSubmit, true);
    return () => {
      document.removeEventListener('click', handleClick, true);
      document.removeEventListener('submit', handleSubmit, true);
    };
  }, []);

  const handleLessonHighlightChatbot = useCallback((on) => {
    SetChatbotIconBlink(on);
  }, []);

  const handleLessonOpenChatbot = useCallback(() => {
    if (!chatbotEnabled) return;
    SetChatbotIconBlink(false);
    SetShowChatbot(true);
  }, [chatbotEnabled]);

  const userContextValue = useMemo(() => ({
    selectedSecurityType,
    resourceObj,
    debug,
    wpUserLevels,
    seasonalAppDivH,
    seasonalAppDivH2,
    browserH,
    browserW,
    rdd,
    token,
    globalTextSize,
    checkboxZoom,
    tableTextSize,
    tableTitleTextSize,
    infoTextSize,
    loggedinUser,
    UITheme,
    SetDialogType,
    SetDialogProp,
    SetInfoBoxVisible,
    onSecuritiesMenuOpen,
  }), [
    selectedSecurityType,
    resourceObj,
    wpUserLevels,
    seasonalAppDivH,
    seasonalAppDivH2,
    browserH,
    browserW,
    token,
    globalTextSize,
    checkboxZoom,
    tableTextSize,
    tableTitleTextSize,
    infoTextSize,
    loggedinUser,
    UITheme,
    onSecuritiesMenuOpen,
  ]);
  //------------------------------------------------------------------------------------------------------------------------------------------------------
  return (

    <>
      {loggedinUser !== '0' && (() => {
        const _ts = getTrialState();
        // Live date-range label of the loaded pattern (matches the bar-chart header),
        // for the Day-3 lesson. Empty when nothing is loaded -> the lesson auto-loads row 1.
        const _lessonRange = symbol
          ? `${seasonalYears}-Year ${symbol} ${String(startDate).substring(5, 10)} to ${incrementDate(startDate, (parseInt(daysOut, 10) || 1) - 1).substring(5, 10)}`
          : '';
        return (
          <>
            {subWelcome && !infoBoxVisible && (
              <SubscriptionWelcomeModal UITheme={UITheme} rdd={rdd} tier={subWelcome.tier} subscriptionEvent={subWelcome.event}
                onClose={() => { try { markSubscriptionWelcomed(); } catch (e) { /* noop */ } setSubWelcome(null); }} />
            )}
            {LEGACY_SEVEN_DAY_LESSONS_ENABLED && (
              <LessonBox UITheme={UITheme} rdd={rdd} hidden={infoBoxVisible || !!subWelcome || taraSheetOpen} dateRangeLabel={_lessonRange} onHighlightChatbot={handleLessonHighlightChatbot} onOpenChatbot={handleLessonOpenChatbot} />
            )}
            {showGettingStartedVideo && !subWelcome && !infoBoxVisible && !convCard && (
              <GettingStartedVideoModal UITheme={UITheme} onClose={closeGettingStartedVideo} />
            )}
            {showWhatsNew && !showGettingStartedVideo && !subWelcome && !infoBoxVisible && (
              <WhatsNewDialog UITheme={UITheme} onClose={() => SetShowWhatsNew(false)} />
            )}
            {/* Phones: no floating button. It sat over the table footer (expand control,
                filter arrow, last Price, the long/short pill) on every phone. The video
                still opens by itself on first sign-in, and every phone page has "?" help
                with Video Guides. Portrait tablets keep the button. */}
            {rdd.isMobile && rdd.isTablet && !(browserH < browserW) && !showGettingStartedVideo && !taraSheetOpen && (
              <button
                type="button"
                className="tw-getting-started-video-mobile-button"
                aria-label="Watch Getting Started video"
                title="Watch Getting Started video"
                onClick={() => SetShowGettingStartedVideo(true)}
              >
                <MdOndemandVideo aria-hidden="true" />
              </button>
            )}
            {_ts.onTrial && _ts.daysRemaining != null && !taraSheetOpen && (
              <div style={{ position: 'fixed', bottom: '86px', right: '18px', zIndex: 9000 }}>
                <DaysRemainingPill UITheme={UITheme} daysRemaining={_ts.daysRemaining} totalDays={7}
                  onClick={() => setConvCard({ nonConverter: false })} />
              </div>
            )}
            {convCard && !infoBoxVisible && (
              <TrialConversionCard UITheme={UITheme} rdd={rdd} nonConverter={convCard.nonConverter}
                onClose={() => setConvCard(null)}
                onPick={(t) => { setConvCard(null); const yr = String(t).endsWith(':yearly'); const tt = String(t).replace(':yearly', ''); window.location.href = `/api/stripe/create-checkout?tier=${tt}&period=${yr ? 'yearly' : 'monthly'}`; }} />
            )}
            {askBanner && _ts.onTrial && (
              <div style={{ position: 'fixed', top: 0, left: 0, right: 0, zIndex: 9500, background: 'linear-gradient(90deg, rgb(40,33,60), rgb(30,27,42))', color: 'rgb(220,220,225)', borderBottom: '1px solid rgb(60,55,80)', padding: '8px 34px 8px 16px', fontSize: '13px', textAlign: 'center', letterSpacing: '.01em' }}>
                You're In - 7 Days of Full Access. Here's the Evidence You Asked For.
                <button onClick={() => setAskBanner(false)} style={{ position: 'absolute', right: '12px', top: '5px', background: 'none', border: 'none', color: 'rgb(150,148,160)', cursor: 'pointer', fontSize: '15px' }}>&times;</button>
              </div>
            )}
          </>
        );
      })()}
      {sessionExpired && (
        <div style={{
          position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, zIndex: 99999,
          backgroundColor: 'rgba(0,0,0,0.7)', display: 'flex', alignItems: 'center',
          justifyContent: 'center', fontFamily: 'system-ui, sans-serif',
        }}>
          <div style={{
            backgroundColor: '#1e1e2e', color: '#e0e0e0', borderRadius: '12px',
            padding: '28px 36px', maxWidth: '420px', textAlign: 'center',
            border: '1px solid rgba(255,255,255,0.1)',
          }}>
            <div style={{ fontSize: '18px', fontWeight: 600, marginBottom: '8px' }}>Session Expired</div>
            <div style={{ fontSize: '14px', opacity: 0.7, marginBottom: '20px', lineHeight: 1.5 }}>
              Your session has expired due to inactivity. Click below to refresh.
              Your last loaded pattern will be restored automatically.
            </div>
            <button onClick={() => window.location.reload()} style={{
              backgroundColor: '#3b82f6', color: '#fff', border: 'none', borderRadius: '8px',
              padding: '10px 28px', fontSize: '15px', fontWeight: 600, cursor: 'pointer',
            }}>
              Reload TradeWave
            </button>
          </div>
        </div>
      )}
      {loggedinUser === '0' && !debug && !arrivedViaPatternLink.current && (
        <div style={{
          position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, zIndex: 99999,
          backgroundColor: 'rgba(0,0,0,0.85)', display: 'flex', alignItems: 'center',
          justifyContent: 'center', fontFamily: 'system-ui, sans-serif',
        }}>
          <div style={{
            backgroundColor: '#1e1e2e', color: '#e0e0e0', borderRadius: '12px',
            padding: '36px 44px', maxWidth: '460px', textAlign: 'center',
            border: '1px solid rgba(255,255,255,0.1)',
          }}>
            <div style={{ fontSize: '22px', fontWeight: 700, marginBottom: '2px', color: '#fff' }}>
              Markets Repeat
            </div>
            <div style={{ fontSize: '18px', fontWeight: 600, marginBottom: '6px', color: 'rgb(100, 180, 255)' }}>
              TradeWave Finds the Patterns
            </div>
            <div style={{ fontSize: '14px', opacity: 0.5, marginBottom: '20px' }}>
              Free account. No credit card. Takes 30 seconds.
            </div>
            <div style={{ fontSize: '15px', opacity: 0.75, marginBottom: '28px', lineHeight: 1.7, textAlign: 'left' }}>
              <div style={{ marginBottom: '8px' }}>TradeWave scans {new Date().getFullYear() - 1928} years of market history to surface seasonal patterns for you to judge. Sign up and get:</div>
              <div style={{ paddingLeft: '8px' }}>&#10003; Top 5 ranked patterns delivered daily</div>
              <div style={{ paddingLeft: '8px' }}>&#10003; Stocks, ETFs, futures, forex, crypto, and more</div>
              <div style={{ paddingLeft: '8px' }}>&#10003; AI assistant to explain patterns and suggest strategies</div>
              <div style={{ paddingLeft: '8px' }}>&#10003; Portfolio manager to track your seasonal trades</div>
            </div>
            <div style={{ display: 'flex', gap: '12px', justifyContent: 'center', flexWrap: 'wrap' }}>
              <button onClick={() => window.location.href = '/register/?lid=1'} style={{
                backgroundColor: '#3b82f6', color: '#fff', border: 'none', borderRadius: '8px',
                padding: '12px 32px', fontSize: '15px', fontWeight: 600, cursor: 'pointer',
              }}>
                Sign Up Free
              </button>
              <button onClick={() => window.location.href = '/member-login/'} style={{
                backgroundColor: 'transparent', color: '#93b5f6', border: '1px solid rgba(100,180,255,0.3)', borderRadius: '8px',
                padding: '12px 32px', fontSize: '15px', fontWeight: 600, cursor: 'pointer',
              }}>
                Login
              </button>
            </div>
          </div>
        </div>
      )}
      {loggedinUser === '0' && !debug && arrivedViaPatternLink.current && (
        <div style={{
          position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, zIndex: 99999,
          backgroundColor: 'rgba(0,0,0,0.85)', display: 'flex', alignItems: 'center',
          justifyContent: 'center', fontFamily: 'system-ui, sans-serif',
        }}>
          <div style={{
            backgroundColor: '#1e1e2e', color: '#e0e0e0', borderRadius: '12px',
            padding: '36px 44px', maxWidth: '500px', width: '90%', textAlign: 'center',
            border: '1px solid rgba(255,255,255,0.1)',
          }}>
            <div style={{ fontSize: '22px', fontWeight: 700, marginBottom: '6px', color: '#fff' }}>
              This pattern is waiting for you
            </div>
            <div style={{ fontSize: '14px', opacity: 0.5, marginBottom: '20px' }}>
              Free account. No credit card. Takes 30 seconds.
            </div>
            <div style={{ fontSize: '15px', opacity: 0.75, marginBottom: '28px', lineHeight: 1.7, textAlign: 'left' }}>
              <div style={{ marginBottom: '8px' }}>Sign up and you'll get:</div>
              <div style={{ paddingLeft: '8px' }}>&#10003; This pattern, plus the top 5 ranked patterns every day</div>
              <div style={{ paddingLeft: '8px' }}>&#10003; 10,000+ securities across {new Date().getFullYear() - 1928} years of data</div>
              <div style={{ paddingLeft: '8px' }}>&#10003; AI assistant to explain patterns and suggest strategies</div>
              <div style={{ paddingLeft: '8px' }}>&#10003; Portfolio tracking to monitor your trades</div>
            </div>
            <div style={{ display: 'flex', gap: '12px', justifyContent: 'center', flexWrap: 'wrap' }}>
              <button onClick={() => window.location.href = '/register/?lid=1'} style={{
                backgroundColor: '#3b82f6', color: '#fff', border: 'none', borderRadius: '8px',
                padding: '12px 32px', fontSize: '15px', fontWeight: 600, cursor: 'pointer',
              }}>
                Sign Up Free
              </button>
              <button onClick={() => window.open('/member-login/', '_blank')} style={{
                backgroundColor: 'transparent', color: '#93b5f6', border: '1px solid rgba(100,180,255,0.3)', borderRadius: '8px',
                padding: '12px 32px', fontSize: '15px', fontWeight: 600, cursor: 'pointer',
              }}>
                Login
              </button>
            </div>
          </div>
        </div>
      )}
      <UserContext.Provider value={userContextValue} >
        {securitiesTipAnchor && <SecuritiesMenuTip anchor={securitiesTipAnchor} UITheme={UITheme}
          onAcknowledge={acknowledgeSecuritiesMenuTip} onDismiss={dismissSecuritiesMenuTip} />}
        {showSecuritiesGroupSettings && <SecuritiesGroupSettings {...chartProps} {...chartSetProps} />}

        {/* had to add test !rdd.isMobile only for safari on ipad */}
        {/*
            Nested ErrorBoundary wraps each layout root so a crash in DesktopLayout
            (chart canvas, OppTable, etc.) doesn't kill the whole shell - the user
            sees a localized "panel encountered an error" + reload-only-this-panel
            UI, not the full-screen "Session interrupted" outer fallback.
            Pattern: wrap any high-risk subtree (chart canvas, settings dialog,
            reports dashboard, watchlist editor) with <ErrorBoundary name="X">.
        */}
        <BrowserView>
          {
            !rdd.isMobile
            &&
            <ErrorBoundary name="DesktopLayout">
              <DesktopLayout {...chartProps} {...chartSetProps} />
            </ErrorBoundary>
          }
        </BrowserView>

        <MobileView>
          {
            rdd.isTablet && browserH < browserW
            &&
            <ErrorBoundary name="DesktopLayout-Tablet">
              <DesktopLayout {...chartProps} {...chartSetProps} />
            </ErrorBoundary>
          }
          {
            !rdd.isTablet && browserH < browserW
            &&
            <ErrorBoundary name="MobileLayoutL">
              <MobileLayoutL {...chartProps} {...chartSetProps} {...browserH} {...browserW} />
            </ErrorBoundary>
          }
          {
            browserH > browserW
            &&
            <ErrorBoundary name="MobileLayoutP">
              <MobileLayoutP {...chartProps} {...chartSetProps} {...browserH} {...browserW} />
            </ErrorBoundary>
          }
        </MobileView>
      </UserContext.Provider>
    </>

  );
}

export default App;
