import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { AnswerPage } from './Answer'
import { LATE_LINE, readDraft, type Lineup, type Measured } from './lib/answer'
import { resetScreenNames } from './lib/names'
import { stubStudio, type Answer } from './test/themeFetch'
import {
  PROBLEM,
  RESULT,
  SECOND,
  measuredOf,
  measuringOf,
  startingOf,
  themeOf,
} from './test/themes'

// 同じ問題で作ったモデルを並べて, 答えの元にする 1 つを選ぶところ. 選んだものが今までの「新しいモデル」と
// 同じ流れに乗ることと, 選び直しても書いた文と注意を失わないことを確かめる

const URL = `/problems/${PROBLEM}/answer`
const MEASURE = `/problems/${PROBLEM}/measurement`
const OTHER = 'result-other'
const APART = 'result-apart'
const REASON = 'ほかのモデルと同じ行で測れないので、並べていません。'
const UNSURE =
  'どれが一番良いかは、まだ分かりません。「深い木」と「浅い木」の差がはっきりしません。'
const done: Answer = [201, { theme: themeOf(), question: SECOND, next: null, failure: null }]

/** 並べた様子 */
const lineupOf = (changed: Partial<Lineup> = {}): Lineup => ({
  headline: UNSURE,
  metric: '誤差',
  better: 'lower',
  compares: true,
  rows: [
    {
      result: RESULT,
      name: '深い木',
      settings: '木の深さ 8',
      value: '0.320',
      width: '0.280〜0.360',
      note: null,
      gap: '-0.080',
      gap_width: '-0.130〜-0.030',
      side: 'reached',
    },
    {
      result: OTHER,
      name: '浅い木',
      settings: '木の深さ 2',
      value: '0.330',
      width: '0.290〜0.370',
      note: null,
      gap: '-0.070',
      gap_width: '-0.150〜0.010',
      side: 'unsure',
    },
    {
      result: null,
      name: '前のモデル',
      settings: null,
      value: '0.400',
      width: '0.360〜0.440',
      note: null,
      gap: null,
      gap_width: null,
      side: null,
    },
  ],
  left: [{ result: APART, name: '別の行の木', reason: REASON }],
  waiting: false,
  more: 0,
  width: '幅は、3 個のモデルから選ぶことに合わせて、90% 信頼区間より広げています。',
  ...changed,
})

/** 並べて測った結果 (下書きの文に, どのモデルの結果かを入れる) */
const linedOf = (answer: string, number = 'm1', lineup: Partial<Lineup> = {}): Measured => {
  const measured = measuredOf()
  return {
    ...measured,
    measurement: number,
    lineup: lineupOf(lineup),
    draft: { ...measured.draft, answer },
  }
}

const first = measuringOf({ models: 3 })
const second = measuringOf({
  models: 3,
  result: { id: OTHER, level: 'good', bundle: 'bundle-other' },
})

/** 画面を出して, 読み終えるまで待つ */
async function open(
  measured: (Answer | Promise<Answer>)[],
  more: Record<string, (Answer | Promise<Answer>)[]> = {},
) {
  const sent = stubStudio({
    [`GET ${URL}`]: [[200, first]],
    [`GET ${URL}?chosen=${OTHER}`]: [[200, second]],
    [`POST ${MEASURE}`]: measured,
    [`POST ${URL}`]: [done],
    ...more,
  })
  const never = vi.fn<() => void>()
  render(
    <AnswerPage
      project={PROBLEM}
      onOpenStage={never}
      onOpenProblem={never}
      onOpenTheme={never}
      onOpenAnswer={never}
      onNext={never}
      onLeave={never}
    />,
  )
  await screen.findByRole('heading', { level: 1 })
  const bodies = (path: string) =>
    sent.filter((item) => item.path === path).map((item) => item.body)
  return { asked: () => bodies(MEASURE), confirmed: () => bodies(URL) }
}

const box = (name: string) => screen.getByRole('textbox', { name })
const write = (name: string, value: string) => fireEvent.change(box(name), { target: { value } })
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const radio = (name: string) => screen.getByRole('radio', { name })
const card = () => screen.findByRole('region', { name: '作ったモデルの比較' })
const answered = (text: string) => waitFor(() => expect(box('分かったこと')).toHaveValue(text))

beforeEach(() => localStorage.clear())
afterEach(() => {
  vi.unstubAllGlobals()
  resetScreenNames()
})

it('モデルが 1 つだけの問題では, 表も選ぶ所も出さず, 送る内容も変えない', async () => {
  const { asked, confirmed } = await open([[200, measuredOf()]], {
    [`GET ${URL}`]: [[200, measuringOf()]],
  })
  await screen.findByTestId('measured-headline')
  expect(screen.queryByRole('region', { name: '作ったモデルの比較' })).toBeNull()
  expect(asked()[0]).not.toHaveProperty('chosen')
  press('確定する')
  await waitFor(() => expect(confirmed()).toHaveLength(1))
  expect(confirmed()[0]).not.toHaveProperty('chosen')
})

it('並べた値と差と違う設定を出し, 初めは今までと同じモデルを選んでおく', async () => {
  const { asked, confirmed } = await open([[200, linedOf('深い木の答え')]])
  expect(screen.getByRole('status')).toHaveTextContent(
    '作った 3 個のモデルと前のモデルを、評価用に取り分けた 598 行で 1 つずつ測っています。',
  )
  const lined = within(await card())
  expect(lined.getByTestId('lineup-headline')).toHaveTextContent(UNSURE)
  expect(radio('深い木')).toBeChecked()
  expect(radio('深い木')).toHaveAccessibleDescription('木の深さ 8')
  const cells = lined.getAllByRole('row').map((row) => {
    const [name, , gap] = Array.from((row as HTMLTableRowElement).cells).map(
      (cell) => cell.textContent,
    )
    return [name, gap]
  })
  expect(cells).toEqual([
    ['モデル', '前のモデルとの差'],
    ['深い木木の深さ 8', '-0.080-0.130〜-0.030はっきり良い'],
    ['浅い木木の深さ 2', '-0.070-0.150〜0.010はっきりしない'],
    ['前のモデル', ''],
  ])
  const shown = lined.getAllByRole('row').map((row) => row.textContent)
  for (const [place, value] of [
    '誤差（小さいほど良い）',
    '0.3200.280〜0.360',
    '0.3300.290〜0.370',
    '0.4000.360〜0.440',
  ].entries())
    expect(shown[place]).toContain(value)
  // 前のモデルは, 並んでいても答えの元には選べない
  expect(lined.getAllByRole('radio')).toHaveLength(3)
  expect(radio('別の行の木')).toHaveAccessibleDescription(REASON)
  expect(lined.queryByRole('button')).toBeNull()
  expect(asked()[0]).not.toHaveProperty('chosen')
  press('確定する')
  await waitFor(() => expect(confirmed()).toHaveLength(1))
  expect(confirmed()[0]).toMatchObject({ result: RESULT })
  expect(confirmed()[0]).not.toHaveProperty('chosen')
})

it('選び直すと, 表を出したまま答えを求め直し, 選んだモデルで確定する', async () => {
  let answer: (value: Answer) => void = () => {}
  const reply = new Promise<Answer>((resolve) => {
    answer = resolve
  })
  const { asked, confirmed } = await open([[200, linedOf('深い木の答え')], reply])
  await answered('深い木の答え')
  fireEvent.click(radio('浅い木'))
  expect(radio('浅い木')).toBeChecked()
  // 前のモデルの答えのまま確定できないように, 新しい答えが届くまで待ってもらう
  expect(screen.getByRole('button', { name: '確定する' })).toBeDisabled()
  await waitFor(() => expect(asked()).toHaveLength(2))
  expect(asked()[1]).toMatchObject({ chosen: OTHER, reuse: true })
  expect(await card()).toBeInTheDocument()
  expect(screen.getByRole('button', { name: '確定する' })).toBeDisabled()
  expect(screen.getByRole('status')).toHaveTextContent('答えを求め直しています。')
  answer([200, linedOf('浅い木の答え', 'm2')])
  await answered('浅い木の答え')
  press('確定する')
  await waitFor(() => expect(confirmed()).toHaveLength(1))
  expect(confirmed()[0]).toMatchObject({ result: OTHER, chosen: OTHER, measurement: 'm2' })
  // 確定した後は, 次に開いたときに前の選び方を引きずらない
  await waitFor(() => expect(readDraft(PROBLEM).chosen).toBeUndefined())
})

it('選んだモデルは, 画面を開き直しても選んだままにし, 並びから消えていれば外す', async () => {
  const replies: Answer[] = [
    [200, linedOf('深い木の答え')],
    [200, linedOf('浅い木の答え', 'm2')],
  ]
  await open(replies)
  await answered('深い木の答え')
  fireEvent.click(radio('浅い木'))
  await answered('浅い木の答え')
  expect(readDraft(PROBLEM).chosen).toBe(OTHER)
  cleanup()
  const again = await open([[200, linedOf('浅い木の答え', 'm2')]])
  await answered('浅い木の答え')
  expect(radio('浅い木')).toBeChecked()
  expect(again.asked()[0]).toMatchObject({ chosen: OTHER, reuse: false })
  cleanup()
  const gone = await open([[200, linedOf('深い木の答え')]], {
    [`GET ${URL}?chosen=${OTHER}`]: [[200, first]],
  })
  await answered('深い木の答え')
  expect(radio('深い木')).toBeChecked()
  expect(gone.asked()[0]).not.toHaveProperty('chosen')
})

it('書いた文は選び直しても残し, 今のモデルに合うかを確かめるまで確定させない', async () => {
  const { confirmed } = await open([
    [200, linedOf('深い木の答え')],
    [200, linedOf('浅い木の答え', 'm2')],
  ])
  await answered('深い木の答え')
  write('分かったこと', '深い木を使う。')
  fireEvent.click(radio('浅い木'))
  const alert = await screen.findByText('答えの元にするモデルが替わりました。')
  expect(alert).toBeInTheDocument()
  expect(screen.getByText(/替わる前の結果を見て書いた文が残っています/)).toBeInTheDocument()
  expect(box('分かったこと')).toHaveValue('深い木を使う。')
  press('確定する')
  expect(confirmed()).toHaveLength(0)
  press('新しい下書きに替える')
  expect(box('分かったこと')).toHaveValue('浅い木の答え')
})

it('結果を見て緩めた線の注意は, モデルを選び直しても消えない', async () => {
  const { confirmed } = await open([
    [200, linedOf('深い木の答え')],
    [200, linedOf('深い木の答え')],
    [200, linedOf('浅い木の答え', 'm2')],
  ])
  await answered('深い木の答え')
  write('線', '0.9')
  await waitFor(() => expect(screen.getByDisplayValue(LATE_LINE)).toBeInTheDocument())
  await waitFor(() => expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled())
  fireEvent.click(radio('浅い木'))
  await answered('浅い木の答え')
  expect(screen.getByDisplayValue(LATE_LINE)).toBeInTheDocument()
  press('確定する')
  await waitFor(() => expect(confirmed()).toHaveLength(1))
  const { limits } = confirmed()[0]!.conclusion as { limits: string[] }
  expect(limits).toContain(LATE_LINE)
})

it('選んだモデルの値を読めなければ, 前に選んでいたモデルのまま理由を出す', async () => {
  const { asked } = await open([[200, linedOf('深い木の答え')]], {
    [`GET ${URL}?chosen=${OTHER}`]: [[502, { detail: '推論の段階が答えません。' }]],
  })
  await answered('深い木の答え')
  fireEvent.click(radio('浅い木'))
  expect(await screen.findByText('選んだモデルに替えられませんでした。')).toBeInTheDocument()
  expect(screen.getByText('推論の段階が答えません。')).toBeInTheDocument()
  expect(radio('深い木')).toBeChecked()
  expect(box('分かったこと')).toHaveValue('深い木の答え')
  expect(asked()).toHaveLength(1)
  expect(readDraft(PROBLEM).chosen).toBeUndefined()
})

it('測り終えていないモデルがあれば測り直せ, 上限を超えた数と, 1 つ目の問いの差の相手も出す', async () => {
  const { asked } = await open([
    [200, linedOf('深い木の答え', 'm1', { waiting: true, more: 4, compares: false })],
    [200, linedOf('深い木の答え')],
  ])
  const lined = within(await card())
  expect(
    lined.getByText('新しい 3 個だけを出しています。ほかに 4 個のモデルがあります。'),
  ).toBeInTheDocument()
  expect(lined.getByRole('columnheader', { name: '選んでいるモデルとの差' })).toBeInTheDocument()
  press('もう一度測る')
  await waitFor(() => expect(asked()).toHaveLength(2))
  expect(asked()[1]).toMatchObject({ reuse: false })
  await waitFor(() => expect(lined.queryByRole('button')).toBeNull())
})

it('1 つ目の問いの「どれにするか」でも, 比べるものに並べた名前が入り, 気にしない差の範囲を決められる', async () => {
  const source = startingOf({ models: 3 })
  const rows = lineupOf().rows.slice(0, 2)
  const lined = linedOf('「深い木」を選びます。', 'm1', { rows, compares: false })
  const { asked, confirmed } = await open([[200, lined]], { [`GET ${URL}`]: [[200, source]] })
  await answered('「深い木」を選びます。')
  fireEvent.click(radio('どれにするか'))
  expect(box('比べるもの')).toHaveValue('深い木\n浅い木')
  write('気にしない差の範囲', '0.02')
  await waitFor(() => expect(asked().at(-1)).toMatchObject({ kind: 'choose', margin: 0.02 }))
  await waitFor(() => expect(screen.getByRole('button', { name: '確定する' })).toBeEnabled())
  press('確定する')
  await waitFor(() => expect(confirmed()).toHaveLength(1))
  expect(confirmed()[0]).toMatchObject({
    question: { kind: 'choose', margin: 0.02, compare: ['深い木', '浅い木'] },
  })
})

it('選んだモデルを測れなくても表は残し, ほかのモデルを選べる', async () => {
  const failed = {
    ...linedOf(''),
    measurement: null,
    report: null,
    reason: '学習に使った行しかありません。',
  }
  await open([
    [200, failed],
    [200, linedOf('浅い木の答え', 'm2')],
  ])
  expect(await screen.findByText('学習に使った行しかありません。')).toBeInTheDocument()
  fireEvent.click(radio('浅い木'))
  await answered('浅い木の答え')
})
