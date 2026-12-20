import { useEffect, useState } from 'react'

/** 名前の表 (キーから名前) */
export type NameTable = Readonly<Record<string, string>>

/**
 * 画面が出す名前の表 (`GET /api/studio/names`). 持ち主は docs/DESIGN.md 5 の節の「名前の置き場所」で,
 * 画面は判定の名前を自分で持たない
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
}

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
    return { level_badges, level_verdicts, level_verdict_heads }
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
