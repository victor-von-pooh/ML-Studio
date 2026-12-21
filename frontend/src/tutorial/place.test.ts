import { bubblePlace, sameBox, type Box } from './place'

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

  it('ダイアログが開いていれば枠の外の下に置き, 入らなければ枠の外の上に置く', () => {
    const field = { top: 410, left: 430, width: 680, height: 30 }
    const frame = { top: 265, left: 416, width: 768, height: 372 }
    const under = bubblePlace(field, height, view, frame)
    expect(under.top).toBeGreaterThanOrEqual(frame.top + frame.height)
    expect(overlaps({ ...under, width: 340, height }, frame)).toBe(false)
    const tall = { top: 200, left: 416, width: 768, height: 600 }
    const over = bubblePlace(field, height, view, tall)
    expect(over.top + height).toBeLessThanOrEqual(tall.top)
    // 枠の上下どちらにも入らなければ, 光らせる所の下に戻す (右には置かない)
    const full = { top: 20, left: 16, width: 1568, height: 860 }
    const inside = bubblePlace(field, height, view, full)
    expect(inside.top).toBeGreaterThan(field.top + field.height)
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
