import tutorialMd from '../../../docs/TUTORIAL.md?raw'

import { CHAPTERS, chapterHeading, chapterPosition, reachedPanelStep } from './chapters'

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
        ...chapter.steps.map((step) => step.text),
      ]
      for (const text of texts.filter(Boolean)) expect(text).toMatch(/。$/)
      const all = [
        ...texts,
        ...chapter.steps.flatMap((step) => step.items ?? []),
        ...chapter.steps.map((step) => step.heading),
      ]
      // 数の並び (0.5) は残し, 日本語の文の間の「, 」「. 」だけを見る
      for (const text of all) expect(text).not.toMatch(/[^ -~], |[^ -~]\. /)
    }
  })

  it('手順の見出しは 16 字までの短い言い方で, 「。」で閉じず, 章の中で重ならない', () => {
    for (const chapter of CHAPTERS) {
      const headings = chapter.steps.map((step) => step.heading)
      for (const heading of headings) {
        expect(heading.length, heading).toBeGreaterThan(0)
        expect(heading.length, heading).toBeLessThanOrEqual(16)
        expect(heading).not.toMatch(/[。、]$/)
      }
      expect(new Set(headings).size).toBe(headings.length)
    }
  })

  it('案内が戻って前の行を指しても, それまでに指した一番後ろの行までを済みにする', () => {
    const steps = [{ panelStep: null }, { panelStep: 0 }, { panelStep: 3 }, { panelStep: 1 }]
    expect(reachedPanelStep(steps, 0)).toBeNull()
    expect(reachedPanelStep(steps, 1)).toBe(0)
    expect(reachedPanelStep(steps, 2)).toBe(3)
    expect(reachedPanelStep(steps, 3)).toBe(3)
  })
})
