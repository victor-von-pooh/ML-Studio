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
  /** 2 つのモデルの出力が同じだった件を外したことの文 (外していないか, 数え終えるまで空) */
  alike: string
  /** 数えた結果から言えること (数え終えるまで空) */
  headline: string
  /** 選んだ組の数 (数え終えるまで空) */
  rows: { name: string; count: number }[]
  /** 選ばれた割合の差の文 (数え終えるまで空) */
  gap: string
  /** 前の見比べを使えない理由 (使えるか, 前の見比べが無ければ空) */
  notice: string
}

/**
 * 見比べを始める (前に始めていれば, その続きのパスが返る)
 *
 * @param project - 問題の識別子
 * @param chosen - 並べたモデルから選んだものの, 推論の結果の識別子 (選んでいなければ一番新しいモデル)
 */
export const startSides = (project: string, chosen: string | undefined) => {
  const query = chosen === undefined ? '' : `?chosen=${encodeURIComponent(chosen)}`
  return callStudio<{ path: string }>(
    'POST',
    `/problems/${encodeURIComponent(project)}/side-by-side${query}`,
  )
}

/** 文を作るモデルを前のモデルと比べる方法 (`numbers` は正解との近さの数字, `eye` は人の見比べ) */
export type Way = 'numbers' | 'eye'

/** 比べる方法の選択肢 */
export interface Ways {
  now: Way
  /** 数字で比べる方法を選べるか (数字で測る評価がテーマにあるか) */
  numbers: boolean
}

/** 前のモデルと比べる方法を選び, 問いに残す (`revision` は見ていたテーマのバージョン) */
export const chooseWay = (project: string, way: Way, revision: string) =>
  callStudio<{ way: Way }>('POST', `/problems/${encodeURIComponent(project)}/comparison-way`, {
    way,
    revision,
  })

/** 推論の段階の中の, 2 つのモデルが作ったものを見比べる画面のパスか */
export const isSidesPath = (path: string): boolean => path.startsWith('/side-by-side/')
