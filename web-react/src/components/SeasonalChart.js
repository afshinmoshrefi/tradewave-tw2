import React, { useContext, useEffect, useState, useRef } from 'react';
import { unstable_batchedUpdates } from 'react-dom';
import { Line } from 'react-chartjs-2';
import { UserContext } from './UserContext';
import Tippy from '@tippyjs/react';
import 'chartjs-plugin-annotation';

import { FaAngleDoubleLeft } from "react-icons/fa";
import { BsQuestionCircle } from "react-icons/bs";
import { BiExport } from 'react-icons/bi';
import { incrementDate, setCookie, getCookie } from './Common';
import SeasonalChartStats from './SeasonalChartStats';
import './styles/SeasonalChart.css';
import { minDaysOut, maxDaysOut, customYearsDesc } from './Common';
import CheckBox from './CheckBox';
import { userAccessToSelectedSecurity } from './Common';
import { BsDownload, BsPencilSquare } from 'react-icons/bs';
import { UIcolors, themeColors } from './Common';
import { opp_dashboard_dialog_content } from './Common';
import { BsFillCircleFill } from "react-icons/bs";
import { brand, trend_chart_left_gap_days, setTrendChartLeftGap } from './Common'
import { peCycleAfterYearDelta } from './viewerCycleState'
import { getTrendChartResizeTooltips } from './trendChartResizeTooltips'
import { trendChartStartDateFor } from './startDateNudge'
import { rightResizeDays } from './trendRightResize'
import TrendZoomButton from './TrendZoomButton'
import { cleanTrendZoom, loadTrendZoom, saveTrendZoom, trendZoomRange } from './trendZoom'

// Outline + hint colour for the draggable trend window on phones.
const TREND_DRAG_ACCENT = 'rgba(0, 220, 255, 0.9)';
// How far each phone drag handle reaches outside the window edge (px), so a finger
// that lands just outside a narrow window still grabs the edge.
const PHONE_EDGE_REACH = 22;
// Phone drag zones are a band around the visible grip bar (40px), not the full chart
// height, so a page swipe above or below the bar never grabs an edge.
const PHONE_GRIP_BAND = 96;
// "2026-12-08" -> "Dec 8". The trend chart is an average year, so no year is shown.
const TREND_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export const trendHoverDate = (d) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(d || ''));
    if (!m) return String(d || '');
    return TREND_MONTHS[parseInt(m[2], 10) - 1] + ' ' + parseInt(m[3], 10);
};

const SeasonalChart = (props) => {

    const currentYear = new Date().getFullYear().toString();

    const debug_events = false;

    const { browserH, browserW, rdd, infoTextSize, loggedinUser, wpUserLevels, globalTextSize, token } = useContext(UserContext);
    const tc = themeColors(props.UITheme);
    const selectedSecurityAccess = Array.isArray(props.securityTypeList2)
        ? userAccessToSelectedSecurity(props.securityTypeList2, props.selectedSecurity)[0]
        : '';
    const resizeTooltips = getTrendChartResizeTooltips({
        loggedinUser,
        wpUserLevels,
        selectedSecurityAccess,
    });
    const [x0, SetX0] = useState(0);
    const [x1, SetX1] = useState(0);
    // Zoom: margin days shown on each side of the window (0 = the full chart).
    const [zoomDays, SetZoomDays] = useState(loadTrendZoom);
    const zoomRange = trendZoomRange(x0, x1, Array.isArray(props.chartData) ? props.chartData.length : 0, zoomDays);
    const zoomedRef = useRef(false);
    zoomedRef.current = Boolean(zoomRange);

    const [oppDivLTWH, SetOppDivLTWH] = useState([0, 0, 0, 0, 0]); // dimensions of the div overlay on opp-window

    // pixelsPerDay system - complete rewrite for stability
    const pixelsPerDayRef = useRef(3.5);         // Current pixelsPerDay value
    const lastBrowserWidth = useRef(browserW);   // Last browser width for scaling
    const maxOpportunityWidth = useRef(0);       // Maximum opportunity window width seen (most accurate)
    const loadedInitialValue = useRef(false);    // Whether we've loaded from cookie
    const opportunityLoading = useRef(false);    // Track new opportunity loading state
    const minReliableWidth = useRef(100);        // Minimum width for reliable measurements


    const activePPDRef = useRef(3.5);

    var questionSize = 16;
    if (rdd.isTablet && browserH > browserW) {
        if (browserH > 1024) questionSize = 30;
        else questionSize = 22;
    }

    var statsDivLoc = 'below';  // above or below

    const ref = useRef(null);
    const refLeft = useRef(null);
    const refRight = useRef(null);
    const chartRef = useRef(null);
    // Desktop: the date under the mouse inside the window (the window covers the chart's own tooltip).
    const [hoverTag, SetHoverTag] = useState(null);

    // Reference to the last valid window position
    const needsRepositioning = useRef(false);
    const lastValidPosition = useRef({ x: 0, y: 0, width: 0, height: 0 });

    // Where the drawn highlight ends, for right-edge drags (see trendRightResize.js).
    const highlightSpanRef = useRef({ endPastChart: false, visibleDays: 0 });

    // Phones: the drag window is always shown, placed from the chart's own geometry.
    // Opening it used to need a tap, and the tap only worked when the browser also sent
    // a compatibility mousemove (Chart.js maps touchstart to mousedown, which the
    // annotation enter/leave logic ignores) - unreliable on real phones (owner 2026-12-05).
    // Phones only: tablets keep the tap-to-open window and the old drag (desktop check 2026-12-05).
    const overlayAlwaysOn = !!rdd.isMobile && !rdd.isTablet;
    const draggingRef = useRef(false);
    const lastTouchAtRef = useRef(0);

    // Phones: one-tap Undo for the last drag (2026-12-05). The snapshot is the view
    // before the drag; restoring it uses the same setters the drag used.
    const latestViewRef = useRef({});
    latestViewRef.current = {
        startDate: props.startDate,
        daysOut: props.daysOut,
        trendChartStartDate: props.trendChartStartDate,
        PEselected: props.PEselected,
    };
    // Phones: after a drag that changes the dates, hold the trend chart for 0.5 s so the
    // user sees the new window, then go to the bar chart (owner 2026-12-05). A new drag
    // inside that 0.5 s cancels the jump.
    const PHONE_JUMP_DELAY_MS = 500;
    const jumpTimerRef = useRef(null);
    const cancelPhoneJump = () => {
        if (jumpTimerRef.current) { clearTimeout(jumpTimerRef.current); jumpTimerRef.current = null; }
    };
    const schedulePhoneJump = () => {
        cancelPhoneJump();
        jumpTimerRef.current = setTimeout(() => { jumpTimerRef.current = null; props.chartTo(0); }, PHONE_JUMP_DELAY_MS);
    };
    useEffect(() => cancelPhoneJump, []);
    const [undoSnap, SetUndoSnap] = useState(null);
    const rememberForUndo = () => {
        if (overlayAlwaysOn) SetUndoSnap({ ...latestViewRef.current, at: Date.now() });
    };
    useEffect(() => {
        if (!undoSnap) return undefined;
        const t = setTimeout(() => SetUndoSnap(null), 8000);
        return () => clearTimeout(t);
    }, [undoSnap]);
    const applyUndo = () => {
        const snap = undoSnap;
        if (!snap) return;
        SetUndoSnap(null);
        unstable_batchedUpdates(() => {
            props.SetStartDate(snap.startDate);
            props.SetDaysOut(snap.daysOut);
            props.SetTrendChartStartDate(trendChartStartDateFor(snap.startDate));
            if (snap.PEselected && snap.PEselected !== props.PEselected) props.SetPEselected(snap.PEselected);
            props.SetMonthsAndQtrs('Months & Qtrs');
            props.SetRowIndexClicked(-1);
            const chartData = props.consolidatedSeasonalData;
            if (!chartData || chartData.length === 0 || snap.startDate < chartData[0][0]) {
                props.SetConsolidatedSeasonalData([]);
            }
        });
    };
    const oppDivRef = useRef([0, 0, 0, 0, 0]);
    const boxIndexRef = useRef({ x0: 0, x1: 0 });
    // Phones only: nothing to mark until a chart is drawn, so the always-on window is not
    // placed (and, see oppDivStyle, not shown) while there is no chart data.
    const hasTrendData = Array.isArray(props.chartData) && props.chartData.length > 0;
    const hasTrendDataRef = useRef(hasTrendData);
    hasTrendDataRef.current = hasTrendData;
    const placeOverlayFromChart = () => {
        if (!overlayAlwaysOn || draggingRef.current) return;
        if (!hasTrendDataRef.current) return;
        const chart = chartRef.current;
        const xs = chart?.scales?.x;
        const area = chart?.chartArea;
        const canvas = chart?.canvas;
        const overlay = ref.current;
        const parent = overlay?.offsetParent;
        if (!xs || !area || !canvas || !parent) return;
        const { x0: i0, x1: i1 } = boxIndexRef.current;
        const left = xs.getPixelForValue(i0);
        const right = xs.getPixelForValue(i1);
        if (!Number.isFinite(left) || !Number.isFinite(right) || right <= left) return;
        const pr = parent.getBoundingClientRect();
        const cr = canvas.getBoundingClientRect();
        const next = [cr.left - pr.left + left, cr.top - pr.top + area.top, right - left, area.bottom - area.top];
        const cur = oppDivRef.current;
        if (next.every((v, i) => Math.abs(v - (cur[i] || 0)) < 0.5)) return;
        lastValidPosition.current = { x: next[0], y: next[1], width: next[2], height: next[3] };
        SetOppDivLTWH(next);
    };
    oppDivRef.current = oppDivLTWH;
    boxIndexRef.current = { x0, x1 };
    // A reset to zero (new data, an iOS leave, a snap-back) or a moved window re-places it.
    useEffect(() => {
        if (!overlayAlwaysOn) return undefined;
        const t = setTimeout(placeOverlayFromChart, 30);
        return () => clearTimeout(t);
    }, [oppDivLTWH[2], x0, x1]); // eslint-disable-line react-hooks/exhaustive-deps
    const overlayPlacementPlugin = {
        id: 'overlayPlacementPlugin',
        afterRender: () => {
            if (overlayAlwaysOn) setTimeout(placeOverlayFromChart, 0);
        },
    };



    const getExactPPDFromChart = () => {
        const chart = chartRef.current;
        const x = chart?.scales?.x;
        if (!x) return null;

        // Category scale: indices 0,1 are adjacent labels
        const p0 = x.getPixelForValue(0);
        const p1 = x.getPixelForValue(1);
        const step = Math.abs(p1 - p0);

        if (!Number.isFinite(step) || step <= 0) return null;
        return step; // CSS pixels
    };



    // Load pixelsPerDay from cookie on component mount - only once
    useEffect(() => {
        if (!loadedInitialValue.current) {
            const savedRatioStr = getCookie('sc_ratio_txt');
            const cookieVersion = getCookie('sc_ratio_version');

            // Default values
            let usablePixelsPerDay = 3.5;
            let usableMaxWidth = 0;

            if (savedRatioStr) {
                try {
                    // Parse the cookie values
                    const parts = savedRatioStr.split(',');

                    // If this is a v2 cookie (from our new version) or there are exactly 3 values
                    if (cookieVersion === '2' || parts.length === 3) {
                        const [savedBrowserWidth, savedMaxOppWidth, savedPixelsPerDay] = parts.map(Number);

                        if (debug_events) {
                            console.log('Loading from cookie:', {
                                cookieVersion: cookieVersion || 'legacy',
                                savedBrowserWidth,
                                savedMaxOppWidth,
                                savedPixelsPerDay,
                                currentBrowserWidth: browserW
                            });
                        }

                        // Values appear valid
                        if (savedBrowserWidth > 0 && savedPixelsPerDay > 0) {
                            // If browser size changed, scale the values
                            if (Math.abs(browserW - savedBrowserWidth) > 50) {
                                const scaleFactor = browserW / savedBrowserWidth;
                                usablePixelsPerDay = savedPixelsPerDay * scaleFactor;
                                usableMaxWidth = savedMaxOppWidth * scaleFactor;
                            } else {
                                // No scaling needed
                                usablePixelsPerDay = savedPixelsPerDay;
                                usableMaxWidth = savedMaxOppWidth;
                            }
                        }
                    } else {
                        // Legacy cookie with a different format
                        if (debug_events) {
                            console.log('Found legacy cookie format, using default values');
                        }
                    }
                } catch (e) {
                    console.error('Error parsing ratio cookie:', e);
                }
            }

            // Set the values
            pixelsPerDayRef.current = usablePixelsPerDay;
            maxOpportunityWidth.current = usableMaxWidth;
            lastBrowserWidth.current = browserW;
            loadedInitialValue.current = true;

            // Save the cookie with version to establish new format
            setCookie('sc_ratio_version', '2', 300);
            setCookie('sc_ratio_txt',
                browserW + ',' +
                maxOpportunityWidth.current + ',' +
                pixelsPerDayRef.current,
                300);

            if (debug_events) {
                console.log('Initialized pixelsPerDay:', pixelsPerDayRef.current);
            }
        }
    }, [browserW]);

    // Update pixelsPerDay when a larger opportunity window is seen
    const updatePixelsPerDay = (oppWidth, daysOut) => {
        // A zoomed chart has many more pixels per day; never save that as the full-chart
        // ratio (the drags read the live ratio from the chart either way).
        if (zoomedRef.current) return false;

        // Skip updates during opportunity loading unless window is larger than before
        if (opportunityLoading.current && oppWidth <= maxOpportunityWidth.current) {
            return false;
        }

        // Only update if this window is larger than what we've seen before
        // This is the key part - only update from larger windows
        if (oppWidth > maxOpportunityWidth.current && oppWidth >= minReliableWidth.current) {
            // Calculate new pixelsPerDay
            const newPixelsPerDay = oppWidth / daysOut;

            if (debug_events) {
                console.log('Updating pixelsPerDay:', {
                    oldMaxWidth: maxOpportunityWidth.current,
                    newMaxWidth: oppWidth,
                    oldPixelsPerDay: pixelsPerDayRef.current,
                    newPixelsPerDay,
                    daysOut
                });
            }

            // Update stored values
            maxOpportunityWidth.current = oppWidth;
            pixelsPerDayRef.current = newPixelsPerDay;

            // Save to cookie for persistence
            setCookie('sc_ratio_txt',
                browserW + ',' +
                maxOpportunityWidth.current + ',' +
                pixelsPerDayRef.current,
                300);

            return true;
        }

        return false;
    };

    useEffect(() => {
        let xx0 = 0;
        let xx1 = 0;
        let c = 0;

        let date0 = props.startDate;
        let date1 = incrementDate(props.startDate, props.daysOut - 1);

        let first_date_seasonal_chart = '';
        let last_date_seasonal_chart = '';
        if (props.consolidatedSeasonalData.length > 0) {
            first_date_seasonal_chart = props.consolidatedSeasonalData[0][0];
            last_date_seasonal_chart = props.consolidatedSeasonalData[props.consolidatedSeasonalData.length - 1][0];
        }

        if (first_date_seasonal_chart !== '' && props.startDate < first_date_seasonal_chart) {
            let sd = props.startDate.substring(0, 10);
            let y = parseInt(sd.substring(0, 4)) + 1;
            date0 = y.toString() + sd.substring(4, 10);
            date1 = incrementDate(date0, props.daysOut - 1);
        }
        else if (first_date_seasonal_chart !== '' && props.startDate >= last_date_seasonal_chart) {
            let sd = props.startDate.substring(0, 10);
            let y = parseInt(sd.substring(0, 4)) - 1;
            date0 = y.toString() + sd.substring(4, 10);
            date1 = incrementDate(date0, props.daysOut - 1);
        }

        props.consolidatedSeasonalData.forEach((r) => {
            if (r[0] === date0) xx0 = c;
            if (r[0] === date1) xx1 = c;
            c++;
        });

        if (xx1 === 0) xx1 = c;
        SetX0(xx0);
        SetX1(xx1);
        highlightSpanRef.current = {
            endPastChart: last_date_seasonal_chart !== '' && date1 > last_date_seasonal_chart,
            visibleDays: xx1 - xx0 + 1,
        };

        // Flag that we're loading a new opportunity
        opportunityLoading.current = true;

        // Reset the flag after a short delay to allow for initial rendering
        setTimeout(() => {
            opportunityLoading.current = false;
        }, 500);

        SetOppDivLTWH([0, 0, 0, 0, 0]); // resetting the div for interactive sizing of opp window
        lastValidPosition.current = { x: 0, y: 0, width: 0, height: 0 };

    }, [props.startDate, props.symbol, props.daysOut, props.seasonalYears, props.consolidatedSeasonalData, props.janDecDateRange]);

    var xAxisFont = 12;
    var yAxisFont = 12;
    var questionDisplay = 'none';
    var doubleArrowDisplay = 'none';
    var showTitleDiv = 'none';

    var scstatHeight = '92%';
    var linechartControlsHeight = '8%';

    var chartHeight = '95%';
    var statsHeight = '5%';
    var statsWidth = '100%';

    var svFont = '7vw';
    var showChartTitle = true;
    var caretSize = '30';
    var resizerWidth = '5px';
    var oppDivBackgroundColor = tc.oppWindowBg;
    var div1W = '20%';
    var div2W = '60%';
    var div3W = '20%';

    const phonePortraitHeader = rdd.isMobile && !rdd.isTablet && browserH > browserW;
    if (rdd.isMobile && !rdd.isTablet && browserH > browserW) { div1W = '30%'; div2W = '63%'; div3W = '7%'; }
    else if (rdd.isMobile && !rdd.isTablet && browserH < browserW) { }
    else if (rdd.isMobile && rdd.isTablet && browserH > browserW) { }
    else if (rdd.isMobile && rdd.isTablet && browserH < browserW) { }

    if (rdd.isMobile) {
        caretSize = '20';
        doubleArrowDisplay = 'flex';
        questionDisplay = 'flex';
        resizerWidth = '50%';
        oppDivBackgroundColor = tc.oppWindowBgActive;
        svFont = '10vw';
    }
    else if (rdd.isMobile && !rdd.isTablet && browserH < browserW) {
        doubleArrowDisplay = 'flex';
        questionDisplay = 'flex';
    }
    else if (rdd.isMobile && rdd.isTablet && browserH > browserW && browserH > 1024) caretSize = '40';
    if (rdd.isMobile) {
        if (rdd.isTablet) {
            if (browserH > browserW) {
                caretSize = '30';
                questionDisplay = 'flex';
                doubleArrowDisplay = 'flex';
                xAxisFont = browserW / 55;
                yAxisFont = browserW / 50;
                showTitleDiv = 'flex';
                chartHeight = '90%';
                statsHeight = '10%';
                linechartControlsHeight = '12%';
                scstatHeight = '88%';
                showChartTitle = false;
            }
            else {
                questionDisplay = 'none';
                xAxisFont = browserW / 75;
                yAxisFont = browserW / 75;
                svFont = '7vw';
            }
        }
        else {
            showTitleDiv = 'flex';
            chartHeight = '90%';
            statsHeight = '10%';
            linechartControlsHeight = '12%';
            scstatHeight = '88%';
            showChartTitle = false;
        }
    }

    // console.log('ppppppppppppppppppppppppppppppppppppppppppppppprops.chartData=',props.chartData);

    const data = {
        // Replace the category dates with each response so mounted charts cannot retain old windows.
        labels: props.chartData.map(([date]) => date),
        datasets: [
            { fill: true },
            {
                borderWidth: 2,
                pointBorderWidth: 0.1,
                data: props.chartData,
                backgroundColor: tc.lineFill,
                borderColor: tc.lineColor,
            },
        ],
    };

    const highlightBox = {
        drawTime: "afterDatasetsDraw",
        display: true,
        type: "box",
        xMin: x0,
        xMax: x1,
        backgroundColor: tc.oppWindowBg,
        // Phones have no hover cursor: outline the window so the trend chart reads as
        // something to touch, unlike the look-alike price chart (owner 2026-12-05).
        // Desktop and tablets keep the plugin's default 1px outline.
        ...(overlayAlwaysOn ? { borderColor: TREND_DRAG_ACCENT, borderWidth: 2, borderDash: [5, 3] } : {}),

        enter(event) {
            if (debug_events) console.log('event:annotation:enter');
            let divX = event.element['x'];
            let divY = event.element['y'];
            let oppHeight = event.element['height'];
            let oppWidth = event.element['width'];
            let controlDivHeight = document.getElementsByClassName('seasonal-chart-controls')[0]?.['offsetHeight'] || 0;
            let statsDivHeight = document.getElementsByClassName('seasonal-chart-stats')[0]?.['offsetHeight'] || 0;

            // Store these values for future reference
            lastValidPosition.current = {
                x: divX,
                y: statsDivLoc === 'above' ? divY + controlDivHeight + statsDivHeight : divY + controlDivHeight,
                width: oppWidth,
                height: oppHeight
            };

            // Apply the new position
            if (statsDivLoc === 'above') {
                SetOppDivLTWH([divX, divY + controlDivHeight + statsDivHeight, oppWidth, oppHeight]);
            } else {
                SetOppDivLTWH([divX, divY + controlDivHeight, oppWidth, oppHeight]);
            }

            let oppWidthValid = true;
            if (x0 < 0 || x1 >= 365) oppWidthValid = false;

            if (debug_events) {
                console.log('Annotation enter:', {
                    oppWidth,
                    daysOut: props.daysOut,
                    pixelsPerDay: pixelsPerDayRef.current,
                    maxOpportunityWidth: maxOpportunityWidth.current,
                    calculatedPPD: oppWidth / props.daysOut,
                    oppWidthValid
                });
            }

            // Only update pixelsPerDay if this is a valid opportunity window and not during loading
            if (oppWidthValid && !opportunityLoading.current) {
                updatePixelsPerDay(oppWidth, props.daysOut);
            }

            needsRepositioning.current = false;
            if (rdd.isAndroid) props.swiper.enabled = false;
        },
        leave(event) {
            if (rdd.isAndroid) {
                props.swiper.enabled = true;
                SetOppDivLTWH([0, 0, 0, 0, 0]);
            }
            if (debug_events) console.log('event:annotation:leave');
        }
    };

    const options = {
        animation: {
            duration: 0
        },

        maintainAspectRatio: false,
        responsive: true,
        scales: {
            y: {
                display: false,
                ticks: {
                    font: { size: yAxisFont },
                    callback: function (val, index) { return val + '%'; },
                }
            },

            x: {
                ticks: {
                    color: tc.tickColor,
                    font: { size: xAxisFont },
                    callback: function (val) {
                        return this.getLabelForValue(val).substring(5);
                    },
                },
                // Zoom: only the window and its margins (the y axis fits the visible days).
                ...(zoomRange ? { min: zoomRange.min, max: zoomRange.max } : {}),
                // min:data['datasets'][1]['data'][0][0].substring(5)
                // min: data?.['datasets']?.[1]?.['data']?.[0]?.[0]?.substring(5) ?? currentYear+'-01-01'
            }
        },
        plugins: {
            legend: { display: false },
            title: { display: false, text: props.chartTitle },
            tooltip: {
                displayColors: false,
                callbacks: {
                    title: () => '',
                    label: (ctx) => trendHoverDate(ctx.label),
                },
            },
            annotation: {
                display: false,
                annotations: {
                    box1: highlightBox,
                }
            }
        },
        // Handle resizing properly
        onResize: function (chart, size) {
            needsRepositioning.current = true;
            if (overlayAlwaysOn) return; // placeOverlayFromChart runs after the redraw
            if (zoomedRef.current) {
                // The saved ratio is for the full chart; the next hover places the window again.
                SetOppDivLTWH([0, 0, 0, 0, 0]);
                return;
            }

            // Schedule a redraw of the opportunity window
            setTimeout(() => {
                if (oppDivLTWH[2] > 0 && lastValidPosition.current.width > 0) {
                    // Calculate new position based on pixelsPerDay and daysOut
                    const newWidth = props.daysOut * pixelsPerDayRef.current;
                    const scaleFactor = size.width / (size.previousWidth || size.width);

                    const newPosition = [
                        lastValidPosition.current.x * scaleFactor,
                        lastValidPosition.current.y,
                        newWidth,
                        lastValidPosition.current.height,
                        0
                    ];

                    SetOppDivLTWH(newPosition);
                }
            }, 150);
        }
    };

    const doubleLeftArrow = (event) => {
        props.chartTo(0);
    };

    // Permanent watermark plugin - draws on every chart render
    const watermarkPlugin = {
        id: 'watermarkPlugin',
        afterDraw: (chart) => {
            const ctx = chart.ctx;
            const chartArea = chart.chartArea;
            ctx.save();
            ctx.font = 'bold 14px Arial';
            ctx.fillStyle = props.UITheme === 'dark' ? 'rgba(255,255,255,0.18)' : 'rgba(0,0,0,0.18)';
            ctx.textAlign = 'right';
            ctx.textBaseline = 'bottom';
            ctx.fillText('TradeWave.AI', chartArea.right - 10, chartArea.bottom - 8);
            ctx.restore();
        },
    };

    const handleHelpClicked = () => {
        props.SetVideosBoxVisible(true);
    };

    const linechartControlsStyle = {
        height: linechartControlsHeight,
        display: "flex",
        width: '100%',
        backgroundColor: tc.controlBar,
        alignItems: 'center',
        justifyContent: props.seasonalBarChartData.length > 0 ? 'center' : 'left',
    };

    const oppDivStyle = {
        left: oppDivLTWH[0],
        top: oppDivLTWH[1],
        width: oppDivLTWH[2],
        height: oppDivLTWH[3],
        right: oppDivLTWH[4],
        backgroundColor: oppDivBackgroundColor,
    };
    // Phones: a window with no width has not been placed. Its drag handles reach outside
    // it, so at 0,0 they showed as a sliver on the edge of the neighbouring page. Hide it
    // until it is placed. (visibility, not display: placement needs its offsetParent.)
    if (overlayAlwaysOn && (!hasTrendData || !(oppDivLTWH[2] > 0))) oppDivStyle.visibility = 'hidden';
    // Each phone handle covers PHONE_EDGE_REACH px outside its edge and up to the same
    // inside it, never past the middle of a narrow window, so the two never overlap and
    // the rest of the window swipes pages like any other part of the chart.
    // Short charts (iPhone SE) get a shorter band so a swipe above or below still pages.
    const phoneGripBand = Math.round(Math.max(40, Math.min(PHONE_GRIP_BAND, 0.35 * (oppDivLTWH[3] || 0))));
    const phoneGripWidth = PHONE_EDGE_REACH + Math.max(8, Math.min(PHONE_EDGE_REACH, (oppDivLTWH[2] || 0) / 2));

    // Desktop hover inside the window: show the date under the mouse. On the left and
    // right edges show the window's own start and end dates. Hidden while a drag is on.
    const onOverlayHover = (event) => {
        if (draggingRef.current) return; // the drag shows its own live date
        const chart = chartRef.current;
        const box = ref.current;
        if (overlayAlwaysOn || !chart || !box || !chart.scales || !chart.scales.x || event.buttons) {
            if (hoverTag) SetHoverTag(null);
            return;
        }
        const b = box.getBoundingClientRect();
        let text;
        if (event.target.closest && event.target.closest('.seasonal-opp-left-resizer')) {
            text = 'Start ' + trendHoverDate(props.startDate);
        } else if (event.target.closest && event.target.closest('.seasonal-opp-right-resizer')) {
            text = 'End ' + trendHoverDate(incrementDate(props.startDate, props.daysOut - 1));
        } else {
            const xPix = event.clientX - chart.canvas.getBoundingClientRect().left;
            const labels = chart.data.labels || [];
            const i = Math.min(labels.length - 1, Math.max(0, Math.round(chart.scales.x.getValueForPixel(xPix))));
            text = labels.length ? trendHoverDate(labels[i]) : '';
        }
        if (!text) { if (hoverTag) SetHoverTag(null); return; }
        const y = event.clientY - b.top;
        SetHoverTag({ text, x: event.clientX - b.left, y: y > 34 ? y - 30 : y + 18 });
    };

    const handleExport = () => {
        props.SetShowWatermark(true);
        props.SetExportImage(true);
    };

    useEffect(() => {
        const resizeableEle = ref.current;
        if (!resizeableEle) return;

        const styles = window.getComputedStyle(resizeableEle);
        let width = oppDivLTWH[2];
        let resizeStartWidth = width;
        let x = 0;
        // Phones: a touch on a handle becomes a drag only after a clear sideways move.
        // A tap, a vertical scroll or a long press changes nothing (2026-12-05 audit:
        // taps moved the start date and swipes rewrote the window).
        const gesture = { startX: 0, startY: 0, active: false };
        const DRAG_START_PX = 6;
        const pointOf = (event) => (event.touches && event.touches[0]) || (event.changedTouches && event.changedTouches[0]) || event;
        const isCompatMouse = (event) => event.type.startsWith('mouse') && Date.now() - lastTouchAtRef.current < 800;
        // Returns true when this move should resize; false while still under the threshold.
        const gestureMoves = (event) => {
            if (gesture.active) return true;
            const p = pointOf(event);
            const dx = p.clientX - gesture.startX;
            const dy = p.clientY - gesture.startY;
            if (Math.abs(dx) < DRAG_START_PX && Math.abs(dy) < DRAG_START_PX) return false;
            if (Math.abs(dy) > Math.abs(dx)) { abandonGesture(); return false; }
            gesture.active = true;
            x = gesture.startX;
            return true;
        };
        // Put the window back exactly as it was, with no state change.
        const restoreWindow = () => {
            width = resizeStartWidth;
            resizeableEle.style.width = `${resizeStartWidth}px`;
            resizeableEle.style.left = `${oppDivLTWH[0]}px`;
            resizeableEle.style.right = '';
        };
        const abandonGesture = () => {
            detachGesture();
            cancelPhoneJump();
            restoreWindow();
            if (rdd.isMobile && props.swiper) props.swiper.enabled = true;
        };

        // Validate resize operations to ensure they stay within bounds
        const isValidResizeOperation = (newWidth) => {
            return newWidth >= minDaysOut * activePPDRef.current &&
                newWidth <= maxDaysOut * activePPDRef.current;
        };

        // A right-edge width spans days - 1 positions, so the shortest window is one position wide.
        // Clamp rather than ignore a move past a bound, so a fast drag still reaches it.
        const clampRightResizeWidth = (newWidth) => {
            return Math.max((minDaysOut - 1) * activePPDRef.current,
                Math.min(maxDaysOut * activePPDRef.current, newWidth));
        };

        // Phones: the window is always shown and only its handles drag, so the compat
        // mouseenter/mouseleave a tap produces must not switch page swiping off or
        // blank the window (it made the window blink and trapped the swipe).
        const onMouseEnter = () => {
            if (debug_events) console.log('event:onMouseEnter:');
            if (overlayAlwaysOn) return;
            props.swiper.enabled = false;
        };

        const onMouseLeave = () => {
            if (debug_events) console.log('event:onMouseLeave:');
            if (overlayAlwaysOn) return;
            if (rdd.isIOS) {
                SetOppDivLTWH([0, 0, 0, 0, 0]);
            }
            props.swiper.enabled = true;
        };

        const onMouseMoveRightResize = (event) => {
            if (debug_events) console.log('event:onMouseMoveRightResize:', event.type);
            if (!gestureMoves(event)) return;
            let cx = 0;
            if (event.type === "touchstart" || event.type === "touchmove") cx = event.touches[0].clientX;
            else cx = event.clientX;

            const dx = cx - x;
            x = cx;

            // Calculate new width and apply constraints
            width = clampRightResizeWidth(width + dx);
            resizeableEle.style.width = `${width}px`;

            const span = highlightSpanRef.current;
            const liveDays = rightResizeDays({
                daysOut: props.daysOut,
                deltaDays: (width - resizeStartWidth) / activePPDRef.current,
                visibleDays: span.endPastChart ? span.visibleDays : undefined,
                minDays: minDaysOut,
                maxDays: maxDaysOut,
            });
            showDragTag(event, 'End ' + trendHoverDate(incrementDate(props.startDate, liveDays - 1)), true);
        };

        const onMouseUpRightResizeOperations = (days) => {
            // Apply min/max constraints
            days = Math.max(minDaysOut, Math.min(maxDaysOut, days));

            let daysChanged = days !== Number(props.daysOut);

            if (!daysChanged) {
                // Snap a sub-day or no-op drag back onto the unchanged highlight.
                width = resizeStartWidth;
                resizeableEle.style.width = `${width}px`;
            }

            if (daysChanged) {
                // Calculate precise width without rounding
                const exactWidth = days * activePPDRef.current;

                // Set the width of the element - this is the visual representation
                resizeableEle.style.width = `${exactWidth}px`;

                // Update app state with the new daysOut (one render, like the left edge).
                rememberForUndo();
                unstable_batchedUpdates(() => {
                    props.SetDaysOut(days);
                    props.SetRowIndexClicked(-1);
                    props.SetMonthsAndQtrs('Months & Qtrs');
                });
            }
            else if (rdd.isIOS) {
                SetOppDivLTWH([0, 0, 0, 0, 0]);
            }

            if (rdd.isMobile) props.swiper.enabled = true;
            if (rdd.isTablet && browserH > browserW && daysChanged) props.chartTo(0); // tablets: unchanged behavior
            if (overlayAlwaysOn && daysChanged) schedulePhoneJump();
        };

        // One gesture at a time: every start first drops whatever a previous gesture
        // left attached (a cancelled touch never sends touchend), so a leaked move
        // handler cannot steal the next drag's movement.
        const detachGesture = () => {
            document.removeEventListener("mousemove", onMouseMoveRightResize);
            document.removeEventListener("mouseup", onMouseUpRightResize);
            document.removeEventListener("touchmove", onMouseMoveRightResize);
            document.removeEventListener("touchend", onMouseUpRightResize);
            document.removeEventListener("mousemove", onMouseMoveLeftResize);
            document.removeEventListener("mouseup", onMouseUpLeftResize);
            document.removeEventListener("touchmove", onMouseMoveLeftResize);
            document.removeEventListener("touchend", onMouseUpLeftResize);
            document.removeEventListener("touchcancel", onTouchCancel);
            draggingRef.current = false;
        };

        // The browser took the touch (scroll, system gesture): abandon the drag and put
        // the window back where the data says it is.
        const onTouchCancel = () => abandonGesture();

        const onMouseUpRightResize = (event) => {
            if (debug_events) console.log('event:onMouseUpRightResize:', event.type);
            if (!gesture.active) { abandonGesture(); return; }
            detachGesture();
            SetHoverTag(null);
            cancelPhoneJump();

            // Get actual width without rounding
            const w = parseFloat(resizeableEle.style.width || width);

            // The duration follows how far the edge moved, not the overlay width.
            const span = highlightSpanRef.current;
            let days = rightResizeDays({
                daysOut: props.daysOut,
                deltaDays: (width - resizeStartWidth) / activePPDRef.current,
                visibleDays: span.endPastChart ? span.visibleDays : undefined,
                minDays: minDaysOut,
                maxDays: maxDaysOut,
            });

            if (debug_events) {
                console.log('Mouse up resize:', {
                    width: w,
                    startWidth: resizeStartWidth,
                    days,
                    daysOut: props.daysOut,
                    pixelsPerDay: pixelsPerDayRef.current,
                    maxWidth: maxOpportunityWidth.current
                });
            }

            // Check if this width is larger than our previously recorded maximum
            // If so, update pixelsPerDay for better accuracy
            updatePixelsPerDay(w, Math.round(w / activePPDRef.current));

            onMouseUpRightResizeOperations(days);
        };

        const onMouseDownRightResize = (event) => {
            if (debug_events) console.log('event:onMouseDownRightResize:', event.type);
            if (isCompatMouse(event)) return;
            if (event.type === 'touchstart') lastTouchAtRef.current = Date.now();
            const start = pointOf(event);
            gesture.startX = start.clientX;
            gesture.startY = start.clientY;
            // Desktop mouse drags start at once, as before.
            gesture.active = !event.type.startsWith('touch');
            let cx = 0;
            if (event.type === "touchstart" || event.type === "touchmove") cx = event.touches[0].clientX;
            else cx = event.clientX;

            detachGesture();
            cancelPhoneJump();
            x = cx;
            resizeStartWidth = width;
            draggingRef.current = true;

            activePPDRef.current = getExactPPDFromChart() ?? pixelsPerDayRef.current;

            resizeableEle.style.left = styles.left;
            resizeableEle.style.right = null;
            document.addEventListener("mousemove", onMouseMoveRightResize, { passive: true });
            document.addEventListener("mouseup", onMouseUpRightResize, { passive: true });
            document.addEventListener("touchmove", onMouseMoveRightResize, { passive: true });
            document.addEventListener("touchend", onMouseUpRightResize, { passive: true });
            document.addEventListener("touchcancel", onTouchCancel, { passive: true });
        };

        const onMouseMoveLeftResize = (event) => {
            if (debug_events) console.log('event:onMouseMoveLeftResize:', event.type);
            if (!gestureMoves(event)) return;
            let cx = 0;
            if (event.type === "touchstart" || event.type === "touchmove") cx = event.touches[0].clientX;
            else cx = event.clientX;

            const dx = cx - x;
            x = cx;

            // Calculate new width and apply constraints
            const newWidth = width - dx;

            // Only apply if it's within bounds
            if (isValidResizeOperation(newWidth)) {
                width = newWidth;
                resizeableEle.style.width = `${width}px`;
            }

            // Same math as mouse-up: the right edge stays fixed.
            const daysChg = Math.round((oppDivLTWH[0] - parseFloat(styles.left || 0)) / activePPDRef.current);
            const fixedEnd = incrementDate(props.startDate, props.daysOut - 1);
            const maxStart = incrementDate(fixedEnd, -(minDaysOut - 1));
            let liveStart = incrementDate(props.startDate, -daysChg);
            if (liveStart > maxStart) liveStart = maxStart;
            showDragTag(event, 'Start ' + trendHoverDate(liveStart), false);
        };


        const md = (d) => d.substring(5, 10);

        const bumpYear = (yyyy_mm_dd, deltaYears) => {
            const y = parseInt(yyyy_mm_dd.substring(0, 4), 10) + deltaYears;
            return y.toString() + yyyy_mm_dd.substring(4, 10);
        };

        const daysBetweenInclusive = (d0, d1) => {
            return Math.floor((Date.parse(d1) - Date.parse(d0)) / 86400000) + 1;
        };

        const isPE = (sy) => typeof sy === 'string' && sy.startsWith('pe');

        // Desktop drag: show the live Start or End date at the moving edge.
        const showDragTag = (event, text, atRight) => {
            if (overlayAlwaysOn) return;
            const b = resizeableEle.getBoundingClientRect();
            const y = pointOf(event).clientY - b.top;
            SetHoverTag({ text, x: atRight ? b.width : 0, y: y > 34 ? y - 30 : y + 18 });
        };





        const onMouseUpLeftResize = (event) => {
            if (debug_events) console.log('event:onMouseUpLeftResize:', event.type);
            if (!gesture.active) { abandonGesture(); return; }
            detachGesture();
            SetHoverTag(null);
            cancelPhoneJump();

            // Get exact values
            const w = parseFloat(resizeableEle.style.width || width);

            // Calculate day change using pixelsPerDay
            let daysChg = Math.round((oppDivLTWH[0] - parseFloat(styles.left || 0)) / activePPDRef.current);

            // let new_opp_date = incrementDate(props.startDate, -daysChg);
            // let days = Math.round(w / pixelsPerDayRef.current);

            // // Update pixelsPerDay if this is a larger window
            // updatePixelsPerDay(w, days);

            // let daysChanged = (props.startDate === new_opp_date) ? false : true;
            // if (daysChanged) {
            //     let current_end_date = incrementDate(props.startDate, props.daysOut - 1);
            //     days = Math.floor((Date.parse(current_end_date) - Date.parse(new_opp_date)) / 86400000) + 1;
            // }

            const oldStart = props.startDate;
            const oldYear = parseInt(oldStart.substring(0, 4), 10);

            // Fixed right edge (must be anchored to the old state)
            const fixedEnd = incrementDate(oldStart, props.daysOut - 1);

            // Candidate new start from drag math
            let new_opp_date = incrementDate(oldStart, -daysChg);

            // Detect direction
            const movedForward = daysChg < 0;
            const movedBackward = daysChg > 0;

            // Determine if year must change when month-day wraps on Jan-Dec axis
            let yearDelta = parseInt(new_opp_date.substring(0, 4), 10) - oldYear;

            // If incrementDate did not change the year but the MM-DD wrapped, correct it
            if (yearDelta === 0) {
                const oldMD = md(oldStart);
                const newMD = md(new_opp_date);

                if (movedForward && newMD < oldMD) yearDelta = +1;
                else if (movedBackward && newMD > oldMD) yearDelta = -1;

                if (yearDelta !== 0) {
                    new_opp_date = bumpYear(new_opp_date, yearDelta);
                }
            }








            // Update pixelsPerDay if this is a larger window (keep your existing intent)
            let daysFromWidth = Math.round(w / activePPDRef.current);
            updatePixelsPerDay(w, daysFromWidth);

            // Recompute daysOut from fixed end (right edge anchored)
            let days = daysBetweenInclusive(new_opp_date, fixedEnd);

            // Clamp to allowed range
            days = Math.max(minDaysOut, Math.min(maxDaysOut, days));

            // Enforce minDaysOut by clamping start date only (since end is fixed)
            let maxStart = incrementDate(fixedEnd, -(minDaysOut - 1));
            if (new_opp_date > maxStart) {
                new_opp_date = maxStart;
                days = minDaysOut;

                const exactWidth = minDaysOut * activePPDRef.current;
                resizeableEle.style.width = `${Math.round(exactWidth)}px`;
            } else {
                // Keep the overlay width consistent with the computed day count
                const exactWidth = days * activePPDRef.current;
                resizeableEle.style.width = `${Math.round(exactWidth)}px`;
            }

            const daysChanged = (props.startDate !== new_opp_date);

            // Compute PE key, but do NOT apply it yet.
            // We'll apply it after SetStartDate so fetches don't use stale opp_start_date.
            let pendingPEKey = null;

            if (yearDelta !== 0 && props.PEselected && props.PEselected !== 'cons') {
                const nextKey = peCycleAfterYearDelta(props.PEselected, yearDelta);
                if (nextKey !== props.PEselected) {
                    pendingPEKey = nextKey;
                }
            }



            if ((daysChanged && loggedinUser === '0') || (wpUserLevels.length === 1 && wpUserLevels[0] === '1')) {
                props.SetDialogType('free-register');
                props.SetInfoBoxVisible(true);
                SetOppDivLTWH([0, 0, 0, 0, 0]);
            }
            else {
                let retArray = userAccessToSelectedSecurity(props.securityTypeList2, props.selectedSecurity);
                if (retArray[0] === 'F') {
                    props.SetDialogType('free-register');
                    props.SetInfoBoxVisible(true);
                    SetOppDivLTWH([0, 0, 0, 0, 0]);  // snap chart window back to original (mirrors free-Ripple branch)
                    return;
                }

                props.SetRowIndexClicked(-1);

                // let endDate = incrementDate(props.startDate, props.daysOut);
                // let maxDate = incrementDate(endDate, -minDaysOut);

                if (daysChanged && new_opp_date > maxStart) {
                    new_opp_date = maxStart;
                    days = minDaysOut;

                    // Calculate precise width without rounding
                    const exactWidth = minDaysOut * activePPDRef.current;
                    resizeableEle.style.width = `${Math.round(exactWidth)}px`;
                }


                if (daysChanged) rememberForUndo();
                if (daysChanged) unstable_batchedUpdates(() => {
                    // One render for the whole move (owner 2026-12-03): a native mouse-up
                    // is not batched, so start date and days used to render separately and
                    // fire a throwaway ChartData4 request that the second render cancelled.
                    props.SetStartDate(new_opp_date);
                    props.SetDaysOut(days);
                    props.SetMonthsAndQtrs('Months & Qtrs');

                    // The trend start is derived from the opportunity start, and the
                    // trend request is gated off unless the two still match, so it has
                    // to move on EVERY drag - not only the ones that refetch. Leaving it
                    // behind used to strand the trend chart and the stats that read the
                    // same data until the symbol changed. This runs on mouse-up, so it
                    // costs one trend fetch per drag, not one per pixel.
                    props.SetTrendChartStartDate(trendChartStartDateFor(new_opp_date));

                    // Only blank the loaded seasonal data when the new start falls
                    // outside it; inside the loaded range the window just moves.
                    const chartData = props.consolidatedSeasonalData;
                    const needsRefresh = !chartData || chartData.length === 0
                        || new_opp_date < chartData[0][0];
                    if (needsRefresh) {
                        props.SetConsolidatedSeasonalData([]);
                    }

                    // Apply PE year change if the year crossed into a different PE cycle
                    if (pendingPEKey) {
                        props.SetPEselected(pendingPEKey);
                    }

                });
                else {
                    if (rdd.isIOS) SetOppDivLTWH([0, 0, 0, 0, 0]);
                }

                if (rdd.isMobile) props.swiper.enabled = true;
                if (rdd.isTablet && browserH > browserW && daysChanged) props.chartTo(0); // tablets: unchanged behavior
                if (overlayAlwaysOn && daysChanged) schedulePhoneJump();
            }
        };

        const onMouseDownLeftResize = (event) => {
            if (debug_events) console.log('event:onMouseDownLeftResize:', event.type);
            if (isCompatMouse(event)) return;
            if (event.type === 'touchstart') lastTouchAtRef.current = Date.now();
            const start = pointOf(event);
            gesture.startX = start.clientX;
            gesture.startY = start.clientY;
            // Desktop mouse drags start at once, as before.
            gesture.active = !event.type.startsWith('touch');
            let cx = 0;
            if (event.type === "touchstart" || event.type === "touchmove") cx = event.touches[0].clientX;
            else cx = event.clientX;

            detachGesture();
            cancelPhoneJump();
            x = cx;
            resizeStartWidth = width;
            draggingRef.current = true;

            activePPDRef.current = getExactPPDFromChart() ?? pixelsPerDayRef.current;

            resizeableEle.style.right = styles.right;
            resizeableEle.style.left = null;
            document.addEventListener("mousemove", onMouseMoveLeftResize, { passive: true });
            document.addEventListener("mouseup", onMouseUpLeftResize, { passive: true });
            document.addEventListener("touchmove", onMouseMoveLeftResize, { passive: true });
            document.addEventListener("touchend", onMouseUpLeftResize, { passive: true });
            document.addEventListener("touchcancel", onTouchCancel, { passive: true });
        };

        if (resizeableEle) {
            resizeableEle.addEventListener("mouseenter", onMouseEnter, { passive: true });
            resizeableEle.addEventListener("mouseleave", onMouseLeave, { passive: true });
        }

        const resizerRight = refRight.current;
        if (resizerRight) {
            resizerRight.addEventListener("mousedown", onMouseDownRightResize, { passive: true });
            resizerRight.addEventListener("touchstart", onMouseDownRightResize, { passive: true });
        }

        const resizerLeft = refLeft.current;
        if (resizerLeft) {
            resizerLeft.addEventListener("mousedown", onMouseDownLeftResize, { passive: true });
            resizerLeft.addEventListener("touchstart", onMouseDownLeftResize, { passive: true });
        }

        // No cancelPhoneJump here: the drag itself changes the props this effect
        // depends on, so this cleanup runs right after every drag. Unmount cancels it.
        return () => {
            detachGesture();
            if (resizeableEle) {
                resizeableEle.removeEventListener("mouseenter", onMouseEnter);
                resizeableEle.removeEventListener("mouseleave", onMouseLeave);
            }

            if (resizerRight) {
                resizerRight.removeEventListener("mousedown", onMouseDownRightResize);
                resizerRight.removeEventListener("touchstart", onMouseDownRightResize);
            }

            if (resizerLeft) {
                resizerLeft.removeEventListener("mousedown", onMouseDownLeftResize);
                resizerLeft.removeEventListener("touchstart", onMouseDownLeftResize);
            }
        };

    }, [props.swiper, oppDivLTWH[2], props.symbol, props.janDecDateRange, browserW, props.daysOut]);

    const zoomChanged = (event) => {
        const days = cleanTrendZoom(event.target.value);
        saveTrendZoom(days);
        SetZoomDays(days);
        // A wider margin needs more days on the left: move the trend start with the gap
        // (the request gate derives the same start from the same gap) and reload.
        if (setTrendChartLeftGap(days) && !props.janDecDateRange && props.startDate) {
            props.SetTrendChartStartDate(trendChartStartDateFor(props.startDate));
            props.SetConsolidatedSeasonalData([]);
        }
        // The window overlay is placed again on the next hover (or redraw on phones).
        SetOppDivLTWH([0, 0, 0, 0, 0]);
        lastValidPosition.current = { x: 0, y: 0, width: 0, height: 0 };
    };

    const jandecChanged = () => {
        let val = Number(props.seasonalYears) ? true : false;
        val = true;
        if (val === true) {
            // the following 2 lines were added to make non jan-dec trend chart display to always
            // start from 2 weeks before the opportunity start date props.startDate 3/2/2025


            let trend_chart_start_date = incrementDate(props.startDate, -trend_chart_left_gap_days); // set to 2 weeks before  - set in common 
            props.SetTrendChartStartDate(trend_chart_start_date)
            //------------------------------------------------------------------------------------
            props.SetJanDecDateRange(!props.janDecDateRange);
            props.SetConsolidatedSeasonalData([]);

        }
    };

    const yearsDisplay = () => {
        // Build PE label if a PE cycle is selected
        let peLabel = '';
        if (props.PEselected && props.PEselected !== 'cons') {
            const peNum = props.PEselected[2]; // "0", "1", "2", or "3"
            peLabel = peNum === '0' ? ' PE' : ` PE+${peNum}`;
        }

        // The short title on an upright phone, and on a sideways one while Tara's panel
        // takes part of the width (phoneFitKey, MobileLayoutL).
        const besideTara = rdd.isMobile && !rdd.isTablet && String(props.phoneFitKey || '').startsWith('tara');
        if ((rdd.isMobile && !rdd.isTablet && browserH > browserW) || besideTara) {
            // return props.seasonalYears + peLabel + ' Y Trend Chart ';
            return props.seasonalYears + peLabel + ' Year Trend Chart ';
        } else {
            return props.seasonalYears + peLabel + ' Year Trend Chart for ';
        }
    };

    const handleDRreport = () => {
        if (loggedinUser === '0') {
            props.SetDialogType('free-register');
            props.SetDialogProp({ title: 'Portfolio Manager', contentText: opp_dashboard_dialog_content, button1Text: '', button2Text: 'Close', coverDivColor: 'rgb(222,222,222,0)' });
            props.SetInfoBoxVisible(true);
        }
        else {
            props.SetReportsDashVisible(true);
        }
    };



    // Handle browser width changes
    useEffect(() => {
        // If browser width has changed significantly, scale pixelsPerDay
        if (Math.abs(browserW - lastBrowserWidth.current) > 50) {
            const scaleFactor = browserW / lastBrowserWidth.current;

            if (debug_events) {
                console.log('Browser width changed:', {
                    oldWidth: lastBrowserWidth.current,
                    newWidth: browserW,
                    scaleFactor,
                    oldPixelsPerDay: pixelsPerDayRef.current,
                    oldMaxOpportunityWidth: maxOpportunityWidth.current
                });
            }

            // Scale both pixelsPerDay and maxOpportunityWidth
            pixelsPerDayRef.current = pixelsPerDayRef.current * scaleFactor;
            maxOpportunityWidth.current = maxOpportunityWidth.current * scaleFactor;

            // Save to cookie
            setCookie('sc_ratio_txt',
                browserW + ',' +
                maxOpportunityWidth.current + ',' +
                pixelsPerDayRef.current,
                300);

            if (debug_events) {
                console.log('Updated after browser resize:', {
                    newPixelsPerDay: pixelsPerDayRef.current,
                    newMaxOpportunityWidth: maxOpportunityWidth.current
                });
            }

            // Reset opportunity window
            if (oppDivLTWH[2] > 0) {
                SetOppDivLTWH([0, 0, 0, 0, 0]);
            }

            // Update last browser width
            lastBrowserWidth.current = browserW;
        }
    }, [browserW, oppDivLTWH]);



    // console.log('Line Chart Data:', data);
    // console.log('Line Chart Options:', options);
    // console.log('Chart X range:', { x0, x1 });
    // console.log('^^^^^^^^^^^^^^^^^^^^^^^data[0][0]=',data['datasets'][1]['data'][0][0])
    // console.log('^^^^^^^^^^^^^^^^^^^^^^^data[0][0]=',data['datasets'][1]['data'][0])

    // console.log('**************************************=',props.startDate,props.trendChartStartDate);


    return (
        <div className="seasonal-chart-parent" style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column' }} >

            {/* these divs are for interactive resizing of the opp windows */}
            {/* noselect: a drag that starts a text selection turns the next drag into a native drag-and-drop with no mouseup */}
            <div ref={ref} className={overlayAlwaysOn ? "seasonal-opp seasonal-opp--phone noselect" : "seasonal-opp noselect swiper-no-swiping"} style={oppDivStyle}
                onMouseMove={overlayAlwaysOn ? undefined : onOverlayHover}
                onMouseLeave={overlayAlwaysOn ? undefined : () => { if (!draggingRef.current) SetHoverTag(null); }}
                onMouseDown={overlayAlwaysOn ? undefined : () => SetHoverTag(null)} >
                {hoverTag && !overlayAlwaysOn && <div className="trend-hover-date" style={{ left: hoverTag.x, top: hoverTag.y }} aria-hidden="true">{hoverTag.text}</div>}
                <Tippy disabled={!props.tooltipSW} placement="top-start" content={
                    <div theme="tw">{resizeTooltips.left}</div>
                }>
                    <div
                        ref={refLeft}
                        className="seasonal-opp-left-resizer swiper-no-swiping"
                        style={overlayAlwaysOn ? { width: phoneGripWidth, left: -PHONE_EDGE_REACH, top: '50%', height: phoneGripBand, marginTop: -phoneGripBand / 2 } : { width: resizerWidth }}
                        aria-label="Change the wave start date"
                    >{overlayAlwaysOn && <span className="trend-grip" style={{ left: PHONE_EDGE_REACH - 4 }} aria-hidden="true" />}</div>
                </Tippy>
                <Tippy disabled={!props.tooltipSW} placement="top-end" content={
                    <div theme="tw">{resizeTooltips.right}</div>
                }>
                    <div
                        ref={refRight}
                        className="seasonal-opp-right-resizer swiper-no-swiping"
                        style={overlayAlwaysOn ? { width: phoneGripWidth, right: -PHONE_EDGE_REACH, top: '50%', height: phoneGripBand, marginTop: -phoneGripBand / 2 } : { width: resizerWidth }}
                        aria-label="Change the wave length in days"
                    >{overlayAlwaysOn && <span className="trend-grip" style={{ right: PHONE_EDGE_REACH - 4 }} aria-hidden="true" />}</div>
                </Tippy>
            </div>

            <div className="seasonal-chart-controls noselect" style={linechartControlsStyle}>

                <div style={phonePortraitHeader ? { backgroundColor: 'transparent', flex: 'none', display: 'flex', alignItems: 'center' } : { backgroundColor: 'transparent', width: div1W, display: 'flex', alignItems: 'center' }}>

                    {!rdd.isMobile || (rdd.isMobile && rdd.isTablet && browserH < browserW) ?

                        <Tippy disabled={!props.tooltipSW} placement={'bottom'} content={
                            <div theme="tw" >
                                {props.tooltipSW ? 'Portfolio Manager' : ''}
                            </div>
                        }>
                            <div style={{ backgroundColor: 'transparent', display: 'flex', alignItems: 'center' }}>
                                <BsPencilSquare size={21} style={{ fill: "white", marginLeft: '10px', backgroundColor: 'transparent' }} onClick={handleDRreport} />
                            </div>
                        </Tippy>
                        : null
                    }

                    {(rdd.isMobile && !rdd.isTablet) || (rdd.isTablet && browserH > browserW)

                        ? <div style={{ height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', paddingLeft: '1vw' }} onClick={doubleLeftArrow} >
                            <FaAngleDoubleLeft size={caretSize} style={{ fill: "white", display: doubleArrowDisplay }} onClick={doubleLeftArrow} />
                        </div>
                        : props.seasonalBarChartData.length > 0 ?
                            <Tippy disabled={!props.tooltipSW} placement={'bottom'} content={
                                <div theme="tw" >
                                    {props.tooltipSW ? 'Export Strategy Barchart and the Trend Chart as Jpeg' : ''}
                                </div>
                            }>
                                <div role="button" aria-label="Download Wave Viewer screenshot" tabIndex={0} style={{ height: '100%', width: '10%', display: 'flex', alignItems: 'center', justifyContent: 'left', marginLeft: '10px', cursor: 'pointer' }} onClick={handleExport} >
                                    <BsDownload size={20} style={{ fill: "white" }} aria-hidden="true" />
                                </div>
                            </Tippy>
                            :
                            <div style={{ height: '100%', width: '10%', display: 'flex', alignItems: 'center', justifyContent: 'left', marginLeft: '10px' }} onClick={doubleLeftArrow} >
                            </div>
                    }

                    {props.seasonalBarChartData.length > 0 ?
                        <div style={{ fontSize: globalTextSize, marginLeft: '1.5vw', paddingRight: '1vw', flexShrink: 0 }}>
                            <CheckBox tooltipContent={props.tooltipSW ? 'b,By default, the Trend Chart date range starts 2 months ago from today rounded to the first of the month.  When checkbox is selected, seasonal chart dates range is from Jan 1 to dec 31.' : ''} label="Jan-Dec" cbChanged={jandecChanged} checked={props.janDecDateRange} />
                        </div>
                        :
                        <div style={{ fontSize: globalTextSize }}>
                        </div>
                    }
                    {props.seasonalBarChartData.length > 0 ?
                        <Tippy disabled={!props.tooltipSW} placement={'bottom'} content={
                            <div theme="tw">Zoom the Trend Chart to the pattern window, with this much time shown before and after it.</div>
                        }>
                            <span className="tw-trend-zoom-wrap"><TrendZoomButton value={zoomDays} onChange={days => zoomChanged({ target: { value: days } })} /></span>
                        </Tippy>
                        :
                        null
                    }

                </div>

                {/* Phone portrait (owner 2026-12-09): the left controls keep their size and the
                    title takes the rest; a long title ends in "..." and the symbol always shows. */}
                <div style={phonePortraitHeader ? { backgroundColor: 'transparent', flex: '1 1 0', minWidth: 0, padding: '10px 4px', overflow: 'hidden' } : { backgroundColor: 'transparent', width: div2W, padding: "10px" }}>

                    {props.seasonalBarChartData.length > 0 ?
                        <div style={{ height: '100%', width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', backgroundColor: 'transparent' }}>
                            <Tippy disabled={!props.tooltipSW} placement={'bottom'} content={
                                <div theme="tw" >
                                    {props.tooltipSW ? 'TradeWave Trend Charts show the overall average trend of the financial instrument by normalizing and averaging the financial instrument yearly price charts.  The overall trend of the chart shows the average trend of the instrument during that time of the year. Make sure to look at sharpe-ratio of any date range selected to understand the overall stability of the profits for the date range.' : ''}
                                </div>
                            }>
                                <span style={phonePortraitHeader ? { color: tc.textOnControl, fontSize: infoTextSize, whiteSpace: 'nowrap', display: 'flex', alignItems: 'baseline', minWidth: 0, maxWidth: '100%' } : { color: tc.textOnControl, fontSize: infoTextSize, whiteSpace: 'nowrap' }}>

                                    {/* {yearsDisplay()}&nbsp;  <span style={{ color: UIcolors(loggedinUser)['security_name'], fontSize: infoTextSize, fontWeight: 'bold' }}> {companyName}</span> */}
                                    {/* {yearsDisplay()}&nbsp;  <span style={{ color: UIcolors(loggedinUser)['security_name'], fontSize: infoTextSize, fontWeight: 'bold' }}>{props.symbol}</span> */}
                                    {/* {yearsDisplay()}&nbsp;  {(!rdd.isMobile || (rdd.isMobile && rdd.isTablet && browserH < browserW)) && <span style={{ color: UIcolors(loggedinUser)['security_name'], fontSize: infoTextSize, fontWeight: 'bold' }}>{props.company}</span>} */}
                                    {phonePortraitHeader ? <span style={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis' }}>{yearsDisplay()}</span> : yearsDisplay()}&nbsp;  <span style={{ color: UIcolors(loggedinUser)['security_name'], fontSize: infoTextSize, fontWeight: 'bold', flex: 'none' }}>{(rdd.isMobile && !rdd.isTablet) || (rdd.isTablet && browserH > browserW) ? props.symbol : props.company}</span>
                                    {/* 4/5/2025  */}
                                    {!rdd.isMobile && <span style={{ color: 'red', fontSize: "1vw", paddingLeft: '10px' }}>{props.tradeActive ? "ACTIVE" : ""}</span>}
                                </span>

                            </Tippy>
                        </div>
                        :
                        <div style={{ height: '100%', width: '70%', display: 'flex', alignItems: 'center', justifyContent: 'center', backgroundColor: 'transparent' }}></div>
                    }

                </div>

                {!rdd.isMobile || (rdd.isMobile && rdd.isTablet && browserH < browserW) ?
                    <div style={{ width: div3W, display: 'flex', alignItems: 'center', backgroundColor: 'transparent', justifyContent: 'center' }}>

                        <Tippy placement={'top'} content={
                            <div theme="tw" >
                                {'Trend Chart'}
                            </div>
                        }>

                            <div style={{ marginLeft: '1vw', display: 'flex', alignItems: 'center', width: '20%' }}>
                                <BsFillCircleFill size={12} style={{ fill: "red" }} />
                            </div>
                        </Tippy>

                        <Tippy placement={'top'} content={
                            <div theme="tw" >
                                {'Pattern Stats'}
                            </div>
                        }>

                            <div style={{ marginLeft: '1vw', display: 'flex', alignItems: 'center', width: '20%' }} onClick={() => props.chartTo(1)}>
                                <BsFillCircleFill size={12} style={{ fill: "white" }} />
                            </div>
                        </Tippy>

                        {props.showAIScoreNavigation &&
                            <Tippy placement={'top'} content={
                                <div theme="tw" >
                                    {'AI Scores'}
                                </div>
                            }>
                                <div style={{ marginLeft: '1vw', display: 'flex', alignItems: 'center', width: '20%' }} onClick={() => props.chartTo('ai_scores')}>
                                    <BsFillCircleFill size={12} style={{ fill: "white" }} />
                                </div>
                            </Tippy>
                        }

                        <Tippy placement={'top'} content={
                            <div theme="tw" >
                                {'Price Chart'}
                            </div>
                        }>

                            <div style={{ marginLeft: '1vw', display: 'flex', alignItems: 'center', width: '20%' }} onClick={() => props.chartTo(2)}>
                                <BsFillCircleFill size={12} style={{ fill: "white" }} />
                            </div>
                        </Tippy>

                    </div>
                    :
                    <div style={{ width: phonePortraitHeader ? 'auto' : div3W, flex: phonePortraitHeader ? 'none' : undefined, display: 'flex', alignItems: 'center', backgroundColor: 'transparent', justifyContent: 'right', paddingRight: '2vw' }}>
                        {/* phone-help-hit: the icon stays small, its tap area is 44x44 on phones (PhoneTouch.css) */}
                        <span className="phone-help-hit" role="button" aria-label="What is this page?" style={{ display: questionDisplay === 'none' ? 'none' : 'inline-flex' }} onClick={handleHelpClicked}>
                            <BsQuestionCircle size={questionSize} style={{ fill: "white" }} aria-hidden="true" />
                        </span>
                    </div>
                }

            </div>

            {props.chartData.length > 0 ?
                <div className="seasonal-scstats" style={{ height: scstatHeight, backgroundColor: 'purple' }}>
                    <div className="seasonal-linechart" style={{ height: chartHeight, backgroundColor: UIcolors(loggedinUser, props.UITheme)['background_seasonal_chart'], borderLeft: '1px solid ' + tc.border }}>
                        {/* Zero-height anchor: the linechart must stay unpositioned, or the canvas
                            paints over the absolute .seasonal-opp drag overlay and eats its touches. */}
                        {overlayAlwaysOn && <div className="trend-drag-hint-anchor">{undoSnap
                            ? <button type="button" className="trend-drag-hint trend-drag-undo" onClick={applyUndo}>Undo Change</button>
                            : <div className="trend-drag-hint" aria-hidden="true">&#8596; Drag the handles to change the dates</div>}</div>}
                        <Line ref={chartRef} data={data} options={options} plugins={[watermarkPlugin, overlayPlacementPlugin]} />
                    </div>
                    <SeasonalChartStats height={statsHeight} width={statsWidth} {...props} />
                </div>
                :
                <div className="seasonal-linechart" style={{ height: chartHeight, backgroundColor: UIcolors(loggedinUser, props.UITheme)['background_seasonal_chart'], borderLeft: '1px solid ' + tc.border, userSelect: 'none' }}>
                    <div className='barchart-background'><span style={{ fontSize: svFont, color: tc.watermark }} >{brand['seasonal chart']}</span></div>
                </div>
            }

        </div>
    );

}
export default SeasonalChart;
