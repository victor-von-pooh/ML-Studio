import { CircleCheck, CircleX, LoaderCircle, RotateCcw, TriangleAlert } from 'lucide-react'
import { useId, useLayoutEffect, useRef, useState } from 'react'
import type { InputHTMLAttributes, ReactNode, Ref, TextareaHTMLAttributes } from 'react'

import { plainClick } from './lib/click'
import { nameOf, useScreenNames } from './lib/names'
import {
  NEW_MEASURE,
  NEXT_WAYS,
  QUESTION_KINDS,
  evaluationNameOf,
  measureText,
  nextChoiceOf,
  sameMeasureText,
  type Again,
  type AnswerVerdict,
  type MeasureChoice,
  type NextChoice,
  type NextWay,
  type Question,
  type QuestionKind,
  type Theme,
} from './lib/themes'
import { answerUrl } from './stages'

// 答えと次の問いを決める画面と, テーマの画面で使う部品

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

/** 塗りのボタン (1 つの画面に 1 つ) */
export const PRIMARY = `inline-flex items-center justify-center gap-2 rounded-md border border-primary-border bg-primary-bg px-4 py-2 text-[15px] font-bold text-primary-text hover:brightness-110 disabled:cursor-progress disabled:opacity-70 ${FOCUS}`

/** 枠のボタン */
export const SECONDARY = `inline-flex items-center justify-center gap-2 rounded-md border border-line bg-surface px-3 py-1.5 text-[15px] text-ink hover:bg-surface-2 disabled:cursor-progress disabled:opacity-70 ${FOCUS}`

/** 文の中のリンクと, 文字だけのボタン */
export const LINK = `rounded text-accent-text underline-offset-2 hover:underline ${FOCUS}`

/** 書く欄の枠 */
const INPUT = `rounded-md border border-line bg-surface px-3 py-2 text-[15px] text-ink placeholder:text-ink-3 aria-invalid:border-critical ${FOCUS}`

/** 「使ってよいか」の答えごとの印と色 (色はこの答えにだけ付ける) */
const VERDICT_LOOKS = {
  good: {
    icon: CircleCheck,
    className: 'border-label-done-border bg-label-done-bg text-label-done-text',
  },
  unclear: {
    icon: TriangleAlert,
    className: 'border-label-warn-border bg-label-warn-bg text-label-warn-text',
  },
  bad: {
    icon: CircleX,
    className: 'border-label-fail-border bg-label-fail-bg text-label-fail-text',
  },
} as const

/** 「使ってよいか」の答えの印 */
export function AnswerBadge({ verdict }: { verdict: AnswerVerdict }) {
  const names = useScreenNames()
  const { icon: Icon, className } = VERDICT_LOOKS[verdict]
  return (
    <span
      data-verdict={verdict}
      className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2.5 py-0.5 text-[13px] font-semibold whitespace-nowrap ${className}`}
    >
      <Icon size={14} className="shrink-0" aria-hidden />
      {nameOf(names?.answer_verdicts, verdict)}
    </span>
  )
}

/** いくつかから 1 つを選ぶ欄の 1 つ (選ぶと枠を濃くする. 「使ってよいか」の答えなら, その色にする) */
export function Choice({
  name,
  label,
  checked,
  disabled = false,
  verdict,
  describedBy,
  onChoose,
}: {
  /** 同じ欄の選択肢をまとめる名前 */
  name: string
  label: string
  checked: boolean
  disabled?: boolean
  verdict?: AnswerVerdict
  describedBy?: string
  onChoose: () => void
}) {
  const look = verdict === undefined ? null : VERDICT_LOOKS[verdict]
  const Icon = look?.icon
  const chosen = look?.className ?? 'border-accent bg-accent-soft text-ink'
  return (
    <label
      className={`inline-flex items-center gap-2 rounded-md border px-3 py-1.5 text-[15px] has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-accent ${checked ? `${chosen} font-bold` : 'border-line bg-surface text-ink'} ${disabled ? 'cursor-not-allowed text-ink-3' : 'cursor-pointer hover:brightness-95 dark:hover:brightness-110'}`}
    >
      <input
        type="radio"
        name={name}
        checked={checked}
        disabled={disabled}
        aria-describedby={describedBy}
        onChange={onChoose}
        className="size-4 shrink-0 accent-accent focus-visible:outline-none"
      />
      {Icon && <Icon size={15} className="shrink-0" aria-hidden />}
      {label}
    </label>
  )
}

/** 問い方を選ぶ欄 */
export function KindField({
  legend,
  value,
  kinds = QUESTION_KINDS,
  onChange,
}: {
  legend: string
  value: QuestionKind
  /** 選べる問い方 */
  kinds?: readonly QuestionKind[]
  onChange: (kind: QuestionKind) => void
}) {
  const names = useScreenNames()
  const name = useId()
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1.5 text-[15px] font-bold text-ink">{legend}</legend>
      <div className="flex flex-wrap gap-2">
        {kinds.map((kind) => (
          <Choice
            key={kind}
            name={name}
            label={nameOf(names?.question_kinds, kind)}
            checked={value === kind}
            onChoose={() => onChange(kind)}
          />
        ))}
      </div>
    </fieldset>
  )
}

/** 次の問いへの進み方の名前 */
const WAY_LABELS: Readonly<Record<NextWay, string>> = {
  borrow: '選んだモデルをそのまま使う',
  problem: '問題を作って進む',
  question: '問いだけを足す',
}

/** 次の問いへの進み方を選ぶ欄 */
export function NextWayField({
  value,
  making,
  borrowing = null,
  onChange,
}: {
  value: NextWay
  /** 問題を作って進むと, どんな問題ができるか */
  making: string
  /** この問いで選んだモデルをそのまま使うと, どうなるか (使えなければ null で, 選べるようにしない) */
  borrowing?: string | null
  onChange: (way: NextWay) => void
}) {
  const id = useId()
  return (
    <fieldset className="flex flex-col gap-1.5" aria-describedby={`${id}-hint`}>
      <legend className="mb-1.5 text-[15px] font-bold text-ink">次の問いの進め方</legend>
      <div className="flex flex-wrap gap-2">
        {NEXT_WAYS.filter((way) => way !== 'borrow' || borrowing !== null).map((way) => (
          <Choice
            key={way}
            name={id}
            label={WAY_LABELS[way]}
            checked={value === way}
            onChoose={() => onChange(way)}
          />
        ))}
      </div>
      <p id={`${id}-hint`} className="text-[13px] text-ink-2">
        {value === 'borrow'
          ? borrowing
          : value === 'problem'
            ? making
            : '問いだけを足します。モデルを作らずに、分かったことを書いて答えられます。答える前なら、後から問題を作ることもできます。'}
      </p>
    </fieldset>
  )
}

/**
 * 次の問いで何を測るかを選ぶ欄. 替えることは少ないので, 替えるまでは 1 行だけを出す
 *
 * @param theme - テーマ (まだ無ければ null)
 * @param question - 次の問いの前提にする問い (まだテーマに無ければ null)
 * @param choices - この問いと同じもののほかに選べるもの (無ければ欄を出さない)
 * @param chosen - 使う人が選んだもの (もう選べないものが, 書きかけに残っていることがある)
 * @param left - 測るものを替えると次の問いに引き継がないもの (「線」など. 無ければ null)
 * @param disabled - 送っている間か (選び直しても送られないので, 選べないようにする)
 */
export function NextMeasureField({
  theme,
  question,
  choices,
  chosen,
  left,
  disabled,
  onChange,
}: {
  theme: Theme | null
  question: Question | null
  choices: NextChoice[]
  chosen: MeasureChoice
  left: string | null
  disabled: boolean
  onChange: (value: MeasureChoice) => void
}) {
  const id = useId()
  const root = useRef<HTMLFieldSetElement>(null)
  const [opened, setOpened] = useState(false)
  const pressed = useRef(false)
  // 押したボタンは欄に替わるので, 選んでいるものへ focus を移す
  useLayoutEffect(() => {
    if (opened && pressed.current)
      root.current?.querySelector<HTMLElement>('input:checked')?.focus()
  }, [opened])
  if (choices.length === 0) return null
  const value = nextChoiceOf(choices, chosen)?.choice ?? null
  const reset = chosen !== null && value === null && (
    <p role="status" className="text-[15px] text-ink">
      選んでいた測り方はもう使えないので、この問いと同じに戻しました。
    </p>
  )
  if (!opened && value === null)
    return (
      <>
        {reset}
        <p className="flex flex-wrap gap-x-2 text-[15px] text-ink-2">
          {sameMeasureText(question)}
          <button
            type="button"
            disabled={disabled}
            onClick={() => {
              pressed.current = true
              setOpened(true)
            }}
            className={LINK}
          >
            測り方を替える
          </button>
        </p>
      </>
    )
  const nameOfChoice = (choice: string) =>
    choice === NEW_MEASURE || theme === null
      ? '別のものを測る'
      : `${evaluationNameOf(theme, choice)}に戻す`
  const options: [MeasureChoice, string][] = [
    [null, 'この問いと同じ'],
    ...choices.map(({ choice }): [string, string] => [choice, nameOfChoice(choice)]),
  ]
  return (
    <fieldset
      ref={root}
      disabled={disabled}
      className="flex flex-col gap-1.5"
      aria-describedby={`${id}-hint`}
    >
      <legend className="mb-1.5 text-[15px] font-bold text-ink">次の問いの測り方</legend>
      {reset}
      <div className="flex flex-wrap gap-2">
        {options.map(([choice, label]) => (
          <Choice
            key={choice}
            name={id}
            label={label}
            checked={value === choice}
            onChoose={() => {
              // 書きかけから開いた欄で選び直しても, 欄を閉じない
              setOpened(true)
              onChange(choice)
            }}
          />
        ))}
      </div>
      <p id={`${id}-hint`} className="text-[13px] text-ink-2">
        {measureText(theme, question, value)}
        {left !== null && value !== null && `この問いの${left}は引き継ぎません。`}
      </p>
    </fieldset>
  )
}

/** 引き継ぐ元の問題が全て消えていて, 次の問いの問題を作れないことの文 */
export function UnmakableNote() {
  return (
    <p className="text-[13px] text-ink-2">
      前の問題が残っていないので、次の問いの問題は作れません。問いだけを足します。
    </p>
  )
}

/** 書く欄の名前と, 書くことの説明と, 足りないときの文 */
export function Field({
  label,
  titled = false,
  hint,
  error,
  children,
}: {
  label: string
  /** 囲みの見出しが欄の名前を兼ねるか (同じ名前を 2 度見せないよう, 欄の名前は読み上げだけにする) */
  titled?: boolean
  hint?: ReactNode
  error?: string
  /** 書く欄 (欄の名前と説明につなぐ値を受け取る) */
  children: (props: {
    id: string
    'aria-describedby': string | undefined
    'aria-invalid': boolean | undefined
  }) => ReactNode
}) {
  const id = useId()
  const described = [hint ? `${id}-hint` : null, error ? `${id}-error` : null].filter(
    (item) => item !== null,
  )
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={id} className={titled ? 'sr-only' : 'text-[15px] font-bold text-ink'}>
        {label}
      </label>
      {hint && (
        <p id={`${id}-hint`} className="text-[13px] text-ink-2">
          {hint}
        </p>
      )}
      {children({
        id,
        'aria-describedby': described.length > 0 ? described.join(' ') : undefined,
        'aria-invalid': error ? true : undefined,
      })}
      {error && <FieldError id={`${id}-error`}>{error}</FieldError>}
    </div>
  )
}

/** 欄が足りないことの文 */
export function FieldError({ id, children }: { id?: string; children: ReactNode }) {
  return (
    <p id={id} data-testid="field-error" className="text-[13px] font-medium text-critical-text">
      {children}
    </p>
  )
}

/** 1 行の欄 */
export function TextInput({ className = '', ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return <input type="text" {...props} className={`${INPUT} min-w-0 ${className}`} />
}

/** 何行か書ける欄 (書いた分だけ伸びる. 伸ばせないブラウザでは, 手で広げるつまみを出す) */
export function TextArea({
  className = '',
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      {...props}
      className={`field-sizing-content w-full resize-y leading-relaxed supports-[field-sizing:content]:resize-none ${INPUT} ${className}`}
    />
  )
}

/** 選ぶ欄 */
export function Select({
  value,
  options,
  onChange,
  ...props
}: {
  id?: string
  'aria-label'?: string
  'aria-describedby'?: string
  value: string
  /** 値と名前の組の並び */
  options: readonly (readonly [string, string])[]
  onChange: (value: string) => void
}) {
  return (
    <select
      {...props}
      value={value}
      onChange={(event) => onChange(event.target.value)}
      className={`${INPUT} min-w-0`}
    >
      {options.map(([key, label]) => (
        <option key={key} value={key}>
          {label}
        </option>
      ))}
    </select>
  )
}

/** 見出しの付いた囲み */
export function Card({
  title,
  lead,
  focusRef,
  children,
}: {
  title: string
  /** 見出しの下に添える説明 */
  lead?: ReactNode
  /** 押したボタンが消えたときに, この囲みへ focus を移すためのもの */
  focusRef?: Ref<HTMLElement>
  children: ReactNode
}) {
  const id = useId()
  return (
    <section
      ref={focusRef}
      tabIndex={focusRef === undefined ? undefined : -1}
      aria-labelledby={id}
      className="flex min-w-0 flex-col gap-4 rounded-xl border border-line bg-surface px-5 py-4 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent max-sm:px-4"
    >
      <div>
        <h2 id={id} className="text-[20px] font-bold text-ink">
          {title}
        </h2>
        {lead && <p className="mt-1 text-[15px] text-ink-2">{lead}</p>}
      </div>
      {children}
    </section>
  )
}

/**
 * 比べるものの欄 (1 行に 1 つ)
 *
 * @param value - 書いた文
 * @param error - 直してほしいこと
 * @param required - 空のまま送ろうとしたら, ブラウザに止めてもらうか
 */
export function CompareField({
  value,
  error,
  required = false,
  onChange,
}: {
  value: string
  error?: string | undefined
  required?: boolean
  onChange: (value: string) => void
}) {
  return (
    <Field label="比べるもの" hint="1 行に 1 つ書いてください。" error={error}>
      {(props) => (
        <TextArea
          {...props}
          rows={2}
          required={required}
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
      )}
    </Field>
  )
}

/**
 * 答えの元にしたものが変わったことを知らせる囲み (色は「使ってよいか」の印だけに使うので, 記号と文で出す)
 *
 * @param answered - 答えをもう確定しているか (まだなら, 前提だけを確かめてもらう)
 * @param texts - 変わった所の文
 * @param children - 選べる操作
 */
export function ReviewBox({
  answered,
  texts,
  children,
}: {
  answered: boolean
  texts: string[]
  children?: ReactNode
}) {
  return (
    <div
      data-testid="theme-review"
      className="flex min-w-0 flex-col items-start gap-2 rounded-lg border border-line bg-bg px-4 py-3 text-[15px]"
    >
      <p className="flex items-center gap-1.5 font-bold text-ink">
        <RotateCcw size={16} className="shrink-0" aria-hidden />
        {answered ? '見直しが必要です' : '前提を確かめてください'}
      </p>
      <ul className="text-ink-2">
        {texts.map((text) => (
          <li key={text}>{text}</li>
        ))}
      </ul>
      {children}
    </div>
  )
}

/** 読めないことか, 思ったとおりに進まなかったことを知らせる囲み (`tone` は, 直すことが必要なら `bad`) */
export function Alert({
  tone = 'note',
  title,
  children,
}: {
  tone?: 'note' | 'bad'
  title: string
  children?: ReactNode
}) {
  return (
    <div
      role="alert"
      className={`flex min-w-0 flex-col items-start gap-2 rounded-lg border px-4 py-3 text-[15px] text-ink ${tone === 'bad' ? 'border-critical bg-critical/5' : 'border-next-border bg-next-bg'}`}
    >
      <p className="font-bold break-words">{title}</p>
      {children}
    </div>
  )
}

/** 読み込んでいる間の表示 */
export function Loading({ children }: { children: ReactNode }) {
  return (
    <div role="status" className="flex items-center gap-2 py-12 text-sm text-ink-2">
      <LoaderCircle size={16} className="animate-spin motion-reduce:animate-none" aria-hidden />
      {children}
    </div>
  )
}

/**
 * 前のモデルと同じ行で比べられるようにするために, 次にすることと, 次の問いを足し直す入口
 *
 * @param again - 次にすること
 * @param onOpenAnswer - 問題の答えと次の問いを決める画面を開く
 */
export function AddAgain({
  again: { text, name, project },
  onOpenAnswer,
}: {
  again: Again
  onOpenAnswer: (project: string) => void
}) {
  return (
    <div className="mt-1.5">
      <p>
        <span className="text-[13px] font-bold text-next-label">次にすること</span> {text}
      </p>
      <p>
        <a
          href={answerUrl(project)}
          onClick={(event) => plainClick(event, () => onOpenAnswer(project))}
          className={LINK}
        >
          {`${name}から、次の問いを足す`}
        </a>
      </p>
    </div>
  )
}
