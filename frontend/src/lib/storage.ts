/** 選んだ問題を残す localStorage の鍵 */
export const PROJECT_KEY = 'studio-project'

/** ライトモードかダークモードかを残す localStorage の鍵 (5 つのアプリと同じ) */
export const THEME_KEY = 'theme'

/** localStorage から読む (読めない環境では null) */
export function readStorage(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

/** localStorage に書く (null は消す. 書けない環境では何もしない) */
export function writeStorage(key: string, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(key)
    else localStorage.setItem(key, value)
  } catch {
    // 残せなくても画面の中の状態は替える
  }
}

/**
 * 段に分けた問題で選んだ段と問題の組を残す sessionStorage の鍵 (開き直しても同じ段で開くため.
 * タブごとに持ち, 別のタブで替えた段で開き直さないよう localStorage にしない)
 */
export const PART_KEY = 'studio-part'

/** 選んだ段と, その段を選んだ問題 */
export interface ChosenPart {
  project: string
  part: string
}

/** sessionStorage から選んだ段を読む (読めない環境と形の合わない値では null) */
export function readChosenPart(): ChosenPart | null {
  try {
    const raw = sessionStorage.getItem(PART_KEY)
    if (raw === null) return null
    const value: unknown = JSON.parse(raw)
    if (typeof value !== 'object' || value === null) return null
    const { project, part } = value as Record<string, unknown>
    return typeof project === 'string' && typeof part === 'string' ? { project, part } : null
  } catch {
    return null
  }
}

/** sessionStorage に選んだ段を書く (書けない環境では何もしない) */
export function writeChosenPart(value: ChosenPart): void {
  try {
    sessionStorage.setItem(PART_KEY, JSON.stringify(value))
  } catch {
    // 残せなくても画面の中の状態は替える
  }
}
