import type { Growth, Items } from './adding'
import { EMPTY_LAYERS_DRAFT, isLayersDraft, type LayersDraft } from './layers'
import type { ScreenNames } from './names'
import {
  answerTableOf,
  hasTableErrors,
  isAnswerTable,
  isBlankForm,
  isSameTables,
  measuredNotes,
  numbersEvidence,
  settledTable,
  tableLimits,
  type AnswerTable,
} from './numbers'
import type { Sides, Ways } from './sides'
import { readStorage, writeStorage } from './storage'
import type { Trials } from './trials'
import {
  ANSWER_VERDICTS,
  MODEL_PICKS,
  NEW_MEASURE,
  NEXT_WAYS,
  QUESTION_KINDS,
  choiceBody,
  comparedText,
  evaluationChanges,
  evaluationNameOf,
  followingWith,
  isModelGone,
  keepsChoice,
  latestOf,
  linesOf,
  madeOf,
  nextChoiceOf,
  numberOf,
  questionChanges,
  sameValue,
  sideOf,
  tablesOf,
  themeChanges,
  wordsOf,
  type AnswerVerdict,
  type Better,
  type Conclusion,
  type EvaluationInput,
  type Evidence,
  type MadeEvidence,
  type MeasureChoice,
  type Metric,
  type ModelPick,
  type NextChoice,
  type NextWay,
  type Positive,
  type Question,
  type QuestionKind,
  type Theme,
} from './themes'
import { nounOf, type Unit } from './units'

// 答えと次の問いを決める画面の値. 下書きから欄の値を作り, 書きかけを残し, 送る内容を組む

/** 根拠の下書き (`path` は中身を開く, 段階の中のパス) */
export interface EvidenceDraft extends MadeEvidence<string> {
  name: string
  created_at: string | null
  path: string | null
}

/** 答えの下書きと, 選べる答え */
interface AnswerParts {
  /** 「使ってよいか」で選べる答え (言い切れなければ空) */
  verdicts: AnswerVerdict[]
  /**
   * 「どうなっているか」のほかの問い方で, 言い切れない理由と, 次にすることと, 戻る先 (言い切れれば null.
   * 戻る先が無ければ `path` は null)
   */
  undecided: { reason: string; next: string; path: string | null } | null
  /** 選べる答えを決めたもの (「推論の結果の判定が「成功」」のように, 「なので、」と続く形) */
  ground: string
  /** 「使ってよい」と答えるのに, 線が要るか */
  needs_line: boolean
  /** 前に確定した答えの文と根拠が, 今の結果と線でもそのまま使えるか (確定した答えが無いか, 測り終えていなければ偽) */
  keeps: boolean
  /** 限界の下書きのうち, 測った結果か, 測れなかったことについての注意 */
  cautions: string[]
  /** 確定する答えの限界に必ず残す文 (見比べるか, 方策を動かして答える問いだけ. 画面では消せない) */
  fixed: string[]
  /** 前の答えの限界にあっても, 今は当てはまらない文 */
  unfit: string[]
  /** 測った結果が, 前のモデルから新しいモデルへ替えるものか (測れていなければ偽) */
  improved: boolean
  /** 前のモデルより悪くなったか (前のモデルのほうが良いと言えるか, 損得で行動を決める問題で得が減った. 測れていなければ偽) */
  worsened: boolean
}

/** 答えの下書きの欄 */
interface ConclusionDraft {
  answer: string
  verdict: AnswerVerdict | null
  evidence: EvidenceDraft[]
  limits: string[]
}

/** 同じ行で測った値の表の 1 行 (測れなければ `value` は null で, `note` に理由) */
export interface ReportRow {
  name: string
  value: string | null
  /** 値の幅 (出せなければ null) */
  width: string | null
  note: string | null
}

/** 前のモデルと同じ行で測った結果 (数と文は ML-Studio の API が作り, 画面はそのまま並べる) */
export interface Report {
  /** 前のモデルより良くなったかの文 */
  headline: string
  /** 前のモデルと比べられない理由の続き (次にすることなど. 無ければ null) */
  detail: string | null
  /** 前のモデルと比べられたか */
  compared: boolean
  /** 何行で測ったかの文 */
  lead: string
  /** 片方のモデルだけが入力に使う列の文 (違いが無いか, 分からなければ null) */
  inputs: string | null
  /** 2 つのモデルの学習の設定の違いの文 (違いが無いか, 分からなければ null) */
  settings: string | null
  metric: string
  better: Better
  rows: ReportRow[]
  /** しきい値の文 */
  guards: string[]
  /** 読むときの注意 */
  notes: string[]
  /** 幅の決め方の文 */
  width: string
}

/** 並べた表の 1 行 (同じ評価用の行で測った 1 つのモデル) */
export interface LineupRow {
  /** 推論の結果の識別子 (前のモデルは選べないので null) */
  result: string | null
  name: string
  /** ほかのモデルと違う設定の文 (違いが無いか, 分からなければ null) */
  settings: string | null
  value: string | null
  width: string | null
  note: string | null
  /** 前のモデルとの差 (前のモデルが無ければ, 選んでいるモデルとの差. 比べていなければ null) */
  gap: string | null
  gap_width: string | null
  /** 差の向き (reached は良い, missed は悪い, unsure ははっきりしない) */
  side: 'reached' | 'missed' | 'unsure' | null
}

/** 同じ問題で作ったモデルを並べて比べた様子 (数と文は ML-Studio の API が作り, 画面はそのまま並べる) */
export interface Lineup {
  headline: string
  metric: string
  better: Better
  /** 差の相手が, 前のモデルか (偽なら, 選んでいるモデル) */
  compares: boolean
  rows: LineupRow[]
  /** 並べられなかったモデルと, その理由 */
  left: { result: string; name: string; reason: string }[]
  /** まだ測り終えていないモデルがあるか */
  waiting: boolean
  /** 並べる上限を超えて, 並べなかったモデルの数 */
  more: number
  /** 幅の決め方の文 */
  width: string
}

/** `POST /api/studio/problems/{識別子}/measurement` の応答 */
export interface Measured extends AnswerParts {
  /** 測った結果の番号 (測れなければ null で, `reason` に理由) */
  measurement: string | null
  /** 測った結果の呼び方 (「前のモデルと同じ行で測った結果」のように, 「から」と続く形. 測れなければ null) */
  name: string | null
  reason: string | null
  /** 評価用の行を除いたデータに替えて学習し直せば, 前のモデルと比べられるか, 言い切れるようになるか */
  separable: boolean
  report: Report | null
  /** 2 つのモデルが作ったものの見比べの様子 (見比べて答える問いでなければ null) */
  sides: Sides | null
  /** 方策を環境で動かした様子 (方策を動かして答える問いでなければ null) */
  trials: Trials | null
  /** 同じ問題で作ったモデルを並べて比べた様子 (モデルが 1 つなら null) */
  lineup: Lineup | null
  /** 言い切れないときに, 後から集めた行を評価に足せるか */
  items: Items
  /** 足す前に出す目安と, 頼む欄の初めの値 (足せなければ null) */
  growth: Growth | null
  /** 今の評価に入っている, 後から足した行の数 */
  added_rows: number
  draft: ConclusionDraft
}

/** 前のモデルを作った問題と, そのモデルの推論の結果 */
export interface PreviousModel {
  id: string
  /** 問題の名前 (読めなければ null) */
  name: string | null
  result: string
}

/** 作り直さずに測っている, 前の問いで選んだモデル */
export interface Lent {
  /** モデルを作った問題 (答えている問いの問題とは違う) */
  problem: { id: string; name: string }
  /** モデルを選んだ問い */
  question: { id: string; text: string }
  /** 推論パッケージ (読めなければ null) */
  bundle: { id: string | null; name: string | null }
  /** 推論の結果の識別子 */
  result: string
  /** 選ぶまでに, 評価用の行で比べたモデルの数 */
  count: number
}

/** 選べる測る項目 (`note` は, 選んだときに添える文) */
export interface MetricChoice extends Omit<Metric, 'positive'> {
  label: string
  note: string | null
  /** 選べる測るクラス (1 つのクラスだけを見る項目にだけある) */
  classes?: Positive[]
}

/** `GET /api/studio/problems/{識別子}/answer` の応答 */
export interface AnswerSource extends AnswerParts {
  problem: { id: string; name: string }
  /** 問題が付いているテーマ (まだ無ければ null) */
  theme: Theme | null
  /** 問題が付いている問いの識別子 */
  question: string | null
  /** 答えの元にする推論の結果と, その判定の色と, 推論したモデルの推論パッケージ (無ければ null) */
  result: { id: string; level: string; bundle: string | null } | null
  /** 並べて比べるモデルの数 (並べない問いでは 1) */
  models: number
  /** 推論していないので, 並べて選べない学習の数 */
  left_runs: number
  /** 並べたモデルから人が選んだものの, 推論の結果の識別子 (画面が足す. 選んでいなければ無い) */
  chosen?: string
  /** 答えを確定した後に, 新しい推論の結果が出たか */
  renewed: boolean
  /** 評価用の行で測ってから答えるか (真なら, 答えの下書きと選べる答えは, 測り終えるまで空) */
  measures: boolean
  /** そのうち, 測る代わりに, 2 つのモデルが作ったものを人が見比べて答える問いか */
  sided: boolean
  /** 文を作るモデルを, 前のモデルと比べる方法の選択肢 (選べる問いでなければ null) */
  way: Ways | null
  /** そのうち, 方策を環境で動かして答える問いか (2 つ目からの問いでは, 前の方策も同じ環境で動かす) */
  trial: boolean
  /** 強化学習で学習した方策の問題か (答えの元は, 推論の結果でなく学習した実験になる) */
  policy: boolean
  /** 学習した環境をテーマに残すことの文 (テーマに付いていない方策の問題だけ. ほかは null) */
  environment: string | null
  /** 前のモデルと比べる, 2 つ目からの問いか */
  compares: boolean
  /** 評価用の行の代わりに, 学習に使っていない新しい期間で測る評価か (今は測れない問題でも真になる) */
  period: boolean
  /** 評価に取り分けた行の数 (取り分けていなければ null) */
  rows: number | null
  /** 評価に使うデータの数え方 */
  unit: Unit
  /** 前のモデルと同じ行では比べられない理由 (比べられるか, 比べる相手が無ければ null) */
  unmatched: string | null
  /** 次の問いに引き継ぐモデルとして選べる, 前のモデル (選べなければ null) */
  previous: (PreviousModel & { name: string }) | null
  /** この答えの根拠にモデルが無いときに, 次の問いの問題が始まる, 前のモデルを作った問題 (無ければ null) */
  origin: { id: string; name: string } | null
  /** `origin` の, 次の問いで測るものを替えて, 比べる相手が無くなるときの値 */
  new_origin: { id: string; name: string } | null
  /** 前の問いで選んだ前のモデルの問題が消えていて, 代わりに前の問いの新しいモデルと比べているか */
  reverted: boolean
  /** 作り直さずに測っている, 前の問いで選んだモデル (この問題で作ったモデルで答えるなら null) */
  lent: Lent | null
  /** この問いで選んだモデルを, 次の「使ってよいか」の問いで作り直さずに使えるか */
  lends: boolean
  /** 見ている, 評価用の行で測った結果の番号 (測り終えた結果を重ねたときだけ入る) */
  measurement?: string | null
  /** 測った結果の呼び方 (測った結果を重ねたときだけ入る) */
  measured_name?: string | null
  /** 数の表のある答えの限界に必ず残す文の全て (画面が足す. 使う人が書いた限界と見分ける) */
  table_limits?: string[]
  /** 並べて比べたモデルの名前 (測った結果を重ねたときだけ入る. 並べなければ空) */
  lined?: string[]
  draft: ConclusionDraft & {
    goal: string
    /** `texts` は問い方ごとの問いの文 */
    question: { kind: QuestionKind; texts: Record<QuestionKind, string> }
    evaluation: EvaluationInput
  }
  /** 次の問いへ進むときに, 評価に使う行を取り分けるか */
  sets_aside: boolean
  /** 選べる測る項目 (決まっていなければ空) */
  metrics: MetricChoice[]
}

/** 測った結果から答えを求めるときに送る, 書きかけの問い (`evaluation` は, 何で測るかがまだ決まっていないときだけ送る) */
export interface MeasureBody {
  kind: QuestionKind
  line: number | null
  margin: number | null
  evaluation?: EvaluationInput
  /** 並べたモデルから選んだものの, 推論の結果の識別子 (選んでいるときだけ送る) */
  chosen?: string
}

/** `POST /api/studio/problems/{識別子}/answer` の応答 */
export interface Answered {
  theme: Theme
  question: string
  /** `borrows` は, 次の問いに, 選んだモデルを作り直さずに答えられるか */
  next: { question: string; problem: string | null; borrows?: boolean } | null
  failure: string | null
}

/** 欄の値 (数と並びも, 書いたままの文で持つ) */
export interface AnswerForm {
  goal: string
  text: string
  kind: QuestionKind
  metric: string
  /** 測るクラスの値 (クラスを選ばない項目なら空) */
  positive: string
  better: Better
  line: string
  compare: string
  /** 「どれにするか」で, 気にしない差の範囲 */
  margin: string
  answer: string
  verdict: AnswerVerdict | null
  /** 答えの元にした数の表 (「どうなっているか」だけで送る) */
  tables: AnswerTable[]
  /** 層ごとの測定についての書きかけ (送らない) */
  layers: LayersDraft
  limits: string[]
  /** 次の問いに引き継ぐモデル (使う人が選んでいなければ null) */
  pick: ModelPick | null
  nextText: string
  nextKind: QuestionKind
  nextCompare: string
  /** 次の問いで何を測るか */
  nextMeasure: MeasureChoice
  /** 次の問いへの進み方 (選べない問いに替えることがあるので, 使うときは `nextWayOf` で読む) */
  nextWay: NextWay
}

/** 送れない欄と, その理由の文 */
export type FormErrors = Partial<Record<keyof AnswerForm, string>>

/** 推論の結果か, 測った結果を見て書く答えの欄 */
const ANSWER_FIELDS = ['answer', 'verdict', 'limits'] as const

/** 推論の結果か, 測った結果を見て決める欄 */
const RESULT_FIELDS = [...ANSWER_FIELDS, 'pick'] as const

type ResultField = (typeof RESULT_FIELDS)[number]

/** 欄を書いたときに見ていたもの */
export interface Seen {
  /** 推論の結果 (無ければ null) */
  result: string | null
  /** 前のモデルと同じ行で測った結果からの, 答えの下書きと根拠の文 (測らない問いか, 測り終える前なら null) */
  draft: string | null
}

/** 書きかけ */
export interface AnswerDraft {
  /** 使う人が触った欄の値 */
  touched: Partial<AnswerForm>
  /** 結果を見て書く欄ごとの, 書いたときに見ていたもの */
  seen: Partial<Record<ResultField, Seen>>
  /** 限界の欄に下書きから入った文 (使う人が書いた限界と見分ける) */
  given?: string[]
  /** 測った結果を見た後に初めて線か測る項目を直したときの, 測ったモデルの推論パッケージと, 直す前の線 */
  shown?: { bundle: string | null; line: string }
  /** 並べたモデルから選んだものの, 推論の結果の識別子 */
  chosen?: string
  /** 答えを確定した問いの問い方を選んだときに見ていた, 前の答えの番号 */
  reasked?: number
}

/** まだ何も書いていない書きかけ */
export const EMPTY_DRAFT: AnswerDraft = { touched: {}, seen: {} }

/**
 * 測り終えた結果からの下書きと選べる答えを, 画面の元の値に重ねる
 *
 * @param source - 画面の元の値
 * @param measured - 前のモデルと同じ行で測った結果 (測らないか, 測り終えていなければ null)
 */
export function withMeasured(source: AnswerSource, measured: Measured | null): AnswerSource {
  if (measured === null) return source
  const { draft, verdicts, undecided, ground, needs_line, keeps, improved, worsened } = measured
  return {
    ...source,
    verdicts,
    undecided,
    ground,
    needs_line,
    keeps,
    cautions: measured.cautions,
    fixed: measured.fixed,
    unfit: measured.unfit,
    improved,
    worsened,
    measurement: measured.measurement,
    measured_name: measured.name,
    lined: measured.lineup?.rows.map((row) => row.name) ?? [],
    draft: { ...source.draft, ...draft },
  }
}

/** 画面の元の値に, 並べたモデルから選んだものを足す (もう並びに無ければ, 選んでいないものとする) */
export function withPicked(source: AnswerSource, chosen: string | undefined): AnswerSource {
  return chosen !== undefined && source.result?.id === chosen ? { ...source, chosen } : source
}

/** 書きかけで選んでいるモデルを, 画面の元の値に合わせる */
export function draftPicked(source: AnswerSource, draft: AnswerDraft): AnswerDraft {
  const { chosen: _, ...rest } = draft
  return source.chosen === undefined ? rest : { ...rest, chosen: source.chosen }
}

/** 選んでいるモデルを送る形にする (選んでいなければ空) */
const chosenBody = ({ chosen }: AnswerSource): { chosen?: string } =>
  chosen === undefined ? {} : { chosen }

/** 選んだ測る項目で, 選べるクラス (クラスを選ばない項目なら空) */
export const classesOf = (source: AnswerSource, form: AnswerForm): Positive[] =>
  source.metrics.find((item) => item.name === form.metric)?.classes ?? []

/** 測るクラス (選んだクラスが選択肢に無ければ初めのもの. クラスを選ばない項目なら undefined) */
export function positiveOf(source: AnswerSource, form: AnswerForm): Positive | undefined {
  const classes = classesOf(source, form)
  return classes.find((item) => item.value === form.positive) ?? classes[0]
}

/** 測る項目の欄を重ねた, 何で測るかがまだ決まっていない問題の評価 */
function writtenEvaluation(source: AnswerSource, form: AnswerForm): EvaluationInput {
  const positive = positiveOf(source, form)
  const metric = { name: form.metric.trim(), better: form.better }
  return {
    ...source.draft.evaluation,
    metric: positive === undefined ? metric : { ...metric, positive },
  }
}

/** 測った結果から答えを求めるときに送る内容を作る (数になっていない線と範囲は, 無いものとして送る) */
export const measureBody = (source: AnswerSource, form: AnswerForm): MeasureBody => ({
  kind: form.kind,
  line: form.kind === 'usable' ? (numberOf(form.line) ?? null) : null,
  margin: form.kind === 'choose' ? (marginOf(form.margin) ?? null) : null,
  ...(isUnsettled(source) ? { evaluation: writtenEvaluation(source, form) } : {}),
  ...chosenBody(source),
})

/** 気にしない差の範囲の欄を出すか (ほかのモデルとの差を測って選ぶ問いだけ) */
export const asksMargin = (source: AnswerSource, form: AnswerForm): boolean =>
  form.kind === 'choose' &&
  source.measures &&
  (source.compares || source.models > 1) &&
  !source.sided

/** 方策の成功した割合の線を, 0 から 1 でなく百分率で書いたか */
function isPercent(source: AnswerSource, form: AnswerForm): boolean {
  const line = numberOf(form.line)
  const rated = source.policy && evaluationOf(source).metric.name === 'success'
  return rated && typeof line === 'number' && (line < 0 || line > 1)
}

/** 気にしない差の範囲を数にする (0 より小さいか, 数でなければ undefined) */
function marginOf(text: string): number | null | undefined {
  const value = numberOf(text)
  return typeof value === 'number' && value < 0 ? undefined : value
}

/** 前の問いで選んだモデルを作り直さずに測っているときの, 答えの元が新しくなったことの言葉 */
const LENT_WORDS = {
  renewed: '前の問いで別のモデルを選び直しました',
  changed: '前の問いで選んだモデルが替わりました。',
}

/** 答えの元にするものに合わせた言葉 */
export const wordsFor = ({ policy, lent }: Pick<AnswerSource, 'policy' | 'lent'>) =>
  lent === null ? wordsOf(policy) : { ...wordsOf(policy), ...LENT_WORDS }

/** 前の問いで選んだ前のモデルを使えないので, 前の問いの新しいモデルと比べていることの文 */
export function revertedOf({ policy }: AnswerSource): string {
  const { thing, made } = wordsOf(policy)
  return `前の問いで引き継ぐと選んだ${thing}は、${made}問題が消されたので使えません。代わりに、前の問いの新しい${thing}を「前の${thing}」にしています。`
}

/** 測った結果の欄を出すか */
export const isCompared = (source: AnswerSource): boolean =>
  source.measures || source.unmatched !== null

/** 評価用の行で測る問いで, まだ測り終えていないか */
export const isPending = (source: AnswerSource): boolean =>
  source.measures && source.measurement === undefined

/** 文の並びのうち, 限界の欄に入っていないもの */
export const missingFrom = (texts: string[], limits: string[]): string[] =>
  texts.filter((text) => !limits.some((item) => item.trim() === text))

/** 答えている問い (まだテーマが無ければ null) */
export const askedOf = (source: AnswerSource): Question | null =>
  source.theme?.questions.find((item) => item.id === source.question) ?? null

/**
 * 何で測るかが, まだ決まっていないか
 *
 * まだテーマに付いていない問題のほか, 問題の無い問いから始めたテーマで初めて作った問題でも真になる. どちらも,
 * 答えを確定するときに決まる
 */
export const isUnsettled = (source: AnswerSource): boolean =>
  (askedOf(source)?.evaluation ?? null) === null

/** 何で測るかが初めて決まる答えの, 次の問いで選べるもの (この答えを確定すると, 今の問題から始められる) */
const FIRST_CHOICE: NextChoice = {
  choice: NEW_MEASURE,
  compares_with: null,
  source: null,
  start: { kind: 'carried', evaluation: null },
}

/** 次の問いの測り方として, この問いと同じもののほかに選べるもの */
export function nextChoicesOf(source: AnswerSource): NextChoice[] {
  if (source.theme === null || source.theme.evaluations.length === 0) return [FIRST_CHOICE]
  return askedOf(source)?.next_choices ?? []
}

/** 次の問いの測り方として選んだもの (次の問いを書いていなければ null) */
export const nextMeasureOf = ({ nextText, nextMeasure }: AnswerForm): MeasureChoice =>
  nextText.trim() === '' ? null : nextMeasure

/** 答えている問いを測る評価 (何で測るかがまだ決まっていなければ下書き) */
export function evaluationOf(source: AnswerSource): EvaluationInput {
  const id = askedOf(source)?.evaluation
  return source.theme?.evaluations.find((item) => item.id === id) ?? source.draft.evaluation
}

/** 答えている問いの, 前に確定した答え (無ければ null) */
export function previousOf(source: AnswerSource): Conclusion | null {
  const question = askedOf(source)
  return question === null ? null : latestOf(question)
}

/**
 * 選べる問い方. 答えを確定した問いでは, 答えの形が変わるので替えられないが, 新しい結果で言い切れなくなっても
 * 先へ進めるように, 分かったことだけを残す「どうなっているか」にだけは替えられる
 */
export function kindsOf(source: AnswerSource): readonly QuestionKind[] {
  const question = askedOf(source)
  if (question === null || latestOf(question) === null) return QUESTION_KINDS
  return question.kind === 'describe' ? ['describe'] : [question.kind, 'describe']
}

/** 前に確定した答えを見て, 問い方を選び直したか */
export const isReasked = (source: AnswerSource, draft: AnswerDraft): boolean =>
  draft.reasked !== undefined && draft.reasked === previousOf(source)?.version

/** この問いの答えを前提にした次の問い */
export const followingOf = (source: AnswerSource): Question[] =>
  source.question === null
    ? []
    : (source.theme?.questions.filter((item) =>
        item.premises.some((premise) => premise.question === source.question),
      ) ?? [])

/**
 * 前に確定した答えのうち, 今の結果と線でもそのまま使えるもの
 *
 * 結果か線が替わったのに前の答えを欄に入れると, 古い数と文で確定し直すことになるため
 *
 * @param source - 画面の元の値
 * @returns 前の答え (無いか, そのまま使えないか, まだ測り終えていなければ null)
 */
export const keptAnswer = (source: AnswerSource): Conclusion | null =>
  source.keeps ? previousOf(source) : null

/** 前に確定した答えのうち, 今の下書きには入れていないもの (欄の横に見せて, 書き足した言葉を失わないため) */
export const replacedAnswer = (source: AnswerSource): Conclusion | null =>
  source.keeps ? null : previousOf(source)

/** 比べるものの下書き (1 行に 1 つ. モデルを並べて比べるか, 前のモデルか方策と比べる問いのほかは空) */
function comparedModels({ measures, compares, policy, lined }: AnswerSource): string {
  if (lined?.length) return lined.join('\n')
  if (!measures || !compares) return ''
  const { thing } = wordsOf(policy)
  return `新しい${thing}\n前の${thing}`
}

/**
 * 触っていない欄に入れる値を作る
 *
 * @param source - 画面の元の値
 * @param chosen - 使う人が選んだ問い方 (まだテーマに無い問いの文を, 問い方に合わせる)
 */
export function initialForm(source: AnswerSource, chosen?: QuestionKind): AnswerForm {
  const { draft } = source
  const question = askedOf(source)
  const metric = evaluationOf(source).metric
  const kept = keptAnswer(source)
  const kind = question?.kind ?? draft.question.kind
  return {
    goal: draft.goal,
    text: question?.text ?? draft.question.texts[chosen ?? kind],
    kind,
    metric: metric.name,
    positive: metric.positive?.value ?? '',
    better: metric.better,
    line: question?.line == null ? '' : String(question.line),
    compare: question?.compare.length ? question.compare.join('\n') : comparedModels(source),
    margin: question?.margin == null ? '' : String(question.margin),
    answer: kept?.answer ?? draft.answer,
    verdict: kept?.verdict ?? draft.verdict,
    // 人が書いた数と, 層ごとに測った数は, 推論の結果が新しくなっても正しいので, 前の答えの文を使わないときも残す
    tables: tablesOf(previousOf(source)?.evidence ?? []).map(answerTableOf),
    layers: EMPTY_LAYERS_DRAFT,
    limits:
      kept === null
        ? draft.limits
        : missingFrom(kept.limits, [...source.fixed, ...(source.table_limits ?? [])]),
    pick: null,
    nextText: '',
    nextKind: 'usable',
    nextCompare: '',
    nextMeasure: null,
    // 選んだモデルをそのまま使える問いなら使い, ほかは問題を作る (この問題のモデルから続けることが多いので)
    nextWay: 'borrow',
  }
}

/** 今の画面で見ているもの (測り終えるまでは, 測った結果を見ていない) */
function seenOf(source: AnswerSource): Seen {
  const rows = source.draft.evidence.find((item) => item.kind === 'measurement')
  return {
    result: source.result?.id ?? null,
    draft:
      source.measures && !isPending(source)
        ? JSON.stringify([source.draft.answer, rows?.text ?? null])
        : null,
  }
}

/** 欄を書いたときに見ていたもの (書いていないか, 分からなければ何も見ていないとする) */
const seenAt = (draft: AnswerDraft, key: ResultField): Seen =>
  draft.seen[key] ?? { result: null, draft: null }

/**
 * 欄に残っている書きかけが, 今出しているものと違う結果か下書きを見て書いたものか
 *
 * 測り終えるまでは, 違うかどうかが分からないので偽
 */
const isStale = (source: AnswerSource, draft: AnswerDraft, key: ResultField): boolean =>
  draft.touched[key] !== undefined &&
  !isPending(source) &&
  !sameValue(seenAt(draft, key), seenOf(source))

/** 書きかけの答えが, 今の結果に合うかを確かめてもらう知らせ */
export interface Outdated {
  /** 何が変わったか (推論の結果, 測り終えた, 測れなくなった, 測れるようになった, 測った結果か線) */
  cause: 'result' | 'measured' | 'lost' | 'found' | 'draft'
  /** 書いた文 (答えか限界) が残っているか. 残っていれば, 使うかを選ぶまで確定できない */
  written: boolean
}

/** 測り終えた後の下書きに, 評価用の行で測った結果が入っていたか (`draft` は `Seen` の値) */
const hadRows = (draft: string): boolean => {
  const [, rows] = JSON.parse(draft) as [string, string | null]
  return rows !== null
}

/** 見ていた下書きから, 測った結果がどう変わったか */
function draftCause(source: AnswerSource, before: string | null): Outdated['cause'] {
  const now = seenOf(source).draft
  if (before === null) return 'measured'
  if (now === null || hadRows(before) === hadRows(now)) return 'draft'
  return hadRows(now) ? 'found' : 'lost'
}

/** 前の結果か下書きを見て書いた答えが, 書きかけに残っているか (残っていなければ null) */
export function outdatedOf(source: AnswerSource, draft: AnswerDraft): Outdated | null {
  const stale = ANSWER_FIELDS.filter((key) => isStale(source, draft, key))
  const first = stale[0]
  if (first === undefined) return null
  const before = seenAt(draft, first)
  const cause =
    before.result !== (source.result?.id ?? null) ? 'result' : draftCause(source, before.draft)
  return { cause, written: stale.some((key) => key !== 'verdict') }
}

/** 残っている文を, 今の結果を見て確かめたものとする */
export const withSeen = (source: AnswerSource, draft: AnswerDraft): AnswerDraft => ({
  ...draft,
  seen: { ...draft.seen, answer: seenOf(source), limits: seenOf(source) },
})

/**
 * 下書きに, 使う人が触った欄を重ねる. 前の結果か下書きを見て選んだ答えは, 選び直してもらうために外す.
 * 引き継ぐモデルは, 新しいモデルが替わったときだけ外す (線を直しただけで, 選んだものが戻らないように).
 * 答えを確定した問いの問い方は, その答えを見て選び直したものだけを使う (確定する前に選んだものが残っていても使わない)
 *
 * @param source - 画面の元の値
 * @param draft - 書きかけ
 * @returns 欄の値
 */
export function formOf(source: AnswerSource, draft: AnswerDraft): AnswerForm {
  const form = { ...initialForm(source, draft.touched.kind), ...draft.touched }
  if (previousOf(source) !== null && !isReasked(source, draft))
    form.kind = askedOf(source)?.kind ?? form.kind
  if (seenAt(draft, 'pick').result !== seenOf(source).result) form.pick = null
  // 書きかけに残ったものが, もう選べないことがある
  form.nextMeasure = nextChoiceOf(nextChoicesOf(source), form.nextMeasure)?.choice ?? null
  return isStale(source, draft, 'verdict') ? { ...form, verdict: null } : form
}

/** 限界の欄に下書きから入った文に, 今の下書きの限界と注意を足す */
const givenWith = (source: AnswerSource, draft: AnswerDraft): string[] => [
  ...new Set([...(draft.given ?? []), ...source.draft.limits, ...source.cautions]),
]

/** 限界の欄のうち, 使う人が書いたもの (下書きから入った文を直したものも含む) */
export const ownLimits = (draft: AnswerDraft): string[] =>
  (draft.touched.limits ?? []).filter(
    (item) => item.trim() !== '' && !(draft.given ?? []).includes(item.trim()),
  )

/** 結果を見てから線を決めたことを, 限界に残す文 */
export const LATE_LINE = '使ってよい線は、測った結果を見てから決めました。'

/** 何で測るかの呼び方 (「で測る」と続く形) */
export const groundOf = ({ period, unit }: AnswerSource): string =>
  period ? '新しい期間' : `評価用の${nounOf(unit)}`

/** 線に届いたかを確かめずに「使ってよい」と答えたことを, 限界に残す文 */
export const unverifiedLine = (source: AnswerSource): string =>
  `使ってよい線に届いているかは、${groundOf(source)}では確かめていません。`

/** 前のモデルと何をそろえて比べるかの呼び方 (「前のモデルと同じ」の後に続く形) */
export const sharedOf = ({ period, unit }: AnswerSource): string => (period ? '期間' : nounOf(unit))

/** 直すと, 測った結果を見てから線を決めたことになりうる欄 */
const LINE_FIELDS = ['line', 'metric', 'positive'] as const

type LineField = (typeof LINE_FIELDS)[number]

/**
 * 線を直したときに見ていた測った値を, 今も見ているか
 *
 * 並べて比べる問いでは, 全てのモデルの値を見て線を決めているので, 選び直しても見たことに変わりはない
 */
const isShown = (source: AnswerSource, draft: AnswerDraft): boolean =>
  draft.shown !== undefined &&
  (source.models > 1 || draft.shown.bundle === (source.result?.bundle ?? null))

/**
 * 線か測る項目を直す前の線を, 測った結果を見た後の最初の 1 回だけ残す
 *
 * 測る項目かクラスを替えると前の線とは比べられないので, 線は無かったものとする. 同じモデルで推論し直しても
 * 測った値は変わらないので, 推論の結果ではなく推論パッケージで見分ける
 */
function shownBefore(
  source: AnswerSource,
  draft: AnswerDraft,
  key: LineField,
): AnswerDraft['shown'] {
  const bundle = source.result?.bundle ?? null
  if (source.measurement == null) return draft.shown
  if (key !== 'line') return { bundle, line: '' }
  return isShown(source, draft) ? draft.shown : { bundle, line: formOf(source, draft).line }
}

/** 根拠に入っている, 評価用の行で測った結果の番号 (無ければ undefined) */
const measuredIn = (evidence: Evidence<unknown>[]): string | undefined =>
  madeOf(evidence).find((item) => item.kind === 'measurement')?.id

/** 前に確定した答えと同じモデルを, 同じ行で測っているか */
function keepsMeasured(source: AnswerSource): boolean {
  if (!source.renewed) return true
  const before = measuredIn(previousOf(source)?.evidence ?? [])
  return before !== undefined && before === measuredIn(source.draft.evidence)
}

/** 測った結果を見てから, 線を足したか緩めたか (厳しくしたのなら, 良く見せるための線ではないので偽) */
function isLateLine(source: AnswerSource, draft: AnswerDraft, form: AnswerForm): boolean {
  const line = numberOf(form.line)
  if (typeof line !== 'number' || source.measurement == null) return false
  if (keepsMeasured(source) && previousOf(source)?.limits.includes(LATE_LINE)) return true
  if (draft.shown === undefined || !isShown(source, draft)) return false
  const before = numberOf(draft.shown.line)
  if (typeof before !== 'number') return true
  return form.better === 'higher' ? line < before : line > before
}

/**
 * 線をいつどう決めたかの注意を, 限界の下書きに足す
 *
 * @param source - 測った結果を重ねた, 画面の元の値
 * @param draft - 書きかけ
 */
export function withLineNotes(source: AnswerSource, draft: AnswerDraft): AnswerSource {
  const form = formOf(source, draft)
  // 見比べて答える問いでは, 線は測った結果と比べないので, 線の注意は要らない
  const lined = form.kind === 'usable' && typeof numberOf(form.line) === 'number'
  if (source.sided || !lined) return source
  const unverified =
    !source.measures && source.result?.level === 'good' && verdictOf(source, form) === 'good'
  const notes = [
    ...(isLateLine(source, draft, form) ? [LATE_LINE] : []),
    ...(unverified ? [unverifiedLine(source)] : []),
  ]
  if (notes.length === 0) return source
  return {
    ...source,
    cautions: [...source.cautions, ...notes],
    draft: { ...source.draft, limits: [...source.draft.limits, ...notes] },
  }
}

/**
 * 欄を直した書きかけを作る. 結果を見て書く欄は, 今見ているものを一緒に残す
 *
 * @param source - 画面の元の値
 * @param draft - 書きかけ
 * @param key - 直した欄
 * @param value - 新しい値
 */
export function editDraft<Key extends keyof AnswerForm>(
  source: AnswerSource,
  draft: AnswerDraft,
  key: Key,
  value: AnswerForm[Key],
): AnswerDraft {
  const touched = { ...draft.touched, [key]: value }
  const field = RESULT_FIELDS.find((item) => item === key)
  if (field === undefined) {
    const lined = LINE_FIELDS.find((item) => item === key)
    const shown = lined === undefined ? draft.shown : shownBefore(source, draft, lined)
    const reasked = key === 'kind' ? previousOf(source)?.version : draft.reasked
    return {
      ...draft,
      touched,
      ...(shown === undefined ? {} : { shown }),
      ...(reasked === undefined ? {} : { reasked }),
    }
  }
  // 測り終える前に続きを書いたときは, 前に見ていたもののままにする
  const seen = (isPending(source) && draft.seen[field]) || seenOf(source)
  const given = field === 'limits' ? givenWith(source, draft) : draft.given
  return { ...draft, touched, seen: { ...draft.seen, [field]: seen }, given }
}

/** 書きかけから, 渡した欄を除く */
function without(draft: AnswerDraft, keys: readonly (keyof AnswerForm)[]): AnswerDraft {
  const rest = <Value extends object>(value: Value) =>
    Object.fromEntries(
      Object.entries(value).filter(([key]) => !keys.some((item) => item === key)),
    ) as Partial<Value>
  return { ...draft, touched: rest(draft.touched), seen: rest(draft.seen) }
}

/**
 * 書きかけの答えを消し, 今の結果からの下書きに替える. 使う人が書いた限界だけは, 下書きの後ろに残す
 *
 * @param source - 画面の元の値
 * @param draft - 書きかけ
 */
export function withoutAnswer(source: AnswerSource, draft: AnswerDraft): AnswerDraft {
  const left = without(draft, RESULT_FIELDS)
  const { limits } = initialForm(source)
  const own = missingFrom(ownLimits(draft), limits)
  return own.length === 0 ? left : editDraft(source, left, 'limits', [...limits, ...own])
}

/** 書きかけから, 次の問いを除く */
export const withoutNext = (draft: AnswerDraft): AnswerDraft =>
  without(draft, ['nextText', 'nextKind', 'nextCompare', 'nextMeasure', 'nextWay'])

/** 書きかけから, 測る項目の値で書いた線と気にしない差の範囲を外す */
export const withoutScale = (draft: AnswerDraft): AnswerDraft => without(draft, ['line', 'margin'])

/** もう進んだ問いを, 次の問いの欄から外す (同じ問いへ 2 度進まないように) */
export function settleNext(source: AnswerSource, draft: AnswerDraft): AnswerDraft {
  const question = askedOf(source)
  if (source.theme === null || question === null) return draft
  const { nextText = '', nextMeasure = null } = draft.touched
  const added = followingWith(source.theme, question, nextText, nextMeasure)
  return added === undefined ? draft : withoutNext(draft)
}

/**
 * 今の答えの根拠 (前の答えを直すときは前の根拠, でなければ下書き. 画面に出す名前とパスを足す). 測った結果は,
 * 数が同じでも番号が替わることがあるので, いつも今測ったものにする. 使う人が書いた数の表は入れない (欄で直せる
 * ので, 欄の値から送る)
 */
export function evidenceOf(
  source: AnswerSource,
): (MadeEvidence<string> & Partial<EvidenceDraft>)[] {
  const kept = keptAnswer(source)
  if (kept === null) return source.draft.evidence
  const rows = source.draft.evidence.find((item) => item.kind === 'measurement')
  return madeOf(kept.evidence).map((item) => {
    if (item.kind === 'measurement' && rows !== undefined) return rows
    const same = source.draft.evidence.find(
      (draft) => draft.kind === item.kind && draft.id === item.id,
    )
    return { ...same, kind: item.kind, id: item.id, problem: item.problem.id, text: item.text }
  })
}

/** 選んでいる答え (選べない答えと, 線が要るのに無い「使ってよい」は, 選んでいないものとする) */
export function verdictOf(source: AnswerSource, form: AnswerForm): AnswerVerdict | null {
  if (form.kind !== 'usable' || form.verdict === null) return null
  if (!source.verdicts.includes(form.verdict)) return null
  const lineless = source.needs_line && typeof numberOf(form.line) !== 'number'
  return form.verdict === 'good' && lineless ? null : form.verdict
}

/**
 * 前に確定した答えで, 次の問いに引き継ぐと選んだ前のモデル
 *
 * 答えを確定し直さずに次の問いへ進むと, 今の前のモデルが替わっていても, ここから始まる
 *
 * @param source - 画面の元の値
 * @returns 選んだ前のモデル (選んでいないか, 作った問題が消えていれば null で, 新しいモデルを引き継ぐ)
 */
export function leftPrevious(source: AnswerSource): PreviousModel | null {
  const carried = previousOf(source)?.carried
  if (carried?.pick !== 'previous' || carried.problem.missing === true) return null
  return { id: carried.problem.id, name: carried.problem.name, result: carried.result }
}

/** 2 つの前のモデルが, 同じモデルか */
const isSameModel = (first: PreviousModel | null, second: PreviousModel | null): boolean =>
  first?.id === second?.id && first?.result === second?.result

/** 前に確定した答えで選んだ前のモデルが, 今の前のモデルと違うか */
export const isReplaced = (source: AnswerSource): boolean =>
  previousOf(source)?.carried?.pick === 'previous' &&
  !isSameModel(leftPrevious(source), source.previous)

/**
 * 次の問いに引き継ぐモデル. 使う人が選んでいなければ, 答えに合うほうを先に選んでおく
 *
 * 前に確定した答えを変えていなければ, そのとき選んだもの (選べるようになる前の答えには無い). 「使ってよいか」では「使えない」なら前のモデルで,
 * ほかは新しいモデル. ただし, 線に届かず「使えない」になっても, 前のモデルよりはっきり良ければ新しいモデル (悪いほうから次の問いを始めないため).
 * 線に届いていても, 前のモデルより悪くなっていれば前のモデル. 測った結果より控えめに「使えない」と答えたときは, 数に表れない都合があるので前の
 * モデル. ほかの問い方では, 測った結果が新しいモデルへ替えるものでなければ前のモデル
 *
 * @param source - 画面の元の値
 * @param form - 欄の値
 * @returns 引き継ぐモデル (選べる前のモデルが無ければ null)
 */
export function pickOf(source: AnswerSource, form: AnswerForm): ModelPick | null {
  if (source.previous === null) return null
  if (form.pick !== null) return form.pick
  const verdict = verdictOf(source, form)
  const kept = keptAnswer(source)
  if (kept?.carried && kept.verdict === verdict) return kept.carried.pick
  const usable = form.kind === 'usable' && source.draft.verdict !== 'bad' && !source.worsened
  const renews = usable ? verdict !== 'bad' : source.improved
  return renews ? 'new' : 'previous'
}

/** 答えを確定すると, 次の問いに引き継ぐ前のモデル (新しいモデルを引き継ぐなら null) */
const chosenPrevious = (source: AnswerSource, form: AnswerForm): PreviousModel | null =>
  pickOf(source, form) === 'previous' ? source.previous : null

/** まだ言い切れないので, 今の問い方では確定できないか */
export const isStuck = (source: AnswerSource, form: AnswerForm): boolean =>
  source.undecided !== null && form.kind !== 'describe'

/** 今は確定できないが, 前に確定した答えのまま次の問いだけを足せるか */
export const isHeld = (source: AnswerSource, form: AnswerForm): boolean =>
  isStuck(source, form) && previousOf(source) !== null

/** 問いの項目を送る形にする */
function askedBody(source: AnswerSource, form: AnswerForm) {
  const before = askedOf(source)
  const same = before?.kind === form.kind ? before : null
  // 「どうなっているか」に替えても, 次の問いに引き継げるように線は残す
  const lined = form.kind === 'describe' ? before : same
  return {
    text: form.text.trim(),
    kind: form.kind,
    // 欄を出していない項目は, 前に決めた値のまま送る
    line: form.kind === 'usable' ? (numberOf(form.line) ?? null) : (lined?.line ?? null),
    margin: form.kind === 'choose' ? (marginOf(form.margin) ?? null) : (same?.margin ?? null),
    compare: form.kind === 'choose' ? linesOf(form.compare) : (same?.compare ?? []),
  }
}

/** 送る数の表 (数で答えるのは「どうなっているか」だけなので, ほかの問い方では空) */
const sentTables = ({ kind, tables }: AnswerForm): AnswerTable[] =>
  kind === 'describe' ? tables : []

/**
 * 数の表のある答えの限界に必ず残す文を, 画面の元の値に重ねる. 答えに添える数の表に合わせて, 残す文が替わる
 *
 * @param source - 画面の元の値
 * @param draft - 書きかけ
 * @param names - 名前の表 (読めていなければ null で, 足さない. 送った後に ML-Studio が足す)
 */
export function withTableLimits(
  source: AnswerSource,
  draft: AnswerDraft,
  names: ScreenNames | null,
): AnswerSource {
  const texts = names?.number_limits
  if (texts === undefined) return source
  const tables = sentTables(formOf(source, draft))
  // 測った側の知らせは表ごとに違うので, 前の答えの表のものも, 使う人が書いた限界と見分けられるようにする
  const before = tablesOf(previousOf(source)?.evidence ?? [])
  const all = [...Object.values(texts), ...measuredNotes([...before, ...tables])]
  const needed = tableLimits(tables, texts)
  return {
    ...source,
    fixed: [...source.fixed, ...needed],
    unfit: [...source.unfit, ...missingFrom(all, needed)],
    table_limits: all,
  }
}

/**
 * 答えを変えたかを見るために, 限界を, 使う人が書いた文と, 必ず残す文に分ける
 *
 * 名前の表を読めないまま確定すると, 必ず残す文の並びが画面と違うので, 必ず残す文は並びを比べない. 数の表の文は,
 * 数の表だけで決まるので, 数の表を比べれば足りる
 */
export function limitParts(
  { fixed, table_limits }: Pick<AnswerSource, 'fixed' | 'table_limits'>,
  limits: string[],
): string[][] {
  const others = missingFrom(limits, table_limits ?? [])
  const written = missingFrom(others, fixed)
  return [written, missingFrom(others, written).toSorted()]
}

/** 送る限界 (必ず残す文を先に並べ, 使う人が書いた文から, 空の欄と, 必ず残す文と同じものを除く) */
export const limitsBody = (fixed: string[], written: string[]): string[] => [
  ...fixed,
  ...missingFrom(
    written.map((item) => item.trim()).filter((item) => item !== ''),
    fixed,
  ),
]

/** 答えに添えたのに, 問い方が違うので送らない数の表があるか */
export const hasUnsentTables = (form: AnswerForm): boolean =>
  sentTables(form).length === 0 && !form.tables.every(isBlankForm)

/** 答えの項目を送る形にする */
const conclusionBody = (source: AnswerSource, form: AnswerForm) => ({
  answer: form.answer.trim(),
  verdict: verdictOf(source, form),
  evidence: [
    ...evidenceOf(source).map(({ kind, id, problem, text }) => ({ kind, id, problem, text })),
    ...numbersEvidence(sentTables(form)),
  ],
  limits: limitsBody(source.fixed, form.limits),
  carries: pickOf(source, form),
})

/**
 * 前に確定した答えから何も変えていないか (次の問いだけを足せばよいか)
 *
 * 見直しが必要な答えは, 文を変えなくても, 今の問いと評価で確定し直したことを残すので偽
 *
 * @param source - 画面の元の値
 * @param form - 欄の値
 */
export function isUnchanged(source: AnswerSource, form: AnswerForm): boolean {
  const question = askedOf(source)
  const kept = keptAnswer(source)
  if (question === null || kept === null || question.marks.length > 0) return false
  const { text, kind, line, margin, compare } = question
  const { answer, verdict, limits } = kept
  const now = conclusionBody(source, form)
  return (
    sameValue(askedBody(source, form), { text, kind, line, margin, compare }) &&
    sameValue(
      [now.answer, now.verdict, limitParts(source, now.limits)],
      [answer, verdict, limitParts(source, limits)],
    ) &&
    isSameTables(sentTables(form), tablesOf(kept.evidence)) &&
    (source.previous === null || isSameModel(chosenPrevious(source, form), leftPrevious(source)))
  )
}

/** 前に確定した答えのまま, 次の問いだけを足すか */
export const isAdding = (source: AnswerSource, form: AnswerForm): boolean =>
  isHeld(source, form) || isUnchanged(source, form)

/** 次の問いが始まる, 前のモデル (新しいモデルを作った, 今の問題から始まるなら null) */
export const startOf = (source: AnswerSource, form: AnswerForm): PreviousModel | null =>
  isAdding(source, form) ? leftPrevious(source) : chosenPrevious(source, form)

/**
 * 次の問いが今の問題から始まらず, 前のモデルを作った問題から始まるときの, その問題 (今の問題から始まるなら null)
 *
 * 比べる相手のモデルと違う問題から始めると, 比べた差が何の差か分からなくなるので, この答えの根拠にモデルが
 * 無ければ, ML-Studio は前のモデルの問題から次の問題を作る. 前に使った評価に戻るときは
 * `backStartOf` で決まる
 *
 * @param source - 画面の元の値
 * @param form - 欄の値
 */
export function farStartOf(source: AnswerSource, form: AnswerForm): AnswerSource['origin'] {
  // 作り直さずに測ったモデルは, この問題のものではないので, 作った問題から続ける
  if (source.lent !== null) return source.lent.problem
  const kind = source.policy ? 'experiment' : 'result'
  const made =
    evidenceOf(source).some((item) => item.kind === kind) ||
    (source.result !== null && !isAdding(source, form))
  const origin = nextMeasureOf(form) === null ? source.origin : source.new_origin
  return made || origin?.id === source.problem.id ? null : origin
}

/** 前に使った評価に戻る次の問いの始まり方 (比べる相手の問いがいつもある) */
type BackStart = NextChoice & { compares_with: string }

/**
 * 前に使った評価に戻る次の問いの, 始まり方 (比べる相手が前提の側にあるので, この答えによらない)
 *
 * 比べる相手のモデルが残っていなければ, 「別のもの」と同じに, この答えから始まる
 *
 * @param source - 画面の元の値
 * @param form - 欄の値
 * @returns 始まり方 (この答えから始まるか, 比べる相手が無ければ null)
 */
export function backStartOf(source: AnswerSource, form: AnswerForm): BackStart | null {
  const { theme } = source
  const next = nextChoiceOf(nextChoicesOf(source), nextMeasureOf(form))
  if (theme === null || next === null || next.compares_with === null) return null
  return isModelGone(theme, next.compares_with)
    ? null
    : { ...next, compares_with: next.compares_with }
}

/** 引き継ぐモデルの欄で選んだものが, 次の問いでどう使われるかの文 */
export function carryText(source: AnswerSource, form: AnswerForm): string {
  const { thing, made, passed } = wordsOf(source.policy)
  const back = backStartOf(source, form)
  if (form.nextText.trim() !== '' && nextWayOf(source, form) === 'borrow')
    return `次の問いでは、選んだ${thing}を作り直さずに使います。`
  if (source.theme !== null && back !== null)
    return `次の問いは${evaluationNameOf(source.theme, back.choice)}に戻すので、ここで選んだ${thing}は使わずに、${comparedText(source.theme, back.compares_with)}`
  const start = `次の問いは、選んだ${thing}を${made}問題の${passed}から始め`
  return nextMeasureOf(form) === null ? `${start}て、選んだ${thing}と比べます。` : `${start}ます。`
}

/**
 * この問いで選んだモデルを, 次の問いで作り直さずに使えるか
 *
 * 「どれにするか」で選んだモデルを, 同じ評価で「使ってよいか」と調べるときだけ使える
 */
export const canBorrow = (source: AnswerSource, form: AnswerForm): boolean =>
  source.lends &&
  form.kind === 'choose' &&
  form.nextKind === 'usable' &&
  nextMeasureOf(form) === null &&
  (source.result !== null || startOf(source, form) !== null)

/** 次の問いへの進み方 (引き継ぐ元の問題が全て消えていると, 問題は作れない) */
export function nextWayOf(source: AnswerSource, form: AnswerForm): NextWay {
  if (backStartOf(source, form)?.start === null) return 'question'
  return form.nextWay === 'borrow' && !canBorrow(source, form) ? 'problem' : form.nextWay
}

/**
 * 足りない欄を探す
 *
 * @param source - 画面の元の値
 * @param form - 欄の値
 * @param stale - 前の結果か下書きを見て書いた文のままか
 * @returns 欄ごとの, 何を書けばよいかの文 (足りていれば空)
 */
export function formErrors(source: AnswerSource, form: AnswerForm, stale = false): FormErrors {
  const errors: FormErrors = {}
  const need = (key: keyof AnswerForm, filled: boolean, text: string) => {
    if (!filled) errors[key] = text
  }
  if (source.theme === null) need('goal', form.goal.trim() !== '', '目指すことを書いてください。')
  need('text', form.text.trim() !== '', '問いを書いてください。')
  if (form.kind === 'choose') {
    need('compare', linesOf(form.compare).length > 0, '比べるものを 1 行に 1 つ書いてください。')
    need('margin', marginOf(form.margin) !== undefined, '範囲は 0 以上の数で書いてください。')
  }
  if (form.kind === 'usable') {
    if (isUnsettled(source))
      need('metric', form.metric.trim() !== '', '測る項目の名前を書いてください。')
    need('line', numberOf(form.line) !== undefined, '線は数で書いてください。')
    need('line', !isPercent(source, form), '線は 0 から 1 の数で書いてください（90% なら 0.9）。')
  }
  // 前の答えのまま次の問いだけを足すときは, 答えの欄は送らない
  const held = isHeld(source, form)
  if (!held) {
    if (form.kind === 'usable')
      need('verdict', verdictOf(source, form) !== null, '答えを選んでください。')
    need('answer', !stale, '書いた文を使うか、新しい下書きに替えるかを、上で選んでください。')
    need('answer', form.answer.trim() !== '', '答えを書いてください。')
    need('tables', !hasTableErrors(sentTables(form)), '数の表に、直してほしい所があります。')
  }
  if (held || isUnchanged(source, form))
    need('nextText', form.nextText.trim() !== '', '次の問いを書いてください。')
  if (form.nextText.trim() !== '' && form.nextKind === 'choose')
    need(
      'nextCompare',
      linesOf(form.nextCompare).length > 0,
      '比べるものを 1 行に 1 つ書いてください。',
    )
  return errors
}

/**
 * 送る内容を組む
 *
 * まだテーマが無ければ目指すことを, あれば見ていたテーマのバージョンを入れる. 評価は, 何で測るかがまだ決まって
 * いなければ入れる. 次の問いの線と, 気にしない差の範囲は, 同じ項目で測るなら, この問いで決めたものを引き継ぐ (次の答えを書くときに直せる)
 *
 * @param source - 画面の元の値
 * @param form - 欄の値
 * @returns `POST /api/studio/problems/{識別子}/answer` に送る内容
 */
export function answerBody(source: AnswerSource, form: AnswerForm) {
  const question = askedBody(source, form)
  const way = nextWayOf(source, form)
  const adding = isAdding(source, form)
  const same = form.nextMeasure === null
  return {
    ...(source.theme === null ? { goal: form.goal.trim() } : { revision: source.theme.revision }),
    ...(isUnsettled(source) ? { evaluation: writtenEvaluation(source, form) } : {}),
    result: source.result?.id ?? null,
    ...chosenBody(source),
    measurement: source.measurement ?? null,
    // 見ていた前のモデル. 替わっていれば断ってもらい, 画面に出した問題と違う問題から始めない
    previous: (adding ? leftPrevious(source) : source.previous)?.result ?? null,
    question,
    conclusion: adding ? null : conclusionBody(source, form),
    next_question:
      form.nextText.trim() === ''
        ? null
        : {
            text: form.nextText.trim(),
            kind: form.nextKind,
            line: form.nextKind === 'usable' && same ? question.line : null,
            margin: form.nextKind === 'choose' && same ? question.margin : null,
            compare: form.nextKind === 'choose' ? linesOf(form.nextCompare) : [],
            ...choiceBody(form.nextMeasure),
          },
    // 送らなければ, 次の問いの問題も作る
    ...(way === 'question' ? { with_problem: false } : {}),
    ...(way === 'borrow' && form.nextText.trim() !== '' ? { borrows: true } : {}),
  }
}

/** 送る内容 */
export type AnswerBody = ReturnType<typeof answerBody>

/** 2 つの値が, 同じときに確定した同じ答えか */
export const isSameConclusion = (first: Conclusion | null, second: Conclusion | null): boolean =>
  first?.version === second?.version && first?.confirmed_at === second?.confirmed_at

/** 問いのうち, 使う人が決めて送る値 */
export const askedValues = (
  item: Pick<Question, 'text' | 'kind' | 'line' | 'margin' | 'compare'>,
) => [item.text, item.kind, item.line, item.margin, item.compare]

/** 答えのうち, 使う人が決めて送る値と, 根拠にしたもの (限界のほか) */
export const answerValues = (
  item: Pick<Conclusion, 'answer' | 'verdict'> & { evidence: Evidence<unknown>[] },
) => [
  item.answer,
  item.verdict,
  item.evidence.map((one) =>
    one.kind === 'numbers' ? settledTable(one.numbers) : [one.kind, one.id, one.text],
  ),
]

/**
 * 送った限界が, そのまま残っているか
 *
 * @param sent - 送った限界
 * @param latest - 今の答え
 * @param read - 送ったときに, 名前の表を読めていたか. 読めていないと, 数の表について必ず残す文は, 保存する側が
 *   頭に足している
 */
export const isKeptLimits = (sent: string[], latest: Conclusion, read: boolean): boolean =>
  sameValue(
    sent,
    !read && tablesOf(latest.evidence).length > 0
      ? latest.limits.slice(latest.limits.length - sent.length)
      : latest.limits,
  )

/**
 * 送った内容が, もう全て残っているか (返事が届かなかっただけか)
 *
 * 送った値そのものを, 読み直した中身と比べる. 読み直した値に書きかけを重ねて比べると, 触っていない欄は
 * ほかの画面で確定した値になるので, 自分の答えが残っていないことに気付けない
 *
 * @param before - 送ったときの画面の元の値
 * @param sent - 送った内容
 * @param now - 読み直した画面の元の値
 */
export function isSaved(before: AnswerSource, sent: AnswerBody, now: AnswerSource): boolean {
  const { theme } = now
  const question = askedOf(now)
  const latest = previousOf(now)
  if (theme === null || question === null || latest === null) return false
  // 初めての答えでは, 目指すことか測る項目も送っている
  if ('goal' in sent && sent.goal !== theme.goal) return false
  if (sent.evaluation !== undefined && !sameValue(sent.evaluation.metric, evaluationOf(now).metric))
    return false
  if (!sameValue(askedValues(sent.question), askedValues(question))) return false
  const { conclusion, next_question: next } = sent
  // 次の問いだけを送ったときは, 前提にした答えが, ほかの画面で替わっていないかを見る.
  // 確定し直したばかりの答えに, 見直しは要らない (要るなら, 残っているのは前の答え)
  const answered =
    conclusion === null
      ? isSameConclusion(previousOf(before), latest)
      : question.marks.length === 0 &&
        conclusion.carries === (latest.carried?.pick ?? null) &&
        (conclusion.carries !== 'previous' || sent.previous === latest.carried?.result) &&
        sameValue(answerValues(conclusion), answerValues(latest)) &&
        isKeptLimits(conclusion.limits, latest, before.table_limits !== undefined)
  const asked =
    next === null ||
    followingOf(now).some(
      (item) =>
        sameValue(askedValues(item), askedValues(next)) &&
        keepsChoice(theme, question, next.evaluation_choice ?? null, item),
    )
  return answered && asked
}

/** 送ったときに見ていた前のモデルが, 替わったか使えなくなったことの文 (変わっていなければ空) */
function previousChanges(sent: AnswerBody, now: AnswerSource): string[] {
  const { thing, made } = wordsOf(now.policy)
  if (sent.conclusion === null)
    return leftPrevious(now)?.result === sent.previous
      ? []
      : [`引き継ぐと選んでいた${thing}は、${made}問題が消されたので使えません。`]
  if (now.previous === null)
    return [`前の${thing}を${made}問題が消されたので、次の問いには新しい${thing}を引き継ぎます。`]
  return now.previous.result === sent.previous
    ? []
    : [`前の${thing}が、問題「${now.previous.name}」で${made}${thing}に替わりました。`]
}

/** 答えの元にするモデルを替えたことの文 (並べて比べる問いで, 結果が新しくなったのと見分ける) */
export const REPICKED = '答えの元にするモデルが替わりました。'

/** 送った後に, 答えの元にする結果が替わったことの文 */
const resultChange = (before: AnswerSource, now: AnswerSource): string =>
  before.chosen !== undefined && now.chosen === undefined
    ? '選んでいたモデルが、並びから無くなりました。'
    : wordsFor(now).changed

/**
 * 送った後に, ほかの画面か新しい推論の結果で変わった所を文にする
 *
 * @param before - 送ったときの画面の元の値
 * @param sent - 送った内容
 * @param now - 読み直した画面の元の値
 * @param names - 答えと問い方の名前の表 (読めていなければ null)
 * @returns 変わった所の文 (変わっていなければ空)
 */
export function sourceChanges(
  before: AnswerSource,
  sent: AnswerBody,
  now: AnswerSource,
  names: ScreenNames | null,
): string[] {
  const changes = before.result?.id === now.result?.id ? [] : [resultChange(before, now)]
  if (sent.previous !== null) changes.push(...previousChanges(sent, now))
  if (before.theme?.revision === now.theme?.revision) return changes
  changes.push(...themeChanges(before.theme, now.theme, now.question, names))
  // 前のテーマに無い値は, 送った値から替わる所を出す
  const question = askedOf(now)
  if (question !== null && before.theme === null)
    changes.push(...questionChanges(sent.question, question, names))
  if (question !== null && sent.evaluation !== undefined && !isUnsettled(now)) {
    const evaluation = evaluationOf(now)
    if (question.kind === 'usable')
      changes.push(
        ...evaluationChanges({ ...evaluation, metric: sent.evaluation.metric }, evaluation, names),
      )
  }
  return changes
}

/**
 * 断られた後に, 読み直した値へ重ねる書きかけを作る
 *
 * ほかの画面で答えが確定されていたら, 送った答えを, 触っていない欄も含めて書きかけに残す. 触った欄だけを
 * 残すと, 自分の文と相手が選んだ答えが混ざったまま確定できてしまうため
 *
 * @param before - 送ったときの画面の元の値
 * @param draft - 送ったときの書きかけ
 * @param now - 読み直した画面の元の値
 * @returns 書きかけ
 */
export function draftAfter(
  before: AnswerSource,
  draft: AnswerDraft,
  now: AnswerSource,
): AnswerDraft {
  const left = settleNext(now, draft)
  const form = formOf(before, draft)
  const sent = answerBody(before, form).conclusion
  if (
    sent === null ||
    previousOf(now) === null ||
    isSameConclusion(previousOf(before), previousOf(now))
  )
    return left
  const { answer, limits } = form
  const seen = seenOf(before)
  return {
    ...left,
    touched: {
      ...left.touched,
      answer,
      limits,
      verdict: sent.verdict,
      pick: sent.carries,
      tables: form.tables,
    },
    seen: { answer: seen, limits: seen, verdict: seen, pick: seen },
    given: givenWith(before, draft),
  }
}

/**
 * テーマがもうあるので送れない, 書きかけの目指すことと測る項目を言い表す
 *
 * @param source - 画面の元の値
 * @param draft - 書きかけ
 * @returns 「目指すことに書いた「…」」の並び (無ければ空)
 */
export function unsentOf(source: AnswerSource, draft: AnswerDraft): string[] {
  if (source.theme === null) return []
  const settled = !isUnsettled(source)
  const { metric } = evaluationOf(source)
  const { goal = '', metric: name = '', better } = draft.touched
  const isNew = (written: string, saved: string) => !['', saved].includes(written.trim())
  return [
    ...(isNew(goal, source.theme.goal) ? [`目指すことに書いた「${goal.trim()}」`] : []),
    // 何で測るかがまだ決まっていなければ, 測る項目は答えと一緒に送れる
    ...(settled && isNew(name, metric.name) ? [`測る項目に書いた「${name.trim()}」`] : []),
    ...(settled && better !== undefined && better !== metric.better
      ? [`線の向きに選んだ「${sideOf(better)}」`]
      : []),
  ]
}

/** 書きかけを残す localStorage の鍵 (問題ごと) */
const draftKey = (project: string) => `studio-answer:${project}`

/** 欄ごとの, 残した値の形の確認 */
const SHAPES: { [Key in keyof AnswerForm]: (value: unknown) => boolean } = (() => {
  const text = (value: unknown) => typeof value === 'string'
  const kind = (value: unknown) => QUESTION_KINDS.some((item) => item === value)
  return {
    goal: text,
    text,
    kind,
    metric: text,
    positive: text,
    better: (value: unknown) => value === 'lower' || value === 'higher',
    line: text,
    compare: text,
    margin: text,
    answer: text,
    verdict: (value: unknown) => ANSWER_VERDICTS.some((item) => item === value),
    tables: (value: unknown) => Array.isArray(value) && value.every(isAnswerTable),
    layers: isLayersDraft,
    limits: (value: unknown) => Array.isArray(value) && value.every(text),
    pick: (value: unknown) => MODEL_PICKS.some((item) => item === value),
    nextText: text,
    nextKind: kind,
    nextCompare: text,
    nextMeasure: (value: unknown) => value === null || text(value),
    nextWay: (value: unknown) => NEXT_WAYS.some((item) => item === value),
  }
})()

/** 残した値を, 書いたときに見ていたものとして読む (前の形では, 全ての欄に 1 つの推論の結果だけを残していた) */
function readSeen(saved: Record<string, unknown>, key: ResultField): Seen {
  const { seen, result } = saved
  const field = (typeof seen === 'object' && seen !== null ? seen : {}) as Record<string, unknown>
  const found = (field[key] ?? { result }) as Record<string, unknown>
  const textOf = (value: unknown) => (typeof value === 'string' ? value : null)
  return { result: textOf(found.result), draft: textOf(found.draft) }
}

/** 残した値を, 測った結果を見た後に線を直したことの記録として読む (形が違えば空) */
function readShown(saved: unknown): Pick<AnswerDraft, 'shown'> {
  if (typeof saved !== 'object' || saved === null) return {}
  const { bundle, line } = saved as Record<string, unknown>
  if (typeof line !== 'string') return {}
  return { shown: { bundle: typeof bundle === 'string' ? bundle : null, line } }
}

/**
 * 書きかけを読む. 形の違う値は除く
 *
 * @param project - 問題の識別子
 * @returns 触った欄の値 (無ければ空) と, 書いたときに見ていたもの
 */
export function readDraft(project: string): AnswerDraft {
  try {
    const saved: unknown = JSON.parse(readStorage(draftKey(project)) ?? 'null')
    if (typeof saved !== 'object' || saved === null) return EMPTY_DRAFT
    const { touched } = saved as Record<string, unknown>
    if (typeof touched !== 'object' || touched === null) return EMPTY_DRAFT
    const left: Partial<AnswerForm> = Object.fromEntries(
      Object.entries(touched).filter(
        ([key, value]) => Object.hasOwn(SHAPES, key) && SHAPES[key as keyof AnswerForm](value),
      ),
    )
    const written = RESULT_FIELDS.filter((key) => left[key] !== undefined)
    const { given, shown, chosen, reasked } = saved as Record<string, unknown>
    return {
      touched: left,
      seen: Object.fromEntries(
        written.map((key) => [key, readSeen(saved as Record<string, unknown>, key)]),
      ),
      ...(SHAPES.limits(given) ? { given: given as string[] } : {}),
      ...readShown(shown),
      ...(typeof chosen === 'string' ? { chosen } : {}),
      ...(typeof reasked === 'number' ? { reasked } : {}),
    }
  } catch {
    return EMPTY_DRAFT
  }
}

/**
 * 書きかけを残す (画面を移っても, 閉じても, 書いた文を失わないため). 触った欄も, 選んだモデルも無ければ
 * 消す
 *
 * @param project - 問題の識別子
 * @param draft - 書きかけ
 */
export function writeDraft(project: string, draft: AnswerDraft): void {
  writeStorage(
    draftKey(project),
    Object.keys(draft.touched).length === 0 && draft.chosen === undefined
      ? null
      : JSON.stringify(draft),
  )
}
