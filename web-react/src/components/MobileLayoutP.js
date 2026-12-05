import React, { useState, useEffect, useContext } from "react"
import SeasonalBarChart from './SeasonalBarChart'
import GenericLineChart from './GenericLineChart'
import StockLineChart from './StockLineChart'
import SeasonalChart from './SeasonalChart'
import OppTable from './OppTable'
import { cumulativeReturn } from './Common'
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
import { liveSwiper } from './swiperInstance'
import { BsXLg } from "react-icons/bs";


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
    const { seasonalAppDivH2, debug, rdd, loggedinUser } = useContext(UserContext)


    const [tradeReportData, SetTradeReportData] = useState({ 'heading': 'heading value' })


    const [vtTradeDetail, SetVtTradeDetail] = useState({ 'Symbol': props.symbol, 'Trade Direction': 'long', 'Entry Date': props.startDate, 'Calendar Days Hold': props.daysOut })

    const [cumulativeGrowth, SetCumulativeGrowth] = useState([121.02, 117.92, 34.73, 31.65, 14.13, 21.36, 23.56, 25.02, 21.85, 1.17, 6.29, 24.07])
    const [cumulativeGrowthCompare, SetCumulativeGrowthCompare] = useState([121.02, 117.92, 34.73, 31.65, 14.13, 21.36, 23.56, 25.02, 21.85, 1.17, 6.29, 24.07])
    const [cumulativeGrowthL, SetCumulativeGrowthL] = useState(['2009', '2010', '2011', '2000', '2013', '2014', '2015', '2016', '2017', '2018', '2019', '2020'])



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



    // Tara asked for a chart panel (show the price chart, AI Scores, the stats).
    // The phone carousel has its own slide names; map the desktop names to them.
    const taraBottomSlideRequest = props.taraBottomSlideRequest
    const reportTaraBottomSlideApplied = props.ReportTaraBottomSlideApplied
    useEffect(() => {
        const request = taraBottomSlideRequest
        if (!request || typeof request.turn_id !== 'string' || typeof request.slide !== 'string') return
        const phoneSlide = { trend_chart: 'seasonal_chart', price_chart: 'price_chart', wave_stats: 'trade_detail', ai_scores: 'ai_scores' }[request.slide]
        const idx = phoneSlide ? resolveMobileSlideIndex(phoneSlide, { hasAIScores }) : -1
        const swiper = liveSwiper(props.swiper)
        if (idx < 0 || !swiper) return
        swiper.slideTo(idx)
        if (typeof reportTaraBottomSlideApplied === 'function') reportTaraBottomSlideApplied(request.turn_id, request.slide)
    }, [taraBottomSlideRequest]) // eslint-disable-line react-hooks/exhaustive-deps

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
    const summary = FEATURES.phonePatternSummary
        ? patternSummary({ symbol: props.symbol, startDate: props.startDate, daysOut: props.daysOut, stats: props.tradeDetailData })
        : null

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

        var cret = cumulativeReturn(props.seasonalBarChartData, props.barChartLongOrShort) //moved to common.js
        var cretCompare = cumulativeReturn(props.compareSecurityBarChartData, props.compareSecurityLongOrShort)

        SetCumulativeGrowth(cret['cdata'])
        SetCumulativeGrowthL(cret['cdataL'])
        SetTradeReportData(JSON.parse(JSON.stringify(props.tradeDetailData)))
        SetVtTradeDetail({ 'Symbol': props.symbol, 'Trade Direction': props.barChartLongOrShort, 'Entry Date': props.startDate, 'Calendar Days Hold': props.daysOut })

        SetCumulativeGrowthCompare(cretCompare['cdata'])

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
                    onOpenVideos={() => { SetPhoneHelpSlide(null); props.SetVideosBoxVisible(true) }}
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

            <div className="p-title-content" style={{ backgroundColor: 'rgb(30, 27, 42)', color: 'cyan', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', height: FEATURES.phonePatternSummary ? '7%' : undefined }}>
                <span style={{ display: 'flex', alignItems: 'center' }}>
                    <span style={{ alignSelf: "center", fontSize: FITitleFont }}>{props.company}</span>
                    {loggedinUser !== '0' &&
                        <BsListUl size={14} style={{ fill: props.showWatchlistSettings ? 'cyan' : 'white', marginLeft: '8px', cursor: 'pointer' }} onClick={() => props.SetShowWatchlistSettings(true)} />
                    }
                </span>
                {summary && <span className="p-pattern-summary" aria-label={summary.spoken}>{summary.text}</span>}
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


                <Swiper onSwiper={(s) => { props.setSwiper(s); }} navigation={false} className="mySwiper" >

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


            <div className="p-bottom-content" style={{ position: 'relative', height: FEATURES.phonePatternSummary ? '55%' : undefined }}>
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
