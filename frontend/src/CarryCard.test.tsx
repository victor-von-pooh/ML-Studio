import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { AnswerPage } from './Answer'
import { EMPTY_DRAFT, answerBody, formOf, type AnswerSource, type Measured } from './lib/answer'
import { resetScreenNames } from './lib/names'
import { madeOf } from './lib/themes'
import { stubStudio, type Answer } from './test/themeFetch'
import {
  NEXT_PROBLEM,
  OTHER,
  PREVIOUS,
  PROBLEM,
  SECOND,
  THIRD,
  backChoiceOf,
  conclusionOf,
  firstOf,
  measuredOf,
  measuringOf,
  newChoiceOf,
  returnedOf,
  secondOf,
  sourceOf,
  switchedOf,
  switchedThemeOf,
  themeOf,
} from './test/themes'

// 答えを決める画面で, 次の問いに引き継ぐモデルを選ぶところ. 使う人が何もしなくても, 答えに合うほうが
// 残ることを確かめる

const URL = `/problems/${PROBLEM}/answer`
const TITLE = '次の問いに引き継ぐモデル'

/** 画面を出す */
function show(onOpenTheme: (theme: string) => void) {
  const never = vi.fn<() => void>()
  render(
    <AnswerPage
      project={PROBLEM}
      onOpenStage={never}
      onOpenProblem={never}
      onOpenTheme={onOpenTheme}
      onOpenAnswer={never}
      onNext={never}
      onLeave={never}
    />,
  )
}

/** 画面を出し, 測り終えるまで待つ. 確定で送った内容を返す関数を返す */
async function open(source: AnswerSource, measured: Partial<Measured> = {}) {
  const done: Answer = [201, { theme: themeOf(), question: SECOND, next: null, failure: null }]
  const sent = stubStudio({
    [`GET ${URL}`]: [[200, source]],
    [`POST /problems/${PROBLEM}/measurement`]: [[200, measuredOf(measured)]],
    [`POST ${URL}`]: [done],
  })
  const onOpenTheme = vi.fn<(theme: string) => void>()
  show(onOpenTheme)
  await screen.findByRole('heading', { level: 1 })
  if (source.measures) await screen.findByTestId('measured-headline')
  return async (button: string) => {
    fireEvent.click(screen.getByRole('button', { name: button }))
    await waitFor(() => expect(onOpenTheme).toHaveBeenCalled())
    return sent.findLast((item) => item.path === URL)?.body
  }
}

const card = () => within(screen.getByRole('region', { name: TITLE }))
const radio = (name: string) => card().getByRole('radio', { name })
const nextLead = () => screen.getByRole('region', { name: '次の問い' })

beforeEach(() => localStorage.clear())
afterEach(() => {
  vi.unstubAllGlobals()
  resetScreenNames()
})

it('答えに合うほうを先に選び, 答えを替えると一緒に替わり, そのまま確定すると残る', async () => {
  const confirm = await open(measuringOf())
  expect(radio('新しいモデル')).toBeChecked()
  expect(card().getByRole('group')).toHaveAccessibleDescription(
    '前のモデルは、問題「前の需要」で作ったモデルです。答えに合うほうを先に選んでいるので、違うと思うときだけ替えてください。',
  )
  expect(nextLead()).toHaveTextContent(
    '今の問題の設定、データ、分析の手順、モデルの定義、学習の設定（エポック数など）を引き継いだ問題を作ります',
  )
  // 引き継げなかったときにどこで分かるかも, 書く前に出す
  expect(nextLead()).toHaveTextContent('モデルの定義や学習の設定を引き継げなかったときは、')

  fireEvent.click(screen.getByRole('radio', { name: '使えない' }))
  expect(radio('前のモデル')).toBeChecked()
  expect(nextLead()).toHaveTextContent(
    '前のモデルを作った問題「前の需要」の設定、データ、分析の手順、モデルの定義、学習の設定（エポック数など）を引き継いだ問題を作ります',
  )
  expect(await confirm('確定する')).toMatchObject({
    conclusion: { verdict: 'bad', carries: 'previous' },
    previous: PREVIOUS,
  })
})

it('違うと思えば替えられ, その後に答えを替えても, 選んだものが残る', async () => {
  const confirm = await open(measuringOf())
  fireEvent.click(radio('前のモデル'))
  fireEvent.click(screen.getByRole('radio', { name: '条件付き' }))
  expect(radio('前のモデル')).toBeChecked()
  expect(await confirm('確定する')).toMatchObject({
    conclusion: { verdict: 'unclear', carries: 'previous' },
  })
})

describe('次の問いの測り方を替えたとき', () => {
  const PARTS = '設定、データ、分析の手順、モデルの定義、学習の設定（エポック数など）'
  const START = `次の問いは、選んだモデルを作った問題の${PARTS}から始め`
  const pickMeasure = (name: string) => {
    fireEvent.change(screen.getByRole('textbox', { name: '次の問い' }), { target: { value: '次' } })
    const change = screen.queryByRole('button', { name: '測り方を替える' })
    if (change !== null) fireEvent.click(change)
    fireEvent.click(screen.getByRole('radio', { name }))
  }

  it('別のものを測るなら, 選んだモデルから始めるだけで, 比べるとは出さない', async () => {
    await open(measuringOf())
    expect(card().getByText(`${START}て、選んだモデルと比べます。`)).toBeInTheDocument()
    pickMeasure('別のものを測る')
    expect(card().getByText(`${START}ます。`)).toBeInTheDocument()
    pickMeasure('この問いと同じ')
    expect(card().getByText(`${START}て、選んだモデルと比べます。`)).toBeInTheDocument()
  })

  it('前に使った評価に戻すなら, 選んだモデルを使わないことと, 比べるモデルを出す', async () => {
    const back = backChoiceOf({ choice: OTHER, compares_with: SECOND })
    const asked = returnedOf({
      problem: { id: PROBLEM, name: '需要', missing: false },
      next_choices: [newChoiceOf(), back],
    })
    const theme = switchedThemeOf({ questions: [firstOf(), switchedOf(), asked] })
    const confirm = await open(measuringOf({ theme, question: THIRD }))
    pickMeasure('「来る人の数」の評価に戻す')
    expect(
      card().getByText(
        '次の問いは「来る人の数」の評価に戻すので、ここで選んだモデルは使わずに、2 つ目の問いのモデルと比べます。',
      ),
    ).toBeInTheDocument()
    // 選んだモデルは, 答えの記録には残る
    fireEvent.click(radio('前のモデル'))
    expect(await confirm('確定して次の問いへ進む')).toMatchObject({
      conclusion: { carries: 'previous' },
      next_question: { evaluation_choice: OTHER },
    })
  })
})

it('前のモデルが無い問いでは出さず, 送らない', async () => {
  const confirm = await open(sourceOf())
  expect(screen.queryByRole('region', { name: TITLE })).toBeNull()
  expect(await confirm('確定する')).toMatchObject({ conclusion: { carries: null } })
})

it('測り終えるまでは, 先に選んでおくほうを決めない', async () => {
  stubStudio({
    [`GET ${URL}`]: [[200, measuringOf()]],
    [`POST /problems/${PROBLEM}/measurement`]: [new Promise<Answer>(() => {})],
  })
  show(vi.fn<(theme: string) => void>())
  await screen.findByRole('heading', { level: 1 })
  expect(card().getByText('測り終えると選べます。')).toBeInTheDocument()
  expect(card().queryByRole('radio')).toBeNull()
  expect(nextLead()).toHaveTextContent('引き継ぐモデルを作った問題の設定、データ')
})

it('前の問いで選んだモデルの問題が消えていれば, 代わりに比べているものを 1 か所で伝える', async () => {
  const lost = /^前の問いで引き継ぐと選んだモデルは、作った問題が消されたので使えません。/
  await open(measuringOf({ reverted: true }))
  const compared = within(screen.getByRole('region', { name: '前のモデルとの比較' }))
  expect(compared.getByText(lost)).toBeInTheDocument()
  expect(screen.getAllByText(lost)).toHaveLength(1)
})

it('比較の欄が無い問いでは, 引き継ぐモデルの欄で伝える', async () => {
  await open(measuringOf({ measures: false, reverted: true }))
  expect(card().getByText(/^前の問いで引き継ぐと選んだモデルは/)).toBeInTheDocument()
})

describe('答えを確定した後に, 前のモデルが替わっていたとき', () => {
  /** 1 つ目のモデルを残した後に, 2 つ目のモデルが前のモデルになった, 3 つ目の問い */
  const answered = (missing: boolean, changed: Partial<AnswerSource> = {}) => {
    const problem = { id: NEXT_PROBLEM, name: '1 つ目', missing }
    const kept = conclusionOf({
      verdict: 'good',
      carried: { pick: 'previous', problem, result: PREVIOUS },
    })
    return measuringOf({
      theme: themeOf({ questions: [firstOf(), secondOf({ conclusions: [kept] })] }),
      previous: { id: '333333333333', name: '2 つ目', result: 'r2' },
      ...changed,
    })
  }
  const write = () =>
    fireEvent.change(screen.getByRole('textbox', { name: '次の問い' }), {
      target: { value: '次は' },
    })
  const stuck = {
    measures: false,
    undecided: { reason: '正解が足りません。', next: '行を足してください。', path: null },
  }

  it.each([false, true])(
    '替わったことを伝え, 確定し直して今の前のモデルから始める (消えたか: %s)',
    async (missing) => {
      const confirm = await open(answered(missing), { keeps: true })
      expect(radio('前のモデル')).toBeChecked()
      expect(card().getByText(/^この答えを確定した後に、前のモデルが替わりました。/)).toBeVisible()
      expect(nextLead()).toHaveTextContent('前のモデルを作った問題「2 つ目」の設定、データ')
      write()
      expect(await confirm('確定して次の問いへ進む')).toMatchObject({
        previous: 'r2',
        conclusion: { carries: 'previous' },
        next_question: { text: '次は' },
      })
    },
  )

  it('答えは残って返事だけが届かなかったときは, 出していた前のモデルから始めるように送り直す', async () => {
    const { draft, verdicts } = sourceOf()
    const source = measuringOf({ measures: false, draft, verdicts })
    // 「前のモデル」を選んで送った答えと, 次の問いが残っている
    const written = answerBody(source, { ...formOf(source, EMPTY_DRAFT), pick: 'previous' })
    const { answer, verdict, limits, evidence } = written.conclusion!
    const problem = { id: PROBLEM, name: '需要', missing: false }
    const carried = { ...problem, id: NEXT_PROBLEM, name: '前の需要' }
    const saved = conclusionOf({
      ...{ answer, verdict, limits },
      evidence: madeOf(evidence).map((item) => ({ ...item, problem })),
      carried: { pick: 'previous', problem: carried, result: PREVIOUS },
    })
    const third = secondOf({
      id: '000000000003',
      text: '次は',
      problem: null,
      premises: [{ question: SECOND, conclusion: 1 }],
    })
    const second = secondOf({ conclusions: [saved], problem })
    const theme = themeOf({ questions: [firstOf(), second, third] })
    const sent = stubStudio({
      [`GET ${URL}`]: [
        [200, source],
        [200, { ...source, theme }],
      ],
      [`POST ${URL}`]: [
        [409, { detail: 'ほかの画面で直されていました。' }],
        [201, { theme, question: SECOND, next: null, failure: null }],
      ],
    })
    const onOpenTheme = vi.fn<(theme: string) => void>()
    show(onOpenTheme)
    await screen.findByRole('heading', { level: 1 })
    fireEvent.click(radio('前のモデル'))
    write()
    fireEvent.click(screen.getByRole('button', { name: '確定して次の問いへ進む' }))
    await waitFor(() => expect(onOpenTheme).toHaveBeenCalled())
    expect(sent.at(-1)!.body).toMatchObject({ previous: PREVIOUS, conclusion: null })
  })

  it('確定し直せないときは, 前に選んだモデルから始まることを出す', async () => {
    const confirm = await open(answered(false, stuck))
    expect(screen.queryByRole('region', { name: TITLE })).toBeNull()
    expect(nextLead()).toHaveTextContent('前のモデルを作った問題「1 つ目」の設定、データ')
    write()
    expect(await confirm('次の問いへ進む')).toMatchObject({ previous: PREVIOUS, conclusion: null })
  })

  it('確定し直せず, 前に選んだモデルの問題も消えていれば, 今の問題から始まることを出す', async () => {
    const confirm = await open(answered(true, stuck))
    expect(nextLead()).toHaveTextContent('今の問題の設定、データ')
    write()
    expect(await confirm('次の問いへ進む')).toMatchObject({ previous: null, conclusion: null })
  })
})

describe('この答えの根拠にモデルが無いとき', () => {
  const origin = { id: NEXT_PROBLEM, name: '前の需要' }
  /** モデルを作らずに「どうなっているか」に答える画面の値 */
  const describing = (changed: Partial<AnswerSource> = {}) => {
    const { draft } = sourceOf()
    return measuringOf({
      measures: false,
      result: null,
      previous: null,
      origin,
      draft: { ...draft, evidence: [] },
      ...changed,
    })
  }
  const UNPASSED = '今の問題で変えたデータや設定は引き継ぎません。'

  it('次の問いは前のモデルを作った問題から始まり, 今の問題で変えた所は引き継がないことを出す', async () => {
    await open(describing())
    expect(nextLead()).toHaveTextContent('前のモデルを作った問題「前の需要」の設定、データ')
    expect(nextLead()).toHaveTextContent(UNPASSED)
  })

  it.each([
    ['この問いでモデルを作っている', { result: sourceOf().result }],
    ['前のモデルが無い', { origin: null }],
    ['前のモデルが今の問題で作ったものである', { origin: { id: PROBLEM, name: '需要' } }],
  ])('%sなら, 今の問題から始まることを出す', async (_, changed) => {
    await open(describing(changed))
    expect(nextLead()).toHaveTextContent('今の問題の設定、データ')
    expect(nextLead()).not.toHaveTextContent(UNPASSED)
  })
})
