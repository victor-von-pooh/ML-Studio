import type { AddedItems, Growth, Needed } from '../lib/adding'
import type { AnswerSource, Measured } from '../lib/answer'
import type { Sides } from '../lib/sides'
import type {
  Added,
  Conclusion,
  Evaluation,
  EvaluationData,
  LayerSource,
  MeasuredTable,
  NextChoice,
  Numbers,
  NumbersEvidence,
  Question,
  StartLayer,
  Theme,
} from '../lib/themes'

// テーマの画面のテストで使う値. 1 つ目の問いに答え, その答えを前提に 2 つ目の問いを調べている途中のテーマ

export const PROBLEM = '111111111111'
export const NEXT_PROBLEM = '222222222222'
export const THEME = 'aaaaaaaaaaaa'
export const FIRST = '000000000001'
export const SECOND = '000000000002'
export const THIRD = '000000000003'
export const RESULT = 'bbbbbbbbbbbb'
export const BUNDLE = 'eeeeeeeeeeee'
export const JOB = 'cccccccccccc'
/** 前のモデルの推論の結果 */
export const PREVIOUS = 'eeeeeeeeeeee'
/** 2 つ目の問いで決めた, 別の評価 */
export const OTHER = 'ffffffffffff'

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
  simulated_at: null,
  added: [],
  dropped: [],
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
      added_rows: 0,
    },
    ...changed,
  })

/** 評価に使う行に, 後から集めた 40 行を足した, 新しい評価 (`mark` は, 足した後の行を見分ける文字) */
export const grownOf = (
  before: Evaluation = takenOf(),
  mark = 'd',
  changed: Partial<Evaluation> = {},
): Evaluation => {
  const { set_aside: made } = before
  const digest = mark.repeat(64)
  const [source, data] = ['later', 'evaluation'].map((name) => ({
    source: `/store/themes/${THEME}/evaluations/${mark.repeat(12)}/${name}.csv`,
    loader: 'csv',
    options: {},
  })) as [EvaluationData, EvaluationData]
  const added: Added = {
    evaluation: before.id,
    evaluation_data: before.data!,
    evaluation_digest: made!.evaluation_digest,
    base_digest: made!.evaluation_digest,
    problem: NEXT_PROBLEM,
    source,
    source_digest: 'f'.repeat(64),
    data,
    digest,
    before_rows: made!.evaluation_rows,
    lost: {},
    lost_added_rows: 0,
    given_rows: 42,
    added_rows: 40,
    left_out: { rest: 2 },
    key_columns: ['store_id'],
    models: [
      { problem: PROBLEM, result: PREVIOUS, bundle: BUNDLE, data_digest: 'e'.repeat(64) },
      { problem: NEXT_PROBLEM, result: RESULT, bundle: BUNDLE, data_digest: 'e'.repeat(64) },
    ],
    undecided: {
      measurement: 'm-1',
      metric: before.metric,
      value: { value: 0.4, low: 0.35, high: 0.45 },
      gap: { value: -0.01, low: -0.04, high: 0.02 },
    },
    added_at: '2026-12-20T10:00:00+09:00',
  }
  return {
    ...before,
    id: mark.repeat(12),
    data,
    set_aside: {
      ...made!,
      evaluation_digest: digest,
      evaluation_rows: made!.evaluation_rows + 40,
      added_rows: made!.added_rows + 40,
    },
    added: [...before.added, added],
    ...changed,
  }
}

/** 使う人が書いた数の表 (幅と件数は, 1 行目だけに書いてある) */
export const tableOf = (changed: Partial<Numbers> = {}): Numbers => ({
  what: '8 月の売り切れの回数',
  how: '販売の記録から、在庫が 0 になった日を数えた',
  origin: 'manual',
  unit: '回',
  counted: '営業日',
  measured_on: '2026-09-01',
  rows: [
    { name: '駅前', value: 12, low: 9, high: 15, count: 31 },
    { name: '郊外', value: 1204.5, low: null, high: null, count: null },
  ],
  source: null,
  ...changed,
})

/** 層ごとに測った表の元 */
export const layerSourceOf = (changed: Partial<LayerSource> = {}): LayerSource => ({
  id: 'a'.repeat(32),
  model: {
    kind: 'audio',
    rate: 16000,
    name: 'someone/speech',
    revision: 'main',
    commit: 'c0ffee1234567',
    bundle: null,
    title: null,
  },
  data: { source: '/data/voices', loader: 'audio_folder', options: { sample_rate: 16000 } },
  target: '高さ',
  best: '層 8',
  even: ['層 12'],
  layer: { name: '層 8', node: null, layer: 8 },
  notes: ['公開のモデルが何で学習したかは分かりません。', '2 個の層から選びました。'],
  ...changed,
})

/** 1 つ目の問いの答えで選んだ, 次の問いの問題を始められる層 */
export const startLayerOf = (changed: Partial<StartLayer> = {}): StartLayer => {
  const { id, model, layer, data, target } = layerSourceOf()
  return { question: FIRST, measure: id, model, layer: layer!, data, target, ...changed }
}

/** 層ごとに測った数の表 */
export const layersOf = (
  source: Partial<LayerSource> = {},
  changed: Partial<Numbers> = {},
): MeasuredTable => ({
  ...tableOf({
    what: '層ごとの高さの誤差',
    how: 'どの層も同じ分け方で測った',
    origin: 'layers',
    unit: null,
    counted: '人',
    rows: [
      { name: '層 0', value: 40, low: 36, high: 44, count: 200 },
      { name: '層 8', value: 12, low: 10, high: 14, count: 200 },
      { name: '層 12', value: 13, low: 11, high: 15, count: 200 },
    ],
    ...changed,
  }),
  source: layerSourceOf(source),
})

/** 層ごとに測った表と同じ測定の, 比べる相手の表 (選ぶ層が無いので, 元の後ろの項目は空) */
export const baselineOf = (source: Partial<LayerSource> = {}): MeasuredTable =>
  layersOf(
    { best: null, even: [], layer: null, notes: [], ...source },
    {
      what: '比べる相手の値',
      rows: [{ name: '中身を見ない答え', value: 52, low: 48, high: 56, count: 200 }],
    },
  )

/** 問題を作ったときに渡した行のうち, ほかの評価に使う行のこと (評価が 1 つのテーマの値) */
export const NO_OTHERS = { dropped_rows: null, left: null }

/** 渡した数の表の根拠 */
export const evidenceWith = (numbers: Numbers): NumbersEvidence => ({
  kind: 'numbers',
  id: null,
  problem: null,
  text: null,
  numbers,
})

/** 使う人が書いた数の表の根拠 */
export const numbersOf = (changed: Partial<Numbers> = {}): NumbersEvidence =>
  evidenceWith(tableOf(changed))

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
  carried: null,
  borrowed: null,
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

/** 1 つ目の問いの問題を引き継ぎ, 別のものを測る次の問い */
export const newChoiceOf = (): NextChoice => ({
  choice: 'new',
  compares_with: null,
  source: { question: FIRST, problem: { id: PROBLEM, name: '需要', missing: false } },
  start: { kind: 'carried', evaluation: null },
})

/** 答えを確定した 1 つ目の問い */
export const firstOf = (changed: Partial<Question> = {}): Question => ({
  id: FIRST,
  text: '発注に使ってよいか',
  kind: 'usable',
  evaluation: 'eeeeeeeeeeee',
  evaluation_choice: null,
  line: 0.5,
  margin: null,
  compare: [],
  problem: { id: PROBLEM, name: '需要', missing: false },
  compares_with: null,
  switched_from: null,
  next_choices: [newChoiceOf()],
  source: null,
  start: null,
  layers: [],
  begun: null,
  borrows: false,
  passed: null,
  premises: [],
  kept: null,
  conclusions: [conclusionOf()],
  marks: [],
  unkeepable: null,
  ...changed,
})

/** 1 つ目の答えを前提に, 調べている途中の 2 つ目の問い */
export const secondOf = (changed: Partial<Question> = {}): Question => ({
  ...firstOf(),
  id: SECOND,
  text: '天気を足すと誤差が下がるか',
  problem: { id: NEXT_PROBLEM, name: '天気を足すと誤差が下がるか', missing: false },
  source: { question: FIRST, problem: { id: PROBLEM, name: '需要', missing: false } },
  compares_with: FIRST,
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
  units: { eeeeeeeeeeee: '行' },
  ...changed,
})

/** 1 つ目の問いの評価に戻る次の問い */
export const backChoiceOf = (changed: Partial<NextChoice> = {}): NextChoice => ({
  ...newChoiceOf(),
  choice: 'eeeeeeeeeeee',
  compares_with: FIRST,
  start: { kind: 'carried', evaluation: 'eeeeeeeeeeee' },
  ...changed,
})

/** 1 つ目の問いと別のものを測って答えた, 2 つ目の問い */
export const switchedOf = (changed: Partial<Question> = {}): Question =>
  secondOf({
    text: '来る人の数も当たるか',
    evaluation: OTHER,
    line: 0.8,
    compares_with: null,
    switched_from: FIRST,
    next_choices: [
      {
        ...newChoiceOf(),
        source: {
          question: SECOND,
          problem: { id: NEXT_PROBLEM, name: '来る人の数', missing: false },
        },
      },
      backChoiceOf(),
    ],
    conclusions: [conclusionOf({ answer: '来る人の数も当たる。' })],
    ...changed,
  })

/** 1 つ目の問いの評価に戻った, まだ答えていない 3 つ目の問い */
export const returnedOf = (changed: Partial<Question> = {}): Question =>
  secondOf({
    id: THIRD,
    text: '天気を足すと誤差が下がるか',
    problem: { id: '333333333333', name: '天気を足す', missing: false },
    compares_with: FIRST,
    switched_from: SECOND,
    premises: [{ question: SECOND, conclusion: 1 }],
    ...changed,
  })

/** 1 つ目の問い, 別のものを測る 2 つ目の問い, 1 つ目の評価に戻る 3 つ目の問いのテーマ */
export const switchedThemeOf = (changed: Partial<Theme> = {}): Theme =>
  themeOf({
    evaluations: [
      evaluationOf({ name: '「需要」の評価' }),
      evaluationOf({
        id: OTHER,
        name: '「来る人の数」の評価',
        metric: { name: '当たった割合', better: 'higher' },
      }),
    ],
    units: { eeeeeeeeeeee: '行', [OTHER]: '行' },
    questions: [firstOf(), switchedOf(), returnedOf()],
    ...changed,
  })

/** 1 つ目の問いの問題を引き継いで, これから問題を作れることの値 */
export const carriedOf = (): Pick<Question, 'source' | 'start'> => ({
  source: { question: FIRST, problem: { id: PROBLEM, name: '需要', missing: false } },
  start: { kind: 'carried', evaluation: 'eeeeeeeeeeee' },
})

/** 問題も評価も無い, まだ答えていない 1 つ目の問い */
export const openOf = (changed: Partial<Question> = {}): Question => ({
  ...firstOf(),
  text: '先月、売り切れは何回あったか',
  kind: 'describe',
  evaluation: null,
  line: null,
  problem: null,
  next_choices: [],
  start: { kind: 'blank', evaluation: null },
  conclusions: [],
  ...changed,
})

/** 問題の無い問いの答え */
export const openConclusionOf = (changed: Partial<Conclusion> = {}): Conclusion => {
  const { text, line, margin, compare } = openOf()
  return conclusionOf({
    answer: '駅前の店で 12 回あった。',
    verdict: null,
    evidence: [],
    limits: ['先月だけの数。'],
    basis: {
      question: { text, line, margin, compare, problem: null },
      evaluation: null,
      premises: [],
    },
    ...changed,
  })
}

/** 問題の無い問いから始めたテーマ */
export const openThemeOf = (changed: Partial<Theme> = {}): Theme =>
  themeOf({ evaluations: [], units: {}, questions: [openOf()], ...changed })

/** 前のモデルと同じ行で測った結果 */
export const measuredOf = (changed: Partial<Measured> = {}): Measured => ({
  measurement: 'm1',
  name: '前のモデルと同じ行で測った結果',
  reason: null,
  separable: false,
  report: {
    headline: '前のモデルより、誤差が 0.08 小さくなりました（差の幅は 0.05〜0.12）。',
    detail: null,
    compared: true,
    lead: 'どのモデルも学習に使っていない、評価用の同じ 598 行で測りました。',
    inputs: null,
    settings: null,
    metric: '誤差',
    better: 'lower',
    rows: [
      { name: '新しいモデル', value: '0.320', width: '0.290〜0.350', note: null },
      { name: '前のモデル', value: '0.400', width: null, note: null },
      {
        name: '今のやり方',
        value: null,
        width: null,
        note: '今のやり方をデータで書いていません。',
      },
    ],
    guards: ['しきい値「時間」は、測っていません。'],
    notes: ['評価に使う行が少ないので、幅が広めです。'],
    width: '幅は 90% 信頼区間です。',
  },
  sides: null,
  trials: null,
  lineup: null,
  items: { reason: '今の行で言い切れているので、評価に行は足せません。', left: [], notes: [] },
  growth: null,
  added_rows: 0,
  draft: {
    answer: '使ってよい線に届いています。',
    verdict: 'good',
    evidence: [
      {
        kind: 'measurement',
        id: 'm1',
        problem: PROBLEM,
        text: '評価用の同じ 598 行で測りました。',
        name: '同じ行で測った結果',
        created_at: '2026-12-02T09:00:00',
        path: null,
      },
      ...sourceOf().draft.evidence,
    ],
    limits: ['評価に使う行が少ないので、幅が広めです。', '休日は確かめていない。'],
  },
  verdicts: ['good', 'unclear', 'bad'],
  undecided: null,
  ground: '前のモデルと同じ行で測った結果が「使ってよい」',
  needs_line: false,
  keeps: false,
  cautions: ['評価に使う行が少ないので、幅が広めです。'],
  fixed: [],
  unfit: [],
  improved: true,
  worsened: false,
  ...changed,
})

/** 足す前に画面に出すもの */
export const growthOf = (changed: Partial<Growth> = {}): Growth => ({
  next: '前のモデルとの差がはっきりしません。',
  widens: true,
  looks: 0,
  columns: ['store', 'day', 'price'],
  key_columns: ['store'],
  pair: false,
  ...changed,
})

/** 足す数の目安 (120 行ほど足せば言い切れそうなとき) */
export const neededOf = (changed: Partial<Needed> = {}): Needed => ({
  rows: 120,
  small: false,
  times: 100,
  ...changed,
})

/** 差がはっきりせず, 後から集めた行を足せる, 測った結果 */
export const unsureOf = (
  growth: Partial<Growth> = {},
  changed: Partial<Measured> = {},
): Measured => ({
  ...measuredOf(),
  verdicts: [],
  undecided: {
    reason: '前のモデルとの差がはっきりしません。',
    next: '評価用の行を増やすと、はっきりすることがあります。',
    path: null,
  },
  items: { reason: null, left: [], notes: [] },
  growth: growthOf(growth),
  ...changed,
})

/** 評価に 120 行を足した結果 */
export const addedOf = (changed: Partial<AddedItems> = {}): AddedItems => ({
  added: 120,
  given: 150,
  left_out: [
    { name: 'learned', text: 'どれかのモデルが学習に使った行', count: 20 },
    { name: 'unlabeled', text: '正解の無い行', count: 10 },
  ],
  before: 598,
  after: 718,
  unused_columns: ['memo'],
  notes: ['列「price」の値の書き方が、今までと違います。'],
  unit: '行',
  reason: null,
  source: null,
  revision: 'r2',
  ...changed,
})

/** 前のモデルと同じ行で測ってから答える, 2 つ目の問いの元の値 (測り終えるまで, 下書きは空) */
export const measuringOf = (changed: Partial<AnswerSource> = {}): AnswerSource => {
  const source = sourceOf()
  const asked = secondOf({ problem: { id: PROBLEM, name: '需要', missing: false } })
  return {
    ...source,
    theme: themeOf({ evaluations: [takenOf()], questions: [firstOf({ problem: null }), asked] }),
    question: SECOND,
    draft: { ...source.draft, answer: '', verdict: null, evidence: [], limits: [] },
    verdicts: [],
    ground: '',
    needs_line: false,
    measures: true,
    compares: true,
    rows: 598,
    previous: { id: NEXT_PROBLEM, name: '前の需要', result: PREVIOUS },
    ...changed,
  }
}

/** 2 つのモデルが作ったものを見比べてから答える, 2 つ目の問いの元の値 */
export const sidingOf = (changed: Partial<AnswerSource> = {}): AnswerSource =>
  measuringOf({ sided: true, rows: null, ...changed })

/** 見比べの様子 (渡さなければ, まだ始めていない) */
const sidesOf = (changed: Partial<Sides> = {}): Sides => ({
  state: 'none',
  path: null,
  made: 0,
  answered: 0,
  total: 0,
  error: null,
  can_add: false,
  alike: '',
  headline: '',
  rows: [],
  gap: '',
  notice: '',
  ...changed,
})

/** 見比べ終える前の, 2 つ目の問いの答えの元 (「どれにするか」にはまだ答えられない) */
export const uncountedOf = (
  sides: Partial<Sides> = {},
  changed: Partial<Measured> = {},
): Measured =>
  measuredOf({
    measurement: null,
    name: null,
    report: null,
    sides: sidesOf(sides),
    draft: { ...sourceOf().draft, verdict: null },
    cautions: [],
    fixed: ['前のモデルが作ったものとは見比べていません。'],
    ground: '',
    improved: false,
    worsened: false,
    ...changed,
  })

/** 30 組を見比べ終えて, 新しいモデルのほうが良いと言えるときの, 答えの元 */
export const countedOf = (
  sides: Partial<Sides> = {},
  changed: Partial<Measured> = {},
): Measured => {
  const counted =
    '30 組を見比べて、新しいモデルが 22 組、前のモデルが 5 組、同じくらいが 3 組でした。'
  return uncountedOf(
    {
      state: 'counted',
      path: '/side-by-side/s1',
      made: 30,
      answered: 30,
      total: 30,
      headline: '新しいモデルのほうが良いと言えます。',
      rows: [
        { name: '新しいモデル', count: 22 },
        { name: '前のモデル', count: 5 },
        { name: '同じくらい', count: 3 },
      ],
      gap: '選ばれた割合の差は +57 ポイントです。',
      ...sides,
    },
    {
      measurement: 's1',
      name: '見比べた結果',
      draft: {
        answer: `新しいモデルを選びます。${counted}`,
        verdict: null,
        evidence: [
          {
            kind: 'measurement',
            id: 's1',
            problem: PROBLEM,
            text: counted,
            name: '見比べた結果',
            created_at: '2026-12-02T09:00:00',
            path: null,
          },
          ...sourceOf().draft.evidence,
        ],
        limits: ['休日は確かめていない。'],
      },
      fixed: ['見た人は 1 人です。'],
      unfit: ['前のモデルが作ったものとは見比べていません。'],
      improved: true,
      worsened: false,
      ...changed,
    },
  )
}

/** 前のモデルが無い 1 つ目の問いで, 評価用の行で測った結果 */
export const aloneOf = (changed: Partial<Measured> = {}): Measured => {
  const measured = measuredOf()
  const name = '評価用の行で測った結果'
  const evidence = measured.draft.evidence[0]!
  return {
    ...measured,
    name,
    report: {
      ...measured.report!,
      headline: '誤差は 0.320（0.290〜0.350）です。',
      lead: 'モデルが学習に使っていない 598 行で測りました。',
      rows: [
        { name: 'このモデル', value: '0.320', width: '0.290〜0.350', note: null },
        {
          name: '今のやり方',
          value: null,
          width: null,
          note: '今のやり方をデータで書いていません。',
        },
        { name: '簡単なやり方（平均を返すモデル）', value: '0.600', width: null, note: null },
      ],
      guards: [],
      notes: [],
    },
    draft: {
      ...measured.draft,
      evidence: [{ ...evidence, name }, ...sourceOf().draft.evidence],
      limits: ['休日は確かめていない。'],
    },
    ground: `${name}が「使ってよい」`,
    cautions: [],
    ...changed,
  }
}

/** 評価用の行で測ってから答える, まだテーマの無い問題の元の値 (測り終えるまで, 下書きは空) */
export const startingOf = (changed: Partial<AnswerSource> = {}): AnswerSource => {
  const source = sourceOf()
  return {
    ...source,
    draft: { ...source.draft, answer: '', verdict: null, evidence: [], limits: [] },
    verdicts: [],
    ground: '',
    needs_line: false,
    measures: true,
    metrics: [
      { name: '誤差', better: 'lower', label: '誤差（小さいほど良い）', note: null },
      { name: '当たった割合', better: 'higher', label: '当たった割合', note: null },
    ],
    ...changed,
  }
}

/** まだテーマの無い問題の, 答えと次の問いを決める画面の元の値 */
export const sourceOf = (changed: Partial<AnswerSource> = {}): AnswerSource => {
  const { name, metric, guards, method, conditions, data } = evaluationOf()
  const evaluation = { name, metric, guards, method, conditions, data }
  return {
    problem: { id: PROBLEM, name: '需要' },
    theme: null,
    question: null,
    result: { id: RESULT, level: 'good', bundle: BUNDLE },
    models: 1,
    left_runs: 0,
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
    ground: '推論の結果の判定が「成功」',
    needs_line: true,
    keeps: false,
    cautions: [],
    fixed: [],
    unfit: [],
    improved: false,
    worsened: false,
    measures: false,
    sided: false,
    way: null,
    trial: false,
    policy: false,
    environment: null,
    period: false,
    compares: false,
    rows: null,
    unit: '行',
    unmatched: null,
    previous: null,
    reverted: false,
    lent: null,
    lends: false,
    origin: null,
    new_origin: null,
    sets_aside: false,
    metrics: [],
    ...changed,
  }
}
