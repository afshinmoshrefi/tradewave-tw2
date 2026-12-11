import React, { useContext, useMemo, useRef } from 'react';
import { Bar } from 'react-chartjs-2';
import { Tooltip } from 'chart.js';
import { UserContext } from './UserContext';
import { UIcolors, themeColors } from './Common';
import { buildBarChartSeries } from './barChartSeries';
import { namedSeasonLabel } from './namedPeriod';
import {
    BAR_CHART_EXCURSION_STYLES,
    getBarChartZeroLineColor,
    getCappedNeedleCapHalfWidth,
    getPositionalExcursionColors,
    getExcursionVisibility,
    getNeedleRange,
    normalizeBarChartExcursionStyle,
} from './barChartExcursion';

// Owner 2026-12-11: the bar tooltip must not open over the bars under the mouse. Put it
// beside the cursor (yAlign 'center' lets Chart.js pick the side with more room) and keep
// it inside the canvas vertically, so a tall bar never pushes it below the cursor.
if (!Tooltip.positioners.twBesideCursor) {
    Tooltip.positioners.twBesideCursor = function (elements, eventPosition) {
        if (!elements.length || !eventPosition) return false;
        const half = (this.height || 0) / 2 + 4;
        const chartHeight = this.chart ? this.chart.height : eventPosition.y + half;
        const y = Math.min(Math.max(eventPosition.y, half), Math.max(half, chartHeight - half));
        return { x: eventPosition.x, y };
    };
}

const formatPercent = (value) => {
    const rounded = Number.parseFloat(Number(value).toFixed(2));
    return `${rounded > 0 ? '+' : ''}${rounded}%`;
};

const excursionOverlayPlugin = {
    id: 'tradeWaveExcursionOverlay',
    beforeDatasetsDraw(chart, args, pluginOptions) {
        const yScale = chart.scales?.y;
        const chartArea = chart.chartArea;
        const zeroLineColor = pluginOptions?.zeroLineColor;
        if (!yScale || !chartArea || !zeroLineColor) return;

        const zeroY = yScale.getPixelForValue(0);
        if (!Number.isFinite(zeroY) || zeroY < chartArea.top || zeroY > chartArea.bottom) return;

        const ctx = chart.ctx;
        ctx.save();
        ctx.beginPath();
        ctx.strokeStyle = zeroLineColor;
        ctx.lineWidth = 1;
        ctx.setLineDash([]);
        ctx.moveTo(chartArea.left, zeroY);
        ctx.lineTo(chartArea.right, zeroY);
        ctx.stroke();
        ctx.restore();
    },
    afterDatasetsDraw(chart, args, pluginOptions) {
        const {
            style,
            highs = [],
            lows = [],
            showHigh,
            showLow,
            highColor,
            lowColor,
            needleColor,
        } = pluginOptions || {};

        if (!style || style === BAR_CHART_EXCURSION_STYLES.FILLED) return;

        const bars = chart.getDatasetMeta(0)?.data || [];
        const yScale = chart.scales?.y;
        if (!yScale || bars.length === 0) return;

        const ctx = chart.ctx;
        ctx.save();
        ctx.lineCap = style === BAR_CHART_EXCURSION_STYLES.TICKS ? 'butt' : 'round';

        bars.forEach((bar, index) => {
            const high = highs[index];
            const low = lows[index];
            const x = bar.x;
            const barWidth = Number.isFinite(bar.width) ? bar.width : 12;
            const hasHigh = Number.isFinite(high) && high > 0;
            const hasLow = Number.isFinite(low) && low < 0;

            if (style === BAR_CHART_EXCURSION_STYLES.TICKS) {
                const drawHigh = showHigh && hasHigh;
                const drawLow = showLow && hasLow;
                if (!drawHigh && !drawLow) return;

                const range = getNeedleRange(
                    hasHigh ? high : 0,
                    hasLow ? low : 0,
                    drawHigh,
                    drawLow
                );
                if (!range) return;

                ctx.beginPath();
                ctx.strokeStyle = needleColor;
                ctx.lineWidth = 1.5;
                ctx.moveTo(x, yScale.getPixelForValue(range.from));
                ctx.lineTo(x, yScale.getPixelForValue(range.to));
                ctx.stroke();

                const capHalfWidth = getCappedNeedleCapHalfWidth(barWidth);
                ctx.lineWidth = Math.max(2, Math.min(3, barWidth * 0.08));

                if (drawHigh) {
                    const highY = yScale.getPixelForValue(high);
                    ctx.beginPath();
                    ctx.strokeStyle = highColor;
                    ctx.moveTo(x - capHalfWidth, highY);
                    ctx.lineTo(x + capHalfWidth, highY);
                    ctx.stroke();
                }

                if (drawLow) {
                    const lowY = yScale.getPixelForValue(low);
                    ctx.beginPath();
                    ctx.strokeStyle = lowColor;
                    ctx.moveTo(x - capHalfWidth, lowY);
                    ctx.lineTo(x + capHalfWidth, lowY);
                    ctx.stroke();
                }
                return;
            }

            const drawHigh = showHigh && hasHigh;
            const drawLow = showLow && hasLow;
            if (!drawHigh && !drawLow) return;
            const range = getNeedleRange(
                hasHigh ? high : 0,
                hasLow ? low : 0,
                drawHigh,
                drawLow
            );
            if (!range) return;

            ctx.beginPath();
            ctx.strokeStyle = needleColor;
            ctx.lineWidth = 1.5;
            ctx.moveTo(x, yScale.getPixelForValue(range.from));
            ctx.lineTo(x, yScale.getPixelForValue(range.to));
            ctx.stroke();
        });

        ctx.restore();
    },
};

const BarChart = ({
    seasonalBarChartData,
    showMFE,
    showMAE,
    barClicked,
    barLongPressed,
    barChartLongOrShort,
    UITheme,
    barChartExcursionStyle,
}) => {
    const chartRef = useRef(null);
    const pressRef = useRef({ timer: null, x: 0, y: 0, fired: false, firedAt: 0 });
    const { rdd, loggedinUser } = useContext(UserContext);
    const tc = themeColors(UITheme);
    const excursionStyle = normalizeBarChartExcursionStyle(barChartExcursionStyle);
    const excursionVisibility = getExcursionVisibility(
        barChartLongOrShort,
        showMFE,
        showMAE
    );

    // Derive the complete Chart.js payload during render. Effect-backed state
    // briefly painted the previous ticker after a fast row change.
    const {
        dataMain,
        dataMainColors,
        dataHigh,
        dataLow,
        dataMax,
        dataMin,
        labels,
    } = useMemo(() => {
        const series = buildBarChartSeries(seasonalBarChartData, {
            green: tc.barGreen,
            red: tc.barRed,
        });

        return {
            dataMain: series.main,
            dataMainColors: series.mainColors,
            dataHigh: series.highs,
            dataLow: series.lows,
            dataMax: excursionVisibility.showHigh ? series.upperRemainders : [],
            dataMin: excursionVisibility.showLow ? series.lowerRemainders : [],
            labels: series.labels,
        };
    }, [
        seasonalBarChartData,
        excursionVisibility.showHigh,
        excursionVisibility.showLow,
        tc.barGreen,
        tc.barRed,
    ]);

    let axisFontSize = '20vw';
    let tooltipEnabled = true;

    if (rdd.isMobile && !rdd.isTablet && window.innerHeight > window.innerWidth) {
        axisFontSize = '15vw';
        tooltipEnabled = false;
    } else if (rdd.isMobile && !rdd.isTablet && window.innerHeight < window.innerWidth) {
        axisFontSize = '18vw';
        tooltipEnabled = false;
    } else if (rdd.isMobile && rdd.isTablet && window.innerHeight > window.innerWidth) {
        if (window.innerHeight > 1024) axisFontSize = '26vw';
        else axisFontSize = '20vw';
    } else if (rdd.isMobile && rdd.isTablet && window.innerHeight < window.innerWidth) {
        axisFontSize = '16vw';
    } else if (!rdd.isMobile) {
        axisFontSize = '17vw';
    }

    const datasets = [{
        label: 'dataMain',
        data: dataMain,
        backgroundColor: dataMainColors,
    }];
    if (excursionStyle === BAR_CHART_EXCURSION_STYLES.FILLED) {
        datasets.push(
            {
                label: 'dataMax',
                data: dataMax,
                backgroundColor: tc.barMFE,
            },
            {
                label: 'dataMin',
                data: dataMin,
                backgroundColor: tc.barMAE,
            }
        );
    }

    const data = { labels, datasets };
    const scaleValues = [0, ...dataMain].filter(Number.isFinite);
    if (excursionStyle !== BAR_CHART_EXCURSION_STYLES.FILLED) {
        if (excursionVisibility.showHigh) {
            scaleValues.push(...dataHigh.filter(value => Number.isFinite(value) && value > 0));
        }
        if (excursionVisibility.showLow) {
            scaleValues.push(...dataLow.filter(value => Number.isFinite(value) && value < 0));
        }
    }
    const scaleBounds = excursionStyle === BAR_CHART_EXCURSION_STYLES.FILLED
        ? {}
        : {
            suggestedMin: Math.min(...scaleValues),
            suggestedMax: Math.max(...scaleValues),
        };
    // Match Filled Extensions: colors stay tied to chart position for both
    // directions. The upper extreme is green and the lower extreme is pink;
    // only the MFE/MAE meaning changes for a short pattern.
    const { highColor, lowColor } = getPositionalExcursionColors(tc.barMFE, tc.barMAE);
    const needleColor = UITheme === 'dark'
        ? 'rgba(220, 225, 232, 0.92)'
        : 'rgba(25, 30, 35, 0.82)';
    const zeroLineColor = getBarChartZeroLineColor(UITheme);

    const options = {
        animation: false,
        onClick: function (event, item) {
            // A press-and-hold already showed this bar's readout: do not also open the price chart.
            if (Date.now() - pressRef.current.firedAt < 800) return;
            if (item.length > 0) {
                barClicked(labels[item[0].index]);
            }
        },
        normalized: true,
        maintainAspectRatio: false,
        scales: {
            y: {
                stacked: excursionStyle === BAR_CHART_EXCURSION_STYLES.FILLED,
                beginAtZero: true,
                ...scaleBounds,
                ticks: {
                    color: tc.tickColor,
                    font: { size: axisFontSize },
                    callback: function (val) {
                        const valueString = val.toString();
                        let renderedValue = val;
                        if (valueString.length > 10) renderedValue = renderedValue.toFixed(2);
                        return renderedValue + '%';
                    },
                },
                grid: {
                    display: false,
                },
            },
            x: {
                stacked: excursionStyle === BAR_CHART_EXCURSION_STYLES.FILLED,
                ticks: {
                    color: tc.tickColor,
                    font: { size: axisFontSize },
                },
                grid: {
                    display: false,
                },
            },
        },
        plugins: {
            legend: {
                display: false,
            },
            tradeWaveExcursionOverlay: {
                style: excursionStyle,
                highs: dataHigh,
                lows: dataLow,
                showHigh: excursionVisibility.showHigh,
                showLow: excursionVisibility.showLow,
                highColor,
                lowColor,
                needleColor,
                zeroLineColor,
            },
            tooltip: {
                enabled: tooltipEnabled,
                position: 'twBesideCursor',
                yAlign: 'center',
                caretPadding: 14,
                callbacks: {
                    title: function (context) {
                        return 'year: ' + context[0].label;
                    },
                    afterTitle: function (context) {
                        const strategy = barChartLongOrShort === 'long'
                            ? 'strategy: Long'
                            : 'strategy: Short';
                        // Named period rows carry each season's own dates (TW-TASK-0043).
                        const row = Array.isArray(seasonalBarChartData) && context && context[0]
                            ? seasonalBarChartData[context[0].dataIndex]
                            : null;
                        const season = namedSeasonLabel(row);
                        return season ? [`dates: ${season}`, strategy] : strategy;
                    },
                    beforeBody: function (context) {
                        let result = '';
                        switch (context[0].dataset.label) {
                            case 'dataMin':
                                result = excursionVisibility.lowKind + ': min price';
                                break;
                            case 'dataMax':
                                result = excursionVisibility.highKind + ': max price';
                                break;
                            case 'dataMain':
                                result = 'strategy data';
                                break;
                            default:
                                break;
                        }
                        return result;
                    },
                    label: function (context) {
                        let pct = Number.parseFloat(context.raw);
                        if (barChartLongOrShort === 'short') pct *= -1;
                        return 'gain:' + formatPercent(pct);
                    },
                    afterBody: function (context) {
                        if (
                            excursionStyle === BAR_CHART_EXCURSION_STYLES.FILLED
                            || context[0].dataset.label !== 'dataMain'
                        ) return [];

                        const dataIndex = context[0].dataIndex;
                        const directionMultiplier = barChartLongOrShort === 'short' ? -1 : 1;
                        const lines = [];
                        if (excursionVisibility.showHigh && dataHigh[dataIndex] > 0) {
                            lines.push(
                                `${excursionVisibility.highKind}: ${formatPercent(dataHigh[dataIndex] * directionMultiplier)}`
                            );
                        }
                        if (excursionVisibility.showLow && dataLow[dataIndex] < 0) {
                            lines.push(
                                `${excursionVisibility.lowKind}: ${formatPercent(dataLow[dataIndex] * directionMultiplier)}`
                            );
                        }
                        return lines;
                    },
                },
            },
        },
    };

    // Phones only (barLongPressed is passed for phones): press and hold a bar for 500 ms.
    const LONG_PRESS_MS = 500;
    const MOVE_TOLERANCE_PX = 10;
    const clearPress = () => {
        if (pressRef.current.timer) clearTimeout(pressRef.current.timer);
        pressRef.current.timer = null;
    };
    const barIndexAt = (clientX) => {
        const chart = chartRef.current;
        if (!chart || !chart.canvas || !chart.scales || !chart.scales.x) return -1;
        const rect = chart.canvas.getBoundingClientRect();
        const index = Math.round(chart.scales.x.getValueForPixel(clientX - rect.left));
        return Number.isInteger(index) && index >= 0 && index < labels.length ? index : -1;
    };
    const pressHandlers = barLongPressed ? {
        onTouchStart: (event) => {
            const touch = event.touches && event.touches[0];
            if (!touch || event.touches.length > 1) { clearPress(); return; }
            clearPress();
            pressRef.current.x = touch.clientX;
            pressRef.current.y = touch.clientY;
            pressRef.current.timer = setTimeout(() => {
                pressRef.current.timer = null;
                const index = barIndexAt(pressRef.current.x);
                if (index < 0) return;
                pressRef.current.firedAt = Date.now();
                barLongPressed(labels[index]);
            }, LONG_PRESS_MS);
        },
        onTouchMove: (event) => {
            const touch = event.touches && event.touches[0];
            if (!touch) return;
            if (Math.abs(touch.clientX - pressRef.current.x) > MOVE_TOLERANCE_PX
                || Math.abs(touch.clientY - pressRef.current.y) > MOVE_TOLERANCE_PX) clearPress();
        },
        onTouchEnd: clearPress,
        onTouchCancel: clearPress,
        onContextMenu: (event) => event.preventDefault(),
    } : {};

    return (
        <div
            style={{
                backgroundColor: UIcolors(loggedinUser, UITheme)['background_barchart'],
                height: '100%',
                ...(barLongPressed ? { WebkitTouchCallout: 'none', WebkitUserSelect: 'none', userSelect: 'none' } : {}),
            }}
            {...pressHandlers}
        >
            <Bar
                ref={chartRef}
                key={`${UITheme}`}
                data={data}
                options={options}
                plugins={[excursionOverlayPlugin]}
            />
        </div>
    );
};

export default React.memo(BarChart);
