import type { AnswerSource } from '../lib/answer'
import type { Conclusion, Evaluation, Question, Theme } from '../lib/themes'

// テーマの画面のテストで使う値. 1 つ目の問いに答え, その答えを前提に 2 つ目の問いを調べている途中のテーマ

export const PROBLEM = '111111111111'
export const NEXT_PROBLEM = '222222222222'
export const THEME = 'aaaaaaaaaaaa'
export const FIRST = '000000000001'
export const SECOND = '000000000002'
export const RESULT = 'bbbbbbbbbbbb'
export const JOB = 'cccccccccccc'

/** 評価 */
export const evaluationOf = (changed: Partial<Evaluation> = {}): Evaluation => ({
  id: 'eeeeeeeeeeee',
  name: '売り場の誤差',
  metric: { name: '誤差', better: 'lower' },
  guards: [],
  method: 'fixed',
  conditions: null,
  data: { source: '/data/sales.csv', loader: null, options: null },
  set_aside: null,
  ...changed,
})

/** 評価に使う行を取り分けた後の評価 (答えを確定したときの評価は evaluationOf のまま) */
export const takenOf = (changed: Partial<Evaluation> = {}): Evaluation =>
  evaluationOf({
    data: {
      source: `/store/themes/${THEME}/evaluations/0f1e2d3c4b5a/sales_evaluation.csv`,
      loader: 'csv',
      options: {},
    },
    set_aside: {
      problem: PROBLEM,
      original: evaluationOf().data!,
      rest: {
        source: `/store/themes/${THEME}/evaluations/0f1e2d3c4b5a/sales_rest.csv`,
        loader: 'csv',
        options: {},
      },
      evaluation_digest: 'a'.repeat(64),
      evaluation_rows: 598,
      rest_rows: 2402,
      excluded_rows: 0,
    },
    ...changed,
  })

/** 1 つ目の問いの答え */
export const conclusionOf = (changed: Partial<Conclusion> = {}): Conclusion => ({
  version: 1,
  confirmed_at: '2026-12-01T10:00:00+09:00',
  answer: '平日の発注には使える。',
  verdict: 'unclear',
  evidence: [
    {
      kind: 'result',
      id: RESULT,
      problem: { id: PROBLEM, name: '需要', missing: false },
      text: '需要の推論、2026-12-01 09:00: 誤差は 0.4',
    },
  ],
  limits: ['休日は確かめていない。'],
  next: null,
  basis: {
    question: {
      text: '発注に使ってよいか',
      line: 0.5,
      margin: null,
      compare: [],
      problem: { id: PROBLEM, name: '需要', missing: false },
    },
    evaluation: evaluationOf(),
    premises: [],
  },
  ...changed,
})

/** 答えを確定した 1 つ目の問い */
export const firstOf = (changed: Partial<Question> = {}): Question => ({
  id: FIRST,
  text: '発注に使ってよいか',
  kind: 'usable',
  evaluation: 'eeeeeeeeeeee',
  line: 0.5,
  margin: null,
  compare: [],
  problem: { id: PROBLEM, name: '需要', missing: false },
  passed: null,
  premises: [],
  kept: null,
  conclusions: [conclusionOf()],
  marks: [],
  ...changed,
})

/** 1 つ目の答えを前提に, 調べている途中の 2 つ目の問い */
export const secondOf = (changed: Partial<Question> = {}): Question => ({
  ...firstOf(),
  id: SECOND,
  text: '天気を足すと誤差が下がるか',
  problem: { id: NEXT_PROBLEM, name: '天気を足すと誤差が下がるか', missing: false },
  premises: [{ question: FIRST, conclusion: 1 }],
  conclusions: [],
  ...changed,
})

/** テーマ */
export const themeOf = (changed: Partial<Theme> = {}): Theme => ({
  id: THEME,
  revision: 'r1',
  broken: false,
  reason: null,
  file: null,
  goal: '売り切れを減らす',
  scope: null,
  created_at: '2026-12-01T10:00:00+09:00',
  updated_at: '2026-12-01T10:00:00+09:00',
  evaluations: [evaluationOf()],
  questions: [firstOf(), secondOf()],
  ...changed,
})

/** まだテーマの無い問題の, 答えと次の問いを決める画面の元の値 */
export const sourceOf = (changed: Partial<AnswerSource> = {}): AnswerSource => {
  const { id: _, set_aside: __, ...evaluation } = evaluationOf()
  return {
    problem: { id: PROBLEM, name: '需要' },
    theme: null,
    question: null,
    result: { id: RESULT, level: 'good' },
    renewed: false,
    draft: {
      goal: '売り切れを減らす',
      question: {
        kind: 'usable',
        texts: {
          usable: '発注に使ってよいか',
          choose: '発注にどれを使うか',
          describe: '発注にどこまで役に立つか',
        },
      },
      evaluation,
      answer: '12 店のうち 3 店で発注を増やす。',
      verdict: 'unclear',
      evidence: [
        {
          kind: 'result',
          id: RESULT,
          problem: PROBLEM,
          text: '需要の推論、2026-12-01 09:00: 誤差は 0.4',
          name: '需要の推論',
          created_at: '2026-12-01T09:00:00',
          path: `/results/${RESULT}`,
        },
        {
          kind: 'experiment',
          id: JOB,
          problem: PROBLEM,
          text: '需要の実験、2026-12-01 08:00: 差がある',
          name: '需要の実験',
          created_at: '2026-12-01T08:00:00',
          path: `/jobs/${JOB}`,
        },
      ],
      limits: ['休日は確かめていない。'],
    },
    verdicts: ['good', 'unclear', 'bad'],
    undecided: null,
    sets_aside: false,
    ...changed,
  }
}
