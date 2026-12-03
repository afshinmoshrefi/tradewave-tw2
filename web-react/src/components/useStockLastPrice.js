// Fetches the symbol's last traded price and publishes it through props.SetLastPrice
// (App state used by Tara's screen context and the trend-score tooltips).
// Moved out of VisualTableDesc so the desktop stats view keeps feeding lastPrice
// after the General box was removed from it.

import { useEffect, useState } from 'react'
import { appserverURL, getSelectedIDFromSecuritiesList2, getTodayDate } from './Common'

const useStockLastPrice = (props, token) => {
    const [lastPriceDisplay, SetLastPriceDisplay] = useState('Not Traded')

    useEffect(() => {
        const id = getSelectedIDFromSecuritiesList2(
            props.securityTypeList,
            props.selectedSecurity
        )
        const symbol = String(props.symbol || '').toUpperCase()
        if (
            !token
            || !symbol
            || id === undefined
            || id === null
            || String(id) === '-1'
        ) {
            props.SetLastPrice(['', 0])
            if (props.SetLastPriceIdentity) props.SetLastPriceIdentity('')
            SetLastPriceDisplay('Not Traded')
            return
        }
        const requestIdentity = `${String(id)}|${symbol}`
        const controller = new AbortController()
        const asURL = appserverURL()
        const url = `${asURL}/StockLastPrice/${id}/${symbol}?token=${token}`

        props.SetLastPrice(['', 0])
        if (props.SetLastPriceIdentity) props.SetLastPriceIdentity('')
        SetLastPriceDisplay('Not Traded')

        fetch(url, { signal: controller.signal })
            .then((res) => {
                if (!res.ok) throw new Error(`HTTP ${res.status}`)
                return res.json()
            })
            .then((g) => {
                const price = g?.StockLastPrice
                if (!Array.isArray(price) || price.length < 2) {
                    throw new Error('malformed StockLastPrice response')
                }
                props.SetLastPrice(price)
                if (props.SetLastPriceIdentity) {
                    props.SetLastPriceIdentity(requestIdentity)
                }
                if (price[0] !== 0) {
                    let td = new Date(getTodayDate() + 'T00:00:00')
                    let sd = new Date(price[0] + 'T00:00:00')
                    let days_since_last_price = Math.floor((td - sd) / 86400000)

                    if (days_since_last_price < 7) SetLastPriceDisplay(price[1])
                    else SetLastPriceDisplay('Not Traded')
                }
            })
            .catch(err => {
                if (err?.name === 'AbortError') return
                console.log('error retrieving stockLastPrice', err)
            })

        return () => controller.abort()
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [props.symbol, props.selectedSecurity, props.securityTypeList, token]);

    return lastPriceDisplay
}

export default useStockLastPrice
