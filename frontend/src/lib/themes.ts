import { failureText } from './auth'
import { nameOf, type ScreenNames } from './names'
import { countText, nounOf, type Unit } from './units'

// テーマの値. テーマは, 1 つの目指すことのために順に答えていく問いと, 確定した答えと, 答えを測る評価を
// まとめたもの. `/api/studio/themes` と `/api/studio/problems/{識別子}/answer` の応答の形と, 画面に出す文を
// ここで決める

/** 問い方 (使ってよいか, どれにするか, どうなっているか) */
export type QuestionKind = 'usable' | 'choose' | 'describe'

/** 問い方の並び (名前は名前の表の question_kinds から引く) */
export const QUESTION_KINDS: readonly QuestionKind[] = ['usable', 'choose', 'describe']

/** 「使ってよいか」の答え */
export type AnswerVerdict = 'good' | 'unclear' | 'bad'

/** 「使ってよいか」の答えの並び (名前は名前の表の answer_verdicts から引く) */
export const ANSWER_VERDICTS: readonly AnswerVerdict[] = ['good', 'unclear', 'bad']

/** 次の問いに引き継ぐモデル (答えた問いの新しいモデルか, 前のモデル) */
export type ModelPick = 'new' | 'previous'

/** 次の問いに引き継ぐモデルの並び (名前は名前の表の model_picks から引く) */
export const MODEL_PICKS: readonly ModelPick[] = ['new', 'previous']

/** 次の問いへの進み方 (選んだモデルを作り直さずに使うか, 問題を作って進むか, 問いだけを足すか) */
export type NextWay = 'borrow' | 'problem' | 'question'

/** 次の問いへの進み方の並び */
export const NEXT_WAYS: readonly NextWay[] = ['borrow', 'problem', 'question']

/** 次の問いで, まだ使っていない評価で測ることを表す値 */
export const NEW_MEASURE = 'new'

/** 次の問いで何を測るか (前の問いと同じなら null, 別のものなら `NEW_MEASURE`, 前に使った評価に戻るならその識別子) */
export type MeasureChoice = string | null

/** 良い向き */
export type Better = 'lower' | 'higher'

/** 画像を塗り分ける課題で, 正解との重なりを測るクラス */
export interface Positive {
  /** 領域の画像に書かれている値 */
  value: string
  /** 付けた名前 (付けていなければ value と同じ) */
  name: string
}

/** 測る項目 */
export interface Metric {
  name: string
  better: Better
  /** 測るクラス (1 つのクラスだけを見る項目にだけある) */
  positive?: Positive
}

/** しきい値 (測る項目のほかに, 越えてはいけない線を決めた項目) */
export interface Guard extends Omit<Metric, 'positive'> {
  line: number
}

/** 測るデータの場所と読み方 */
export interface EvaluationData {
  source: string
  loader: string | null
  options: Record<string, unknown> | null
}

/** 評価のうち, 使う人が決める項目 */
export interface EvaluationInput {
  name: string
  metric: Metric
  guards: Guard[]
  method: string
  conditions: string | null
  data: EvaluationData | null
}

/** 前のモデルが学習に使っていない行を, 評価に取り分けた記録 */
export interface SetAside {
  /** 引き継ぐ元の問題 */
  problem: string
  /** 取り分ける前のデータ */
  original: EvaluationData
  /** 次の問題に渡す残りの行 */
  rest: EvaluationData
  /** 評価に使う行の中身を見分ける値 */
  evaluation_digest: string
  evaluation_rows: number
  rest_rows: number
  /** 前のモデルが重複として落とすので, 評価にも残りにも入れなかった行の数 */
  excluded_rows: number
  /** 評価に使う行のうち, 後から集めて足した行の数 (取り分ける前のデータには無い) */
  added_rows: number
}

/** 測った値か, 2 つのモデルの差と, その幅 (幅を求められなければ null) */
export interface Span {
  value: number
  low: number | null
  high: number | null
}

/** 後から集めた行を, 評価に足した記録 */
export interface Added {
  /** 元の評価の識別子と, その評価に使う行の場所と中身を見分ける値 */
  evaluation: string
  evaluation_data: EvaluationData
  evaluation_digest: string
  /** 実際に行を足した表の中身を見分ける値 (列を足した問いでは, 足した列の値を入れた表のもの) */
  base_digest: string
  /** 答えを言い切るために行を足した問題 */
  problem: string
  /** 足したデータと, 足した後の評価に使う行の, 場所と中身を見分ける値 */
  source: EvaluationData
  source_digest: string
  data: EvaluationData
  digest: string
  /** 元の評価から引き継いだ行の数と, 列の値を入れられずに引き継がなかった理由ごとの行の数 */
  before_rows: number
  lost: Record<string, number>
  /** 引き継がなかった行のうち, 前に足した行の数 */
  lost_added_rows: number
  /** 足したデータの行の数, そのうち足した行の数, 足さなかった理由ごとの行の数 */
  given_rows: number
  added_rows: number
  left_out: Record<string, number>
  /** 同じ人や物を表す列 */
  key_columns: string[]
  /** 足した行を学習に使っていないと確かめたモデル */
  models: { problem: string; result: string; bundle: string; data_digest: string }[]
  /** 足す前に測って, 言い切れなかった結果 (`gap` は前のモデルとの差) */
  undecided: { measurement: string; metric: Metric; value: Span | null; gap: Span | null }
  added_at: string
}

/** 評価の行を取り直したかデータを替えたので外れた, 行を足した記録 */
export interface Dropped {
  added: Added
  /** 外れた行のうち, 今の評価にも問題のデータにも無い行の数 (人がデータを丸ごと替えていれば null) */
  missing: number | null
}

/** 評価 */
export interface Evaluation extends EvaluationInput {
  id: string
  /** 取り分けた記録 (まだ取り分けていなければ null). 取り分けた後の `data` は, 評価に使う行になる */
  set_aside: SetAside | null
  /** 方策を動かす環境が実機につながらないと, 人が確かめた時刻 (確かめていなければ null) */
  simulated_at: string | null
  /** 後から行を足した記録. 初めに取り分けた評価からの全ての回を, 足した順に並べる */
  added: Added[]
  /** 行を取り直したかデータを替えたので `added` から外れた記録 (足した順) */
  dropped: Dropped[]
}

/** 評価に使う行と, 後から行を足した記録 */
type EvaluationRows = Pick<Evaluation, 'set_aside' | 'added'>

/** 後から行を足す前の, 初めに取り分けた評価 (まだ取り分けていなければ null) */
function firstSplitOf({ id, set_aside, added }: Evaluation): { id: string; digest: string } | null {
  const [first] = added
  if (set_aside === null) return null
  return first
    ? { id: first.evaluation, digest: first.evaluation_digest }
    : { id, digest: set_aside.evaluation_digest }
}

/**
 * 後から行を足した評価と, 元の評価の組か
 *
 * 足した後の評価には元の評価の行が入っているので, 元の評価で測ったモデルとも比べられる. 比べる方法を人の目に
 * 替えた評価は, 同じ行を使うので, 識別子が違っても同じとみなす
 */
export function isAddedPair(first: Evaluation, second: Evaluation): boolean {
  const [one, other] = [firstSplitOf(first), firstSplitOf(second)]
  if (one === null || other === null || first.added.length + second.added.length === 0) return false
  const eyed = first.method === 'human' || second.method === 'human'
  return one.digest === other.digest && (one.id === other.id || eyed)
}

/** 評価に後から足した行が, もう 1 つの評価にも同じ順で全て入っているか */
const hasAddedRows = (added: Added[], earlier: Added[]): boolean =>
  earlier.every((item, index) => added[index]?.digest === item.digest)

/** 方策を環境で動かして比べる評価か (動かす回数があるのは, 方策の問題から作った評価だけ) */
export const runsPolicies = ({ method, data }: EvaluationInput): boolean =>
  method === 'environment' && data?.options?.episodes != null

/** 学習して作ったものがモデルか, 強化学習で学習した方策かで替わる言葉 */
const MODEL_WORDS = {
  thing: 'モデル',
  /** どうやって作ったか (「作った問題」のように続く) */
  made: '作った',
  /** 答えの元にするもの (「から下書きを入れました」と続く) */
  result: '推論の結果',
  /** 答えの元にするものが新しくなったこと */
  renewed: '新しい推論の結果が出ました',
  changed: '推論の結果が新しくなりました。',
  /** 答えの元にするものが無いこと */
  none: 'この問題には、推論の結果がありません。',
  /** 次の問題に引き継ぐものと, 引き継がないか引き継げなかったものをどうするか */
  passed: '設定、データ、分析の手順、モデルの定義、学習の設定（エポック数など）',
  rest: 'モデルの定義や学習の設定を引き継げなかったときは、作った問題のページか、その段階の画面で伝えます。',
  example: '例: 学習に使う項目を足すと、さらに良くなるか',
}

const POLICY_WORDS: typeof MODEL_WORDS = {
  thing: '方策',
  made: '学習した',
  result: '学習の結果',
  renewed: '新しい方策を学習し終えました',
  changed: '新しい方策を学習し終えました。',
  none: 'この問題には、学習し終えた方策がまだありません。',
  passed: '設定と環境',
  rest: 'モデルの定義と学習の設定は引き継がないので、変えていたら次の問題でも同じに直してください。',
  example: '例: 報酬を変えると、さらに良くなるか',
}

/** 学習して作ったものに合わせた言葉 (`policy` は, 方策か) */
export const wordsOf = (policy: boolean) => (policy ? POLICY_WORDS : MODEL_WORDS)

/** 次の問いに引き継ぐほうの名前 (方策の問題では「新しい方策」のように言い換える) */
export const pickName = (pick: ModelPick, policy: boolean, names: ScreenNames | null): string =>
  nameOf(names?.model_picks, pick).replace(MODEL_WORDS.thing, wordsOf(policy).thing)

/** 問いの問題を作ったときに渡したデータ (評価に使う行を除けなければ, 行の数は null で理由が入る) */
export interface Passed {
  /** 除いた行の中身を見分ける値 */
  evaluation_digest: string | null
  evaluation_rows: number | null
  rest_rows: number | null
  excluded_rows: number | null
  reason: string | null
  /** 理由があるとき, 次の問いを足し直せるようにするためにすること (できることが無ければ null) */
  again: string | null
  /**
   * テーマのほかの評価に使う行として, 一緒に除いた行の数 (無ければ null). 比べられない理由 (`reason`) も
   * あるときは, この問いの評価に使う行も数える
   */
  dropped_rows: number | null
  /** テーマのほかの評価に使う行を除けなかった理由 (無ければ null) */
  left: string | null
}

/** 付いている問題 (`missing` は消えたか. 分からなければ null) */
export interface ProblemRef {
  id: string
  name: string | null
  missing: boolean | null
}

/** 数の表の 1 行 (書いていないものは null) */
export interface NumberRow {
  name: string
  value: number
  /** 値が動きうる範囲の下と上 (片方だけを書くことはない) */
  low: number | null
  high: number | null
  /** 値を出すのに使った数 */
  count: number | null
}

/** 層ごとに測ったモデル (公開のモデルなら `name`, 推論パッケージなら `bundle` がある) */
export interface LayerModel {
  /** 公開のモデルに渡したデータの種類 (分からなければ null) */
  kind: 'audio' | 'image' | 'text' | null
  /** 公開の音声のモデルが受け取る, 1 秒あたりの点の数 (音声でないか, 分からなければ null) */
  rate: number | null
  /** Hugging Face の名前か, 保存した場所 */
  name: string | null
  revision: string | null
  /** 読んだ重みの, 配布元での変更の番号 (分からなければ null) */
  commit: string | null
  bundle: string | null
  /** 推論パッケージの, 測ったときの名前 */
  title: string | null
}

/** 答えに選んだ層. `node` (部品) と `layer` (部品の中の番号) から, 次の問いのモデルを組む */
export interface LayerPick {
  /** 数の表の行の名前 */
  name: string
  node: string | null
  layer: number | null
}

/** 層ごとに測った数の表の元. 比べる相手の表では, 選ぶ層が無いので `best` から後は空 */
export interface LayerSource {
  /** 測った結果の番号 */
  id: string
  model: LayerModel
  data: EvaluationData
  /** モデルの層から読み取った, 答えの列 */
  target: string
  /** 一番良い層 (行の名前) */
  best: string | null
  /** 一番良い層と差があると言い切れない層 (行の名前) */
  even: string[]
  layer: LayerPick | null
  /** 測った側の知らせ (答えの限界に必ず残る) */
  notes: string[]
}

/** 前提の答えで選んだ層を指す値 (問題を作る API に送る) */
export interface LayerStart {
  /** 層を選んだ答えのある問い */
  question: string
  /** 測った結果の番号 */
  measure: string
  /** 選んだ層 (見ていた間に選び直されていたら, 作らずに断るために送る) */
  layer: LayerPick
}

/** 問いの問題を始められる, 前提の答えで選んだ公開のモデルの層 */
export interface StartLayer extends LayerStart {
  model: LayerModel
  /** 層を測ったデータ */
  data: EvaluationData
  /** モデルの層から読み取った, 答えの列 */
  target: string
}

/** 選んだ層から問題を始めた記録 */
export interface Begun extends LayerStart {
  /** 層を選んだ答えの番号 (選んだ層が替わったのを見て認めたら, その答えの番号になる) */
  conclusion: number
  model: LayerModel
  /** 層を測ったデータ */
  data: EvaluationData
  /** 層を測ったデータを問題に入れたか (前の問題のデータを引き継いだか, 入れられなければ false) */
  placed: boolean
  /** データを入れられなかった理由 (入れたか, その後で問題にデータが入れば null) */
  left: string | null
  /** モデルと層を, 問題の設定に書けなかったことと直し方 (書けていれば null) */
  unset: string | null
  /** モデルのテンプレートが, 今の問題の設定で, その層から組むものになるか (読めなければ null) */
  used: boolean | null
  /** データの分析の手順の下書きも, その層に合わせて作るか */
  drafted: boolean
  /** 層を使わない理由と, 使うために選ぶもの (`used` が false のときだけある) */
  unused: string | null
}

/** 問題の設定に書いた層を, 今の問題の設定では使わないことの文 */
export const unusedText = (unused: string): string =>
  `モデルの名前と層の番号は、問題の設定に入れてありますが、${unused}`

/** 層の呼び方 (「someone/speech の層 8」) */
export const layerText = ({ model, layer }: Pick<StartLayer, 'model' | 'layer'>): string =>
  `${model.name ?? ''} の${layer.name}`

/** 答えの根拠にした数の表 */
export interface Numbers {
  /** 何の数か */
  what: string
  /** どうやって測ったか */
  how: string
  /** どこから来た数か (名前は名前の表の number_origins から引く) */
  origin: string
  unit: string | null
  /** 件数の数え方 */
  counted: string | null
  /** 測った日 (「2026-12-26」) */
  measured_on: string | null
  rows: NumberRow[]
  /** ML-Studio が測った表の元 (使う人が書いた表では null) */
  source: LayerSource | null
}

/** ML-Studio が測った数の表 (画面では直せない) */
export interface MeasuredTable extends Numbers {
  source: LayerSource
}

/** 根拠のうち, ML-Studio の中にあるもの (実験, 推論の結果, 測った結果) */
export interface MadeEvidence<Problem = ProblemRef> {
  kind: 'result' | 'experiment' | 'measurement'
  id: string
  problem: Problem
  text: string | null
}

/** 根拠のうち, 数の表 (どの問題のものでもないので, 指す先は無い) */
export interface NumbersEvidence {
  kind: 'numbers'
  id: null
  problem: null
  text: string | null
  numbers: Numbers
}

/** 根拠 */
export type Evidence<Problem = ProblemRef> = MadeEvidence<Problem> | NumbersEvidence

/** 根拠のうち, 数の表でないもの */
export const madeOf = <Problem>(evidence: Evidence<Problem>[]): MadeEvidence<Problem>[] =>
  evidence.filter((item) => item.kind !== 'numbers')

/** 根拠の中の数の表 */
export const tablesOf = (evidence: Evidence<unknown>[]): Numbers[] =>
  evidence.flatMap((item) => (item.kind === 'numbers' ? [item.numbers] : []))

/** 前提にする結論 (問いと, その何番目の結論か) */
export interface Premise {
  question: string
  conclusion: number
}

/** 確定したときの問いと評価の中身と, 前提にした結論 */
export interface Basis {
  question: {
    text: string
    line: number | null
    margin: number | null
    compare: string[]
    problem: ProblemRef | null
  }
  /** 評価 (評価の無い問いでは null) */
  evaluation: Evaluation | null
  premises: Premise[]
}

/** 次の問いに引き継ぐモデルと, それを作った問題と推論の結果 */
export interface Carried {
  pick: ModelPick
  problem: ProblemRef
  result: string
}

/** 前の問いで選んだモデルを作り直さずに測って答えたときの, モデルを選んだ問いと, 作った問題と, 推論の結果 */
export interface Borrowed {
  question: string
  problem: ProblemRef
  result: string
}

/** 確定した答え */
export interface Conclusion {
  version: number
  confirmed_at: string
  answer: string
  verdict: AnswerVerdict | null
  evidence: Evidence[]
  limits: string[]
  next: string | null
  /** 次の問いに引き継ぐモデル (選んでいなければ null で, 新しいモデルを引き継ぐ) */
  carried: Carried | null
  /** 答えの元にした, 前の問いで選んだモデル (この問いの問題で作ったモデルで答えたなら null) */
  borrowed: Borrowed | null
  basis: Basis
}

/** 見直しが必要な所 (問いの線など, 評価, 前提の問い) */
export interface Mark {
  /** compared は, 比べる相手にした, 直接の前提でない問い, begun は, 問題を始めた層を選んだ問い */
  target: 'question' | 'evaluation' | 'premise' | 'compared' | 'begun'
  id: string
}

/** 引き継ぐ元の問題と, それが付いている問いの識別子 (テーマから外れていれば null) */
export interface ProblemSource {
  question: string | null
  problem: ProblemRef
}

/** これから付ける問題の始まり方 (carried は `source` の問題を引き継ぐ, blank は引き継がない新しい問題) */
export interface ProblemStart {
  kind: 'carried' | 'blank'
  /** 問題を測る評価の識別子 (答えを確定するまで決まらなければ null) */
  evaluation: string | null
}

/** 次の問いの測り方として選べるもの 1 つと, 選んだときに次の問いがどう始まるか */
export interface NextChoice extends Pick<Question, 'source' | 'start' | 'compares_with'> {
  choice: string
}

/** 問い */
export interface Question {
  id: string
  text: string
  kind: QuestionKind
  /**
   * 評価の識別子. 問題の無い問いは, 測るものが無いので null. そこに引き継ぐ評価の無い問題を作ると, 答えを確定
   * するまで null のままになる
   */
  evaluation: string | null
  /** 何を測ると選んで足した問いか (評価が付くまで残る. 前の問いと同じなら null) */
  evaluation_choice: MeasureChoice
  line: number | null
  margin: number | null
  compare: string[]
  problem: ProblemRef | null
  /** 比べる相手にする前のモデルの問いの識別子 (無ければ null) */
  compares_with: string | null
  /** 測るものが前の問いから替わったときの, 前の問いの識別子 (替わっていなければ null) */
  switched_from: string | null
  /** この問いの答えから足す次の問いで, 同じ測り方のほかに選べるもの (何で測るかを決めた問いがまだ無ければ空) */
  next_choices: NextChoice[]
  /** 問題が, 答えとデータを引き継ぐ元 (問題がまだ無ければ, これから作るときの元. 無いか分からなければ null) */
  source: ProblemSource | null
  /**
   * これから付ける問題の始まり方 (もう問題があるか, 引き継ぐ元が全て消えていて作れなければ null). 問題を付けずに
   * 答えた問いでは, `source` もこれも, その答えから足す次の問いのもの
   */
  start: ProblemStart | null
  /** 問いの問題を始められる, 前提の答えで選んだ層 (近い問いから. もう問題があれば空) */
  layers: StartLayer[]
  /** 選んだ層から問題を始めた記録 (始めていなければ null) */
  begun: Begun | null
  /** 問題を作ったときに渡したデータ (作っていなければ null) */
  passed: Passed | null
  /**
   * 問題に推論の結果が無くても, 前の問いで選んだモデルで答えられるか. 推論の結果があるかは見ていないので, あれば
   * それで答えることになる
   */
  borrows: boolean
  premises: Premise[]
  /** 「このままでよい」とした記録 (`unmeasured` は, 測り直さずに認めたときの訳. 測り直していれば null) */
  kept: { basis: Basis; kept_at: string; unmeasured: string | null } | null
  conclusions: Conclusion[]
  marks: Mark[]
  /** 問題が消えていて「このままでよい」とできない理由と, 次にすること (できるなら null) */
  unkeepable: string | null
}

/** テーマ (読めないテーマは `broken` が真で, `reason` と `file` が付く) */
export interface Theme {
  id: string
  /** 今のバージョン (直すときにそのまま送り返す) */
  revision: string
  broken: boolean
  reason: string | null
  file: string | null
  goal: string
  scope: string | null
  created_at: string | null
  updated_at: string | null
  evaluations: Evaluation[]
  questions: Question[]
  /** 評価の識別子ごとの, 評価に使うデータの数え方 (読めないテーマでは空) */
  units: Record<string, Unit>
}

/** 評価に使うデータの数え方 (評価が無ければ, 行) */
export const unitOf = (theme: Theme, evaluation: string | null): Unit =>
  (evaluation === null ? undefined : theme.units[evaluation]) ?? '行'

/** API の応答 (断られたときは状態の数と文. つながらなければ `status` は null) */
export type Reply<T> = { ok: true; body: T } | { ok: false; status: number | null; message: string }

/** つながらないか, 読めない応答が返ったときの文 */
const NO_REPLY =
  'ML-Studio から返事がありません。動いているかを確かめてから、もう一度試してください。'

/**
 * ML-Studio と 5 つの段階の API を呼ぶ. 断られたときは, 相手が決めた文 (`detail`) をそのまま出せる形で返す
 *
 * @param method - メソッド
 * @param url - 場所 (`/api/infer/bundles` など)
 * @param body - 送る JSON (省けば送らない)
 * @param signal - やめる合図
 * @returns 応答の JSON か, 断られた理由
 */
export async function callApi<T>(
  method: 'GET' | 'POST' | 'PUT' | 'DELETE',
  url: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<Reply<T>> {
  try {
    const response = await fetch(url, {
      method,
      signal,
      ...(body === undefined
        ? {}
        : { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }),
    })
    if (response.ok) return { ok: true, body: (await response.json()) as T }
    const detail: unknown = await response
      .json()
      .then((value: { detail?: unknown } | null) => value?.detail)
      .catch(() => null)
    const message = typeof detail === 'string' && detail !== '' ? detail : NO_REPLY
    return { ok: false, status: response.status, message: failureText(response, message) }
  } catch {
    return { ok: false, status: null, message: NO_REPLY }
  }
}

/** ホームと問題のページの API を呼ぶ (`path` は `/api/studio` の後のパス. ほかは `callApi` と同じ) */
export const callStudio = <T>(
  method: 'GET' | 'POST' | 'PUT' | 'DELETE',
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<Reply<T>> => callApi<T>(method, `/api/studio${path}`, body, signal)

/** 何番目かの呼び方 (「2 つ目」. 10 からは「10 個目」) */
export const orderOf = (order: number) => (order < 10 ? `${order} つ目` : `${order} 個目`)

/** 今ある問題が 1 つも付いていないテーマか (消えたかが分からない問題は, あるものとする) */
export const hasNoProblem = ({ questions }: Pick<Theme, 'questions'>): boolean =>
  questions.every(({ problem }) => problem === null || problem.missing === true)

/** テーマの中の問いの呼び方 (「2 つ目の問い」. テーマに無い問いは「前の問い」) */
export function questionNameOf(theme: Theme, id: string): string {
  const index = theme.questions.findIndex((item) => item.id === id)
  return index < 0 ? '前の問い' : `${orderOf(index + 1)}の問い`
}

/** テーマに写した, 方策を動かす環境の場所 (`…/themes/<テーマの識別子>/evaluations/<識別子>`) */
const KEPT_FOLDER = /[/\\]evaluations[/\\][0-9a-f]{12}$/

/** 問題に取り込んだデータの場所 (`…/problems/<問題の識別子>/data/<コピーごとの名前>/<元の名前>`) */
const COPIED = /\/problems\/([^/]+)\/data\/[^/]+\/[^/]+\/*$/

/** 名前だけでは何のデータか分からない, ありふれた名前 */
const COMMON_NAME = /^(data|dataset|train|test|input|table|\d+)(\.[^/]+)?$/i

/** 場所の最後の名前 (ファイルかフォルダの名前) */
export const lastName = (source: string) =>
  source.split('/').findLast((part) => part !== '') ?? source

/**
 * 評価のデータの, 使う人が選んだ場所 (データが無ければ null). 評価に使う行を取り分けた後の `data` は
 * ML-Studio が書いた表なので, 取り分ける前の場所にする
 */
export const dataSourceOf = ({ data, set_aside }: Evaluation): string | null =>
  set_aside?.original.source ?? data?.source ?? null

/**
 * 評価のデータの呼び方. ファイルかフォルダの名前だけを出す. 名前だけでは分からないとき (ありふれた名前か,
 * テーマの中に同じ名前の別のデータがある) は, 取り込んだ問題の名前を添える
 */
export function dataNameOf(theme: Theme, source: string): string {
  const name = lastName(source)
  // テーマに写した環境のフォルダの名前は, 人が読んで分かるものではない
  const kept = theme.evaluations.some((item) => runsPolicies(item) && item.data?.source === source)
  if (kept && KEPT_FOLDER.test(source)) return 'テーマに残した環境'
  const doubled = theme.evaluations
    .map(dataSourceOf)
    .some((other) => other !== null && other !== source && lastName(other) === name)
  if (!doubled && !COMMON_NAME.test(name)) return name
  const id = COPIED.exec(source)?.[1]
  const problem = theme.questions
    .flatMap((item) => [item.problem, ...item.conclusions.map((one) => one.basis.question.problem)])
    .find((item) => item?.id === id && item?.name)
  return problem ? `「${problem.name}」のデータ (${name})` : name
}

/** 問いの最後に確定した答え (まだ無ければ null) */
export const latestOf = (question: Question): Conclusion | null =>
  question.conclusions.at(-1) ?? null

/** 答えが付いて見直しも要らない問いか */
export const isSettled = (question: Question): boolean =>
  latestOf(question) !== null && question.marks.length === 0

/**
 * テーマの中で, 次にすることのある問い
 *
 * 前から見て最初に残っている問いにする. もうこの問いでは確かめられず, 続きを次の問いに任せた問いは飛ばす. 全て
 * 済んでいれば最後の問い (そこから次へ進む). 問いが無ければ undefined
 */
export const mainQuestionOf = ({ questions }: Theme): Question | undefined =>
  questions.find(
    (item) =>
      !isSettled(item) &&
      !(
        item.unkeepable !== null &&
        questions.some((next) => next.premises.some((premise) => premise.question === item.id))
      ),
  ) ?? questions.at(-1)

/** 確定した日 (「2026-12-26」. 読めなければ空) */
export function dayOf(value: string | null): string {
  const date = new Date(value ?? '')
  if (Number.isNaN(date.getTime())) return ''
  const pad = (part: number) => String(part).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

/** 良い向きを, 線の文の「以上」と「以下」にする */
export const sideOf = (better: Better) => (better === 'higher' ? '以上' : '以下')

/** 1 つのクラスだけを見て測る項目の名前 */
export const CLASS_METRIC = 'iou'

/** 測るクラスの画面の名前 (名前を付けていなければ「領域の値 1」) */
export const classNameOf = ({ value, name }: Positive): string =>
  name === value && /^\d+$/.test(value) ? `領域の値 ${value}` : name

/** 測る項目の画面の名前 (クラスを決めて測るなら「「きず」の IoU」) */
export const metricText = (metric: Metric, names: ScreenNames | null): string => {
  const shown = nameOf(names?.metrics, metric.name)
  return metric.positive ? `「${classNameOf(metric.positive)}」の ${shown}` : shown
}

/** 線を文にする (「誤差が 0.5 以下なら使ってよい」) */
export const lineText = (metric: Metric, line: number, names: ScreenNames | null) =>
  `${metricText(metric, names)} が ${line} ${sideOf(metric.better)}なら使ってよい`

/** 2 つの値が, 書いてある中身として同じか (キーの順の違いは見ない) */
export function sameValue(first: unknown, second: unknown): boolean {
  const ordered = (value: unknown): unknown =>
    Array.isArray(value)
      ? value.map(ordered)
      : typeof value === 'object' && value !== null
        ? Object.entries(value)
            .sort(([a], [b]) => (a < b ? -1 : 1))
            .map(([key, item]) => [key, ordered(item)])
        : value
  return JSON.stringify(ordered(first)) === JSON.stringify(ordered(second))
}

/** 並びの順を見ずに比べる */
const sameSet = (first: readonly unknown[], second: readonly unknown[]) =>
  sameValue(
    first.map((item) => JSON.stringify(item)).sort(),
    second.map((item) => JSON.stringify(item)).sort(),
  )

/** 次の問いの問題が前の問題から何を引き継ぐかの文 (前の問題の呼び方に続ける) */
export const carriedParts = (policy: boolean) => {
  const { passed, rest } = wordsOf(policy)
  return `の${passed}を引き継いだ問題を作ります。${rest}`
}

/** 前の問題で選んだモデルの定義を引き継げなかった問題の, 問題のページで出す文 */
export const UNCARRIED_MODEL =
  '前の問題で選んだモデルの定義は引き継げませんでした。テンプレートから作るので、前のモデルで変えた所があれば、同じに直してください。'

/** 段階が答えず, 前の問題で選んだモデルの学習の設定を渡せなかった問題の, 問題のページで出す文 */
export const UNCARRIED_SETTINGS =
  '前の問題で選んだモデルの学習の設定は引き継げませんでした。テンプレートの値から始まるので、前の学習で変えた所があれば、同じに直してください。'

/** 評価に使う行を取り分けている間に出す文 */
export const takingText = (unit: Unit): string =>
  `前のモデルが使っていない${nounOf(unit)}を、評価用に取り分けています。データが大きいと、1 分ほどかかります。`

/** どちらにも入れなかった行があれば, 足しても元の行の数にならない理由を文にする (無ければ空) */
const excludedText = (count: number, unit: Unit) =>
  count === 0 ? '' : `重複として使わない ${countText(count, unit)}は、どちらにも入れていません。`

/**
 * 評価に使う行を除いて問題に渡した行の数と, その数え方
 *
 * 前とは別のものを測る問いでは, その問いの評価に使う行がまだ無いので, `dropped_rows` だけが入る. 残りの行の
 * 表が消えていて, 評価に使う行を中身で見分けて除いた問いも同じで, この問いの評価に使う行も数に入る
 */
export type PassedRows = Pick<
  Passed,
  'evaluation_rows' | 'rest_rows' | 'excluded_rows' | 'dropped_rows' | 'left'
> & { unit: Unit }

/**
 * 評価に使う行を除いて問題に渡したことと, 除けなかった理由を文にする
 *
 * 問題を作ったときのことも, 後で入れ直したデータから除いたときのこともあるので, 前の問題から引き継いだとは
 * 書かない. その後でデータを替えて学習しても正しい文になるように, 今のデータの説明でなく, したこととして書く
 *
 * @param passed - 除いた行と残りの行の数
 */
export function passedText(passed: PassedRows): string {
  const { evaluation_rows, rest_rows, excluded_rows, dropped_rows, left, unit } = passed
  const removed = [
    ...(evaluation_rows === null ? [] : [`評価に使う ${countText(evaluation_rows, unit)}`]),
    ...(dropped_rows === null
      ? []
      : [
          `テーマの${evaluation_rows === null ? '' : 'ほかの'}評価に使う ${countText(dropped_rows, unit)}`,
        ]),
  ].join('と、')
  const rest = rest_rows === null ? '残り' : ` ${countText(rest_rows, unit)}`
  const given =
    removed === ''
      ? ''
      : `${removed}を除いた${rest}を、この問題に渡しました。${excludedText(excluded_rows ?? 0, unit)}`
  return `${given}${left ?? ''}`
}

/** 次の問いを足し直して, 前のモデルと同じ行で比べられるようにする手順 */
export interface Again {
  text: string
  /** 次の問いを足し直す, 前の問いの呼び方 */
  name: string
  /** 前の問いの問題 */
  project: string
}

/** 評価に使う行について知らせる文と, 次にすること (無ければ null) */
export interface RowsNote {
  text: string
  again: Again | null
}

/** 問いの問題が答えとデータを引き継ぐ元の問題の, 付いている問い (元の問題が残っていなければ null) */
const beforeOf = (theme: Theme, { source }: Pick<Question, 'source'>): Question | null =>
  theme.questions.find((item) => item.id === source?.question && item.problem?.missing === false) ??
  null

/**
 * 問いを測る評価. 問いに無ければ, これから付ける問題を測るもの
 *
 * @param theme - テーマ
 * @param question - テーマの中の問い
 * @returns 評価 (まだ決まっていなければ undefined)
 */
export function heldEvaluation(theme: Theme, question: Question): Evaluation | undefined {
  const id = question.evaluation ?? question.start?.evaluation
  return theme.evaluations.find((item) => item.id === id)
}

/**
 * 問いの問題が引き継ぐ元の問題を測った評価 (元の問題の問いがテーマから外れていれば, 問いを測るもの)
 *
 * 別のものを測る問いでも, 引き継ぐデータと, 先に取り分ける行は, 元の問題のものになる
 *
 * @param theme - テーマ
 * @param asked - テーマの中の問いか, 次の問いの始まり方
 * @returns 評価 (まだ決まっていなければ undefined)
 */
export function sourceEvaluation(
  theme: Theme,
  { source, start }: Pick<Question, 'source' | 'start'>,
): Evaluation | undefined {
  const from = theme.questions.find((item) => item.id === source?.question)
  const id = from?.evaluation ?? start?.evaluation
  return theme.evaluations.find((item) => item.id === id)
}

/**
 * 次の問いの測り方として選んだものの, 次の問いの始まり方
 *
 * @param choices - 選べるもの
 * @param choice - 選んだもの
 * @returns 始まり方 (この問いと同じか, もう選べないものなら null)
 */
export const nextChoiceOf = (choices: NextChoice[], choice: MeasureChoice): NextChoice | null =>
  choices.find((item) => item.choice === choice) ?? null

/**
 * この問いと同じ測り方で次へ進んでも, 何で測るかがまだ決まらないか
 *
 * 問題の無い問いは, 答えを確定しても何で測るかが決まらない. 前の問いから引き継ぐものがあれば, 「別のもの」も選べる
 */
const isUndecided = (question: Question | null): boolean =>
  question?.problem === null && nextChoiceOf(question.next_choices, NEW_MEASURE) === null

/** 何で測るかが, 次の問いへ進んでもまだ決まらないことの文 */
const UNDECIDED = '何で測るかは、まだ決まっていません。次の問いの答えを決めるときに決めます。'

/** 測り方を替えなければ, 次の問いを何で測るかの文 (`question` は, まだテーマに無ければ null) */
export const sameMeasureText = (question: Question | null): string =>
  isUndecided(question) ? UNDECIDED : '次の問いも、この問いと同じ測り方にします。'

/** 評価の呼び方 (テーマの中に同じ名前の評価があれば, 初めに使った問いを添える) */
export function evaluationNameOf(theme: Theme, id: string): string {
  const name = theme.evaluations.find((item) => item.id === id)?.name ?? '前の測り方'
  const used = theme.questions.find((item) => item.evaluation === id)
  const doubled = theme.evaluations.filter((item) => item.name === name).length > 1
  return doubled && used !== undefined ? `${name}（${questionNameOf(theme, used.id)}）` : name
}

/**
 * 問いのモデルを作った問題が消えていて, もう比べられないか
 *
 * 前のモデルを引き継ぐと答えた問いでは, そのモデルを作った問題が残っていれば比べられる
 */
export function isModelGone(theme: Theme, id: string): boolean {
  const question = theme.questions.find((item) => item.id === id)
  const carried = question === undefined ? null : latestOf(question)?.carried
  if (carried?.pick === 'previous' && carried.problem.missing !== true) return false
  return question?.problem?.missing === true
}

/** 問いのモデル (方策を比べる問いなら方策) と比べるか, もう比べられないかの文 */
export function comparedText(theme: Theme, id: string): string {
  const question = theme.questions.find((item) => item.id === id)
  const evaluation = theme.evaluations.find((item) => item.id === question?.evaluation)
  const { thing, made } = wordsOf(evaluation !== undefined && runsPolicies(evaluation))
  const model = `${questionNameOf(theme, id)}の${thing}`
  return isModelGone(theme, id)
    ? `${model}を${made}問題が消されているので、もう比べられません。`
    : `${model}と比べます。`
}

/**
 * 次の問いの測り方の欄に出す, 選んだもので次の問いがどうなるかの文
 *
 * @param theme - テーマ (まだ無ければ null)
 * @param question - 次の問いの前提にする問い (まだテーマに無ければ null)
 * @param choice - 選んだもの
 */
export function measureText(
  theme: Theme | null,
  question: Question | null,
  choice: MeasureChoice,
): string {
  if (choice === NEW_MEASURE)
    return '前のモデルとは比べません。何で測るかは、次の問いの答えを決めるときに決めます。'
  const next = nextChoiceOf(question?.next_choices ?? [], choice)
  if (theme === null || next === null)
    return isUndecided(question) ? UNDECIDED : '測る項目と、評価に使うデータを替えません。'
  const name = evaluationNameOf(theme, next.choice)
  if (next.compares_with === null)
    return `${name}で測ります。この問いまでに同じ評価で測ったモデルが無いので、前のモデルとは比べません。`
  const gone = isModelGone(theme, next.compares_with)
  return `${name}で${gone ? '測ります。' : '測り、'}${comparedText(theme, next.compares_with)}`
}

/**
 * 問いの測るものが前の問いから替わったことと, どの問いのモデルと比べるかの文
 *
 * @param theme - テーマ
 * @param question - テーマの中の問い
 * @returns 文 (替わっていないか, モデルを作らずに答えて測るものが無ければ null)
 */
export function switchedText(theme: Theme, question: Question): string | null {
  const { switched_from: from, compares_with: compared, problem } = question
  if (from === null || (problem === null && latestOf(question) !== null)) return null
  const before = questionNameOf(theme, from)
  const changed = `${before}とは測るものが違うので、${before}の値とは比べられません。`
  if (compared === null) return changed
  const back = isModelGone(theme, compared) ? '戻しましたが' : '戻したので'
  return `${changed}${questionNameOf(theme, compared)}と同じ測り方に${back}、${comparedText(theme, compared)}`
}

/**
 * 送った次の問いの測り方が, 足された問いに残っているか
 *
 * 足された問いに問題を付けるか, 答えを確定すると, 選んだものの代わりに評価が付く. 前の問いと違うものかは,
 * 前の問いから選べるものにあるかで見分ける
 *
 * @param theme - 足した後のテーマ
 * @param question - 次の問いの前提にした問い (足した後のもの)
 * @param choice - 送ったもの
 * @param added - 足された問い
 */
export function keepsChoice(
  theme: Theme,
  question: Question,
  choice: MeasureChoice,
  added: Question,
): boolean {
  const { evaluation } = added
  const held = evaluation ?? added.evaluation_choice
  if (held === choice) return true
  const evaluationIn = (id: string | null) => theme.evaluations.find((item) => item.id === id)
  const later = evaluationIn(held)
  // 送った後に行を足した評価に替わっても, 同じものを測っている. 足す前の評価のままなら, 別の問いになる
  const sent = choice === null ? heldEvaluation(theme, question) : evaluationIn(choice)
  if (later && sent && isAddedPair(later, sent)) return hasAddedRows(later.added, sent.added)
  // 行を足した評価がほかにあれば, 足す前の評価は選べるものに出ない
  const isSame = (id: string | null) => {
    const item = evaluationIn(id)
    return id === held || (item !== undefined && later !== undefined && isAddedPair(item, later))
  }
  const differs = question.next_choices.some((item) => isSame(item.choice))
  if (choice === null) return !differs || isUndecided(question)
  // 別のものを測ると決めた問いは, 答えを確定すると, 初めて使う評価を持つ
  const first = theme.questions.find((item) => isSame(item.evaluation))
  return choice === NEW_MEASURE && evaluation !== null && differs && first === added
}

/** 選んだ測り方を, 次の問いの送る形にする (前の問いと同じなら送らない) */
export const choiceBody = (choice: MeasureChoice): { evaluation_choice?: string } =>
  choice === null ? {} : { evaluation_choice: choice }

/**
 * 問いの答えを前提にした, 同じ文で同じものを測る次の問い (無ければ undefined)
 *
 * 測るものが違えば, 同じ文でも別の問いとして足せる
 *
 * @param theme - テーマ
 * @param question - 次の問いの前提にした問い
 * @param text - 次の問いの文
 * @param choice - 次の問いの測り方として選んだもの
 */
export const followingWith = (
  theme: Theme,
  question: Question,
  text: string,
  choice: MeasureChoice,
): Question | undefined =>
  theme.questions.find(
    (item) =>
      item.text === text.trim() &&
      item.premises.some((premise) => premise.question === question.id) &&
      keepsChoice(theme, question, choice, item),
  )

/**
 * 今の評価に使う行を除いたデータを渡した問いか
 *
 * 後から足した行は, その問いのモデルが学習に使っていないと確かめてあるので, 足す前の行を除いて渡していればよい
 */
const hasCurrentRows = ({ set_aside, added }: Evaluation, { passed }: Question) =>
  set_aside !== null &&
  [set_aside, ...added].some((item) => item.evaluation_digest === passed?.evaluation_digest)

/** 後から同じ問題を元に足した問いで, もう今の評価に使う行を除いて渡しているか */
const isAddedAgain = (theme: Theme, evaluation: Evaluation, question: Question, before: Question) =>
  theme.questions
    .slice(theme.questions.indexOf(question) + 1)
    .some(
      (item) =>
        item.evaluation === evaluation.id &&
        beforeOf(theme, item) === before &&
        hasCurrentRows(evaluation, item),
    )

/**
 * 前のモデルと同じ行で比べられるようにするために, 次にすることを求める
 *
 * 足し直した問いでもう取り分けられていれば, 同じことを勧めない
 *
 * @param theme - テーマ
 * @param question - テーマの中の問い
 * @returns 次にすること (できることが無いか, もう済んでいれば null)
 */
export function againOf(theme: Theme, question: Question): Again | null {
  const evaluation = theme.evaluations.find((item) => item.id === question.evaluation)
  const from = beforeOf(theme, question)
  const project = from?.problem?.id
  const { passed } = question
  if (!evaluation || !passed || !from || !project) return null
  if (isAddedAgain(theme, evaluation, question, from)) return null
  const name = questionNameOf(theme, from.id)
  if (passed.reason !== null)
    return passed.again === null ? null : { text: passed.again, name, project }
  // 今の行を取り分けた問題のほかから足すと, 評価に使う行を除けないことがある (間の問いで列を足した
  // ときなど). 問題を消すと, 作ったモデルも消えるので, 消して作り直すことは勧めない. 同じ文の次の
  // 問いは今ある問いを開くので, 文を変えてもらう
  const taken = evaluation.set_aside
  if (taken === null || hasCurrentRows(evaluation, question)) return null
  const before = theme.evaluations.find((item) => item.id === from.evaluation)
  const same = before && (before.id === evaluation.id || isAddedPair(before, evaluation))
  if (!same || project !== taken.problem) return null
  const used = nounOf(unitOf(theme, evaluation.id))
  return {
    text: `${name}から、今と違う文で次の問いを足し直すと、評価に使う${used}を除いたデータを渡します。今の問いとモデルは、そのまま残ります。`,
    name,
    project,
  }
}

/** 理由と次にすることが同じ問いを, 1 つの文にまとめる */
function groupedNotes(
  theme: Theme,
  questions: Question[],
  textOf: (names: string, question: Question) => string,
): RowsNote[] {
  const groups = new Map<string, { question: Question; again: Again | null; names: string[] }>()
  for (const question of questions) {
    const again = againOf(theme, question)
    const key = JSON.stringify([question.passed?.reason, again])
    const group = groups.get(key) ?? { question, again, names: [] }
    group.names.push(questionNameOf(theme, question.id))
    groups.set(key, group)
  }
  return [...groups.values()].map(({ question, again, names }) => ({
    text: textOf(names.join('、'), question),
    again,
  }))
}

/**
 * 取り分けた行の数と, 次の問題に渡した (か, これから渡す) 行を文にする
 *
 * ほかの評価に使う行も除いて渡すと, 取り分けたときの残りの行の数とは違うので, 同じと分かるときだけ数を書く
 *
 * @param theme - テーマ
 * @param evaluation - テーマの中の評価
 * @param taken - その評価の, 取り分けた記録
 * @param given - その行を除いたデータを渡した問い (まだ渡していなければ空)
 * @param unit - 数え方
 */
function takenRowsText(
  theme: Theme,
  evaluation: Evaluation,
  taken: SetAside,
  given: Question[],
  unit: Unit,
): string {
  const same =
    given.length > 0
      ? given.every((item) => item.passed?.rest_rows === taken.rest_rows)
      : // 比べる方法を替えた組の評価は, 同じ記録を持ち, 後から行を足した評価は, 残りの行が同じ
        theme.evaluations.every(
          (item) =>
            item.set_aside === null ||
            item.set_aside.evaluation_digest === taken.evaluation_digest ||
            isAddedPair(item, evaluation),
        )
  const rest = same
    ? `残りの ${countText(taken.rest_rows, unit)}を`
    : `、この${nounOf(unit)}を除いて`
  return `${countText(taken.evaluation_rows, unit)}。次の問題には${rest}${given.length > 0 ? '渡しました' : '渡します'}。${excludedText(taken.excluded_rows, unit)}`
}

/**
 * 評価に使う行を取り分けたことと, 前のモデルと同じ行では比べられないか, 比べられる行が減る問いを文にする
 *
 * @param theme - テーマ
 * @param evaluation - テーマの中の評価
 * @returns 文と次にすることの並び (知らせることが無ければ空)
 */
export function evaluationRowsNotes(theme: Theme, evaluation: Evaluation): RowsNote[] {
  const asked = theme.questions.filter((item) => item.evaluation === evaluation.id)
  // 比べる相手の無い問いは, 前のモデルと同じ行で測ることが無い
  const used = asked.filter((item) => item.compares_with !== null)
  const taken = evaluation.set_aside
  const unit = unitOf(theme, evaluation.id)
  const noun = nounOf(unit)
  const isCurrent = (item: Question) => hasCurrentRows(evaluation, item)
  const isOld = (item: Question) => item.passed?.rest_rows != null && !isCurrent(item)
  // 方策を比べる評価には, 取り分ける行が無い
  const lost = runsPolicies(evaluation) ? [] : used.filter((item) => item.passed?.reason != null)
  return [
    ...(taken === null
      ? []
      : [
          {
            text: takenRowsText(theme, evaluation, taken, asked.filter(isCurrent), unit),
            again: null,
          },
          // 問題を作った後に, 別の行を取り分け直したときに起きる
          ...groupedNotes(
            theme,
            used.filter(isOld),
            (names) =>
              `${names}の問題に渡したデータには、今の評価に使う${noun}が入っていることがあります。入っている${noun}は比べるときに除くので、前のモデルと同じ${noun}で比べられる${unit === '行' ? '行' : '数'}が減ります。`,
          ),
        ]),
    ...groupedNotes(
      theme,
      lost,
      (names, { passed }) =>
        `${names}は、前のモデルと同じ${noun}では比べられません。${passed?.reason}`,
    ),
  ]
}

/**
 * 問いの問題を作るときに, 評価に使う行を取り分けるか (待つ時間が長くなることを伝えるため)
 *
 * @param theme - テーマ
 * @param asked - まだ問題の無い問いか, 次の問いの始まり方
 */
export function takesRows(theme: Theme, asked: Pick<Question, 'source' | 'start'>): boolean {
  const evaluation = sourceEvaluation(theme, asked)
  const from = beforeOf(theme, asked)
  const answered = from === null ? null : latestOf(from)
  return (
    evaluation?.method === 'fixed' &&
    evaluation.data !== null &&
    evaluation.set_aside === null &&
    answered?.evidence.some((item) => item.kind === 'result') === true
  )
}

/** 前の評価の行に, その後で足した行の数 (前の評価に足していったものでなければ 0) */
function laterRows(before: Partial<EvaluationRows>, now: Partial<EvaluationRows>): number {
  const later = (now.added ?? []).slice(before.added?.length ?? 0)
  const grown = later[0]?.evaluation_digest === before.set_aside?.evaluation_digest
  return grown ? later.reduce((total, item) => total + item.added_rows, 0) : 0
}

/**
 * 評価の変わった所を文にする
 *
 * 名前だけの直しは, 測った数が変わらないので入れない. 同じデータから評価に使う行を取り分けたことも,
 * 使う人がデータを替えたのではないので入れない. ただし, 取り分け直して別の行になったことと, 後から行を足し
 * たことは伝える
 *
 * @param before - 答えを確定したときの評価
 * @param now - 今の評価
 * @param names - 測る項目の名前の表 (読めていなければ null)
 * @param unit - 評価に使うデータの数え方
 * @returns 変わった所の文 (変わっていなければ空)
 */
export function evaluationChanges(
  before: EvaluationInput & Partial<EvaluationRows>,
  now: EvaluationInput & Partial<EvaluationRows>,
  names: ScreenNames | null,
  unit: Unit = '行',
): string[] {
  const shown = (metric: Metric) => nameOf(names?.metrics, metric.name)
  const changes: string[] = []
  const same = [now.data, now.set_aside?.original].some((data) => sameValue(before.data, data))
  if (before.metric.name !== now.metric.name)
    changes.push(
      `測る項目が「${shown(before.metric)}」から「${shown(now.metric)}」に変わりました。`,
    )
  else if (before.metric.better !== now.metric.better)
    changes.push(`「${shown(now.metric)}」の良い向きが変わりました。`)
  if (
    before.metric.name === now.metric.name &&
    !sameValue(before.metric.positive ?? null, now.metric.positive ?? null)
  )
    changes.push(
      before.metric.positive && now.metric.positive
        ? `測るクラスが「${classNameOf(before.metric.positive)}」から「${classNameOf(now.metric.positive)}」に変わりました。`
        : '測るクラスが変わりました。',
    )
  const count = same ? 0 : laterRows(before, now)
  if (count > 0) changes.push(`評価に、後から集めた ${countText(count, unit)}が足されました。`)
  else if (!same)
    changes.push(
      before.set_aside && before.set_aside.original.source === now.set_aside?.original.source
        ? `評価に使う${nounOf(unit)}が変わりました。`
        : '評価のデータが変わりました。',
    )
  if (before.method !== now.method) changes.push('測り方が変わりました。')
  if (before.conditions !== now.conditions) changes.push('測る条件が変わりました。')
  if (!sameSet(before.guards, now.guards)) changes.push('しきい値が変わりました。')
  return changes
}

/**
 * 答えを書いている間に, 問いの文と問い方と線などの変わった所を文にする
 *
 * @param before - 書き始めたときの問いか, 送った問い
 * @param now - 今の問い
 * @param names - 問い方の名前の表 (読めていなければ null)
 * @returns 変わった所の文
 */
export function questionChanges(
  before: Pick<Question, 'text' | 'kind' | 'line' | 'margin' | 'compare'>,
  now: Question,
  names: ScreenNames | null,
): string[] {
  const changes: string[] = []
  if (before.text !== now.text) changes.push(`この問いの文が「${now.text}」に変わりました。`)
  if (before.kind !== now.kind)
    changes.push(`問い方が「${nameOf(names?.question_kinds, now.kind)}」に変わりました。`)
  return [...changes, ...lineChanges(before, now)]
}

/** 問いの線などの変わった所を文にする */
function lineChanges(
  before: Pick<Question, 'line' | 'margin' | 'compare'>,
  now: Question,
): string[] {
  const changes: string[] = []
  if (before.line !== now.line)
    changes.push(
      before.line === null
        ? `線を ${now.line} に決めました。`
        : now.line === null
          ? '線を消しました。'
          : `線が ${before.line} から ${now.line} に変わりました。`,
    )
  if (!sameSet(before.compare, now.compare)) changes.push('比べるものが変わりました。')
  if (before.margin !== now.margin) changes.push('気にしない差の範囲が変わりました。')
  return changes
}

/** 評価の無かった問いに, 評価が付いたことの文 */
const SETTLED_EVALUATION = '何で測るかが決まりました。'

/**
 * 問題を始めた層が, 今の答えの層と違うことの文
 *
 * @param theme - テーマ
 * @param begun - 選んだ層から始めた記録
 * @param id - 層を選んだ答えのある問い
 */
function begunChange(theme: Theme, begun: Begun | null, id: string): string {
  const from = `この問いの問題は ${begun === null ? '選んだ層' : layerText(begun)} から始めましたが、`
  const asked = theme.questions.find((item) => item.id === id)
  const tables = tablesOf((asked && latestOf(asked)?.evidence) ?? [])
  // 名前と層が同じでも, 配布元で重みが変わっていれば印が付く
  const same = tables.some(
    ({ source }) =>
      begun !== null &&
      source?.model.name === begun.model.name &&
      source.layer?.name === begun.layer.name,
  )
  const name = questionNameOf(theme, id)
  return same
    ? `${from}${name}の今の答えの層は、モデルの重みの版が違います。`
    : `${from}${name}の今の答えでは選んでいません。`
}

/**
 * 見直しが必要な問いの, 答えを確定した後に変わった所を文にする
 *
 * @param theme - テーマ
 * @param question - テーマの中の問い
 * @param names - 測る項目の名前の表 (読めていなければ null)
 * @returns 変わった所の文 (見直しが必要でなければ空)
 */
export function reviewTexts(theme: Theme, question: Question, names: ScreenNames | null): string[] {
  const basis = question.kept?.basis ?? latestOf(question)?.basis ?? null
  const texts = question.marks.flatMap((mark) => {
    if (mark.target === 'premise')
      return [`前提にした ${questionNameOf(theme, mark.id)}の答えが変わりました。`]
    if (mark.target === 'compared')
      return [`比べる相手にした ${questionNameOf(theme, mark.id)}の答えが変わりました。`]
    if (mark.target === 'begun') return [begunChange(theme, question.begun, mark.id)]
    if (basis === null) return []
    if (mark.target === 'question') return lineChanges(basis.question, question)
    const now = theme.evaluations.find((item) => item.id === mark.id)
    if (now === undefined) return []
    if (basis.evaluation === null) return [SETTLED_EVALUATION]
    // 行を足した評価は別の識別子になるが, 測るものは同じ
    return now.id === basis.evaluation.id || isAddedPair(now, basis.evaluation)
      ? evaluationChanges(basis.evaluation, now, names, unitOf(theme, now.id))
      : ['別の評価で測ることになりました。']
  })
  // 変わった所を言い表せなくても, 見直しが必要なことは伝える
  return question.marks.length > 0 && texts.length === 0
    ? ['答えの元にしたものが変わりました。']
    : texts
}

/** 答えが, 評価用の行で測った結果を根拠にしているか */
export const isMeasuredAnswer = (item: Conclusion): boolean =>
  item.evidence.some(({ kind }) => kind === 'measurement')

/**
 * 答えを書いている間に, ほかの画面で変わった所を文にする
 *
 * @param before - 書き始めたときのテーマ (まだ無ければ null)
 * @param after - 今のテーマ (無ければ null)
 * @param id - 答えている問いの識別子 (今のテーマの中の問い)
 * @param names - 答えと問い方の名前の表 (読めていなければ null)
 * @returns 変わった所の文
 */
export function themeChanges(
  before: Theme | null,
  after: Theme | null,
  id: string | null,
  names: ScreenNames | null,
): string[] {
  if (after === null)
    return ['このテーマは消されました。もう一度確定すると、新しいテーマとして残ります。']
  const now = after.questions.find((item) => item.id === id)
  const answered = now === undefined ? null : latestOf(now)
  const confirmed = (count: number) => {
    if (answered === null || (now?.conclusions.length ?? 0) <= count) return []
    // 分かったことの文が同じでも, 選んだ答えの違いが分かるようにする
    return [
      answered.verdict === null
        ? `この問いの答えは、「${answered.answer}」で確定されました。`
        : `この問いの答えは、「${nameOf(names?.answer_verdicts, answered.verdict)}」で確定されました。分かったことは「${answered.answer}」です。`,
    ]
  }
  if (before === null)
    return [`この問題は、テーマ「${after.goal}」の問いになりました。`, ...confirmed(0)]
  const changes: string[] = []
  if (before.goal !== after.goal) changes.push(`目指すことが「${after.goal}」に変わりました。`)
  const old = before.questions.find((item) => item.id === id)
  if (now !== undefined && old !== undefined) {
    changes.push(...questionChanges(old, now, names))
    if (old.problem === null && now.problem !== null) changes.push('この問いに、問題が付きました。')
    if (old.evaluation === null && now.evaluation !== null) changes.push(SETTLED_EVALUATION)
    const used = (theme: Theme, question: Question) =>
      theme.evaluations.find((item) => item.id === question.evaluation)
    const [first, second] = [used(before, old), used(after, now)]
    if (first !== undefined && second !== undefined)
      changes.push(...evaluationChanges(first, second, names, unitOf(after, second.id)))
    changes.push(...confirmed(old.conclusions.length))
  }
  const others = (theme: Theme) =>
    theme.questions.filter((item) => item.id !== id).map((item) => [item.text, item.conclusions])
  if (!sameValue(others(before), others(after)))
    changes.push('同じテーマのほかの問いが変わりました。')
  return changes.length > 0 ? changes : ['このテーマの記録が変わりました。']
}

/** 数の欄の文を数にする (全角と 3 桁ごとの「,」も読む. 空は null, 数でなければ undefined) */
export function numberOf(value: string): number | null | undefined {
  const text = value.normalize('NFKC').replaceAll(',', '').trim()
  if (text === '') return null
  const number = Number(text)
  return Number.isFinite(number) ? number : undefined
}

/** 1 行に 1 つ書いた欄を並びにする (空の行は除く) */
export const linesOf = (value: string): string[] =>
  value
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => line !== '')
