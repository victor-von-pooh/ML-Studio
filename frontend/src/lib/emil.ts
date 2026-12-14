import { useSyncExternalStore } from 'react'

// マスコットのエミル (docs/DESIGN.md 14 の節) の動かし方. 動きを減らす設定と, ボタンを光らせる動き

/** 動きを減らす設定 */
const REDUCED_QUERY = '(prefers-reduced-motion: reduce)'

/** 今, 動きを減らす設定か (matchMedia の無い環境では減らさない) */
function isReduced(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia(REDUCED_QUERY).matches
}

/** 動きを減らす設定か (設定を替えるとすぐ合わせる) */
export function useReducedMotion(): boolean {
  return useSyncExternalStore((onChange) => {
    if (typeof window.matchMedia !== 'function') return () => {}
    const query = window.matchMedia(REDUCED_QUERY)
    query.addEventListener('change', onChange)
    return () => query.removeEventListener('change', onChange)
  }, isReduced)
}

/** 光らせない形 (光る形と同じ並びにして, 間を滑らかにつなぐ) */
const DARK = '0 0 0 0 rgba(245, 158, 11, 0), 0 0 0 0 rgba(245, 158, 11, 0)'
/** オレンジ (#f59e0b) で軽く光らせた形 */
const GLOW = '0 0 0 3px rgba(245, 158, 11, 0.7), 0 0 14px 4px rgba(245, 158, 11, 0.45)'

/** 光り方の長さ (ミリ秒). 3 回目は 4.2 秒で光りきり, その後 0.4 秒で消える */
export const GLOW_MS = 4600

/**
 * ボタンを光らせる動き. 鼻先が伸びきる 0.76 秒, 2.44 秒, 4.2 秒で 1 回ずつ光りきる
 * (`emil-point.svg` の keyTimes の 0.18, 0.58, 1 に 4.2 秒を掛けた時刻)
 */
export const GLOW_FRAMES: Keyframe[] = [
  [0, DARK],
  [380, DARK],
  [760, GLOW],
  [1160, DARK],
  [2060, DARK],
  [2440, GLOW],
  [2840, DARK],
  [3820, DARK],
  [4200, GLOW],
  [GLOW_MS, DARK],
].map(([at, boxShadow]) => ({ offset: Number(at) / GLOW_MS, boxShadow }))
