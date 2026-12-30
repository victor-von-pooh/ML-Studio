import { useEffect, useState } from 'react'

/** 名前の表 (キーから名前) */
export type NameTable = Readonly<Record<string, string>>

/**
 * 画面が出す名前の表 (`GET /api/studio/names`). 名前は値を決めている
 * リポジトリが持ち, 画面は判定の名前を自分で持たない
 */
export interface ScreenNames {
  /** 学習の評価の段階 (good, unclear, bad, unknown) のバッジの名前 */
  level_badges: NameTable
  /**
   * この結果の判定の色 (good, unclear, bad, unknown) ごとのラベル (「この結果: 良い」など). 判定のキー
   * (verdict) で引く前の形の表 `verdicts` は, スマホ用の API の v1 のために残したもので, 画面は使わない
   */
  level_verdicts: NameTable
  /** この結果の判定の理由の文の頭の言葉 (キーは色. 「差がはっきりしない」など. 灰は頭を持たない) */
  level_verdict_heads: NameTable
  /** テーマの問い方 (使ってよいか, どれにするか, どうなっているか) */
  question_kinds?: NameTable
  /** 評価の測り方 (固定のデータ, 人の目など) */
  measure_methods?: NameTable
  /** 測る項目の良い向き (大きいほど良い, 小さいほど良い) */
  betters?: NameTable
  /** 「使ってよいか」の答え (使ってよい, 条件付き, 使えない) */
  answer_verdicts?: NameTable
  /** 根拠の種類 (実験, 推論の結果) */
  evidence_kinds?: NameTable
  /** 数の表の数がどこから来たか (手で入れた数, 層ごとに測った数) */
  number_origins?: NameTable
  /**
   * 数の表のある答えの限界に, 必ず残す文. キーは当てはまるとき (origin は手で入れた表だけ, mixed は測った表も一緒に
   * あるとき, range は幅の無い行, count は件数の無い行)
   */
  number_limits?: NameTable
  /** 次の問いに引き継ぐモデル (新しいモデル, 前のモデル) */
  model_picks?: NameTable
  /** 測る項目 (mae は MAE など). 使う人が書いた項目は, 表に無い */
  metrics?: NameTable
  /** 行を足すときに選べる, 表の読み方の設定 (sep は区切り文字など) */
  data_options?: NameTable
}

/** テーマの画面だけが使う表 (形が違っても, ほかの画面の名前は出せるように, 無いものとして進む) */
const THEME_TABLES = [
  'question_kinds',
  'measure_methods',
  'betters',
  'answer_verdicts',
  'evidence_kinds',
  'number_origins',
  'number_limits',
  'model_picks',
  'metrics',
  'data_options',
] as const

/** 名前の表のエンドポイント */
const NAMES_URL = '/api/studio/names'

/** 名前の表を読む Promise (まだ読んでいないときと読めなかったときは null). 起動の間に 1 回だけ読む */
let cached: Promise<ScreenNames | null> | null = null

/** 読み終えた名前の表 (まだ読めていなければ null). 2 回目からの描画で初めからこの表を使う */
let loaded: ScreenNames | null = null

/** 名前の表を待つ時間の上限 (ミリ秒). 応答が返らないままページを開けなくならないようにする */
const NAMES_TIMEOUT_MS = 10_000

function isTable(value: unknown): value is NameTable {
  return (
    typeof value === 'object' &&
    value !== null &&
    Object.values(value).every((item) => typeof item === 'string')
  )
}

async function requestNames(): Promise<ScreenNames | null> {
  try {
    const response = await fetch(NAMES_URL, { signal: AbortSignal.timeout(NAMES_TIMEOUT_MS) })
    if (!response.ok) return null
    const body: unknown = await response.json()
    if (typeof body !== 'object' || body === null) return null
    const { level_badges, level_verdicts, level_verdict_heads } = body as Record<string, unknown>
    if (!isTable(level_badges) || !isTable(level_verdicts) || !isTable(level_verdict_heads)) {
      return null
    }
    const themeTables = Object.fromEntries(
      THEME_TABLES.flatMap((key) => {
        const table = (body as Record<string, unknown>)[key]
        return isTable(table) ? [[key, table]] : []
      }),
    )
    return { level_badges, level_verdicts, level_verdict_heads, ...themeTables }
  } catch {
    return null
  }
}

/**
 * 名前の表を読む. 読めなかったときは null で, 次に呼んだときに読み直す
 *
 * @returns 名前の表 (読めなければ null)
 */
export function loadScreenNames(): Promise<ScreenNames | null> {
  if (cached === null) {
    cached = requestNames().then((names) => {
      if (names === null) cached = null
      else loaded = names
      return names
    })
  }
  return cached
}

/** テストの間で, 読んだ表を捨てる */
export function resetScreenNames(): void {
  cached = null
  loaded = null
}

/**
 * 名前の表を返すフック. 読み終わるまでと読めなかったときは null
 *
 * @returns 名前の表 (読めなければ null)
 */
export function useScreenNames(): ScreenNames | null {
  const [names, setNames] = useState<ScreenNames | null>(loaded)
  useEffect(() => {
    let alive = true
    void loadScreenNames().then((value) => {
      if (alive) setNames(value)
    })
    return () => {
      alive = false
    }
  }, [])
  return names
}

/**
 * 表から名前を引く. 表が無いか, 表に無いキーはキーのまま返す
 *
 * @param table - 名前の表 (読めていなければ undefined)
 * @param key - キー
 * @returns 名前
 */
export function nameOf(table: NameTable | undefined, key: string): string {
  return table !== undefined && Object.hasOwn(table, key) ? table[key]! : key
}
