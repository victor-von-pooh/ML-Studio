import tutorialMd from '../../../docs/TUTORIAL.md?raw'

import { CHAPTERS } from './chapters'

/** docs/TUTORIAL.md の章の見出し (`## 1. 課題を分ける`) の題を順に読む */
function docTitles(): string[] {
  return [...tutorialMd.matchAll(/^## (\d+)\. (.+)$/gm)].map((match, index) => {
    expect(Number(match[1])).toBe(index + 1)
    return match[2] ?? ''
  })
}

describe('チュートリアルの章', () => {
  it('章の数と題が docs/TUTORIAL.md と同じ', () => {
    expect(CHAPTERS.map((chapter) => chapter.title)).toEqual(docTitles())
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
        ...(chapter.hints ?? []),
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
