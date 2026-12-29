import { missingFrom } from './answer'
import type { NameTable } from './names'
import {
  isNumbersForm,
  isSameTables,
  numbersBody,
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
  latestOf,
  linesOf,
  madeOf,
  runsPolicies,
  sameValue,
  tablesOf,
  type Evidence,
  type NextWay,
  type ProblemStart,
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
 * @param start - 何から始まるか
 * @param text - 新しい問題の名前にする, 問いの呼び方
 * @returns 文 (問題を作れなければ null)
 */
export function makingText(start: ProblemStart, text: string): string | null {
  if (start.kind === 'none') return null
  return start.kind === 'blank'
    ? `${text}の文を名前にした、新しい問題を作ります。データは、作った後の画面で選びます。`
    : `前の問題${carriedParts(runsPolicies(start.evaluation))}`
}

/** 確定する答えの限界 (数の表があると必ず残る文を, 先に並べる) */
function sentLimits(form: OpenForm, texts: NameTable): string[] {
  const fixed = tableLimits(form.tables, texts)
  const written = form.limits.map((item) => item.trim()).filter((item) => item !== '')
  return [...fixed, ...missingFrom(written, fixed)]
}

/** 限界が同じか (必ず残る文の並ぶ場所は ML-Studio が決めるので, 並び順は見ない) */
const isSameLimits = (first: string[], second: string[]): boolean =>
  sameValue([...first].sort(), [...second].sort())

/** 前に確定した答えから何も変えていないか (次の問いだけを足せばよいか. 見直しが必要な答えは, 確定し直すので偽) */
export function isSameAnswer(question: Question, form: OpenForm, texts: NameTable): boolean {
  const latest = latestOf(question)
  return (
    latest !== null &&
    question.marks.length === 0 &&
    form.answer.trim() === latest.answer &&
    isSameLimits(sentLimits(form, texts), latest.limits) &&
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
 * 残せるように, 問い方を「どうなっているか」にする. 線は, 次の問いに引き継げるように残す
 *
 * @param question - 答える問い
 * @param form - 欄の値
 * @param texts - 数の表のある答えに必ず残す限界の文
 * @returns `POST /api/studio/themes/{識別子}/questions/{問いの識別子}/answer` に送る内容 (テーマのバージョンを除く)
 */
export function openBody(question: Question, form: OpenForm, texts: NameTable) {
  const text = form.nextText.trim()
  const kind = form.nextKind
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
            line: kind === 'usable' ? question.line : null,
            margin: null,
            compare: kind === 'choose' ? linesOf(form.nextCompare) : [],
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

/** 問いの答えを前提にした, 同じ文の次の問い (無ければ undefined) */
const followingWith = (theme: Theme, question: Question, text: string): Question | undefined =>
  theme.questions.find(
    (item) =>
      item.text === text.trim() &&
      item.premises.some((premise) => premise.question === question.id),
  )

/** 根拠の中身 (画面に出す名前は含めない) */
const evidenceValues = (evidence: Evidence<unknown>[]) =>
  evidence.map((item) =>
    item.kind === 'numbers'
      ? // 書いていない項目の有る無しをそろえる
        numbersBody(numbersFormOf(item.numbers))
      : [item.kind, item.id, item.text],
  )

/**
 * 送った内容が, もう全て残っているか (返事が届かなかっただけか)
 *
 * @param before - 送ったときに見ていた問い
 * @param sent - 送った内容
 * @param now - 読み直したテーマ
 * @returns 残っていれば次の問いの識別子 (足していなければ null). 残っていなければ undefined
 */
export function savedNext(before: Question, sent: OpenBody, now: Theme): string | null | undefined {
  const question = now.questions.find((item) => item.id === before.id)
  const latest = question === undefined ? null : latestOf(question)
  if (question === undefined || latest === null) return undefined
  const { conclusion, next_question: next } = sent
  const seen = latestOf(before)
  const isKept =
    conclusion === null
      ? latest.version === seen?.version && latest.confirmed_at === seen.confirmed_at
      : question.marks.length === 0 &&
        latest.answer === conclusion.answer &&
        latest.verdict === conclusion.verdict &&
        isSameLimits(latest.limits, conclusion.limits) &&
        sameValue(evidenceValues(latest.evidence), evidenceValues(conclusion.evidence))
  if (!isKept) return undefined
  return next === null ? null : followingWith(now, question, next.text)?.id
}

/**
 * ほかの画面で変わっていたときに, 読み直した問いへ重ねる書きかけを作る
 *
 * ほかの画面で答えが確定されていたら, 送った答えを, 触っていない欄も含めて書きかけに残す. 触った欄だけを
 * 残すと, 自分の文と相手の答えが混ざったまま確定できてしまうため
 *
 * @param before - 送ったときに見ていた問い
 * @param form - 送ったときの欄の値
 * @param touched - 送ったときに触っていた欄
 * @param now - 読み直したテーマ
 */
export function openDraftAfter(
  before: Question,
  form: OpenForm,
  touched: Partial<OpenForm>,
  now: Theme,
): Partial<OpenForm> {
  const question = now.questions.find((item) => item.id === before.id)
  const latest = question === undefined ? null : latestOf(question)
  const { answer, tables, limits } = form
  const isAnswered = latest !== null && latest.version !== latestOf(before)?.version
  return isAnswered ? { ...touched, answer, tables, limits } : touched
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
    way: (value: unknown) => NEXT_WAYS.some((item) => item === value),
  }
})()

/**
 * 書きかけの, 触った欄の値を読む (形の違う値は除く. 無ければ空). もう足した問いと同じ文は, 次の問いの欄から
 * 外す (同じ問いへ 2 度進まないように)
 */
export function readOpenDraft(theme: Theme, question: Question): Partial<OpenForm> {
  try {
    const saved: unknown = JSON.parse(readStorage(draftKey(theme.id, question.id)) ?? 'null')
    if (typeof saved !== 'object' || saved === null) return {}
    const touched: Partial<OpenForm> = Object.fromEntries(
      Object.entries(saved).filter(
        ([key, value]) => Object.hasOwn(SHAPES, key) && SHAPES[key as keyof OpenForm](value),
      ),
    )
    if (followingWith(theme, question, touched.nextText ?? '') === undefined) return touched
    const { nextText: _text, nextKind: _kind, nextCompare: _compare, way: _way, ...left } = touched
    return left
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
