import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { createRoot } from 'react-dom/client'

import { AnswerPage, type AnswerActions } from './Answer'
import { ownLimits, readDraft, writeDraft, type AnswerSource, type Answered } from './lib/answer'
import { resetScreenNames } from './lib/names'
import { drawFirst, watchScroll } from './test/frames'
import { stubAnswers, stubStudio, type Answer } from './test/themeFetch'
import {
  BUNDLE,
  FIRST,
  NEXT_PROBLEM,
  PROBLEM,
  RESULT,
  SECOND,
  THEME,
  conclusionOf,
  firstOf,
  openOf,
  openThemeOf,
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

/** 画面から開く先 */
const actionsOf = () => ({
  onOpenStage: vi.fn<AnswerActions['onOpenStage']>(),
  onOpenProblem: vi.fn<AnswerActions['onOpenProblem']>(),
  onOpenTheme: vi.fn<AnswerActions['onOpenTheme']>(),
  onOpenAnswer: vi.fn<AnswerActions['onOpenAnswer']>(),
  onNext: vi.fn<AnswerActions['onNext']>(),
  onLeave: vi.fn<AnswerActions['onLeave']>(),
})

/** 画面を出して, 読み終えるまで待つ */
async function open(sources: AnswerSource[], posts: Answer[] = [[201, answered()]]) {
  const sent = stubStudio({
    [`GET ${URL}`]: sources.map((source): Answer => [200, source]),
    [`POST ${URL}`]: posts,
  })
  const actions = actionsOf()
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
      touched: { answer: '平日の発注には使える。', nextText: '天気を足すと誤差が下がるか' },
      seen: { answer: { result: RESULT, draft: null } },
    })
    press('確定して次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent).toHaveLength(1)
    expect(sent[0]!.body).toMatchObject({
      goal: '売り切れを減らす',
      result: RESULT,
      conclusion: { answer: '平日の発注には使える。' },
      next_question: { text: '天気を足すと誤差が下がるか' },
    })
    expect(readDraft(PROBLEM).touched).toEqual({})
  })

  it('次の問いを書かなければ, 確定してテーマの画面を開く', async () => {
    const { actions, sent } = await open([sourceOf()], [[201, answered({ next: null })]])
    press('確定する')
    await waitFor(() => expect(actions.onOpenTheme).toHaveBeenCalledWith(THEME))
    expect(sent[0]!.body).toMatchObject({ next_question: null })
    expect(actions.onNext).not.toHaveBeenCalled()
  })

  it('問いだけを足すと, 問題を作らずにテーマの画面を開く', async () => {
    const next = { question: SECOND, problem: null }
    const { actions, sent } = await open([sourceOf()], [[201, answered({ next })]])
    // 次の問いを書くまでは, 進み方を聞かない
    expect(screen.queryByRole('radio', { name: '問いだけを足す' })).toBeNull()
    write('次の問い', 'なぜ駅前だけ多いか')
    expect(screen.getByRole('radio', { name: '問題を作って進む' })).toBeChecked()
    fireEvent.click(screen.getByRole('radio', { name: '問いだけを足す' }))
    press('確定して次の問いを足す')
    await waitFor(() => expect(actions.onOpenTheme).toHaveBeenCalledWith(THEME))
    expect(sent[0]!.body).toMatchObject({ with_problem: false })
    expect(actions.onNext).not.toHaveBeenCalled()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('問題の無い問いから始めたテーマで初めて作った問題では, 何で測るかも決める', async () => {
    const problem = { id: PROBLEM, name: '需要', missing: false }
    const theme = openThemeOf({ questions: [openOf({ kind: 'usable', problem })] })
    const { sent } = await open([sourceOf({ theme, question: FIRST })])
    // 目指すことはもう決まっているので聞かない
    expect(screen.queryByRole('textbox', { name: '目指すこと' })).toBeNull()
    write('測る項目', '売り切れの数')
    fireEvent.click(screen.getByRole('radio', { name: '条件付き' }))
    press('確定する')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toMatchObject({
      revision: 'r1',
      evaluation: { metric: { name: '売り切れの数' } },
    })
    expect(sent[0]!.body).not.toHaveProperty('goal')
  })

  it('画面を開き直しても, 書きかけから続けられる', async () => {
    const { unmount } = await open([sourceOf()])
    write('分かったこと', '書きかけの答え')
    unmount()
    await open([sourceOf()])
    expect(box('分かったこと')).toHaveValue('書きかけの答え')
  })

  it('「使ってよい」は線を決めると選べ, 選ぶまでは「条件付き」のままにする', async () => {
    await open([sourceOf()])
    const radio = (name: string) => screen.getByRole('radio', { name })
    const good = radio('使ってよい')
    expect(good).toBeDisabled()
    expect(good).toHaveAccessibleDescription('「使ってよい」は、線を決めると選べます。')
    expect(radio('条件付き')).toBeChecked()
    write('線', '0.5')
    expect(good).toBeEnabled()
    expect(radio('条件付き')).toBeChecked()
    expect(screen.getByText('次の問いにも、この線を引き継ぎます。')).toBeInTheDocument()
    // 線に届いているかは, 選んだ人に確かめてもらう
    const note = /^線に届いているかは、まだ自動では確かめていません。/
    expect(screen.queryByText(note)).toBeNull()
    fireEvent.click(good)
    expect(good).toBeChecked()
    expect(screen.getByText(note)).toBeInTheDocument()
    // 線を消すと, 選んでいた「使ってよい」は外れる
    write('線', '')
    expect(good).toBeDisabled()
    expect(good).not.toBeChecked()
    expect(screen.queryByText(note)).toBeNull()
  })

  it('推論の結果の判定が「失敗」なら, 線があっても「使えない」だけを選べる', async () => {
    const { sent } = await open([
      sourceOf({
        result: { id: RESULT, level: 'bad', bundle: BUNDLE },
        verdicts: ['bad'],
        ground: '推論の結果の判定が「失敗」',
        draft: { ...sourceOf().draft, verdict: 'bad' },
      }),
    ])
    write('線', '0.5')
    for (const name of ['使ってよい', '条件付き']) {
      expect(screen.getByRole('radio', { name })).toBeDisabled()
      expect(screen.getByRole('radio', { name })).toHaveAccessibleDescription(
        '推論の結果の判定が「失敗」なので、「使えない」だけを選べます。',
      )
    }
    expect(screen.getByRole('radio', { name: '使えない' })).toBeChecked()
    press('確定する')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toMatchObject({ conclusion: { verdict: 'bad' } })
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

  it('画面が出た直後に押しても, 足した限界の欄へ focus を移す', async () => {
    stubStudio({ [`GET ${URL}`]: [[200, sourceOf()]] })
    // act は effect を先に流してしまうので, 使わずに描き, ボタンが DOM に入ったらすぐに押す
    vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', false)
    const host = document.body.appendChild(document.createElement('div'))
    const root = createRoot(host)
    const observer = new MutationObserver(() => {
      const button = within(host).queryByRole('button', { name: '限界を足す' })
      if (button === null) return
      observer.disconnect()
      button.click()
    })
    observer.observe(host, { childList: true, subtree: true })
    try {
      root.render(<AnswerPage project={PROBLEM} {...actionsOf()} />)
      expect(await screen.findByRole('textbox', { name: '限界 2' })).toHaveFocus()
    } finally {
      root.unmount()
      host.remove()
    }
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

describe('推論していない学習があるとき', () => {
  it('数と, 並べて選べるようにする道を根拠に出し, 無ければ何も出さない', async () => {
    const { actions, unmount } = await open([sourceOf({ left_runs: 2 })])
    const words =
      '推論していない学習が、ほかに 2 回あります。推論すると、この画面で並べて選べます。'
    const grounds = screen.getByRole('region', { name: '根拠' })
    expect(grounds).toHaveTextContent(words)
    fireEvent.click(within(grounds).getByRole('link', { name: '推論の段階を開く' }))
    expect(actions.onOpenStage).toHaveBeenCalledWith('infer', null)
    unmount()
    await open([sourceOf()])
    expect(screen.queryByText(/推論していない学習/)).toBeNull()
  })
})

describe('答えを言い切れないとき', () => {
  const stuck: Partial<AnswerSource> = {
    result: { id: RESULT, level: 'unclear', bundle: BUNDLE },
    verdicts: [],
    undecided: {
      reason: '差がはっきりしません。',
      next: '行を足してください。',
      path: `/results/${RESULT}`,
    },
  }

  it('確定のボタンを出さず, 足りないものと戻る先を出し, 書いた文は残す', async () => {
    const { actions } = await open([sourceOf(stuck)])
    expect(screen.getByRole('alert')).toHaveTextContent(
      'まだ答えを確定できません。差がはっきりしません。行を足してください。',
    )
    expect(screen.queryByRole('button', { name: /確定/ })).toBeNull()
    expect(screen.queryByRole('radio', { name: '条件付き' })).toBeNull()
    expect(screen.queryByText('空のままなら、答えだけを確定します。')).toBeNull()
    write('分かったこと', '途中まで書いた。')
    // 根拠の並びにも同じ名前のリンクがある. 画面の下のボタンは最後
    fireEvent.click(screen.getAllByRole('link', { name: '推論の結果を開く' }).at(-1)!)
    expect(actions.onOpenStage).toHaveBeenCalledWith('infer', `/results/${RESULT}`)
    expect(readDraft(PROBLEM).touched).toEqual({ answer: '途中まで書いた。' })
  })

  it('案内のボタンで「どうなっているか」に替えると, 問いの文も替わり, 確定して進める', async () => {
    const { sent, actions } = await open([sourceOf(stuck)])
    expect(screen.getByRole('alert')).toHaveTextContent(
      '問い方を「どうなっているか」に替えると、今分かったことだけを残して次の問いへ進めます。',
    )
    press('「どうなっているか」に替える')
    expect(screen.queryByRole('alert')).toBeNull()
    expect(box('問い')).toHaveValue('発注にどこまで役に立つか')
    const chosen = screen.getByRole('radio', { name: 'どうなっているか' })
    expect(chosen).toBeChecked()
    await waitFor(() => expect(chosen).toHaveFocus())
    write('次の問い', '行を足すと差がはっきりするか')
    press('確定して次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalled())
    expect(sent[0]!.body).toMatchObject({
      question: { text: '発注にどこまで役に立つか', kind: 'describe' },
      conclusion: { verdict: null },
    })
  })

  it('自分で書いた問いの文は, 問い方を替えても替えない', async () => {
    await open([sourceOf(stuck)])
    write('問い', '自分で書いた問い')
    press('「どうなっているか」に替える')
    expect(box('問い')).toHaveValue('自分で書いた問い')
  })

  it('答えた後の新しい結果で言い切れなければ, 前の答えのまま次の問いだけを足せる', async () => {
    const theme = themeOf({ questions: [firstOf()] })
    const { sent, actions } = await open([
      sourceOf({ ...stuck, theme, question: FIRST, renewed: true }),
    ])
    expect(screen.getByRole('alert')).toHaveTextContent(
      '問い方を「どうなっているか」に替えると、今分かったことだけを新しい答えにして確定できます。前に確定した答えも残ります。',
    )
    expect(screen.getByRole('alert')).toHaveTextContent(
      '替えずに次の問いを書けば、前に確定した答えのまま先へ進めます。',
    )
    write('分かったこと', '新しい結果から書いた文')
    write('次の問い', '休日も同じか')
    press('次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalled())
    expect(sent[0]!.body).toMatchObject({
      conclusion: null,
      next_question: { text: '休日も同じか' },
    })
    // 送っていない答えの文は残す
    expect(readDraft(PROBLEM).touched).toEqual({ answer: '新しい結果から書いた文' })
  })
})

describe('人の目で答えた後に, 測り方を決まったデータに替えたとき', () => {
  it('今の結果で確定し直せなければ, 見直しを勧めずに次の問いだけを足せる', async () => {
    const theme = themeOf({ questions: [firstOf()] })
    await open([
      sourceOf({
        theme,
        question: FIRST,
        renewed: false,
        result: { id: RESULT, level: 'unknown', bundle: BUNDLE },
        verdicts: [],
        undecided: { reason: '判定できません。', next: '', path: null },
      }),
    ])
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/^次の問いへ進む$/)
    expect(document.body).toHaveTextContent('この問いの答えは、もう確定しています。')
    expect(document.body).not.toHaveTextContent('直して確定すると')
    expect(screen.queryByRole('button', { name: '確定する' })).toBeNull()
    expect(screen.getByRole('button', { name: '次の問いへ進む' })).toBeInTheDocument()
  })
})

describe('書いている間に推論の結果が替わったとき', () => {
  const NEW = 'dddddddddddd'
  const { draft } = sourceOf()
  const renewed = sourceOf({
    result: { id: NEW, level: 'bad', bundle: BUNDLE },
    verdicts: ['bad'],
    draft: {
      ...draft,
      answer: '誤差は 0.9。',
      verdict: 'bad',
      evidence: draft.evidence.map((item) =>
        item.kind === 'result' ? { ...item, id: NEW } : item,
      ),
    },
  })

  it('知らせて, 答えを選び直し, 書いた文を使うかを選んでもらう', async () => {
    const { unmount } = await open([sourceOf()])
    write('線', '0.5')
    fireEvent.click(screen.getByRole('radio', { name: '使ってよい' }))
    write('分かったこと', '誤差は 0.4 で線に届く。')
    unmount()

    const { sent } = await open([renewed])
    expect(screen.getByRole('alert')).toHaveTextContent(
      '推論の結果が新しくなりました。前の結果を見て書いた文が残っています。今の結果に合うかを確かめて、どちらを使うかを選んでください。今の結果からの下書きは「誤差は 0.9。」です。',
    )
    expect(box('分かったこと')).toHaveValue('誤差は 0.4 で線に届く。')
    expect(screen.getByRole('radio', { name: '使えない' })).not.toBeChecked()
    press('確定する')
    const errors = await screen.findAllByTestId('field-error')
    expect(errors.map((item) => item.textContent)).toEqual([
      '答えを選んでください。',
      '書いた文を使うか、新しい下書きに替えるかを、上で選んでください。',
    ])

    // 答えを選び直しただけでは, 前の結果を見て書いた文のまま確定しない
    fireEvent.click(screen.getByRole('radio', { name: '使えない' }))
    press('確定する')
    expect(sent).toHaveLength(0)
    write('分かったこと', '誤差が 0.9 で線に届かない。')
    expect(screen.queryByRole('alert')).toBeNull()
    press('確定する')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toMatchObject({
      result: NEW,
      conclusion: { verdict: 'bad', answer: '誤差が 0.9 で線に届かない。' },
    })
  })

  it('答えを選ばない問い方では, 書いた文と新しい下書きのどちらを使うかを選んでもらう', async () => {
    for (const [name, answer] of [
      ['書いた文を使う', '0.4 だった。'],
      ['新しい下書きに替える', '誤差は 0.9。'],
    ] as const) {
      writeDraft(PROBLEM, {
        touched: { kind: 'describe', answer: '0.4 だった。' },
        seen: { answer: { result: RESULT, draft: null } },
      })
      const { sent, unmount } = await open([renewed])
      press('確定する')
      expect(await screen.findByTestId('field-error')).toHaveTextContent(
        '書いた文を使うか、新しい下書きに替えるかを、上で選んでください。',
      )
      press(name)
      expect(screen.queryByRole('alert')).toBeNull()
      expect(box('分かったこと')).toHaveValue(answer)
      press('確定する')
      await waitFor(() => expect(sent).toHaveLength(1))
      expect(sent[0]!.body).toMatchObject({ conclusion: { answer } })
      unmount()
    }
  })

  it('確定を断られたら読み直して知らせ, 新しい結果を見てもう一度確定できる', async () => {
    const { sent } = await open(
      [sourceOf(), renewed],
      [
        [409, { detail: '推論の結果が新しくなりました。' }],
        [201, answered()],
      ],
    )
    press('確定する')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(
      'この画面を開いた後に、変わった所があります。推論の結果が新しくなりました。',
    )
    expect(alert).not.toHaveTextContent('テーマは消されました')
    expect(box('分かったこと')).toHaveValue('誤差は 0.9。')
    press('確定する')
    await waitFor(() => expect(sent).toHaveLength(2))
    expect(sent.map((item) => item.body!.result)).toEqual([RESULT, NEW])
  })
})

describe('長い画面の下のボタンを押した後', () => {
  const half = answered({
    next: { question: SECOND, problem: null },
    failure: '空きが足りません。',
  })
  it.each<[string, Answer, string]>([
    ['確定を断られて読み直した', [409, { detail: '新しくなりました。' }], '変わった所があります。'],
    ['答えは残り問題だけを作れなかった', [201, half], '答えと次の問いは残しました。'],
  ])('%sら, 描き直しが遅れても, 知らせまで画面を戻す', async (_, reply, title) => {
    const shown = watchScroll()
    drawFirst()
    // 断られたときは, テーマがほかの画面で消されている
    await open([sourceOf({ theme: themeOf() }), sourceOf({ theme: null })], [reply])
    write('次の問い', '天気を足すと誤差が下がるか')
    press('確定して次の問いへ進む')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(title)
    expect(shown).toEqual([alert.parentElement])
  })
})

describe('途中で断られたとき', () => {
  /** 下書きの根拠のまま, 答えが残った問い */
  const evidence = sourceOf().draft.evidence.map((item) => ({
    ...item,
    problem: { id: PROBLEM, name: '需要', missing: false },
  }))
  const saved = firstOf({ conclusions: [conclusionOf({ evidence })] })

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

  it('問いだけを足す続きを送り直すときも, 問題を作らない', async () => {
    const theme = themeOf({ questions: [saved, secondOf()] })
    const next = { question: SECOND, problem: null }
    const { sent, actions } = await open(
      [sourceOf(), sourceOf({ theme, question: FIRST })],
      [
        [409, { detail: 'ほかの画面で直されていました。' }],
        [201, answered({ next })],
      ],
    )
    write('線', '0.5')
    write('分かったこと', '平日の発注には使える。')
    write('次の問い', '天気を足すと誤差が下がるか')
    fireEvent.click(screen.getByRole('radio', { name: '問いだけを足す' }))
    press('確定して次の問いを足す')
    await waitFor(() => expect(actions.onOpenTheme).toHaveBeenCalledWith(THEME))
    expect(sent.map((item) => item.body!.with_problem)).toEqual([false, false])
    expect(sent[1]!.body).toMatchObject({ conclusion: null })
  })

  it('前に送った答えがもう残っていたら, 同じ次の問いへそのまま進む', async () => {
    const theme = themeOf({ questions: [saved, secondOf()] })
    const { sent, actions } = await open(
      [sourceOf(), sourceOf({ theme, question: FIRST })],
      [
        [500, { detail: '返事が届きませんでした。' }],
        [409, { detail: 'ほかの画面で直されていました。' }],
        [201, answered()],
      ],
    )
    write('線', '0.5')
    write('分かったこと', '平日の発注には使える。')
    write('次の問い', '天気を足すと誤差が下がるか')
    press('確定して次の問いへ進む')
    expect(await screen.findByRole('alert')).toHaveTextContent('確定できませんでした。')
    press('確定して次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent.at(-1)!.body).toMatchObject({
      revision: 'r1',
      conclusion: null,
      next_question: { text: '天気を足すと誤差が下がるか' },
    })
    expect(readDraft(PROBLEM).touched).toEqual({})
  })

  it('答えだけを送って残っていたら, もう送らずにテーマの画面を開く', async () => {
    const theme = themeOf({ questions: [saved] })
    const { sent, actions } = await open(
      [sourceOf(), sourceOf({ theme, question: FIRST })],
      [[409, { detail: 'ほかの画面で直されていました。' }]],
    )
    write('線', '0.5')
    write('分かったこと', '平日の発注には使える。')
    press('確定する')
    await waitFor(() => expect(actions.onOpenTheme).toHaveBeenCalledWith(THEME))
    expect(sent).toHaveLength(1)
    expect(readDraft(PROBLEM).touched).toEqual({})
  })

  it('テーマが変わっていないのに断られたら, 断られた理由をそのまま出す', async () => {
    await open([sourceOf()], [[409, { detail: '問題が動いています。' }]])
    press('確定する')
    expect(await screen.findByRole('alert')).toHaveTextContent(
      '確定できませんでした。問題が動いています。書いた文は、このブラウザに残っています。',
    )
  })

  it('評価に使う行を取り分ける間は, そのことを伝える', async () => {
    const taking = /前のモデルが使っていない行を、評価用に取り分けています。/
    const { actions, unmount } = await open([sourceOf({ sets_aside: true })])
    write('次の問い', '天気を足すと誤差が下がるか')
    expect(screen.queryByText(taking)).toBeNull()
    press('確定して次の問いへ進む')
    expect(screen.getByText(taking)).toHaveAttribute('role', 'status')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM))
    unmount()

    // もう取り分けてあるか, 取り分けない評価なら, 問題を作っていることだけを伝える
    await open([sourceOf()])
    write('次の問い', '天気を足すと誤差が下がるか')
    press('確定して次の問いへ進む')
    expect(screen.queryByText(taking)).toBeNull()
    expect(screen.getByText(/次の問いの問題を作っています。/)).toBeInTheDocument()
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

describe('2 つの画面で同じ問いを開いたとき', () => {
  /** 同じ中身を読み書きする画面を, もう 1 つ出す */
  async function another() {
    const actions = actionsOf()
    const { container } = render(<AnswerPage project={PROBLEM} {...actions} />)
    const view = within(container)
    await view.findByRole('heading', { level: 1 })
    return {
      actions,
      view,
      write: (name: string, value: string) =>
        fireEvent.change(view.getByRole('textbox', { name }), { target: { value } }),
      choose: (name: string) => fireEvent.click(view.getByRole('radio', { name })),
      press: (name: string) => fireEvent.click(view.getByRole('button', { name })),
    }
  }

  it('目指すことだけを直した側も, 答えが違えば知らせ, 送った答えと書いた文を残す', async () => {
    const store = stubAnswers()
    const [first, second] = [await another(), await another()]
    first.choose('使えない')
    first.press('確定する')
    await waitFor(() => expect(first.actions.onOpenTheme).toHaveBeenCalled())

    second.write('目指すこと', '欠品を月 3 件まで減らす')
    second.press('確定する')
    const alert = await second.view.findByRole('alert')
    expect(alert).toHaveTextContent('この問題は、テーマ「売り切れを減らす」の問いになりました。')
    // 分かったことの文が同じでも, 選んだ答えの違いが分かる
    expect(alert).toHaveTextContent(
      'この問いの答えは、「使えない」で確定されました。分かったことは「12 店のうち 3 店で発注を増やす。」です。',
    )
    expect(alert).toHaveTextContent('もう一度確定してください。')
    expect(second.actions.onOpenTheme).not.toHaveBeenCalled()
    // 触っていない答えも, 相手の答えに替えずに送ったときのまま残す
    expect(second.view.getByRole('radio', { name: '条件付き' })).toBeChecked()
    expect(readDraft(PROBLEM)).toMatchObject({
      touched: { goal: '欠品を月 3 件まで減らす', verdict: 'unclear' },
      seen: { verdict: { result: RESULT, draft: null } },
    })
    // 下書きのまま送った限界は, 使う人が書いたものとはみなさない
    expect(ownLimits(readDraft(PROBLEM))).toEqual([])
    // 送れなくなった目指すことは, 書いた文を出して直せる所を伝える
    expect(
      second.view.getByText(
        /^目指すことに書いた「欠品を月 3 件まで減らす」は、保存されていません。/,
      ),
    ).toBeInTheDocument()

    second.press('確定する')
    await waitFor(() => expect(second.actions.onOpenTheme).toHaveBeenCalledWith(THEME))
    const [question] = store.source.theme!.questions
    expect(question!.conclusions.map((item) => item.verdict)).toEqual(['bad', 'unclear'])
    expect(store.sent).toHaveLength(3)
  })

  it('文だけを直した側の答えに, 相手が選んだ答えを混ぜない', async () => {
    const store = stubAnswers()
    const [first, second] = [await another(), await another()]
    first.choose('使えない')
    first.write('分かったこと', '誤差が大きい。')
    first.press('限界 1 を消す')
    first.press('確定する')
    await waitFor(() => expect(first.actions.onOpenTheme).toHaveBeenCalled())

    second.write('分かったこと', '平日の発注には使える。')
    second.press('確定する')
    await second.view.findByRole('alert')
    second.press('確定する')
    await waitFor(() => expect(second.actions.onOpenTheme).toHaveBeenCalled())
    expect(store.source.theme!.questions[0]!.conclusions.at(-1)).toMatchObject({
      answer: '平日の発注には使える。',
      verdict: 'unclear',
      limits: ['休日は確かめていない。'],
    })
  })

  it('問いの文と問い方と測る項目と線が替わっていたら, 替わった所を全て出す', async () => {
    stubAnswers()
    const [first, second] = [await another(), await another()]
    first.write('問い', '休日の発注に使ってよいか')
    first.write('測る項目', '売り切れの数')
    first.write('線', '3')
    first.press('確定する')
    await waitFor(() => expect(first.actions.onOpenTheme).toHaveBeenCalled())

    second.choose('どうなっているか')
    second.press('確定する')
    const alert = await second.view.findByRole('alert')
    expect(
      within(alert)
        .getAllByRole('listitem')
        .map((item) => item.textContent),
    ).toEqual([
      'この問題は、テーマ「売り切れを減らす」の問いになりました。',
      'この問いの答えは、「条件付き」で確定されました。分かったことは「12 店のうち 3 店で発注を増やす。」です。',
      'この問いの文が「休日の発注に使ってよいか」に変わりました。',
      '問い方が「使ってよいか」に変わりました。',
      '線を 3 に決めました。',
      '測る項目が「誤差」から「売り切れの数」に変わりました。',
    ])
    // 確定した問いの問い方は変えられないので, 選んでいなかった答えを選んでもらう
    expect(second.view.queryByRole('group', { name: '問い方' })).toBeNull()
    expect(second.view.queryByTestId('field-error')).toBeNull()
    second.press('確定する')
    expect(await second.view.findByTestId('field-error')).toHaveTextContent(
      '答えを選んでください。',
    )
  })

  it('返事が届かなかっただけなら, 知らせを出さずに, 送った次の問いへ進む', async () => {
    const store = stubAnswers()
    const { actions, view, ...screenOf } = await another()
    screenOf.write('目指すこと', '欠品を減らす')
    screenOf.write('測る項目', '売り切れの数')
    screenOf.write('線', '３')
    screenOf.write('次の問い', '休日も同じか')
    store.silent = true
    screenOf.press('確定して次の問いへ進む')
    expect(await view.findByRole('alert')).toHaveTextContent('確定できませんでした。')
    screenOf.press('確定して次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(view.queryByRole('alert')).toBeNull()
    expect(store.source.theme!.questions).toHaveLength(2)
    expect(store.source.theme!.questions[0]!.conclusions).toHaveLength(1)
    expect(readDraft(PROBLEM).touched).toEqual({})
  })

  it('前の答えのまま足した次の問いの返事が届かなくても, もう一度押すと先へ進む', async () => {
    const theme = themeOf({ questions: [firstOf()] })
    const store = stubAnswers(
      sourceOf({
        theme,
        question: FIRST,
        renewed: true,
        result: { id: 'dddddddddddd', level: 'unclear', bundle: BUNDLE },
        verdicts: [],
        undecided: { reason: '差がはっきりしません。', next: '', path: null },
      }),
    )
    const { actions, view, ...screenOf } = await another()
    expect(view.getByRole('heading', { level: 1 })).toHaveTextContent(/^次の問いへ進む$/)
    screenOf.write('次の問い', '休日も同じか')
    store.silent = true
    screenOf.press('次の問いへ進む')
    expect(await view.findByText('確定できませんでした。')).toBeInTheDocument()
    screenOf.press('次の問いへ進む')
    await waitFor(() => expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(store.source.theme!.questions).toHaveLength(2)
  })
})

describe('答えた後にもう一度開いたとき', () => {
  it('前の答えを出し, 次の問いだけを足せる', async () => {
    const theme = themeOf({ questions: [firstOf()] })
    const { sent, actions } = await open([sourceOf({ theme, question: FIRST, keeps: true })])
    expect(box('分かったこと')).toHaveValue('平日の発注には使える。')
    expect(screen.queryByText(/前の答え（/)).toBeNull()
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
    writeDraft(PROBLEM, {
      touched: { nextText: '天気を足すと誤差が下がるか' },
      seen: {},
    })
    const { actions } = await open([
      sourceOf({ theme: themeOf({ questions: [question, secondOf()] }), question: FIRST }),
    ])
    expect(screen.getByTestId('theme-review')).toHaveTextContent(
      '見直しが必要です線が 0.5 から 0.4 に変わりました。',
    )
    // もう進んだ問いと同じ文は欄に残さず, 進んだ先を開けるようにする
    expect(box('次の問い')).toHaveValue('')
    const link = screen.getByRole('link', { name: '「天気を足すと誤差が下がるか」' })
    expect(link.closest('p')).toHaveTextContent(
      'この答えからは、もう次の問い「天気を足すと誤差が下がるか」へ進んでいます。別の問いも足せます。',
    )
    fireEvent.click(link)
    expect(actions.onNext).toHaveBeenCalledWith(NEXT_PROBLEM)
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
      onOpenAnswer: none,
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
