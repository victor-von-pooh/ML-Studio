import tutorialMd from '../../../docs/TUTORIAL.md?raw'

import { CHAPTERS, chapterHeading, chapterPosition } from './chapters'

/** docs/TUTORIAL.md の章の見出し (`## 0. はじめに` と `## 付録 …`) を順に読む */
function docHeadings(): string[] {
  return [...tutorialMd.matchAll(/^## (\d+\. .+|付録 .+)$/gm)].map((match) => match[1] ?? '')
}

describe('チュートリアルの章', () => {
  it('章の数, 番号, 題が docs/TUTORIAL.md と同じ', () => {
    expect(CHAPTERS.map(chapterHeading)).toEqual(docHeadings())
    // 番号は 0 から順に振り, 付録は最後に置く
    const numbers = CHAPTERS.map((chapter) => chapter.number)
    expect(numbers).toEqual([...numbers.filter((n) => n !== null).map((_, i) => i), null])
  })

  it('位置は章の番号と最後の章の番号で出し, 付録は「付録」とだけ出す', () => {
    expect(CHAPTERS.map((chapter) => chapterPosition(chapter, CHAPTERS))).toEqual([
      '0 / 7',
      '1 / 7',
      '2 / 7',
      '3 / 7',
      '4 / 7',
      '5 / 7',
      '6 / 7',
      '7 / 7',
      '付録',
    ])
  })

  it('どの章にも章でやることと手順がある', () => {
    for (const chapter of CHAPTERS) {
      expect(chapter.summary).not.toBe('')
      expect(chapter.steps.length).toBeGreaterThan(0)
    }
  })

  it('画面の文は「。」で閉じ, 文書の句読点 (, と .) を混ぜない', () => {
    for (const chapter of CHAPTERS) {
      const texts = [
        chapter.summary,
        ...(chapter.own ?? []),
        ...(chapter.example ?? []),
        ...chapter.steps.map((step) => (typeof step === 'string' ? step : step.text)),
      ]
      for (const text of texts.filter(Boolean)) expect(text).toMatch(/。$/)
      const all = [
        ...texts,
        ...chapter.steps.flatMap((step) => (typeof step === 'string' ? [] : step.items)),
      ]
      // 数の並び (0.5) は残し, 日本語の文の間の「, 」「. 」だけを見る
      for (const text of all) expect(text).not.toMatch(/[^ -~], |[^ -~]\. /)
    }
  })
})
