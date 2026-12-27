import { callStudio } from './themes'

// 前の方策と新しい方策を, 同じ環境で動かして比べるときの値. 動かすのも数えるのも学習・評価の段階がし, 答えを
// 決める画面は, 動かしている様子と数えた結果だけを出す

/** 方策を動かした様子 (数と文は ML-Studio の API が作り, 画面はそのまま並べる) */
export interface Trials {
  /**
   * `none` は比べられない, `unread` は様子を読めなかった, `confirm` は環境を確かめてもらう前, `waiting` は
   * ほかの方策が動き終わるのを待っている, `interrupted` は人が止めていないのに途中で終わった
   */
  state:
    | 'none'
    | 'unread'
    | 'confirm'
    | 'waiting'
    | 'running'
    | 'done'
    | 'failed'
    | 'stopped'
    | 'interrupted'
  /** 1 つの方策を動かす回数 (決まっていなければ null) */
  episodes: number | null
  /** 前の方策を学習したときの環境が残っているか (偽なら, 今の環境をコピーしてから動かす) */
  copied: boolean
  /** 方策ごとの, 動かし終えた回数 */
  progress: { name: string; done: number }[]
  /** 動かせなかった理由 (無ければ null) */
  error: string | null
  /** どちらが良いか分からなかったときに, 1 度だけ増やせる回数 (増やせなければ null) */
  more: number | null
  /** 動かした結果から言えること (動かし終えるまで空) */
  headline: string
  /** 表の見出し (動かし終えるまで空) */
  count: string
  value: string
  rows: { name: string; count: string; value: string }[]
  /** 表の下に出す文 */
  notes: string[]
}

/** 動き終わるのを待っているか (画面を開いている間は, 様子を読み直す) */
export const isMoving = (trials: Trials | null | undefined): boolean =>
  trials?.state === 'waiting' || trials?.state === 'running'

const pathOf = (project: string) => `/problems/${encodeURIComponent(project)}/trials`

/**
 * 方策を動かして比べ始める (止まっていれば続きから動かす)
 *
 * @param project - 問題の識別子
 * @param more - どちらが良いか分からなかったので, 回数を増やすか
 * @param margin - 書きかけの気にしない差の範囲. 後から足したか広げたかを見分けるために残る
 */
export const startTrials = (project: string, more: boolean, margin: number | null) =>
  callStudio<{ started: boolean }>('POST', pathOf(project), { simulator: true, more, margin })

/** 動いている方策を止める (終わった回は残り, 続きから動かせる) */
export const stopTrials = (project: string) =>
  callStudio<{ stopped: boolean }>('POST', `${pathOf(project)}/stop`)
