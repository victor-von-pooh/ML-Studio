/**
 * 画面の案内の動きの記録 (e2e で本当の速さの動きを測るときだけ使う). e2e が起動のときに window に配列を置く
 * と (`window.__mlStudioGuideTrace = []`), 案内が文を出した時刻, カーソルを動かした時刻, 押した時刻などを
 * 足していく. 置いていなければ何もしない (使う人の画面では記録しない)
 */

/** 記録の配列を置く window の名前 */
export const GUIDE_TRACE = '__mlStudioGuideTrace'

/** 記録の 1 件 (t は performance.now() の ms) */
export interface TraceEntry {
  t: number
  kind: string
  [key: string]: unknown
}

/** 記録の配列を置いていれば, kind と detail を時刻付きで足す */
export function trace(kind: string, detail: Record<string, unknown> = {}): void {
  const log = (window as unknown as Record<string, unknown>)[GUIDE_TRACE]
  if (Array.isArray(log)) log.push({ t: performance.now(), kind, ...detail })
}
