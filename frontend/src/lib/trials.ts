import type { MeasureBody } from './answer'
import { callStudio } from './themes'

// 方策を環境で動かして答えるときの値. 2 つ目からの問いでは, 前の方策と新しい方策を同じ環境で動かして比べる.
// 動かすのも数えるのも学習・評価の段階がし, 答えを決める画面は, 動かしている様子と数えた結果だけを出す

/** どちらの環境で比べるか (前の問いから引き継いだ環境か, この問題で方策を学習した環境) */
export type TrialPlace = 'previous' | 'own'

/** 方策を動かした様子 (数と文は ML-Studio の API が作り, 画面はそのまま並べる) */
export interface Trials {
  /**
   * `none` は動かせない, `unread` は様子を読めなかった, `choose` はどの環境で比べるかを選んでもらう前,
   * `confirm` は環境を確かめてもらう前, `waiting` はほかの方策が動き終わるのを待っている, `interrupted` は人が止めていないのに途中で終わった
   */
  state:
    | 'none'
    | 'unread'
    | 'choose'
    | 'confirm'
    | 'waiting'
    | 'running'
    | 'done'
    | 'failed'
    | 'stopped'
    | 'interrupted'
  /** 1 つの方策を動かす回数 (決まっていなければ null) */
  episodes: number | null
  /** 動かす環境のコピーが残っているか (偽なら, 今の環境をコピーしてから動かす) */
  copied: boolean
  /** 動かす環境の呼び方 (「問い「...」の方策を学習した環境」のように, 「で動かす」と続く形) */
  environment: string
  /** 新しい方策を学習した環境と, 前の問いから引き継いだ環境の中身が違うか */
  differs: boolean
  /** どちらの環境で比べるかの, 前に選んだ答え (選んでいなければ null) */
  chosen: TrialPlace | null
  /** 前の問いから引き継いだ環境が実機につながらないことを, 前に確かめてあるか */
  confirmed: boolean
  /** 使ってよい線と比べるので, 行動をでたらめに選ぶだけの方策も動かすか */
  simple: boolean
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

/** 方策を動かすときに送る内容 */
export interface TrialRequest extends Pick<MeasureBody, 'kind' | 'line' | 'margin'> {
  simulator: boolean
  more: boolean
  environment: TrialPlace | null
}

const pathOf = (project: string) => `/problems/${encodeURIComponent(project)}/trials`

/**
 * 方策を動かし始める (止まっていれば続きから動かす)
 *
 * @param project - 問題の識別子
 * @param sent - 環境が実機につながらないことを確かめたか, 決まらなかったので回数を増やすか, 選んだ環境 (選ぶ
 *   所を出していなければ null) と, 書きかけの問い方, 線, 気にしない差の範囲
 */
export const startTrials = (project: string, sent: TrialRequest) =>
  callStudio<{ started: boolean }>('POST', pathOf(project), sent)

/** 動いている方策を止める (終わった回は残り, 続きから動かせる) */
export const stopTrials = (project: string) =>
  callStudio<{ stopped: boolean }>('POST', `${pathOf(project)}/stop`)
