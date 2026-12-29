import {
  answerValues,
  askedValues,
  isKeptLimits,
  isSameConclusion,
  limitParts,
  limitsBody,
  missingFrom,
} from './answer'
import type { NameTable } from './names'
import {
  LINE_LABELS,
  isBlankLine,
  isNumbersForm,
  isSameTables,
  numbersErrors,
  numbersEvidence,
  numbersFormOf,
  tableLimits,
  type NumbersForm,
} from './numbers'
import { readStorage, writeStorage } from './storage'
import {
  NEXT_WAYS,
  QUESTION_KINDS,
  carriedParts,
  choiceBody,
  followingWith,
  latestOf,
  linesOf,
  madeOf,
  nextChoiceOf,
  runsPolicies,
  sameValue,
  sourceEvaluation,
  tablesOf,
  type MeasureChoice,
  type NextWay,
  type Question,
  type QuestionKind,
  type Theme,
} from './themes'

// 問題を付けずに答える問いの値. 書いた欄の値を作り, 書きかけを残し, 送る内容を組む

/** 欄の値 */
export interface OpenForm {
  answer: string
  tables: NumbersForm[]
  /** 使う人が書いた限界 (数の表があると必ず残る文は入れない) */
  limits: string[]
  nextText: string
  nextKind: QuestionKind
  nextCompare: string
  /** 次の問いで何を測るか */
  nextMeasure: MeasureChoice
  /** 次の問いへの進み方 (使う人が選んでいなければ null) */
  way: NextWay | null
}

/** 送れない欄と, その理由の文 (数の表の細かい所は, 数の表の欄が自分で出す) */
export type OpenErrors = Partial<Record<keyof OpenForm, string>>

/**
 * 触っていない欄の値 (答えを確定していれば, その答え)
 *
 * @param question - 答える問い
 * @param texts - 数の表のある答えに必ず残す限界の文 (名前の表の number_limits. 読めていなければ空)
 */
export function openForm(question: Question, texts: NameTable): OpenForm {
  const latest = latestOf(question)
  return {
    answer: latest?.answer ?? '',
    tables: tablesOf(latest?.evidence ?? []).map(numbersFormOf),
    // 必ず残す文は, 数の表に合わせて ML-Studio が足し引きするので, 直せる欄には入れない
    limits: missingFrom(latest?.limits ?? [], Object.values(texts)),
    nextText: '',
    nextKind: 'describe',
    nextCompare: '',
    nextMeasure: null,
    way: null,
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
 * @returns 文 (問題を作れなければ null)
 */
export function makingText(
  theme: Theme,
  asked: Pick<Question, 'source' | 'start'>,
  text: string,
): string | null {
  const { start, source } = asked
  if (start === null) return null
  if (start.kind === 'blank')
    return `${text}の文を名前にした、新しい問題を作ります。データは、作った後の画面で選びます。`
  const evaluation = sourceEvaluation(theme, asked)
  const name = source?.problem.name ?? null
  return `前の問題${name === null ? '' : `「${name}」`}${carriedParts(evaluation !== undefined && runsPolicies(evaluation))}`
}

/** 確定する答えの限界 (数の表があると必ず残る文を, 先に並べる) */
const sentLimits = (form: OpenForm, texts: NameTable): string[] =>
  limitsBody(tableLimits(form.tables, texts), form.limits)

/** 前に確定した答えから何も変えていないか (次の問いだけを足せばよいか. 見直しが必要な答えは, 確定し直すので偽) */
export function isSameAnswer(question: Question, form: OpenForm, texts: NameTable): boolean {
  const latest = latestOf(question)
  // 数の表について必ず残す文は, 書いた数だけで決まるので, 数を比べれば足りる
  const partsOf = (limits: string[]) =>
    limitParts({ fixed: [], table_limits: Object.values(texts) }, limits)
  return (
    latest !== null &&
    question.marks.length === 0 &&
    form.answer.trim() === latest.answer &&
    sameValue(partsOf(sentLimits(form, texts)), partsOf(latest.limits)) &&
    isSameTables(form.tables, tablesOf(latest.evidence))
  )
}

/** 足りない欄を探す (足りていれば空) */
export function openErrors(question: Question, form: OpenForm, texts: NameTable): OpenErrors {
  const asks = form.nextText.trim() !== ''
  return {
    ...(form.answer.trim() === '' ? { answer: '分かったことを書いてください。' } : {}),
    ...(form.tables.some((table) => numbersErrors(table) !== null)
      ? { tables: '数の表に、直してほしい所があります。' }
      : {}),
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
  const measure = nextChoiceOf(question, form.nextMeasure)?.choice ?? null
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
  /** 断られたか, 届かなかった */
  | { status: 'failed'; message: string }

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
 * @param now - 読み直したテーマ
 */
export function openDraftAfter(
  before: Question,
  sent: OpenBody,
  form: OpenForm,
  touched: Partial<OpenForm>,
  now: Theme,
): Partial<OpenForm> {
  const question = now.questions.find((item) => item.id === before.id)
  if (question === undefined) return touched
  const left = withoutAdded(now, question, touched)
  const latest = latestOf(question)
  // 次の問いだけを送ったのなら, 残す答えは無い
  if (sent.conclusion === null || latest === null || isSameConclusion(latestOf(before), latest))
    return left
  const { answer, tables, limits } = form
  return { ...left, answer, tables, limits }
}

/** 書きかけの数の表を, 読んで写せる文の並びにする (空の欄は除く) */
export function writtenTexts(form: NumbersForm): string[] {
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
    tables: (value: unknown) => Array.isArray(value) && value.every(isNumbersForm),
    limits: (value: unknown) => Array.isArray(value) && value.every(text),
    nextText: text,
    nextKind: (value: unknown) => QUESTION_KINDS.some((item) => item === value),
    nextCompare: text,
    nextMeasure: (value: unknown) => value === null || text(value),
    way: (value: unknown) => NEXT_WAYS.some((item) => item === value),
  }
})()

/** 書きかけの, 触った欄の値を読む (形の違う値は除く. 無ければ空) */
export function readOpenDraft(theme: Theme, question: Question): Partial<OpenForm> {
  try {
    const saved: unknown = JSON.parse(readStorage(draftKey(theme.id, question.id)) ?? 'null')
    if (typeof saved !== 'object' || saved === null) return {}
    const touched: Partial<OpenForm> = Object.fromEntries(
      Object.entries(saved).filter(
        ([key, value]) => Object.hasOwn(SHAPES, key) && SHAPES[key as keyof OpenForm](value),
      ),
    )
    return withoutAdded(theme, question, touched)
  } catch {
    return {}
  }
}

/** 書きかけを残す (画面を移っても, 書いた文と数を失わないため. 触った欄が無ければ消す) */
export function writeOpenDraft(
  theme: Theme,
  question: Pick<Question, 'id'>,
  touched: Partial<OpenForm>,
): void {
  writeStorage(
    draftKey(theme.id, question.id),
    Object.keys(touched).length === 0 ? null : JSON.stringify(touched),
  )
}
