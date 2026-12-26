import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { AnswerPage, type AnswerActions } from './Answer'
import { readDraft, type AnswerSource, type Answered } from './lib/answer'
import { resetScreenNames } from './lib/names'
import { stubStudio, type Answer } from './test/themeFetch'
import {
  FIRST,
  NEXT_PROBLEM,
  PROBLEM,
  RESULT,
  SECOND,
  THEME,
  conclusionOf,
  firstOf,
  secondOf,
  sourceOf,
  themeOf,
} from './test/themes'

// 答えを確定して次の問いへ進む画面. 書いた文を失わないことと, 途中で断られたときの続け方を確かめる

const URL = `/problems/${PROBLEM}/answer`

/** 確定できたときの応答 */
const answered = (changed: Partial<Answered> = {}): Answered => ({
  theme: themeOf(),
  question: FIRST,
  next: { question: SECOND, problem: NEXT_PROBLEM },
  failure: null,
  ...changed,
})

/** 画面を出して, 読み終えるまで待つ */
async function open(sources: AnswerSource[], posts: Answer[] = [[201, answered()]]) {
  const sent = stubStudio({
    [`GET ${URL}`]: sources.map((source): Answer => [200, source]),
    [`POST ${URL}`]: posts,
  })
  const actions = {
    onOpenStage: vi.fn<AnswerActions['onOpenStage']>(),
    onOpenProblem: vi.fn<AnswerActions['onOpenProblem']>(),
    onOpenTheme: vi.fn<AnswerActions['onOpenTheme']>(),
    onNext: vi.fn<AnswerActions['onNext']>(),
    onLeave: vi.fn<AnswerActions['onLeave']>(),
  }
  const view = render(<AnswerPage project={PROBLEM} {...actions} />)
  await screen.findByRole('heading', { level: 1 })
  return { sent, actions, ...view }
}

const box = (name: string) => screen.getByRole('textbox', { name })
const write = (name: string, value: string) => fireEvent.change(box(name), { target: { value } })
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))

beforeEach(() => localStorage.clear())
afterEach(() => {
  vi.unstubAllGlobals()
  resetScreenNames()
})

describe('初めての答え', () => {
  it('下書きを直して確定すると, 次の問いの問題へ進み, 書きかけを消す', async () => {
    const { sent, actions } = await open([sourceOf()])
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(
      '答えを決めて、次の問いへ進む',
    )
    expect(box('目指すこと')).toHaveValue('売り切れを減らす')
    expect(box('分かったこと')).toHaveValue('12 店のうち 3 店で発注を増やす。')
    // 次の問いが空の間は, 答えだけを確定する
    expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled()

    write('分かったこと', '平日の発注には使える。')
    write('次の問い', '天気を足すと誤差が下がるか')
    expect(readDraft(PROBLEM)).toEqual({
      answer: '平日の発注には使える。',
      nextText: '天気を足すと誤差が下がるか',
    })
    press('確定して次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent).toHaveLength(1)
    expect(sent[0]!.body).toMatchObject({
      goal: '売り切れを減らす',
      conclusion: { answer: '平日の発注には使える。' },
      next_question: { text: '天気を足すと誤差が下がるか' },
    })
    expect(readDraft(PROBLEM)).toEqual({})
  })

  it('次の問いを書かなければ, 確定してテーマの画面を開く', async () => {
    const { actions, sent } = await open([sourceOf()], [[201, answered({ next: null })]])
    press('確定する')
    await waitFor(() => expect(actions.onOpenTheme).toHaveBeenCalledWith(THEME))
    expect(sent[0]!.body).toMatchObject({ next_question: null })
    expect(actions.onNext).not.toHaveBeenCalled()
  })

  it('画面を開き直しても, 書きかけから続けられる', async () => {
    const { unmount } = await open([sourceOf()])
    write('分かったこと', '書きかけの答え')
    unmount()
    await open([sourceOf()])
    expect(box('分かったこと')).toHaveValue('書きかけの答え')
  })

  it('「使ってよい」は線を決めると選べ, 色は選んだ答えにだけ付く', async () => {
    await open([sourceOf()])
    const good = screen.getByRole('radio', { name: '使ってよい' })
    expect(good).toBeDisabled()
    expect(good).toHaveAccessibleDescription('「使ってよい」は、線を決めると選べます。')
    write('線', '0.5')
    expect(good).toBeEnabled()
    fireEvent.click(good)
    expect(good).toBeChecked()
    // 線を消すと, 選んでいた「使ってよい」は外れる
    write('線', '')
    expect(good).toBeDisabled()
    expect(good).not.toBeChecked()
  })

  it('足りない欄があれば送らず, 欄のすぐ下に何を書けばよいかを出す', async () => {
    const { sent } = await open([sourceOf()])
    write('分かったこと', '')
    press('確定する')
    expect(await screen.findByTestId('field-error')).toHaveTextContent('答えを書いてください。')
    expect(box('分かったこと')).toHaveAccessibleDescription('答えを書いてください。')
    expect(sent).toHaveLength(0)
    write('分かったこと', '使える。')
    expect(screen.queryByTestId('field-error')).toBeNull()
  })

  it('限界は足して, 直して, 消せる. 空になったらそう伝える', async () => {
    await open([sourceOf()])
    press('限界を足す')
    expect(box('限界 2')).toHaveFocus()
    write('限界 2', '雨の日は少ない。')
    press('限界 1 を消す')
    expect(box('限界 1')).toHaveValue('雨の日は少ない。')
    expect(screen.queryByTestId('no-limits')).toBeNull()
    press('限界 1 を消す')
    expect(screen.getByTestId('no-limits')).toHaveTextContent('限界を書いていません。')
  })

  it('根拠は名前と日時と中身を出し, 押すと段階の中を開く', async () => {
    const { actions } = await open([sourceOf()])
    const link = screen.getByRole('link', { name: '推論の結果を開く' })
    expect(link).toHaveAttribute('href', `/infer/results/${RESULT}?project=${PROBLEM}`)
    expect(link.closest('li')).toHaveTextContent(
      '推論の結果需要の推論2026-12-01 09:00誤差は 0.4推論の結果を開く',
    )
    fireEvent.click(link)
    expect(actions.onOpenStage).toHaveBeenCalledWith('infer', `/results/${RESULT}`)
  })
})

describe('答えを言い切れないとき', () => {
  const undecided = {
    reason: '正解が足りません。',
    next: '行を足してください。',
    path: `/results/${RESULT}`,
  }

  it('確定のボタンを出さず, 足りないものと戻る先を出し, 書いた文は残す', async () => {
    const { actions } = await open([sourceOf({ undecided })])
    expect(screen.getByRole('alert')).toHaveTextContent(
      'まだ答えを確定できません。正解が足りません。行を足してください。',
    )
    expect(screen.queryByRole('button', { name: /確定/ })).toBeNull()
    write('分かったこと', '途中まで書いた。')
    // 根拠の並びにも同じ名前のリンクがある. 画面の下のボタンは最後
    fireEvent.click(screen.getAllByRole('link', { name: '推論の結果を開く' }).at(-1)!)
    expect(actions.onOpenStage).toHaveBeenCalledWith('infer', `/results/${RESULT}`)
    expect(readDraft(PROBLEM)).toEqual({ answer: '途中まで書いた。' })
  })

  it('「どうなっているか」を答える問いなら確定できる', async () => {
    await open([sourceOf({ undecided })])
    fireEvent.click(
      within(screen.getByRole('group', { name: '問い方' })).getByRole('radio', {
        name: 'どうなっているか',
      }),
    )
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled()
  })
})

describe('途中で断られたとき', () => {
  it('答えは残り問題だけを作れなかったら, テーマの画面から続けてもらう', async () => {
    const failure = 'ディスクの空きを確かめてください。'
    const { actions } = await open(
      [sourceOf()],
      [[201, answered({ next: { question: SECOND, problem: null }, failure })]],
    )
    write('次の問い', '天気を足すと誤差が下がるか')
    press('確定して次の問いへ進む')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('答えと次の問いは残しました。')
    expect(alert).toHaveTextContent(failure)
    expect(actions.onNext).not.toHaveBeenCalled()
    fireEvent.click(within(alert).getByRole('link', { name: 'テーマの画面を開く' }))
    expect(actions.onOpenTheme).toHaveBeenCalledWith(THEME)
  })

  it('ほかの画面で変わっていたら, 書いた文を残したまま変わった所を見せ, もう一度確定できる', async () => {
    const before = sourceOf({ theme: themeOf(), question: SECOND })
    const after = {
      ...before,
      theme: themeOf({ revision: 'r2', questions: [firstOf(), secondOf({ line: 0.4 })] }),
    }
    const { sent, actions } = await open(
      [before, after],
      [
        [409, { detail: 'ほかの画面で直されていました。' }],
        [201, answered()],
      ],
    )
    write('分かったこと', '自分が書いた答え')
    write('次の問い', '休日も同じか')
    press('確定して次の問いへ進む')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('線が 0.5 から 0.4 に変わりました。')
    expect(box('分かったこと')).toHaveValue('自分が書いた答え')
    expect(box('次の問い')).toHaveValue('休日も同じか')
    expect(box('線')).toHaveValue('0.4')
    press('確定して次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalled())
    expect(sent.map((item) => item.body!.revision)).toEqual(['r1', 'r2'])
    expect(sent[1]!.body).toMatchObject({ conclusion: { answer: '自分が書いた答え' } })
  })

  it('テーマが変わっていないのに断られたら, 断られた理由をそのまま出す', async () => {
    await open([sourceOf()], [[409, { detail: '問題が動いています。' }]])
    press('確定する')
    expect(await screen.findByRole('alert')).toHaveTextContent(
      '確定できませんでした。問題が動いています。書いた文は、このブラウザに残っています。',
    )
  })

  it('送っている間は, もう一度押しても 2 度送らない', async () => {
    const { sent, actions } = await open([sourceOf()])
    const button = screen.getByRole('button', { name: '確定する' })
    fireEvent.click(button)
    expect(button).toBeDisabled()
    fireEvent.submit(button.closest('form')!)
    await waitFor(() => expect(actions.onNext).toHaveBeenCalled())
    expect(sent).toHaveLength(1)
  })
})

describe('答えた後にもう一度開いたとき', () => {
  it('前の答えを出し, 次の問いだけを足せる', async () => {
    const theme = themeOf({ questions: [firstOf()] })
    const { sent, actions } = await open([sourceOf({ theme, question: FIRST })])
    expect(box('分かったこと')).toHaveValue('平日の発注には使える。')
    // 目指すことと問い方は, もう決まっている
    expect(screen.queryByRole('textbox', { name: '目指すこと' })).toBeNull()
    expect(screen.queryByRole('group', { name: '問い方' })).toBeNull()
    press('次の問いへ進む')
    expect(await screen.findByTestId('field-error')).toHaveTextContent('次の問いを書いてください。')
    write('次の問い', '休日も同じか')
    press('次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent[0]!.body).toMatchObject({ revision: 'r1', conclusion: null })
  })

  it('見直しが必要なら変わった所を出し, もう進んだ次の問いも知らせる', async () => {
    const { basis } = conclusionOf()
    const question = firstOf({
      line: 0.4,
      marks: [{ target: 'question', id: FIRST }],
      conclusions: [conclusionOf({ basis })],
    })
    await open([
      sourceOf({ theme: themeOf({ questions: [question, secondOf()] }), question: FIRST }),
    ])
    expect(screen.getByTestId('theme-review')).toHaveTextContent(
      '見直しが必要です線が 0.5 から 0.4 に変わりました。',
    )
    expect(
      screen.getByText(/もう次の問い「天気を足すと誤差が下がるか」へ進んでいます。/),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled()
  })
})

describe('読めないとき', () => {
  it('一覧に無い問題ならホームへ, ほかの失敗なら読み直しへ進む', async () => {
    const onLeave = vi.fn()
    const none = vi.fn()
    const props = {
      onOpenStage: none,
      onOpenProblem: none,
      onOpenTheme: none,
      onNext: none,
      onLeave,
    }
    stubStudio({ [`GET ${URL}`]: [[404, { detail: 'この問題は一覧にありません。' }]] })
    const { unmount } = render(<AnswerPage project={PROBLEM} {...props} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('この問題は一覧にありません。')
    fireEvent.click(screen.getByRole('link', { name: '問題の一覧を開く' }))
    expect(onLeave).toHaveBeenCalled()
    unmount()

    stubStudio({
      [`GET ${URL}`]: [
        [502, { detail: '推論の段階が応答しません。' }],
        [200, sourceOf()],
      ],
    })
    render(<AnswerPage project={PROBLEM} {...props} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('推論の段階が応答しません。')
    await act(async () => press('再読み込み'))
    expect(await screen.findByRole('textbox', { name: '分かったこと' })).toBeInTheDocument()
  })
})
