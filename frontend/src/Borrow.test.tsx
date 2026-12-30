import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { AnswerPage, type AnswerActions } from './Answer'
import {
  answerBody,
  initialForm,
  readDraft,
  type AnswerSource,
  type Answered,
  type Lent,
} from './lib/answer'
import { resetScreenNames } from './lib/names'
import type { Borrowed, Question } from './lib/themes'
import { ThemePage, type ThemeActions } from './ThemePage'
import { stubAnswers, stubStudio, type Answer } from './test/themeFetch'
import {
  FIRST,
  NEXT_PROBLEM,
  PROBLEM,
  SECOND,
  THEME,
  conclusionOf,
  firstOf,
  secondOf,
  sourceOf,
  themeOf,
} from './test/themes'

// 前の問いで選んだモデルを, 次の「使ってよいか」の問いで作り直さずに使うテスト

const URL = `/problems/${PROBLEM}/answer`
const [BORROW, MAKE, ADD] = [
  '選んだモデルをそのまま使う',
  '問題を作って進む',
  '問いだけを足す',
] as const

/** まだ答えていない「どれにするか」の問いの, 答えの画面の元の値 */
const choosing = (changed: Partial<AnswerSource> = {}, question: Partial<Question> = {}) =>
  sourceOf({
    theme: themeOf({
      revision: 'r0',
      questions: [
        firstOf({ kind: 'choose', compare: ['新しいモデル'], conclusions: [], ...question }),
      ],
    }),
    question: FIRST,
    verdicts: [],
    lends: true,
    ...changed,
  })

/** 前の問いで選んだモデル */
const lentOf = (changed: Partial<Lent> = {}): Lent => ({
  problem: { id: '444444444444', name: '列を足す' },
  question: { id: SECOND, text: 'どちらが良いか' },
  bundle: { id: 'b', name: '2 つの列' },
  result: 'r2',
  count: 2,
  ...changed,
})

/** 前の問いで選んだモデルを測っている, 答えの画面の元の値 */
const borrowing = (changed: Partial<AnswerSource> = {}, question: Partial<Question> = {}) =>
  sourceOf({
    theme: themeOf({ questions: [firstOf({ borrows: true, conclusions: [], ...question })] }),
    question: FIRST,
    lent: lentOf(),
    ...changed,
  })

/** 画面を出して, 読み終えるまで待つ */
async function show() {
  const actions = {
    onOpenStage: vi.fn<AnswerActions['onOpenStage']>(),
    onOpenProblem: vi.fn<AnswerActions['onOpenProblem']>(),
    onOpenTheme: vi.fn<AnswerActions['onOpenTheme']>(),
    onOpenAnswer: vi.fn<AnswerActions['onOpenAnswer']>(),
    onNext: vi.fn<AnswerActions['onNext']>(),
    onLeave: vi.fn<AnswerActions['onLeave']>(),
  }
  render(<AnswerPage project={PROBLEM} {...actions} />)
  await screen.findByRole('heading', { level: 1 })
  return actions
}

/** 応答を決めて, 答えの画面を出す */
async function open(source: AnswerSource, borrows = false) {
  const answered: Answered = {
    theme: themeOf(),
    question: FIRST,
    next: { question: SECOND, problem: NEXT_PROBLEM, borrows },
    failure: null,
  }
  const sent = stubStudio({
    [`GET ${URL}`]: [[200, source]],
    [`POST ${URL}`]: [[201, answered]],
  })
  return { sent, actions: await show() }
}

const write = (name: string, value: string) =>
  fireEvent.change(screen.getByRole('textbox', { name }), { target: { value } })
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const choose = (name: string, group: string) =>
  fireEvent.click(within(screen.getByRole('group', { name: group })).getByRole('radio', { name }))
const ways = () =>
  within(screen.getByRole('group', { name: '次の問いの進め方' }))
    .getAllByRole('radio')
    .map((item) => [item.closest('label')!.textContent, (item as HTMLInputElement).checked])

beforeEach(() => localStorage.clear())
afterEach(() => {
  vi.unstubAllGlobals()
  resetScreenNames()
})

describe('選んだモデルを次の問いでそのまま使う', () => {
  it('初めから選んであり, 確定すると, 問題の設定でなく答えの画面を開く', async () => {
    const source = choosing()
    const { sent, actions } = await open(source, true)
    // 次の問いを書くまでは, 進み方を聞かず, 送る内容にも入れない
    expect(answerBody(source, initialForm(source))).not.toHaveProperty('borrows')
    expect(screen.queryByRole('radio', { name: BORROW })).toBeNull()
    write('次の問い', '使ってよいか')
    expect(ways()).toEqual([
      [BORROW, true],
      [MAKE, false],
      [ADD, false],
    ])
    expect(screen.getByRole('group', { name: '次の問いの進め方' })).toHaveAccessibleDescription(
      '選んだモデルを作り直さずに、同じ評価用の行で測って答えます。確定すると、続けて答えの画面を開きます。モデルを作り直したくなったら、その画面から進めます。',
    )
    press('確定して次の問いへ進む')
    await waitFor(() => expect(actions.onOpenAnswer).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(actions.onNext).not.toHaveBeenCalled()
    expect(sent[0]!.body).toMatchObject({ borrows: true, next_question: { kind: 'usable' } })
    expect(sent[0]!.body).not.toHaveProperty('with_problem')
  })

  it('外すと, 今までと同じに, 作った問題の設定を開く', async () => {
    const { sent, actions } = await open(choosing())
    write('次の問い', '使ってよいか')
    choose(MAKE, '次の問いの進め方')
    expect(readDraft(PROBLEM).touched.nextWay).toBe('problem')
    press('確定して次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(actions.onOpenAnswer).not.toHaveBeenCalled()
    expect(sent[0]!.body).not.toHaveProperty('borrows')
  })

  it('次の問い方が「使ってよいか」でなければ選択肢を出さず, 戻すと元の選び方に戻る', async () => {
    const { sent } = await open(choosing())
    write('次の問い', '次')
    for (const kind of ['どれにするか', 'どうなっているか']) {
      choose(kind, '次の問い方')
      expect(ways()).toEqual([
        [MAKE, true],
        [ADD, false],
      ])
    }
    choose('使ってよいか', '次の問い方')
    expect(ways()[0]).toEqual([BORROW, true])
    // 別のものを測るなら, 選んだモデルでは答えられない
    press('測り方を替える')
    fireEvent.click(screen.getByRole('radio', { name: /別のもの/ }))
    expect(ways()).toEqual([
      [MAKE, true],
      [ADD, false],
    ])
    press('確定して次の問いへ進む')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).not.toHaveProperty('borrows')
  })

  it.each([
    ['使えない評価', choosing({ lends: false })],
    ['「使ってよいか」の問い', choosing({ verdicts: ['good'] }, { kind: 'usable', compare: [] })],
    ['選んだモデルの無い答え', choosing({ result: null })],
  ])('%s では出さない', async (_, source) => {
    await open(source)
    write('次の問い', '次')
    expect(ways()).toEqual([
      [MAKE, true],
      [ADD, false],
    ])
  })

  it('引き継ぐモデルの欄にも, 作り直さずに使うことを出す', async () => {
    const previous = { id: '333333333333', name: '1 つ目', result: 'r1' }
    await open(choosing({ previous, improved: true }))
    write('次の問い', '次')
    expect(screen.getByText(/選んだモデルを作り直さずに使います。/)).toBeInTheDocument()
    choose(MAKE, '次の問いの進め方')
    expect(screen.queryByText(/選んだモデルを作り直さずに使います。/)).toBeNull()
  })

  it('返事が届かなかっただけなら, 送り直しても, そのまま使って答えの画面を開く', async () => {
    const store = stubAnswers(choosing())
    const actions = await show()
    write('次の問い', '使ってよいか')
    store.silent = true
    press('確定して次の問いへ進む')
    await screen.findByText(/返事がありません/)
    press('確定して次の問いへ進む')
    await waitFor(() => expect(actions.onOpenAnswer).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(store.sent.map((item) => 'borrows' in item && item.borrows)).toEqual([true, true, true])
  })
})

describe('前の問いで選んだモデルで答える', () => {
  it('どの問いで選んだどのモデルかと, 作った問題と, 作り直す進み方を出す', async () => {
    const { actions } = await open(borrowing())
    const card = screen.getByRole('region', { name: '答えの元にするモデル' })
    expect(card).toHaveTextContent(
      '前の問い「どちらが良いか」で選んだモデル「2 つの列」を、作り直さずに使います。問題「列を足す」で作ったモデルです。',
    )
    fireEvent.click(within(card).getByRole('link', { name: '問題「列を足す」' }))
    expect(actions.onOpenProblem).toHaveBeenLastCalledWith('444444444444')
    fireEvent.click(within(card).getByRole('link', { name: 'モデルを作り直す' }))
    expect(actions.onOpenProblem).toHaveBeenLastCalledWith()
    // 次の問題は, 今の問題でなく, モデルを作った問題から始まる
    write('次の問い', '列をもっと足すと良くなるか')
    expect(screen.getByRole('group', { name: '次の問いの進め方' })).toHaveAccessibleDescription(
      /^選んだモデルを作った問題「列を足す」/,
    )
  })

  it('この問題で作ったモデルで答えるときは, 出さない', async () => {
    await open(borrowing({ lent: null }))
    expect(screen.queryByRole('region', { name: '答えの元にするモデル' })).toBeNull()
  })

  it('前の問いで選び直すと, 新しい推論の結果とは言わずに, 見直しを促す', async () => {
    const source = borrowing({ renewed: true }, { conclusions: [conclusionOf()] })
    await open(source)
    expect(
      screen.getByText(/答えを確定した後に、前の問いで別のモデルを選び直しました。/),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/選び直したモデルを測った結果から、下書きを作り直しました。/),
    ).toBeInTheDocument()
    expect(screen.queryByText(/新しい推論の結果/)).toBeNull()
    write('分かったこと', '使ってよい。')
    expect(
      screen.getByText(/^前に確定した後に、前の問いで別のモデルを選び直しました。/),
    ).toBeInTheDocument()
  })

  it('確定する間に前の問いで選び直されたら, 推論の結果が新しくなったとは言わずに知らせる', async () => {
    const before = borrowing()
    const result = { ...before.result!, id: 'r3' }
    const now = borrowing({ result, lent: lentOf({ result: 'r3' }) })
    stubStudio({
      [`GET ${URL}`]: [
        [200, before],
        [200, now],
      ],
      [`POST ${URL}`]: [[409, { detail: '結果が替わりました。' }]],
    })
    await show()
    write('分かったこと', '使ってよい。')
    press('確定する')
    // 画面の上の知らせと, 答えの欄の知らせの両方に出す
    const alerts = await screen.findAllByRole('alert')
    expect(alerts[0]).toHaveTextContent(
      'この画面を開いた後に、変わった所があります。前の問いで選んだモデルが替わりました。',
    )
    expect(alerts[1]).toHaveTextContent(/^前の問いで選んだモデルが替わりました。/)
  })
})

describe('テーマの画面', () => {
  /** 1 つ目の問いで選んだモデルを使う 2 つ目の問いのあるテーマを出す */
  async function openTheme(question: Partial<Question>, state = 'none') {
    const mark = (value: string) => ({ state: value, summary: '', back: null, next: null })
    const theme = themeOf({ questions: [firstOf(), secondOf({ borrows: true, ...question })] })
    const listed = {
      id: NEXT_PROBLEM,
      name: '次',
      parts: [],
      progress: {
        problem: mark('done'),
        data: mark('none'),
        model: mark('none'),
        train: mark('none'),
        infer: mark(state),
      },
      part_progress: [],
      theme: { id: THEME, goal: 'g', order: 2, answered: false, borrows: true },
    }
    stubStudio({
      [`GET /themes/${THEME}`]: [[200, theme] as Answer],
      [`GET /problems?theme=${THEME}`]: [[200, { items: [listed] }] as Answer],
    })
    const actions = {
      onOpenProblem: vi.fn<ThemeActions['onOpenProblem']>(),
      onOpenAnswer: vi.fn<ThemeActions['onOpenAnswer']>(),
      onOpenStage: vi.fn<ThemeActions['onOpenStage']>(),
      onMade: vi.fn<ThemeActions['onMade']>(),
      onLeave: vi.fn<ThemeActions['onLeave']>(),
    }
    render(<ThemePage id={THEME} {...actions} />)
    const cards = await screen.findAllByTestId('theme-question')
    return { actions, card: cards[1]! }
  }

  it('まだ答えていなければ, 段階を進めなくても答えられることを出す', async () => {
    const { actions, card } = await openTheme({})
    expect(card).toHaveTextContent('前の問いで選んだモデルを、作り直さずに測って答えられます。')
    fireEvent.click(within(card).getByRole('link', { name: '答えを決める' }))
    expect(actions.onOpenAnswer).toHaveBeenCalledWith(NEXT_PROBLEM)
    fireEvent.click(within(card).getByRole('link', { name: 'モデルを作り直す' }))
    expect(actions.onOpenProblem).toHaveBeenCalledWith(NEXT_PROBLEM)
  })

  it('推論まで済んだら, 作り直したモデルの続きを出す', async () => {
    const { card } = await openTheme({}, 'done')
    expect(await within(card).findByRole('link', { name: '続きを進める' })).toBeInTheDocument()
    expect(within(card).queryByRole('link', { name: '答えを決める' })).toBeNull()
  })

  it.each([
    [
      { id: PROBLEM, name: '需要', missing: false },
      '前の問いで選んだモデル（問題「需要」で作ったモデル）',
    ],
    [
      { id: PROBLEM, name: null, missing: true },
      '前の問いで選んだモデル（作った問題は消されています）',
    ],
  ])('確定した答えに, どのモデルで答えたかを出す', async (problem, text) => {
    const borrowed: Borrowed = { question: FIRST, problem, result: 'r' }
    const { card } = await openTheme({ conclusions: [conclusionOf({ borrowed })] })
    expect(card).toHaveTextContent(`答えの元にしたモデル: ${text}`)
    expect(within(card).queryByRole('link', { name: '答えを決める' })).toBeNull()
  })
})
