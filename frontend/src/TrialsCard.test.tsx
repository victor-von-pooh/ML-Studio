import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { AnswerPage } from './Answer'
import type { AnswerSource, EvidenceDraft, Measured } from './lib/answer'
import { resetScreenNames } from './lib/names'
import type { Evaluation, QuestionKind } from './lib/themes'
import type { Trials } from './lib/trials'
import { stubStudio, type Answer } from './test/themeFetch'
import {
  NEXT_PROBLEM,
  PROBLEM,
  SECOND,
  THEME,
  conclusionOf,
  evaluationOf,
  firstOf,
  measuredOf,
  measuringOf,
  secondOf,
  sourceOf,
  themeOf,
} from './test/themes'

// 方策を環境で動かして, 答えを決めるところ. 環境を確かめるまでは動かさないことと, 動き
// 終わると結果が答えに入ることと, シミュレータでの結果だという限界が必ず残ることを確かめる

const URL = `/problems/${PROBLEM}/answer`
const MEASURE = `/problems/${PROBLEM}/measurement`
const START = `/problems/${PROBLEM}/trials`
const STOP = `${START}/stop`
const NOT_TRIED = '前の方策と同じ環境では比べていません。'
const SIMULATED = 'シミュレータでの結果です。実際の現場でも同じ結果になるかは確かめていません。'
const HEADLINE = '前の方策より、成功率が 6 ポイント高くなり、良くなりました（差の幅は 3.1〜11.2）。'
const ANSWER = '新しい方策を選びます。同じ環境で 100 回ずつ動かしました。'
const CONFIRM = '確かめたので、動かして比べる'
const done: Answer = [201, { theme: themeOf(), question: SECOND, next: null, failure: null }]
const started: Answer = [201, { started: true }]

/** 方策を環境で動かして比べる評価 */
const simulated = (changed: Partial<Evaluation> = {}): Evaluation =>
  evaluationOf({
    metric: { name: 'success', better: 'higher' },
    method: 'environment',
    data: { source: '/store/environment', loader: null, options: { seed: 30000, episodes: 100 } },
    ...changed,
  })

/** 学習した実験の根拠 */
const experiment: EvidenceDraft = {
  kind: 'experiment',
  id: 'job-2',
  problem: PROBLEM,
  text: '報酬を変えた方策、2026-12-28 10:00: 環境で 10 回動かした。',
  name: '報酬を変えた方策',
  created_at: '2026-12-28T10:00:00',
  path: '/projects/p/runs/b/2026-12-28/10-00-00',
}

/** 方策を動かして答える, 2 つ目の問いの元の値 (問い方と, 前に確定した答えを替える) */
const asking = (kind: QuestionKind = 'choose', conclusions = secondOf().conclusions) =>
  measuringOf({
    theme: themeOf({
      evaluations: [simulated()],
      questions: [
        firstOf({ problem: null }),
        secondOf({
          kind,
          line: null,
          compare: [],
          problem: { id: PROBLEM, name: '需要', missing: false },
          conclusions,
        }),
      ],
    }),
    result: { id: 'job-2', level: 'unknown', bundle: null },
    trial: true,
    policy: true,
    rows: null,
    previous: { id: NEXT_PROBLEM, name: '前の歩き方', result: 'job-1' },
  })

/** 動かした様子 (渡さなければ, 環境を確かめてもらう前) */
const trialsOf = (changed: Partial<Trials> = {}): Trials => ({
  state: 'confirm',
  episodes: 100,
  copied: true,
  environment: '問い「歩けるか」の方策を学習した環境',
  differs: false,
  chosen: null,
  confirmed: true,
  simple: false,
  progress: [],
  error: null,
  more: null,
  headline: '',
  count: '',
  value: '',
  rows: [],
  notes: [],
  ...changed,
})

/** 動かし終える前の答えの元 (「どれにするか」にはまだ答えられない) */
const untried = (trials: Partial<Trials> = {}, changed: Partial<Measured> = {}): Measured =>
  measuredOf({
    measurement: null,
    name: null,
    report: null,
    trials: trialsOf(trials),
    draft: { answer: sourceOf().draft.answer, verdict: null, evidence: [experiment], limits: [] },
    cautions: [],
    undecided: {
      reason: '2 つの方策を、まだ同じ環境で動かし終えていません。',
      next: '動かし終えると、結果と答えの下書きが入ります。',
      path: null,
    },
    fixed: [NOT_TRIED],
    ground: '',
    improved: false,
    loses_gain: false,
    ...changed,
  })

/** 動かし終えて, 新しい方策のほうが良いと言えるときの答えの元 */
const tried = (trials: Partial<Trials> = {}, changed: Partial<Measured> = {}): Measured =>
  untried(
    {
      state: 'done',
      progress: [
        { name: '前の方策', done: 100 },
        { name: '新しい方策', done: 100 },
      ],
      headline: HEADLINE,
      count: '成功した回数',
      value: '成功率',
      rows: [
        { name: '前の方策', count: '94 回', value: '94%' },
        { name: '新しい方策', count: '100 回', value: '100%' },
      ],
      notes: ['幅は 90% 信頼区間です。'],
      ...trials,
    },
    {
      measurement: 'r-1',
      name: '問い「歩けるか」の方策を学習した環境で、2 つの方策を動かした結果',
      draft: {
        answer: ANSWER,
        verdict: null,
        evidence: [{ ...experiment, kind: 'measurement', id: 'm-1', text: HEADLINE }, experiment],
        limits: [],
      },
      undecided: null,
      fixed: [SIMULATED],
      unfit: [NOT_TRIED],
      improved: true,
      loses_gain: false,
      ...changed,
    },
  )

/** 画面を出して, 動かした様子を読み終えるまで待つ */
async function open(
  source: AnswerSource,
  replies: (Measured | Answer)[] = [],
  answers: Record<string, Answer[]> = {},
) {
  const sent = stubStudio({
    [`GET ${URL}`]: [[200, source]],
    [`POST ${MEASURE}`]: replies.map((item): Answer => (Array.isArray(item) ? item : [200, item])),
    [`POST ${URL}`]: [done],
    ...answers,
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
  if (source.trial)
    await waitFor(() => expect(screen.queryByText(/^(前の)?方策.*読んでいます。$/)).toBeNull())
  const bodies = (path: string) => sent.filter((item) => item.path === path).map((s) => s.body)
  return { bodies, onOpenStage, onOpenTheme }
}

const card = () => within(screen.getByRole('region', { name: '前の方策との比較' }))
const region = (name: string) => within(screen.getByRole('region', { name }))
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const box = (name: string) => screen.getByRole('textbox', { name })
const write = (name: string, value: string) => fireEvent.change(box(name), { target: { value } })

beforeEach(() => localStorage.clear())
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  resetScreenNames()
})

it('環境を確かめてから動かし, 動き終わるまで様子を読み直して, 結果と答えの下書きを入れる', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const before = asking()
  const after = { ...before, theme: { ...before.theme!, revision: 'r2' } }
  const progress = [
    { name: '前の方策', done: 64 },
    { name: '新しい方策', done: 58 },
  ]
  const { bodies, onOpenTheme } = await open(
    before,
    [untried(), untried({ state: 'running', progress }), tried()],
    {
      [`GET ${URL}`]: [
        [200, before],
        [200, after],
      ],
      [`POST ${START}`]: [started],
    },
  )
  expect(card().getByText(/つながらないことを確かめてください。$/)).toBeInTheDocument()
  expect(card().queryByText(/今の環境をコピーして使います/)).toBeNull()
  expect(screen.queryByRole('button', { name: '確定する' })).toBeNull()
  write('気にしない差の範囲', '0.02')
  expect(screen.getByText(/例えば 0.03 は、3 ポイントの差です。/)).toBeInTheDocument()

  press(CONFIRM)
  await waitFor(() =>
    expect(card().getByRole('status')).toHaveTextContent(
      '前の方策と新しい方策を、問い「歩けるか」の方策を学習した環境で 100 回ずつ動かしています。前の方策は 64 回、新しい方策は 58 回終わりました。',
    ),
  )
  expect(bodies(START)).toEqual([
    { simulator: true, more: false, environment: null, kind: 'choose', line: null, margin: 0.02 },
  ])

  for (const wait of [3000, 400]) await act(() => vi.advanceTimersByTimeAsync(wait))
  expect(card().getByTestId('trials-headline')).toHaveTextContent(HEADLINE)
  expect(
    card()
      .getAllByRole('row')
      .map((row) => row.textContent),
  ).toEqual(['方策成功した回数成功率', '前の方策94 回94%', '新しい方策100 回100%'])
  // 動き終わった後は, もう読み直さない
  const read = bodies(MEASURE).length
  await act(() => vi.advanceTimersByTimeAsync(9000))
  expect(bodies(MEASURE)).toHaveLength(read)

  expect(box('分かったこと')).toHaveValue(ANSWER)
  expect(box('気にしない差の範囲')).toHaveValue('0.02')
  expect(region('限界').getByRole('list', { name: '必ず残る限界' })).toHaveTextContent(SIMULATED)
  const carry = region('次の問いに引き継ぐ方策')
  expect(carry.getByRole('radio', { name: '新しい方策' })).toBeChecked()
  expect(carry.getByText(/^前の方策は、問題「前の歩き方」で学習した方策です。/)).toBeInTheDocument()
  expect(
    region('次の問い').getByText(/今の問題の設定と環境を引き継いだ問題を作ります。/),
  ).toBeInTheDocument()
  press('確定する')
  await waitFor(() => expect(onOpenTheme).toHaveBeenCalledWith(THEME))
  expect(bodies(URL)[0]).toMatchObject({
    revision: 'r2',
    result: 'job-2',
    measurement: 'r-1',
    previous: 'job-1',
    question: { kind: 'choose', margin: 0.02, compare: ['新しい方策', '前の方策'] },
    conclusion: { answer: ANSWER, limits: [SIMULATED], carries: 'new' },
  })
})

it('前の方策を学習した環境が残っていなければ, 今の環境を使うことを先に伝える', async () => {
  await open(asking(), [untried({ copied: false })])
  expect(card().getByText(/今の環境をコピーして使います。/)).toBeInTheDocument()
  expect(card().getByRole('button', { name: CONFIRM })).toBeEnabled()
})

it('動いている方策を止めて, 続きから動かせる', async () => {
  const { bodies } = await open(
    asking(),
    [untried({ state: 'waiting' }), untried({ state: 'stopped' }), tried()],
    { [`POST ${STOP}`]: [[200, { stopped: true }]], [`POST ${START}`]: [started] },
  )
  expect(card().getByText('ほかの問題の方策を動かし終えるのを待っています。')).toBeInTheDocument()
  press('比べるのを止める')
  expect(await card().findByText('途中で止まっています。')).toBeInTheDocument()
  expect(bodies(STOP)).toHaveLength(1)
  press('続きから動かす')
  expect(await card().findByTestId('trials-headline')).toBeInTheDocument()
})

it('動かせなかった理由を出して, もう一度動かせる', async () => {
  const error = '環境でエラーが出ました。'
  const { bodies } = await open(asking(), [untried({ state: 'failed', error })], {
    [`POST ${START}`]: [[409, { detail: '環境のコピーがありません。' }]],
  })
  expect(card().getByRole('alert')).toHaveTextContent(`方策を動かせませんでした。${error}`)
  press('もう一度動かす')
  expect(await card().findByText('環境のコピーがありません。')).toBeInTheDocument()
  await waitFor(() => expect(card().getByRole('button', { name: 'もう一度動かす' })).toBeEnabled())
  expect(bodies(START)).toHaveLength(1)
})

it('どちらが良いか分からなければ, 1 度だけ回数を増やして測り直せる', async () => {
  const undecided = { reason: 'まだ分かりません。', next: '', path: null }
  const { bodies } = await open(
    asking(),
    [tried({ more: 400 }, { undecided, improved: false }), tried({ episodes: 400 })],
    { [`POST ${START}`]: [started] },
  )
  expect(screen.queryByRole('button', { name: '確定する' })).toBeNull()
  press('400 回に増やして測り直す')
  expect(await card().findByText(/環境で 400 回ずつ動かした結果です。/)).toBeInTheDocument()
  expect(bodies(START)).toEqual([
    { simulator: false, more: true, environment: null, kind: 'choose', line: null, margin: null },
  ])
  expect(card().queryByRole('button')).toBeNull()
})

it('比べずに確定できる問い方では, 比べていないことが限界に必ず残る', async () => {
  const { bodies, onOpenTheme } = await open(asking('describe'), [untried()])
  expect(card().getByText('比べずに確定すると、そのことが限界に残ります。')).toBeInTheDocument()
  expect(screen.queryByRole('textbox', { name: '気にしない差の範囲' })).toBeNull()
  press('確定する')
  await waitFor(() => expect(onOpenTheme).toHaveBeenCalled())
  expect(bodies(URL)[0]).toMatchObject({ conclusion: { limits: [NOT_TRIED] } })
  cleanup()

  await open(asking('describe'), [tried({ more: 400 }, { improved: false })])
  expect(card().getByText(/1 度だけ 400 回に増やせます。$/)).toBeInTheDocument()
})

it('比べられない理由と, 読めなかったことを分けて出す', async () => {
  const reason = '前の方策を学習した実験が残っていないので、比べられません。'
  await open(asking(), [untried({ state: 'none' }, { reason })])
  expect(card().getByRole('alert')).toHaveTextContent(`前の方策とは比べられません。${reason}`)
  cleanup()

  const silent = '学習・評価の段階から返事がありませんでした。'
  await open(asking(), [untried({ state: 'unread' }, { reason: silent }), tried()])
  expect(card().getByRole('alert')).toHaveTextContent('前の方策と比べた結果を読めませんでした。')
  press('もう一度読む')
  expect(await card().findByTestId('trials-headline')).toBeInTheDocument()
  cleanup()

  await open(asking(), [[502, { detail: silent }]])
  expect(card().getByRole('alert')).toHaveTextContent('前の方策と比べた結果を読めませんでした。')
  expect(screen.getByRole('button', { name: '確定する' })).toBeDisabled()
})

it('比べる前に確定した答えを見直すときは, 方策を動かし終えたことを伝える', async () => {
  const before = conclusionOf({ verdict: null, limits: [NOT_TRIED] })
  await open(asking('describe', [before]), [tried()])
  expect(
    screen.getByText(/^前に確定した後に、2 つの方策を動かし終えました。下書きを作り直しました。/),
  ).toBeInTheDocument()
  expect(region('限界').queryByText(NOT_TRIED)).toBeNull()
})

it('1 つ目の問いでは, 学習した環境をテーマに残すことを伝え, 方策が無ければ学習の段階を開く', async () => {
  const environment = 'この方策を学習したときの環境を、テーマに残します。'
  const { conditions: _, ...draft } = sourceOf().draft.evaluation
  const first = sourceOf({
    policy: true,
    environment,
    result: { id: 'job-1', level: 'unknown', bundle: null },
    draft: {
      ...sourceOf().draft,
      evaluation: { ...draft, conditions: null, metric: simulated().metric },
      evidence: [experiment],
    },
  })
  const { onOpenStage } = await open(first)
  expect(screen.getByText(/^学習の結果から下書きを入れました。/)).toBeInTheDocument()
  expect(region('根拠').getByText(environment)).toBeInTheDocument()
  // 測る項目は環境が決めるので, 選ぶ欄は出さない
  expect(screen.queryByRole('textbox', { name: '測る項目' })).toBeNull()
  fireEvent.click(region('根拠').getByRole('link', { name: '実験を開く' }))
  expect(onOpenStage).toHaveBeenCalledWith('train', experiment.path)
  cleanup()

  const undecided = { reason: '方策がまだありません。', next: '', path: null }
  const empty = { ...first, result: null, undecided, draft: { ...first.draft, evidence: [] } }
  const none = await open(empty)
  expect(screen.queryByText(environment)).toBeNull()
  fireEvent.click(screen.getByRole('link', { name: '学習・評価の段階を開く' }))
  expect(none.onOpenStage).toHaveBeenCalledWith('train', null)
})

it('新しい方策を学習した環境が前と違えば, どちらで比べるかを選ぶまで動かさない', async () => {
  const { bodies } = await open(
    asking(),
    [untried({ state: 'choose', differs: true }), tried({ differs: true, chosen: 'own' })],
    { [`POST ${START}`]: [started] },
  )
  expect(card().getByRole('group', { name: /どちらの環境で比べますか。$/ })).toBeInTheDocument()
  expect(card().getByRole('button')).toBeDisabled()

  // 前の環境は確かめてあるので, 新しい環境を選んだときだけ, 確かめてもらう
  fireEvent.click(card().getByRole('radio', { name: '前と同じ環境' }))
  expect(card().getByRole('button', { name: 'この環境で動かして比べる' })).toBeEnabled()
  expect(card().queryByText(/つながらないことを確かめてください。$/)).toBeNull()
  fireEvent.click(card().getByRole('radio', { name: 'この問題で方策を学習した環境' }))
  expect(card().getByText(/つながらないことを確かめてください。$/)).toBeInTheDocument()
  press(CONFIRM)
  expect(await card().findByTestId('trials-headline')).toBeInTheDocument()
  expect(bodies(START)).toMatchObject([{ simulator: true, more: false, environment: 'own' }])

  press('比べる環境を選び直す')
  expect(card().getByRole('group', { name: /どちらの環境で比べますか。$/ })).toBeInTheDocument()
  press('選び直すのをやめる')
  expect(card().getByTestId('trials-headline')).toBeInTheDocument()
})

/** まだテーマに付いていない, 方策の問題の答えの元 */
const single = (changed: Partial<AnswerSource> = {}): AnswerSource => {
  const { conditions: _, ...draft } = sourceOf().draft.evaluation
  return sourceOf({
    policy: true,
    measures: true,
    trial: true,
    result: { id: 'job-1', level: 'unknown', bundle: null },
    verdicts: [],
    needs_line: false,
    draft: {
      ...sourceOf().draft,
      evaluation: { ...draft, conditions: null, metric: simulated().metric },
      question: { ...sourceOf().draft.question, kind: 'usable' },
      evidence: [experiment],
      verdict: null,
      limits: [],
    },
    ...changed,
  })
}

const OWN = 'この問題で方策を学習した環境'
const UNCHECKED = '使ってよい線に届いているかは、確かめていません。'
const resulted = () => within(screen.getByRole('region', { name: '方策を環境で動かした結果' }))

it('1 つ目の問いでは, 学習した方策を線と比べ, でたらめに動く方策より良いかも見せる', async () => {
  const free = {
    undecided: null,
    verdicts: ['good', 'unclear', 'bad'] as Measured['verdicts'],
    fixed: [],
  }
  const own = { environment: OWN, confirmed: false }
  const headline =
    'この方策の成功率は 98%（幅は 93.8〜99.6%）で、使ってよい線の 90% に届いています。'
  const { bodies } = await open(
    single(),
    [
      untried(own, free),
      untried({ ...own, simple: true }, { ...free, fixed: [UNCHECKED] }),
      untried({
        ...own,
        state: 'running',
        progress: [
          { name: 'この方策', done: 58 },
          { name: 'でたらめに動く方策', done: 40 },
        ],
      }),
      tried(
        {
          ...own,
          headline,
          rows: [
            { name: 'でたらめに動く方策', count: '10 回', value: '10%' },
            { name: 'この方策', count: '98 回', value: '98%' },
          ],
        },
        { name: '方策を環境で動かした結果', verdicts: free.verdicts, unfit: [UNCHECKED] },
      ),
    ],
    {
      [`GET ${URL}`]: [[200, single()]],
      [`POST ${START}`]: [started],
      [`POST ${STOP}`]: [[200, { stopped: true }]],
    },
  )
  // 線を書く前は, 先に書くことを勧める
  expect(resulted().getByText(/^使ってよい線は、動かす前に書いてください。/)).toBeInTheDocument()
  expect(resulted().queryByText(/でたらめに動く/)).toBeNull()
  expect(resulted().queryByText(/前の方策/)).toBeNull()
  write('線', '0.9')
  expect(await resulted().findByText(/でたらめに動くだけの方策も同じ回数だけ/)).toBeInTheDocument()
  expect(
    resulted().getByText(`${OWN}で 100 回動かして、使ってよい線と比べます。`),
  ).toBeInTheDocument()
  expect(resulted().getByText(/^動かさずに確定すると、/)).toBeInTheDocument()
  const limits = () => region('限界').queryByRole('list', { name: '必ず残る限界' })
  expect(limits()).toHaveTextContent(UNCHECKED)

  press('確かめたので、動かす')
  await waitFor(() =>
    expect(resulted().getByRole('status')).toHaveTextContent(
      `${OWN}で 100 回動かしています。この方策は 58 回、でたらめに動く方策は 40 回終わりました。`,
    ),
  )
  // 動いている間は確定できないので, 動かさずに確定する話はしない
  expect(resulted().queryByText(/^動かさずに確定すると、/)).toBeNull()
  expect(bodies(START)).toMatchObject([{ simulator: true, kind: 'usable', line: 0.9 }])
  press('動かすのを止める')
  expect(await resulted().findByTestId('trials-headline')).toHaveTextContent(headline)
  expect(resulted().getByText(/^この問題で/)).toHaveTextContent(
    `${OWN}で 100 回ずつ動かした結果です。始まりの状態は、どちらの方策でも同じです。`,
  )
  expect(resulted().getAllByRole('row')).toHaveLength(3)
})

it('1 つ目の問いの「どうなっているか」では, 動かさなくても確定できる', async () => {
  const describe = single({
    draft: {
      ...single().draft,
      question: { ...single().draft.question, kind: 'describe' },
    },
  })
  await open(describe, [
    untried({ environment: OWN, copied: false }, { undecided: null, fixed: [] }),
  ])
  expect(resulted().getByText('動かさなくても、答えを確定できます。')).toBeInTheDocument()
  expect(resulted().getByText(`${OWN}で 100 回動かして、値と幅を調べます。`)).toBeInTheDocument()
  expect(
    resulted().getByText(/^この方策を学習したときの環境が残っていないので/),
  ).toBeInTheDocument()
  expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled()
  cleanup()

  const reason = 'この方策を学習した実験が残っていないので、動かせません。'
  await open(describe, [untried({ state: 'none' }, { reason, undecided: null, fixed: [] })])
  expect(resulted().getByRole('alert')).toHaveTextContent(`方策を動かせません。${reason}`)
})

it('3 つの方策を動かした結果では, 始まりの状態がどの方策でも同じだと伝え, 百分率の線は断る', async () => {
  const rows = ['でたらめに動く方策', '前の方策', '新しい方策'].map((name) => ({
    name,
    count: '90 回',
    value: '90%',
  }))
  await open(asking('usable'), [tried({ rows }, { verdicts: ['good', 'unclear', 'bad'] })])
  expect(card().getByText(/始まりの状態は、どの方策でも同じです。$/)).toBeInTheDocument()
  write('線', '90')
  await waitFor(() => expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled())
  press('確定する')
  expect(
    screen.getByText('線は 0 から 1 の数で書いてください（90% なら 0.9）。'),
  ).toBeInTheDocument()
})
