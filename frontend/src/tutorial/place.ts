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

/** 畳んだ吹き出し (1 行) の高さ (px) */
export const COMPACT_HEIGHT = 44

/** 吹き出しの位置. compact は畳んで 1 行にするか, edge は畳んだときに寄せる側 */
export interface BubblePlace {
  top: number
  left: number
  compact: boolean
  edge: 'top' | 'bottom'
}

/**
 * 吹き出しの位置. 置き方は次の順に, 画面に入る最初のものにする.
 * 1. frame (開いているダイアログの枠) があれば, 枠の外の下, 入らなければ枠の外の上 (ダイアログの中で
 *    使う人が次に押すボタンや一覧を隠さないため). どちらにも入らなければ, 畳んで 1 行にし, 枠の外の下か
 *    上に置く. 1 行も入らなければ, 光らせる所から遠い側の画面の端に置く (狭い画面でダイアログが画面の
 *    ほとんどを占めても, 吹き出しがダイアログの中のボタンや一覧を覆わないようにするため)
 * 2. 光らせる所の右 (欄のすぐ下にある「確定」などを隠さないため. ダイアログの中では使わない)
 * 3. 光らせる所の下, 入らなければ上
 * 4. 上にも下にも入らなければ (欄のように縦に長い所), 光らせる所の左. 左にも入らなければ, 下の端に
 *    寄せて重ねる
 * panel (光らせる所を含むチュートリアルの欄の枠) があれば, 2 から 4 より先に, 欄の左に置く (欄の中の物を光らせる
 * 間に, 欄に並ぶ手順の見出しと, 今の行の印を隠さないため). 欄の左に入らなければ, 2 から 4 で置く.
 * 光らせる所が無ければ画面の下の中ほどに置く. centered のときは画面の真ん中に置く (読むだけの章で,
 * 吹き出しが読む物のため). 左右は画面の中に収める
 */
export function bubblePlace(
  box: Box | null,
  height: number,
  view: { width: number; height: number },
  frame: Box | null = null,
  centered = false,
  panel: Box | null = null,
): BubblePlace {
  const width = Math.min(BUBBLE_WIDTH, view.width - MARGIN * 2)
  const maxLeft = view.width - width - MARGIN
  const maxTop = view.height - height - MARGIN
  const open = { compact: false, edge: 'bottom' } as const
  if (frame !== null) {
    const left = clamp(frame.left, MARGIN, maxLeft)
    const under = frame.top + frame.height + MARGIN
    if (under <= maxTop) return { top: under, left, ...open }
    const over = frame.top - MARGIN - height
    if (over >= MARGIN) return { top: over, left, ...open }
    if (under + COMPACT_HEIGHT + MARGIN <= view.height)
      return { top: under, left, compact: true, edge: 'bottom' }
    const overCompact = frame.top - MARGIN - COMPACT_HEIGHT
    if (overCompact >= MARGIN) return { top: overCompact, left, compact: true, edge: 'top' }
    // 光らせる所が画面の上の半分にあれば下の端, 下の半分にあれば上の端に置く
    const low = box !== null && box.top + box.height / 2 > view.height / 2
    return low
      ? { top: MARGIN, left, compact: true, edge: 'top' }
      : { top: view.height - COMPACT_HEIGHT - MARGIN, left, compact: true, edge: 'bottom' }
  }
  if (box === null)
    return {
      top: clamp(centered ? (view.height - height) / 2 : maxTop - MARGIN * 2, MARGIN, maxTop),
      left: (view.width - width) / 2,
      ...open,
    }
  if (panel !== null) {
    const outside = panel.left - MARGIN - width
    if (outside >= MARGIN)
      return { top: clamp(box.top - RING_GAP, MARGIN, maxTop), left: outside, ...open }
  }
  const right = box.left + box.width + RING_GAP + MARGIN
  if (right <= maxLeft)
    return { top: clamp(box.top - RING_GAP, MARGIN, maxTop), left: right, ...open }
  const below = box.top + box.height + RING_GAP + MARGIN
  const above = box.top - RING_GAP - MARGIN - height
  const leftSide = box.left - RING_GAP - MARGIN - width
  if (below > maxTop && above < MARGIN && leftSide >= MARGIN)
    return { top: clamp(box.top - RING_GAP, MARGIN, maxTop), left: leftSide, ...open }
  const top = below <= maxTop || above < MARGIN ? Math.min(below, maxTop) : above
  return { top: Math.max(top, MARGIN), left: clamp(box.left, MARGIN, maxLeft), ...open }
}

/**
 * 畳んだ吹き出しを開いたときの上の位置 (畳んだ吹き出しを寄せた側の端から, 開いた高さ height の分だけ
 * 広げる)
 */
export function expandedTop(
  place: BubblePlace,
  height: number,
  view: { width: number; height: number },
): number {
  if (place.edge === 'top')
    return Math.min(place.top, Math.max(view.height - height - MARGIN, MARGIN))
  return clamp(place.top + COMPACT_HEIGHT - height, MARGIN, view.height - height - MARGIN)
}
