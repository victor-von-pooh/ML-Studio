import { readStorage, writeStorage } from './storage'
import {
  ANSWER_VERDICTS,
  QUESTION_KINDS,
  latestOf,
  linesOf,
  numberOf,
  sameValue,
  type AnswerVerdict,
  type Better,
  type Conclusion,
  type EvaluationInput,
  type Evidence,
  type Question,
  type QuestionKind,
  type Theme,
} from './themes'

// 答えと次の問いを決める画面の値. 下書きから欄の値を作り, 書きかけを残し, 送る内容を組む

/** 根拠の下書き (`path` は中身を開く, 段階の中のパス) */
export interface EvidenceDraft extends Evidence<string> {
  name: string
  created_at: string | null
  path: string | null
}

/** `GET /api/studio/problems/{識別子}/answer` の応答 */
export interface AnswerSource {
  problem: { id: string; name: string }
  /** 問題が付いているテーマ (まだ無ければ null) */
  theme: Theme | null
  /** 問題が付いている問いの識別子 */
  question: string | null
  draft: {
    goal: string
    question: { text: string; kind: QuestionKind }
    evaluation: EvaluationInput
    answer: string
    verdict: AnswerVerdict | null
    evidence: EvidenceDraft[]
    limits: string[]
  }
  /** 推論の結果から言い切れない理由と, 次にすることと, 戻る先 (言い切れれば null) */
  undecided: { reason: string; next: string; path: string | null } | null
}

/** `POST /api/studio/problems/{識別子}/answer` の応答 */
export interface Answered {
  theme: Theme
  question: string
  next: { question: string; problem: string | null } | null
  failure: string | null
}

/** 欄の値 (数と並びも, 書いたままの文で持つ) */
export interface AnswerForm {
  goal: string
  text: string
  kind: QuestionKind
  metric: string
  better: Better
  line: string
  compare: string
  answer: string
  verdict: AnswerVerdict | null
  limits: string[]
  nextText: string
  nextKind: QuestionKind
  nextCompare: string
}

/** 送れない欄と, その理由の文 */
export type FormErrors = Partial<Record<keyof AnswerForm, string>>

/** データで測る評価の測り方 (推論の結果から言い切れるかが, 答えを確定できるかを決める) */
const DATA_METHODS = ['fixed', 'moving']

/** 答えている問い (まだテーマが無ければ null) */
export const askedOf = (source: AnswerSource): Question | null =>
  source.theme?.questions.find((item) => item.id === source.question) ?? null

/** 答えている問いを測る評価 (まだテーマが無ければ下書き) */
export function evaluationOf(source: AnswerSource): EvaluationInput {
  const id = askedOf(source)?.evaluation
  return source.theme?.evaluations.find((item) => item.id === id) ?? source.draft.evaluation
}

/**
 * 前に確定した答えのうち, 今の推論の結果でもそのまま使えるもの
 *
 * 新しい推論の結果が出ているのに前の答えを欄に入れると, 古い数で答え直すことになるため, 最も新しい
 * 結果が前の答えの根拠に入っているとき (か, 推論の結果が無いとき) だけ返す
 *
 * @param source - 画面の元の値
 * @returns 前の答え (無いか, 新しい結果があれば null)
 */
export function keptAnswer(source: AnswerSource): Conclusion | null {
  const question = askedOf(source)
  const latest = question === null ? null : latestOf(question)
  const result = source.draft.evidence.find((item) => item.kind === 'result')
  if (latest === null || result === undefined) return latest
  return latest.evidence.some((item) => item.kind === 'result' && item.id === result.id)
    ? latest
    : null
}

/** 触っていない欄に入れる値を作る */
export function initialForm(source: AnswerSource): AnswerForm {
  const { draft } = source
  const question = askedOf(source)
  const metric = evaluationOf(source).metric
  const kept = keptAnswer(source)
  return {
    goal: draft.goal,
    text: question?.text ?? draft.question.text,
    kind: question?.kind ?? draft.question.kind,
    metric: metric.name,
    better: metric.better,
    line: question?.line == null ? '' : String(question.line),
    compare: question?.compare.join('\n') ?? '',
    answer: kept?.answer ?? draft.answer,
    verdict: kept?.verdict ?? draft.verdict,
    limits: kept?.limits ?? draft.limits,
    nextText: '',
    nextKind: 'usable',
    nextCompare: '',
  }
}

/** 今の答えの根拠 (前の答えを直すときは前の根拠, でなければ下書き. 画面に出す名前とパスを足す) */
export function evidenceOf(source: AnswerSource): (Evidence<string> & Partial<EvidenceDraft>)[] {
  const kept = keptAnswer(source)
  if (kept === null) return source.draft.evidence
  return kept.evidence.map((item) => {
    const same = source.draft.evidence.find(
      (draft) => draft.kind === item.kind && draft.id === item.id,
    )
    return { ...same, kind: item.kind, id: item.id, problem: item.problem.id, text: item.text }
  })
}

/** 線の無い問いで「使ってよい」が選ばれている間は, 選んでいないものとする */
export function verdictOf(form: AnswerForm): AnswerVerdict | null {
  if (form.kind !== 'usable') return null
  return form.verdict === 'good' && typeof numberOf(form.line) !== 'number' ? null : form.verdict
}

/** 推論の結果から言い切れないので, 今の問い方では確定できないか */
export const isStuck = (source: AnswerSource, form: AnswerForm): boolean =>
  source.undecided !== null &&
  form.kind !== 'describe' &&
  DATA_METHODS.includes(evaluationOf(source).method)

/** 問いの項目を送る形にする */
function askedBody(source: AnswerSource, form: AnswerForm) {
  const before = askedOf(source)
  const same = before?.kind === form.kind ? before : null
  return {
    text: form.text.trim(),
    kind: form.kind,
    // 欄を出していない項目は, 前に決めた値のまま送る
    line: form.kind === 'usable' ? (numberOf(form.line) ?? null) : (same?.line ?? null),
    margin: same?.margin ?? null,
    compare: form.kind === 'choose' ? linesOf(form.compare) : (same?.compare ?? []),
  }
}

/** 答えの項目を送る形にする */
const conclusionBody = (source: AnswerSource, form: AnswerForm) => ({
  answer: form.answer.trim(),
  verdict: verdictOf(form),
  evidence: evidenceOf(source).map(({ kind, id, problem, text }) => ({ kind, id, problem, text })),
  limits: form.limits.map((item) => item.trim()).filter((item) => item !== ''),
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
    sameValue([now.answer, now.verdict, now.limits], [answer, verdict, limits])
  )
}

/**
 * 足りない欄を探す
 *
 * @param source - 画面の元の値
 * @param form - 欄の値
 * @returns 欄ごとの, 何を書けばよいかの文 (足りていれば空)
 */
export function formErrors(source: AnswerSource, form: AnswerForm): FormErrors {
  const errors: FormErrors = {}
  const need = (key: keyof AnswerForm, filled: boolean, text: string) => {
    if (!filled) errors[key] = text
  }
  if (source.theme === null) need('goal', form.goal.trim() !== '', '目指すことを書いてください。')
  need('text', form.text.trim() !== '', '問いを書いてください。')
  if (form.kind === 'choose')
    need('compare', linesOf(form.compare).length > 0, '比べるものを 1 行に 1 つ書いてください。')
  if (form.kind === 'usable') {
    if (source.theme === null)
      need('metric', form.metric.trim() !== '', '測る項目の名前を書いてください。')
    need('line', numberOf(form.line) !== undefined, '線は数で書いてください。')
    need('verdict', verdictOf(form) !== null, '答えを 3 つから選んでください。')
  }
  need('answer', form.answer.trim() !== '', '答えを書いてください。')
  if (isUnchanged(source, form))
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
 * まだテーマが無ければ目指すことと評価を, あれば見ていたテーマのバージョンを入れる. 次の問いの線は,
 * 同じ項目で測るので, この問いで決めた線を引き継ぐ (次の答えを書くときに直せる)
 *
 * @param source - 画面の元の値
 * @param form - 欄の値
 * @returns `POST /api/studio/problems/{識別子}/answer` に送る内容
 */
export function answerBody(source: AnswerSource, form: AnswerForm) {
  const question = askedBody(source, form)
  const evaluation = {
    ...source.draft.evaluation,
    metric: { name: form.metric.trim(), better: form.better },
  }
  return {
    ...(source.theme === null
      ? { goal: form.goal.trim(), evaluation }
      : { revision: source.theme.revision }),
    question,
    conclusion: isUnchanged(source, form) ? null : conclusionBody(source, form),
    next_question:
      form.nextText.trim() === ''
        ? null
        : {
            text: form.nextText.trim(),
            kind: form.nextKind,
            line: form.nextKind === 'usable' ? question.line : null,
            compare: form.nextKind === 'choose' ? linesOf(form.nextCompare) : [],
          },
  }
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
    better: (value: unknown) => value === 'lower' || value === 'higher',
    line: text,
    compare: text,
    answer: text,
    verdict: (value: unknown) => ANSWER_VERDICTS.some((item) => item === value),
    limits: (value: unknown) => Array.isArray(value) && value.every(text),
    nextText: text,
    nextKind: kind,
    nextCompare: text,
  }
})()

/**
 * 書きかけ (使う人が触った欄だけ) を読む. 形の違う値は除く
 *
 * @param project - 問題の識別子
 * @returns 触った欄の値 (無ければ空)
 */
export function readDraft(project: string): Partial<AnswerForm> {
  try {
    const saved: unknown = JSON.parse(readStorage(draftKey(project)) ?? '{}')
    if (typeof saved !== 'object' || saved === null) return {}
    return Object.fromEntries(
      Object.entries(saved).filter(
        ([key, value]) => Object.hasOwn(SHAPES, key) && SHAPES[key as keyof AnswerForm](value),
      ),
    )
  } catch {
    return {}
  }
}

/**
 * 書きかけを残す (画面を移っても, 閉じても, 書いた文を失わないため)
 *
 * @param project - 問題の識別子
 * @param touched - 触った欄の値 (空なら消す)
 */
export function writeDraft(project: string, touched: Partial<AnswerForm>): void {
  writeStorage(
    draftKey(project),
    Object.keys(touched).length === 0 ? null : JSON.stringify(touched),
  )
}
