import React, { useMemo, useContext, useEffect, useState } from 'react';

import { Line } from 'react-chartjs-2';
import { UserContext } from './UserContext'

import 'chartjs-plugin-annotation';

import { FaAngleDoubleLeft } from "react-icons/fa";
import { BsInfoCircle, BsQuestionCircle } from "react-icons/bs";
import Tippy from '@tippyjs/react'
import { CUMULATIVE_RETURN_INFO } from './cumulativeReturnInfo'

import { UIcolors, themeColors } from './Common'

// <FaAngleLeft size={30} style={{ fill: "white" }} onClick={handleBackClick} />



const GenericLineChart = (props) => {

    const { browserH, browserW, rdd, infoTextSize } = useContext(UserContext)
    const tc = themeColors(props.UITheme)


    // console.log('props.chartData=',props.chartData)
    // console.log('props.chartDataCompare=',props.chartDataCompare)

    const [cumulativeBoundingClientRect, SetCumulativeBoundingClientRect] = useState([])
    const [showCompare, SetShowCompare] = useState(true) // phone legend: benchmark line on/off


    var questionSize = 16;
    if (rdd.isTablet && browserH > browserW) {
        if (browserH > 1024) questionSize = 30;
        else questionSize = 22;
    }


    //------------------------------------------------------------------------------------------
    useMemo(() => {

        // console.log('props.charLabels=', props.chartLabels)

    }, [props.chartData])




    // let xAxisFont = 12;
    let yAxisFont = 12;
    // let titleFont = 12;


    var showTitleDiv = 'none';

    var chartHeight = '80%'; // chartHeight and titleHeight need to add up to 100%
    var titleHeight = '20%';

    // var showChartTitle = true;
    var showChartTitle = false; // remove the auto chart title 9/12/2023
    var caretSize = '30'
    if (rdd.isMobile && !rdd.isTablet && browserH > browserW) caretSize = '20' //smartphone portrat
    else if (rdd.isMobile && rdd.isTablet && browserH > browserW && browserH > 1024) caretSize = '30'

    //adjust the xaxis font-size for ipads, tablets
    if (rdd.isMobile) {
        if (rdd.isTablet) {
            if (browserH > browserW) {
                // xAxisFont = browserW / 35
                yAxisFont = browserW / 35
                // titleFont = browserW / 35

                showTitleDiv = 'flex';
                chartHeight = '88%';
                // titleHeight = '12%';
                showChartTitle = false;
            }
            else {
                // xAxisFont = browserW / 75
                yAxisFont = browserW / 75
            }
        }
        else {
            showTitleDiv = 'flex';
            chartHeight = '88%';
            titleHeight = '12%';
            showChartTitle = false;
        }
        // console.log('x,y',xAxisFont,yAxisFont)
    }


    // console.log('props.chartData,=',props.chartData,)

    // The phone page (its own header bar is shown) gets a labelled legend whose benchmark
    // entry can be tapped off and on. Desktop keeps its legend and always draws both lines.
    const phoneMode = showTitleDiv === 'flex'
    const hasData = Array.isArray(props.chartData) && props.chartData.length > 0
    const hasCompare = Array.isArray(props.chartDataCompare) && props.chartDataCompare.length > 0
    const drawCompare = phoneMode ? (hasCompare && showCompare) : true
    // Engine totals for the legend (ChartData4 stats), shown unchanged; '' when not loaded.
    const engineTotal = (stats) => (
        stats && typeof stats === 'object' && !Array.isArray(stats) && stats['Cumulative Return'] !== undefined
            ? String(stats['Cumulative Return']) : ''
    )
    const patternTotal = phoneMode ? engineTotal(props.tradeDetailData) : ''
    const benchmarkTotal = phoneMode ? engineTotal(props.compareSecurityTradeDetailData) : ''

    const compareDataset = {
        label: "S&P500",
        borderWidth: phoneMode ? 2 : 1,
        pointBorderWidth: 0.1,
        data: props.chartDataCompare,

        borderColor: tc.compareLineColor, // linechart color
    }
    if (phoneMode) {
        compareDataset.pointRadius = 2
        compareDataset.backgroundColor = tc.compareLineColor
    }

    const data = {
        labels: props.chartLabels,
        datasets: [
            { fill: true },
            {

                borderWidth: 2,
                pointBorderWidth: 0.1,
                data: props.chartData,

                backgroundColor: tc.lineFill,
                borderColor: tc.lineColor, // linechart color
                // pointStyle: pointStyle
            },
            ...(drawCompare ? [compareDataset] : []),
        ],



    };

    // Both lines always share this ONE percent axis, so the picture is never flattering:
    // a pattern that made 30% next to a market that made 400% looks exactly that small.
    // To study the pattern's own line, the benchmark can be tapped off in the legend.
    const yTicks = {
        color: tc.tickColor,
        font: { size: yAxisFont },
        beginAtZero: true,
        callback: function (val, index) { return val + '%'; },
    }

    const axisGridColor = props.UITheme === 'dark' ? 'rgba(255,255,255,0.08)' : 'rgba(0,0,0,0.08)'

    const options = {
        maintainAspectRatio: false,
        // Owner 2026-12-11: the chart needs visible x and y axes: solid axis lines and faint
        // grid lines. No axis names: the heading already says Cumulative Return and the
        // labels are years, so names only shrank the chart.
        scales: {
            y: {
                beginAtZero: true,
                ticks: yTicks,
                grid: { drawBorder: true, borderColor: tc.tickColor, borderWidth: 1, color: axisGridColor },
            },

            x: {
                ticks: { color: tc.tickColor, font: { size: yAxisFont }, },
                grid: { drawBorder: true, borderColor: tc.tickColor, borderWidth: 1, color: axisGridColor },
            }


        },
        plugins: {
            legend: { display: false },
            title: { display: showChartTitle, text: props.chartTitle }
        }
    };











    const doubleLeftArrow = (event) => {
        props.chartTo(0)
    }


    const handleHelpClicked = () => {
        // props.SetHelpBoxVisible(!props.helpBoxVisible);
        props.SetVideosBoxVisible(true)
    }



    // useEffect(() => {

    //     setTimeout(() => {

    //         let elem = document.querySelector('.generic-line-chart');
    //         let rect = elem.getBoundingClientRect();

    //         SetCumulativeBoundingClientRect(rect);

    //         // console.log('eeeeeeeeeeeeeeeeeelement=',elem);
    //         // console.log('rrrrrrrrrrrrrrect=',rect)

    //     }, 10000); 




    // }, [props.symbol])




    // const overlayLegend = {
    //     position: 'absolute',
    //     backgroundColor: 'red',
    //     top: cumulativeBoundingClientRect['top'],
    //     left: cumulativeBoundingClientRect['left'],
    //     width: cumulativeBoundingClientRect['width'],
    //     height: cumulativeBoundingClientRect['height'],
    //     ZIndex:968,

    // }

    const lineChartDivStyle = {
        backgroundColor: UIcolors(props.loggedinUser, props.UITheme)['background_cumulative'],
        height: chartHeight,
        //  border: '1px solid lightgray' ,
        borderLeft: '1px solid ' + tc.border,
        borderRight: '1px solid ' + tc.border,
        borderBottom: '1px solid ' + tc.border,
    }

    const titleDivStyle = {
        // display: 'flex',
        paddingTop: '4px',
        backgroundColor: props.UITheme === 'dark' ? tc.titleBar : 'white',
        color: tc.text,
        height: titleHeight,
        borderLeft: '1px solid ' + tc.border,
        borderRight: '1px solid ' + tc.border,
        borderTop: '1px solid ' + tc.border,

        // justifyContent: 'center',
        // alignItems: 'center' /* Vertically center the content */
    }

    const phoneLegendFont = browserW < 350 ? '11.5px' : '13px';

    //------------------------------------------------------------------------------------------
    return (
        <div className="generic-line-chart" style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column' }}>



            <div style={{ height: '12%', width: '100%', backgroundColor: tc.controlBar, display: showTitleDiv, alignItems: 'center', justifyContent: 'center' }}>
                <div style={{ height: '100%', width: '10%', display: 'flex', alignItems: 'center', justifyContent: 'center' }} onClick={doubleLeftArrow} >
                    <FaAngleDoubleLeft size={caretSize} style={{ fill: tc.iconFill }} />
                </div>
                <div style={{ height: '100%', width: '80%', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                    <span style={{ color: tc.textOnControl, fontSize: infoTextSize }}>Cumulative Return</span>
                </div>

                <div style={{ paddingRight: '2%', display: 'flex', width: '10%', alignItems: 'center', justifyContent: 'flex-end' }}>
                    <span className="phone-help-hit" role="button" aria-label="What is this page?" style={{ display: 'inline-flex' }} onClick={handleHelpClicked}>
                        <BsQuestionCircle size={questionSize} style={{ fill: tc.iconFill }} aria-hidden="true" />
                    </span>
                </div>
            </div>





                {phoneMode
                ? <div className="cumulative-linechart-title" style={{ ...titleDivStyle, paddingTop: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px', textTransform: 'none', whiteSpace: 'nowrap', overflow: 'hidden' }}>
                    {hasData && <>
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px', fontWeight: 'bold', fontSize: phoneLegendFont, color: tc.lineColor }}>
                            <span aria-hidden="true" style={{ width: '10px', height: '10px', borderRadius: '2px', backgroundColor: tc.lineColor, flex: 'none' }} />
                            {props.symbol}{patternTotal ? ' ' + patternTotal : ''}
                        </span>
                        {hasCompare &&
                            <button
                                type="button"
                                className="swiper-no-swiping"
                                data-cumulative-benchmark-toggle
                                aria-pressed={showCompare}
                                aria-label={showCompare ? 'Hide the S&P Buy & Hold line' : 'Show the S&P Buy & Hold line'}
                                onClick={() => SetShowCompare(!showCompare)}
                                style={{
                                    display: 'inline-flex', alignItems: 'center', gap: '5px', minHeight: '24px', padding: '1px 8px',
                                    border: '1px solid ' + tc.compareLineColor, borderRadius: '12px', background: 'transparent',
                                    fontFamily: 'inherit', fontWeight: 'bold', fontSize: phoneLegendFont, color: tc.compareLineColor,
                                    opacity: showCompare ? 1 : 0.6, textDecoration: showCompare ? 'none' : 'line-through', cursor: 'pointer',
                                }}
                            >
                                <span aria-hidden="true" style={{ width: '10px', height: '10px', borderRadius: '2px', backgroundColor: showCompare ? tc.compareLineColor : 'transparent', border: '1px solid ' + tc.compareLineColor, boxSizing: 'border-box', flex: 'none' }} />
                                S&P Buy & Hold{benchmarkTotal ? ' ' + benchmarkTotal : ''}
                            </button>
                        }
                    </>}
                </div>
                : <div className="cumulative-linechart-title" style={{ height: titleHeight, display: 'flex', flexDirection: 'column' }}>
                    {/* Same header as the Pattern Stats and Pattern Details tables beside it
                        (owner 2026-12-11): the stats-bar color, bold centered title. The table
                        title row is 1 of 9 equal rows, so the bar takes 1/9 of the panel. */}
                    <div className="cumulative-linechart-heading" style={{
                        flex: '0 0 55.56%', display: 'flex', alignItems: 'center', justifyContent: 'center',
                        backgroundColor: tc.statsBarBg, color: tc.text, fontWeight: 'bold', fontSize: '1vw',
                        border: '1px solid ' + tc.border, borderBottom: 0, boxSizing: 'border-box',
                    }}>
                        {props.chartTitle || 'Cumulative Return'}
                        {/* Owner 2026-12-17: an "i" that says what the chart shows. The text
                            follows cumulativeReturn() in Common.js and the S&P comparison
                            request in SeasonalBarChart.js (SPX, Jan 1 for a full year). */}
                        <Tippy placement="bottom" maxWidth={340} trigger="mouseenter focus click" content={
                            <div theme="tw" style={{ textAlign: 'left', lineHeight: 1.45 }}>
                                {CUMULATIVE_RETURN_INFO.map((line, i) => <p key={i} style={{ margin: i ? '6px 0 0' : 0 }}>{line}</p>)}
                            </div>
                        }>
                            <button type="button" className="cumulative-linechart-info" aria-label="What the Cumulative Return chart shows"
                                style={{ display: 'inline-flex', alignItems: 'center', marginLeft: '6px', padding: 0, border: 0, background: 'transparent', color: '#60a5fa', cursor: 'pointer', fontSize: 'inherit' }}>
                                <BsInfoCircle size={13} aria-hidden="true" />
                            </button>
                        </Tippy>
                    </div>
                    <div className="cumulative-linechart-legend" style={{
                        flex: '1 1 auto', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '14px',
                        backgroundColor: UIcolors(props.loggedinUser, props.UITheme)['background_cumulative'],
                        borderLeft: '1px solid ' + tc.border, borderRight: '1px solid ' + tc.border,
                        fontSize: '0.75vw', fontWeight: 'bold', whiteSpace: 'nowrap', overflow: 'hidden',
                    }}>
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px', color: tc.text }}>
                            <span aria-hidden="true" style={{ width: '9px', height: '9px', borderRadius: '2px', backgroundColor: tc.lineColor, flex: 'none' }} />
                            {/* Owner 2026-12-11: "SPX" next to "S&P 500" read as the same thing twice. */}
                            {props.symbol ? props.symbol + ' Pattern' : 'Pattern'}
                        </span>
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px', color: tc.compareLineColor }}>
                            <span aria-hidden="true" style={{ width: '9px', height: '9px', borderRadius: '2px', backgroundColor: tc.compareLineColor, flex: 'none' }} />
                            S&P 500 Buy &amp; Hold
                        </span>
                    </div>
                </div>}



            <div className="cumulative-linechart" style={lineChartDivStyle}>
                {phoneMode && !hasData
                    ? <div data-testid="cumulative-empty" style={{ height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: '6px', padding: '0 24px', boxSizing: 'border-box', color: tc.text, fontSize: '15px', lineHeight: 1.35, textAlign: 'center', textTransform: 'none' }}>
                        {props.symbol
                            ? <span role="status">Loading the cumulative return for {props.symbol}...</span>
                            : <><strong>No Pattern Loaded</strong><span>Tap a row in the table to load a pattern.</span></>}
                    </div>
                    : <Line data={data} options={options} />}
            </div>
        </div>
    )

}
export default GenericLineChart
