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

/**
 * 吹き出しの位置. 光らせる所の下に置き, 下に入らなければ上に置く. 光らせる所が無ければ画面の下の中ほどに置く.
 * 左右は画面の中に収める
 */
export function bubblePlace(
  box: Box | null,
  height: number,
  view: { width: number; height: number },
): { top: number; left: number } {
  const width = Math.min(BUBBLE_WIDTH, view.width - MARGIN * 2)
  if (box === null)
    return { top: view.height - height - MARGIN * 3, left: (view.width - width) / 2 }
  const below = box.top + box.height + RING_GAP + MARGIN
  const above = box.top - RING_GAP - MARGIN - height
  const top =
    below + height <= view.height - MARGIN || above < MARGIN
      ? Math.min(below, view.height - height - MARGIN)
      : above
  const left = Math.min(Math.max(box.left, MARGIN), view.width - width - MARGIN)
  return { top: Math.max(top, MARGIN), left }
}
