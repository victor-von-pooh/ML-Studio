import {
  FIRST,
  JOB,
  PROBLEM,
  RESULT,
  SECOND,
  conclusionOf,
  evaluationOf,
  firstOf,
  sourceOf,
  themeOf,
} from '../test/themes'
import {
  answerBody,
  evidenceOf,
  formErrors,
  initialForm,
  isStuck,
  isUnchanged,
  keptAnswer,
  readDraft,
  verdictOf,
  writeDraft,
  type AnswerForm,
} from './answer'

const undecided = { reason: '正解が足りません。', next: '行を足してください。', path: null }

/** 1 つ目の問いの答えを見直すときの元の値 */
const again = (question = firstOf()) =>
  sourceOf({ theme: themeOf({ questions: [question] }), question: FIRST })

/** 下書きのままの欄に, 触った欄を重ねる */
const formOf = (source = sourceOf(), changed: Partial<AnswerForm> = {}) => ({
  ...initialForm(source),
  ...changed,
})

describe('答えと次の問いの下書き', () => {
  it('初めての答えは, 推論の結果の下書きを入れる', () => {
    expect(initialForm(sourceOf())).toMatchObject({
      goal: '売り切れを減らす',
      text: '発注に使ってよいか',
      metric: '誤差',
      line: '',
      answer: '12 店のうち 3 店で発注を増やす。',
      verdict: 'unclear',
      limits: ['休日は確かめていない。'],
      nextText: '',
    })
  })

  it('答えた後は前の答えを入れ, 新しい推論の結果が出ていれば下書きを作り直す', () => {
    const source = again()
    expect(initialForm(source)).toMatchObject({ line: '0.5', answer: '平日の発注には使える。' })
    expect(evidenceOf(source).map((item) => item.id)).toEqual([RESULT])
    // 根拠の名前と, 中身を開くパスは下書きから足す
    expect(evidenceOf(source)[0]).toMatchObject({ name: '需要の推論', problem: PROBLEM })

    const evidence = conclusionOf().evidence.map((item) => ({ ...item, id: 'dddddddddddd' }))
    const old = again(firstOf({ conclusions: [conclusionOf({ evidence })] }))
    expect(keptAnswer(old)).toBeNull()
    expect(initialForm(old).answer).toBe('12 店のうち 3 店で発注を増やす。')
    expect(evidenceOf(old).map((item) => item.id)).toEqual([RESULT, JOB])
  })
})

describe('答えを確定できるか', () => {
  it('線が無い間は「使ってよい」を選べず, 選んでいたものは選んでいないとみなす', () => {
    expect(verdictOf(formOf(sourceOf(), { verdict: 'good' }))).toBeNull()
    expect(verdictOf(formOf(sourceOf(), { verdict: 'good', line: '0.5' }))).toBe('good')
    expect(verdictOf(formOf(sourceOf(), { verdict: 'bad' }))).toBe('bad')
    expect(verdictOf(formOf(sourceOf(), { kind: 'describe' }))).toBeNull()
  })

  it('言い切れない結果では, データで測る「使ってよいか」と「どれにするか」だけを止める', () => {
    const source = sourceOf({ undecided })
    expect(isStuck(source, formOf(source))).toBe(true)
    expect(isStuck(source, formOf(source, { kind: 'choose' }))).toBe(true)
    expect(isStuck(source, formOf(source, { kind: 'describe' }))).toBe(false)
    expect(isStuck(sourceOf(), formOf())).toBe(false)
    const human = {
      ...source,
      draft: { ...source.draft, evaluation: evaluationOf({ method: 'human' }) },
    }
    expect(isStuck(human, formOf(human))).toBe(false)
  })

  it('足りない欄ごとに, 何を書けばよいかを返す', () => {
    expect(formErrors(sourceOf(), formOf())).toEqual({})
    expect(
      formErrors(
        sourceOf(),
        formOf(sourceOf(), {
          goal: ' ',
          text: '',
          metric: '',
          line: '半分',
          verdict: null,
          answer: '',
          nextText: '次',
          nextKind: 'choose',
        }),
      ),
    ).toEqual({
      goal: '目指すことを書いてください。',
      text: '問いを書いてください。',
      metric: '測る項目の名前を書いてください。',
      line: '線は数で書いてください。',
      verdict: '答えを 3 つから選んでください。',
      answer: '答えを書いてください。',
      nextCompare: '比べるものを 1 行に 1 つ書いてください。',
    })
  })

  it('答えを変えていなければ次の問いを求め, 見直しが必要なら同じ文でも確定し直せる', () => {
    const source = again()
    expect(isUnchanged(source, formOf(source))).toBe(true)
    expect(formErrors(source, formOf(source))).toEqual({
      nextText: '次の問いを書いてください。',
    })
    expect(isUnchanged(source, formOf(source, { line: '0.4' }))).toBe(false)
    expect(isUnchanged(source, formOf(source, { limits: [] }))).toBe(false)
    const marked = again(firstOf({ marks: [{ target: 'question', id: FIRST }] }))
    expect(isUnchanged(marked, formOf(marked))).toBe(false)
    expect(isUnchanged(sourceOf(), formOf())).toBe(false)
  })
})

describe('送る内容', () => {
  it('テーマが無ければ目指すことと評価を送り, 次の問いには同じ線を引き継ぐ', () => {
    const form = formOf(sourceOf(), {
      metric: '売り切れの数',
      line: '３',
      limits: ['休日は確かめていない。', '  '],
      nextText: ' 天気を足すと減るか ',
    })
    const body = answerBody(sourceOf(), form)
    expect(body).toMatchObject({
      goal: '売り切れを減らす',
      evaluation: { metric: { name: '売り切れの数', better: 'lower' }, method: 'fixed' },
      question: { text: '発注に使ってよいか', kind: 'usable', line: 3 },
      conclusion: { verdict: 'unclear', limits: ['休日は確かめていない。'] },
      next_question: { text: '天気を足すと減るか', kind: 'usable', line: 3, compare: [] },
    })
    expect(body).not.toHaveProperty('revision')
    // 画面に出すための名前とパスは送らない
    expect(body.conclusion?.evidence[0]).toEqual({
      kind: 'result',
      id: RESULT,
      problem: PROBLEM,
      text: '需要の推論、2026-12-01 09:00: 誤差は 0.4',
    })
  })

  it('テーマがあれば見ていたバージョンを送り, 変えていない答えは送らない', () => {
    const source = again()
    const body = answerBody(
      source,
      formOf(source, { nextText: 'どの棚から始めるか', nextKind: 'choose', nextCompare: 'A\nB' }),
    )
    expect(body).toMatchObject({
      revision: 'r1',
      conclusion: null,
      next_question: { kind: 'choose', line: null, compare: ['A', 'B'] },
    })
    expect(body).not.toHaveProperty('goal')
    expect(body).not.toHaveProperty('evaluation')
    expect(answerBody(source, formOf(source, { answer: '使えない。' })).next_question).toBeNull()
  })

  it('まだ答えていない 2 つ目の問いは, テーマの問いの文と線を送る', () => {
    const source = sourceOf({ theme: themeOf(), question: SECOND })
    expect(answerBody(source, formOf(source))).toMatchObject({
      revision: 'r1',
      question: { text: '天気を足すと誤差が下がるか', line: 0.5 },
      conclusion: { answer: '12 店のうち 3 店で発注を増やす。' },
    })
  })
})

describe('書きかけ', () => {
  beforeEach(() => localStorage.clear())

  it('触った欄だけを問題ごとに残し, 空にすると消す', () => {
    writeDraft(PROBLEM, { answer: '使える。', limits: ['休日'] })
    expect(readDraft(PROBLEM)).toEqual({ answer: '使える。', limits: ['休日'] })
    expect(readDraft('222222222222')).toEqual({})
    writeDraft(PROBLEM, {})
    expect(localStorage).toHaveLength(0)
  })

  it('壊れた値と形の違う欄は除く', () => {
    localStorage.setItem(`studio-answer:${PROBLEM}`, '{')
    expect(readDraft(PROBLEM)).toEqual({})
    localStorage.setItem(`studio-answer:${PROBLEM}`, 'null')
    expect(readDraft(PROBLEM)).toEqual({})
    localStorage.setItem(
      `studio-answer:${PROBLEM}`,
      JSON.stringify({ answer: 3, limits: [1], verdict: 'maybe', kind: 'usable', toString: 'x' }),
    )
    expect(readDraft(PROBLEM)).toEqual({ kind: 'usable' })
  })
})
