import { failureText } from './auth'
import { nameOf, type ScreenNames } from './names'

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

/** 良い向き */
export type Better = 'lower' | 'higher'

/** 測る項目 */
export interface Metric {
  name: string
  better: Better
}

/** 守る線 (測る項目のほかに, 越えてはいけない線を決めた項目) */
export interface Guard extends Metric {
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

/** 評価 */
export interface Evaluation extends EvaluationInput {
  id: string
}

/** 付いている問題 (`missing` は消えたか. 分からなければ null) */
export interface ProblemRef {
  id: string
  name: string | null
  missing: boolean | null
}

/** 根拠 */
export interface Evidence<Problem = ProblemRef> {
  kind: 'result' | 'experiment'
  id: string
  problem: Problem
  text: string | null
}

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
  evaluation: Evaluation
  premises: Premise[]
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
  basis: Basis
}

/** 見直しが必要な所 (問いの線など, 評価, 前提の問い) */
export interface Mark {
  target: 'question' | 'evaluation' | 'premise'
  id: string
}

/** 問い */
export interface Question {
  id: string
  text: string
  kind: QuestionKind
  evaluation: string
  line: number | null
  margin: number | null
  compare: string[]
  problem: ProblemRef | null
  premises: Premise[]
  kept: { basis: Basis; kept_at: string } | null
  conclusions: Conclusion[]
  marks: Mark[]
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
}

/** API の応答 (断られたときは状態の数と文. つながらなければ `status` は null) */
export type Reply<T> = { ok: true; body: T } | { ok: false; status: number | null; message: string }

/** つながらないか, 読めない応答が返ったときの文 */
const NO_REPLY =
  'ML-Studio から返事がありません。動いているかを確かめてから、もう一度試してください。'

/**
 * ML-Studio の API を呼ぶ. 断られたときは, ML-Studio が決めた文 (`detail`) をそのまま出せる形で返す
 *
 * @param method - メソッド
 * @param path - `/api/studio` の後のパス
 * @param body - 送る JSON (省けば送らない)
 * @param signal - やめる合図
 * @returns 応答の JSON か, 断られた理由
 */
export async function callStudio<T>(
  method: 'GET' | 'POST' | 'PUT',
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<Reply<T>> {
  try {
    const response = await fetch(`/api/studio${path}`, {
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

/** 何番目かの呼び方 (「2 つ目」. 10 からは「10 個目」) */
export const orderOf = (order: number) => (order < 10 ? `${order} つ目` : `${order} 個目`)

/** テーマの中の問いの呼び方 (「2 つ目の問い」. テーマに無い問いは「前の問い」) */
export function questionNameOf(theme: Theme, id: string): string {
  const index = theme.questions.findIndex((item) => item.id === id)
  return index < 0 ? '前の問い' : `${orderOf(index + 1)}の問い`
}

/** 問題に取り込んだデータの場所 (`…/problems/<問題の識別子>/data/<コピーごとの名前>/<元の名前>`) */
const COPIED = /\/problems\/([^/]+)\/data\/[^/]+\/[^/]+\/*$/

/** 名前だけでは何のデータか分からない, ありふれた名前 */
const COMMON_NAME = /^(data|dataset|train|test|input|table|\d+)(\.[^/]+)?$/i

/** 場所の最後の名前 (ファイルかフォルダの名前) */
const lastName = (source: string) => source.split('/').findLast((part) => part !== '') ?? source

/**
 * 評価のデータの呼び方. ファイルかフォルダの名前だけを出す. 名前だけでは分からないとき (ありふれた名前か,
 * テーマの中に同じ名前の別のデータがある) は, 取り込んだ問題の名前を添える
 */
export function dataNameOf(theme: Theme, source: string): string {
  const name = lastName(source)
  const doubled = theme.evaluations.some(
    ({ data }) => data !== null && data.source !== source && lastName(data.source) === name,
  )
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

/** 確定した日 (「2026-12-26」. 読めなければ空) */
export function dayOf(value: string | null): string {
  const date = new Date(value ?? '')
  if (Number.isNaN(date.getTime())) return ''
  const pad = (part: number) => String(part).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

/** 良い向きを, 線の文の「以上」と「以下」にする */
export const sideOf = (better: Better) => (better === 'higher' ? '以上' : '以下')

/** 線を文にする (「誤差が 0.5 以下なら使ってよい」) */
export const lineText = (metric: Metric, line: number) =>
  `${metric.name} が ${line} ${sideOf(metric.better)}なら使ってよい`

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

/**
 * 評価の変わった所を文にする (名前だけの直しは, 測った数が変わらないので入れない)
 *
 * @param before - 答えを確定したときの評価
 * @param now - 今の評価
 * @returns 変わった所の文 (変わっていなければ空)
 */
export function evaluationChanges(before: EvaluationInput, now: EvaluationInput): string[] {
  const changes: string[] = []
  if (before.metric.name !== now.metric.name)
    changes.push(`測る項目が「${before.metric.name}」から「${now.metric.name}」に変わりました。`)
  else if (before.metric.better !== now.metric.better)
    changes.push(`「${now.metric.name}」の良い向きが変わりました。`)
  if (!sameValue(before.data, now.data)) changes.push('評価のデータが変わりました。')
  if (before.method !== now.method) changes.push('測り方が変わりました。')
  if (before.conditions !== now.conditions) changes.push('測る条件が変わりました。')
  if (!sameSet(before.guards, now.guards)) changes.push('守る線が変わりました。')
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

/**
 * 見直しが必要な問いの, 答えを確定した後に変わった所を文にする
 *
 * @param theme - テーマ
 * @param question - テーマの中の問い
 * @returns 変わった所の文 (見直しが必要でなければ空)
 */
export function reviewTexts(theme: Theme, question: Question): string[] {
  const basis = question.kept?.basis ?? latestOf(question)?.basis ?? null
  const texts = question.marks.flatMap((mark) => {
    if (mark.target === 'premise')
      return [`前提にした ${questionNameOf(theme, mark.id)}の答えが変わりました。`]
    if (basis === null) return []
    if (mark.target === 'question') return lineChanges(basis.question, question)
    const now = theme.evaluations.find((item) => item.id === mark.id)
    if (now === undefined) return []
    return now.id === basis.evaluation.id
      ? evaluationChanges(basis.evaluation, now)
      : ['別の評価で測ることになりました。']
  })
  // 変わった所を言い表せなくても, 見直しが必要なことは伝える
  return question.marks.length > 0 && texts.length === 0
    ? ['答えの元にしたものが変わりました。']
    : texts
}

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
    const used = (theme: Theme, question: Question) =>
      theme.evaluations.find((item) => item.id === question.evaluation)
    const [first, second] = [used(before, old), used(after, now)]
    if (first !== undefined && second !== undefined)
      changes.push(...evaluationChanges(first, second))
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
