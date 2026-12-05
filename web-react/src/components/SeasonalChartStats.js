// seasonal chart stats are the display of stats in seasonal chart displays

import React, { useState, useEffect, useContext, useRef } from 'react'
import { UserContext } from './UserContext'
import { themeColors } from './Common'
import { useFitLevel } from './useFitLevel'
import './styles/SeasonalChartStats.css'

// Phone portrait: the strip is one short row, 320 to 430px wide. Each level is a shorter
// way to label the SAME four engine values; the strip uses the first level that fits
// (useFitLevel), so a value is never wrapped out of the strip or cut.
//   0: full short labels   1: shortest labels   2: + tighter cells   3: + 10px text
const PHONE_SHORTEST_LABELS = Object.freeze(['SR', 'Avg', 'Wins', 'Cum'])
export const PHONE_TREND_STAT_LABELS = Object.freeze([
    Object.freeze(['SR', 'Avg Gain', '% Wins', 'Cum Ret']),
    PHONE_SHORTEST_LABELS,
    PHONE_SHORTEST_LABELS,
    PHONE_SHORTEST_LABELS,
])
const PHONE_TREND_STAT_NAMES = Object.freeze(['Sharpe Ratio', 'Average gain', 'Percent winners', 'Cumulative return'])

// Sharpe Ratio, then TradeWave Ratio when it is on: "0.48/0.96". Both are the engine's
// own figures; the slash keeps them on one line (" - " read as a range and wrapped).
export const phoneSharpeText = (stats, showSR2) => {
    const first = stats && stats['Sharpe Ratio'] !== undefined && stats['Sharpe Ratio'] !== null ? String(stats['Sharpe Ratio']) : ''
    const second = stats && stats['Sharpe Ratio2'] !== undefined && stats['Sharpe Ratio2'] !== null ? String(stats['Sharpe Ratio2']) : ''
    return showSR2 && second !== '' ? `${first}/${second}` : first
}


const SeasonalChartStats = (props) => {

    const tc = themeColors(props.UITheme)
    const { browserH, browserW, rdd } = useContext(UserContext)
    const [scStatData, SetSCStatData] = useState({ 'Sharpe Ratio': '0', 'Avg Profit': '0', 'Percent Profitable': '0', 'Cumulative Return': '0' });

    var showBH = true;

    let vtFontSize = "5vw";

    // let titleFontSize = "6vw";

    // let stat_labels = ['Sharpe Ratio', 'Avg Profit', 'Percent Profitable', 'Cumulative Return'];
    let stat_labels = ['Sharpe Ratio', 'Avg Gain', '% Profitable', 'B&H ' + props.symbol, 'Cumulative Ret'];

    if (rdd.isMobile && !rdd.isTablet && browserH > browserW) { // smartphone portrait
        vtFontSize = "2.7vw";
        // titleFontSize = "4vw";
        stat_labels = ['SR', 'Avg Gain', '% Wins', 'B&H ' + props.symbol, 'Cum Ret'];
        showBH = false;
    }
    else if (rdd.isMobile && !rdd.isTablet && browserH < browserW) { //smartphone landscape
        vtFontSize = "1.9vw";
        stat_labels = ['SR', 'Avg Gain', '% Wins', 'B&H ' + props.symbol, 'Cum Ret'];
    }
    else if (rdd.isMobile && rdd.isTablet && browserH > browserW) { // tablet portrait
        // titleFontSize = "3.3vw";
        vtFontSize = "1.7vw";
        // stat_labels = ['Sharpe Ratio', 'Avg Profit', '% Profitable', 'Cumulative'];
        stat_labels = ['SR', 'Avg Gain', '% Proftble', 'B&H ' + props.symbol, 'Cumulativ'];
    }
    else if (rdd.isMobile && rdd.isTablet && browserH < browserW) { //tablet landscape
        // titleFontSize = "2.0vw";
        vtFontSize = "1.2vw";
        // stat_labels = ['Sharpe Ratio', 'Avg Profit', '% Profitable', 'Cumulative'];
        stat_labels = ['Sharpe Ratio', 'Avg Gain', '% Profitable', 'B&H ' + props.symbol, 'Cumulative'];
    }
    else if (!rdd.isMobile) {                                       // desktop
        vtFontSize = "0.8vw";
        // titleFontSize = "1.2vw";
    }



    useEffect(() => {
        let trData = JSON.parse(JSON.stringify(props.tradeDetailData));

        if (showBH) { // only true on desktop 
            if (props.showSR2) SetSCStatData({ 'Sharpe Ratio': trData['Sharpe Ratio']+'*'+trData['Sharpe Ratio2'], 'Avg Profit': trData['Avg Profit'], 'Percent Profitable': trData['Percent Profitable'], 'B&H Return': props.securityBHstats['Cumulative Return'], 'Cumulative Return': trData['Cumulative Return'] })
            else SetSCStatData({ 'Sharpe Ratio': trData['Sharpe Ratio'], 'Avg Profit': trData['Avg Profit'], 'Percent Profitable': trData['Percent Profitable'], 'B&H Return': props.securityBHstats['Cumulative Return'], 'Cumulative Return': trData['Cumulative Return'] })
        }
        else { // this is mobile
            SetSCStatData({ 'Sharpe Ratio': phoneSharpeText(trData, props.showSR2), 'Avg Profit': trData['Avg Profit'], 'Percent Profitable': trData['Percent Profitable'], 'Cumulative Return': trData['Cumulative Return'] })
        }


    }, [props.tradeDetailData, props.trData, props.symbol, props.startDate, props.daysOut,props.seasonalYears,props.securityBHstats['Cumulative Return']])

    // props.securityBHstats['Cumulative Return'] is added to useEffect for timing of the buy and hold of the security - was not working before

    // const [scStatData,SetSCStatData] = useState({'Sharpe Ratio':trData['Sharpe Ratio'],'Avg Profit':trData['Avg Profit'],'Percent Profitable':trData['Percent Profitable'],'Cumulative Return':trData['Cumulative Return']})

    // Phone portrait only (the one branch above without the B&H cell).
    const phoneStripRef = useRef(null)
    const phoneValues = [scStatData['Sharpe Ratio'], scStatData['Avg Profit'], scStatData['Percent Profitable'], scStatData['Cumulative Return']]
    const phoneLevel = useFitLevel(phoneStripRef, showBH ? '' : `${phoneValues.join('|')}|${browserW}`, showBH ? 0 : PHONE_TREND_STAT_LABELS.length - 1)

    if (!showBH) {
        const labels = PHONE_TREND_STAT_LABELS[phoneLevel]
        return (
            <div
                ref={phoneStripRef}
                className={'seasonal-chart-stats seasonal-chart-stats--phone noselect' + (phoneLevel >= 2 ? ' seasonal-chart-stats--tight' : '') + (phoneLevel >= 3 ? ' seasonal-chart-stats--small' : '')}
                data-fit-level={phoneLevel}
                style={{ height: props.height, backgroundColor: tc.statsBarBg, color: tc.text, borderBottom: '1px solid ' + tc.border }}
            >
                {labels.map((label, i) => (
                    <div key={PHONE_TREND_STAT_NAMES[i]} className="scs-cell" aria-label={`${PHONE_TREND_STAT_NAMES[i]} ${phoneValues[i] ?? ''}`}>
                        <span className="scs-label" aria-hidden="true" style={{ backgroundColor: tc.statLabelBg }}>{label}</span>
                        <span className="scs-value" aria-hidden="true" style={{ backgroundColor: tc.statValueBg }}>{phoneValues[i]}</span>
                    </div>
                ))}
            </div>
        )
    }

    return (

        <div className="seasonal-chart-stats noselect" style={{ height: props.height, fontSize: vtFontSize, backgroundColor: tc.statsBarBg }}>

            <div className="info-cell noselect" style={{ borderBottom: '1px solid ' + tc.border, backgroundColor: tc.statsBarBg }}>
                {/* the crazy regular expression is there to place multiple spaces between 2 numbers by replacing * with 3 spaces  */}
                <div className="info-cell-left noselect" style={{ backgroundColor: tc.statLabelBg, color: tc.text }}>{stat_labels[0]}</div> <div className="info-cell-right" style={{ backgroundColor: tc.statValueBg, color: tc.text }}>{(scStatData['Sharpe Ratio'] || '').replace(/\*/g, '\u00A0'.repeat(3))}</div>

            </div>

            <div className="info-cell noselect" style={{ borderBottom: '1px solid ' + tc.border, backgroundColor: tc.statsBarBg }}>
                <div className="info-cell-left noselect" style={{ backgroundColor: tc.statLabelBg, color: tc.text }}>{stat_labels[1]}</div> <div className="info-cell-right" style={{ backgroundColor: tc.statValueBg, color: tc.text }}>{scStatData['Avg Profit']}</div>
            </div>

            <div className="info-cell noselect" style={{ borderBottom: '1px solid ' + tc.border, backgroundColor: tc.statsBarBg }}>
                <div className="info-cell-left noselect" style={{ backgroundColor: tc.statLabelBg, color: tc.text }}>{stat_labels[2]}</div> <div className="info-cell-right" style={{ backgroundColor: tc.statValueBg, color: tc.text }}>{scStatData['Percent Profitable']}</div>
            </div>

            <div className="info-cell noselect" style={{ borderBottom: '1px solid ' + tc.border, backgroundColor: tc.statsBarBg }}>
                <div className="info-cell-left noselect" style={{ backgroundColor: tc.statLabelBg, color: tc.text }}>{stat_labels[4]}</div> <div className="info-cell-right" style={{ backgroundColor: tc.statValueBg, color: tc.text }}>{scStatData['Cumulative Return']}</div>
            </div>

            {showBH &&

                <div className="info-cell noselect" style={{ borderBottom: '1px solid ' + tc.border, backgroundColor: tc.statsBarBg }}>
                    <div className="info-cell-left-bh noselect" style={{ backgroundColor: tc.statLabelBg, color: tc.text }}><span style={{ fontWeight: "bold" }} >B&H</span>
                        {(!rdd.isMobile || rdd.isTablet || browserH > browserW) &&
                            <span style={{ color: "red", fontWeight: "bold" }}>&nbsp;{props.symbol}</span>
                        }
                    </div>
                    <div className="info-cell-right-bh" style={{ backgroundColor: tc.statValueBg, color: tc.text }}>{scStatData['B&H Return']}
                    </div>
                </div>
            }


        </div>
    )
}

export default SeasonalChartStats



