// Phone "Pattern Stats" swipe page (also the phone-landscape stats page).
// It shows the same two tables as the desktop Pattern Stats view - "Pattern Stats" and
// "Pattern Details" - as plain named rows (phonePatternStats.js builds them from the
// desktop row builders). TradeWave Ratio follows the same entitlement as desktop.

import React, { useContext } from 'react'

import './styles/TradeDetailMobile.css'
import './styles/PhonePatternStats.css'
import { UserContext } from './UserContext'
import { themeColors } from './Common'
import { FaAngleDoubleLeft } from "react-icons/fa";
import { BsQuestionCircle } from "react-icons/bs";
import PhoneStatsList from './PhoneStatsList'
import { phonePatternSections, canShowTWR, statsAreReady } from './phonePatternStats'

export const PHONE_EMPTY_PROMPT = 'Tap a row in the table below to load a pattern'

const TradeDetailMobile = (props) => {

    const { browserH, browserW, rdd, infoTextSize, UITheme, token } = useContext(UserContext)
    const tc = themeColors(UITheme);

    var caretSize = '30'
    if (rdd.isMobile && !rdd.isTablet && browserH > browserW) caretSize = '20' //smartphone portrat
    else if (rdd.isMobile && rdd.isTablet && browserH > browserW && browserH > 1024) caretSize = '30'

    var questionSize = 16;
    if (rdd.isTablet && browserH > browserW) {
        if (browserH > 1024) questionSize = 30;
        else questionSize = 22;
    }

    const symbol = props.symbol || ''
    const tradeDetailReady = statsAreReady(props.tradeDetailData)

    const sections = symbol !== '' && tradeDetailReady
        ? phonePatternSections({
            stats: props.tradeDetailData,
            benchmarkStats: props.compareSecurityTradeDetailData,
            seasonalYears: props.seasonalYears,
            peSelected: props.PEselected,
            direction: props.barChartLongOrShort,
            startDate: props.startDate,
            daysOut: props.daysOut,
            yearRows: props.seasonalBarChartData,
            showTWR: canShowTWR(token, props.showSR2),
        })
        : []

    return (
        <div className="stock-detail-parent-m" style={{ backgroundColor: 'rgb(30, 27, 42)' }}>

            <div className="trade-detail-controls-m" style={{ height: '12%', minHeight: '30px', display: 'flex', backgroundColor: tc.controlBar }}>
                <button type="button" className="phone-stats-head-btn" aria-label="Back to the bar chart" onClick={() => props.chartTo('bar_chart')}>
                    <FaAngleDoubleLeft size={caretSize} style={{ fill: "white" }} aria-hidden="true" />
                </button>
                <div className="phone-stats-head-title" style={{ fontSize: infoTextSize }}>
                    {symbol !== '' && <span className="phone-stats-head-symbol">{symbol}</span>}
                    <span>Pattern Stats</span>
                    {props.tradeActive && symbol !== '' && <span className="phone-stats-head-active">Active</span>}
                </div>
                <button type="button" className="phone-stats-head-btn" aria-label="What is this page?" onClick={() => props.SetVideosBoxVisible(true)}>
                    <BsQuestionCircle size={questionSize} style={{ fill: "white" }} aria-hidden="true" />
                </button>
            </div>

            <div className="trade-detail-body-m" style={{ flex: 1, minHeight: 0, width: '100%' }}>
                {symbol === ''
                    ? <div className="phone-stats-message" data-testid="phone-stats-empty">
                        <strong>No Pattern Loaded</strong>
                        <span>{props.emptyPrompt || PHONE_EMPTY_PROMPT}.</span>
                    </div>
                    : sections.length === 0
                        ? <div className="phone-stats-message" role="status" aria-live="polite">
                            <span>Loading statistics for {symbol}...</span>
                        </div>
                        : <PhoneStatsList sections={sections} theme={UITheme} lastPriceDate={props.lastPrice ? props.lastPrice[0] : undefined} />
                }
            </div>
        </div>
    )
}

export default TradeDetailMobile
