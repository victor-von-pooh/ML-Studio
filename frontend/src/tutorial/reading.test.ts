import { CHAPTERS } from './chapters'
import {
  APPENDIX_GUIDE,
  CHAPTER0_GUIDE,
  CHAPTER1_GUIDE,
  CHAPTER2_GUIDE,
  CHAPTER7_GUIDE,
  homeLink,
  isReadingGuide,
  nextChapter,
  nextStepBar,
  problemSelect,
  stageList,
  topBar,
  tutorialPanel,
} from './reading'
import { CHAPTER3_GUIDE, guideText } from './script'

/** 読むだけの章の台本 */
const READING = [CHAPTER0_GUIDE, CHAPTER1_GUIDE, CHAPTER2_GUIDE, CHAPTER7_GUIDE, APPENDIX_GUIDE]

describe('画面を操作しない章の台本', () => {
  beforeEach(() => {
    document.body.innerHTML = ''
  })

  it('最後の手順だけが使う人に任せる手順で, どの手順も吹き出しを真ん中に出せる', () => {
    for (const guide of READING) {
      expect(guide.map((step) => step.handOff === true)).toEqual(
        guide.map((_, index) => index === guide.length - 1),
      )
      for (const step of guide) expect(step.centered).toBe(true)
    }
  })

  it('アプリは画面に何もしない (押さず, 入れない)', async () => {
    document.body.innerHTML = '<button>次の章</button><input aria-label="問題の名前" />'
    const touched: string[] = []
    const ctx = {
      signal: new AbortController().signal,
      doc: document,
      memo: { problem: null },
      say: async () => {},
      cue: () => {},
      jump: () => {},
      point: async () => void touched.push('point'),
      type: async () => void touched.push('type'),
      press: async () => void touched.push('press'),
      choose: async () => void touched.push('choose'),
      waitUser: async () => void touched.push('wait'),
    }
    for (const guide of READING) for (const step of guide) await step.run(ctx)
    expect(touched).toEqual([])
  })

  it('0 章の案内は, 最後の手順のほかは欄の手順の行を指さない', () => {
    // 0 章の欄の手順は 1 章から 6 章の目次なので, まだ始めていない章に済みの印を付けない
    expect(CHAPTER0_GUIDE.slice(0, -1).map((step) => step.panelStep)).toEqual(
      CHAPTER0_GUIDE.slice(0, -1).map(() => null),
    )
    expect(CHAPTER0_GUIDE.at(-1)!.panelStep).not.toBeNull()
  })

  it('読むだけの章の台本と, 値を入れる章の台本を見分ける', () => {
    for (const guide of READING) expect(isReadingGuide(guide)).toBe(true)
    expect(isReadingGuide(CHAPTER3_GUIDE)).toBe(false)
    expect(isReadingGuide(null)).toBe(false)
  })

  it('各章の最後の手順は「次の章」へ進むよう出し, 付録は自分の課題を始める所を出す', () => {
    for (const [guide, next] of [
      [CHAPTER0_GUIDE, '1 章'],
      [CHAPTER1_GUIDE, '2 章'],
      [CHAPTER2_GUIDE, '3 章'],
      [CHAPTER7_GUIDE, '付録'],
    ] as const) {
      const text = guideText(guide.at(-1)!)
      expect(text).toContain('欄の「次の章」で')
      expect(text).toContain(next)
    }
    expect(guideText(APPENDIX_GUIDE.at(-1)!)).toContain('「新しい問題を作る」')
  })

  it('2 章は気象庁のページを光らせず, 2 つの CSV の名前と選ぶ章を出す', () => {
    const texts = CHAPTER2_GUIDE.map(guideText).join('')
    expect(texts).toContain('tokyo_10y.csv')
    expect(texts).toContain('tokyo_recent.csv')
    expect(texts).toContain('アプリは光らせません')
    // 欄の手順の文は TUTORIAL.md と同じ言い方 (チェックを入れる, ダウンロードする) にする
    const chapter = CHAPTERS.find((item) => item.number === 2)!
    const panel = JSON.stringify(chapter)
    expect(panel).not.toMatch(/落と|印を/)
  })

  it('0 章は ML-Studio の部品を役割と画面の名前で探し, 無ければ光らせない', () => {
    document.body.innerHTML = `
      <header>
        <a href="/"><span>ML-Studio</span></a>
        <label for="studio-project">問題</label><select id="studio-project"><option>-</option></select>
        <nav aria-label="段階"><a href="/problem">問題の設定</a></nav>
      </header>
      <section aria-labelledby="next-step-name"><span id="next-step-name">次にすること</span></section>
      <aside id="tutorial-panel"><ol><li>手順</li></ol><button>次の章</button></aside>`
    expect(topBar(document)?.tagName).toBe('HEADER')
    expect(homeLink(document)?.getAttribute('href')).toBe('/')
    expect(problemSelect(document)?.id).toBe('studio-project')
    expect(stageList(document)?.tagName).toBe('NAV')
    expect(nextStepBar(document)?.tagName).toBe('SECTION')
    expect(tutorialPanel(document)?.id).toBe('tutorial-panel')
    expect(nextChapter(document)?.textContent).toBe('次の章')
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
    expect(tutorialPanel(document)?.dataset.testid).toBe('tutorial-handle')
    expect(nextChapter(document)?.dataset.testid).toBe('tutorial-handle')
  })
})
