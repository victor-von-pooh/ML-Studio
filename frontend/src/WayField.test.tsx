import { fireEvent, render, screen, waitFor } from '@testing-library/react'

import { AnswerPage } from './Answer'
import { EMPTY_DRAFT, writeDraft, type AnswerSource } from './lib/answer'
import { resetScreenNames } from './lib/names'
import type { Way } from './lib/sides'
import { stubStudio, type Answer } from './test/themeFetch'
import { countedOf, measuredOf, measuringOf, PROBLEM, sidingOf, uncountedOf } from './test/themes'

// 文を作る課題で, 前のモデルと比べる方法を答えを決める画面で選ぶところ. 選んだらすぐに残して画面を読み直し, 測る
// 項目の値で書いた線が残らないことを確かめる

const URL = `/problems/${PROBLEM}/answer`
const MEASURE = `/problems/${PROBLEM}/measurement`
const WAY = `/problems/${PROBLEM}/comparison-way`

const NUMBERS = '正解との近さを数字で比べる'
const EYE = '作った文を見比べる'

const numbers = (changed: Partial<AnswerSource> = {}) =>
  measuringOf({ way: { now: 'numbers', numbers: true }, ...changed })
const eye = (choosable = true) => sidingOf({ way: { now: 'eye', numbers: choosable } })

/** 画面を出す */
function show(onOpenStage: (stage: string, path: string | null) => void = vi.fn()) {
  const never = vi.fn<() => void>()
  render(
    <AnswerPage
      project={PROBLEM}
      onOpenStage={onOpenStage}
      onOpenProblem={never}
      onOpenTheme={never}
      onOpenAnswer={never}
      onNext={never}
      onLeave={never}
    />,
  )
}

/** 画面を出して, 送られた内容を読めるようにする */
async function open(sources: AnswerSource[], measured: unknown[], ways: Answer[] = []) {
  const sent = stubStudio({
    [`GET ${URL}`]: sources.map((source): Answer => [200, source]),
    [`POST ${MEASURE}`]: measured.map((item): Answer => [200, item]),
    [`POST ${WAY}`]: ways,
  })
  show()
  await screen.findByRole('heading', { level: 1 })
  return { bodies: (path: string) => sent.filter((item) => item.path === path).map((s) => s.body) }
}

const field = () => screen.getByRole('group', { name: '前のモデルとの比べ方' })
const option = (name: string) => screen.getByRole('radio', { name })
const line = () => screen.getByRole('textbox', { name: '線' })

beforeEach(() => localStorage.clear())
afterEach(() => {
  vi.unstubAllGlobals()
  resetScreenNames()
})

it('見比べを選ぶと, すぐに残して見比べに替わり, 数字の線は残さない', async () => {
  const source = numbers()
  const { bodies } = await open(
    [source, eye()],
    [measuredOf(), measuredOf(), uncountedOf()],
    [[200, { way: 'eye' satisfies Way }]],
  )
  expect(option(NUMBERS)).toBeChecked()
  expect(field()).toHaveAccessibleDescription(/良い書き方がいくつもある課題には見比べが/)
  fireEvent.change(line(), { target: { value: '0.42' } })
  expect(line()).toHaveValue('0.42')

  fireEvent.click(option(EYE))
  expect(await screen.findByRole('region', { name: '前のモデルとの見比べ' })).toBeInTheDocument()
  expect(bodies(WAY)).toEqual([{ way: 'eye', revision: source.theme?.revision }])
  await waitFor(() => expect(option(EYE)).toBeChecked())
  expect(option(NUMBERS)).toBeEnabled()
  expect(line()).not.toHaveValue('0.42')
  // 選んである方法をもう一度押しても送らない
  fireEvent.click(option(EYE))
  expect(bodies(WAY)).toHaveLength(1)
})

it('残せなければ, 理由を出して前の方法のままにする', async () => {
  await open([numbers()], [measuredOf()], [[409, { detail: 'テーマが変わっています。' }]])
  fireEvent.click(option(EYE))
  expect(await screen.findByText('テーマが変わっています。')).toHaveAttribute('role', 'alert')
  expect(option(NUMBERS)).toBeChecked()
  expect(option(EYE)).toBeEnabled()
})

it('数字で測る評価が無ければ, 数字は選べず理由を出す', async () => {
  await open([eye(false)], [uncountedOf()])
  expect(option(NUMBERS)).toBeDisabled()
  expect(field()).toHaveAccessibleDescription(/数字では比べられません。/)
})

it('方法を選べない問いでは, 欄を出さない', async () => {
  await open([measuringOf()], [measuredOf()])
  expect(screen.queryByRole('group', { name: '前のモデルとの比べ方' })).toBeNull()
})

it('同じ文だった件を外したら, 数えた結果と一緒にそのことを出す', async () => {
  const alike =
    '80 件のうち 50 件は 2 つのモデルの文が同じだったので、違った 30 件だけを見比べました。'
  const counted = countedOf()
  await open([eye()], [{ ...counted, sides: { ...counted.sides, alike } }])
  expect(await screen.findByText(`${alike}30 組を見比べた結果です。`)).toBeInTheDocument()
})

it('数字で並べて選んだモデルがあれば, 見比べるのもそのモデルにする', async () => {
  const chosen = 'result-other'
  writeDraft(PROBLEM, { ...EMPTY_DRAFT, chosen })
  const picked = { ...eye(), result: { id: chosen, level: 'good', bundle: 'bundle-other' } }
  const start = `/problems/${PROBLEM}/side-by-side?chosen=${chosen}`
  const sent = stubStudio({
    [`GET ${URL}?chosen=${chosen}`]: [[200, picked]],
    [`POST ${MEASURE}`]: [[200, uncountedOf()]],
    [`POST ${start}`]: [[201, { path: '/side-by-side/s1' }]],
  })
  const onOpenStage = vi.fn<(stage: string, path: string | null) => void>()
  show(onOpenStage)
  fireEvent.click(await screen.findByRole('button', { name: '見比べる' }))
  await waitFor(() => expect(onOpenStage).toHaveBeenCalledWith('infer', '/side-by-side/s1'))
  expect(sent.find((item) => item.path === MEASURE)?.body).toMatchObject({ chosen })
})
