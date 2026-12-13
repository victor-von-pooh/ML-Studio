import { expect, type Page } from '@playwright/test'

import { CHAPTERS, chapterHeading, type TutorialChapter } from '../src/tutorial/chapters.ts'

// チュートリアルの欄の手順に「」で書いたボタンと欄の名前を, 実際の画面から探す (docs/DESIGN.md の 12 の節の
// 「チュートリアルの欄」). 各段階のアプリの画面の文が変わると, 欄の手順だけが古い名前のまま残り, 手順どおりに
// 探しても見つからなくなるため. e2e が手順の場面を開くたびに画面の文字を集め, 最後に手順の名前が全て
// 集めた文字の中にあるかを確かめる

/** 手順の 1 つの名前と, それを書いた章 */
export interface StepName {
  /** 「」の中の名前 */
  name: string
  /** 章の題 (番号付き. 失敗の文に出す) */
  chapter: string
}

/** 「」に囲んだ名前を, 文の順に取る */
function quoted(text: string): string[] {
  return [...text.matchAll(/「([^「」]+)」/g)].map((match) => match[1])
}

/**
 * 章の手順の「」に囲んだ名前を返す (同じ章の同じ名前は 1 つにする)
 *
 * @param chapter - 章
 * @param pick - 手順の行 (行の下の並びを含む文) を選ぶ条件. 省くと全ての行
 */
export function stepNames(
  chapter: TutorialChapter,
  pick: (text: string) => boolean = () => true,
): StepName[] {
  const names = new Set<string>()
  for (const step of chapter.steps) {
    const text = typeof step === 'string' ? step : [step.text, ...step.items].join('\n')
    if (!pick(text)) continue
    for (const name of quoted(text)) names.add(name)
  }
  return [...names].map((name) => ({ name, chapter: chapterHeading(chapter) }))
}

/** 番号の章 (付録は null) */
export function chapterOf(number: number | null): TutorialChapter {
  const chapter = CHAPTERS.find((item) => item.number === number)
  if (chapter === undefined) throw new Error(`チュートリアルに ${number} の章がありません`)
  return chapter
}

/**
 * 開いた場面の画面の文字を集めるもの. 見えている文字 (innerText) と, ボタンや欄の名前になる属性
 * (aria-label, placeholder, title) を取る. 選ぶ欄の選択肢は innerText に入る
 */
export class ScreenWords {
  private readonly texts: string[] = []

  /** 今の画面の文字を足す */
  async look(page: Page): Promise<void> {
    const texts = await page.locator('body').evaluate((body) => {
      // e2e の型には DOM が無いので, 使うものだけを形で書く
      const root = body as unknown as {
        innerText: string
        querySelectorAll: (
          selector: string,
        ) => Iterable<{ getAttribute: (name: string) => string | null }>
      }
      const found = [root.innerText]
      for (const element of root.querySelectorAll('[aria-label], [placeholder], [title]')) {
        for (const name of ['aria-label', 'placeholder', 'title']) {
          const value = element.getAttribute(name)
          if (value) found.push(value)
        }
      }
      return found
    })
    this.texts.push(...texts)
  }

  /**
   * 名前が全て集めた文字の中にあるかを確かめる. 見つからない名前は章と一緒にまとめて出す.
   * 取り込み待ちの名前 (waiting) は, 今の submodule の画面にまだ無いことを確かめる. 取り込んで画面に
   * 出たら, 待ちの一覧から外すように落とす (外し忘れて, 本当に消えた名前を見逃さないため).
   * e2e が通らない場面の名前 (unreached) は照らさない
   *
   * @param names - 確かめる名前
   * @param exceptions - 取り込み待ちの名前 (waiting) と, e2e が通らない場面の名前 (unreached). どちらも名前から理由へ
   */
  expectAll(
    names: readonly StepName[],
    exceptions: {
      waiting?: Readonly<Record<string, string>>
      unreached?: Readonly<Record<string, string>>
    } = {},
  ): void {
    const { waiting = {}, unreached = {} } = exceptions
    const all = this.texts.join('\n')
    const missing = names
      .filter(({ name }) => !(name in waiting) && !(name in unreached) && !all.includes(name))
      .map(({ name, chapter }) => `${chapter}: 「${name}」`)
    expect
      .soft(
        missing,
        'チュートリアルの欄の手順の名前が画面にありません. 画面の文に合わせて frontend/src/tutorial/chapters.ts と docs/TUTORIAL.md を直してください',
      )
      .toEqual([])
    const arrived = Object.keys(waiting).filter((name) => all.includes(name))
    expect(arrived, '取り込み待ちの名前が画面に出ました. 待ちの一覧から外してください').toEqual([])
  }
}
