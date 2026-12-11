// Named-period trend chart (TW-TASK-0043): the engine's average trend (0..100, the normal
// trend chart scale) by TRADING day.
//
// Separate from SeasonalChart on purpose: SeasonalChart is a 365-day, date-labelled
// average with a draggable window, and every one of its controls is date based. A named
// period has a different calendar window each year, so its years are lined up at the
// start (owner decision: no stretching) and the x-axis is "Day 0 .. Day N". The engine's
// average already stops where the shortest year ends. No drag, resize or zoom here.
import React, { useContext } from 'react';
import { Line } from 'react-chartjs-2';
import Tippy from '@tippyjs/react';
import { BsFillCircleFill } from 'react-icons/bs';
import { UserContext } from './UserContext';
import { UIcolors, themeColors, brand } from './Common';
import SeasonalChart from './SeasonalChart';
import { namedTrendSeries } from './namedPeriod';
import './styles/SeasonalChart.css';


export const NamedPeriodTrendChart = (props) => {
    const { rdd, browserH, browserW, infoTextSize, loggedinUser } = useContext(UserContext);
    const tc = themeColors(props.UITheme);
    const data = props.namedPeriodData || null;
    const period = data && data.period;
    const trend = data && data.trend;
    const series = namedTrendSeries(trend);
    const yearCount = trend && trend.years ? Object.keys(trend.years).length : 0;
    const phone = rdd.isMobile && !rdd.isTablet;
    const desktopNav = !rdd.isMobile || (rdd.isMobile && rdd.isTablet && browserH < browserW);

    const chartData = {
        labels: series.labels,
        datasets: [{
            fill: true,
            borderWidth: 2,
            pointRadius: series.values.length > 40 ? 0 : 2,
            pointBorderWidth: 0.1,
            data: series.values,
            backgroundColor: tc.lineFill,
            borderColor: tc.lineColor,
        }],
    };
    const options = {
        animation: { duration: 0 },
        maintainAspectRatio: false,
        responsive: true,
        scales: {
            // Owner 2026-12-11: the normal trend chart scale. Each season is 0 at its low and
            // 100 at its high (named_periods.trend_paths); like SeasonalChart, no y values.
            y: {
                display: false,
                min: 0,
                max: 100,
                grid: { color: props.UITheme === 'dark' ? 'rgba(255,255,255,0.08)' : 'rgba(0,0,0,0.08)' },
            },
            x: {
                ticks: { color: tc.tickColor, autoSkip: true, maxRotation: 0 },
                grid: { display: false },
            },
        },
        plugins: {
            legend: { display: false },
            tooltip: {
                displayColors: false,
                callbacks: {
                    title: (items) => (items && items[0] ? items[0].label : ''),
                    label: (ctx) => `Trend: ${Math.round(Number(ctx.raw))}`,
                },
            },
        },
    };

    const title = period
        ? `${period.name}: trend by trading day`
        : 'Trend by trading day';
    const subtitle = period && series.values.length > 0
        ? `${props.symbol || ''}${yearCount ? `, ${yearCount} years lined up at the start` : ''}`
        : '';

    return (
        <div className="seasonal-chart-parent named-trend-chart" style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column' }}>
            <div className="seasonal-chart-controls noselect" style={{ minHeight: '32px', height: phone ? '14%' : '10%', display: 'flex', width: '100%', backgroundColor: tc.controlBar, alignItems: 'center' }}>
                <div style={{ flex: '1 1 0', minWidth: 0, padding: '0 10px', color: tc.textOnControl, fontSize: infoTextSize, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    <span style={{ fontWeight: 'bold' }}>{title}</span>
                    {subtitle && !phone && <span style={{ marginLeft: '10px', opacity: 0.85 }}>{subtitle}</span>}
                </div>
                {desktopNav && typeof props.chartTo === 'function' &&
                    <div style={{ display: 'flex', alignItems: 'center', gap: '1vw', paddingRight: '1.5vw' }}>
                        <Tippy placement="top" content={<div theme="tw">Trend Chart</div>}>
                            <span style={{ display: 'flex' }}><BsFillCircleFill size={12} style={{ fill: 'red' }} /></span>
                        </Tippy>
                        <Tippy placement="top" content={<div theme="tw">Pattern Stats</div>}>
                            <span style={{ display: 'flex', cursor: 'pointer' }} onClick={() => props.chartTo(1)}><BsFillCircleFill size={12} style={{ fill: 'white' }} /></span>
                        </Tippy>
                        {props.showAIScoreNavigation &&
                            <Tippy placement="top" content={<div theme="tw">AI Scores</div>}>
                                <span style={{ display: 'flex', cursor: 'pointer' }} onClick={() => props.chartTo('ai_scores')}><BsFillCircleFill size={12} style={{ fill: 'white' }} /></span>
                            </Tippy>
                        }
                        <Tippy placement="top" content={<div theme="tw">Price Chart</div>}>
                            <span style={{ display: 'flex', cursor: 'pointer' }} onClick={() => props.chartTo(2)}><BsFillCircleFill size={12} style={{ fill: 'white' }} /></span>
                        </Tippy>
                    </div>
                }
            </div>
            <div className="seasonal-linechart" style={{ flex: 1, minHeight: 0, position: 'relative', backgroundColor: UIcolors(loggedinUser, props.UITheme)['background_seasonal_chart'], borderLeft: '1px solid ' + tc.border, padding: '6px 8px 4px 4px', boxSizing: 'border-box' }}>
                {series.values.length > 0
                    ? <Line data={chartData} options={options} />
                    : <div className='barchart-background'><span style={{ color: tc.watermark }}>{brand['seasonal chart']}</span></div>}
            </div>
        </div>
    );
};

// The trend slot in every layout: the named chart in named mode, SeasonalChart otherwise.
// A separate component so neither chart's hooks depend on the mode.
export const TrendChartSlot = (props) => (
    props.namedPeriod ? <NamedPeriodTrendChart {...props} /> : <SeasonalChart {...props} />
);

export default NamedPeriodTrendChart;
