import { expect, type Locator, type Page } from '@playwright/test'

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

/**
 * 章の手順で, 開いた画面 (ダイアログ) の中で押すと書いた名前を返す. 「「<画面の名前>」の画面が開くので、…。」と
 * 「開いた「<画面の名前>」の画面で…。」の「…」の中の「」に囲んだ名前を取る. 名前が画面のどこかにあるかを見る
 * ScreenWords の照らしでは, 開いた画面の外にある同じ名前 (段の行の「書き出す」など) でも通ってしまうので,
 * 開いた画面の中だけで照らすために使う
 *
 * @param chapter - 章
 * @param screen - 開いた画面の名前 (ダイアログの題)
 */
export function namesInScreen(chapter: TutorialChapter, screen: string): StepName[] {
  const opened = new RegExp(`「${screen}」の画面(?:が開くので|で)([^。]*)`, 'g')
  const names = new Set<string>()
  for (const step of chapter.steps) {
    const text = typeof step === 'string' ? step : [step.text, ...step.items].join('\n')
    for (const match of text.matchAll(opened)) for (const name of quoted(match[1])) names.add(name)
  }
  return [...names].map((name) => ({ name, chapter: chapterHeading(chapter) }))
}

/**
 * 段に分けた問題の場面の手順の名前 (チュートリアルの 4 章の 2 段目へ移る所と, 5 章と 6 章の段をつないだ場面).
 * 段が 1 つの問題を通す journey.spec.ts はこの場面を通らないので, 段に分けた問題を通す journey-chain.spec.ts が
 * 照らす
 */
export const PARTED_NAMES: readonly string[] = [
  'この問題から始める',
  '段をつないで推論する',
  '最終の答え',
  'この名前にする',
  'この問題の結果',
  '選んだ結果を比べる',
  '何が違うか',
]

/** 番号の章 (付録は null) */
export function chapterOf(number: number | null): TutorialChapter {
  const chapter = CHAPTERS.find((item) => item.number === number)
  if (chapter === undefined) throw new Error(`チュートリアルに ${number} の章がありません`)
  return chapter
}

/** 名前を集める要素 (ボタン, リンク, 欄の名前, 選択肢, 見出し, 表の見出し, タブ) */
const NAMED = 'button, a, label, legend, option, summary, h1, h2, h3, h4, h5, h6, th, [role="tab"]'

/** 「。」で終わる名前 (画面の文) を探す要素 */
const SENTENCES = 'p, [role="status"], [role="alert"]'

/** 名前になる属性 */
const ATTRIBUTES = ['aria-label', 'placeholder', 'title']

/** 空白をそろえる (続く空白と改行を 1 つの空白にし, 前後を落とす) */
function normalize(text: string): string {
  return text.replace(/\s+/g, ' ').trim()
}

/** 「。」で終わる名前 (画面の文. 文の一部として出るので, 文に含まれるかで照らす) か */
function isSentence(name: string): boolean {
  return name.endsWith('。')
}

/** 問いの題 (後ろに「必須」「答えた」などが付いて出るので, 名前で始まるかで照らす) か */
function isQuestion(name: string): boolean {
  return /(です|ます)か$/.test(name)
}

/**
 * 開いた場面の画面から, ボタンや欄の名前を要素ごとに集めるもの. 集めるのはボタン, リンク, 欄の名前, 選択肢,
 * 見出し, 表の見出し, タブの文と, aria-label, placeholder, title. 「。」で終わる名前のために, 段落と
 * 状態の文も別に集める. チュートリアルの欄 (#tutorial-panel) と画面の案内の吹き出し ([data-tutorial-guide]) の
 * 中は集めない (欄と吹き出しの文から名前が見つかってしまうため)
 */
export class ScreenWords {
  private readonly names = new Set<string>()
  private readonly sentences: string[] = []

  /**
   * 今の画面の名前を足す
   *
   * @param page - 画面
   * @param scope - 集める範囲 (開いたダイアログなど). 省くと画面の全体
   */
  async look(page: Page, scope?: Locator): Promise<void> {
    const found = await (scope ?? page.locator('body')).evaluate(
      (body, { named, sentences, attributes }) => {
        // e2e の型には DOM が無いので, 使うものだけを形で書く
        interface Element {
          textContent: string | null
          innerText?: string
          getAttribute: (name: string) => string | null
          closest: (selector: string) => unknown
        }
        const root = body as unknown as {
          querySelectorAll: (selector: string) => Iterable<Element>
        }
        const outside = (element: Element) =>
          element.closest('#tutorial-panel, [data-tutorial-guide]') === null
        const text = (element: Element) => element.innerText ?? element.textContent ?? ''
        const names: string[] = []
        for (const element of root.querySelectorAll(named)) {
          if (!outside(element)) continue
          const all = text(element)
          names.push(all)
          // 名前と説明を 2 行に出すボタン (問題の設定の型のカードなど) は, 1 行目も名前にする
          const first = all.trim().split('\n')[0] ?? ''
          if (first !== all.trim()) names.push(first)
        }
        for (const element of root.querySelectorAll(
          attributes.map((name) => `[${name}]`).join(', '),
        )) {
          if (!outside(element)) continue
          for (const name of attributes) names.push(element.getAttribute(name) ?? '')
        }
        const lines: string[] = []
        for (const element of root.querySelectorAll(sentences))
          if (outside(element)) lines.push(text(element))
        return { names, lines }
      },
      { named: NAMED, sentences: SENTENCES, attributes: ATTRIBUTES },
    )
    for (const name of found.names) {
      const normalized = normalize(name)
      if (normalized !== '') this.names.add(normalized)
    }
    this.sentences.push(...found.lines.map(normalize))
  }

  /**
   * 名前が集めた中にあるか. 完全一致か, 画面の名前が名前の後ろに補足の括弧 (「予測する (正解が…)」) か
   * 対象 (「読み方を決める: data.csv」) を付けた形のときに当たる. 画面の文は文に含まれるか,
   * 問いの題は名前で始まるかで照らす
   */
  private has(name: string): boolean {
    const wanted = normalize(name)
    if (this.names.has(wanted)) return true
    if ([...this.names].some((text) => [' (', ': '].some((tail) => text.startsWith(wanted + tail))))
      return true
    if (isSentence(wanted))
      return [...this.names, ...this.sentences].some((text) => text.includes(wanted))
    if (isQuestion(wanted)) return [...this.names].some((text) => text.startsWith(wanted))
    return false
  }

  /**
   * 名前が全て集めた名前の中にあるかを確かめる. 見つからない名前は章と一緒にまとめて出す.
   * 取り込み待ちの名前 (waiting) は, 今の submodule の画面にまだ無いことを確かめる. 取り込んで画面に
   * 出たら, 待ちの一覧から外すように落とす (外し忘れて, 本当に消えた名前を見逃さないため).
   * e2e が通らない場面の名前 (unreached) は照らさない. ただし集めた名前の中に既にあれば, 外すように落とす.
   * どちらの一覧の名前も, 照らす名前 (names) に無ければ落とす (チュートリアルから消えた名前を残さないため)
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
    const listed = new Set(names.map(({ name }) => name))
    const gone = [...Object.keys(waiting), ...Object.keys(unreached)].filter(
      (name) => !listed.has(name),
    )
    expect.soft(gone, 'チュートリアルにもう無い名前です。外してください').toEqual([])
    const missing = names
      .filter(({ name }) => !(name in waiting) && !(name in unreached) && !this.has(name))
      .map(({ name, chapter }) => `${chapter}: 「${name}」`)
    expect
      .soft(
        missing,
        'チュートリアルの欄の手順の名前が画面にありません. 画面の文に合わせて frontend/src/tutorial/chapters.ts と docs/TUTORIAL.md を直してください',
      )
      .toEqual([])
    const arrived = Object.keys(waiting).filter((name) => this.has(name))
    expect
      .soft(arrived, '取り込み待ちの名前が画面に出ました. 待ちの一覧から外してください')
      .toEqual([])
    const reached = Object.keys(unreached).filter((name) => this.has(name))
    expect(
      reached,
      '通らないとした場面の名前が画面にありました. 通らない名前の一覧から外してください',
    ).toEqual([])
  }
}
