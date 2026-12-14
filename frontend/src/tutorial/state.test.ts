import { act, renderHook } from '@testing-library/react'

import { TUTORIAL_KEY, clampChapter, isTutorialDocUrl, readTutorial, useTutorial } from './state'

describe('チュートリアルの欄の状態', () => {
  beforeEach(() => localStorage.clear())

  it('残した値を読み, 形の合わない値は閉じた最初の章にする', () => {
    expect(readTutorial()).toEqual({ open: false, chapter: 1 })
    localStorage.setItem('studio-tutorial', JSON.stringify({ open: true, chapter: 3 }))
    expect(readTutorial()).toEqual({ open: true, chapter: 3 })
    localStorage.setItem('studio-tutorial', JSON.stringify({ open: 'yes', chapter: '3' }))
    expect(readTutorial()).toEqual({ open: false, chapter: 1 })
    localStorage.setItem('studio-tutorial', 'null')
    expect(readTutorial()).toEqual({ open: false, chapter: 1 })
  })

  it('章の位置を 1 から章の数 (9) に収める', () => {
    expect(clampChapter(0)).toBe(1)
    expect(clampChapter(10)).toBe(9)
    expect(clampChapter(2.5)).toBe(1)
    expect(clampChapter(4)).toBe(4)
  })

  it('GitHub の ML-Studio の docs/TUTORIAL.md へのリンクだけを見分ける', () => {
    expect(
      isTutorialDocUrl('https://github.com/victor-von-pooh/ML-Studio/blob/main/docs/TUTORIAL.md'),
    ).toBe(true)
    expect(
      isTutorialDocUrl('https://github.com/victor-von-pooh/ML-Pathfinder/blob/main/docs/GUIDE.md'),
    ).toBe(false)
    expect(isTutorialDocUrl('https://example.com/ML-Studio/blob/main/docs/TUTORIAL.md')).toBe(false)
    expect(isTutorialDocUrl('not a url')).toBe(false)
  })
  it('別のタブで章を替えると, この欄も同じ章と開閉になる', () => {
    const tabA = renderHook(() => useTutorial())
    const tabB = renderHook(() => useTutorial())
    act(() => tabA.result.current.show(2))
    // storage のイベントは書いたタブには届かず, 他のタブにだけ届く. jsdom は送らないので, ブラウザの代わりに送る
    const deliver = () =>
      act(() => {
        window.dispatchEvent(
          new StorageEvent('storage', {
            key: TUTORIAL_KEY,
            newValue: localStorage.getItem(TUTORIAL_KEY),
          }),
        )
      })
    deliver()
    expect(tabB.result.current).toMatchObject({ open: true, chapter: 2 })

    act(() => tabA.result.current.goChapter(5))
    expect(tabB.result.current.chapter).toBe(2)
    deliver()
    expect(tabB.result.current).toMatchObject({ open: true, chapter: 5 })

    act(() => tabA.result.current.hide())
    deliver()
    expect(tabB.result.current).toMatchObject({ open: false, chapter: 5 })
  })

  it('別の鍵の storage のイベントでは読み直さない', () => {
    const tab = renderHook(() => useTutorial())
    localStorage.setItem(TUTORIAL_KEY, JSON.stringify({ open: true, chapter: 3 }))
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: 'studio-project', newValue: 'p1' }))
    })
    expect(tab.result.current).toMatchObject({ open: false, chapter: 1 })
  })
})
