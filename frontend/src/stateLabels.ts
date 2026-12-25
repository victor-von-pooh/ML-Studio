// 段階の状態の名前. e2e (node) からも読めるよう, 名前の JSON の他は読まないファイルに分ける

import names from './stage-names.json' with { type: 'json' }

/** 段階の状態 (docs/DESIGN.md の「進捗と次にすること」) */
export type ProgressState = 'skip' | 'blocked' | 'running' | 'stale' | 'partial' | 'done' | 'none'

/** 段階の状態の名前 (目印と段階の名前に出す語). 正は parts/stage-names.json */
export const STATE_LABELS: Record<ProgressState, string> = names.states

/** 古い段階より後ろに済みの段階があるときに, 段階の並びと問題のページの進み具合の下に添える文 */
export const AFTER_STALE_NOTE = '前の段階を作り直すと、この後の段階も古くなることがあります。'

/** 古い段階より後ろの済みの段階で, 読み上げるときに状態の文字の後へ足す語 */
export const AFTER_STALE_LABEL = '古いかもしれない'
