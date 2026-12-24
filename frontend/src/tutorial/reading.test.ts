import { CHAPTERS } from './chapters'
import {
  APPENDIX_GUIDE,
  CHAPTER0_GUIDE,
  CHAPTER1_GUIDE,
  CHAPTER2_GUIDE,
  CHAPTER7_GUIDE,
  aboutLink,
  answerList,
  answersOf,
  detailButton,
  homeLink,
  isReadingGuide,
  jmaLink,
  nextChapter,
  nextStepBar,
  none,
  problemSelect,
  stageList,
  topBar,
  tutorialPanel,
} from './reading'
import { CHAPTER3_GUIDE, guideText, type GuideContext, type GuideStep } from './script'

/** 読むだけの章の台本と, 欄の章の番号 (付録は null) */
const READING: readonly (readonly [number | null, readonly GuideStep[]])[] = [
  [0, CHAPTER0_GUIDE],
  [1, CHAPTER1_GUIDE],
  [2, CHAPTER2_GUIDE],
  [7, CHAPTER7_GUIDE],
  [null, APPENDIX_GUIDE],
]

/** 文に出てくる部品の名前と, その文で光らせる所 (文に出てくる最初の名前の物を光らせる) */
const PARTS: readonly (readonly [string, (doc: Document) => Element | null])[] = [
  ['上部のバー', topBar],
  ['家の絵', homeLink],
  ['「問題」の欄', problemSelect],
  ['段階の並び', stageList],
  ['次にすることのバー', nextStepBar],
  ['チュートリアルの欄', tutorialPanel],
  ['「この章の説明を読む」', detailButton],
  ['「次の章」', nextChapter],
  ['欄のリンク', jmaLink],
  ['「気象庁ホームページについて」', aboutLink],
]

/** 手順を流す文脈 (アプリが画面を触ったら touched に残す) */
function context(touched: string[], said: number[] = []): GuideContext {
  return {
    signal: new AbortController().signal,
    doc: document,
    memo: { problem: null },
    say: async (line) => void said.push(line),
    cue: () => {},
    jump: () => {},
    point: async () => void touched.push('point'),
    type: async () => void touched.push('type'),
    press: async () => void touched.push('press'),
    choose: async () => void touched.push('choose'),
    waitUser: async () => void touched.push('wait'),
  }
}

describe('画面を操作しない章の台本', () => {
  beforeEach(() => {
    document.body.innerHTML = ''
  })

  it('最後の手順だけが使う人に任せる手順で, どの手順も吹き出しを真ん中に出せる', () => {
    for (const [, guide] of READING) {
      expect(guide.map((step) => step.handOff === true)).toEqual(
        guide.map((_, index) => index === guide.length - 1),
      )
      for (const step of guide) expect(step.centered).toBe(true)
    }
  })

  it('欄の手順の見出し 1 つに 1 つの手順を当て, 見出しの順に進んで前へ戻らない', () => {
    for (const [number, guide] of READING) {
      const chapter = CHAPTERS.find((item) => item.number === number)!
      // 0 章も見出しに当てる (案内の ▶ が見出しの順に進み, 前の見出しが済みになる)
      expect(guide.map((step) => step.panelStep)).toEqual(chapter.steps.map((_, index) => index))
    }
  })

  it('文は 30 字ほどまでの短い文で, 1 つの文に 1 つの「。」だけを置く', () => {
    for (const [, guide] of READING)
      for (const line of guide.flatMap((step) => step.lines)) {
        // 英字の列の名前は日本語の字より幅が狭いので, 3 字を 2 字に数える (3 章と同じ数え方)
        const ascii = (line.match(/[ -~]/g) ?? []).length
        expect(Array.from(line).length - ascii / 3, line).toBeLessThanOrEqual(30)
        expect(line.match(/。/g), line).toHaveLength(1)
        // 文だけを読んで分かるように, 前の文を「この」「それぞれ」で指さない (画面の名前の「この章の説明を
        // 読む」と「このチュートリアル」は除く)
        expect(line.replace(/「この章の説明を読む」|このチュートリアル/g, ''), line).not.toMatch(
          /この|それぞれ|その(?!日|まま)/,
        )
      }
  })

  it('文ごとに光らせる所を持ち, 文に出てくる部品を光らせる', () => {
    for (const [, guide] of READING)
      for (const step of guide) {
        expect(step.lineTargets).toHaveLength(step.lines.length)
        for (const [index, line] of step.lines.entries()) {
          const named = PARTS.map(([name, find]) => [line.indexOf(name), find] as const)
            .filter(([at]) => at >= 0)
            .sort(([a], [b]) => a - b)[0]
          if (named !== undefined) expect(step.lineTargets![index], line).toBe(named[1])
        }
      }
  })

  it('アプリは画面に何もせず (押さず, 入れない), 手順の文を全て順に出す', async () => {
    document.body.innerHTML = '<button>次の章</button><input aria-label="問題の名前" />'
    const touched: string[] = []
    for (const [, guide] of READING)
      for (const step of guide) {
        const said: number[] = []
        await step.run(context(touched, said))
        // 何も操作しなかった手順は最後の文だけを出すので, 手順の中で最後の文まで出す
        expect(said).toEqual([step.lines.length - 1])
      }
    expect(touched).toEqual([])
  })

  it('読むだけの章の台本と, 値を入れる章の台本を見分ける', () => {
    for (const [, guide] of READING) expect(isReadingGuide(guide)).toBe(true)
    expect(isReadingGuide(CHAPTER3_GUIDE)).toBe(false)
    expect(isReadingGuide(null)).toBe(false)
  })

  it('各章の最後の手順は「次の章」を光らせて次の章へ進むよう出し, 付録は自分の課題を始める所を出す', () => {
    for (const [guide, next] of [
      [CHAPTER0_GUIDE, '1 章'],
      [CHAPTER1_GUIDE, '2 章'],
      [CHAPTER2_GUIDE, '3 章'],
      [CHAPTER7_GUIDE, '付録'],
    ] as const) {
      const step = guide.at(-1)!
      const text = guideText(step)
      expect(text).toContain('欄の「次の章」で')
      expect(text).toContain(next)
      // 「次へ」を待たずに止まる最後の文は, 次に押す「次の章」を光らせる
      expect(step.lineTargets!.at(-1)).toBe(nextChapter)
    }
    const appendix = APPENDIX_GUIDE.at(-1)!
    expect(guideText(appendix)).toContain('「新しい問題を作る」')
    expect(appendix.lineTargets!.at(-1)).toBe(none)
  })

  it('2 章は気象庁のページを光らせず, 2 つの CSV の名前と選ぶ章を出す', () => {
    const texts = CHAPTER2_GUIDE.map(guideText).join('')
    expect(texts).toContain('tokyo_10y.csv')
    expect(texts).toContain('tokyo_recent.csv')
    expect(texts).toContain('アプリは光らせません')
    // 気象庁のページの手順の文では, 欄の気象庁のページへのリンクのほかは光らせない
    const lit = new Set(CHAPTER2_GUIDE.flatMap((step) => step.lineTargets!))
    expect(lit).toEqual(new Set([none, jmaLink, nextChapter]))
    // 欄の手順の文は TUTORIAL.md と同じ言い方 (チェックを入れる, ダウンロードする) にする
    const chapter = CHAPTERS.find((item) => item.number === 2)!
    const panel = JSON.stringify(chapter)
    expect(panel).not.toMatch(/落と|印を/)
    expect(texts).not.toMatch(/落と|印を/)
  })

  it('付録は見出しごとに, 開いた説明の中のその見出しの答えを光らせ, 閉じていれば「この章の説明を読む」を光らせる', () => {
    const chapter = CHAPTERS.find((item) => item.number === null)!
    document.body.innerHTML = `
      <aside id="tutorial-panel">
        <button>この章の説明を読む</button>
        <div id="tutorial-detail">
          <ol aria-label="手順の全文">${chapter.steps.map((step) => `<li>${step.heading}</li>`).join('')}</ol>
        </div>
      </aside>`
    const rows = Array.from(document.querySelectorAll('li'))
    expect(answerList(document)?.tagName).toBe('OL')
    for (const [index, step] of APPENDIX_GUIDE.entries()) {
      expect(answersOf(index)(document)).toBe(rows[index])
      // 見出しの手順の答えの文は, その見出しの答えを光らせる
      const own = step.lineTargets!.map((find) => find(document))
      expect(own).toContain(rows[index])
      expect(own.filter((element) => rows.includes(element as HTMLLIElement))).toEqual(
        own.filter((element) => element === rows[index]),
      )
    }
    // 説明を閉じていれば, 開く所を光らせる
    document.getElementById('tutorial-detail')!.remove()
    const button = document.querySelector('button')
    expect(answerList(document)).toBe(button)
    expect(answersOf(2)(document)).toBe(button)
  })

  it('0 章は ML-Studio の部品を役割と画面の名前で探し, 無ければ光らせない', () => {
    document.body.innerHTML = `
      <header>
        <a href="/"><span>ML-Studio</span></a>
        <label for="studio-project">問題</label><select id="studio-project"><option>-</option></select>
        <nav aria-label="段階"><a href="/problem">問題の設定</a></nav>
      </header>
      <section aria-labelledby="next-step-name"><span id="next-step-name">次にすること</span></section>
      <aside id="tutorial-panel">
        <a href="https://www.data.jma.go.jp/">気象庁の過去の気象データ・ダウンロード</a>
        <a href="https://www.jma.go.jp/">気象庁ホームページについて</a>
        <ol><li>手順</li></ol><button>この章の説明を読む</button><button>次の章</button>
      </aside>`
    expect(topBar(document)?.tagName).toBe('HEADER')
    expect(homeLink(document)?.getAttribute('href')).toBe('/')
    expect(problemSelect(document)?.id).toBe('studio-project')
    expect(stageList(document)?.tagName).toBe('NAV')
    expect(nextStepBar(document)?.tagName).toBe('SECTION')
    expect(tutorialPanel(document)?.id).toBe('tutorial-panel')
    expect(nextChapter(document)?.textContent).toBe('次の章')
    expect(detailButton(document)?.textContent).toBe('この章の説明を読む')
    expect(jmaLink(document)?.textContent).toBe('気象庁の過去の気象データ・ダウンロード')
    expect(aboutLink(document)?.textContent).toBe('気象庁ホームページについて')
    expect(none()).toBeNull()
    // ホームでは段階の並びと次にすることのバーが無い. 欄を畳んだときは右の端のつまみを光らせる
    document.body.innerHTML = `
      <header>
        <a href="/"><span>ML-Studio</span></a><select id="studio-project"></select>
      </header>
      <header><a href="/"><span>段階の画面の見出し</span></a></header>
      <button data-testid="tutorial-handle">チュートリアル</button>`
    expect(topBar(document)).toBe(document.querySelector('header'))
    expect(homeLink(document)?.textContent).toBe('ML-Studio')
    expect(stageList(document)).toBeNull()
    expect(nextStepBar(document)).toBeNull()
    const handle = document.querySelector<HTMLElement>('[data-testid="tutorial-handle"]')
    for (const find of [tutorialPanel, nextChapter, detailButton, jmaLink, aboutLink, answerList])
      expect(find(document)).toBe(handle)
  })
})
