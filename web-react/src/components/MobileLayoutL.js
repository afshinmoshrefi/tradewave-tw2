import React, { useState, useContext, useEffect, useMemo, useRef } from "react"
import SeasonalBarChart from './SeasonalBarChart'
import StockLineChart from './StockLineChart'
import TradeDetailMobile from "./TradeDetailMobile"
import OppTable from './OppTable'
import './styles/MobileLayoutL.css'
import AddGC from './AddGC'
import { UserContext } from './UserContext'
import GenericLineChart from './GenericLineChart'
import { TrendChartSlot } from './NamedPeriodTrendChart'
import { namedPeriodStatsWindow, viewWindow } from './namedPeriod'
import { Swiper, SwiperSlide } from "swiper/react";
import HelpPanelPopup from './HelpPanelPopup'
import InfoPopup from './InfoPopup'
import ReportsDashboard from './ReportsDashboard';
import PortfolioSettings from './PortfolioSettings';
import WatchlistSettings from './WatchlistSettings';
import OppNote from "./OppNote"
import Settings from './Settings'
import PopulatePortfolio from './PopulatePortfolio'
import TradeInstrument from "./TradeInstrument"
import PublishArticle from "./PublishArticle";
import AutoTrade from "./AutoTrade"
import TradeReport from "./PortfolioTradeReport"
import AIScorePanel from './AIScorePanel'
import PhoneChartHelp from './PhoneChartHelp'
import PhonePageIndicator from './PhonePageIndicator'
import PhoneShareButton from './PhoneShareButton'
import { BsListUl, BsQuestionCircle, BsChatDots, BsXLg } from "react-icons/bs"
import { liveSwiper } from './swiperInstance'
import { supportsAIScoreSlide, getLandscapeSlides, resolveLandscapeSlideIndex, resolveTaraLandscapeSlideIndex } from './bottomSlides'
import { FEATURES } from './featureFlags'
import { patternSummary } from './patternSummary'
import { useTaraPhonePanelRequest, taraPanelRequestIsPending } from './taraPhonePanel'
import { cumulativeSeries, loadedPatternRecord } from './phonePatternStats'
import { useFitLevel } from './useFitLevel'


// Import Swiper styles
import "swiper/swiper.min.css";
import "swiper/components/pagination/pagination.min.css"
import "swiper/components/navigation/navigation.min.css"

// import Swiper core and required modules
import SwiperCore, { Pagination, Navigation, Virtual } from 'swiper/core';

// install Swiper modules
SwiperCore.use([Pagination, Navigation, Virtual]);

// Loaded on first open only, like the desktop panel and the portrait sheet.
const Chatbot = React.lazy(() => import('./Chatbot'))

// The stats page's "nothing loaded" line. Portrait says "the table below"; here the
// table is the first carousel page.
export const LANDSCAPE_EMPTY_PROMPT = 'Tap a row in the table on page 1 to load a pattern'


// Phone held sideways. Same pages, order, help, page indicator, pattern summary and Tara
// as phone portrait (MobileLayoutP). The one difference is the opportunity table: there
// is no room for it under the chart, so it is the first carousel page.
const MobileLayoutL = (props) => {


    const { seasonalAppDivH2, debug, loggedinUser, browserW } = useContext(UserContext)

    // Cumulative Return page: the pattern line and the S&P benchmark line. Each is derived
    // from the data it is drawn from, so it redraws whenever THAT data arrives (same as
    // portrait). The benchmark arrives after the pattern; computing both in one effect
    // that did not list it is why this page used to show one line.
    const cumulativePattern = useMemo(
        () => cumulativeSeries(props.seasonalBarChartData, props.barChartLongOrShort),
        [props.seasonalBarChartData, props.barChartLongOrShort])
    const cumulativeBenchmark = useMemo(
        () => cumulativeSeries(props.compareSecurityBarChartData, props.compareSecurityLongOrShort),
        [props.compareSecurityBarChartData, props.compareSecurityLongOrShort])

    // AI Scores page ONLY on the markets that are actually scored (US stocks + ETFs).
    const hasAIScores = supportsAIScoreSlide(props.selectedSecurity)
    const landscapeSlides = getLandscapeSlides({ hasAIScores })

    // auto switch displayed chart by an event not swipe.
    // Accepts a semantic page name ('opp_table', 'bar_chart', 'ai_scores', ...) or one of
    // the numbers shared chart headers still pass on a landscape phone (0 table, 1 bar
    // chart, 2 price chart, 5 trend chart). bottomSlides.js keeps each number on the
    // page it always meant, whatever the on-screen order is.
    const chartTo = (destination) => {
        const idx = resolveLandscapeSlideIndex(destination, { hasAIScores })
        const swiper = liveSwiper(props.swiper)
        if (idx >= 0 && swiper) swiper.slideTo(idx)
    }

    // Tara asked for a chart panel: move to the landscape page that shows it.
    useTaraPhonePanelRequest({
        request: props.taraBottomSlideRequest,
        pending: taraPanelRequestIsPending(props.taraBottomSlideRequest, props.taraActionState),
        swiper: props.swiper,
        hasAIScores,
        onApplied: props.ReportTaraBottomSlideApplied,
        resolveIndex: resolveTaraLandscapeSlideIndex,
    })

    // Page indicator: which page is on screen. Keeping the user on the same PAGE when the
    // AI Scores page comes or goes (it renumbers the pages after it), and reopening the
    // page from before a rotation, belong to App's page memory alone (phonePageMemory.js).
    // This layout used to re-seat the carousel itself as well; after a rotation its stale
    // idea of the page overrode the restore and AI Scores came back as the bar chart.
    const [activeSlideIndex, SetActiveSlideIndex] = useState(0)
    const syncActiveSlide = (swiper) => {
        const live = liveSwiper(swiper)
        if (live && Number.isInteger(live.activeIndex)) SetActiveSlideIndex(live.activeIndex)
    }
    const pageChanged = syncActiveSlide
    useEffect(() => {
        const t = setTimeout(() => syncActiveSlide(props.swiper), 0)
        return () => clearTimeout(t)
    }, [hasAIScores, props.swiper]) // eslint-disable-line react-hooks/exhaustive-deps

    // Every "?" opens phone help for the page on screen, not the desktop help panel.
    // The chart components still call SetVideosBoxVisible(true); they get a wrapper.
    const [phoneHelpSlide, SetPhoneHelpSlide] = useState(null)
    const activeSlideName = () => {
        const swiper = liveSwiper(props.swiper)
        return landscapeSlides[swiper ? swiper.activeIndex : 0] || 'opp_table'
    }
    const openPhoneHelp = (slide) => SetPhoneHelpSlide(slide || activeSlideName())

    // Tara: a side panel on the right of the screen; the chart keeps the room on the left.
    const [refitTick, SetRefitTick] = useState(0)
    const taraOpen = !!(props.chatbotEnabled && props.taraSheetOpen)
    const noPattern = !props.symbol
    const summary = FEATURES.phonePatternSummary
        ? patternSummary({ symbol: props.symbol, ...viewWindow(props), stats: props.tradeDetailData })
        : null

    // The summary must never lose its median to an ellipsis: when the full line does not
    // fit beside the name, step to the next shorter wording of the SAME numbers (portrait
    // does the same, useFitLevel.js).
    const summaryRef = useRef(null)
    const summaryLevel = useFitLevel(summaryRef, summary ? `${summary.text}|${props.company}|${browserW}|${taraOpen ? 'tara' : ''}` : '', summary ? summary.variants.length - 1 : 0)
    const summaryText = summary ? summary.variants[summaryLevel] : ''

    const carouselProps = {
        ...props,
        phoneFitKey: `${taraOpen ? 'tara' : ''}|${refitTick}`,
        SetVideosBoxVisible: (visible) => (visible ? openPhoneHelp() : props.SetVideosBoxVisible(visible)),
    }
    // A row tap loads the pattern; the table fills this whole page, so show its chart.
    const tableProps = {
        ...carouselProps,
        onOpportunityRowTap: () => chartTo('bar_chart'),
    }

    // After the first open, keep Tara mounted while hidden so the chat history and
    // any chart change in progress survive closing the panel (same as portrait).
    const [taraHasOpened, SetTaraHasOpened] = useState(false)
    useEffect(() => { if (taraOpen) SetTaraHasOpened(true) }, [taraOpen])
    // While Tara is open the bar and the carousel take the width that is left of her
    // panel (CSS, .app-container-l--tara), so the chart is whole instead of half covered.
    // Swiper sizes its slides in pixels and the charts follow their boxes: tell both the
    // room changed, now and once more when the layout has settled.
    const refitDone = useRef(taraOpen)
    useEffect(() => {
        if (refitDone.current === taraOpen) return undefined
        refitDone.current = taraOpen
        const refit = () => {
            const swiper = liveSwiper(props.swiper)
            if (swiper && typeof swiper.update === 'function') swiper.update()
            window.dispatchEvent(new Event('resize'))
            // The pages that fit their text to their width (the trend strip) measure
            // again now that the slide has its new width.
            SetRefitTick(tick => tick + 1)
        }
        const timers = [setTimeout(refit, 0), setTimeout(refit, 300)]
        return () => timers.forEach(clearTimeout)
    }, [taraOpen]) // eslint-disable-line react-hooks/exhaustive-deps
    // Tara's "Show the table" link closes her panel; here the table is a page of its own.
    const closeTaraToTable = (open) => {
        props.SetTaraSheetOpen(open)
        if (!open) chartTo('opp_table')
    }

    let resizeWindow = () => {
        if (!debug) {
            var headerDiv = document.getElementById('main-header');
            var footerDiv = document.getElementsByClassName('et-l')[0]; // custom footers have class css not id
            var pageContainerDiv = document.getElementById('page-container');
            if (footerDiv) footerDiv.style.cssText = "display:none !important" //am
            if (pageContainerDiv) {
                pageContainerDiv.style.paddingTop = "0px !important"
                pageContainerDiv.style.cssText = "margin-top: -1px !important"
            }
            window.scrollTo(0, headerDiv?.clientHeight ?? 0);
        }
    };

    setTimeout(function () { resizeWindow(); }, 500);
    setTimeout(function () { resizeWindow(); }, 1000);



    // First page when this layout's Swiper comes up. App has already put back the page
    // that was on screen before a rotation, if this carousel has it (pageRestored).
    // Otherwise: nothing loaded and nothing on its way -> the table, the only page with
    // something on it; a pattern is loaded -> its bar chart. A pattern named in the URL
    // (a link, or the reload a rotation causes) arrives a moment after the first render.
    const pageRestored = useRef(false)
    const holdTableOnce = useRef(false)
    const startedSwiper = useRef(null)
    useEffect(() => {
        const swiper = liveSwiper(props.swiper)
        if (!swiper || startedSwiper.current === swiper) return
        startedSwiper.current = swiper
        const tableIdx = resolveLandscapeSlideIndex('opp_table', { hasAIScores })
        const patternOnItsWay = !props.symbol && /[?&]o=/.test(window.location.search)
        if (!props.symbol && !patternOnItsWay) {
            if (swiper.activeIndex !== tableIdx) swiper.slideTo(tableIdx, 0)
        } else if (!pageRestored.current && props.symbol && swiper.activeIndex === tableIdx) {
            swiper.slideTo(resolveLandscapeSlideIndex('bar_chart', { hasAIScores }), 0)
        }
        // The table was the page before the rotation: its pattern coming back from the
        // URL is not a reason to leave it.
        holdTableOnce.current = pageRestored.current && patternOnItsWay && swiper.activeIndex === tableIdx
        pageChanged(swiper)
    }, [props.swiper]) // eslint-disable-line react-hooks/exhaustive-deps

    // A new pattern arrived while the table is on screen (a row tap, a link, the watchlist,
    // a saved report): show its bar chart. On any chart page the user stays where they
    // are; this used to throw every change, including a drag on the trend chart, back to
    // the bar chart.
    const patternKey = [props.symbol, props.startDate, props.daysOut, props.seasonalYears].join('|')
    const lastPatternKey = useRef(patternKey)
    useEffect(() => {
        if (lastPatternKey.current === patternKey) return
        lastPatternKey.current = patternKey
        const swiper = liveSwiper(props.swiper)
        if (!swiper || !props.symbol) return
        if (holdTableOnce.current) { holdTableOnce.current = false; return }
        if (landscapeSlides[swiper.activeIndex] === 'opp_table') chartTo('bar_chart')
    }, [patternKey, props.swiper]) // eslint-disable-line react-hooks/exhaustive-deps



    const appContainerL = {
        height: seasonalAppDivH2
    }


    return (
        <div className={"app-container-l" + (taraOpen ? " app-container-l--tara" : "")} style={appContainerL} >



            {props.infoBoxVisible && <InfoPopup {...props} />}
            {props.videosBoxVisible && <HelpPanelPopup onClose={() => props.SetVideosBoxVisible(false)} />}
            {phoneHelpSlide && (
                <PhoneChartHelp
                    slide={phoneHelpSlide}
                    landscape
                    theme={props.UITheme}
                    onClose={() => SetPhoneHelpSlide(null)}
                    onOpenVideos={() => { SetPhoneHelpSlide(null); window.dispatchEvent(new Event('tw-getting-started-video-open')) }}
                />
            )}
            {props.reportsDashVisible && <ReportsDashboard {...props} chartTo={chartTo} />}
            {/* forceGC: the Remind me bell's Edit link always means the calendar dialog */}
            {props.addGCVisible && props.selectedPortfolio[0] === '&' && !props.googleCalendarDict['forceGC'] && <TradeInstrument {...props} />}
            {props.addGCVisible && (props.selectedPortfolio[0] !== '&' || props.googleCalendarDict['forceGC']) && <AddGC {...props} />}
            {props.showPortfolioSettings && <PortfolioSettings {...props} />}
            {props.showWatchlistSettings && <WatchlistSettings {...props} />}
            {props.showOppNote && <OppNote {...props} />}
            {props.showSettings && <Settings {...props} />}
            {/* showDialog is an array being used instead of individual show vars 11/18/2023*/}
            {props.showPopulatePortfolio && <PopulatePortfolio {...props} />}

            {props.showAutoTrade && <AutoTrade {...props} />}
            {props.showTradeReport && <TradeReport {...props} />}

            {props.showArticlePublish && <PublishArticle {...props} />}

            {/* One slim bar for everything portrait spreads over a title bar and a strip
                under the chart: a sideways phone has no height to spare. */}
            <div className="l-title-bar" data-phone-landscape-bar>
                <div className="l-title-text">
                    <span className={"l-title-company" + (summary ? " l-title-company--with-summary" : "")}>{noPattern ? 'Choose a Pattern' : props.company}</span>
                    {summary && <span ref={summaryRef} className="p-pattern-summary" aria-label={summary.spoken}>{summaryText}</span>}
                </div>
                <PhonePageIndicator slides={landscapeSlides} activeIndex={activeSlideIndex} onJump={chartTo} />
                {!noPattern &&
                    <PhoneShareButton
                        className="l-bar-btn"
                        swiper={props.swiper}
                        slides={landscapeSlides}
                        activeIndex={activeSlideIndex}
                        theme={props.UITheme}
                        info={{ symbol: props.symbol, company: props.company, ...viewWindow(props), years: props.seasonalYears }}
                    />
                }
                {loggedinUser !== '0' &&
                    <button type="button" className="l-bar-btn" aria-label="Watchlist settings" onClick={() => props.SetShowWatchlistSettings(true)}>
                        <BsListUl size={16} aria-hidden="true" style={{ fill: props.showWatchlistSettings ? 'cyan' : 'white' }} />
                    </button>
                }
                {(props.chatbotEnabled && typeof props.SetTaraSheetOpen === 'function') &&
                    <button
                        type="button"
                        className="tara-phone-launcher"
                        aria-label="Open Tara, TradeWave AI guide"
                        onClick={() => {
                            props.SetTaraSheetOpen(true)
                            if (props.onChatbotIconClick) props.onChatbotIconClick()
                        }}
                    >
                        <BsChatDots aria-hidden="true" size={16} className={props.chatbotIconBlink ? 'chatbot-icon-blink' : ''} />
                    </button>
                }
            </div>

            <div className="l-content" >

                <Swiper
                    onSwiper={(s) => { pageRestored.current = props.setSwiper(s) === true; pageChanged(s) }}
                    onSlideChange={pageChanged}
                    onActiveIndexChange={pageChanged}
                    onSlidesLengthChange={syncActiveSlide}
                    navigation={false}
                    className="mySwiper"
                >

                    {/* Order = bottomSlides.js LANDSCAPE_SLIDES: the table, then the portrait pages. */}
                    <SwiperSlide data-phone-slide="opp_table">
                        <OppTable key={props.analyticsDataKey} {...tableProps} chartTo={chartTo} />
                    </SwiperSlide>
                    <SwiperSlide data-phone-slide="bar_chart">
                        <SeasonalBarChart key={props.analyticsDataKey} {...carouselProps} chartTo={chartTo} />
                    </SwiperSlide>
                    <SwiperSlide data-phone-slide="seasonal_chart">
                        <TrendChartSlot {...carouselProps} chartTitle="Seasonal Chart" chartData={props.consolidatedSeasonalData} chartTo={chartTo} />
                    </SwiperSlide>
                    <SwiperSlide data-phone-slide="trade_detail">
                        <div className="report-div-body-ml">
                            <TradeDetailMobile {...carouselProps} {...(props.namedPeriod ? namedPeriodStatsWindow(props.namedPeriodData && props.namedPeriodData.period) : {})} chartTo={chartTo} emptyPrompt={LANDSCAPE_EMPTY_PROMPT} />
                        </div>
                    </SwiperSlide>
                    {hasAIScores && (
                        <SwiperSlide data-phone-slide="ai_scores">
                            <button type="button" className="phone-page-help" aria-label="What is this page?" onClick={() => openPhoneHelp('ai_scores')}>
                                <BsQuestionCircle size={18} aria-hidden="true" />
                            </button>
                            <AIScorePanel
                                patternRecord={loadedPatternRecord(props.tradeDetailData, props.daysOut, props.barChartLongOrShort)}
                                compact
                                viewModel={props.opportunityAIState}
                                active={true}
                                tooltipsEnabled={props.tooltipSW}
                            />
                        </SwiperSlide>
                    )}
                    <SwiperSlide data-phone-slide="price_chart">
                        <button type="button" className="phone-page-help" aria-label="What is this page?" onClick={() => openPhoneHelp('price_chart')}>
                            <BsQuestionCircle size={18} aria-hidden="true" />
                        </button>
                        <StockLineChart key={props.analyticsDataKey} {...carouselProps} chartTo={chartTo} />
                    </SwiperSlide>
                    <SwiperSlide data-phone-slide="cumulative_return">
                        <div className="report-div-mp">
                            <GenericLineChart {...carouselProps} chartTitle="Cumulative Return" chartData={cumulativePattern['cdata']} chartLabels={cumulativePattern['cdataL']} chartTo={chartTo} chartDataCompare={cumulativeBenchmark['cdata']} />
                        </div>
                    </SwiperSlide>

                </Swiper>

            </div>

            {/* Tara stays mounted once opened; the carousel stays mounted underneath. */}
            {(taraOpen || (taraHasOpened && props.chatbotEnabled)) && (
                <div className="tara-phone-sheet tara-phone-sheet--side" role="dialog" aria-label="Tara chat" style={{ display: taraOpen ? 'flex' : 'none' }}>
                    <div className="tara-phone-sheet-head">
                        <span className="tara-phone-sheet-dot" aria-hidden="true" />
                        <span className="tara-phone-sheet-title">Tara</span>
                        <span className="tara-phone-sheet-hint">The chart follows the chat</span>
                        <button type="button" className="tara-phone-sheet-close" aria-label="Close Tara" onClick={() => props.SetTaraSheetOpen(false)}>
                            <BsXLg aria-hidden="true" size={16} />
                        </button>
                    </div>
                    <div className="tara-phone-sheet-body">
                        <React.Suspense fallback={null}>
                            <Chatbot {...props} compact sidePanel hasAIScores={hasAIScores} chartTo={chartTo} SetTaraSheetOpen={closeTaraToTable} />
                        </React.Suspense>
                    </div>
                </div>
            )}

        </div>
    )
}

export default MobileLayoutL
