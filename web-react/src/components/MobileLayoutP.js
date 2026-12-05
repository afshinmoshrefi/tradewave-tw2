import React, { useState, useEffect, useContext, useMemo, useRef } from "react"
import SeasonalBarChart from './SeasonalBarChart'
import GenericLineChart from './GenericLineChart'
import StockLineChart from './StockLineChart'
import SeasonalChart from './SeasonalChart'
import OppTable from './OppTable'
import './styles/MobileLayoutP.css'
import { UserContext } from './UserContext'
import TradeDetailMobile from "./TradeDetailMobile"
import AddGC from './AddGC'
import InfoPopup from './InfoPopup'
import InfoPopupHelp from './InfoPopupHelpMobileP'
import HelpPanelPopup from './HelpPanelPopup'
import { Swiper, SwiperSlide } from "swiper/react";
import ReportsDashboard from './ReportsDashboard'
// import TradeDetail from './TradeDetail'
import PortfolioSettings from './PortfolioSettings'
import WatchlistSettings from './WatchlistSettings'
import OppNote from "./OppNote"
import Settings from './Settings'
import { SlSettings } from "react-icons/sl";
import { BsListUl, BsFillCaretDownFill, BsFillCaretUpFill, BsQuestionCircle } from "react-icons/bs";
import PopulatePortfolio from './PopulatePortfolio'
import TradeInstrument from "./TradeInstrument"
import PublishArticle from "./PublishArticle";
import AutoTrade from "./AutoTrade"
import TradeReport from "./PortfolioTradeReport"
import AIScorePanel from './AIScorePanel'
import { supportsAIScoreSlide, resolveMobileSlideIndex, getMobileSlides } from './bottomSlides'
import PhoneChartHelp from './PhoneChartHelp'
import { FEATURES } from './featureFlags'
import { patternSummary } from './patternSummary'
import { useFitLevel } from './useFitLevel'
import { useTaraPhonePanelRequest, taraPanelRequestIsPending } from './taraPhonePanel'
import { liveSwiper } from './swiperInstance'
import { BsXLg, BsChevronDoubleDown } from "react-icons/bs";
import PhonePageIndicator from './PhonePageIndicator'
import { PHONE_EMPTY_PROMPT } from './TradeDetailMobile'
import { cumulativeSeries } from './phonePatternStats'


// Import Swiper styles
import "swiper/swiper.min.css";
import "swiper/components/pagination/pagination.min.css"
import "swiper/components/navigation/navigation.min.css"

// import Swiper core and required modules
import SwiperCore, { Pagination, Navigation, Virtual } from 'swiper/core';

// install Swiper modules
SwiperCore.use([Pagination, Navigation, Virtual]);

// Loaded on first open only, like the desktop panel.
const Chatbot = React.lazy(() => import('./Chatbot'))




// The loaded pattern's own win/loss record, in the shape the AI panel's Historical Record
// row expects. The scorer supplies a record only for the shorter comparison horizons it
// recalculates, so the card for the pattern's OWN duration has none; this is the same
// figure the Wave Stats panel shows, so the two can never disagree (defect TW-R14-03).
const loadedPatternRecord = (stats, calendarDays, direction) => {
    if (!stats || typeof stats !== 'object') return null
    const winners = Number(stats['Num Winners'])
    const losers = Number(stats['Num Losers'])
    if (!Number.isFinite(winners) || !Number.isFinite(losers)) return null
    const sampleSize = winners + losers
    if (sampleSize <= 0) return null
    const days = Number(calendarDays)
    if (!Number.isFinite(days) || days <= 0) return null
    return { sampleSize, positiveYears: winners, calendarDays: days, direction }
}

const MobileLayoutP = (props) => {



    // console.log(browserH,browserW,rdd.isTablet)
    const { seasonalAppDivH2, debug, rdd, loggedinUser, browserW } = useContext(UserContext)


    const [tradeReportData, SetTradeReportData] = useState({ 'heading': 'heading value' })


    const [vtTradeDetail, SetVtTradeDetail] = useState({ 'Symbol': props.symbol, 'Trade Direction': 'long', 'Entry Date': props.startDate, 'Calendar Days Hold': props.daysOut })

    // Cumulative Return page: the pattern line and the S&P benchmark line. Each is derived
    // from the data it is drawn from, so it redraws whenever THAT data arrives. The
    // benchmark is fetched after the pattern; it used to be computed in an effect that
    // did not list it, so the legend named a line that was never drawn.
    const cumulativePattern = useMemo(
        () => cumulativeSeries(props.seasonalBarChartData, props.barChartLongOrShort),
        [props.seasonalBarChartData, props.barChartLongOrShort])
    const cumulativeBenchmark = useMemo(
        () => cumulativeSeries(props.compareSecurityBarChartData, props.compareSecurityLongOrShort),
        [props.compareSecurityBarChartData, props.compareSecurityLongOrShort])
    const cumulativeGrowth = cumulativePattern['cdata']
    const cumulativeGrowthL = cumulativePattern['cdataL']
    const cumulativeGrowthCompare = cumulativeBenchmark['cdata']



    // if true show 4 windows in 1 windows.  if false show 1 at a time
    const [showDetail4, SetShowDetail4] = useState(true)





    // const [touchStart, setTouchStart] = useState(0);
    // const [touchEnd, setTouchEnd] = useState(0);

    // const swiperRef = useRef(null);
    // const [swiper, setSwiper] = useState(null);

    // AI Scores ride between the bar chart and the price chart, but ONLY on the
    // markets that are actually scored (US stocks + ETFs). Same allowlist the
    // desktop lower carousel uses, so the two layouts cannot disagree.
    const hasAIScores = supportsAIScoreSlide(props.selectedSecurity)

    // auto switch displayed chart by an event not swipe.
    // Accepts the legacy numbers (0 bar chart, 1 price chart, 2 trade detail) and
    // semantic names such as 'ai_scores'. Resolving through the slide contract is
    // what keeps chartTo(1) on the price chart once the AI slide is inserted.
    const chartTo = (destination) => {
        const idx = resolveMobileSlideIndex(destination, { hasAIScores })
        const swiper = liveSwiper(props.swiper)
        if (idx >= 0 && swiper) swiper.slideTo(idx)
    }



    // Tara asked for a chart panel (show the price chart, AI Scores, the stats): move
    // the phone carousel to the page that shows it and report it back to her.
    useTaraPhonePanelRequest({
        request: props.taraBottomSlideRequest,
        pending: taraPanelRequestIsPending(props.taraBottomSlideRequest, props.taraActionState),
        swiper: props.swiper,
        hasAIScores,
        onApplied: props.ReportTaraBottomSlideApplied,
    })

    // The down triangle (start date, ticker, days, years, cycle) lives in the title
    // bar so it is on every phone page. SeasonalBarChart still owns the controls and
    // draws them into this host with a portal; only the open state is lifted here.
    const [phoneControlsOpen, SetPhoneControlsOpen] = useState(false)
    const [phoneControlsHost, SetPhoneControlsHost] = useState(null)
    const phoneControlsInTitle = rdd.isMobile && !rdd.isTablet

    // Every "?" on a swipe page opens phone help for the page on screen (owner
    // 2026-12-05), not the desktop help panel. The chart components still call
    // SetVideosBoxVisible(true); the carousel gets a wrapper that reroutes it.
    const [phoneHelpSlide, SetPhoneHelpSlide] = useState(null)
    const activeSlideName = () => {
        const swiper = liveSwiper(props.swiper)
        const idx = swiper ? swiper.activeIndex : 0
        return getMobileSlides({ hasAIScores })[idx] || 'bar_chart'
    }
    const openPhoneHelp = (slide) => SetPhoneHelpSlide(slide || activeSlideName())

    // Page indicator under the carousel: which page is on screen, and a tap to jump.
    const mobileSlides = getMobileSlides({ hasAIScores })
    const [activeSlideIndex, SetActiveSlideIndex] = useState(0)
    const syncActiveSlide = (swiper) => {
        const live = liveSwiper(swiper)
        if (live && Number.isInteger(live.activeIndex)) SetActiveSlideIndex(live.activeIndex)
    }
    // The AI Scores page comes and goes with the market, which renumbers the pages.
    useEffect(() => {
        const t = setTimeout(() => syncActiveSlide(props.swiper), 0)
        return () => clearTimeout(t)
    }, [hasAIScores, props.swiper]) // eslint-disable-line react-hooks/exhaustive-deps

    // Nothing is loaded until a symbol is chosen: say what to do instead of showing six
    // empty pages. The pages stay mounted underneath, so loading a pattern is instant.
    const noPattern = !props.symbol
    const summary = FEATURES.phonePatternSummary
        ? patternSummary({ symbol: props.symbol, startDate: props.startDate, daysOut: props.daysOut, stats: props.tradeDetailData })
        : null
    // The summary must never lose its median to an ellipsis (320px phones). When the
    // full line does not fit, step to the next shorter wording of the SAME numbers.
    const summaryRef = useRef(null)
    const summaryLevel = useFitLevel(summaryRef, summary ? `${summary.text}|${browserW}` : '', summary ? summary.variants.length - 1 : 0)
    const summaryText = summary ? summary.variants[summaryLevel] : ''

    const carouselProps = {
        ...props,
        SetVideosBoxVisible: (visible) => (visible ? openPhoneHelp() : props.SetVideosBoxVisible(visible)),
    }

    const taraOpen = !!(props.chatbotEnabled && props.taraSheetOpen)
    // After the first open, keep Tara mounted while hidden so the chat history and
    // any chart change in progress survive closing the sheet (same as desktop).
    const [taraHasOpened, SetTaraHasOpened] = useState(false)
    useEffect(() => { if (taraOpen) SetTaraHasOpened(true) }, [taraOpen])

    let resizeWindow = () => {
        // if (!debug) {
        var headerDiv = document.getElementById('main-header');
        var footerDiv = document.getElementsByClassName('et-l')[0]; // custom footers have class css not id
        var pageContainerDiv = document.getElementById('page-container');
        if (footerDiv) footerDiv.style.cssText = "display:none !important" //am
        if (pageContainerDiv) {
            pageContainerDiv.style.paddingTop = "0px !important"
            pageContainerDiv.style.cssText = "margin-top: -1px !important"
        }
        window.scrollTo(0, headerDiv?.clientHeight ?? 0);
        // }
    };

    setTimeout(function () { resizeWindow(); }, 500);
    setTimeout(function () { resizeWindow(); }, 1000);




    //-------------------------------------------------------------------------------------------------------



    useEffect(() => { //reset the chart to barchart in mobile portrait
        // if (swiper) chartTo(0)

        SetTradeReportData(JSON.parse(JSON.stringify(props.tradeDetailData)))
        SetVtTradeDetail({ 'Symbol': props.symbol, 'Trade Direction': props.barChartLongOrShort, 'Entry Date': props.startDate, 'Calendar Days Hold': props.daysOut })

        SetShowDetail4(true); // set to false to show details 1 at a time vs 4 in a window 


    }, [props.startDate, props.symbol, props.daysOut, props.seasonalYears, props.showMAE, props.showMFE, props.tradeDetailData, props.barChartLongOrShort])


    const appContainerP = {
        height: seasonalAppDivH2
    }

    var FITitleFont = '3vw';

    if (rdd.isTablet && window.innerHeight > window.innerWidth) { // only for portrait tablet
        FITitleFont = '2.2vw';
    }
    return (
        <div className="app-container-p" style={appContainerP}>


            {props.infoBoxVisible && <InfoPopup {...props} />}
            {/* {props.helpBoxVisible && <InfoPopupHelp {...props} />} */}
            {props.videosBoxVisible && <HelpPanelPopup onClose={() => props.SetVideosBoxVisible(false)} />}
            {phoneHelpSlide && (
                <PhoneChartHelp
                    slide={phoneHelpSlide}
                    theme={props.UITheme}
                    onClose={() => SetPhoneHelpSlide(null)}
                    onOpenVideos={() => { SetPhoneHelpSlide(null); window.dispatchEvent(new Event('tw-getting-started-video-open')) }}
                />
            )}
            {props.reportsDashVisible && <ReportsDashboard {...props} />}


            {/* {props.addGCVisible && <AddGC {...props} />} */}
            {/* forceGC: the Remind me bell's Edit link always means the calendar dialog */}
            {props.addGCVisible && props.selectedPortfolio[0] === '&' && !props.googleCalendarDict['forceGC'] && <TradeInstrument {...props} />}
            {props.addGCVisible && (props.selectedPortfolio[0] !== '&' || props.googleCalendarDict['forceGC']) && <AddGC {...props} />}


            {props.showPortfolioSettings && <PortfolioSettings {...props} />}
            {props.showWatchlistSettings && <WatchlistSettings {...props} />}
            {props.showOppNote && <OppNote {...props} />}
            {props.showSettings && <Settings {...props} />}
            {props.showPopulatePortfolio && <PopulatePortfolio {...props} />}

            {props.showAutoTrade && <AutoTrade {...props} />}
            {props.showTradeReport && <TradeReport {...props} />}

            {props.showArticlePublish && <PublishArticle {...props} />}

            {/* Phones: the bar is a three-column grid. The name and the summary sit in the
                middle column, centred while they fit; a long name gives up the left margin
                first and then ends in an ellipsis. The right column is always kept for
                the down triangle, so nothing runs under it. */}
            <div className={"p-title-content" + (phoneControlsInTitle ? " p-title-content--phone" : "")} style={{ backgroundColor: 'rgb(30, 27, 42)', color: 'cyan', height: FEATURES.phonePatternSummary ? '7%' : undefined }}>
                <div className="p-title-main">
                    <span className="p-title-name-row">
                        <span className="p-title-name" style={{ fontSize: FITitleFont }}>{noPattern ? 'Choose a Pattern' : props.company}</span>
                        {loggedinUser !== '0' &&
                            <button type="button" className="p-title-watchlist" aria-label="Watchlist settings" onClick={() => props.SetShowWatchlistSettings(true)}>
                                <BsListUl size={14} aria-hidden="true" style={{ fill: props.showWatchlistSettings ? 'cyan' : 'white' }} />
                            </button>
                        }
                    </span>
                    {summary && <span ref={summaryRef} className="p-pattern-summary" aria-label={summary.spoken}>{summaryText}</span>}
                </div>
                {phoneControlsInTitle &&
                    <button
                        type="button"
                        className="p-controls-toggle"
                        data-phone-controls-toggle
                        aria-expanded={phoneControlsOpen}
                        aria-label={phoneControlsOpen ? 'Hide date, days and years controls' : 'Show date, days and years controls'}
                        onClick={() => SetPhoneControlsOpen(!phoneControlsOpen)}
                    >
                        {phoneControlsOpen
                            ? <BsFillCaretUpFill size={18} aria-hidden="true" />
                            : <BsFillCaretDownFill size={18} aria-hidden="true" />}
                    </button>
                }
            </div>

            <div className="p-top-content" style={{ position: 'relative' }}>
                {phoneControlsInTitle && <div ref={SetPhoneControlsHost} className="p-controls-host" />}


                {noPattern && (
                    <div className="p-empty-state" role="status" data-phone-empty-state>
                        <strong className="p-empty-title">No Pattern Loaded Yet</strong>
                        <span className="p-empty-text">{PHONE_EMPTY_PROMPT}.</span>
                        <span className="p-empty-sub">Its charts and statistics open here.</span>
                        <BsChevronDoubleDown className="p-empty-arrow" size={22} aria-hidden="true" />
                    </div>
                )}

                <Swiper
                    onSwiper={(s) => { props.setSwiper(s); syncActiveSlide(s) }}
                    onSlideChange={syncActiveSlide}
                    onActiveIndexChange={syncActiveSlide}
                    onSlidesLengthChange={syncActiveSlide}
                    navigation={false}
                    className="mySwiper"
                >

                    {/* Order = bottomSlides.js MOBILE_SLIDES (owner 2026-12-05: match desktop). */}
                    <SwiperSlide data-phone-slide="bar_chart">
                        <SeasonalBarChart {...carouselProps} chartTo={chartTo} phoneControlsOpen={phoneControlsOpen} SetPhoneControlsOpen={phoneControlsInTitle ? SetPhoneControlsOpen : undefined} phoneControlsHost={phoneControlsHost} />
                    </SwiperSlide>
                    <SwiperSlide data-phone-slide="seasonal_chart">
                        <SeasonalChart {...carouselProps} chartTitle="Seasonal Chart" chartData={props.consolidatedSeasonalData} chartTo={chartTo} />
                    </SwiperSlide>
                    <SwiperSlide data-phone-slide="trade_detail">
                        <TradeDetailMobile {...carouselProps} chartTo={chartTo} />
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
                        <StockLineChart {...carouselProps} chartTo={chartTo} />
                    </SwiperSlide>
                    <SwiperSlide data-phone-slide="cumulative_return">
                        <div className="report-div-mp">
                            <GenericLineChart {...carouselProps} chartTitle="Cumulative Return" chartData={cumulativeGrowth} chartLabels={cumulativeGrowthL} chartTo={chartTo} chartDataCompare={cumulativeGrowthCompare} />
                        </div>
                    </SwiperSlide>

                </Swiper>


            </div>


            <PhonePageIndicator slides={mobileSlides} activeIndex={activeSlideIndex} onJump={chartTo} hidden={noPattern} />

            {/* The indicator strip takes its height from the table, never from a chart. */}
            <div className="p-bottom-content" style={{ position: 'relative', height: `calc(${FEATURES.phonePatternSummary ? '55%' : '57%'} - var(--phone-page-indicator-h))` }}>
                <OppTable {...props} />
                {/* Tara takes the table's place; the table stays mounted underneath so
                    its state (and the loaded chart) does not reset when Tara closes. */}
                {(taraOpen || (taraHasOpened && props.chatbotEnabled)) && (
                    <div className="tara-phone-sheet" role="dialog" aria-label="Tara chat" style={{ display: taraOpen ? 'flex' : 'none' }}>
                        <div className="tara-phone-sheet-head">
                            <span className="tara-phone-sheet-dot" aria-hidden="true" />
                            <span className="tara-phone-sheet-title">Tara</span>
                            <span className="tara-phone-sheet-hint">The chart above follows the chat</span>
                            <button type="button" className="tara-phone-sheet-close" aria-label="Close Tara and show the table" onClick={() => props.SetTaraSheetOpen(false)}>
                                <BsXLg aria-hidden="true" size={16} />
                            </button>
                        </div>
                        <div className="tara-phone-sheet-body">
                            <React.Suspense fallback={null}>
                                <Chatbot {...props} compact hasAIScores={hasAIScores} chartTo={chartTo} />
                            </React.Suspense>
                        </div>
                    </div>
                )}
            </div>


        </div>
    )
}

export default MobileLayoutP
