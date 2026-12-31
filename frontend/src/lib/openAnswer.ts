import {
  answerValues,
  askedValues,
  isKeptLimits,
  isSameConclusion,
  limitParts,
  limitsBody,
  missingFrom,
} from './answer'
import { carriesLayerData, hasEvaluationData, measuredName, type BeginChoice } from './begin'
import { EMPTY_LAYERS_DRAFT, isLayersDraft, type LayersDraft } from './layers'
import type { NameTable } from './names'
import {
  LINE_LABELS,
  answerTableOf,
  hasTableErrors,
  isAnswerTable,
  isBlankLine,
  isMeasured,
  isSameTables,
  measuredNotes,
  numbersEvidence,
  numbersFormOf,
  tableLimits,
  type AnswerTable,
} from './numbers'
import { readStorage, writeStorage } from './storage'
import {
  NEXT_WAYS,
  QUESTION_KINDS,
  carriedParts,
  choiceBody,
  followingWith,
  latestOf,
  layerText,
  linesOf,
  madeOf,
  nextChoiceOf,
  runsPolicies,
  sameValue,
  sourceEvaluation,
  tablesOf,
  wordsOf,
  type Conclusion,
  type MeasureChoice,
  type NextWay,
  type Question,
  type QuestionKind,
  type StartLayer,
  type Theme,
} from './themes'

// 問題を付けずに答える問いの値. 書いた欄の値を作り, 書きかけを残し, 送る内容を組む

/** 欄の値 */
export interface OpenForm {
  answer: string
  tables: AnswerTable[]
  /** 使う人が書いた限界 (数の表があると必ず残る文は入れない) */
  limits: string[]
  /** 層ごとの測定についての書きかけ (送らない) */
  layers: LayersDraft
  nextText: string
  nextKind: QuestionKind
  nextCompare: string
  /** 次の問いで何を測るか */
  nextMeasure: MeasureChoice
  /** 次の問いへの進み方 (使う人が選んでいなければ null) */
  way: NextWay | null
  /** 次の問いの問題を, 何から始めるか */
  begin: BeginChoice
}

/** 送れない欄と, その理由の文 (数の表の細かい所は, 数の表の欄が自分で出す) */
export type OpenErrors = Partial<Record<keyof OpenForm, string>>

/** 答えの欄. 1 つの答えとして確定するので, どれかを触ったら, 残りも書いたときに見ていた値から動かさない */
const ANSWER_KEYS = ['answer', 'tables', 'limits'] as const

/** 答えの欄を触ったか */
const isAnswering = (touched: Partial<OpenForm>): boolean =>
  ANSWER_KEYS.some((key) => touched[key] !== undefined)

/** 確定した答えを, 答えの欄の値にする (無ければ空の欄) */
const answerParts = (
  item: Conclusion | null,
  texts: NameTable,
): Pick<OpenForm, (typeof ANSWER_KEYS)[number]> => ({
  answer: item?.answer ?? '',
  tables: tablesOf(item?.evidence ?? []).map(answerTableOf),
  // 必ず残す文は, 数の表に合わせて ML-Studio が足し引きするので, 直せる欄には入れない
  limits: missingFrom(item?.limits ?? [], [
    ...Object.values(texts),
    ...measuredNotes(tablesOf(item?.evidence ?? [])),
  ]),
})

/** 今の答えの番号 (まだ答えていなければ null) */
export const seenOf = (question: Question | undefined): number | null =>
  (question && latestOf(question)?.version) ?? null

/**
 * 答えの書きかけより後に, ほかの画面で別の答えが確定されたか
 *
 * @param question - 答える問い
 * @param touched - 触った欄の値
 * @param seen - 答えを書き始めたときの, 確定した答えの番号 (答えていなければ null)
 */
export const isOutdated = (
  question: Question,
  touched: Partial<OpenForm>,
  seen: number | null,
): boolean => isAnswering(touched) && seenOf(question) !== seen

/**
 * 触っていない欄の値 (答えを確定していれば, その答え)
 *
 * @param question - 答える問い
 * @param texts - 数の表のある答えに必ず残す限界の文 (名前の表の number_limits. 読めていなければ空)
 */
export function openForm(question: Question, texts: NameTable): OpenForm {
  return {
    ...answerParts(latestOf(question), texts),
    layers: EMPTY_LAYERS_DRAFT,
    nextText: '',
    nextKind: 'describe',
    nextCompare: '',
    nextMeasure: null,
    way: null,
    begin: null,
  }
}

/**
 * 欄に出す値. 書きかけより後にほかの画面で答えが確定されていれば, 触っていない答えの欄も, 書いたときに見ていた値に
 * する. 今の答えに合わせると, 自分の文に相手の限界と表が付いたまま確定できてしまうため
 *
 * @param question - 答える問い
 * @param texts - 数の表のある答えに必ず残す限界の文
 * @param touched - 触った欄の値
 * @param seen - 答えを書き始めたときの, 確定した答えの番号 (答えていなければ null)
 */
export function writtenForm(
  question: Question,
  texts: NameTable,
  touched: Partial<OpenForm>,
  seen: number | null,
): OpenForm {
  const before = question.conclusions.find((item) => item.version === seen) ?? null
  return {
    ...openForm(question, texts),
    ...(isOutdated(question, touched, seen) ? answerParts(before, texts) : {}),
    ...touched,
  }
}

/**
 * 次の問いへの進み方. 選んでいなければ, 「どうなっているか」は問いだけを足し, ほかはモデルを作って確かめるので
 * 問題を作る
 */
export const wayOf = ({ way, nextKind }: Pick<OpenForm, 'way' | 'nextKind'>): NextWay =>
  way ?? (nextKind === 'describe' ? 'question' : 'problem')

/**
 * 問題を作ると, どんな問題ができるかの文
 *
 * @param theme - テーマ
 * @param asked - 問題を付ける問いか, その前提にする, 問題を付けずに答える問いか, 次の問いの始まり方
 * @param text - 新しい問題の名前にする, 問いの呼び方
 * @param layer - モデルを組む元にする層 (使わなければ null)
 * @param layers - 始められる層 (測ったデータの名前を見分けるのに使う)
 * @returns 文 (問題を作れなければ null)
 */
export function makingText(
  theme: Theme,
  asked: Pick<Question, 'source' | 'start'>,
  text: string,
  layer: StartLayer | null = null,
  layers: StartLayer[] = [],
): string | null {
  const { start, source } = asked
  if (start === null) return null
  const model = layer === null ? '' : `使うモデルと層 (${layerText(layer)}) `
  if (start.kind === 'blank') {
    const made = `${text}の文を名前にした、新しい問題を作ります。`
    if (layer === null) return `${made}データは、作った後の画面で選びます。`
    const data = `層を測ったデータ (${measuredName(theme, layers, layer)}) `
    return hasEvaluationData(theme)
      ? `${made}${model}を、初めから入れておきます。${data}は、評価に使う分が入っていれば除いてから入れます。入れられなければ、作った後の画面に理由を出します。`
      : `${made}${data}と、${model}を、初めから入れておきます。`
  }
  const evaluation = sourceEvaluation(theme, asked)
  const policy = evaluation !== undefined && runsPolicies(evaluation)
  const name = source?.problem.name ?? null
  const from = `前の問題${name === null ? '' : `「${name}」`}`
  if (layer === null) return `${from}${carriedParts(policy)}`
  const other = carriesLayerData(theme, asked, layer)
    ? ''
    : `層を測ったデータ (${measuredName(theme, layers, layer)}) は入れません。`
  return `${from}の答えとデータを引き継ぎ、${model}を入れた問題を作ります。${other}分析の手順、${wordsOf(policy).thing}の定義、学習の設定は、前の${wordsOf(policy).thing}に合わせたものなので引き継ぎません。`
}

/** 確定する答えの限界 (数の表があると必ず残る文を, 先に並べる) */
const sentLimits = (form: OpenForm, texts: NameTable): string[] =>
  limitsBody(tableLimits(form.tables, texts), form.limits)

/** 前に確定した答えから何も変えていないか (次の問いだけを足せばよいか. 見直しが必要な答えは, 確定し直すので偽) */
export function isSameAnswer(question: Question, form: OpenForm, texts: NameTable): boolean {
  const latest = latestOf(question)
  const kept = tablesOf(latest?.evidence ?? [])
  // 数の表について必ず残す文は, 数の表だけで決まるので, 数の表を比べれば足りる
  const settled = [...Object.values(texts), ...measuredNotes([...form.tables, ...kept])]
  const partsOf = (limits: string[]) => limitParts({ fixed: [], table_limits: settled }, limits)
  return (
    latest !== null &&
    question.marks.length === 0 &&
    form.answer.trim() === latest.answer &&
    sameValue(partsOf(sentLimits(form, texts)), partsOf(latest.limits)) &&
    isSameTables(form.tables, kept)
  )
}

/** 足りない欄を探す (足りていれば空) */
export function openErrors(question: Question, form: OpenForm, texts: NameTable): OpenErrors {
  const asks = form.nextText.trim() !== ''
  return {
    ...(form.answer.trim() === '' ? { answer: '分かったことを書いてください。' } : {}),
    ...(hasTableErrors(form.tables) ? { tables: '数の表に、直してほしい所があります。' } : {}),
    ...(isSameAnswer(question, form, texts) && !asks
      ? { nextText: '次の問いを書くか、答えを直してください。' }
      : {}),
    ...(asks && form.nextKind === 'choose' && linesOf(form.nextCompare).length === 0
      ? { nextCompare: '比べるものを 1 行に 1 つ書いてください。' }
      : {}),
  }
}

/**
 * 送る内容を組む
 *
 * 「使ってよいか」と「どれにするか」は, モデルを作って測ってから答える. 問題を付けずに答えるときは, 分かったことだけを
 * 残せるように, 問い方を「どうなっているか」にする. 線は, 次の問いに引き継げるように残す (次の問いで測るものを
 * 替えたら引き継がない)
 *
 * @param question - 答える問い
 * @param form - 欄の値
 * @param texts - 数の表のある答えに必ず残す限界の文
 * @returns `POST /api/studio/themes/{識別子}/questions/{問いの識別子}/answer` に送る内容 (テーマのバージョンを除く)
 */
export function openBody(question: Question, form: OpenForm, texts: NameTable) {
  const text = form.nextText.trim()
  const kind = form.nextKind
  // 書きかけに残ったものが, もう選べないことがある
  const measure = nextChoiceOf(question.next_choices, form.nextMeasure)?.choice ?? null
  return {
    question: {
      text: question.text,
      kind: 'describe' as const,
      line: question.line,
      margin: null,
      compare: question.kind === 'describe' ? question.compare : [],
    },
    conclusion: isSameAnswer(question, form, texts)
      ? null
      : {
          answer: form.answer.trim(),
          verdict: null,
          evidence: [
            // 問題を外した問いには, 前の問題の根拠が残っていることがある
            ...madeOf(latestOf(question)?.evidence ?? []).map((item) => ({
              kind: item.kind,
              id: item.id,
              problem: item.problem.id,
              text: item.text,
            })),
            ...numbersEvidence(form.tables),
          ],
          limits: sentLimits(form, texts),
        },
    next_question:
      text === ''
        ? null
        : {
            text,
            kind,
            line: kind === 'usable' && measure === null ? question.line : null,
            margin: null,
            compare: kind === 'choose' ? linesOf(form.nextCompare) : [],
            ...choiceBody(measure),
          },
  }
}

/** 送る内容 */
export type OpenBody = ReturnType<typeof openBody>

/** 問題の無い問いに答える API の応答 */
export interface OpenAnswered {
  theme: Theme
  /** 答えた問いの識別子 */
  question: string
  /** 足した次の問いの識別子 (足していなければ null) */
  next_question: string | null
}

/** 送った後の様子 */
export type OpenSent =
  /** 答えを残せた (`next` は次の問いの識別子. 足していなければ null) */
  | { status: 'saved'; next: string | null }
  /** 見ている間に, ほかの画面で変わっていた (`now` は読み直したテーマ) */
  | { status: 'changed'; now: Theme }
  /** 断られたか, 届かなかった (`conflict` は, テーマは変わっていないのに, 今の記録と合わずに断られたか) */
  | { status: 'failed'; message: string; conflict: boolean }

/**
 * 送った内容が, もう全て残っているか (返事が届かなかっただけか)
 *
 * @param before - 送ったときに見ていた問い
 * @param sent - 送った内容
 * @param read - 送ったときに, 名前の表を読めていたか
 * @param now - 読み直したテーマ
 * @returns 残っていれば次の問いの識別子 (足していなければ null). 残っていなければ undefined
 */
export function savedNext(
  before: Question,
  sent: OpenBody,
  read: boolean,
  now: Theme,
): string | null | undefined {
  const question = now.questions.find((item) => item.id === before.id)
  const latest = question === undefined ? null : latestOf(question)
  if (question === undefined || latest === null) return undefined
  const { conclusion, next_question: next } = sent
  const isKept =
    conclusion === null
      ? isSameConclusion(latestOf(before), latest)
      : question.marks.length === 0 &&
        sameValue(answerValues(conclusion), answerValues(latest)) &&
        isKeptLimits(conclusion.limits, latest, read)
  if (!isKept) return undefined
  if (next === null) return null
  const added = followingWith(now, question, next.text, next.evaluation_choice ?? null)
  return added !== undefined && sameValue(askedValues(added), askedValues(next))
    ? added.id
    : undefined
}

/** もう足した問いと同じ文を, 書きかけの次の問いから外す (同じ問いへ 2 度進まないように) */
function withoutAdded(
  theme: Theme,
  question: Question,
  touched: Partial<OpenForm>,
): Partial<OpenForm> {
  const { nextText = '', nextMeasure = null } = touched
  if (followingWith(theme, question, nextText, nextMeasure) === undefined) return touched
  const {
    nextText: _text,
    nextKind: _kind,
    nextCompare: _compare,
    nextMeasure: _measure,
    way: _way,
    begin: _begin,
    ...left
  } = touched
  return left
}

/**
 * ほかの画面で変わっていたときに, 読み直した問いへ重ねる書きかけを作る
 *
 * ほかの画面で答えが確定されていたら, 送った答えと限界と数の表を, 触っていない欄も含めて書きかけに残す. 触った欄
 * だけを残すと, 自分の文に相手の限界と表が付いたまま確定できてしまうため
 *
 * @param before - 送ったときに見ていた問い
 * @param sent - 送った内容
 * @param form - 送ったときの欄の値
 * @param touched - 送ったときに触っていた欄
 * @param seen - 送ったときの, 答えを書き始めたときの番号
 * @param now - 読み直したテーマ
 * @returns 触った欄の値と, 答えを書き始めたときの番号. 番号を今のものに進めるのは, 触っていない答えの欄も残したか,
 *   残す答えが無いときだけ
 */
export function openDraftAfter(
  before: Question,
  sent: OpenBody,
  form: OpenForm,
  touched: Partial<OpenForm>,
  seen: number | null,
  now: Theme,
): { touched: Partial<OpenForm>; seen: number | null } {
  const question = now.questions.find((item) => item.id === before.id)
  if (question === undefined) return { touched, seen }
  const left = withoutAdded(now, question, touched)
  const latest = latestOf(question)
  // 次の問いだけを送ったのなら, 答えは前に確定したものなので, 書きかけにしない
  if (sent.conclusion === null) {
    const { answer: _answer, tables: _tables, limits: _limits, ...next } = left
    return { touched: next, seen: seenOf(question) }
  }
  if (latest === null || isSameConclusion(latestOf(before), latest)) return { touched: left, seen }
  const { answer, tables, limits } = form
  return { touched: { ...left, answer, tables, limits }, seen: seenOf(question) }
}

/** 書きかけの数の表を, 読んで写せる文の並びにする (空の欄は除く) */
export function writtenTexts(table: AnswerTable): string[] {
  const form = isMeasured(table) ? numbersFormOf(table) : table
  const { what, how, unit, counted, measured_on, rows, pasted } = form
  const lines = rows
    .filter((line) => !isBlankLine(line))
    .map((line) => {
      const rest = (['low', 'high', 'count'] as const)
        .filter((key) => line[key].trim() !== '')
        .map((key) => `${LINE_LABELS[key]} ${line[key]}`)
      return `${line.name}: ${line.value}${unit}${rest.length > 0 ? `（${rest.join('、')}）` : ''}`
    })
  return [what, how, ...lines, counted, measured_on, pasted].filter((text) => text.trim() !== '')
}

/** 書きかけを残す localStorage の鍵 (問いごと) */
const draftKey = (theme: string, question: string) => `studio-open-answer:${theme}:${question}`

/** 欄ごとの, 残した値の形の確認 */
const SHAPES: { [Key in keyof OpenForm]: (value: unknown) => boolean } = (() => {
  const text = (value: unknown) => typeof value === 'string'
  return {
    answer: text,
    tables: (value: unknown) => Array.isArray(value) && value.every(isAnswerTable),
    limits: (value: unknown) => Array.isArray(value) && value.every(text),
    layers: isLayersDraft,
    nextText: text,
    nextKind: (value: unknown) => QUESTION_KINDS.some((item) => item === value),
    nextCompare: text,
    nextMeasure: (value: unknown) => value === null || text(value),
    // モデルの無い答えなので, 選んだモデルをそのまま使うことは無い
    way: (value: unknown) => NEXT_WAYS.some((item) => item === value && item !== 'borrow'),
    begin: text,
  }
})()

/** 残した値を, そのまま読む (読めないか, 無ければ空) */
function readSaved(theme: Theme, question: Pick<Question, 'id'>): Record<string, unknown> {
  try {
    const saved: unknown = JSON.parse(readStorage(draftKey(theme.id, question.id)) ?? 'null')
    return typeof saved === 'object' && saved !== null ? { ...saved } : {}
  } catch {
    return {}
  }
}

/** 残した値のうち, 欄の値 (形の違う値は除く) */
const touchedOf = (saved: Record<string, unknown>): Partial<OpenForm> =>
  Object.fromEntries(
    Object.entries(saved).filter(
      ([key, value]) => Object.hasOwn(SHAPES, key) && SHAPES[key as keyof OpenForm](value),
    ),
  )

/** 書きかけの, 触った欄の値を読む (形の違う値は除く. 無ければ空) */
export const readOpenDraft = (theme: Theme, question: Question): Partial<OpenForm> =>
  withoutAdded(theme, question, touchedOf(readSaved(theme, question)))

/** 書きかけの答えを書き始めたときの, 確定した答えの番号を読む (答えていなければ null) */
export function readSeen(theme: Theme, question: Pick<Question, 'id'>): number | null {
  const { seen } = readSaved(theme, question)
  return typeof seen === 'number' ? seen : null
}

/**
 * 書きかけを残す (画面を移っても, 書いた文と数を失わないため. 触った欄が無ければ消す)
 *
 * @param theme - テーマ
 * @param question - 答える問い
 * @param touched - 触った欄の値
 * @param seen - 答えを書き始めたときの, 確定した答えの番号 (答えていなければ null)
 */
export function writeOpenDraft(
  theme: Theme,
  question: Pick<Question, 'id'>,
  touched: Partial<OpenForm>,
  seen: number | null = null,
): void {
  writeStorage(draftKey(theme.id, question.id), savedText(touched, seen))
}

/** 書きかけを残す文 (触った欄が無ければ null) */
const savedText = (touched: Partial<OpenForm>, seen: number | null): string | null =>
  Object.keys(touched).length === 0
    ? null
    : JSON.stringify(seen === null ? touched : { ...touched, seen })

/** 送り終えた書きかけを消す. ほかの画面で書いた別の書きかけに替わっていれば, 残す */
export function dropOpenDraft(theme: Theme, question: Question, touched: Partial<OpenForm>): void {
  // もう足した次の問いは, 読むときに除いている
  const mine = [touchedOf(readSaved(theme, question)), readOpenDraft(theme, question)]
  if (mine.some((item) => sameValue(item, touched))) writeOpenDraft(theme, question, {})
}

/**
 * 書きかけは画面の間で 1 つなので, ほかの画面が別の書きかけで上書きしてから消すと, 開いて書いている文も失われる.
 * そのときに残し直す. 同じ中身が確定されたか消されたのなら, 使う人が片付けたものなので戻さない
 *
 * @param theme - テーマ
 * @param question - 答える問い
 * @param touched - 開いている画面で触った欄の値
 * @param seen - 答えを書き始めたときの, 確定した答えの番号
 * @returns 見張りを止める関数
 */
export function keepOpenDraft(
  theme: Theme,
  question: Pick<Question, 'id'>,
  touched: Partial<OpenForm>,
  seen: number | null,
): () => void {
  const key = draftKey(theme.id, question.id)
  const hear = (event: StorageEvent) => {
    if (event.key !== key || event.newValue !== null) return
    if (event.oldValue !== savedText(touched, seen)) writeOpenDraft(theme, question, touched, seen)
  }
  window.addEventListener('storage', hear)
  return () => window.removeEventListener('storage', hear)
}
