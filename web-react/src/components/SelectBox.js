// first 2 characters of tooltip content define the position.  
// l, is left tooltip while b, is bottom tooltip

import React, { useContext } from 'react'
import { UserContext } from './UserContext'
import { themeColors } from './Common'
import Tippy from '@tippyjs/react'
// import 'tippy.js/dist/tippy.css'

const SelectBox = ({ optionList, value, name, suffix, sbChanged, tooltipContent, widthOverride, ariaLabel, fitContainer = false, compactLabel, suppressNativeTitle = false }) => {

    const { rdd, globalTextSize, browserH, browserW, UITheme, onSecuritiesMenuOpen } = useContext(UserContext)
    const tc = themeColors(UITheme)

    var textAligncustom = 'left';
    if (name === 'minMFEfilters' || name === 'oppBySymbol') textAligncustom = 'center';
    var selectHeight = '2.4vh';
    var selectWidth = '4vw';

    var selectBackgroundColor = tc.selectBg;
    var selectFontSize = globalTextSize;
    var suffix2 = suffix; // added to make changes for tablet portrait 8/31/2022

    if (name === 'portfolios') selectWidth = '6vw'; // desktop for portfolios
    if (name === 'wl_resource_group' || name === 'watchlists') selectWidth = '8vw'; // desktop for watchlist settings


    if (rdd.isMobile && !rdd.isTablet && window.innerHeight > window.innerWidth) { // smartphone portrait
        selectHeight = '3.7vh';
        selectWidth = '18vw';
        switch (name) {
            case 'filter':
                selectWidth = '35vw';
                break;
            case 'years':
                selectWidth = '20vw';
                break;
            case 'partialYears':
                selectWidth = '24vw';
                break;
            case 'securityTypeListP':
                selectWidth = '13em';
                break;
            case 'securityTypeList':
                selectWidth = '40vw';
                break;
            case 'months':
                selectWidth = '15vw';
                break;
            case 'selectedDays': // this is in populate portfolio
                selectWidth = '14vw';
                break;
            case 'waveend':
                selectWidth = '24vw';
                selectHeight = '2vh';
                break;
            case 'earlyexcercise':
                selectWidth = '24vw';
                selectHeight = '2vh';
                break;
            case 'day':
                selectWidth = '12vw';
                break;
            case 'portfolios':
                selectWidth = '25vw';
                selectHeight = '4vh';
                break;
            case 'wl_resource_group':
            case 'watchlists':
                selectWidth = '36vw';
                break;
            case 'numTopOpportunitiesForEmail':
                selectWidth = '46vw';
                selectHeight = '3.3vh';
                break;
            case 'longOrShort':
                selectWidth = '10em';
                break;
            case 'monthsP':
            case 'dayP':
            case 'yearsP':
            case 'partialYearsP':
                selectWidth = '9em';
                break;
            case 'minMFEfilters':
            case 'minMFEpct':
                selectWidth = '3.5em';
                break;
            default:
                break;
        }
    }
    else if (rdd.isMobile && !rdd.isTablet && window.innerHeight < window.innerWidth) { //smartphone landscape
        selectHeight = '7.2vh';
        selectWidth = '18vw';
        switch (name) {
            case 'filter':
                selectWidth = '50vw';
                break;
            case 'months':
                selectWidth = '14vw';
                break;
            case 'years':
                selectWidth = '12vw';
                break;
            case 'monthsAndQtrs':
                selectWidth = '16vw';
                break;
            case 'daysout':
                selectWidth = '14vw';
                break;
            case 'day':
                selectWidth = '10vw';
                break;
            case 'securityTypeList':
                selectWidth = '28vw';
                break;
            case 'portfolios':
                selectWidth = '22vw';
                selectHeight = '5.4vh';
                break;
            case 'wl_resource_group':
            case 'watchlists':
                selectWidth = '36vw';
                break;
            case 'numTopOpportunitiesForEmail':
                selectWidth = '100%';
                selectHeight = '5.4vh';
                break;

            default:
                break;
        }
    }
    else if (rdd.isMobile && rdd.isTablet && window.innerHeight > window.innerWidth) { // tablet portrait
        selectWidth = '14vw';
        selectFontSize = '1.7vw';
        switch (name) {
            case 'filter':
                selectWidth = '50vw';
                break;
            case 'years':
                selectWidth = '8vw';
                suffix2 = 'yrs'
                break;
            case 'partialYears':
                selectWidth = '18vw';
                break;
            case 'securityTypeList':
                selectWidth = '30vw';
                break;
            case 'day':
                selectWidth = '7vw';
                break;
            case 'daysout':
                selectWidth = '10vw';
                suffix2 = 'days';
                break;
            case 'months':
                selectWidth = '15vw';
                break;
            case 'monthsAndQtrs':
                selectWidth = '15vw';
                break;
            case 'portfolios':
                selectWidth = '26vw';
                break;
            case 'wl_resource_group':
            case 'watchlists':
                selectWidth = '28vw';
                break;
            case 'minMFEfilters':
            case 'minMFEpct':
                selectWidth = '4.5em';
                break;
            case 'selectedDays': // this is in populate portfolio
                selectWidth = '6vw';
                break;
            case 'numTopOpportunitiesForEmail':
                selectWidth = '34vw';
                selectHeight = '2.5vh';
                break;
            default:
                break;
        }
    }
    else if (rdd.isMobile && rdd.isTablet && window.innerHeight < window.innerWidth) { //tablet landscape

        selectWidth = '10vw';
        switch (name) {
            case 'filter':
                selectWidth = '18vw';
                break;
            case 'years':
                selectWidth = '6vw';
                break;
            case 'partialYears':
                selectWidth = '9vw';
                break;
            case 'securityTypeList':
                selectWidth = '16vw';
                break;
            case 'day':
                selectWidth = '4vw';
                break;
            case 'daysout':
                selectWidth = '7vw';
                break;
            case 'months':
                selectWidth = '5vw';
                break;
            case 'monthsAndQtrs':
                selectWidth = '9vw';
                break;
            case 'portfolios':
                selectWidth = '14vw';
                break;
            case 'wl_resource_group':
            case 'watchlists':
                selectWidth = '20vw';
                break;
            case 'minMFEfilters':
            case 'minMFEpct':
                selectWidth = '4.5em';
                break;
            case 'selectedDays': // this is in populate portfolio
                selectWidth = '6vw';
                break;
            case 'numTopOpportunitiesForEmail':
                console.log('browserH=', browserH)
                if (browserW > 1024) {   //ipad pro
                    selectWidth = '19vw';
                }
                else { // regular ipad
                    selectWidth = '100%';
                }
                selectHeight = '2.5vh';
                break;

            default:
                break;
        }


    }
    else if (!rdd.isMobile) {                                       // desktop
        selectHeight = '2.7vh';
        switch (name) {

            case 'filter':
                selectWidth = '8vw';
                break;
            case 'monthsAndQtrs':
                selectWidth = '6.5vw';
                break;
            case 'securityTypeList':
                selectWidth = '8vw';
                break;
            case 'waveend':
                // selectWidth = '24vw';
                selectHeight = '2.1vh';
                break;
            case 'earlyexcercise':
                // selectWidth = '24vw';
                selectHeight = '2.1vh';
                break;
            case 'securityTypeListP':
                selectWidth = '11em';
                selectFontSize = '0.6vw';
                break;
            case 'daysout':
                selectWidth = '4.5vw';
                break;
            case 'years':
                selectWidth = '4vw';
                break;
            case 'PEselection':
                selectWidth = '4.5vw';
                break;
            case 'oppBySymbol':
                // Sized for the closed "Best Waves" placeholder - the toolbar row is
                // width-critical; the OPEN dropdown popup still expands to fit the
                // full option labels (Chrome/Firefox/Edge behavior).
                selectWidth = '5.2vw';
                break;
            case 'day':
                selectWidth = '4vw';
                break;
            case 'months':
                selectWidth = '5vw';
                break;
            case 'selectedDays':
                selectWidth = '2.4vw';
                break;
            case 'minMFEfilters':
            case 'minMFEpct':
                selectWidth = '3.4vw';
                selectFontSize = '0.6vw';
                break;
            case 'numTopOpportunitiesForEmail':
                selectWidth = '12vw';
                selectHeight = '2.4vh';
                break;
            case 'longOrShort':
                selectWidth = '12em';
                break;
            case 'monthsP':
            case 'dayP':
            case 'yearsP':
            case 'partialYearsP':
            case 'tradeTypes':
                selectWidth = '9em';
                break;
            // case 'wl_resource_group':
            //     selectWidth = '4vw';
            //     break;
            default:
                break;
        }
    }



    // Phones (not tablets): 16px text, because iOS Safari zooms the whole page when a
    // field under 16px takes focus, and a tap-sized box for the controls on the main
    // screen. Their old vw widths were tuned for ~12px text and no longer fit a label,
    // so they size to their content (or fill their cell); styles/PhoneTouch.css draws
    // the compact arrow. Dialog selects keep the box they had and only gain the text
    // size; the few sized in em are pinned to the same width they had at the old size.
    const isPhone = !!(rdd.isMobile && !rdd.isTablet)
    const phonePortrait = isPhone && window.innerHeight > window.innerWidth
    let phoneMainControl = false
    if (isPhone) {
        selectFontSize = '16px'
        const mainScreenWidth = {
            months: 'auto', day: 'auto', years: 'auto', partialYears: 'auto', analyticsYear: 'auto',
            daysout: 'auto', PEselection: 'auto',
            analysisActions: '6.4em', monthsAndQtrs: '8.6em',
            ...(phonePortrait ? { securityTypeList: '100%', filter: '100%' } : {}),
        }[name]
        if (mainScreenWidth) {
            phoneMainControl = true
            selectWidth = mainScreenWidth
            selectHeight = '36px'
        } else if (phonePortrait) {
            const pinned = {
                securityTypeListP: '42.9vw', longOrShort: '33vw',
                monthsP: '29.7vw', dayP: '29.7vw', yearsP: '29.7vw', partialYearsP: '29.7vw',
                minMFEfilters: 'max(11.6vw, 52px)', minMFEpct: 'max(11.6vw, 52px)',
            }[name]
            if (pinned) selectWidth = pinned
        }
    }

    // Caller-supplied width wins over the per-name sizing above (e.g. the Best Waves
    // select widens to fit its "-- Best Waves --" placeholder only when the panel is wide).
    if (widthOverride) selectWidth = widthOverride;

    // console.log('name=', name)


    var ttc = '';
    var ttp = 'right';
    if (tooltipContent !== undefined) {
        ttc = tooltipContent.slice(2);
        switch (tooltipContent.substring(0, 1)) {
            case 'r': ttp = 'right'; break;
            case 'l': ttp = 'left'; break;
            case 't': ttp = 'top'; break;
            case 'b': ttp = 'bottom'; break;
            default: break;
        }
    }

    // console.log('sb value=',value)

    const selectedOption = optionList.find(option => String(option.value) === String(value))
    const fullSelectedLabel = selectedOption ? `${selectedOption.label}${suffix2 || ''}`.trim() : String(value)
    const compact = compactLabel !== undefined

    return (
        <div className={[compact ? 'tw-select-compact' : '', phoneMainControl ? 'tw-phone-select' : ''].filter(Boolean).join(' ') || undefined} style={fitContainer ? { width: '100%', minWidth: 0, display: 'flex', justifyContent: 'center' } : undefined}>

            <Tippy placement={ttp} disabled={!ttc} content={
                <div theme="tw" >
                    {ttc}
                </div>
            }>
                <select onPointerDown={name === 'securityTypeList' ? onSecuritiesMenuOpen : undefined}
                    onClick={name === 'securityTypeList' ? onSecuritiesMenuOpen : undefined}
                    onKeyDown={event => { if (name === 'securityTypeList' && ['Enter', ' ', 'ArrowDown', 'ArrowUp'].includes(event.key)) onSecuritiesMenuOpen?.(event) }} title={compact && !suppressNativeTitle ? fullSelectedLabel : undefined} aria-label={ariaLabel} onChange={sbChanged} id={name} value={value} style={{ fontSize: selectFontSize, backgroundColor: selectBackgroundColor, color: tc.selectText, border: '1px solid ' + tc.selectBorder, height: selectHeight, width: selectWidth, maxWidth: fitContainer ? '100%' : undefined, minWidth: fitContainer ? 0 : undefined, textAlign: textAligncustom, colorScheme: UITheme === 'dark' ? 'dark' : 'light' }}>
                    {optionList.map((x) => (
                        // x.locked = an over-tier (e.g. above the years cap) option: grayed for the
                        // upgrade nudge but NOT disabled, so selecting it still fires onChange and the
                        // handler can open the upgrade dialog (a disabled <option> can't be clicked).
                        <option key={x.id} value={x.value} hidden={x.hidden === true} disabled={x.type === 'SEP'} style={{ fontSize: globalTextSize, ...((x.type === 'SEP' || x.locked) ? { fontStyle: 'italic', color: '#999' } : compact ? { color: tc.selectText, backgroundColor: tc.selectBg } : {}) }}> {x.label}{suffix2} </option>
                    ))}

                </select>
            </Tippy>
            {compact && <span className="tw-select-compact-label" aria-hidden="true" style={{ color: tc.selectText }}>{compactLabel === true ? (selectedOption?.label ?? value) : compactLabel}</span>}

        </div>
    )
}



export default SelectBox
