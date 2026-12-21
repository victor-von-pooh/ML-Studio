import { bubblePlace, sameBox } from './place'

describe('画面の案内の吹き出しの位置', () => {
  const view = { width: 1600, height: 900 }

  it('光らせる所の下に置き, 下に入らなければ上に置く', () => {
    const below = bubblePlace({ top: 100, left: 200, width: 100, height: 30 }, 150, view)
    expect(below.top).toBeGreaterThan(130)
    expect(below.left).toBe(200)
    const above = bubblePlace({ top: 800, left: 200, width: 100, height: 30 }, 150, view)
    expect(above.top + 150).toBeLessThan(800)
  })

  it('左右は画面の中に収め, 光らせる所が無ければ下の中ほどに置く', () => {
    const right = bubblePlace({ top: 100, left: 1550, width: 40, height: 30 }, 150, view)
    expect(right.left + 340).toBeLessThanOrEqual(view.width)
    const none = bubblePlace(null, 150, view)
    expect(none.left).toBe((view.width - 340) / 2)
    expect(none.top + 150).toBeLessThan(view.height)
  })

  it('同じ矩形かを比べる', () => {
    const box = { top: 1, left: 2, width: 3, height: 4 }
    expect(sameBox(box, { ...box })).toBe(true)
    expect(sameBox(box, { ...box, top: 2 })).toBe(false)
    expect(sameBox(null, null)).toBe(true)
    expect(sameBox(box, null)).toBe(false)
  })
})
