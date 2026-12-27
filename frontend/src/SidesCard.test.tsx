import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { AnswerPage } from './Answer'
import type { AnswerSource, Measured } from './lib/answer'
import { resetScreenNames } from './lib/names'
import type { QuestionKind } from './lib/themes'
import { stubStudio, type Answer } from './test/themeFetch'
import {
  PROBLEM,
  SECOND,
  THEME,
  conclusionOf,
  countedOf,
  firstOf,
  secondOf,
  sidingOf,
  takenOf,
  themeOf,
  uncountedOf,
} from './test/themes'

// 前のモデルと新しいモデルが作ったものを見比べて, 答えを決めるところ. 見比べる前は「どれにするか」を確定でき
// ないことと, 数えた結果が答えに入ることと, 見比べ方の限界が必ず残ることを確かめる

const URL = `/problems/${PROBLEM}/answer`
const MEASURE = `/problems/${PROBLEM}/measurement`
const START = `/problems/${PROBLEM}/side-by-side`
const NOT_COMPARED = '前のモデルが作ったものとは見比べていません。'
const done: Answer = [201, { theme: themeOf(), question: SECOND, next: null, failure: null }]

/** 見比べて答える問いの元の値 (問い方と, 前に確定した答えを替える) */
const asking = (kind: QuestionKind, conclusions = secondOf().conclusions): AnswerSource =>
  sidingOf({
    theme: themeOf({
      evaluations: [takenOf()],
      questions: [
        firstOf({ problem: null }),
        secondOf({
          kind,
          line: null,
          compare: kind === 'choose' ? ['新しいモデル', '前のモデル'] : [],
          problem: { id: PROBLEM, name: '需要', missing: false },
          conclusions,
        }),
      ],
    }),
  })

/** 「どれにするか」にまだ答えられないこと */
const undecided = {
  reason: '2 つのモデルが作ったものを、まだ見比べ終えていません。',
  next: '見比べ終えると、数えた結果と答えの下書きが入ります。',
  path: null,
}

/** 画面を出して, 見比べの様子を読み終えるまで待つ */
async function open(
  source: AnswerSource,
  replies: (Measured | Answer)[],
  posts: Answer[] = [done],
  starts: Answer[] = [],
) {
  const sent = stubStudio({
    [`GET ${URL}`]: [[200, source]],
    [`POST ${MEASURE}`]: replies.map((item): Answer => (Array.isArray(item) ? item : [200, item])),
    [`POST ${START}`]: starts,
    [`POST ${URL}`]: posts,
  })
  const onOpenStage = vi.fn<(stage: string, path: string | null) => void>()
  const onOpenTheme = vi.fn<(theme: string) => void>()
  const never = vi.fn<() => void>()
  render(
    <AnswerPage
      project={PROBLEM}
      onOpenStage={onOpenStage}
      onOpenProblem={never}
      onOpenTheme={onOpenTheme}
      onOpenAnswer={never}
      onNext={never}
      onLeave={never}
    />,
  )
  await screen.findByRole('heading', { level: 1 })
  await waitFor(() => expect(card().queryByRole('status')).toBeNull())
  const bodies = (path: string) => sent.filter((item) => item.path === path).map((s) => s.body)
  return { bodies, onOpenStage, onOpenTheme }
}

const card = () => within(screen.getByRole('region', { name: '前のモデルとの見比べ' }))
const limits = () => within(screen.getByRole('region', { name: '限界' }))
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const box = (name: string) => screen.getByRole('textbox', { name })
const write = (name: string, value: string) => fireEvent.change(box(name), { target: { value } })

beforeEach(() => localStorage.clear())
afterEach(() => {
  vi.unstubAllGlobals()
  resetScreenNames()
})

it('見比べる前は「どれにするか」を確定できず, ボタンで推論の段階の見比べる画面を開く', async () => {
  const { bodies, onOpenStage } = await open(
    asking('choose'),
    [uncountedOf({}, { undecided })],
    [done],
    [
      [409, { detail: '前のモデルの推論パッケージを開けません。' }],
      [201, { path: '/side-by-side/s1' }],
    ],
  )
  expect(
    card().getByText('2 つのモデルが作ったものを見比べると、答えを決められます。'),
  ).toBeInTheDocument()
  expect(screen.getByRole('alert')).toHaveTextContent(`${undecided.reason}${undecided.next}`)
  expect(screen.queryByRole('button', { name: '確定する' })).toBeNull()
  // 見比べる問いでは, 気にしない差の範囲を使わない. 確定できない間は, 残る限界も出さない
  expect(screen.queryByRole('textbox', { name: '気にしない差の範囲' })).toBeNull()
  expect(screen.queryByText(NOT_COMPARED)).toBeNull()

  press('見比べる')
  expect(await card().findByRole('alert')).toHaveTextContent(
    '前のモデルの推論パッケージを開けません。',
  )
  expect(onOpenStage).not.toHaveBeenCalled()
  press('見比べる')
  await waitFor(() => expect(onOpenStage).toHaveBeenCalledWith('infer', '/side-by-side/s1'))
  expect(bodies(START)).toHaveLength(2)
})

it.each([
  [
    { state: 'making', made: 3, answered: 0 },
    '見比べるものを作っています。30 組のうち 3 組ができました。',
    '見比べる画面を開く',
  ],
  [
    { state: 'answering', made: 30, answered: 0 },
    '30 組のうち 0 組に答えました。全てに答えると、数えた結果と答えの下書きが入ります。',
    '見比べる',
  ],
  [
    { state: 'answering', made: 30, answered: 12 },
    '30 組のうち 12 組に答えました。全てに答えると、数えた結果と答えの下書きが入ります。',
    '続きを見比べる',
  ],
] as const)('途中の様子と, 続きを開くリンクを出す (%o)', async (sides, text, label) => {
  const { onOpenStage } = await open(asking('choose'), [
    uncountedOf({ ...sides, total: 30, path: '/side-by-side/s1' }, { undecided }),
  ])
  expect(card().getByText(text)).toBeInTheDocument()
  const link = card().getByRole('link', { name: label })
  expect(link).toHaveAttribute('href', `/infer/side-by-side/s1?project=${PROBLEM}`)
  fireEvent.click(link)
  expect(onOpenStage).toHaveBeenCalledWith('infer', '/side-by-side/s1')
})

it('作れずに止まったら, 理由を出してもう一度作れる', async () => {
  const { onOpenStage } = await open(
    asking('describe'),
    [uncountedOf({ state: 'stopped', path: '/side-by-side/s1', error: 'メモリが足りません。' })],
    [done],
    [[201, { path: '/side-by-side/s1' }]],
  )
  expect(card().getByRole('alert')).toHaveTextContent(
    '見比べるものを作れずに止まりました。メモリが足りません。見比べずに確定すると、そのことが限界に残ります。',
  )
  press('もう一度作る')
  await waitFor(() => expect(onOpenStage).toHaveBeenCalledWith('infer', '/side-by-side/s1'))
})

it('見比べ終えると, 数えた結果と答えの下書きが入り, 見た人の数を限界に残して確定する', async () => {
  const { bodies, onOpenTheme } = await open(asking('choose'), [countedOf()])
  expect(card().getByTestId('sides-headline')).toHaveTextContent(
    '新しいモデルのほうが良いと言えます。',
  )
  const rows = card().getAllByRole('row')
  expect(rows.map((row) => row.textContent)).toEqual([
    '良いと選んだもの組の数',
    '新しいモデル22 組',
    '前のモデル5 組',
    '同じくらい3 組',
  ])
  expect(card().getByText('選ばれた割合の差は +57 ポイントです。')).toBeInTheDocument()
  expect(card().getByRole('link', { name: '見比べた結果を開く' })).toBeInTheDocument()
  expect(screen.getByText(/^見比べた結果から下書きを入れました。/)).toBeInTheDocument()
  expect(box('分かったこと')).toHaveValue(countedOf().draft.answer)
  expect(screen.getByRole('radio', { name: '新しいモデル' })).toBeChecked()

  // 必ず残る限界には, 直す欄も消すボタンも出さない
  const kept = limits().getByRole('list', { name: '必ず残る限界' })
  expect(kept).toHaveTextContent('見た人は 1 人です。')
  expect(within(kept).queryByRole('button')).toBeNull()
  press('限界 1 を消す')
  expect(limits().queryByTestId('no-limits')).toBeNull()
  press('限界を足す')
  write('限界 1', '暗い絵は少ない。')
  press('確定する')
  await waitFor(() => expect(onOpenTheme).toHaveBeenCalledWith(THEME))
  expect(bodies(URL)[0]).toMatchObject({
    measurement: 's1',
    question: { kind: 'choose', margin: null, compare: ['新しいモデル', '前のモデル'] },
    conclusion: {
      answer: countedOf().draft.answer,
      evidence: [{ kind: 'measurement', id: 's1' }, { kind: 'result' }, { kind: 'experiment' }],
      limits: ['見た人は 1 人です。', '暗い絵は少ない。'],
      carries: 'new',
    },
  })
})

it('はっきりしなければ確定できず, 組を足しに行ける. 足し終えていれば勧めない', async () => {
  const unclear = {
    undecided: { reason: 'どちらが良いかはまだ分かりません。', next: '', path: null },
    improved: false,
    loses_gain: false,
  }
  const headline = 'どちらが良いかは、まだ分かりません。'
  await open(asking('choose'), [countedOf({ can_add: true, headline }, unclear)])
  expect(card().getByTestId('sides-headline')).toHaveTextContent(headline)
  expect(card().getByRole('link', { name: '見比べた結果を開いて、組を足す' })).toHaveAttribute(
    'href',
    `/infer/side-by-side/s1?project=${PROBLEM}`,
  )
  expect(screen.queryByRole('button', { name: '確定する' })).toBeNull()
  cleanup()

  await open(asking('choose'), [countedOf({ headline }, unclear)])
  expect(card().getByRole('link', { name: '見比べた結果を開く' })).toBeInTheDocument()
  cleanup()

  // 「どうなっているか」では, 分からなかったことを残して確定できる
  await open(asking('describe'), [countedOf({ can_add: true, headline }, { improved: false })])
  expect(card().getByText(/組を 1 度だけ足せます。$/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled()
})

it('見比べずに確定できる問い方では, 見比べていないことが限界に必ず残る', async () => {
  const { bodies, onOpenTheme } = await open(asking('describe'), [uncountedOf()])
  expect(
    card().getByText('2 つのモデルが作ったものを見比べると、どちらが良いかが分かります。'),
  ).toBeInTheDocument()
  expect(card().getByText(/見比べずに確定すると、そのことが限界に残ります。$/)).toBeInTheDocument()
  expect(limits().getByRole('list', { name: '必ず残る限界' })).toHaveTextContent(NOT_COMPARED)
  // 自分で同じ文を書いても, 2 つは残さない
  write('限界 1', NOT_COMPARED)
  press('確定する')
  await waitFor(() => expect(onOpenTheme).toHaveBeenCalled())
  expect(bodies(URL)[0]).toMatchObject({ conclusion: { limits: [NOT_COMPARED] } })
})

it('見比べられないときは理由を出し, 読めないときは読み直せる', async () => {
  const reason = '前のモデルの推論パッケージが残っていません。'
  await open(asking('describe'), [uncountedOf({}, { reason })])
  expect(card().getByRole('alert')).toHaveTextContent(
    `前のモデルとは見比べられません。${reason}見比べずに確定すると、そのことが限界に残ります。`,
  )
  expect(card().queryByRole('button')).toBeNull()
  cleanup()

  await open(asking('choose'), [[502, { detail: '推論の段階が答えません。' }], countedOf()])
  expect(card().getByRole('alert')).toHaveTextContent(
    '見比べた結果を読めませんでした。推論の段階が答えません。',
  )
  expect(screen.getByRole('button', { name: '確定する' })).toBeDisabled()
  press('もう一度読む')
  expect(await card().findByTestId('sides-headline')).toBeInTheDocument()
})

it('見比べた後に作り直されていたら, そのことを伝えて, 始めから見比べてもらう', async () => {
  const notice =
    '見比べを始めた後に、新しいモデルの推論パッケージが作り直されました。前の見比べは使えないので、もう一度見比べてください。'
  const { onOpenStage } = await open(
    asking('choose'),
    [uncountedOf({ notice }, { undecided })],
    [done],
    [[201, { path: '/side-by-side/s2' }]],
  )
  expect(card().getByText(notice)).toBeInTheDocument()
  expect(screen.queryByTestId('sides-headline')).toBeNull()
  expect(screen.queryByRole('button', { name: '確定する' })).toBeNull()
  press('見比べる')
  await waitFor(() => expect(onOpenStage).toHaveBeenCalledWith('infer', '/side-by-side/s2'))
})

it('見比べる前に確定した答えを見直すとき, 見比べていないことは限界へ勧めない', async () => {
  const before = conclusionOf({ verdict: null, limits: [NOT_COMPARED, '休日は確かめていない。'] })
  await open(asking('describe', [before]), [countedOf()])
  expect(
    screen.getByText(/^前に確定した後に、2 つのモデルを見比べ終えました。下書きを作り直しました。/),
  ).toBeInTheDocument()
  expect(limits().queryByText(/前の答えの限界/)).toBeNull()
  expect(limits().queryByText(NOT_COMPARED)).toBeNull()
})

it('見比べる前に書いた文が残っていれば, 見比べ終えた結果に合うかを確かめてもらう', async () => {
  await open(asking('describe'), [uncountedOf()])
  write('分かったこと', '先に書いた答え')
  cleanup()

  await open(asking('describe'), [countedOf()])
  expect(screen.getByRole('alert')).toHaveTextContent(
    '2 つのモデルを見比べ終えました。見比べる前の下書きを見て書いた文が残っています。',
  )
  press('新しい下書きに替える')
  expect(box('分かったこと')).toHaveValue(countedOf().draft.answer)
})

it('確定した答えを変えていなければ, 残る限界を足し直さずに, 次の問いだけを足す', async () => {
  const kept = conclusionOf({
    verdict: null,
    answer: '新しいモデルを選ぶ。',
    limits: ['見た人は 1 人です。', '暗い絵は少ない。'],
  })
  const { bodies } = await open(asking('choose', [kept]), [countedOf({}, { keeps: true })])
  expect(box('限界 1')).toHaveValue('暗い絵は少ない。')
  expect(limits().queryByRole('textbox', { name: '限界 2' })).toBeNull()
  write('次の問い', 'もっと大きな絵でも同じか')
  press('次の問いへ進む')
  await waitFor(() => expect(bodies(URL)).toHaveLength(1))
  expect(bodies(URL)[0]).toMatchObject({ conclusion: null })
})

it('開いた後に見比べ終えていたら, 断られたときに変わったことを伝える', async () => {
  const { bodies } = await open(
    asking('describe'),
    [uncountedOf(), countedOf()],
    [[409, { detail: '画面を開いた後に、見比べた結果が変わりました。' }]],
  )
  press('確定する')
  expect(await screen.findByText('2 つのモデルを見比べ終えました。')).toBeInTheDocument()
  expect(bodies(URL)).toHaveLength(1)
  expect(await card().findByTestId('sides-headline')).toBeInTheDocument()
})
