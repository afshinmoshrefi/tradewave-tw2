// Pick the fullest wording that fits. A phone line that must never lose its last figure
// to an ellipsis (the title summary, the trend stats strip) offers several wordings of
// the SAME values, fullest first. This hook measures the element and returns the first
// level (0 = fullest) whose content fits its width. The level only steps up for a given
// key, so it cannot oscillate; a new key (new text or a new screen width) starts again.

import { useEffect, useLayoutEffect, useState } from 'react'

export const useFitLevel = (ref, key, maxLevel) => {
    const [fit, setFit] = useState({ key: '', level: 0 })
    // The web font is wider than its fallback: measure again once it has loaded.
    const [fontsReady, setFontsReady] = useState(false)
    useEffect(() => {
        let alive = true
        const fonts = typeof document !== 'undefined' ? document.fonts : null
        if (fonts && fonts.ready && typeof fonts.ready.then === 'function') {
            fonts.ready.then(() => { if (alive) setFontsReady(true) })
        }
        return () => { alive = false }
    }, [])

    const level = fit.key === key ? Math.min(fit.level, maxLevel) : 0
    useLayoutEffect(() => {
        const el = ref.current
        if (!el || level >= maxLevel) return
        if (el.scrollWidth > el.clientWidth + 0.5) setFit({ key, level: level + 1 })
    }, [ref, key, level, maxLevel, fontsReady])
    return level
}

export default useFitLevel
