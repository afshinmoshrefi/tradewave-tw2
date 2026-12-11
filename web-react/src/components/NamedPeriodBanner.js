// Named-period header (TW-TASK-0043): name, one-line definition with its source, this
// season's dates and status, and Exit back to the normal viewer. Every date and the
// status come from the /NamedPeriod response (period block); nothing is computed here.
import { BsX } from 'react-icons/bs';
import React from 'react';
import { themeColors } from './Common';
import { namedConditionText, namedPeriodSourceText, namedPeriodStatusText } from './namedPeriod';

const NamedPeriodBanner = ({ namedPeriod, namedPeriodData, UITheme, onExit, today }) => {
    if (!namedPeriod) return null;
    const tc = themeColors(UITheme);
    const period = namedPeriodData && namedPeriodData.period;
    const name = (period && period.name) || 'Named period';
    const status = namedPeriodStatusText(period, today);
    const definition = namedPeriodSourceText(period);
    // Lead-in condition (phase 4): "Only seasons when December was down: 6 of 20".
    const condition = namedConditionText(namedPeriodData && namedPeriodData.condition);
    return (
        <div
            className="tw-named-period-banner"
            role="region"
            data-theme={UITheme === 'light' ? 'light' : 'dark'}
            aria-label={`${name} named period`}
            style={{
                '--np-bg': tc.statValueBg || tc.panelBg,
                '--np-text': tc.text,
                '--np-border': tc.border,
                '--np-button-bg': tc.panelBg,
            }}
        >
            <div className="tw-named-period-banner__body">
                <div className="tw-named-period-banner__head">
                    <strong className="tw-named-period-banner__name">{name}</strong>
                    {status && (
                        <span className={'tw-named-period-banner__status' + (period && period.status === 'active' ? ' is-active' : '')}>
                            {status}
                        </span>
                    )}
                </div>
                {condition && <div className="tw-named-period-banner__condition">{condition}</div>}
                {definition && <div className="tw-named-period-banner__definition" title={definition}>{definition}</div>}
            </div>
            <button type="button" className="tw-named-period-banner__exit" onClick={onExit} aria-label={`Exit ${name}`} title={`Exit ${name}`}>
                <BsX size={20} aria-hidden="true" />
            </button>
        </div>
    );
};

export default NamedPeriodBanner;
