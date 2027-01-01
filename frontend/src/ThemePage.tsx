import { Pencil, Plus, RotateCcw, Trash2 } from 'lucide-react'
import { Fragment, useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'

import { beginOptions, begunNotes, chosenBegin, startBody, type BeginChoice } from './lib/begin'
import { plainClick } from './lib/click'
import { useHere } from './lib/here'
import { homeStepOf, useHomeList } from './lib/home'
import { stagePathUrl } from './lib/location'
import { loadScreenNames, nameOf, useScreenNames, type ScreenNames } from './lib/names'
import { isBorrowing } from './lib/overview'
import {
  makingText,
  readOpenDraft,
  savedNext,
  writeOpenDraft,
  type OpenAnswered,
  type OpenBody,
  type OpenSent,
} from './lib/openAnswer'
import {
  choiceBody,
  hasNoProblem,
  heldEvaluation,
  isSettled,
  mainQuestionOf,
  nextChoiceOf,
  sourceEvaluation,
  switchedText,
  takingText,
  unitOf,
  CLASS_METRIC,
  callStudio,
  classNameOf,
  dataNameOf,
  dataSourceOf,
  dayOf,
  evaluationChanges,
  evaluationNameOf,
  evaluationRowsNotes,
  isMeasuredAnswer,
  latestOf,
  lineText,
  linesOf,
  madeOf,
  metricText,
  numberOf,
  orderOf,
  pickName,
  questionNameOf,
  reviewTexts,
  runsPolicies,
  sameValue,
  tablesOf,
  takesRows,
  wordsOf,
  type Borrowed,
  type Carried,
  type Conclusion,
  type Evaluation,
  type EvaluationInput,
  type LayerStart,
  type MadeEvidence,
  type MeasureChoice,
  type Question,
  type Reply,
  type Theme,
} from './lib/themes'
import { nounOf } from './lib/units'
import { DeleteTheme } from './DeleteTheme'
import { NumbersTable } from './Numbers'
import { BeginField } from './BeginField'
import { LeftDraft, OpenAnswerForm, type Making } from './OpenAnswer'
import {
  AddAgain,
  Alert,
  AnswerBadge,
  Card,
  CompareField,
  Field,
  FieldError,
  KindField,
  LINK,
  Loading,
  NextMeasureField,
  PRIMARY,
  ReviewBox,
  SECONDARY,
  Select,
  TextArea,
  TextInput,
} from './ThemeParts'
import { HOME_PATH, answerUrl, overviewUrl, type StageKey } from './stages'

/** テーマの画面から開く先 */
export interface ThemeActions {
  /** 問題のページを開く */
  onOpenProblem: (project: string) => void
  /** 問題の答えと次の問いを決める画面を開く */
  onOpenAnswer: (project: string) => void
  /** 問題の段階の中を開く */
  onOpenStage: (stage: StageKey, project: string, path?: string) => void
  /** 次の問いの問題を作った */
  onMade: (project: string) => void
  /** ホームへ移る (無いテーマのときと, テーマを消したとき) */
  onLeave: () => void
}

/** テーマを直す API を呼び, 直せたら真を返す関数 (見ていたテーマのバージョンは, 呼ばれた側が足す) */
type Save = (method: 'POST' | 'PUT', path: string, body?: object) => Promise<boolean>

/** ほかの画面で先に直されていたときの文 */
const CHANGED =
  'ほかの画面で直されていたので、読み直しました。今の中身を確かめてから、もう一度操作してください。'

/** 答えを書いている間に, ほかの画面でこの問いの問題が作られていたときの文 */
const ATTACHED =
  'ほかの画面で、この問いの問題が作られました。答えは、その問題のページで確定してください。'

/** 消そうとしている間に, ほかの画面で問題が作られていたときの文 */
const KEPT = 'ほかの画面で、このテーマの問題が作られました。テーマは消していません。'

/** できなかったことを, テーマを消すボタンの所に出す印 */
const DELETING = 'deleting'

/** 開いている問題か (消えていないか. 分からないときは開けるものとする) */
const openable = (question: Question): string | null =>
  question.problem !== null && question.problem.missing !== true ? question.problem.id : null

/** 問いのカードの id (次の問いを足した後に, そのカードへ focus を移すため) */
const cardId = (question: string) => `question-${question}`

/** 名前と値を 1 行に並べる */
function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-[15px]">
      <dt className="w-24 shrink-0 text-[13px] leading-6 text-ink-3">{label}</dt>
      <dd className="min-w-0 flex-[1_1_240px] break-words text-ink">{children}</dd>
    </div>
  )
}

/** 直す欄の下のボタン */
function EditButtons({
  label = '直した内容を残す',
  busy,
  onCancel,
}: {
  /** 送るボタンの名前 */
  label?: string
  busy: boolean
  onCancel: () => void
}) {
  return (
    <div className="flex flex-wrap gap-2">
      <button type="submit" disabled={busy} className={SECONDARY}>
        {label}
      </button>
      <button
        type="button"
        onClick={onCancel}
        disabled={busy}
        className={`text-[15px] ${LINK} px-2`}
      >
        やめる
      </button>
    </div>
  )
}

/** 「直す」のボタン */
function EditButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      className={`inline-flex shrink-0 items-center gap-1 text-[15px] ${LINK}`}
    >
      <Pencil size={14} aria-hidden />
      直す
    </button>
  )
}

/** 直す欄の値 (触った欄だけを持ち, 触っていない欄は今の値に合わせる) と, 保存している間か */
function useEdit<Form extends object>(
  now: Form,
): [Form, <Key extends keyof Form>(key: Key, value: Form[Key]) => void] {
  const [touched, setTouched] = useState<Partial<Form>>({})
  const change = <Key extends keyof Form>(key: Key, value: Form[Key]) =>
    setTouched((prev) => ({ ...prev, [key]: value }))
  return [{ ...now, ...touched }, change]
}

/** 送る間はボタンを止め, 直せたら欄を閉じる */
function useSubmit(save: () => Promise<boolean>, onDone: () => void) {
  const [busy, setBusy] = useState(false)
  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    const saved = await save()
    setBusy(false)
    if (saved) onDone()
  }
  return [busy, submit] as const
}

/** テーマの目指すことと使う範囲を直す欄 */
function GoalForm({ theme, save, onDone }: { theme: Theme; save: Save; onDone: () => void }) {
  const [form, change] = useEdit({ goal: theme.goal, scope: theme.scope ?? '' })
  const [busy, submit] = useSubmit(() => save('PUT', '', form), onDone)
  return (
    <form
      onSubmit={submit}
      className="flex flex-col gap-4 rounded-xl border border-line bg-surface p-5"
    >
      <Field label="目指すこと">
        {(props) => (
          <TextArea
            {...props}
            rows={1}
            required
            value={form.goal}
            onChange={(event) => change('goal', event.target.value)}
          />
        )}
      </Field>
      <Field label="使う範囲" hint="答えを、どこで、誰が使うかです。書かなくても進められます。">
        {(props) => (
          <TextArea
            {...props}
            rows={1}
            value={form.scope}
            onChange={(event) => change('scope', event.target.value)}
          />
        )}
      </Field>
      <EditButtons busy={busy} onCancel={onDone} />
    </form>
  )
}

/** 直すと見直しが必要になる問いを知らせる文 */
function ReviewNotice({ questions, theme }: { questions: Question[]; theme: Theme }) {
  if (questions.length === 0) return null
  const names = questions.map((item) => questionNameOf(theme, item.id)).join('、')
  return (
    <p
      role="status"
      data-testid="review-notice"
      className="flex items-start gap-1.5 text-[15px] font-medium text-ink"
    >
      <RotateCcw size={16} className="mt-1 shrink-0" aria-hidden />
      {`直すと、${names}の答えは見直しが必要になります。`}
    </p>
  )
}

/** 問いの文と線を直す欄 */
function QuestionForm({
  theme,
  question,
  save,
  onDone,
}: {
  theme: Theme
  question: Question
  save: Save
  onDone: () => void
}) {
  const names = useScreenNames()
  // 問題をまだ付けていない問いでは, 引き継ぐ評価で線の意味を出す
  const evaluation = heldEvaluation(theme, question)
  const [form, change] = useEdit({
    text: question.text,
    line: question.line === null ? '' : String(question.line),
    compare: question.compare.join('\n'),
  })
  const line = numberOf(form.line)
  const compare = linesOf(form.compare)
  const [busy, submit] = useSubmit(
    async () =>
      line !== undefined &&
      (await save('PUT', `/questions/${question.id}`, {
        text: form.text,
        kind: question.kind,
        evaluation: question.evaluation,
        line,
        margin: question.margin,
        compare,
        problem: question.problem?.id ?? null,
        // 前提は受け取った番号のまま送る (今の番号に替えると, 前提の答えが変わったことに気付けなくなる)
        premises: question.premises,
      })),
    onDone,
  )
  // 文を直しただけなら, 答えの元は変わらない
  const changed =
    line !== undefined && (line !== question.line || !sameValue(compare, question.compare))
  return (
    <form
      onSubmit={submit}
      className={`flex flex-col gap-4 ${latestOf(question) === null ? '' : 'border-b border-line pb-4'}`}
    >
      <Field label="問い">
        {(props) => (
          <TextArea
            {...props}
            rows={1}
            required
            value={form.text}
            onChange={(event) => change('text', event.target.value)}
          />
        )}
      </Field>
      {question.kind === 'usable' && evaluation !== undefined && (
        <Field
          label="使ってよいと言える線"
          hint={`${evaluation.metric.positive ? `${metricText(evaluation.metric, names)} ` : `「${metricText(evaluation.metric, names)}」`}の値です。${evaluation.metric.better === 'higher' ? 'これ以上' : 'これ以下'}なら使ってよいとします。`}
          error={line === undefined ? '線は数で書いてください。' : undefined}
        >
          {(props) => (
            <TextInput
              {...props}
              inputMode="decimal"
              className="w-32"
              value={form.line}
              onChange={(event) => change('line', event.target.value)}
            />
          )}
        </Field>
      )}
      {question.kind === 'choose' && (
        <CompareField
          required
          value={form.compare}
          onChange={(value) => change('compare', value)}
        />
      )}
      <ReviewNotice
        theme={theme}
        questions={changed && latestOf(question) !== null ? [question] : []}
      />
      <EditButtons busy={busy} onCancel={onDone} />
    </form>
  )
}

/** 問いの答えを前提に, 次の問いを足す欄 (選び直さなければ, 測り方と線は, この問いのものを引き継ぐ) */
function NextForm({
  theme,
  question,
  answer,
  add,
  onDone,
}: {
  theme: Theme
  question: Question
  answer: Conclusion
  /** 問いを足し, 足せたら真を返す */
  add: (body: object) => Promise<boolean>
  onDone: () => void
}) {
  const [form, change] = useEdit({
    text: '',
    // 問題を作れなければ, 分かったことを書いて答えるしかない
    kind: question.start !== null ? question.kind : 'describe',
    compare: question.compare.join('\n'),
    measure: null as MeasureChoice,
  })
  // 足した問いの問題を, 後で作れるか
  const measure = nextChoiceOf(question.next_choices, form.measure)
  const makes = (measure ?? question).start !== null
  const same = measure === null
  const usable = form.kind === 'usable'
  const choose = form.kind === 'choose'
  const [busy, submit] = useSubmit(
    () =>
      add({
        text: form.text,
        kind: form.kind,
        evaluation: same ? question.evaluation : null,
        ...choiceBody(measure?.choice ?? null),
        line: usable && same ? question.line : null,
        margin: choose && same ? question.margin : null,
        compare: choose ? linesOf(form.compare) : [],
        premises: [{ question: question.id, conclusion: answer.version }],
      }),
    onDone,
  )
  return (
    <form onSubmit={submit} className="flex flex-col gap-4 border-t border-line pt-4">
      <Field
        label="次の問い"
        hint={
          !makes
            ? '前の問題が残っていないので、次の問いの問題は作れません。分かったことを書いて答えられます。'
            : usable && same && question.line !== null
              ? `線は、この問いと同じ ${question.line} にします。足した後に直せます。`
              : undefined
        }
      >
        {(props) => (
          <TextArea
            {...props}
            rows={1}
            required
            value={form.text}
            onChange={(event) => change('text', event.target.value)}
          />
        )}
      </Field>
      <KindField
        legend="次の問い方"
        value={form.kind}
        onChange={(value) => change('kind', value)}
      />
      {choose && (
        <CompareField
          required
          value={form.compare}
          onChange={(value) => change('compare', value)}
        />
      )}
      <NextMeasureField
        theme={theme}
        question={question}
        choices={question.next_choices}
        chosen={form.measure}
        left={
          usable && question.line !== null
            ? '線'
            : choose && question.margin !== null
              ? '気にしない差の範囲'
              : null
        }
        disabled={busy}
        onChange={(value) => change('measure', value)}
      />
      <EditButtons label="足す" busy={busy} onCancel={onDone} />
    </form>
  )
}

/** 根拠の並び */
function EvidenceList({
  items,
  onOpenStage,
}: {
  items: MadeEvidence[]
  onOpenStage: ThemeActions['onOpenStage']
}) {
  const names = useScreenNames()
  if (items.length === 0) return null
  return (
    <Row label="根拠">
      <ul className="flex flex-col gap-2">
        {items.map((item) => {
          const stage = item.kind === 'result' ? 'infer' : 'train'
          const path = item.kind === 'result' ? `/results/${item.id}` : `/jobs/${item.id}`
          const kind = nameOf(names?.evidence_kinds, item.kind)
          const missing = item.problem.missing === true
          const opens = !missing && item.kind !== 'measurement'
          return (
            <li key={`${item.kind}:${item.id}`}>
              {/* 中身を開けるものは初めの 3 行だけを出す. 開けないものは, 残した文が頼りなので全て出す */}
              <span className={opens ? 'line-clamp-3' : 'block'}>{item.text ?? kind}</span>
              {missing ? (
                <span className="text-[13px] text-ink-3">元の問題は消されています。</span>
              ) : item.kind === 'measurement' ? null : (
                <a
                  href={stagePathUrl(stage, path, item.problem.id)}
                  onClick={(event) =>
                    plainClick(event, () => onOpenStage(stage, item.problem.id, path))
                  }
                  className={`whitespace-nowrap ${LINK}`}
                >
                  {`${kind}を開く`}
                </a>
              )}
            </li>
          )
        })}
      </ul>
    </Row>
  )
}

/** 次の問いに引き継ぐモデルか方策の文 */
function carriedText(
  { pick, problem }: Carried,
  policy: boolean,
  names: ScreenNames | null,
): string {
  const { thing, made } = wordsOf(policy)
  const text = `次の問いに引き継ぐ${thing}: ${pickName(pick, policy, names)}`
  if (pick === 'new') return text
  if (problem.missing === true)
    return `${text}（${made}問題が消されたので、代わりに新しい${thing}を引き継ぎます）`
  return problem.name === null ? text : `${text}（問題「${problem.name}」で${made}${thing}）`
}

/** 前の問いで選んだモデルを, 作り直さずに測って答えたことの文 */
function borrowedText({ problem }: Borrowed): string {
  const maker =
    problem.missing === true
      ? '（作った問題は消されています）'
      : problem.name === null
        ? ''
        : `（問題「${problem.name}」で作ったモデル）`
  return `答えの元にしたモデル: 前の問いで選んだモデル${maker}`
}

/** 確定した答え (使ってよいかの印, 答え, 数の表, 引き継ぐモデル, 答えの元にしたモデル, 限界, 根拠, 確定した日) */
function ConclusionView({
  item,
  folded = false,
  onOpenStage,
}: {
  item: Conclusion
  /** 限界と根拠を畳むか (今の答えでは, 答えを先に読めるようにするため) */
  folded?: boolean
  onOpenStage: ThemeActions['onOpenStage']
}) {
  const names = useScreenNames()
  const evidence = madeOf(item.evidence)
  const details = (
    <dl className="flex flex-col gap-2">
      {item.limits.length > 0 && (
        <Row label="限界">
          <ul className="flex flex-col gap-1">
            {item.limits.map((limit, index) => (
              <li key={index}>{limit}</li>
            ))}
          </ul>
        </Row>
      )}
      <EvidenceList items={evidence} onOpenStage={onOpenStage} />
    </dl>
  )
  const empty = item.limits.length === 0 && evidence.length === 0
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {item.verdict !== null && <AnswerBadge verdict={item.verdict} />}
        <span className="text-[13px] text-ink-3">{`${dayOf(item.confirmed_at)} に確定`}</span>
      </div>
      <p className="text-base break-words whitespace-pre-line text-ink">{item.answer}</p>
      {/* 数は答えの一部なので, 限界と根拠と違って畳まない */}
      {tablesOf(item.evidence).map((numbers, index) => (
        <NumbersTable key={index} numbers={numbers} />
      ))}
      {item.carried !== null && (
        <p className="text-[15px] break-words text-ink-2">
          {carriedText(
            item.carried,
            item.basis.evaluation !== null && runsPolicies(item.basis.evaluation),
            names,
          )}
        </p>
      )}
      {item.borrowed !== null && (
        <p className="text-[15px] break-words text-ink-2">{borrowedText(item.borrowed)}</p>
      )}
      {!empty &&
        (folded ? (
          <details>
            <summary className="cursor-pointer text-[15px] text-ink-2">限界と根拠を見る</summary>
            <div className="mt-2">{details}</div>
          </details>
        ) : (
          details
        ))}
    </div>
  )
}

/** 問いの 1 つ */
function QuestionCard({
  theme,
  question,
  order,
  main,
  step,
  borrows,
  failure,
  save,
  add,
  onMake,
  onAnswer,
  ...actions
}: {
  theme: Theme
  question: Question
  order: number
  /** テーマの中で次にすることのある問いか (この問いのボタンだけを塗る) */
  main: boolean
  /** 問題の次にすること (分からなければ null) */
  step: string | null
  /** まだ答えていない問いで, 前の問いで選んだモデルで答えられるか */
  borrows: boolean
  /** この問いで押したことができなかった訳 (無ければ null) */
  failure: Failure | null
  save: Save
  /** 次の問いを足す */
  add: (body: object) => Promise<boolean>
  /** 問いの問題を作る (`layer` は, モデルを組む元にする層. 使わなければ null) */
  onMake: (question: string, layer: LayerStart | null) => Promise<unknown>
  /** 問題を付けずに答える (`making` があれば, 次の問いの問題も作る. `read` は名前の表を読めていたか) */
  onAnswer: (
    question: Question,
    body: OpenBody,
    making: Making | null,
    read: boolean,
    onSaved: () => void,
  ) => Promise<OpenSent>
} & Omit<ThemeActions, 'onMade' | 'onLeave'>) {
  const [editing, setEditing] = useState(false)
  const [adding, setAdding] = useState(false)
  const [busy, setBusy] = useState(false)
  // この問いの問題を, 何から始めるか
  const [beginning, setBeginning] = useState<BeginChoice>(null)
  const latest = latestOf(question)
  const project = openable(question)
  // 問題を付けずに答えられる問いか. 問題が消えた問いは, 問題を作り直すか, 次の問いを足して進む
  const free = question.problem === null
  // 答える欄を, 何のために開いているか (閉じていれば null). 書きかけがあれば, 続きから書けるように開いておく
  const [answering, setAnswering] = useState<{ asking: boolean; focuses: boolean } | null>(() =>
    free && Object.keys(readOpenDraft(theme, question)).length > 0
      ? { asking: latest !== null, focuses: false }
      : null,
  )
  const opened = free && answering !== null
  // 欄を閉じると押したボタンが消えるので, 足した次の問いか, この欄を開くボタンへ focus を移す
  const card = useRef<HTMLLIElement>(null)
  const closed = useRef<{ next: string | null } | null>(null)
  useLayoutEffect(() => {
    if (opened || closed.current === null) return
    const { next } = closed.current
    closed.current = null
    const target =
      next === null
        ? card.current?.querySelector<HTMLElement>('[data-opens-answer]')
        : document.getElementById(cardId(next))
    ;(target ?? card.current)?.focus()
  }, [opened])
  const evaluation = heldEvaluation(theme, question)
  const names = useScreenNames()
  const reviews = reviewTexts(theme, question, names)
  const switched = switchedText(theme, question)
  const run = (work: () => Promise<unknown>) => async () => {
    setBusy(true)
    await work()
    setBusy(false)
  }
  const answerLink = (label: string, look: string) =>
    project !== null && (
      <a
        href={answerUrl(project)}
        onClick={(event) => plainClick(event, () => actions.onOpenAnswer(project))}
        className={look}
      >
        {label}
      </a>
    )
  const look = main ? PRIMARY : SECONDARY
  /** 問題を付けずに答える欄を開くボタン */
  const freeButton = (label: string, className: string, asking = false) =>
    free &&
    !opened && (
      <button
        type="button"
        data-opens-answer
        onClick={() => setAnswering({ asking, focuses: true })}
        className={className}
      >
        {label}
      </button>
    )
  // 「どうなっているか」は分かったことを書けば答えられるので, 問題を作るより先に勧める
  const writes = free && (question.kind === 'describe' || question.start === null)
  // 引き継ぐ元が全て消えていると作れない. 問題の消えた問いでは, ほかに進む方法が無いので, 押した後に理由を出す
  const options = beginOptions(theme, question, question.layers)
  const begin = chosenBegin(options, beginning)
  const making = makingText(theme, question, 'この問い', begin?.layer, question.layers)
  const makes = project === null && latest === null && !opened && !(free && making === null)
  return (
    <li
      ref={card}
      id={cardId(question.id)}
      tabIndex={-1}
      data-testid="theme-question"
      className="flex min-w-0 flex-col gap-3 rounded-xl border border-line bg-surface px-5 py-4 max-sm:px-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <p className="text-[13px] text-ink-3">
          {`${orderOf(order)}の問い`}
          <span aria-hidden> ・ </span>
          <span className="sr-only">、</span>
          {nameOf(names?.question_kinds, question.kind)}
        </p>
        {!editing && (
          <EditButton label={`${orderOf(order)}の問いを直す`} onClick={() => setEditing(true)} />
        )}
      </div>
      {editing ? (
        <QuestionForm
          theme={theme}
          question={question}
          save={save}
          onDone={() => setEditing(false)}
        />
      ) : (
        <div>
          <h3 className="text-[19px] leading-snug font-bold break-words text-ink">
            {question.text}
          </h3>
          {question.line !== null && (
            <p className="mt-1 text-[15px] text-ink-2">
              {`線: ${evaluation === undefined ? question.line : lineText(evaluation.metric, question.line, names)}`}
            </p>
          )}
          {question.compare.length > 0 && (
            <p className="mt-1 text-[15px] text-ink-2">{`比べるもの: ${question.compare.join('、')}`}</p>
          )}
        </div>
      )}
      {switched !== null && (
        <p data-testid="question-switched" className="text-[15px] text-ink-2">
          {switched}
        </p>
      )}
      {question.passed?.left != null && (
        <p data-testid="question-left" className="text-[15px] text-ink-2">
          {question.passed.left}
        </p>
      )}
      {begunNotes(theme, question).map((text) => (
        <p key={text} data-testid="question-begun" className="text-[15px] text-ink-2">
          {text}
        </p>
      ))}
      {latest !== null && <ConclusionView item={latest} folded onOpenStage={actions.onOpenStage} />}
      {/* 測り直さずに「このままでよい」としたことは, 答えを読む人にも分かるようにする */}
      {question.kept?.unmeasured != null && (
        <p className="text-[13px] text-ink-2">
          {`${dayOf(question.kept.kept_at)} に「このままでよい」としました。${question.kept.unmeasured}`}
        </p>
      )}
      {reviews.length > 0 && (
        <ReviewBox answered={latest !== null} texts={reviews}>
          {/* 線か評価が変わった後では, 前の答えが今も正しいかを確かめられないので, 選べないようにする */}
          {question.unkeepable !== null ? (
            // 測る条件に改行があっても, 読めるとおりに書けば前の条件に戻せるように, 改行のまま出す
            <p className="whitespace-pre-wrap text-ink">{question.unkeepable}</p>
          ) : (
            <>
              {question.problem?.missing === true &&
                latest !== null &&
                isMeasuredAnswer(latest) && (
                  <p className="text-ink-2">
                    この問いの問題は消されているので、測り直せません。「このままでよい」を押すと、測り直していないことも残します。
                  </p>
                )}
              <div className="flex flex-wrap gap-2">
                {latest !== null && (answerLink('見直す', look) || freeButton('見直す', look))}
                <button
                  type="button"
                  disabled={busy}
                  onClick={run(() => save('POST', `/questions/${question.id}/kept`, {}))}
                  className={SECONDARY}
                >
                  {busy ? '確かめています。' : 'このままでよい'}
                </button>
              </div>
            </>
          )}
        </ReviewBox>
      )}
      {failure !== null && (
        <Alert tone="bad" title={failure.text}>
          {failure.detail !== null && <p>{failure.detail}</p>}
        </Alert>
      )}
      {latest === null && (
        <p className="text-[15px] text-ink">
          <span className="font-bold">
            {writes || borrows ? 'まだ答えていません。' : '調べている途中です。'}
          </span>
          {borrows && ' 前の問いで選んだモデルを、作り直さずに測って答えられます。'}
          {project !== null && step !== null && !borrows && (
            <>
              {' '}
              <span className="text-[13px] font-bold text-next-label">次にすること</span> {step}
            </>
          )}
          {question.problem?.missing === true && ' この問いの問題は消されています。'}
          {writes
            ? ' 分かったことを書くと、この問いに答えられます。モデルを作らなくてもかまいません。'
            : free && ' この問いの問題は、まだありません。'}
        </p>
      )}
      {/* 「どうなっているか」は問題を作らずに答えることが多いので, 選ばせずに, 作るとどうなるかだけを下に出す */}
      {makes && !writes && (
        <BeginField options={options} chosen={begin} disabled={busy} onChange={setBeginning} />
      )}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        {project !== null && latest !== null && (
          <a
            href={overviewUrl(project)}
            onClick={(event) => plainClick(event, () => actions.onOpenProblem(project))}
            className={`text-[15px] ${LINK}`}
          >
            {question.problem?.name ? `問題「${question.problem.name}」を開く` : '問題を開く'}
          </a>
        )}
        {/* 推論をやり直したときなど, 見直しの知らせが出ていなくても答え直せるようにする */}
        {!main &&
          isSettled(question) &&
          (answerLink('答えを見直す', `text-[15px] ${LINK}`) ||
            freeButton('答えを見直す', `text-[15px] ${LINK}`))}
        {borrows && answerLink('答えを決める', look)}
        {project !== null && latest === null && (
          <a
            href={overviewUrl(project)}
            onClick={(event) => plainClick(event, () => actions.onOpenProblem(project))}
            className={borrows ? `text-[15px] ${LINK}` : look}
          >
            {borrows ? 'モデルを作り直す' : '続きを進める'}
          </a>
        )}
        {latest === null && writes && freeButton('答えを書く', look)}
        {makes && (
          <button
            type="button"
            disabled={busy}
            onClick={run(() => onMake(question.id, startBody(begin)))}
            className={writes ? SECONDARY : look}
          >
            {busy ? '問題を作っています。' : 'この問いの問題を作る'}
          </button>
        )}
        {latest === null && !writes && freeButton('問題を作らずに答える', `text-[15px] ${LINK}`)}
        {main &&
          isSettled(question) &&
          (answerLink('次の問いへ進む', PRIMARY) || freeButton('次の問いへ進む', PRIMARY, true))}
        {main && isSettled(question) && freeButton('答えを見直す', `text-[15px] ${LINK}`)}
        {/* 問題が消えると答えの画面を開けないので, 次の問いはここで足す */}
        {question.problem?.missing === true && latest !== null && !adding && (
          <button type="button" onClick={() => setAdding(true)} className={look}>
            <Plus size={16} aria-hidden />
            次の問いを足す
          </button>
        )}
      </div>
      {makes && making !== null && (
        <p className="text-[13px] text-ink-2">
          {`${writes ? 'モデルを作って調べるときは、' : ''}${making}`}
        </p>
      )}
      {free && latest === null && making === null && (
        <p className="text-[13px] text-ink-2">
          前の問題が残っていないので、この問いの問題は作れません。
        </p>
      )}
      {question.problem?.missing === true && latest === null && making === null && (
        <p className="text-[13px] text-ink-2">
          前の問題が残っていないので、この問いの問題は作り直せません。答えを確定した前の問いがあれば、そこから次の問いを足して進めてください。
        </p>
      )}
      {!free && <LeftDraft theme={theme} question={question} />}
      {adding && latest !== null && (
        <NextForm
          theme={theme}
          question={question}
          answer={latest}
          add={add}
          onDone={() => setAdding(false)}
        />
      )}
      {opened && (
        <OpenAnswerForm
          theme={theme}
          question={question}
          asking={answering.asking}
          focuses={answering.focuses}
          main={main}
          onSend={(body, next, read, onSaved) => onAnswer(question, body, next, read, onSaved)}
          onClose={(next) => {
            closed.current = { next }
            setAnswering(null)
          }}
        />
      )}
      {busy && latest === null && takesRows(theme, question) && (
        <p role="status" className="text-[13px] text-ink-2">
          {takingText(unitOf(theme, sourceEvaluation(theme, question)?.id ?? null))}
        </p>
      )}
      {question.conclusions.length > 1 && (
        <details>
          <summary className="cursor-pointer text-[15px] text-ink-2">
            {`前に確定した答えを見る (${question.conclusions.length - 1})`}
          </summary>
          <ol className="mt-2 flex flex-col gap-4 border-l-2 border-line pl-4">
            {question.conclusions.slice(0, -1).map((item) => (
              <li key={item.version}>
                <ConclusionView item={item} onOpenStage={actions.onOpenStage} />
              </li>
            ))}
          </ol>
        </details>
      )}
    </li>
  )
}

/** 評価を直す欄の値 (数は書いたままの文で持つ) */
interface EvaluationForm {
  name: string
  metric: string
  /** 測るクラスの名前 (決めていなければ空) */
  positive: string
  better: string
  method: string
  conditions: string
  source: string
  guards: { name: string; better: string; line: string }[]
}

/** 評価を直す欄 */
function EvaluationEdit({
  theme,
  evaluation,
  save,
  onDone,
}: {
  theme: Theme
  evaluation: Evaluation
  save: Save
  onDone: () => void
}) {
  const names = useScreenNames()
  const { positive: chosen } = evaluation.metric
  const before = chosen === undefined ? '' : classNameOf(chosen)
  const [form, change] = useEdit<EvaluationForm>({
    name: evaluation.name,
    metric: evaluation.metric.name,
    positive: before,
    better: evaluation.metric.better,
    method: evaluation.method,
    conditions: evaluation.conditions ?? '',
    source: evaluation.data?.source ?? '',
    guards: evaluation.guards.map((item) => ({ ...item, line: String(item.line) })),
  })
  const betters = Object.entries(names?.betters ?? { higher: 'higher', lower: 'lower' })
  const methods = Object.entries(
    names?.measure_methods ?? { [evaluation.method]: evaluation.method },
  )
  const toBetter = (value: string) => (value === 'higher' ? 'higher' : 'lower')
  // 空の欄は, 送るときにブラウザが知らせる
  const badGuard = form.guards.some((item) => numberOf(item.line) === undefined)
  // データの読み方の設定は, この画面では出さない. 場所を替えたら, 今の読み方は当てはまらないので送らない.
  // 取り分ける前の場所に戻したときも, 同じ場所のデータを別の読み方で入れ直していることがあるので送らず,
  // 次に取り分けるときに前の問題の読み方で読む. 場所を空にしたらデータを外す. 方策を動かす環境は,
  // 場所を替えても同じ回数だけ動かして比べるので, 動かし方を残す
  const source = form.source.trim()
  // クラスは, 1 つのクラスだけを見る項目でだけ決める. 名前を直していなければ, 領域の値も残す
  const written = form.positive.trim()
  const classed = form.metric.trim() === CLASS_METRIC
  const positive = written === before ? chosen : { value: written, name: written }
  const sent: EvaluationInput = {
    name: form.name.trim(),
    metric: {
      name: form.metric.trim(),
      better: toBetter(form.better),
      ...(classed && written !== '' && positive !== undefined ? { positive } : {}),
    },
    guards: form.guards.map((item) => ({
      name: item.name.trim(),
      better: toBetter(item.better),
      line: numberOf(item.line) ?? 0,
    })),
    method: form.method,
    conditions: form.conditions.trim() === '' ? null : form.conditions.trim(),
    data:
      source === ''
        ? null
        : evaluation.data?.source.trim() === source
          ? evaluation.data
          : {
              source,
              loader: null,
              options: form.method === 'environment' ? (evaluation.data?.options ?? null) : null,
            },
  }
  const [busy, submit] = useSubmit(
    async () => !badGuard && (await save('PUT', `/evaluations/${evaluation.id}`, sent)),
    onDone,
  )
  const unit = unitOf(theme, evaluation.id)
  const affected =
    evaluationChanges(evaluation, sent, names).length > 0
      ? theme.questions.filter(
          (item) => item.evaluation === evaluation.id && latestOf(item) !== null,
        )
      : []
  const changeGuard = (index: number, value: Partial<EvaluationForm['guards'][number]>) =>
    change(
      'guards',
      form.guards.map((item, at) => (at === index ? { ...item, ...value } : item)),
    )
  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <Field label="評価の名前">
        {(props) => (
          <TextInput
            {...props}
            required
            value={form.name}
            onChange={(event) => change('name', event.target.value)}
          />
        )}
      </Field>
      <div className="flex flex-wrap gap-4">
        <Field label="測る項目">
          {(props) => (
            <TextInput
              {...props}
              required
              value={form.metric}
              onChange={(event) => change('metric', event.target.value)}
            />
          )}
        </Field>
        {classed && (
          <Field label="測るクラス" hint="領域に付けた名前です。付けていなければ、領域の値です。">
            {(props) => (
              <TextInput
                {...props}
                value={form.positive}
                onChange={(event) => change('positive', event.target.value)}
              />
            )}
          </Field>
        )}
        <Field label="良い向き">
          {(props) => (
            <Select
              {...props}
              value={form.better}
              options={betters}
              onChange={(value) => change('better', value)}
            />
          )}
        </Field>
        <Field label="測り方">
          {(props) => (
            <Select
              {...props}
              value={form.method}
              options={methods}
              onChange={(value) => change('method', value)}
            />
          )}
        </Field>
      </div>
      <Field
        label="データの場所"
        hint={
          evaluation.set_aside === null
            ? undefined
            : `評価に使う${nounOf(unit)}だけを取り分けた${unit === '行' ? '表' : 'フォルダ'}です。替えなければ、同じ${nounOf(unit)}で測り続けます。取り分ける前のデータは ${evaluation.set_aside.original.source} です。`
        }
      >
        {(props) => (
          <TextArea
            {...props}
            rows={1}
            value={form.source}
            onChange={(event) => change('source', event.target.value)}
          />
        )}
      </Field>
      <Field label="測る条件" hint="何回測ったか、誰が見たかなどです。書かなくても進められます。">
        {(props) => (
          <TextArea
            {...props}
            rows={1}
            value={form.conditions}
            onChange={(event) => change('conditions', event.target.value)}
          />
        )}
      </Field>
      <fieldset className="flex min-w-0 flex-col items-start gap-2">
        <legend className="mb-1 text-[15px] font-bold text-ink">しきい値</legend>
        <p className="text-[13px] text-ink-2">
          測る項目のほかに、越えてはいけない線があれば書いてください。
        </p>
        {form.guards.map((item, index) => (
          <div key={index} className="flex max-w-full flex-wrap items-center gap-2 text-[15px]">
            <TextInput
              aria-label={`しきい値 ${index + 1} の項目`}
              required
              value={item.name}
              onChange={(event) => changeGuard(index, { name: event.target.value })}
              className="w-44"
            />
            <span>が</span>
            <TextInput
              aria-label={`しきい値 ${index + 1} の値`}
              required
              inputMode="decimal"
              value={item.line}
              onChange={(event) => changeGuard(index, { line: event.target.value })}
              className="w-24"
            />
            <Select
              aria-label={`しきい値 ${index + 1} の向き`}
              value={item.better}
              options={[
                ['higher', '以上'],
                ['lower', '以下'],
              ]}
              onChange={(value) => changeGuard(index, { better: value })}
            />
            <button
              type="button"
              aria-label={`しきい値 ${index + 1} を消す`}
              title="消す"
              onClick={() =>
                change(
                  'guards',
                  form.guards.filter((_, at) => at !== index),
                )
              }
              className={`p-2 text-ink-2 hover:text-ink ${LINK}`}
            >
              <Trash2 size={17} aria-hidden />
            </button>
          </div>
        ))}
        {badGuard && <FieldError>しきい値の値は数で書いてください。</FieldError>}
        <button
          type="button"
          onClick={() =>
            change('guards', [...form.guards, { name: '', better: 'lower', line: '' }])
          }
          className={SECONDARY}
        >
          <Plus size={16} aria-hidden />
          しきい値を足す
        </button>
      </fieldset>
      <ReviewNotice theme={theme} questions={affected} />
      <EditButtons busy={busy} onCancel={onDone} />
    </form>
  )
}

/** 評価の 1 つ */
function EvaluationView({
  theme,
  evaluation,
  save,
  onOpenAnswer,
}: {
  theme: Theme
  evaluation: Evaluation
  save: Save
} & Pick<ThemeActions, 'onOpenAnswer'>) {
  const names = useScreenNames()
  const [editing, setEditing] = useState(false)
  const used = theme.questions.filter((item) => item.evaluation === evaluation.id)
  const rows = evaluationRowsNotes(theme, evaluation)
  const source = dataSourceOf(evaluation)
  // 件を足した評価は, 足す前の評価と同じ名前で並ぶ
  const name = evaluationNameOf(theme, evaluation.id)
  if (editing)
    return (
      <li className="border-t border-line pt-4 first:border-t-0 first:pt-0">
        <EvaluationEdit
          theme={theme}
          evaluation={evaluation}
          save={save}
          onDone={() => setEditing(false)}
        />
      </li>
    )
  return (
    <li
      data-testid="theme-evaluation"
      className="flex min-w-0 flex-col gap-2 border-t border-line pt-4 first:border-t-0 first:pt-0"
    >
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <h3 className="min-w-0 text-[17px] font-bold break-words text-ink">{name}</h3>
        <EditButton label={`${name}を直す`} onClick={() => setEditing(true)} />
      </div>
      <dl className="flex flex-col gap-1.5">
        <Row label="測る項目">
          {`${metricText(evaluation.metric, names)} (${nameOf(names?.betters, evaluation.metric.better)})`}
        </Row>
        <Row label="測り方">{nameOf(names?.measure_methods, evaluation.method)}</Row>
        {source !== null && (
          <Row label={runsPolicies(evaluation) ? '環境' : 'データ'}>
            {/* 場所は長いので名前だけを出し, マウスを乗せると分かるようにする. 直す欄では場所を出す */}
            <span title={source}>{dataNameOf(theme, source)}</span>
          </Row>
        )}
        {rows.length > 0 && (
          <Row label={`評価に使う${nounOf(unitOf(theme, evaluation.id))}`}>
            {rows.map(({ text, again }) => (
              <Fragment key={text}>
                <p>{text}</p>
                {again !== null && <AddAgain again={again} onOpenAnswer={onOpenAnswer} />}
              </Fragment>
            ))}
          </Row>
        )}
        {evaluation.conditions !== null && (
          <Row label="測る条件">
            <span className="whitespace-pre-wrap">{evaluation.conditions}</span>
          </Row>
        )}
        {evaluation.guards.length > 0 && (
          <Row label="しきい値">
            {evaluation.guards
              .map(
                (item) =>
                  `${nameOf(names?.metrics, item.name)} が ${item.line} ${item.better === 'higher' ? '以上' : '以下'}`,
              )
              .join('、')}
          </Row>
        )}
        <Row label="使っている問い">
          {used.length === 0
            ? 'ありません'
            : used.map((item) => questionNameOf(theme, item.id)).join('、')}
        </Row>
      </dl>
    </li>
  )
}

/** テーマを読む (名前の表も一緒に読み, 名前でない値が一瞬出ないようにする) */
async function readTheme(id: string, signal?: AbortSignal): Promise<Reply<Theme>> {
  const [reply] = await Promise.all([
    callStudio<Theme>('GET', `/themes/${encodeURIComponent(id)}`, undefined, signal),
    loadScreenNames(),
  ])
  return reply
}

/**
 * テーマの画面. 上から, 目指すことと使う範囲, 順に並べた問いと答え, 答えを測る評価を出す
 *
 * @param id - テーマの識別子
 */
export function ThemePage({ id, onLeave, ...actions }: { id: string } & ThemeActions) {
  const [reply, setReply] = useState<Reply<Theme> | null>(null)
  const reload = async () => {
    const found = await readTheme(id)
    setReply(found)
    return found.ok ? found.body : null
  }
  useEffect(() => {
    const controller = new AbortController()
    // 読み終えてから値を替える (描く途中では替えない)
    void readTheme(id, controller.signal).then((found) => {
      if (!controller.signal.aborted) setReply(found)
    })
    return () => controller.abort()
  }, [id])
  return (
    <div className="h-full overflow-auto bg-bg">
      <main className="mx-auto flex max-w-[860px] flex-col gap-6 px-6 py-6 max-sm:px-4">
        {reply === null && <Loading>テーマを読み込んでいます。</Loading>}
        {reply?.ok === false && (
          <Alert title={reply.message}>
            {reply.status === 404 ? (
              <a href={HOME_PATH} onClick={(event) => plainClick(event, onLeave)} className={LINK}>
                問題の一覧を開く
              </a>
            ) : (
              <button type="button" onClick={() => void reload()} className={SECONDARY}>
                再読み込み
              </button>
            )}
          </Alert>
        )}
        {reply?.ok && reply.body.broken && (
          <Alert title="このテーマのファイルを読めません。">
            <p>{reply.body.reason}</p>
            <p className="break-all text-ink-2">{reply.body.file}</p>
          </Alert>
        )}
        {reply?.ok && !reply.body.broken && (
          <Ready
            theme={reply.body}
            onTheme={(theme) => setReply({ ok: true, body: theme })}
            onReload={reload}
            onLeave={onLeave}
            {...actions}
          />
        )}
      </main>
    </div>
  )
}

/** できなかったこと (`at` は押した問いの識別子か, テーマを消すボタンの印. ほかの所で押したなら null) */
interface Failure {
  text: string
  /** 続けて出す文 (無ければ null) */
  detail: string | null
  at: string | null
}

/** 読めたテーマの画面の中身 */
function Ready({
  theme,
  onTheme,
  onReload,
  onMade,
  onLeave,
  ...actions
}: {
  theme: Theme
  onTheme: (theme: Theme) => void
  /** 読み直して, 今のテーマを返す (読めなければ null) */
  onReload: () => Promise<Theme | null>
} & ThemeActions) {
  const [editing, setEditing] = useState(false)
  // できなかったこと. 問いのカードで押したなら, 目に入るようにそのカードの中に出す (at は問いの id)
  const [failure, setFailure] = useState<Failure | null>(null)
  const here = useHere()
  // 問題ごとの次にすること (読めなければ出さない)
  const [problems] = useHomeList(theme.id)
  const viewOf = (project: string | null) =>
    problems.status === 'ready' ? problems.items.find((item) => item.id === project) : undefined
  const stepOf = (project: string | null) => {
    const view = viewOf(project)
    return view === undefined || view.broken ? null : homeStepOf(view).text
  }
  // まだ答えていない問いに, 前の問いで選んだモデルで答えられるか (問題を読めていなければ, テーマの値で決める)
  const borrowsAt = (question: Question): boolean => {
    const view = viewOf(openable(question))
    const kept = view === undefined ? question.borrows : isBorrowing(view)
    return kept && openable(question) !== null && latestOf(question) === null
  }
  /**
   * API を呼び, 残せたテーマを出す
   *
   * @param at - 押した問いの識別子
   * @param seen - 送ったときに見ていたテーマ (画面に出す前に続けて送るときに渡す)
   * @param headline - 断られたときに, 理由の前に出す文
   */
  const send = async (
    method: 'POST' | 'PUT',
    path: string,
    body: object,
    at: string | null,
    seen: Theme = theme,
    headline: string | null = null,
  ): Promise<Theme | null> => {
    setFailure(null)
    const reply = await callStudio<Theme>(method, `/themes/${theme.id}${path}`, body)
    if (reply.ok) {
      onTheme(reply.body)
      return reply.body
    }
    // 見ていた後に直されていたときは, 今の中身を見せてからやり直してもらう. 問題を作れなかったときも,
    // 評価に使う行を取り分けた記録は残っているので, 続けて作り直せるように今の中身に合わせる
    const now = [409, 502].includes(reply.status ?? 0) ? await onReload() : null
    if (now === null && seen !== theme) onTheme(seen)
    const changed = reply.status === 409 && now !== null && now.revision !== seen.revision
    const text = changed ? CHANGED : reply.message
    setFailure({ text: headline ?? text, detail: headline === null ? null : text, at })
    return null
  }
  // 今あるものを直すときは, 見ていたテーマのバージョンも送る
  const call = (
    method: 'POST' | 'PUT',
    path: string,
    body: object = {},
    at: string | null = null,
  ) => send(method, path, { ...body, revision: theme.revision }, at)
  const saveAt =
    (at: string | null): Save =>
    async (method, path, body) =>
      (await call(method, path, body, at)) !== null
  const save = saveAt(null)
  const addAt = (at: string) => async (body: object) =>
    (await send('POST', '/questions', body, at)) !== null
  /** 問いの問題を作って開く (`seen` は見ていたテーマ. 答えの続きに作るときは, 答えを残せたことも伝える) */
  const make = async (id: string, layer: LayerStart | null, seen: Theme = theme) => {
    const problemOf = (found: Theme | null) => found?.questions.find((item) => item.id === id)
    // 同じ文の次の問いへもう進んでいれば, その問題を開く
    const before = problemOf(seen)
    const left = before === undefined ? null : openable(before)
    if (left !== null) {
      onMade(left)
      return
    }
    const headline =
      seen === theme ? null : '答えと次の問いは残しました。問題は、まだ作れていません。'
    const path = `/questions/${id}/problem`
    const body = { revision: seen.revision, ...(layer === null ? {} : { layer }) }
    const made = await send('POST', path, body, id, seen, headline)
    const problem = problemOf(made)?.problem
    // 作っている間にほかの画面へ移っていれば, 引き戻さない
    if (problem && here.current) onMade(problem.id)
  }
  /** 問題を付けずに答える. 答えを残せたら, 次の問いの問題を作れなくても残せたとする (次の問いのカードに理由を出す) */
  const answer = async (
    question: Question,
    body: OpenBody,
    making: Making | null,
    read: boolean,
    onSaved: () => void,
  ): Promise<OpenSent> => {
    setFailure(null)
    const path = `/themes/${theme.id}/questions/${question.id}/answer`
    const reply = await callStudio<OpenAnswered>('POST', path, {
      ...body,
      revision: theme.revision,
    })
    let saved: { now: Theme; next: string | null }
    if (reply.ok) saved = { now: reply.body.theme, next: reply.body.next_question }
    else {
      const conflict = reply.status === 409
      const failed: OpenSent = { status: 'failed', message: reply.message, conflict }
      const now = conflict ? await onReload() : null
      if (now === null || now.broken) return failed
      // 前に送った返事が届いていなかっただけなら, 続きの, 次の問いへ進むことだけを行う
      const next = savedNext(question, body, read, now)
      if (next === undefined) {
        if (now.revision === theme.revision) return failed
        // 問題が付くと答える欄は消えるので, 欄の代わりにカードで伝える
        if (now.questions.find((item) => item.id === question.id)?.problem)
          setFailure({ text: ATTACHED, detail: null, at: question.id })
        return { status: 'changed', now }
      }
      saved = { now, next }
    }
    onSaved()
    const { now, next } = saved
    if (making !== null && next !== null) await make(next, making.layer, now)
    else onTheme(now)
    return { status: 'saved', next }
  }
  /** テーマを消してホームへ移る (消せなければ理由を返す) */
  const remove = async (): Promise<string | null> => {
    setFailure(null)
    const { id, revision, questions } = theme
    const path = `/themes/${id}?revision=${encodeURIComponent(revision)}`
    const reply = await callStudio<unknown>('DELETE', path)
    // 前に送った返事が届いていなかっただけなら, もう消えている
    if (reply.ok || reply.status === 404) {
      for (const item of questions) writeOpenDraft(theme, item, {})
      onLeave()
      return null
    }
    const now = reply.status === 409 ? await onReload() : null
    if (now === null || now.revision === revision) return reply.message
    // 問題が付くと消すボタンは無くなるので, 代わりにその場所で伝える
    if (!hasNoProblem(now)) setFailure({ text: KEPT, detail: null, at: DELETING })
    return CHANGED
  }
  // 次にすることは, 1 つの問いにだけ出す
  const main = mainQuestionOf(theme)
  return (
    <>
      {editing ? (
        <GoalForm theme={theme} save={save} onDone={() => setEditing(false)} />
      ) : (
        <header>
          <div className="flex items-center justify-between gap-4">
            <p className="text-[13px] text-ink-3">テーマ</p>
            <EditButton label="目指すことを直す" onClick={() => setEditing(true)} />
          </div>
          <h1 className="text-[28px] leading-tight font-bold break-words max-sm:text-[24px]">
            {theme.goal}
          </h1>
          {theme.scope !== null && (
            <p className="mt-1 text-[15px] whitespace-pre-line text-ink-2">{`使う範囲: ${theme.scope}`}</p>
          )}
        </header>
      )}
      {failure !== null && failure.at === null && <Alert tone="bad" title={failure.text} />}
      <section aria-label="問いと答え" className="flex flex-col gap-3">
        <h2 className="text-[20px] font-bold text-ink">問いと答え</h2>
        {theme.questions.length === 0 ? (
          <p className="text-[15px] text-ink-2">まだ問いがありません。</p>
        ) : (
          <ol className="flex flex-col gap-4">
            {theme.questions.map((item, index) => (
              <QuestionCard
                key={item.id}
                theme={theme}
                question={item}
                order={index + 1}
                main={item.id === main?.id}
                step={stepOf(openable(item))}
                borrows={borrowsAt(item)}
                failure={failure?.at === item.id ? failure : null}
                save={saveAt(item.id)}
                add={addAt(item.id)}
                onMake={make}
                onAnswer={answer}
                {...actions}
              />
            ))}
          </ol>
        )}
      </section>
      {theme.evaluations.length > 0 && (
        <Card
          title="答えの測り方"
          lead={
            theme.evaluations.length > 1
              ? '同じ測り方の問いどうしで、値を比べられます。違う測り方の値は比べられません。'
              : 'どの問いも同じ測り方で比べると、答えを順に積み重ねられます。'
          }
        >
          <ul className="flex flex-col gap-4">
            {theme.evaluations.map((item) => (
              <EvaluationView
                key={item.id}
                theme={theme}
                evaluation={item}
                save={save}
                onOpenAnswer={actions.onOpenAnswer}
              />
            ))}
          </ul>
        </Card>
      )}
      {failure?.at === DELETING && <Alert tone="bad" title={failure.text} />}
      {hasNoProblem(theme) && <DeleteTheme theme={theme} onRemove={remove} />}
    </>
  )
}
