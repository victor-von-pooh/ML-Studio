import screenNames from '../test/screen-names.json'
import themeNames from '../test/theme-names.json'
import {
  FIRST,
  NEXT_PROBLEM,
  PROBLEM,
  RESULT,
  SECOND,
  conclusionOf,
  evaluationOf,
  firstOf,
  numbersOf,
  openConclusionOf,
  openOf,
  openThemeOf,
  secondOf,
  themeOf,
} from '../test/themes'
import {
  isSameAnswer,
  makingText,
  openBody,
  openDraftAfter,
  openErrors,
  openForm,
  readOpenDraft,
  savedNext,
  wayOf,
  writeOpenDraft,
  type OpenForm,
} from './openAnswer'
import { ancestorsOf, heldEvaluation, problemStart, themeChanges, type Question } from './themes'

const texts = themeNames.number_limits
const LIMITS = Object.values(texts)
const formOf = (question: Question, changed: Partial<OpenForm> = {}): OpenForm => ({
  ...openForm(question, texts),
  ...changed,
})
const answered = (changed: Partial<Question> = {}) =>
  openOf({ conclusions: [openConclusionOf()], ...changed })
/** 1 つ目の答えを前提にした, 問題の無い 2 つ目の問い */
const following = (changed: Partial<Question> = {}) =>
  openOf({ id: SECOND, premises: [{ question: FIRST, conclusion: 1 }], ...changed })

afterEach(() => localStorage.clear())

describe('問題の無い問いに送る内容', () => {
  it('答えを変えていなければ次の問いだけを送り, 見直しが必要なら同じ文でも確定し直す', () => {
    const question = answered()
    const form = formOf(question, { nextText: ' なぜ多いか ' })
    expect(openBody(question, form, texts)).toMatchObject({
      conclusion: null,
      next_question: { text: 'なぜ多いか', kind: 'describe' },
    })
    const marked = answered({ marks: [{ target: 'question', id: FIRST }] })
    expect(isSameAnswer(marked, formOf(marked), texts)).toBe(false)
    expect(openBody(marked, formOf(marked), texts)).toMatchObject({
      conclusion: { answer: '駅前の店で 12 回あった。' },
      next_question: null,
    })
  })

  it('必ず残る限界は並ぶ場所が違っても同じとみなし, 数の表を外したら送らない', () => {
    const conclusions = [
      openConclusionOf({ evidence: [numbersOf()], limits: ['先月だけの数。', ...LIMITS] }),
    ]
    const question = openOf({ conclusions })
    const form = formOf(question)
    expect(form.limits).toEqual(['先月だけの数。'])
    expect(isSameAnswer(question, form, texts)).toBe(true)
    expect(openBody(question, { ...form, tables: [] }, texts).conclusion).toMatchObject({
      evidence: [],
      limits: ['先月だけの数。'],
    })
  })

  it('問題を外した問いでは, 前の問題の根拠と線を残す', () => {
    const question = firstOf({ problem: null })
    const body = openBody(question, formOf(question, { answer: '使うのをやめた。' }), texts)
    expect(body.question).toMatchObject({ kind: 'describe', line: 0.5 })
    expect(body.conclusion?.evidence).toEqual([
      expect.objectContaining({ kind: 'result', id: RESULT, problem: PROBLEM }),
    ])
  })

  it('次の問い方に合うものだけを送り, 選ばなければ「どうなっているか」だけ問いを足して進む', () => {
    const question = answered({ line: 3 })
    const next = (changed: Partial<OpenForm>) =>
      openBody(
        question,
        formOf(question, { nextText: '次', nextCompare: 'A\nB', ...changed }),
        texts,
      ).next_question
    expect(next({ nextKind: 'usable' })).toMatchObject({ line: 3, compare: [] })
    expect(next({ nextKind: 'choose' })).toMatchObject({ line: null, compare: ['A', 'B'] })
    expect(next({ nextKind: 'describe' })).toMatchObject({ line: null, compare: [] })
    expect(wayOf({ way: null, nextKind: 'describe' })).toBe('question')
    expect(wayOf({ way: null, nextKind: 'choose' })).toBe('problem')
    expect(wayOf({ way: 'problem', nextKind: 'describe' })).toBe('problem')
  })

  it('足りない欄ごとに, 何を書けばよいかを返す', () => {
    const errors = (question: Question, changed: Partial<OpenForm>) =>
      Object.keys(openErrors(question, formOf(question, changed), texts))
    expect(errors(openOf(), {})).toEqual(['answer'])
    expect(errors(answered(), {})).toEqual(['nextText'])
    expect(errors(answered(), { nextText: '次', nextKind: 'choose' })).toEqual(['nextCompare'])
    expect(errors(answered(), { answer: '直した答え' })).toEqual([])
  })
})

describe('断られた後', () => {
  const sentOf = (question: Question, changed: Partial<OpenForm>) =>
    openBody(question, formOf(question, changed), texts)
  const mine = { answer: '駅前の店で 12 回あった。', limits: ['先月だけの数。'] }

  it('送った答えと次の問いがもう残っているかを見分ける', () => {
    const now = (first: Partial<Question> = {}, second: Partial<Question> = {}) =>
      openThemeOf({ questions: [answered(first), following({ text: 'なぜ多いか', ...second })] })
    expect(savedNext(openOf(), sentOf(openOf(), mine), now())).toBeNull()
    const asked = sentOf(openOf(), { ...mine, nextText: 'なぜ多いか' })
    expect(savedNext(openOf(), asked, now())).toBe(SECOND)
    // 1 つでも違えば, 残っているのはほかの画面の答え
    expect(savedNext(openOf(), asked, now({}, { text: '別の問い' }))).toBeUndefined()
    expect(savedNext(openOf(), sentOf(openOf(), { ...mine, limits: [] }), now())).toBeUndefined()
    expect(savedNext(openOf(), asked, now({ conclusions: [] }))).toBeUndefined()
    expect(savedNext(openOf(), asked, openThemeOf({ questions: [] }))).toBeUndefined()
    const marks = [{ target: 'question' as const, id: FIRST }]
    expect(savedNext(openOf(), asked, now({ marks }))).toBeUndefined()
  })

  it('次の問いだけを送ったときは, 前提にした答えが替わっていないかを見る', () => {
    const asked = sentOf(answered(), { nextText: 'なぜ多いか' })
    expect(asked.conclusion).toBeNull()
    const next = following({ text: 'なぜ多いか' })
    expect(savedNext(answered(), asked, openThemeOf({ questions: [answered(), next] }))).toBe(
      SECOND,
    )
    const conclusions = [openConclusionOf(), openConclusionOf({ version: 2 })]
    const renewed = openThemeOf({ questions: [answered({ conclusions }), next] })
    expect(savedNext(answered(), asked, renewed)).toBeUndefined()
  })

  it('ほかの画面で答えが確定されたときだけ, 触っていない欄も書きかけに残す', () => {
    const touched = { answer: '自分の答え' }
    const form = formOf(openOf(), touched)
    expect(openDraftAfter(openOf(), form, touched, openThemeOf({ goal: '別' }))).toEqual(touched)
    expect(
      openDraftAfter(openOf(), form, touched, openThemeOf({ questions: [answered()] })),
    ).toEqual({ answer: '自分の答え', tables: [], limits: [] })
  })
})

describe('問題の無い問いの書きかけ', () => {
  it('問いごとに残し, 形の違う値と, もう足した次の問いを除いて読む', () => {
    const theme = openThemeOf({ questions: [answered(), following({ text: 'なぜ多いか' })] })
    const [first] = theme.questions
    writeOpenDraft(theme, first!, {
      answer: '途中',
      nextText: ' なぜ多いか',
      nextKind: 'usable',
      way: 'problem',
    })
    expect(readOpenDraft(theme, first!)).toEqual({ answer: '途中' })
    expect(readOpenDraft(theme, theme.questions[1]!)).toEqual({})
    const key = `studio-open-answer:${theme.id}:${FIRST}`
    localStorage.setItem(key, JSON.stringify({ answer: 1, limits: ['限界', 2], way: 'other' }))
    expect(readOpenDraft(theme, first!)).toEqual({})
    localStorage.setItem(key, '{')
    expect(readOpenDraft(theme, first!)).toEqual({})
    writeOpenDraft(theme, first!, {})
    expect(localStorage.getItem(key)).toBeNull()
  })
})

describe('問題を作ると, 何から始まるか', () => {
  const missing = { id: PROBLEM, name: null, missing: true }

  it('引き継ぐ元が無ければ新しい問題, あれば前の問題, 全て消えていれば作れない', () => {
    const start = (questions: Question[], evaluations = [evaluationOf()]) => {
      const question = questions.at(-1)!
      const theme = themeOf({ questions, evaluations })
      return problemStart(theme, question, ancestorsOf(theme, question))
    }
    expect(start([openOf()], [])).toEqual({ kind: 'blank' })
    expect(start([answered(), following()], [])).toEqual({ kind: 'blank' })
    expect(start([firstOf(), following()])).toEqual({ kind: 'carried', evaluation: evaluationOf() })
    expect(start([firstOf({ problem: missing }), following()])).toEqual({ kind: 'none' })
    // 消えたかが分からない問題は, あるものとする
    const unknown = firstOf({ problem: { id: PROBLEM, name: null, missing: null } })
    expect(start([unknown, following()])).toMatchObject({ kind: 'carried' })
  })

  it('文は, 新しい問題の名前か, 引き継ぐものを伝える', () => {
    expect(makingText({ kind: 'blank' }, '次の問い')).toBe(
      '次の問いの文を名前にした、新しい問題を作ります。データは、作った後の画面で選びます。',
    )
    expect(makingText({ kind: 'carried', evaluation: evaluationOf() }, '次の問い')).toMatch(
      /^前の問題の.+を引き継いだ問題を作ります。/,
    )
    expect(makingText({ kind: 'none' }, '次の問い')).toBeNull()
  })

  it('引き継ぐ評価は, モデルから答えた問い, 問題のある問い, ほかの問いの順に選ぶ', () => {
    const [far, near] = ['f', 'n'].map((id) => evaluationOf({ id }))
    const chosen = (first: Partial<Question>, second: Partial<Question>) => {
      const third = openOf({ id: 'q3', premises: [{ question: SECOND, conclusion: 1 }] })
      const questions = [
        firstOf({ evaluation: 'f', ...first }),
        secondOf({ evaluation: 'n', ...second }),
        third,
      ]
      return heldEvaluation(themeOf({ evaluations: [far!, near!], questions }), third)?.id
    }
    const bare = { problem: null, conclusions: [openConclusionOf()] }
    expect(chosen({}, { conclusions: [conclusionOf()] })).toBe('n')
    // 近い問いの答えがモデルから出ていなければ, 比べる相手のモデルを作った問いから引き継ぐ
    expect(chosen({}, bare)).toBe('f')
    expect(chosen({}, { conclusions: [openConclusionOf()] })).toBe('f')
    expect(chosen({ conclusions: [openConclusionOf()] }, bare)).toBe('f')
    expect(chosen(bare, bare)).toBe('n')
    // 評価の無い問いは, 根拠に推論の結果を挙げていても選ばない
    expect(chosen({}, { evaluation: null, conclusions: [conclusionOf()] })).toBe('f')
  })
})

describe('見ている間に変わった所の文', () => {
  it('問題が付いたことと, 何で測るかが決まったことを伝える', () => {
    const names = { ...screenNames, ...themeNames }
    const problem = { id: NEXT_PROBLEM, name: '需要', missing: false }
    const changes = (question: Question) =>
      themeChanges(openThemeOf(), themeOf({ questions: [question] }), FIRST, names)
    expect(changes(openOf({ problem }))).toEqual(['この問いに、問題が付きました。'])
    expect(changes(openOf({ problem, evaluation: evaluationOf().id }))).toEqual([
      'この問いに、問題が付きました。',
      '何で測るかが決まりました。',
    ])
  })
})
