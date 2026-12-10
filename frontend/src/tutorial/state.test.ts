import { clampChapter, isTutorialDocUrl, readTutorial } from './state'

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
})
