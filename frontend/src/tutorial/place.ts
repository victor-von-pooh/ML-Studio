/** 画面の案内の吹き出しと光らせる枠の位置の計算 (Spotlight.tsx) */

/** 光らせる所の矩形 (画面の左上からの位置) */
export interface Box {
  top: number
  left: number
  width: number
  height: number
}

/** 2 つの矩形が同じか (毎フレーム読み直すので, 変わったときだけ描き直すため) */
export function sameBox(a: Box | null, b: Box | null): boolean {
  if (a === null || b === null) return a === b
  return a.top === b.top && a.left === b.left && a.width === b.width && a.height === b.height
}

/** 吹き出しの幅 (px) */
export const BUBBLE_WIDTH = 340
/** 光らせる枠の, 要素のまわりの余白 (px) */
export const RING_GAP = 6
/** 吹き出しと画面の端, 吹き出しと光らせる枠の間 (px) */
const MARGIN = 12

/** value を min から max の間に収める (max が min より小さいときは min) */
function clamp(value: number, min: number, max: number): number {
  return Math.max(Math.min(value, max), min)
}

/**
 * 吹き出しの位置. 置き方は次の順に, 画面に入る最初のものにする.
 * 1. frame (開いているダイアログの枠) があれば, 枠の外の下, 入らなければ枠の外の上 (ダイアログの中で
 *    使う人が次に押すボタンや一覧を隠さないため)
 * 2. 光らせる所の右 (欄のすぐ下にある「確定」などを隠さないため. ダイアログの中では使わない)
 * 3. 光らせる所の下, 入らなければ上
 * 光らせる所が無ければ画面の下の中ほどに置く. 左右は画面の中に収める
 */
export function bubblePlace(
  box: Box | null,
  height: number,
  view: { width: number; height: number },
  frame: Box | null = null,
): { top: number; left: number } {
  const width = Math.min(BUBBLE_WIDTH, view.width - MARGIN * 2)
  const maxLeft = view.width - width - MARGIN
  const maxTop = view.height - height - MARGIN
  if (frame !== null) {
    const left = clamp(frame.left, MARGIN, maxLeft)
    const under = frame.top + frame.height + MARGIN
    if (under <= maxTop) return { top: under, left }
    const over = frame.top - MARGIN - height
    if (over >= MARGIN) return { top: over, left }
  }
  if (box === null)
    return { top: clamp(maxTop - MARGIN * 2, MARGIN, maxTop), left: (view.width - width) / 2 }
  const right = box.left + box.width + RING_GAP + MARGIN
  if (frame === null && right <= maxLeft)
    return { top: clamp(box.top - RING_GAP, MARGIN, maxTop), left: right }
  const below = box.top + box.height + RING_GAP + MARGIN
  const above = box.top - RING_GAP - MARGIN - height
  const top = below <= maxTop || above < MARGIN ? Math.min(below, maxTop) : above
  return { top: Math.max(top, MARGIN), left: clamp(box.left, MARGIN, maxLeft) }
}
