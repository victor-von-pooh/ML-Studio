import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { AnswerPage, type AnswerActions } from './Answer'
import { readDraft, type AnswerSource, type Answered } from './lib/answer'
import { resetScreenNames } from './lib/names'
import type { Question, Theme } from './lib/themes'
import { ThemePage, type ThemeActions } from './ThemePage'
import { stubAnswers, stubStudio, type Answer } from './test/themeFetch'
import {
  FIRST,
  NEXT_PROBLEM,
  NO_OTHERS,
  OTHER,
  PROBLEM,
  SECOND,
  THEME,
  THIRD,
  backChoiceOf,
  conclusionOf,
  evaluationOf,
  firstOf,
  newChoiceOf,
  openConclusionOf,
  openOf,
  openThemeOf,
  returnedOf,
  secondOf,
  sourceOf,
  switchedOf,
  switchedThemeOf,
  takenOf,
  themeOf,
} from './test/themes'

// 次の問いで何を測るかを選ぶ欄と, 測るものが替わった問いの出し方. 答えの画面, テーマの画面の「次の問いを足す」,
// 問題を付けずに答える欄の 3 か所で確かめる

const URL = `/problems/${PROBLEM}/answer`
const OPENED = '次の問いの測り方'
const SAME = 'この問いと同じ'
const NEW = '別のものを測る'
const BACK = '「需要」の評価に戻す'
const UNDECIDED = '何で測るかは、まだ決まっていません。次の問いの答えを決めるときに決めます。'
const RESET = '選んでいた測り方はもう使えないので、この問いと同じに戻しました。'

const answered = (changed: Partial<Answered> = {}): Answered => ({
  theme: themeOf(),
  question: FIRST,
  next: { question: SECOND, problem: NEXT_PROBLEM },
  failure: null,
  ...changed,
})

/** 答えを確定した 1 つ目の問いの, 答えの画面の元の値 */
const firstSource = (theme: Partial<Theme> = {}): AnswerSource =>
  sourceOf({ theme: themeOf({ questions: [firstOf()], ...theme }), question: FIRST, keeps: true })

/** 1 つ目と別のものを測って答えた, 2 つ目の問いの, 答えの画面の元の値 */
const secondSource = (choices = [newChoiceOf(), backOf()], theme: Partial<Theme> = {}) => {
  const before = { id: NEXT_PROBLEM, name: '前の需要', missing: false }
  return sourceOf({
    theme: switchedThemeOf({
      questions: [
        firstOf({ problem: before }),
        switchedOf({
          problem: { id: PROBLEM, name: '需要', missing: false },
          next_choices: choices,
        }),
      ],
      ...theme,
    }),
    question: SECOND,
    keeps: true,
  })
}

/** 前の問題「前の需要」で作ったモデルと比べる, 1 つ目の評価に戻る次の問い */
const backOf = () =>
  backChoiceOf({
    source: { question: FIRST, problem: { id: NEXT_PROBLEM, name: '前の需要', missing: false } },
  })

function answerActions() {
  return {
    onOpenStage: vi.fn<AnswerActions['onOpenStage']>(),
    onOpenProblem: vi.fn<AnswerActions['onOpenProblem']>(),
    onOpenTheme: vi.fn<AnswerActions['onOpenTheme']>(),
    onOpenAnswer: vi.fn<AnswerActions['onOpenAnswer']>(),
    onNext: vi.fn<AnswerActions['onNext']>(),
    onLeave: vi.fn<AnswerActions['onLeave']>(),
  }
}

/** 答えの画面を出す (応答は, 呼ぶ前に決めておく) */
async function showAnswer() {
  const actions = answerActions()
  const view = render(<AnswerPage project={PROBLEM} {...actions} />)
  await screen.findByRole('heading', { level: 1 })
  return { actions, ...view }
}

async function openAnswer(
  sources: AnswerSource[],
  posts: (Answer | Promise<Answer>)[] = [[201, answered()]],
) {
  const sent = stubStudio({
    [`GET ${URL}`]: sources.map((source): Answer => [200, source]),
    [`POST ${URL}`]: posts,
  })
  return { sent, ...(await showAnswer()) }
}

async function openTheme(
  themes: Theme[],
  replies: Record<string, (Answer | Promise<Answer>)[]> = {},
) {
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

const write = (name: string, value: string) =>
  fireEvent.change(screen.getByRole('textbox', { name }), { target: { value } })
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const change = () => press('測り方を替える')
const choose = (name: string) => fireEvent.click(screen.getByRole('radio', { name }))
const field = () => screen.getByRole('group', { name: OPENED })
const labels = () =>
  within(field())
    .getAllByRole('radio')
    .map((item) => item.closest('label')?.textContent)
const isUntouched = () =>
  screen.queryByRole('button', { name: '測り方を替える' }) === null &&
  screen.queryByRole('group', { name: OPENED }) === null
const cards = () => screen.getAllByTestId('theme-question')

beforeEach(() => localStorage.clear())
afterEach(() => {
  vi.unstubAllGlobals()
  resetScreenNames()
})

describe('答えを決める画面で, 次の問いの測り方を選ぶ', () => {
  it('初めての答えでも, 次の問いを書いたときだけ, 別のものを測ると選べる', async () => {
    const theme = themeOf({ questions: [firstOf()] })
    const { sent, actions } = await openAnswer([sourceOf()], [[201, answered({ theme })]])
    expect(isUntouched()).toBe(true)
    expect(document.body).not.toHaveTextContent('測り方')
    write('次の問い', '来る人の数も当たるか')
    expect(screen.getByText('次の問いも、この問いと同じ測り方にします。')).toBeInTheDocument()
    change()
    // 前に使ったものはまだ無いので, 戻る先は並ばない
    expect(labels()).toEqual([SAME, NEW])
    expect(field()).toHaveAccessibleDescription('測る項目と、評価に使うデータを替えません。')
    choose(NEW)
    expect(screen.getByText(/^今の問題の設定、データ、/)).toBeInTheDocument()
    expect(document.body).not.toHaveTextContent('テーマ')
    write('線', '0.5')
    expect(field()).toHaveAccessibleDescription(/この問いの線は引き継ぎません。$/)
    press('確定して次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent[0]!.body).toMatchObject({
      goal: '売り切れを減らす',
      question: { line: 0.5 },
      next_question: { line: null, evaluation_choice: 'new' },
    })
  })

  it('問題の無い問いから始めたテーマでも, 初めて測るものを決める答えから選べる', async () => {
    const made = openOf({ problem: { id: PROBLEM, name: '需要', missing: false }, start: null })
    await openAnswer([sourceOf({ theme: openThemeOf({ questions: [made] }), question: FIRST })])
    expect(isUntouched()).toBe(true)
    write('次の問い', '次')
    // この答えで何で測るかが決まるので, まだ決まっていないとは出さない
    expect(screen.getByText('次の問いも、この問いと同じ測り方にします。')).toBeInTheDocument()
    change()
    expect(labels()).toEqual([SAME, NEW])
    expect(screen.queryByText(RESET)).toBeNull()
  })

  it('初めての答えの返事が届かなくても, 選んだもののまま, 送った次の問いへ進む', async () => {
    const store = stubAnswers()
    const { actions } = await showAnswer()
    write('次の問い', '次')
    change()
    choose(NEW)
    store.silent = true
    press('確定して次の問いへ進む')
    await screen.findByText(/返事がありません/)
    press('確定して次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM))
    const added = store.source.theme!.questions.slice(1)
    expect(added).toEqual([expect.objectContaining({ text: '次', evaluation_choice: 'new' })])
  })

  it('測り方を替えると, 線を引き継ぐとも, 書いた項目を次の問いで比べられないとも出さない', async () => {
    const accuracy = { name: 'accuracy', better: 'higher', label: 'accuracy', note: null } as const
    await openAnswer([sourceOf({ metrics: [accuracy] })])
    write('線', '0.5')
    const line = '次の問いにも、この線を引き継ぎます。'
    const unmeasured = '書いた項目は自動では測れないので、線に届いたかを確かめられません。'
    const both = `${unmeasured}次の問いで、前のモデルと同じ行で比べることもできません。`
    for (const text of [line, both]) expect(screen.getByText(text)).toBeInTheDocument()
    write('次の問い', '次')
    change()
    choose(NEW)
    expect(screen.queryByText(line)).toBeNull()
    expect(screen.getByRole('textbox', { name: '線' })).not.toHaveAccessibleDescription()
    expect(screen.getByText(unmeasured)).toBeInTheDocument()
    // 次の問いを消せば, 測り方も替えない
    write('次の問い', '')
    for (const text of [line, both]) expect(screen.getByText(text)).toBeInTheDocument()
  })

  it('測り方を替えると, 次の問いでも同じクラスで比べるとは出さない', async () => {
    const classes = [
      { value: '1', name: 'きず' },
      { value: '2', name: '2' },
    ]
    const iou = { name: 'iou', better: 'higher', label: 'IoU', note: null, classes } as const
    const { draft } = sourceOf()
    const metric = { name: 'iou', better: 'higher', positive: classes[0]! } as const
    const evaluation = { ...draft.evaluation, metric }
    await openAnswer([sourceOf({ metrics: [{ ...iou }], draft: { ...draft, evaluation } })])
    const chosen = screen.getByRole('combobox', { name: '測るクラス' })
    const hint = 'モデルが塗り分けた所と正解の領域との重なりを、選んだクラスだけで測ります。'
    expect(chosen).toHaveAccessibleDescription(`${hint}次の問いでも、同じクラスで比べます。`)
    write('次の問い', '次')
    change()
    choose(NEW)
    expect(chosen).toHaveAccessibleDescription(hint)
  })

  it('次の問いを書くと 1 行だけを出し, 替えなければ送る中身も変わらない', async () => {
    const { sent, actions } = await openAnswer([firstSource()])
    expect(isUntouched()).toBe(true)
    write('次の問い', '天気を足すと誤差が下がるか')
    expect(screen.getByText('次の問いも、この問いと同じ測り方にします。')).toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: NEW })).toBeNull()
    press('次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent[0]!.body!.next_question).toEqual({
      text: '天気を足すと誤差が下がるか',
      kind: 'usable',
      line: 0.5,
      margin: null,
      compare: [],
    })
  })

  it('別のものを測ると選ぶと, 前のモデルとは比べないことと線を引き継がないことを出して送る', async () => {
    const { sent, actions } = await openAnswer([firstSource()])
    write('次の問い', '来る人の数も当たるか')
    change()
    // 評価が 1 つなら, 戻る先は無い. 押したボタンは消えるので, 選んでいるものへ focus が移る
    expect(labels()).toEqual([SAME, NEW])
    expect(screen.getByRole('radio', { name: SAME })).toHaveFocus()
    expect(field()).toHaveAccessibleDescription('測る項目と、評価に使うデータを替えません。')
    choose(NEW)
    expect(field()).toHaveAccessibleDescription(
      '前のモデルとは比べません。何で測るかは、次の問いの答えを決めるときに決めます。この問いの線は引き継ぎません。',
    )
    // 引き継ぐ問題は変わらない
    expect(screen.getByText(/^今の問題の設定、データ、/)).toBeInTheDocument()
    choose('どうなっているか')
    expect(field()).not.toHaveAccessibleDescription(/線は引き継ぎません/)
    choose('使ってよいか')
    press('次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent[0]!.body!.next_question).toMatchObject({ line: null, evaluation_choice: 'new' })
    expect(readDraft(PROBLEM).touched).toEqual({})
  })

  it('選び直して同じに戻すと, 欄を開いたまま, 選んでいないときと同じ中身を送る', async () => {
    const { sent } = await openAnswer([firstSource()])
    write('次の問い', '次')
    change()
    choose(NEW)
    choose(SAME)
    expect(screen.getByRole('radio', { name: SAME })).toBeChecked()
    press('次の問いへ進む')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body!.next_question).toMatchObject({ line: 0.5 })
    expect(sent[0]!.body!.next_question).not.toHaveProperty('evaluation_choice')
  })

  it('評価が 2 つ以上あれば, 前に使ったものの名前で戻れ, 比べる相手と引き継ぐ問題を出す', async () => {
    const { sent } = await openAnswer([secondSource()])
    write('次の問い', '天気を足すと誤差が下がるか')
    change()
    expect(labels()).toEqual([SAME, NEW, BACK])
    choose(BACK)
    expect(field()).toHaveAccessibleDescription(
      /^「需要」の評価で測り、1 つ目の問いのモデルと比べます。/,
    )
    expect(
      screen.getByText(
        /^前の問題「前の需要」の設定、.+今の問題で変えたデータや設定は引き継ぎません。$/,
      ),
    ).toBeInTheDocument()
    press('次の問いへ進む')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body!.next_question).toMatchObject({
      line: null,
      evaluation_choice: evaluationOf().id,
    })
  })

  it('気にしない差の範囲も, 測り方を替えたら引き継がない', async () => {
    const question = firstOf({ kind: 'choose', line: null, margin: 0.1, compare: ['A', 'B'] })
    const { sent } = await openAnswer([firstSource({ questions: [question] })])
    write('次の問い', '次')
    choose('どれにするか')
    const [, compared] = screen.getAllByRole('textbox', { name: '比べるもの' })
    fireEvent.change(compared!, { target: { value: 'A' } })
    change()
    choose(NEW)
    expect(field()).toHaveAccessibleDescription(/この問いの気にしない差の範囲は引き継ぎません。$/)
    press('確定して次の問いへ進む')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toMatchObject({
      question: { margin: 0.1 },
      next_question: { kind: 'choose', margin: null, evaluation_choice: 'new' },
    })
  })

  it('比べる相手のモデルの問題が消えていれば, 比べられないと出し, 今の問題から始める', async () => {
    const gone = { id: NEXT_PROBLEM, name: null, missing: true }
    const now = { id: PROBLEM, name: '需要', missing: false }
    const { sent } = await openAnswer([
      secondSource([newChoiceOf(), { ...backOf(), source: { question: SECOND, problem: now } }], {
        questions: [firstOf({ problem: gone }), switchedOf({ problem: now })],
      }),
    ])
    write('次の問い', '次')
    change()
    choose(BACK)
    expect(field()).toHaveAccessibleDescription(
      '「需要」の評価で測ります。1 つ目の問いのモデルを作った問題が消されているので、もう比べられません。この問いの線は引き継ぎません。',
    )
    expect(screen.getByText(/^今の問題の設定、データ、/)).toBeInTheDocument()
    expect(screen.queryByText(/今の問題で変えたデータや設定は引き継ぎません/)).toBeNull()
    press('次の問いへ進む')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).not.toHaveProperty('with_problem')
  })

  it('元の問題が今の問題なら, 前の問題と書かない', async () => {
    const now = { id: PROBLEM, name: '需要', missing: false }
    const back = { ...backOf(), source: { question: SECOND, problem: now } }
    await openAnswer([secondSource([newChoiceOf(), back])])
    write('次の問い', '次')
    change()
    choose(BACK)
    expect(screen.getByText(/^今の問題の設定、データ、/)).toBeInTheDocument()
    expect(screen.queryByText(/今の問題で変えたデータや設定は引き継ぎません/)).toBeNull()
  })

  it('戻る先のモデルの問題が残っていなければ, 問いだけを足す', async () => {
    const { sent, actions } = await openAnswer(
      [secondSource([newChoiceOf(), { ...backOf(), source: null, start: null }])],
      [[201, answered({ next: { question: THIRD, problem: null } })]],
    )
    write('次の問い', '次')
    change()
    choose(BACK)
    expect(screen.getByText(/次の問いの問題は作れません。問いだけを足します。/)).toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: '問題を作って進む' })).toBeNull()
    press('次の問いを足す')
    await waitFor(() => expect(actions.onOpenTheme).toHaveBeenCalledWith(THEME))
    expect(sent[0]!.body).toMatchObject({ with_problem: false })
  })

  it('開き直しても選んだものから続けられ, もう選べなければ同じ測り方に戻る', async () => {
    const first = await openAnswer([secondSource()])
    write('次の問い', '次')
    change()
    choose(BACK)
    expect(screen.queryByText(RESET)).toBeNull()
    first.unmount()
    const again = await openAnswer([secondSource()])
    // 選んだものがすぐ分かるように, 欄は開いておく
    expect(screen.getByRole('radio', { name: BACK })).toBeChecked()
    choose(SAME)
    expect(screen.getByRole('radio', { name: SAME })).toBeChecked()
    choose(BACK)
    again.unmount()
    await openAnswer([secondSource([newChoiceOf()])])
    expect(screen.getByRole('button', { name: '測り方を替える' })).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: '次の問い' })).toHaveValue('次')
    // 黙って戻さず, 選び直すまで伝える
    expect(screen.getByText(RESET)).toBeInTheDocument()
    change()
    expect(screen.getByText(RESET)).toBeInTheDocument()
    choose(NEW)
    expect(screen.queryByText(RESET)).toBeNull()
  })

  it('送っている間は選べず, 断られても選んだものを残してやり直せる', async () => {
    let refuse: (reply: Answer) => void = () => {}
    const reply = new Promise<Answer>((resolve) => {
      refuse = resolve
    })
    const { sent, actions } = await openAnswer([firstSource()], [reply, [201, answered()]])
    write('次の問い', '次')
    change()
    choose(NEW)
    press('次の問いへ進む')
    expect(screen.getByRole('radio', { name: SAME })).toBeDisabled()
    await act(async () => refuse([500, { detail: '保存できませんでした。' }]))
    expect(await screen.findByText('保存できませんでした。')).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: NEW })).toBeChecked()
    expect(screen.getByRole('radio', { name: SAME })).toBeEnabled()
    press('次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent.map((item) => item.body!.next_question)).toEqual([
      expect.objectContaining({ evaluation_choice: 'new' }),
      expect.objectContaining({ evaluation_choice: 'new' }),
    ])
  })

  it('送っている間は, 測り方を替える欄を開けない', async () => {
    await openAnswer([firstSource()], [new Promise<Answer>(() => {})])
    write('次の問い', '次')
    expect(screen.getByRole('button', { name: '測り方を替える' })).toBeEnabled()
    press('次の問いへ進む')
    expect(screen.getByRole('button', { name: '測り方を替える' })).toBeDisabled()
  })

  it('返事が届かなかっただけなら, 選んだもののまま, 送った次の問いへ進む', async () => {
    const store = stubAnswers(firstSource())
    const { actions } = await showAnswer()
    write('次の問い', '次')
    change()
    choose(NEW)
    store.silent = true
    press('次の問いへ進む')
    // もう一度押すと, 残っていた次の問いへ進む
    await screen.findByText(/返事がありません/)
    press('次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM))
    const added = store.source.theme!.questions.slice(1)
    expect(added).toEqual([expect.objectContaining({ text: '次', evaluation_choice: 'new' })])
  })

  it('ほかの画面で答えが確定されても, 選んだものは自分のもののまま残す', async () => {
    const now = firstSource({
      revision: 'r2',
      questions: [
        firstOf({
          conclusions: [conclusionOf(), conclusionOf({ version: 2, answer: '相手の答え' })],
        }),
      ],
    })
    const { sent } = await openAnswer([firstSource(), now], [[409, { detail: '変わりました。' }]])
    write('次の問い', '次')
    change()
    choose(NEW)
    press('次の問いへ進む')
    expect(await screen.findByText(/変わった所があります/)).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: NEW })).toBeChecked()
    expect(screen.getByRole('textbox', { name: '次の問い' })).toHaveValue('次')
    expect(sent).toHaveLength(1)
  })

  it('問題を作る間, 戻る先でもう行を取り分けてあれば, 取り分けているとは出さない', async () => {
    const source = secondSource(undefined, {
      evaluations: [takenOf({ name: '「需要」の評価' }), evaluationOf({ id: OTHER })],
    })
    const never = new Promise<Answer>(() => {})
    const first = await openAnswer([{ ...source, sets_aside: true }], [never])
    write('次の問い', '次')
    press('次の問いへ進む')
    expect(screen.getByText(/評価用に取り分けています/)).toBeInTheDocument()
    first.unmount()
    localStorage.clear()
    await openAnswer([{ ...source, sets_aside: true }], [never])
    write('次の問い', '次')
    change()
    choose(BACK)
    press('次の問いへ進む')
    expect(screen.queryByText(/評価用に取り分けています/)).toBeNull()
    expect(screen.getByText(/次の問いの問題を作っています。/)).toBeInTheDocument()
  })

  it('前に使った評価に戻った問いの答えを決めるときも, どの問いのモデルと比べるかを出す', async () => {
    const asked = returnedOf({ problem: { id: PROBLEM, name: '天気を足す', missing: false } })
    const theme = switchedThemeOf({ questions: [firstOf(), switchedOf(), asked] })
    await openAnswer([sourceOf({ theme, question: THIRD })])
    expect(
      screen.getByText(/^2 つ目の問いとは測るものが違うので、.+1 つ目の問いのモデルと比べます。$/),
    ).toBeInTheDocument()
  })

  it('戻った先のモデルの問題が消えていれば, 答えの画面でも, もう比べられないことを出す', async () => {
    const asked = returnedOf({ problem: { id: PROBLEM, name: '天気を足す', missing: false } })
    const gone = firstOf({ problem: { id: 'x', name: null, missing: true } })
    const theme = switchedThemeOf({ questions: [gone, switchedOf(), asked] })
    await openAnswer([sourceOf({ theme, question: THIRD })])
    expect(
      screen.getByText(/1 つ目の問いのモデルを作った問題が消されているので、もう比べられません。$/),
    ).toBeInTheDocument()
  })
})

describe('テーマの画面', () => {
  it('測るものが替わった問いと, 前に使った評価に戻った問いに, 何と比べるかを出す', async () => {
    await openTheme([switchedThemeOf()])
    const [first, second, third] = cards()
    expect(within(first!).queryByTestId('question-switched')).toBeNull()
    expect(within(second!).getByTestId('question-switched')).toHaveTextContent(
      '1 つ目の問いとは測るものが違うので、1 つ目の問いの値とは比べられません。',
    )
    expect(within(third!).getByTestId('question-switched')).toHaveTextContent(
      '2 つ目の問いとは測るものが違うので、2 つ目の問いの値とは比べられません。1 つ目の問いと同じ測り方に戻したので、1 つ目の問いのモデルと比べます。',
    )
    expect(screen.getByText(/違う測り方の値は比べられません。/)).toBeInTheDocument()
  })

  it('戻った先のモデルの問題が消えていれば, もう比べられないことを出す', async () => {
    const gone = firstOf({ problem: { id: PROBLEM, name: null, missing: true } })
    await openTheme([switchedThemeOf({ questions: [gone, switchedOf(), returnedOf()] })])
    expect(within(cards()[2]!).getByTestId('question-switched')).toHaveTextContent(
      '2 つ目の問いとは測るものが違うので、2 つ目の問いの値とは比べられません。1 つ目の問いと同じ測り方に戻しましたが、1 つ目の問いのモデルを作った問題が消されているので、もう比べられません。',
    )
  })

  it('問題を作る間, 取り分ける行は, 元の問題の評価のデータの数え方で伝える', async () => {
    const asked = returnedOf({ problem: null, ...newChoiceOf(), start: backChoiceOf().start })
    const source = newChoiceOf().source
    const [first, second] = switchedThemeOf().evaluations
    const theme = switchedThemeOf({
      // 測るものは 1 つ目の評価に戻るが, 行を取り分ける元は 2 つ目の問いの問題
      evaluations: [first!, { ...first!, id: second!.id, name: second!.name }],
      units: { [first!.id]: '行', [OTHER]: '件' },
      questions: [
        firstOf(),
        switchedOf(),
        { ...asked, source: { question: SECOND, problem: source!.problem } },
      ],
    })
    await openTheme([theme], {
      [`POST /themes/${THEME}/questions/${THIRD}/problem`]: [new Promise<Answer>(() => {})],
    })
    press('この問いの問題を作る')
    expect(
      screen.getByText(/^前のモデルが使っていないデータを、評価用に取り分けています。/),
    ).toBeInTheDocument()
  })

  it('ほかの評価に使う行を除けなかった問いに, その理由を出す', async () => {
    const left =
      '「需要」の評価に使う行のファイルが、消えたか変わっているので、この問題のデータから除けませんでした。評価に使う行が入ったまま学習したモデルは、その評価では正しく比べられません。'
    const none = { evaluation_digest: null, evaluation_rows: null, rest_rows: null }
    const passed = { ...none, excluded_rows: null, reason: null, again: null, ...NO_OTHERS, left }
    await openTheme([
      switchedThemeOf({ questions: [firstOf(), switchedOf({ passed }), returnedOf()] }),
    ])
    const [first, second, third] = cards()
    expect(within(second!).getByTestId('question-left')).toHaveTextContent(left)
    for (const card of [first!, third!])
      expect(within(card).queryByTestId('question-left')).toBeNull()
  })

  it('全ての問いが同じ評価なら, 今までと同じ文だけを出す', async () => {
    await openTheme([themeOf()])
    expect(screen.queryByTestId('question-switched')).toBeNull()
    expect(
      screen.getByText('どの問いも同じ測り方で比べると、答えを順に積み重ねられます。'),
    ).toBeInTheDocument()
  })

  /** 問題が消えた, 答えを確定した 2 つ目の問い (次の問いは, テーマの画面で足す) */
  const lost = switchedOf({
    problem: { id: NEXT_PROBLEM, name: null, missing: true },
    start: { kind: 'carried', evaluation: OTHER },
  })
  const ADD = `POST /themes/${THEME}/questions`

  it('問題の消えた問いから次の問いを足すときも選べ, 断られても選んだものを残す', async () => {
    const theme = switchedThemeOf({ questions: [firstOf(), lost] })
    const { sent } = await openTheme([theme], {
      [ADD]: [
        [400, { detail: '問いを足せませんでした。' }],
        [201, switchedThemeOf({ revision: 'r2' })],
      ],
    })
    press('次の問いを足す')
    const text = screen.getByRole('textbox', { name: '次の問い' })
    fireEvent.change(text, { target: { value: '天気を足すと誤差が下がるか' } })
    expect(text).toHaveAccessibleDescription(
      '線は、この問いと同じ 0.8 にします。足した後に直せます。',
    )
    change()
    choose(BACK)
    expect(text).not.toHaveAccessibleDescription()
    expect(field()).toHaveAccessibleDescription(
      '「需要」の評価で測り、1 つ目の問いのモデルと比べます。この問いの線は引き継ぎません。',
    )
    press('足す')
    expect(await screen.findByText('問いを足せませんでした。')).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: BACK })).toBeChecked()
    press('足す')
    await waitFor(() => expect(cards()).toHaveLength(3))
    expect(sent[1]!.body).toEqual({
      text: '天気を足すと誤差が下がるか',
      kind: 'usable',
      evaluation: null,
      evaluation_choice: evaluationOf().id,
      line: null,
      margin: null,
      compare: [],
      premises: [{ question: SECOND, conclusion: 1 }],
    })
  })
})

describe('テーマの画面で, 問題の消えた問いから次の問いを足す', () => {
  const ADD = `POST /themes/${THEME}/questions`
  const lostOf = (changed: Partial<Question> = {}) =>
    switchedOf({
      problem: { id: NEXT_PROBLEM, name: null, missing: true },
      start: { kind: 'carried', evaluation: OTHER },
      ...changed,
    })
  const openForm = async (question: Question, replies: Record<string, never[] | Answer[]> = {}) => {
    const opened = await openTheme([switchedThemeOf({ questions: [firstOf(), question] })], replies)
    press('次の問いを足す')
    write('次の問い', '次')
    return opened
  }

  it('気にしない差の範囲は, 同じ測り方のときだけ引き継ぐ', async () => {
    const asked = lostOf({ kind: 'choose', line: null, margin: 0.1, compare: ['A', 'B'] })
    const refused: Answer = [400, { detail: '問いを足せませんでした。' }]
    const { sent } = await openForm(asked, { [ADD]: [refused] })
    press('足す')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toMatchObject({ margin: 0.1, evaluation: OTHER })
    await screen.findByText('問いを足せませんでした。')
    change()
    choose(NEW)
    expect(field()).toHaveAccessibleDescription(/この問いの気にしない差の範囲は引き継ぎません。$/)
    press('足す')
    await waitFor(() => expect(sent).toHaveLength(2))
    expect(sent[1]!.body).toMatchObject({ margin: null, evaluation: null })
  })

  it('問題を後で作れるかは, 選んだものの元の問題で決める', async () => {
    const unmakable = /^前の問題が残っていないので、次の問いの問題は作れません。/
    const gone = { ...newChoiceOf(), source: null, start: null }
    await openForm(lostOf({ next_choices: [gone, backChoiceOf()] }))
    const text = screen.getByRole('textbox', { name: '次の問い' })
    expect(text).not.toHaveAccessibleDescription(unmakable)
    change()
    choose(NEW)
    expect(text).toHaveAccessibleDescription(unmakable)
    choose(BACK)
    expect(text).not.toHaveAccessibleDescription()
  })

  it('送っている間は, 開くことも選ぶこともできない', async () => {
    const never = new Promise<Answer>(() => {})
    await openTheme([switchedThemeOf({ questions: [firstOf(), lostOf()] })], { [ADD]: [never] })
    press('次の問いを足す')
    write('次の問い', '次')
    change()
    choose(NEW)
    press('足す')
    for (const name of [SAME, NEW, BACK]) expect(screen.getByRole('radio', { name })).toBeDisabled()
  })

  it('読み直して選んだものが無くなっていれば, 戻したことを出し, 同じ測り方で送る', async () => {
    const themes = [undefined, [newChoiceOf()]].map((choices, index) =>
      switchedThemeOf({
        revision: `r${index}`,
        questions: [firstOf(), lostOf(choices === undefined ? {} : { next_choices: choices })],
      }),
    )
    const { sent } = await openTheme(themes, { [ADD]: [[409, { detail: '変わりました。' }]] })
    press('次の問いを足す')
    write('次の問い', '次')
    change()
    choose(BACK)
    press('足す')
    expect(await screen.findByText(RESET)).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: SAME })).toBeChecked()
    press('足す')
    await waitFor(() => expect(sent).toHaveLength(2))
    expect(sent[1]!.body).toMatchObject({ evaluation: OTHER, line: 0.8 })
    expect(sent[1]!.body).not.toHaveProperty('evaluation_choice')
  })
})

describe('問題を付けずに答える欄', () => {
  const ANSWER = `POST /themes/${THEME}/questions/${SECOND}/answer`
  /** 1 つ目の問いの答えの後に, モデルを作らずに答える 2 つ目の問い */
  const asked = (changed: Partial<Question> = {}) =>
    openOf({
      id: SECOND,
      text: 'なぜ雨の日に外れるか',
      line: 0.5,
      premises: [{ question: FIRST, conclusion: 1 }],
      compares_with: FIRST,
      source: newChoiceOf().source,
      start: { kind: 'carried', evaluation: evaluationOf().id },
      next_choices: [newChoiceOf()],
      conclusions: [openConclusionOf()],
      ...changed,
    })
  const themeWith = (question: Question, changed: Partial<Theme> = {}) =>
    themeOf({ questions: [firstOf(), question], ...changed })

  it('選んだものを送り, 書きかけから開き直しても, 相手の答えと混ざらない', async () => {
    await openTheme([themeWith(asked())])
    press('次の問いへ進む')
    write('次の問い', '来る人の数も当たるか')
    choose('使ってよいか')
    change()
    choose(NEW)
    expect(field()).toHaveAccessibleDescription(/この問いの線は引き継ぎません。$/)
    cleanup()
    // 閉じている間に, ほかの画面で答えが確定された
    const theirs = asked({
      conclusions: [openConclusionOf(), openConclusionOf({ version: 2, answer: '相手の答え' })],
    })
    const now = themeWith(theirs, { revision: 'r2' })
    const { sent } = await openTheme([now], {
      [ANSWER]: [[201, { theme: now, question: SECOND, next_question: null }]],
    })
    expect(screen.getByRole('radio', { name: NEW })).toBeChecked()
    choose('問いだけを足す')
    press('次の問いを足す')
    await waitFor(() => expect(sent).toHaveLength(1))
    // 答えは送らないので, 相手の答えはそのまま残る
    expect(sent[0]!.body).toMatchObject({
      conclusion: null,
      next_question: { text: '来る人の数も当たるか', line: null, evaluation_choice: 'new' },
    })
  })

  it('別のものを測ると決めた後の問いでは, まだ決まっていないことと, 戻る先だけを出す', async () => {
    const question = asked({
      evaluation_choice: 'new',
      compares_with: null,
      switched_from: FIRST,
      start: { kind: 'carried', evaluation: null },
      next_choices: [backChoiceOf()],
    })
    await openTheme([themeWith(question)])
    press('次の問いへ進む')
    write('次の問い', '次')
    // 開く前も, 決まっていないものを「同じ」とは言わない
    expect(screen.getByText(UNDECIDED)).toBeInTheDocument()
    expect(screen.queryByText('次の問いも、この問いと同じ測り方にします。')).toBeNull()
    change()
    expect(labels()).toEqual([SAME, '売り場の誤差に戻す'])
    expect(field()).toHaveAccessibleDescription(/^何で測るかは、まだ決まっていません。/)
    expect(screen.queryByTestId('question-switched')).toBeNull()
  })

  it('何も測っていない問いに答えた後は, ほかの問いに評価があっても, まだ決まっていないと出す', async () => {
    const first = asked({
      id: FIRST,
      premises: [],
      compares_with: null,
      source: null,
      start: { kind: 'blank', evaluation: null },
      next_choices: [backChoiceOf({ compares_with: null })],
    })
    await openTheme([themeOf({ questions: [first, secondOf({ compares_with: null })] })])
    press('答えを見直す')
    write('次の問い', '次')
    expect(screen.getByText(UNDECIDED)).toBeInTheDocument()
    change()
    expect(field()).toHaveAccessibleDescription(UNDECIDED)
  })

  it('問いを引き継いで測るものが決まっていれば, 今までどおり同じ測り方と出す', async () => {
    await openTheme([themeWith(asked())])
    press('次の問いへ進む')
    write('次の問い', '次')
    expect(screen.getByText('次の問いも、この問いと同じ測り方にします。')).toBeInTheDocument()
  })

  it('選んだものに合わせて, 引き継ぐ問題を出し, 作れなければ問いだけを足す', async () => {
    const other = { id: '444444444444', name: '来る人の数', missing: false }
    const question = asked({
      next_choices: [
        { ...newChoiceOf(), source: null, start: null },
        backChoiceOf({ choice: OTHER, source: { question: null, problem: other } }),
      ],
    })
    await openTheme([
      themeWith(question, {
        evaluations: [evaluationOf(), evaluationOf({ id: OTHER, name: '客数' })],
      }),
    ])
    press('次の問いへ進む')
    write('次の問い', '次')
    choose('問題を作って進む')
    expect(screen.getByText(/^前の問題「需要」の設定、/)).toBeInTheDocument()
    change()
    choose('客数に戻す')
    expect(screen.getByText(/^前の問題「来る人の数」の設定、/)).toBeInTheDocument()
    choose(NEW)
    expect(screen.getByText(/次の問いの問題は作れません。問いだけを足します。/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '次の問いを足す' })).toBeInTheDocument()
  })

  it('選んでいたものがもう無ければ, 戻したことを出す', async () => {
    await openTheme([themeWith(asked())])
    press('次の問いへ進む')
    write('次の問い', '次')
    change()
    choose(NEW)
    cleanup()
    await openTheme([themeWith(asked({ next_choices: [backChoiceOf()] }))])
    expect(screen.getByText(RESET)).toBeInTheDocument()
  })

  it('返事が届かずに足されていた問いに問題を作った後, 同じ文を次の問いの欄に出さない', async () => {
    await openTheme([themeWith(asked())])
    press('次の問いへ進む')
    write('次の問い', '次')
    cleanup()
    // 問題を作った問いには, 選んだもの (この問いと同じ) の代わりに, 引き継いだ評価が付く
    const added = secondOf({
      id: THIRD,
      text: '次',
      evaluation: evaluationOf().id,
      premises: [{ question: SECOND, conclusion: 1 }],
    })
    await openTheme([themeOf({ questions: [firstOf(), asked(), added] })])
    expect(screen.queryByRole('textbox', { name: '次の問い' })).toBeNull()
  })
})
