/**
 * 5 つの段階の画面で共通に使う部品が呼ぶ, 部品でない関数 (ML-Studio の docs/DESIGN.md の R12).
 *
 * ML-Studio の parts/common-utils.ts が正で, 各アプリは frontend/src/components/common-utils.ts
 * にそのまま写す (1 字でも違うと ML-Studio の CI が差を検出する). 部品と分けるのは, 部品の
 * ファイルが部品だけを書き出すようにするため (React の差し替えの決まり)
 */

/** エラーの検証の配列で, 欄の名前でない置き場所の目印 (loc の先頭だけに来る) */
const LOCATIONS = new Set(['body', 'query', 'path', 'header', 'cookie'])

/** 入力の検証のエラー (422) の 1 件を「欄: 理由」の行にする */
function validationLine(item: unknown): string {
  const record = (item && typeof item === 'object' ? item : {}) as {
    loc?: unknown
    msg?: unknown
  }
  const loc = Array.isArray(record.loc) ? record.loc : []
  // 先頭の置き場所の目印だけを除き, 欄の名前 (path という名前の欄も) は残す
  const parts = loc.length > 0 && LOCATIONS.has(String(loc[0])) ? loc.slice(1) : loc
  const field = parts.join('.')
  const message = typeof record.msg === 'string' ? record.msg : ''
  return field ? `${field}: ${message}` : message
}

/**
 * API のエラーの応答の本文から画面の文を作る. detail が文ならそのまま (FastAPI の
 * 既定の 404 の Not Found はエンドポイントが無いと言い換える), 画面の文 (message) を持つ
 * 形ならその文, 入力の検証のエラー (422 の配列) なら 1 件ずつ「欄: 理由」を 1 行に
 * して改行でつなぐ. 他は状態の番号と文
 *
 * @param status - 応答の状態の番号
 * @param statusText - 応答の状態の文
 * @param body - 応答の本文を JSON として読んだもの (読めなければ undefined)
 */
export function errorText(status: number, statusText: string, body: unknown): string {
  const fallback = `${status} ${statusText}`.trim()
  if (!body || typeof body !== 'object' || !('detail' in body)) return fallback
  const detail = (body as { detail: unknown }).detail
  if (typeof detail === 'string') {
    // 段階の API は見つからない物を日本語の文で返すので, 英語の既定の文はエンドポイントのエラー
    if (status === 404 && detail === 'Not Found')
      return 'API のエンドポイントが見つかりません (404)'
    return detail
  }
  if (Array.isArray(detail)) {
    const lines = detail.map(validationLine).filter((line) => line !== '')
    return lines.length > 0 ? lines.join('\n') : fallback
  }
  if (detail && typeof detail === 'object' && 'message' in detail) {
    const message = (detail as { message: unknown }).message
    if (typeof message === 'string') return message
  }
  return JSON.stringify(detail)
}

/**
 * 欄の aria-describedby の値を作る. 渡した id のうち空 (空白だけを含む) でない
 * ものを空白でつなぎ,
 * 1 つも無ければ undefined を返す (説明と欄の下のエラーと ErrorBox を, 出ている
 * ものだけ結ぶため)
 *
 * @param ids - 結ぶ要素の id (出ていない要素は undefined, null, false, 空の文)
 */
export function describedBy(...ids: (string | false | null | undefined)[]): string | undefined {
  const value = ids
    .filter((id): id is string => typeof id === 'string' && id.trim() !== '')
    .map((id) => id.trim())
    .join(' ')
  return value === '' ? undefined : value
}

/** タブの中身の要素に付ける属性 (選んだタブと結び付ける) */
export function tabPanelProps(idBase: string, value: string) {
  return {
    id: `${idBase}-panel`,
    role: 'tabpanel',
    'aria-labelledby': `${idBase}-tab-${value}`,
  } as const
}

/**
 * 長いパスを末尾の keep 個の区切りだけにする. 省いたときは頭に「…/」を付ける.
 * 区切りは「/」と「\」のどちらでもよく, 出す区切りは元のパスの区切りのまま
 *
 * @param path - 元のパス
 * @param keep - 残す区切りの数 (既定は 3)
 */
export function shortPath(path: string, keep = 3): string {
  const separator = path.includes('\\') && !path.includes('/') ? '\\' : '/'
  const parts = path.split(/[\\/]/).filter((part) => part !== '')
  if (parts.length <= keep) return path
  return `…${separator}${parts.slice(-keep).join(separator)}`
}

/** 2 桁にそろえる (時刻の月, 日, 時, 分) */
function pad2(value: number): string {
  return String(value).padStart(2, '0')
}

/**
 * 時刻を画面の 1 つの形「2026-12-12 01:19」(手元の時刻, 分まで) にする. 値が無いか
 * 読めないときは「-」
 *
 * @param value - ISO 8601 の文か Date (無ければ null か undefined)
 */
export function formatDateTime(value: string | Date | null | undefined): string {
  if (value === null || value === undefined || value === '') return '-'
  const date = value instanceof Date ? value : new Date(value)
  if (Number.isNaN(date.getTime())) return '-'
  const day = `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`
  return `${day} ${pad2(date.getHours())}:${pad2(date.getMinutes())}`
}
