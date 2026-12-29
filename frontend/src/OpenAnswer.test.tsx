import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { resetScreenNames } from './lib/names'
import type { Question, Theme } from './lib/themes'
import { ThemePage, type ThemeActions } from './ThemePage'
import themeNames from './test/theme-names.json'
import { drawFirst } from './test/frames'
import { stubStudio, type Answer } from './test/themeFetch'
import {
  FIRST,
  NEXT_PROBLEM,
  SECOND,
  THEME,
  baselineOf,
  carriedOf,
  evaluationOf,
  evidenceWith,
  firstOf,
  layersOf,
  numbersOf,
  openConclusionOf,
  openOf,
  openThemeOf,
  tableOf,
  themeOf,
} from './test/themes'

// テーマの画面で, 問題の無い問いに答えて次の問いへ進む所. 書いた文を失わないことと, 2 度送らないことも確かめる

const ANSWER = `POST /themes/${THEME}/questions/${FIRST}/answer`
const MAKE = `POST /themes/${THEME}/questions/${SECOND}/problem`
const DRAFT = `studio-open-answer:${THEME}:${FIRST}`
const { origin, mixed, range, count } = themeNames.number_limits
/** 手で入れた数の表だけの答えに必ず残る限界 */
const LIMITS = [origin, range, count]

/** 塗りのボタンの印になる class (1 つの画面に 1 つ) */
const FILLED = 'bg-primary-bg'
const filled = () =>
  Array.from(document.querySelectorAll(`.${FILLED}`)).map((item) => item.textContent)

const answered = (changed: Partial<Question> = {}) =>
  openOf({ conclusions: [openConclusionOf()], ...changed })
/** 1 つ目の答えを前提にした, 問題の無い 2 つ目の問い */
const following = (changed: Partial<Question> = {}) =>
  openOf({
    id: SECOND,
    text: 'なぜ駅前だけ多いか',
    premises: [{ question: FIRST, conclusion: 1 }],
    ...changed,
  })
/** 2 つ目の問いに問題を作った後のテーマ */
const madeOf = (revision = 'r3') =>
  openThemeOf({
    revision,
    questions: [
      answered(),
      following({ problem: { id: NEXT_PROBLEM, name: 'なぜ駅前だけ多いか', missing: false } }),
    ],
  })

async function open(themes: Theme[], replies: Record<string, (Answer | Promise<Answer>)[]> = {}) {
  const sent = stubStudio({
    [`GET /themes/${THEME}`]: themes.map((theme): Answer => [200, theme]),
    [`GET /problems?theme=${THEME}`]: [[200, { items: [] }]],
    ...replies,
  })
  const actions = {
    onOpenProblem: vi.fn<ThemeActions['onOpenProblem']>(),
    onOpenAnswer: vi.fn<ThemeActions['onOpenAnswer']>(),
    onOpenStage: vi.fn<ThemeActions['onOpenStage']>(),
    onMade: vi.fn<ThemeActions['onMade']>(),
    onLeave: vi.fn<ThemeActions['onLeave']>(),
  }
  render(<ThemePage id={THEME} {...actions} />)
  await screen.findByRole('heading', { level: 1 })
  return { sent, actions }
}

const cards = () => screen.getAllByTestId('theme-question')
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const write = (name: string, value: string) =>
  fireEvent.change(screen.getByRole('textbox', { name }), { target: { value } })
const draft = () => JSON.parse(localStorage.getItem(DRAFT) ?? 'null') as unknown

afterEach(() => {
  vi.unstubAllGlobals()
  resetScreenNames()
  localStorage.clear()
})

describe('問題の無い問いに答える', () => {
  it('分かったことを書くことを先に勧め, 数の表と限界を付けて確定できる', async () => {
    const saved = openThemeOf({ revision: 'r2', questions: [answered()] })
    const { sent } = await open([openThemeOf()], {
      [ANSWER]: [[201, { theme: saved, question: FIRST, next_question: null }]],
    })
    expect(cards()[0]).toHaveTextContent('まだ答えていません。')
    expect(cards()[0]).toHaveTextContent(
      'モデルを作って調べるときは、この問いの文を名前にした、新しい問題を作ります。',
    )
    expect(filled()).toEqual(['答えを書く'])
    press('答えを書く')
    // 押したボタンは消えるので, 初めの欄へ focus が移る
    expect(screen.getByRole('textbox', { name: '分かったこと' })).toHaveFocus()
    expect(filled()).toEqual(['確定する'])
    write('分かったこと', ' 駅前の店で 12 回あった。 ')
    press('数の表を足す')
    write('何の数か', '売り切れの回数')
    write('どうやって測ったか', '販売の記録を数えた')
    write('1 行目の名前', '駅前')
    write('1 行目の値', '12')
    // 使う人が書いた数の表では, 必ず残る限界を確定する前に見せる
    expect(screen.getByRole('list', { name: '必ず残る限界' })).toHaveTextContent(LIMITS.join(''))
    press('限界を足す')
    write('限界 1', '先月だけの数。')
    press('確定する')
    await waitFor(() => expect(screen.queryByRole('form')).toBeNull())
    expect(sent).toHaveLength(1)
    expect(sent[0]!.body).toMatchObject({
      revision: 'r1',
      question: { text: openOf().text, kind: 'describe', line: null, margin: null, compare: [] },
      conclusion: {
        answer: '駅前の店で 12 回あった。',
        verdict: null,
        evidence: [
          {
            kind: 'numbers',
            numbers: { what: '売り切れの回数', rows: [{ name: '駅前', value: 12 }] },
          },
        ],
        limits: [...LIMITS, '先月だけの数。'],
      },
      next_question: null,
    })
    expect(cards()[0]).toHaveTextContent('駅前の店で 12 回あった。')
    expect(draft()).toBeNull()
    expect(filled()).toEqual(['次の問いへ進む'])
    // 欄は消えたので, 続きを押せる所へ focus を戻す
    expect(screen.getByRole('button', { name: '次の問いへ進む' })).toHaveFocus()
  })

  it('問いだけを足すと, 足した問いのカードへ移る', async () => {
    const saved = openThemeOf({ revision: 'r2', questions: [answered(), following()] })
    const { sent, actions } = await open([openThemeOf()], {
      [ANSWER]: [[201, { theme: saved, question: FIRST, next_question: SECOND }]],
    })
    press('答えを書く')
    write('分かったこと', '駅前の店で 12 回あった。')
    write('次の問い', 'なぜ駅前だけ多いか')
    // 「どうなっているか」は問題が無くても答えられるので, 問いだけを足すほうを選んでおく
    expect(screen.getByRole('radio', { name: '問いだけを足す' })).toBeChecked()
    press('確定して次の問いを足す')
    await waitFor(() => expect(cards()).toHaveLength(2))
    expect(sent).toHaveLength(1)
    expect(sent[0]!.body).toMatchObject({
      next_question: { text: 'なぜ駅前だけ多いか', kind: 'describe', line: null },
    })
    await waitFor(() => expect(cards()[1]).toHaveFocus())
    expect(actions.onMade).not.toHaveBeenCalled()
    expect(filled()).toEqual(['答えを書く'])
  })

  it('問題を作って進むと, 確定した後のバージョンで問題を作って開く', async () => {
    const saved = openThemeOf({ revision: 'r2', questions: [answered(), following()] })
    const { sent, actions } = await open([openThemeOf()], {
      [ANSWER]: [[201, { theme: saved, question: FIRST, next_question: SECOND }]],
      [MAKE]: [[201, madeOf()]],
    })
    press('答えを書く')
    write('分かったこと', '駅前の店で 12 回あった。')
    write('次の問い', 'なぜ駅前だけ多いか')
    // モデルを測って決める問い方では, 問題を作るほうを選んでおく
    fireEvent.click(screen.getAllByRole('radio', { name: '使ってよいか' })[0]!)
    expect(screen.getByRole('radio', { name: '問題を作って進む' })).toBeChecked()
    expect(
      screen.getByText(/^次の問いの文を名前にした、新しい問題を作ります。/),
    ).toBeInTheDocument()
    press('確定して次の問いへ進む')
    await waitFor(() => expect(actions.onMade).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent.map(({ path }) => path)).toEqual([
      `/themes/${THEME}/questions/${FIRST}/answer`,
      `/themes/${THEME}/questions/${SECOND}/problem`,
    ])
    expect(sent[1]!.body).toEqual({ revision: 'r2' })
  })

  it('答えは残り問題だけを作れなかったら, 次の問いのカードから作り直せる', async () => {
    const saved = openThemeOf({ revision: 'r2', questions: [answered(), following()] })
    const { actions } = await open([openThemeOf(), saved], {
      [ANSWER]: [[201, { theme: saved, question: FIRST, next_question: SECOND }]],
      [MAKE]: [
        [502, { detail: '問題を作れませんでした。' }],
        [201, madeOf()],
      ],
    })
    press('答えを書く')
    write('分かったこと', '駅前の店で 12 回あった。')
    write('次の問い', 'なぜ駅前だけ多いか')
    fireEvent.click(screen.getByRole('radio', { name: '問題を作って進む' }))
    press('確定して次の問いへ進む')
    const alert = await screen.findByRole('alert')
    expect(cards()[1]).toContainElement(alert)
    expect(alert).toHaveTextContent('答えと次の問いは残しました。問題は、まだ作れていません。')
    expect(alert).toHaveTextContent('問題を作れませんでした。')
    expect(draft()).toBeNull()
    press('この問いの問題を作る')
    await waitFor(() => expect(actions.onMade).toHaveBeenCalledWith(NEXT_PROBLEM))
  })

  it('答えた後は, 答えを送らずに次の問いだけを足せる', async () => {
    const saved = openThemeOf({ revision: 'r2', questions: [answered(), following()] })
    const { sent } = await open([openThemeOf({ questions: [answered()] })], {
      [ANSWER]: [[201, { theme: saved, question: FIRST, next_question: SECOND }]],
    })
    press('次の問いへ進む')
    const form = within(screen.getByRole('form', { name: '次の問いへ進む' }))
    // 答えを直さないので, 次の問いの欄だけを出す
    expect(form.queryByRole('textbox', { name: '分かったこと' })).toBeNull()
    fireEvent.click(form.getByRole('button', { name: '次の問いへ進む' }))
    expect(form.getByText('次の問いを書くか、答えを直してください。')).toBeInTheDocument()
    expect(sent).toHaveLength(0)
    write('次の問い', 'なぜ駅前だけ多いか')
    press('次の問いを足す')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toMatchObject({
      conclusion: null,
      next_question: { text: 'なぜ駅前だけ多いか' },
    })
  })

  it('答え直すときは前の答えと数の表を入れ, 必ず残る限界は直せる欄に入れない', async () => {
    const before = openConclusionOf({
      evidence: [numbersOf()],
      limits: [...LIMITS, '先月だけの数。'],
    })
    await open([openThemeOf({ questions: [openOf({ conclusions: [before] })] })])
    press('答えを見直す')
    expect(screen.getByRole('textbox', { name: '分かったこと' })).toHaveValue(before.answer)
    expect(screen.getByRole('textbox', { name: '何の数か' })).toHaveValue(tableOf().what)
    expect(screen.getByRole('textbox', { name: '限界 1' })).toHaveValue('先月だけの数。')
    expect(screen.queryByRole('textbox', { name: '限界 2' })).toBeNull()
    // 数だけを直しても, 答えを直したとみなす
    expect(screen.getByRole('button', { name: '次の問いへ進む' })).toBeInTheDocument()
    write('1 行目の値', '13')
    expect(screen.getByRole('button', { name: '確定する' })).toBeInTheDocument()
  })

  it('ML-Studio が測った表は見せるだけにし, 文を直して確定し直しても, 測った表のまま残す', async () => {
    const measured = [layersOf(), baselineOf()]
    const { notes } = measured[0]!.source
    const evidence = measured.map(evidenceWith)
    const before = openConclusionOf({ evidence, limits: [...notes, '先月だけの数。'] })
    const saved = openThemeOf({ revision: 'r2', questions: [answered()] })
    const { sent } = await open([openThemeOf({ questions: [openOf({ conclusions: [before] })] })], {
      [ANSWER]: [[201, { theme: saved, question: FIRST, next_question: null }]],
    })
    press('答えを見直す')
    const form = within(screen.getByRole('form', { name: 'この問いの答え' }))
    expect(form.queryByRole('textbox', { name: '何の数か' })).toBeNull()
    expect(form.getByRole('table', { name: '層ごとの高さの誤差' })).toBeInTheDocument()
    expect(form.getByRole('list', { name: '必ず残る限界' })).toHaveTextContent(notes.join(''))
    expect(screen.getByRole('textbox', { name: '限界 1' })).toHaveValue('先月だけの数。')
    // 手で入れた表を足しても, どの表を確かめていないかが分かる
    press('数の表を足す')
    write('何の数か', '売り切れの回数')
    write('どうやって測ったか', '販売の記録を数えた')
    write('1 行目の名前', '駅前')
    write('1 行目の値', '12')
    write('分かったこと', '高さは層 8 に残っている。')
    press('確定する')
    await waitFor(() => expect(sent).toHaveLength(1))
    const { conclusion } = sent[0]!.body as { conclusion: { evidence: object[]; limits: string[] } }
    expect(conclusion.evidence).toHaveLength(3)
    expect(conclusion.evidence.slice(0, 2)).toEqual(evidence)
    expect(conclusion.limits).toEqual([mixed, range, count, ...notes, '先月だけの数。'])
  })

  it('測った表を付けた書きかけは, 開き直しても残る', async () => {
    const tables = [layersOf(), baselineOf()]
    localStorage.setItem(DRAFT, JSON.stringify({ answer: '層 8 に残っている。', tables }))
    await open([openThemeOf()])
    expect(screen.getAllByTestId('measured-tables')).toHaveLength(1)
    expect(screen.getByRole('table', { name: '比べる相手の値' })).toBeInTheDocument()
  })

  it('モデルを測って決める問いは, 問題を作ることを先に勧め, 作らずに答えると問い方が替わると伝える', async () => {
    const usable = openOf({ kind: 'usable', line: 0.5 })
    const { sent } = await open([openThemeOf({ questions: [usable] })], {
      [ANSWER]: [[409, { detail: '断られました。' }]],
    })
    expect(filled()).toEqual(['この問いの問題を作る'])
    press('問題を作らずに答える')
    expect(screen.getByRole('form')).toHaveTextContent(
      '問題を作らずに答えると、問い方は「どうなっているか」に替わります。',
    )
    write('分かったこと', '使うのをやめた。')
    press('確定する')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toMatchObject({ question: { kind: 'describe', line: 0.5 } })
  })

  it('前に問題のあった問いからは, その問題を引き継いで作ると伝える', async () => {
    const first = firstOf()
    const { sent, actions } = await open(
      [themeOf({ questions: [first, following({ kind: 'usable', ...carriedOf() })] })],
      { [MAKE]: [[201, { ...madeOf(), evaluations: [evaluationOf()] }]] },
    )
    expect(cards()[1]).toHaveTextContent(/前の問題「需要」の.+を引き継いだ問題を作ります。/)
    press('この問いの問題を作る')
    await waitFor(() => expect(actions.onMade).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent[0]!.body).toEqual({ revision: 'r1' })
  })
})

describe('書きかけと, 途中で断られたとき', () => {
  it('開き直しても書きかけから続けられ, 消すこともできる', async () => {
    await open([openThemeOf()])
    press('答えを書く')
    write('分かったこと', '途中の文')
    cleanup()
    await open([openThemeOf()])
    const text = screen.getByRole('textbox', { name: '分かったこと' })
    expect(text).toHaveValue('途中の文')
    // 自分で開いたのではないので, focus は動かさない
    expect(text).not.toHaveFocus()
    press('書きかけを消して閉じる')
    expect(draft()).toBeNull()
    expect(screen.getByRole('button', { name: '答えを書く' })).toHaveFocus()
  })

  it('書きかけを残して離れた間に別の答えが確定されていれば, 知らせて, 相手の数の表と限界を混ぜない', async () => {
    await open([openThemeOf()])
    press('答えを書く')
    write('分かったこと', '自分の答え')
    cleanup()
    const other = openConclusionOf({
      answer: 'ほかの画面の答え',
      evidence: [numbersOf()],
      limits: [...LIMITS, '相手の限界'],
    })
    const now = openThemeOf({ revision: 'r2', questions: [openOf({ conclusions: [other] })] })
    const saved = openThemeOf({ revision: 'r4', questions: [answered()] })
    const { sent } = await open([now, { ...now, revision: 'r3', goal: '別の目的' }], {
      [ANSWER]: [
        [409, { detail: '直されています。' }],
        [201, { theme: saved, question: FIRST, next_question: null }],
      ],
    })
    expect(screen.getByRole('alert')).toHaveTextContent(
      '書きかけの後に、この問いの答えが確定されています。今の答えは、「ほかの画面の答え」です。',
    )
    expect(screen.getByRole('textbox', { name: '分かったこと' })).toHaveValue('自分の答え')
    expect(screen.queryByRole('textbox', { name: '限界 1' })).toBeNull()
    expect(screen.queryByRole('textbox', { name: '何の数か' })).toBeNull()
    // 続きを書いても, 知らせも値も変わらない
    write('分かったこと', '自分の答えの続き')
    expect(screen.getByRole('alert')).toBeInTheDocument()
    press('確定する')
    // 答えと関係の無い所が直されていて断られても, 相手の数の表と限界は付かない
    await waitFor(() => expect(screen.getAllByRole('alert')).toHaveLength(2))
    expect(screen.queryByRole('textbox', { name: '限界 1' })).toBeNull()
    expect(screen.queryByRole('textbox', { name: '何の数か' })).toBeNull()
    press('確定する')
    await waitFor(() => expect(sent).toHaveLength(2))
    expect(sent[1]!.body).toMatchObject({
      conclusion: { answer: '自分の答えの続き', evidence: [], limits: [] },
    })
  })

  it('返事が届かないまま開き直して, 自分の答えが残っていれば, ほかの答えのように知らせない', async () => {
    const mine = openConclusionOf({ limits: [] })
    localStorage.setItem(DRAFT, JSON.stringify({ answer: mine.answer }))
    await open([openThemeOf({ questions: [openOf({ conclusions: [mine] })] })])
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('form', { name: '次の問いへ進む' })).toBeInTheDocument()
  })

  it('次の問いだけの書きかけなら, 別の答えが確定されていても, 今の答えから進める', async () => {
    await open([openThemeOf({ questions: [answered()] })])
    press('次の問いへ進む')
    write('次の問い', 'なぜ駅前だけ多いか')
    cleanup()
    const second = openConclusionOf({ version: 2, answer: '直した答え' })
    await open([
      openThemeOf({
        revision: 'r2',
        questions: [openOf({ conclusions: [openConclusionOf(), second] })],
      }),
    ])
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('form', { name: '次の問いへ進む' })).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: '次の問い' })).toHaveValue('なぜ駅前だけ多いか')
  })

  it('ほかの画面が別の書きかけで上書きしてから消したら, 開いて書いている文を残し直す', async () => {
    await open([openThemeOf()])
    press('答えを書く')
    write('分かったこと', '自分の答え')
    const mine = localStorage.getItem(DRAFT)
    const gone = (oldValue: string | null) => {
      localStorage.removeItem(DRAFT)
      fireEvent(window, new StorageEvent('storage', { key: DRAFT, oldValue, newValue: null }))
    }
    gone(JSON.stringify({ answer: 'ほかの画面の書きかけ' }))
    expect(draft()).toEqual({ answer: '自分の答え' })
    // 同じ書きかけが確定されたか消されたのなら, 片付いたものなので戻さない
    gone(mine)
    expect(draft()).toBeNull()
  })

  it('確定したら, もう足した次の問いの入った書きかけも消す', async () => {
    const theme = openThemeOf({ questions: [openOf(), following()] })
    localStorage.setItem(
      DRAFT,
      JSON.stringify({ answer: '駅前の店で 12 回あった。', nextText: following().text }),
    )
    const saved = openThemeOf({ revision: 'r2', questions: [answered(), following()] })
    await open([theme], {
      [ANSWER]: [[201, { theme: saved, question: FIRST, next_question: null }]],
    })
    press('確定する')
    await waitFor(() => expect(screen.queryByRole('form')).toBeNull())
    expect(draft()).toBeNull()
  })

  it('数の表に行が無ければ, 理由の文まで画面を戻す', async () => {
    const scrolled = vi.fn()
    Element.prototype.scrollIntoView = scrolled
    await open([openThemeOf()])
    press('答えを書く')
    write('分かったこと', '自分の答え')
    press('数の表を足す')
    write('何の数か', '売り切れの回数')
    write('どうやって測ったか', '数えた')
    press('確定する')
    await waitFor(() => expect(scrolled).toHaveBeenCalled())
    expect(scrolled.mock.contexts[0]).toHaveTextContent('数を 1 行以上書いてください。')
    Reflect.deleteProperty(Element.prototype, 'scrollIntoView')
  })

  it('確定しても, ほかの画面で書いた別の書きかけは消さない', async () => {
    const saved = openThemeOf({ revision: 'r2', questions: [answered()] })
    await open([openThemeOf()], {
      [ANSWER]: [[201, { theme: saved, question: FIRST, next_question: null }]],
    })
    press('答えを書く')
    write('分かったこと', '駅前の店で 12 回あった。')
    localStorage.setItem(DRAFT, JSON.stringify({ answer: 'ほかの画面の書きかけ' }))
    press('確定する')
    await waitFor(() => expect(screen.queryByRole('form')).toBeNull())
    expect(draft()).toEqual({ answer: 'ほかの画面の書きかけ' })
  })

  it('書きかけを消して閉じても, ほかの画面で書いた続きは消さない', async () => {
    await open([openThemeOf()])
    press('答えを書く')
    write('分かったこと', '初め')
    localStorage.setItem(DRAFT, JSON.stringify({ answer: '初めと長い続き' }))
    press('書きかけを消して閉じる')
    expect(screen.queryByRole('form')).toBeNull()
    expect(draft()).toEqual({ answer: '初めと長い続き' })
  })

  it('見直している途中で前の答えと同じ文に戻っても, 書いている欄を消さない', async () => {
    await open([openThemeOf({ questions: [answered()] })])
    press('答えを見直す')
    const before = openConclusionOf().answer
    write('分かったこと', `${before}と`)
    cleanup()
    // 書きかけがあると, 開き直したときに欄も開いている
    await open([openThemeOf({ questions: [answered()] })])
    write('分かったこと', before)
    expect(screen.getByRole('textbox', { name: '分かったこと' })).toHaveValue(before)
  })

  it('数の表の欄で Enter を押しても, 途中の表で確定しない', async () => {
    await open([openThemeOf()])
    press('答えを書く')
    press('数の表を足す')
    // 既定の動き (欄のある form を送る) を止めなければ真
    const enter = (name: string) =>
      fireEvent.keyDown(screen.getByRole('textbox', { name }), { key: 'Enter' })
    expect(enter('1 行目の値')).toBe(false)
    expect(enter('単位')).toBe(false)
    // 何行も書ける欄では, 改行できる
    expect(enter('どうやって測ったか')).toBe(true)
  })

  it('引き継ぐ元が残っていなければ, 次の問いは問いだけを足す', async () => {
    const none = { source: null, start: null }
    const saved = openThemeOf({
      revision: 'r2',
      questions: [answered(none), following(none)],
    })
    const { sent, actions } = await open([openThemeOf({ questions: [answered(none)] })], {
      [ANSWER]: [[201, { theme: saved, question: FIRST, next_question: SECOND }]],
    })
    press('次の問いへ進む')
    write('次の問い', 'なぜ駅前だけ多いか')
    // 選んでいなければ問題を作る問い方でも, 作れないので作らない
    fireEvent.click(screen.getByRole('radio', { name: '使ってよいか' }))
    expect(screen.queryByRole('radio', { name: '問題を作って進む' })).toBeNull()
    press('次の問いを足す')
    await waitFor(() => expect(cards()).toHaveLength(2))
    expect(sent).toHaveLength(1)
    expect(actions.onMade).not.toHaveBeenCalled()
  })

  it('問題を作っている間にほかの画面へ移ったら, できても引き戻さない', async () => {
    let reply: (answer: Answer) => void = () => {}
    const { sent, actions } = await open([openThemeOf({ questions: [answered(), following()] })], {
      [MAKE]: [new Promise<Answer>((resolve) => (reply = resolve))],
    })
    press('この問いの問題を作る')
    await waitFor(() => expect(sent).toHaveLength(1))
    cleanup()
    await act(async () => reply([201, madeOf()]))
    expect(actions.onMade).not.toHaveBeenCalled()
  })

  it('足りない欄があれば送らず, 欄のすぐ下に何を書けばよいかを出す', async () => {
    const { sent } = await open([openThemeOf()])
    press('答えを書く')
    write('次の問い', 'どの店にするか')
    fireEvent.click(screen.getByRole('radio', { name: 'どれにするか' }))
    press('確定して次の問いへ進む')
    expect(screen.getAllByTestId('field-error').map((item) => item.textContent)).toEqual([
      '分かったことを書いてください。',
      '比べるものを 1 行に 1 つ書いてください。',
    ])
    await waitFor(() => expect(screen.getByRole('textbox', { name: '分かったこと' })).toHaveFocus())
    expect(sent).toHaveLength(0)
  })

  it('送っている間は, もう一度押しても 2 度送らない', async () => {
    let reply: (answer: Answer) => void = () => {}
    const { sent } = await open([openThemeOf()], {
      [ANSWER]: [new Promise<Answer>((resolve) => (reply = resolve))],
    })
    press('答えを書く')
    write('分かったこと', '駅前の店で 12 回あった。')
    const form = screen.getByRole('form')
    fireEvent.submit(form)
    fireEvent.submit(form)
    expect(screen.getByRole('button', { name: '確定しています。' })).toBeDisabled()
    // 送っている間に書いた文は送られないので, 書けないようにする
    expect(screen.getByRole('textbox', { name: '分かったこと' })).toBeDisabled()
    const saved = openThemeOf({ revision: 'r2', questions: [answered()] })
    await act(async () => reply([201, { theme: saved, question: FIRST, next_question: null }]))
    expect(sent).toHaveLength(1)
  })

  it('断られたら理由を出し, 書いた文を残す', async () => {
    await open([openThemeOf()], { [ANSWER]: [[400, { detail: '数の表の行が多すぎます。' }]] })
    press('答えを書く')
    write('分かったこと', '駅前の店で 12 回あった。')
    press('確定する')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('確定できませんでした。数の表の行が多すぎます。')
    expect(alert).toHaveTextContent('書いた文は、このブラウザに残っています。')
    expect(screen.getByRole('textbox', { name: '分かったこと' })).toHaveValue(
      '駅前の店で 12 回あった。',
    )
    expect(draft()).toEqual({ answer: '駅前の店で 12 回あった。' })
  })

  it.each([
    ['断られた', 400, [openThemeOf()]],
    ['ほかの画面で直されていた', 409, [openThemeOf(), openThemeOf({ revision: 'r2' })]],
  ] as const)(
    '%sとき, 描き直しが次の描画に間に合わなくても, 知らせへ focus を移す',
    async (...item) => {
      const [, status, themes] = item
      drawFirst()
      await open([...themes], { [ANSWER]: [[status, { detail: '確定できません。' }]] })
      press('答えを書く')
      write('分かったこと', '駅前の店で 12 回あった。')
      press('確定する')
      const alert = await screen.findByRole('alert')
      expect(alert.parentElement).toHaveFocus()
    },
  )

  it('ほかの画面で答えが確定されていたら知らせ, 触っていない欄も自分の値のまま残す', async () => {
    const other = openConclusionOf({
      answer: 'ほかの画面の答え',
      evidence: [numbersOf()],
      limits: [...LIMITS, '相手の限界'],
    })
    const now = openThemeOf({ revision: 'r2', questions: [openOf({ conclusions: [other] })] })
    const { sent } = await open([openThemeOf(), now], {
      [ANSWER]: [[409, { detail: '直されています。' }]],
    })
    press('答えを書く')
    write('分かったこと', '自分の答え')
    press('確定する')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('この画面を開いた後に、変わった所があります。')
    expect(alert).toHaveTextContent('この問いの答えは、「ほかの画面の答え」で確定されました。')
    expect(screen.getByRole('textbox', { name: '分かったこと' })).toHaveValue('自分の答え')
    // 相手の限界と数の表を, 自分の答えに混ぜない
    expect(screen.queryByRole('textbox', { name: '限界 1' })).toBeNull()
    expect(screen.queryByRole('textbox', { name: '何の数か' })).toBeNull()
    press('確定する')
    await waitFor(() => expect(sent).toHaveLength(2))
    expect(sent[1]!.body).toMatchObject({
      revision: 'r2',
      conclusion: { answer: '自分の答え', evidence: [], limits: [] },
    })
  })

  it('返事が届かなかっただけなら, 同じ答えを 2 度残さずに, 問題を作る続きだけを行う', async () => {
    const mine = openConclusionOf({ answer: '駅前の店で 12 回あった。', limits: [] })
    const now = openThemeOf({
      revision: 'r2',
      questions: [openOf({ conclusions: [mine] }), following()],
    })
    const { sent, actions } = await open([openThemeOf(), now], {
      [ANSWER]: [[409, { detail: '直されています。' }]],
      [MAKE]: [[201, madeOf()]],
    })
    press('答えを書く')
    write('分かったこと', '駅前の店で 12 回あった。')
    write('次の問い', 'なぜ駅前だけ多いか')
    fireEvent.click(screen.getByRole('radio', { name: '問題を作って進む' }))
    press('確定して次の問いへ進む')
    await waitFor(() => expect(actions.onMade).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent.at(-1)!.body).toEqual({ revision: 'r2' })
    expect(draft()).toBeNull()
  })

  it('続きの次の問いにもう問題があれば, 作らずにその問題を開く', async () => {
    const mine = openConclusionOf({ limits: [] })
    const problem = { id: NEXT_PROBLEM, name: 'なぜ駅前だけ多いか', missing: false }
    const now = openThemeOf({
      revision: 'r2',
      questions: [openOf({ conclusions: [mine] }), following({ problem })],
    })
    const { sent, actions } = await open([openThemeOf(), now], {
      [ANSWER]: [[409, { detail: '直されています。' }]],
    })
    press('答えを書く')
    write('分かったこと', openConclusionOf().answer)
    write('次の問い', 'なぜ駅前だけ多いか')
    fireEvent.click(screen.getByRole('radio', { name: '問題を作って進む' }))
    press('確定して次の問いへ進む')
    await waitFor(() => expect(actions.onMade).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent).toHaveLength(1)
  })

  it('問題を作れず, 読み直しもできなければ, 残せた答えを出して理由を伝える', async () => {
    const saved = openThemeOf({ revision: 'r2', questions: [answered(), following()] })
    const { actions } = await open([openThemeOf()], {
      [`GET /themes/${THEME}`]: [
        [200, openThemeOf()],
        [500, { detail: '読めません。' }],
      ],
      [ANSWER]: [[201, { theme: saved, question: FIRST, next_question: SECOND }]],
      [MAKE]: [[502, { detail: '問題の設定の段階が答えません。' }]],
    })
    press('答えを書く')
    write('分かったこと', openConclusionOf().answer)
    write('次の問い', 'なぜ駅前だけ多いか')
    fireEvent.click(screen.getByRole('radio', { name: '問題を作って進む' }))
    press('確定して次の問いへ進む')
    expect(await screen.findByRole('alert')).toHaveTextContent(
      '答えと次の問いは残しました。問題は、まだ作れていません。',
    )
    expect(cards()).toHaveLength(2)
    expect(cards()[0]).toHaveTextContent(openConclusionOf().answer)
    expect(actions.onMade).not.toHaveBeenCalled()
  })

  it('ほかの画面で問題が作られていたら, 書いた文をカードに残し, 問題のページで確定してもらう', async () => {
    const problem = { id: NEXT_PROBLEM, name: '需要', missing: false }
    const now = openThemeOf({ revision: 'r2', questions: [openOf({ problem })] })
    await open([openThemeOf(), now], { [ANSWER]: [[409, { detail: '問題が付いています。' }]] })
    press('答えを書く')
    write('分かったこと', '自分の答え')
    press('確定する')
    expect(await screen.findByRole('alert')).toHaveTextContent(
      '答えは、その問題のページで確定してください。',
    )
    expect(screen.queryByRole('form')).toBeNull()
    expect(screen.getByTestId('left-draft')).toHaveTextContent('自分の答え')
    press('書きかけを消す')
    expect(screen.queryByTestId('left-draft')).toBeNull()
    expect(draft()).toBeNull()
  })

  it('問題が付いた後に残った書きかけを消しても, ほかの画面で書いた続きは消さない', async () => {
    localStorage.setItem(DRAFT, JSON.stringify({ answer: '初め' }))
    const problem = { id: NEXT_PROBLEM, name: '需要', missing: false }
    await open([openThemeOf({ questions: [openOf({ problem })] })])
    localStorage.setItem(DRAFT, JSON.stringify({ answer: '初めと長い続き' }))
    press('書きかけを消す')
    expect(screen.queryByTestId('left-draft')).toBeNull()
    expect(draft()).toEqual({ answer: '初めと長い続き' })
  })
})
