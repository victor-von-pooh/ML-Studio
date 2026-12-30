import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { resetScreenNames } from './lib/names'
import type { Question, StartLayer, Theme } from './lib/themes'
import { ThemePage, type ThemeActions } from './ThemePage'
import { CLUES, MEASURED, layersItemOf } from './test/layers'
import { stubStudio, type Answer } from './test/themeFetch'
import {
  FIRST,
  NEXT_PROBLEM,
  SECOND,
  THEME,
  baselineOf,
  carriedOf,
  evidenceWith,
  layersOf,
  newChoiceOf,
  openConclusionOf,
  openOf,
  openThemeOf,
  startLayerOf,
} from './test/themes'

// テーマの画面で, 次の問いの問題を, 前提の答えで選んだ層から始めるか, 前のモデルから続けるかを選ぶ所

const ANSWER = `POST /themes/${THEME}/questions/${FIRST}/answer`
const MAKE = `POST /themes/${THEME}/questions/${SECOND}/problem`
const LAYERS = `/themes/${THEME}/questions/${FIRST}/layers`
const DRAFT = `studio-open-answer:${THEME}:${FIRST}`
const LAYER = 'someone/speech の層 8 から組む (測ったデータ: voices)'
const SENT = { question: FIRST, measure: 'a'.repeat(32), layer: startLayerOf().layer }

/** 層を選んで答えた 1 つ目の問い */
const measured = () =>
  openOf({
    conclusions: [openConclusionOf({ evidence: [layersOf(), baselineOf()].map(evidenceWith) })],
  })
/** 1 つ目の答えを前提にした, 問題の無い 2 つ目の問い */
const following = (changed: Partial<Question> = {}, layers: StartLayer[] = [startLayerOf()]) =>
  openOf({
    id: SECOND,
    text: 'その層から組むと良いか',
    kind: 'usable',
    premises: [{ question: FIRST, conclusion: 1 }],
    layers,
    ...changed,
  })
const madeOf = () =>
  openThemeOf({
    revision: 'r3',
    questions: [
      measured(),
      following({ problem: { id: NEXT_PROBLEM, name: 'その層', missing: false } }, []),
    ],
  })

async function open(themes: Theme[], replies: Record<string, (Answer | Promise<Answer>)[]> = {}) {
  const sent = stubStudio({
    [`GET /themes/${THEME}`]: themes.map((theme): Answer => [200, theme]),
    [`GET /problems?theme=${THEME}`]: [[200, { items: [] }]],
    [MAKE]: [[201, madeOf()]],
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

const field = () => screen.queryByRole('group', { name: '何からモデルを組むか' })
const option = (name: string | RegExp) => screen.getByRole('radio', { name })
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const card = () => within(screen.getAllByTestId('theme-question')[1]!)

afterEach(() => {
  vi.unstubAllGlobals()
  resetScreenNames()
  localStorage.clear()
})

describe('問いのカードで選ぶ', () => {
  it('新しい問題は, 選んだ層から組むのを先に勧め, 層とデータを入れて作る', async () => {
    const { sent, actions } = await open([openThemeOf({ questions: [measured(), following()] })])
    expect(option(LAYER)).toBeChecked()
    expect(card().getByText(/^この問いの文を名前にした、新しい問題を作ります。/)).toHaveTextContent(
      '層を測ったデータ (voices) と、使うモデルと層 (someone/speech の層 8) を、初めから入れておきます。',
    )
    press('この問いの問題を作る')
    await waitFor(() => expect(actions.onMade).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent.map((item) => item.body)).toEqual([{ revision: 'r1', layer: SENT }])
  })

  it('層を使わずに作ると選べば, 今までどおりの新しい問題を作る', async () => {
    const { sent } = await open([openThemeOf({ questions: [measured(), following()] })])
    fireEvent.click(option('層を使わずに作る'))
    expect(option(LAYER)).not.toBeChecked()
    expect(card().getByText(/データは、作った後の画面で選びます。$/)).toBeInTheDocument()
    press('この問いの問題を作る')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toEqual({ revision: 'r1' })
  })

  it('前の問題があれば, 前のモデルから続けるのを先に勧め, 層からも組める', async () => {
    const { sent } = await open([openThemeOf({ questions: [measured(), following(carriedOf())] })])
    expect(option('前のモデルから続ける')).toBeChecked()
    expect(card().getByText(/^前の問題「需要」の設定、データ、/)).toBeInTheDocument()
    fireEvent.click(option(LAYER))
    expect(card().getByText(/^前の問題「需要」の答えとデータを引き継ぎ、/)).toHaveTextContent(
      '層を測ったデータ (voices) は入れません。',
    )
    press('この問いの問題を作る')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toEqual({ revision: 'r1', layer: SENT })
  })

  it('「どうなっているか」では選ばせず, 問題を作るとどうなるかだけを出す', async () => {
    const { sent } = await open([
      openThemeOf({ questions: [measured(), following({ kind: 'describe' })] }),
    ])
    expect(field()).toBeNull()
    expect(card().getByText(/^モデルを作って調べるときは、/)).toHaveTextContent(
      '使うモデルと層 (someone/speech の層 8) を、初めから入れておきます。',
    )
    press('この問いの問題を作る')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toEqual({ revision: 'r1', layer: SENT })
  })

  it('問題を作っている間は, 送ったものと違うものを選べない', async () => {
    const waiting = new Promise<Answer>(() => {})
    await open([openThemeOf({ questions: [measured(), following()] })], { [MAKE]: [waiting] })
    // 欄が何の選択かは, 欄の名前で分かる
    expect(field()).toBeEnabled()
    expect(within(field()!).getAllByRole('radio')).toHaveLength(2)
    press('この問いの問題を作る')
    await waitFor(() => expect(option('層を使わずに作る')).toBeDisabled())
    expect(option(LAYER)).toBeDisabled()
    expect(field()).toBeDisabled()
  })

  it('同じ名前の別のデータで測った層は, 選ぶ欄でも作る前の文でも場所で見分けられる', async () => {
    const { data } = startLayerOf()
    const other = startLayerOf({
      measure: 'b'.repeat(32),
      data: { ...data, source: '/別/voices' },
    })
    await open([openThemeOf({ questions: [measured(), following({}, [startLayerOf(), other])] })])
    fireEvent.click(option(/\/別\/voices/))
    expect(card().getByText(/^この問いの文を名前にした、/)).toHaveTextContent(
      '層を測ったデータ (/別/voices) と、',
    )
  })

  it('作った後のカードに, 始めた層と測ったデータと, 入れられなかった理由を出す', async () => {
    const { target: _, ...layer } = startLayerOf()
    const left = '層を測ったデータを、問題に入れられませんでした。'
    const unset = '選んだモデルと層を、問題の設定に書けませんでした。'
    const use = { used: null, drafted: false, unused: null }
    const begun = { ...layer, conclusion: 1, placed: false, left, unset, ...use }
    const problem = { id: NEXT_PROBLEM, name: 'その層', missing: false }
    await open([openThemeOf({ questions: [measured(), following({ problem, begun }, [])] })])
    expect(
      card()
        .getAllByTestId('question-begun')
        .map((item) => item.textContent),
    ).toEqual([
      'someone/speech の層 8 から始めた問題です。この層は、データ (voices) で測って選びました。',
      left,
      unset,
    ])
    expect(
      within(screen.getAllByTestId('theme-question')[0]!).queryByTestId('question-begun'),
    ).toBeNull()
  })

  it('作った問題を消すと, 何から始めるかをもう一度選べ, 選んだ層を送る', async () => {
    const { target: _, ...layer } = startLayerOf()
    const use = { used: null, drafted: false, unused: null }
    const unset = '選んだモデルと層を、問題の設定に書けませんでした。'
    const begun = { ...layer, conclusion: 1, placed: true, left: null, unset, ...use }
    const problem = { id: NEXT_PROBLEM, name: null, missing: true }
    const { sent } = await open([
      openThemeOf({ questions: [measured(), following({ problem, begun })] }),
    ])
    expect(card().queryByTestId('question-begun')).toBeNull()
    expect(option(LAYER)).toBeChecked()
    press('この問いの問題を作る')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]!.body).toEqual({ revision: 'r1', layer: SENT })
  })

  it('前提の答えで層を選んでいなければ, 欄を出さない', async () => {
    await open([openThemeOf({ questions: [measured(), following({}, [])] })])
    expect(field()).toBeNull()
  })

  it('選んだ層が前提の答えからなくなっていたら, 理由を出して, 今の層を選び直せる', async () => {
    const detail = '前提の答えに、選んだ層がありません。'
    const questions = [measured(), following({}, [])]
    await open(
      [
        openThemeOf({ questions: [measured(), following()] }),
        openThemeOf({ revision: 'r2', questions }),
      ],
      { [MAKE]: [[409, { detail }]] },
    )
    press('この問いの問題を作る')
    await waitFor(() => expect(field()).toBeNull())
    expect(card().getByRole('alert')).toBeInTheDocument()
  })
})

describe('答えを確定して, 次の問いへ進むときに選ぶ', () => {
  const next = 'その層から組むと良いか'
  const saved = () => openThemeOf({ revision: 'r2', questions: [measured(), following()] })
  const write = () => {
    fireEvent.change(screen.getByRole('textbox', { name: '次の問い' }), {
      target: { value: next },
    })
    fireEvent.click(option('使ってよいか'))
  }

  it('今の答えに付けた表で選んだ層から, 次の問いの問題を始められる', async () => {
    const { sent, actions } = await open([openThemeOf({ questions: [measured()] })], {
      [ANSWER]: [[201, { theme: saved(), question: FIRST, next_question: SECOND }]],
    })
    press('次の問いへ進む')
    expect(field()).toBeNull()
    write()
    expect(option(LAYER)).toBeChecked()
    expect(screen.getByText(/^次の問いの文を名前にした、新しい問題を作ります。/)).toHaveTextContent(
      '使うモデルと層 (someone/speech の層 8) を、初めから入れておきます。',
    )
    press('次の問いへ進む')
    await waitFor(() => expect(actions.onMade).toHaveBeenCalledWith(NEXT_PROBLEM))
    expect(sent.map((item) => item.path)).toEqual([
      ANSWER.slice('POST '.length),
      MAKE.slice('POST '.length),
    ])
    // 答えには混ぜずに, 問題を作るときにだけ送る
    expect(sent[0]!.body).not.toHaveProperty('layer')
    expect(sent[1]!.body).toEqual({ revision: 'r2', layer: SENT })
    expect(localStorage.getItem(DRAFT)).toBeNull()
  })

  it('層ごとに測った結果を答えに入れると選べるようになり, 選び直しと測定を消したことに合わせて替わる', async () => {
    const read = (...items: object[]): Answer => [200, { items, clue_metrics: CLUES }]
    await open([openThemeOf({ questions: [openOf({ conclusions: [] })] })], {
      [`GET ${LAYERS}`]: [read(layersItemOf())],
      [`DELETE ${LAYERS}/${MEASURED}`]: [read()],
    })
    press('答えを書く')
    await screen.findByTestId('layers-headline')
    write()
    fireEvent.click(option('問題を作って進む'))
    expect(field()).toBeNull()
    press('この層を答えに入れる')
    expect(option(LAYER)).toBeChecked()
    fireEvent.click(option(/^層 0/))
    expect(option(LAYER.replace('層 8', '層 0'))).toBeChecked()
    expect(screen.queryByRole('radio', { name: LAYER })).toBeNull()
    press('この測定を消す')
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: '消す' }))
    await waitFor(() => expect(field()).toBeNull())
    expect(screen.getByRole('radio', { name: '問題を作って進む' })).toBeChecked()
  })

  it('確定している間は選べず, 前提の答えで選んだ層からも始められる', async () => {
    const from = startLayerOf({ question: 'z'.repeat(12), measure: 'd'.repeat(32) })
    const waiting = new Promise<Answer>(() => {})
    const question = { ...measured(), layers: [from] }
    question.conclusions = [openConclusionOf()]
    const { sent } = await open([openThemeOf({ questions: [question] })], { [ANSWER]: [waiting] })
    press('次の問いへ進む')
    write()
    // 今の答えには表が無いので, 出るのは前提の層だけ
    expect(option(LAYER)).toBeChecked()
    press('次の問いへ進む')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(field()).toBeDisabled()
    expect(option('層を使わずに作る')).toBeDisabled()
    // フォーム全体を止めるだけでは, 選べる見た目のまま残る
    expect(option('層を使わずに作る')).toHaveAttribute('disabled')
  })

  it('前提の層と今の表の層で, 同じ名前の別のデータで測っていれば, 作る前の文でも場所で見分けられる', async () => {
    const data = { ...startLayerOf().data, source: '/別/voices' }
    const from = startLayerOf({ question: 'z'.repeat(12), measure: 'd'.repeat(32), data })
    await open([openThemeOf({ questions: [{ ...measured(), layers: [from] }] })])
    press('次の問いへ進む')
    write()
    expect(screen.getByText(/^次の問いの文を名前にした、/)).toHaveTextContent(
      '層を測ったデータ (/data/voices) と、',
    )
    fireEvent.click(option(/\/別\/voices/))
    expect(screen.getByText(/^次の問いの文を名前にした、/)).toHaveTextContent(
      '層を測ったデータ (/別/voices) と、',
    )
  })

  it('測り方を替えて前の問題から引き継ぐことになれば, 前のモデルから続けるのを先に勧める', async () => {
    const question = { ...measured(), next_choices: [newChoiceOf()] }
    await open([openThemeOf({ questions: [question] })])
    press('次の問いへ進む')
    write()
    expect(option(LAYER)).toBeChecked()
    press('測り方を替える')
    fireEvent.click(option('別のものを測る'))
    expect(option('前のモデルから続ける')).toBeChecked()
    expect(option(LAYER)).not.toBeChecked()
    expect(screen.queryByRole('radio', { name: '層を使わずに作る' })).toBeNull()
  })

  it('選んだものは書きかけに残り, 問いだけを足すときは欄を出さない', async () => {
    const show = () =>
      open([openThemeOf({ questions: [measured()] })], {
        [ANSWER]: [[201, { theme: saved(), question: FIRST, next_question: SECOND }]],
      })
    await show()
    press('次の問いへ進む')
    write()
    fireEvent.click(option('層を使わずに作る'))
    expect(JSON.parse(localStorage.getItem(DRAFT)!)).toMatchObject({ begin: 'none' })
    // 開き直しても, 選んだまま
    cleanup()
    const { sent } = await show()
    expect(option('層を使わずに作る')).toBeChecked()
    fireEvent.click(option('問いだけを足す'))
    expect(field()).toBeNull()
    fireEvent.click(option('問題を作って進む'))
    expect(option('層を使わずに作る')).toBeChecked()
    press('次の問いへ進む')
    await waitFor(() => expect(sent).toHaveLength(2))
    expect(sent[1]!.body).toEqual({ revision: 'r2' })
  })
})
