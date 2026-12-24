import { COMPACT_HEIGHT, bubblePlace, expandedTop, sameBox, type Box } from './place'

/** 2 つの矩形が重なるか */
function overlaps(a: Box, b: Box): boolean {
  return (
    a.left < b.left + b.width &&
    b.left < a.left + a.width &&
    a.top < b.top + b.height &&
    b.top < a.top + a.height
  )
}

describe('画面の案内の吹き出しの位置', () => {
  const view = { width: 1600, height: 900 }
  const height = 150

  it('右に入るなら光らせる所の右に置き, 下の欄やボタンを隠さない', () => {
    const box = { top: 300, left: 500, width: 300, height: 40 }
    const place = bubblePlace(box, height, view)
    expect(place.left).toBeGreaterThan(box.left + box.width)
    // 欄のすぐ下 (「確定」の行) に重ならない
    const below = { top: box.top + box.height, left: box.left, width: box.width, height: 40 }
    expect(overlaps({ ...place, width: 340, height }, below)).toBe(false)
  })

  it('右に入らなければ下に置き, 下に入らなければ上に置く', () => {
    const below = bubblePlace({ top: 100, left: 1300, width: 250, height: 30 }, height, view)
    expect(below.top).toBeGreaterThan(130)
    const above = bubblePlace({ top: 800, left: 1300, width: 250, height: 30 }, height, view)
    expect(above.top + height).toBeLessThan(800)
  })

  it('上にも下にも入らない縦に長い所 (チュートリアルの欄) は, 光らせる所の左に置いて重ねない', () => {
    const panel = { top: 60, left: 1240, width: 360, height: 840 }
    const place = bubblePlace(panel, height, view)
    expect(overlaps({ ...place, width: 340, height }, panel)).toBe(false)
    expect(place.left + 340).toBeLessThanOrEqual(panel.left)
  })

  it('チュートリアルの欄の中を光らせるときは, 下に入っても欄の左に置き, 欄の見出しの並びを隠さない', () => {
    const panel = { top: 60, left: 1240, width: 360, height: 840 }
    // 欄の頭の近くのリンク (2 章で気象庁のページを開くリンクなど). 下には見出しの並びがある
    const link = { top: 150, left: 1256, width: 300, height: 20 }
    const headings = { top: 180, left: 1256, width: 300, height: 200 }
    const place = bubblePlace(link, height, view, null, false, panel)
    expect(place.left + 340).toBeLessThanOrEqual(panel.left)
    expect(overlaps({ ...place, width: 340, height }, headings)).toBe(false)
    expect(place.top).toBe(link.top - 6)
    // 欄の下の端のボタン (「次の章」) も, 上でなく欄の左に置く
    const next = { top: 860, left: 1256, width: 80, height: 28 }
    const low = bubblePlace(next, height, view, null, false, panel)
    expect(low.left + 340).toBeLessThanOrEqual(panel.left)
    expect(low.top + height).toBeLessThanOrEqual(view.height)
    // 欄の左に入らない狭い画面では, いつもの決まり (下) で置く
    const narrow = { width: 600, height: 900 }
    const wide = { top: 60, left: 240, width: 360, height: 840 }
    const fallback = bubblePlace({ ...link, left: 256 }, height, narrow, null, false, wide)
    expect(fallback.top).toBeGreaterThan(link.top + link.height)
  })

  it('光らせる所が無ければ下の中ほどに置き, centered なら画面の真ん中に置く', () => {
    const bottom = bubblePlace(null, height, view)
    expect(bottom.left).toBe((view.width - 340) / 2)
    expect(bottom.top + height).toBeGreaterThan(view.height - 60)
    const center = bubblePlace(null, height, view, null, true)
    expect(center.left).toBe((view.width - 340) / 2)
    expect(center.top + height / 2).toBe(view.height / 2)
  })

  it('ダイアログが開いていれば枠の外の下に置き, 入らなければ枠の外の上に置く', () => {
    const field = { top: 410, left: 430, width: 680, height: 30 }
    const frame = { top: 265, left: 416, width: 768, height: 372 }
    const under = bubblePlace(field, height, view, frame)
    expect(under.top).toBeGreaterThanOrEqual(frame.top + frame.height)
    expect(overlaps({ ...under, width: 340, height }, frame)).toBe(false)
    const tall = { top: 200, left: 416, width: 768, height: 600 }
    const over = bubblePlace(field, height, view, tall)
    expect(over.top + height).toBeLessThanOrEqual(tall.top)
    expect(under.compact).toBe(false)
    expect(over.compact).toBe(false)
  })

  it('ダイアログの枠の外に入らなければ, 畳んだ 1 行を枠の外に置く', () => {
    // 狭い画面: ダイアログが画面の高さのほとんどを占め, 上下に 1 行分だけ空く
    const narrow = { width: 420, height: 800 }
    const frame = { top: 90, left: 16, width: 388, height: 620 }
    const field = { top: 200, left: 30, width: 300, height: 30 }
    const place = bubblePlace(field, height, narrow, frame)
    expect(place).toMatchObject({ compact: true, edge: 'bottom' })
    expect(place.top).toBeGreaterThanOrEqual(frame.top + frame.height)
    expect(place.top + COMPACT_HEIGHT).toBeLessThanOrEqual(narrow.height)
    // 下に入らなければ枠の外の上
    const low = { top: 160, left: 16, width: 388, height: 620 }
    const over = bubblePlace(field, height, narrow, low)
    expect(over).toMatchObject({ compact: true, edge: 'top' })
    expect(over.top + COMPACT_HEIGHT).toBeLessThanOrEqual(low.top)
    // 1 行も入らなければ, 光らせる所から遠い側の端に置く
    const full = { top: 4, left: 0, width: 420, height: 792 }
    expect(bubblePlace(field, height, narrow, full)).toMatchObject({
      compact: true,
      edge: 'bottom',
    })
    const deep = { ...field, top: 700 }
    expect(bubblePlace(deep, height, narrow, full)).toMatchObject({
      compact: true,
      edge: 'top',
      top: 12,
    })
  })

  it('畳んだ吹き出しを開くと, 寄せた側の端から広げて画面に収める', () => {
    const narrow = { width: 420, height: 800 }
    const bottom = { top: 722, left: 16, compact: true, edge: 'bottom' } as const
    const top = expandedTop(bottom, 200, narrow)
    expect(top + 200).toBe(bottom.top + COMPACT_HEIGHT)
    const upper = { top: 12, left: 16, compact: true, edge: 'top' } as const
    expect(expandedTop(upper, 200, narrow)).toBe(12)
  })

  it('左右は画面の中に収め, 光らせる所が無ければ下の中ほどに置く', () => {
    const right = bubblePlace({ top: 100, left: 1550, width: 40, height: 30 }, height, view)
    expect(right.left + 340).toBeLessThanOrEqual(view.width)
    const none = bubblePlace(null, height, view)
    expect(none.left).toBe((view.width - 340) / 2)
    expect(none.top + height).toBeLessThan(view.height)
  })

  it('同じ矩形かを比べる', () => {
    const box = { top: 1, left: 2, width: 3, height: 4 }
    expect(sameBox(box, { ...box })).toBe(true)
    expect(sameBox(box, { ...box, top: 2 })).toBe(false)
    expect(sameBox(null, null)).toBe(true)
    expect(sameBox(box, null)).toBe(false)
  })
})
