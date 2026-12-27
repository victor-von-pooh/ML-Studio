import { callStudio } from './themes'

// 前のモデルと新しいモデルが作ったものを, 人が見比べて答えを決めるときの値. 並べて見せるのも数えるのも推論の
// 段階がし, 答えを決める画面は, 見比べの様子と数えた結果だけを出す

/** 見比べの様子 (数と文は ML-Studio の API が作り, 画面はそのまま並べる) */
export interface Sides {
  /** `none` はまだ始めていない, `making` は見比べるものを作っている, `stopped` は作れずに止まった */
  state: 'none' | 'making' | 'stopped' | 'answering' | 'counted'
  /** 推論の段階の中の, 見比べる画面のパス (まだ始めていなければ null) */
  path: string | null
  /** 作り終えた組の数 */
  made: number
  /** 答えた組の数 */
  answered: number
  /** 見比べる組の数 */
  total: number
  /** 作れずに止まった理由 (止まっていなければ null) */
  error: string | null
  /** 組を足して, もう一度数えられるか */
  can_add: boolean
  /** 数えた結果から言えること (数え終えるまで空) */
  headline: string
  /** 選んだ組の数 (数え終えるまで空) */
  rows: { name: string; count: number }[]
  /** 選ばれた割合の差の文 (数え終えるまで空) */
  gap: string
  /** 前の見比べを使えない理由 (使えるか, 前の見比べが無ければ空) */
  notice: string
}

/** 見比べを始めるか, 前の続きを開き, 推論の段階の中の見比べる画面のパスを受け取る */
export const startSides = (project: string) =>
  callStudio<{ path: string }>('POST', `/problems/${encodeURIComponent(project)}/side-by-side`)

/** 推論の段階の中の, 2 つのモデルが作ったものを見比べる画面のパスか */
export const isSidesPath = (path: string): boolean => path.startsWith('/side-by-side/')
