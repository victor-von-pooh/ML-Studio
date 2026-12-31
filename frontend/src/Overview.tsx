import {
  ChevronRight,
  CircleCheck,
  CircleMinus,
  CircleX,
  LoaderCircle,
  TriangleAlert,
} from 'lucide-react'
import { useEffect, useId } from 'react'
import type { ReactNode } from 'react'

import { Emil } from './Emil'
import { HeldRowsNote, HeldRowsStep } from './HeldRows'
import { SIGN_IN_NEEDED } from './lib/auth'
import { plainClick } from './lib/click'
import { unsaid, useHeldRows, type Held } from './lib/heldRows'
import { NO_STEP } from './lib/home'
import { nameOf, useScreenNames } from './lib/names'
import { stagePathUrl } from './lib/location'
import {
  PART_STAGES,
  formatTime,
  isDimmedDone,
  isFailedResult,
  isInferWaiting,
  isLeading,
  isPartDone,
  isPartUnstarted,
  latestExperimentOf,
  overviewStepOf,
  begunText,
  partButtonName,
  partHeadline,
  partListOf,
  partNameOf,
  partTitleOf,
  stepButtonName,
  stepPartOf,
  unreadable,
  useOverview,
  waitingSummary,
  type AnswerTarget,
  type BegunLayer,
  type Experiment,
  type ExperimentGroup,
  type InferResult,
  type Overview,
  type OverviewStep,
  type PartProgress,
  type ThemeLink,
  type Verdict,
} from './lib/overview'
import {
  AFTER_STALE_LABEL,
  AFTER_STALE_NOTE,
  STATE_LABELS,
  isWaiting,
  labelOf,
  type StageProgress,
} from './lib/progress'
import {
  orderOf,
  passedText,
  UNCARRIED_MODEL,
  UNCARRIED_SETTINGS,
  type PassedRows,
} from './lib/themes'
import { StageDot } from './StageDot'
import { HOME_PATH, stageUrl, themeUrl, type StageKey } from './stages'

/** 段と段階を開く関数 (`part` が null なら段を替えない) */
export type OverviewOpen = (stage: StageKey, path: string | null, part: string | null) => void

/** 判定ごとの印と色 (共通の部品の VerdictBadge と同じ色. 語は名前の表から引く) */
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
  // 判定できない (灰). 黄と混ぜない (差が小さいのか数が足りないのかを読み分けるため)
  unknown: {
    icon: CircleMinus,
    className: 'border-label-todo-border bg-label-todo-bg text-label-todo-text',
  },
} as const

const LINK =
  'rounded text-accent-text underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

/** 段階の画面を開くリンク (段に分けた問題では行き先の段を URL に入れて開く) */
function OpenLink({
  stage,
  path,
  part,
  project,
  onOpen,
  className = LINK,
  label,
  children,
}: {
  stage: StageKey
  path: string | null
  part: string | null
  project: string
  onOpen: OverviewOpen
  className?: string
  label?: string
  children: ReactNode
}) {
  return (
    <a
      href={stagePathUrl(stage, path, project, part)}
      aria-label={label}
      onClick={(event) => plainClick(event, () => onOpen(stage, path, part))}
      className={className}
    >
      {children}
    </a>
  )
}

/**
 * 良し悪しのバッジ. 「この結果: 失敗」「学習の評価: 注意」の短い形にし, 頭に印を付ける (共通の部品の
 * VerdictBadge と同じ形. 色だけで違いを表さないため). 語は名前の表 (ML-Provide と ML-Quest が持つ)
 * から引いたものを受け取る
 */
function VerdictBadge({
  text,
  level,
}: {
  /** バッジの語 (「この結果: 良い」「学習の評価: 注意」など) */
  text: string
  level: keyof typeof VERDICT_LOOKS
}) {
  const look = VERDICT_LOOKS[level]
  const Icon = look.icon
  return (
    <span
      data-verdict={level}
      className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2.5 py-0.5 text-[13px] font-semibold whitespace-nowrap ${look.className}`}
    >
      <Icon size={14} className="shrink-0" aria-hidden />
      {text}
    </span>
  )
}

/**
 * 学習の評価のバッジ (「学習の評価: 注意」など). 語は名前の表の level_badges (ML-Quest が持つ) から引き,
 * 表を読むまでと読めないときは判定の値のまま出す
 */
function TrainingBadge({ level }: { level: NonNullable<Verdict['level']> }) {
  const names = useScreenNames()
  return <VerdictBadge text={`学習の評価: ${nameOf(names?.level_badges, level)}`} level={level} />
}

/**
 * 実験の学習の評価. バッジは短い形にし, 判定の見出しはバッジの外に小さな文字で添える. 判定が無いか灰なら
 * バッジを出さず, 見出しだけを薄く出す. 見出しはバックエンドが返したものを出し, 画面に写しを持たない
 * (段階が見出しを返さないときは, バックエンドが見出しを持つ ML-Quest の表から付ける)
 */
function ExperimentVerdict({ verdict }: { verdict: Verdict }) {
  if (verdict.level === null)
    return verdict.reason ? <span className="text-[13px] text-ink-3">{verdict.reason}</span> : null
  return (
    <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
      <TrainingBadge level={verdict.level} />
      {verdict.reason !== null && (
        <span data-verdict-reason className="text-[13px] text-ink-2">
          {verdict.reason}
        </span>
      )}
    </span>
  )
}

/** 見出しの付いた欄 */
function Section({ title, children }: { title: string; children: ReactNode }) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="text-[20px] font-bold text-ink">
        {title}
      </h2>
      {children}
    </section>
  )
}

/** 読めなかった欄 (再読み込みのボタン付き) */
function Unreadable({ what, onReload }: { what: string; onReload: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-critical/30 bg-critical/5 px-4 py-3 text-sm text-ink">
      <TriangleAlert size={16} className="shrink-0 text-critical-text" aria-hidden />
      <p>{unreadable(what)}</p>
      <button
        type="button"
        onClick={onReload}
        className="rounded-lg border border-line bg-surface px-3 py-1 text-sm hover:bg-surface-2"
      >
        再読み込み
      </button>
    </div>
  )
}

/** 塗りのボタン (1 つの画面に 1 つ) */
const PRIMARY =
  'shrink-0 rounded-md border border-primary-border bg-primary-bg px-4 py-2 text-[15px] font-bold text-primary-text hover:brightness-110 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

/** 答えを確定するか, 次の問いへ進むボタン */
function AnswerLink({ answer, className }: { answer: AnswerTarget; className: string }) {
  return (
    <a
      href={answer.href}
      onClick={(event) => plainClick(event, answer.open)}
      data-testid="answer-step"
      className={className}
    >
      {answer.step.label}
    </a>
  )
}

/** 付いているテーマの何番目の問いか (押すとテーマの画面を開く) */
function ThemeLine({ theme, onOpen }: { theme: ThemeLink; onOpen: (id: string) => void }) {
  return (
    <p data-testid="overview-theme" className="mt-1 text-[15px] text-ink-2">
      テーマ
      <a
        href={themeUrl(theme.id)}
        onClick={(event) => plainClick(event, () => onOpen(theme.id))}
        className={`break-words ${LINK}`}
      >
        {`「${theme.goal}」`}
      </a>
      {`の ${orderOf(theme.order)}の問い`}
    </p>
  )
}

/**
 * 次にすること (問題に 1 つ. 段に分けた問題の段の段階なら, 太字の上に段の名前を小さく出し,
 * ボタンの読み上げの名前にも段の名前を入れる)
 */
function NextStepBox({
  step,
  answer,
  parts,
  project,
  onOpen,
}: {
  step: OverviewStep | null
  /** 答えと次の問いについてすること (まだ答えを確定する所まで進んでいなければ null) */
  answer: AnswerTarget | null
  /** 問題の段の並び (段の名前を段のカードの題と同じ形で出すため) */
  parts: string[]
  project: string
  onOpen: OverviewOpen
}) {
  const id = useId()
  // 推論の段階は段を持たないので, 段の名前を出さない
  const part = stepPartOf(step)
  const action =
    step?.stage == null
      ? ''
      : step.opens
        ? step.label
        : `${labelOf(step.stage)}の段階で、${step.label}`
  // 答えを確定した問題では, 結論を見ることの代わりに, その先へ進むことを出す. 前の問いで選んだモデルで答えられる
  // 問題では, 段階を進めることの代わりに, 答えることを出す
  const after = answer !== null && isLeading(answer.step) ? answer : null
  return (
    <section
      aria-labelledby={id}
      data-testid="overview-next"
      className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-xl border border-next-border bg-next-bg px-5 py-4 text-ink"
    >
      <h2 id={id} className="shrink-0 text-[13px] font-bold text-next-label">
        次にすること
      </h2>
      <div className="min-w-0 flex-[1_1_320px] text-base">
        {step === null ? (
          <p className="flex items-center gap-3">
            <Emil pose="tilt" className="h-10" />
            <span>{NO_STEP}</span>
          </p>
        ) : after !== null ? (
          <>
            <p className="font-bold break-words">{after.step.title}</p>
            <p className="font-medium">{after.step.detail}</p>
          </>
        ) : (
          <>
            {part !== null && (
              <p data-testid="overview-next-part" className="text-[13px] text-ink-2">
                {partNameOf(parts, part)}
              </p>
            )}
            {/* 何をするか (題) と, なぜするか (本文) を別の行に分ける (次にすることのバーと同じ) */}
            {step.stage !== null && <p className="font-bold">{action}</p>}
            <p className="font-medium">{step.detail}</p>
          </>
        )}
      </div>
      {after === null && step?.stage != null ? (
        <OpenLink
          stage={step.stage}
          path={step.path}
          part={step.part}
          project={project}
          onOpen={onOpen}
          label={stepButtonName(step, parts)}
          className={PRIMARY}
        >
          {step.label}
        </OpenLink>
      ) : (
        answer !== null && <AnswerLink answer={answer} className={PRIMARY} />
      )}
    </section>
  )
}

/** 段階の 1 行 (状態の点, 段階の名前, 短い文, 開くリンク) */
function StageRow({
  stage,
  item,
  waiting,
  afterStale = false,
  parted = false,
  note = null,
  part,
  partName,
  project,
  onOpen,
}: {
  stage: StageKey
  item: StageProgress | null
  /** 前の段階が済んでいないための前提の不足か (段階の並びと同じく「未着手」と出す) */
  waiting: boolean
  /** 古い段階より後ろの済みの段階か (段階の並びと同じく薄く出し, 古いかもしれないと添える) */
  afterStale?: boolean
  /** 段に分けた問題の行か (推論の未着手の文を段に合わせる) */
  parted?: boolean
  /** 短い文の下に添える文 (無ければ null) */
  note?: string | null
  part: string | null
  /** 読み上げのリンクの名前に付ける段の呼び名 (partNameOf. 段の行でなければ null) */
  partName: string | null
  project: string
  onOpen: OverviewOpen
}) {
  const state = item === null ? null : waiting ? 'none' : item.state
  // 古いとき, 途中のとき, 前提が不足のときは, 段階の次にすることの文をリンクにする
  const next =
    item !== null && (state === 'stale' || state === 'partial' || state === 'blocked')
      ? item.next
      : null
  const name = labelOf(stage)
  return (
    <li
      data-testid={`overview-row-${stage}`}
      data-state={state ?? undefined}
      data-after-stale={afterStale ? 'true' : undefined}
      className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-t border-line py-2.5 first:border-t-0"
    >
      <span
        className={`flex w-64 shrink-0 items-center gap-2 font-medium whitespace-nowrap ${afterStale ? 'text-ink-3' : ''}`}
      >
        <span className="flex w-4 justify-center self-center">
          {state !== null && (
            <StageDot stage={stage} state={state} testId="overview-dot" dim={afterStale} />
          )}
        </span>
        {name}
        {state !== null && (
          <span className="text-[13px] font-normal text-ink-3">
            {STATE_LABELS[state]}
            {/* 見た目は薄くするだけにし, 古いかもしれないことは読み上げで伝える */}
            {afterStale && <span className="sr-only">{`、${AFTER_STALE_LABEL}`}</span>}
          </span>
        )}
      </span>
      <span
        className={`min-w-0 flex-[1_1_240px] text-[15px] ${afterStale ? 'text-ink-3' : 'text-ink-2'}`}
      >
        {item === null
          ? unreadable('進み')
          : waiting
            ? waitingSummary(stage, item, parted)
            : item.summary || '-'}
        {note !== null && (
          <span data-testid={`overview-note-${stage}`} className="block">
            {note}
          </span>
        )}
      </span>
      <OpenLink
        stage={stage}
        path={next?.path ?? null}
        part={part}
        project={project}
        onOpen={onOpen}
        label={
          next
            ? partName === null
              ? undefined
              : partButtonName(partName, stage, { label: next.label, opens: false })
            : `${partName === null ? '' : `${partName}の`}${name}を開く`
        }
        className={`shrink-0 text-[15px] ${LINK}`}
      >
        {next?.label ?? '開く'}
      </OpenLink>
    </li>
  )
}

/** 段のカード (頭に今の様子の 1 文. 全て済んだ段は 1 行に畳む) */
function PartCard({
  index,
  part,
  progress,
  project,
  onOpen,
}: {
  index: number
  part: string
  progress: PartProgress
  project: string
  onOpen: OverviewOpen
}) {
  const id = useId()
  const map = { ...progress, infer: null }
  const rows = (
    <ul className="flex flex-col">
      {PART_STAGES.map((stage) => (
        <StageRow
          key={stage}
          stage={stage}
          item={progress[stage]}
          waiting={isWaiting(map, stage)}
          afterStale={isDimmedDone(map, stage, null)}
          part={part}
          partName={partTitleOf(index, part)}
          project={project}
          onOpen={onOpen}
        />
      ))}
    </ul>
  )
  const done = isPartDone(progress)
  // 4 つとも未着手の段は, 頭の文と最初にすること (その段の問題の設定を開く) だけを出し, 行は畳む
  // (足りない物の文が 4 行並ぶと, どこから手を付けるかが埋もれるため)
  const unstarted = !done && isPartUnstarted(progress)
  return (
    <section
      aria-labelledby={id}
      data-testid="overview-part"
      className="rounded-xl border border-line bg-surface px-5 py-4"
    >
      <h3 id={id} className="text-[17px] font-bold text-ink">
        {partTitleOf(index, part)}
      </h3>
      {done ? (
        <details className="mt-1">
          <summary className="cursor-pointer text-[15px] font-medium text-good-text">
            {/* 不要の段階があると「全て済み」が合わないので, 不要な段階を含むと書く */}
            {PART_STAGES.some((stage) => progress[stage]?.state === 'skip')
              ? '学習まで済みました (不要な段階を含む)'
              : `学習まで済みました (${PART_STAGES.length} つの段階が全て済み)`}
          </summary>
          {rows}
        </details>
      ) : unstarted ? (
        <>
          <p
            data-testid="overview-part-headline"
            className="mt-1 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-base font-medium"
          >
            まだ始めていません。
            <OpenLink
              stage="problem"
              path={progress.problem?.next?.path ?? null}
              part={part}
              project={project}
              onOpen={onOpen}
              label={`${partTitleOf(index, part)}の問題の設定を開く`}
              className={`text-[15px] font-normal ${LINK}`}
            >
              問題の設定を開く
            </OpenLink>
          </p>
          <details className="mt-1">
            <summary className="cursor-pointer text-[15px] text-ink-2">4 つの段階を見る</summary>
            {rows}
          </details>
        </>
      ) : (
        <>
          <p data-testid="overview-part-headline" className="mt-1 mb-2 text-base font-medium">
            {partHeadline(progress) ?? unreadable('段階の進み')}
          </p>
          {rows}
        </>
      )}
    </section>
  )
}

/** 段階の鍵 (段階の並びの順) */
const STAGE_KEYS = ['problem', 'data', 'model', 'train', 'infer'] as const

/** 古い段階より後ろに済みの段階があるときに, 進み具合の下に添える文 (段階の並びの下の文と同じ) */
function AfterStaleNote() {
  return (
    <p data-testid="overview-after-stale-note" className="text-[13px] text-ink-2">
      {AFTER_STALE_NOTE}
    </p>
  )
}

/** 段ごとの進み具合 (段が 1 つの問題は 5 つの段階を 1 列に並べる) */
function ProgressSection({
  view,
  passed,
  uncarried,
  uncarriedSettings,
  begun,
  project,
  onReload,
  onOpen,
}: {
  view: Overview
  /** 評価に使う行を除いて渡した行の数 (知らせることが無ければ null) */
  passed: PassedRows | null
  /** 前の問題で選んだモデルの定義を引き継げなかったか */
  uncarried: boolean
  /** 段階が答えず, そのモデルの学習の設定を渡せなかったか */
  uncarriedSettings: boolean
  /** 前の答えで選んだ層から始めた問題なら, その層 */
  begun: BegunLayer | null
  project: string
  onReload: () => void
  onOpen: OverviewOpen
}) {
  const progress = view.progress
  const parted = view.parts.length > 1
  if (progress === null)
    return (
      <Section title={parted ? '段ごとの進み具合' : '進み具合'}>
        <Unreadable what="段階の進み" onReload={onReload} />
      </Section>
    )
  if (!parted) {
    const noteOf = (stage: StageKey) => {
      // データは問題の設定で入れるので, 入れられなかった理由もそこに出す
      if (stage === 'problem') return begun?.left ?? null
      if (stage === 'data') return passed === null ? null : passedText(passed) || null
      if (stage === 'model' && begun !== null) return begunText(begun)
      if (stage === 'model' && uncarried) return UNCARRIED_MODEL
      return stage === 'train' && uncarriedSettings ? UNCARRIED_SETTINGS : null
    }
    const row = (stage: StageKey) => (
      <StageRow
        key={stage}
        stage={stage}
        item={progress[stage]}
        waiting={isWaiting(progress, stage)}
        afterStale={isDimmedDone(progress, stage, view)}
        note={noteOf(stage)}
        part={null}
        partName={null}
        project={project}
        onOpen={onOpen}
      />
    )
    // 済んだ段階は一番下の 1 行に畳み, 古い段階や手を入れる段階だけを開いて上に出す (全て済んでも 5 行で
    // 場所を取り, 実験と推論の結果が 1 画面目から押し出されないようにするため). 薄く出す済みの段階は,
    // 古いかもしれないので開いたままにする
    const settled = (stage: StageKey) => {
      const state = progress[stage]?.state
      return (state === 'done' || state === 'skip') && !isDimmedDone(progress, stage, view)
    }
    const open = STAGE_KEYS.filter((stage) => !settled(stage))
    const folded = STAGE_KEYS.filter(settled)
    // 後ろの段階が全て不要 (機械学習を使わないと決めた問題) なら, 推論まで済んだとは出さない
    const declined = STAGE_KEYS.every(
      (stage) => stage === 'problem' || progress[stage]?.state === 'skip',
    )
    const summary =
      open.length > 0
        ? `済んだ段階: ${folded.map((stage) => labelOf(stage)).join('、')}`
        : declined
          ? '問題の設定で終えました (後ろの段階は不要)'
          : folded.some((stage) => progress[stage]?.state === 'skip')
            ? '推論まで済みました (不要な段階を含む)'
            : `推論まで済みました (${STAGE_KEYS.length} つの段階が全て済み)`
    return (
      <Section title="進み具合">
        <div className="rounded-xl border border-line bg-surface px-5 py-2">
          {open.length > 0 && <ul className="flex flex-col">{open.map(row)}</ul>}
          {folded.length > 0 && (
            <details
              data-testid="overview-done-stages"
              className={open.length > 0 ? 'border-t border-line' : ''}
            >
              <summary
                className={`cursor-pointer py-2.5 text-[15px] font-medium ${open.length > 0 ? 'text-ink-2' : 'text-good-text'}`}
              >
                {summary}
              </summary>
              <ul className="flex flex-col">{folded.map(row)}</ul>
            </details>
          )}
        </div>
        {STAGE_KEYS.some((stage) => isDimmedDone(progress, stage, view)) && <AfterStaleNote />}
      </Section>
    )
  }
  const partAfterStale = view.partProgress.some(({ progress: rows }) =>
    STAGE_KEYS.some((stage) => isDimmedDone({ ...rows, infer: null }, stage, null)),
  )
  return (
    <Section title="段ごとの進み具合">
      {begun !== null && (
        <p className="text-[15px] text-ink-2">{`${begun.left ?? ''}${begunText(begun)}`}</p>
      )}
      {uncarried && <p className="text-[15px] text-ink-2">{UNCARRIED_MODEL}</p>}
      {uncarriedSettings && <p className="text-[15px] text-ink-2">{UNCARRIED_SETTINGS}</p>}
      {view.partProgress.map((item, index) => (
        <PartCard
          key={item.part}
          index={index}
          part={item.part}
          progress={item.progress}
          project={project}
          onOpen={onOpen}
        />
      ))}
      <section
        aria-label="推論"
        data-testid="overview-infer"
        className="rounded-xl border border-line bg-surface px-5 py-2"
      >
        <ul className="flex flex-col">
          <StageRow
            stage="infer"
            item={progress.infer}
            waiting={isInferWaiting(view)}
            afterStale={isDimmedDone(progress, 'infer', view)}
            parted
            part={null}
            partName={null}
            project={project}
            onOpen={onOpen}
          />
        </ul>
      </section>
      {(partAfterStale || isDimmedDone(progress, 'infer', view)) && <AfterStaleNote />}
    </Section>
  )
}

/** 実験の 1 行 (押すと学習・評価の段階でその実験を開く) */
function ExperimentRow({
  item,
  part,
  project,
  onOpen,
}: {
  item: Experiment
  part: string | null
  project: string
  onOpen: OverviewOpen
}) {
  return (
    <li className="border-t border-line first:border-t-0">
      <OpenLink
        stage="train"
        path={item.path}
        part={part}
        project={project}
        onOpen={onOpen}
        className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded px-2 py-2 hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-accent"
      >
        {item.name !== null ? (
          // 名前のある実験は名前を頭に出し, 時刻と状態は下に小さく出す (名前で見比べるため)
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[15px] font-bold">{item.name}</span>
            <span className="block text-[13px] text-ink-3 tabular-nums">
              {`${formatTime(item.startedAt)}　${item.stateName}`}
              {item.model && `　モデルの定義: ${item.model}`}
            </span>
          </span>
        ) : (
          <>
            <span className="w-36 shrink-0 text-[15px] text-ink-2 tabular-nums">
              {formatTime(item.startedAt)}
            </span>
            <span className="w-24 shrink-0 text-[15px]">{item.stateName}</span>
            {/* モデルの定義の名前は, 実験が定義の場所を記録したときだけ出す */}
            <span className="min-w-0 flex-1 truncate text-[15px] font-medium">
              {item.model ?? ''}
            </span>
          </>
        )}
        <ExperimentVerdict verdict={item.verdict} />
        <ChevronRight size={16} className="ml-auto shrink-0 text-ink-3" aria-hidden />
      </OpenLink>
    </li>
  )
}

/** 実験の段の題 (段のカードの題と同じ形. 段の並びに無い段は順を付けない) */
function partTitle(parts: string[], part: string | null) {
  if (part === null) return 'どの段か分からない実験'
  const index = parts.indexOf(part)
  return index < 0 ? part : partTitleOf(index, part)
}

/** 1 つの段の実験 */
function ExperimentList({
  group,
  title,
  project,
  onOpen,
}: {
  group: ExperimentGroup
  title: string | null
  project: string
  onOpen: OverviewOpen
}) {
  return (
    <div className="rounded-xl border border-line bg-surface px-5 py-3">
      {title && <h3 className="mb-1 text-[17px] font-bold text-ink">{title}</h3>}
      {group.items.length === 0 ? (
        <p className="py-1 text-[15px] text-ink-3">まだ実験はありません。</p>
      ) : (
        <ul className="flex flex-col">
          {group.items.map((item) => (
            <ExperimentRow
              key={item.job}
              item={item}
              part={group.part}
              project={project}
              onOpen={onOpen}
            />
          ))}
        </ul>
      )}
      {group.more && group.path && (
        <p className="mt-2">
          <OpenLink
            stage="train"
            path={group.path}
            part={group.part}
            project={project}
            onOpen={onOpen}
            className={`text-[15px] ${LINK}`}
          >
            全ての実験を見る
          </OpenLink>
        </p>
      )}
    </div>
  )
}

/**
 * 推論の結果の 1 行. 結論の文と, 結論の画面と同じ良し悪しのラベルを出す. 学習の評価が赤なら, 結論の文の代わりに
 * 赤のため出さないことを言い, ラベルも学習の評価の判定にする
 */
function ResultRow({
  item,
  showPart,
  parts,
  project,
  onOpen,
}: {
  item: InferResult
  showPart: boolean
  /** 問題の段の並び (段の名前を段のカードの題と同じ形で出すため) */
  parts: string[]
  project: string
  onOpen: OverviewOpen
}) {
  const red = item.verdict.level === 'bad'
  // 失敗した結果の「決めたこと」は灰の文字にする (当てにならない結論を, 普通の結論と同じ黒で読ませないため)
  const failed = isFailedResult(item)
  return (
    <li className="border-t border-line first:border-t-0">
      <OpenLink
        stage="infer"
        path={item.path}
        part={null}
        project={project}
        onOpen={onOpen}
        className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded px-2 py-2 hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-accent"
      >
        <span className="w-full shrink-0 sm:w-36 text-[15px] text-ink-2 tabular-nums">
          {formatTime(item.createdAt)}
        </span>
        {showPart && (
          <span className="w-40 shrink-0 truncate text-[15px]">
            {item.chained ? '段をつないだ推論' : item.part ? partNameOf(parts, item.part) : '-'}
          </span>
        )}
        {/* 狭い画面では, 印の横の細い列に押し込まず, 決めたことを 1 行目に出して印を下に回す */}
        <span className="min-w-0 flex-[1_1_180px] text-[15px] font-medium">
          {red ? (
            <span className="font-normal text-ink-3">判定が赤のため、結論は出していません。</span>
          ) : item.decided === null ? (
            <span className="font-normal text-ink-3">結論なし</span>
          ) : failed ? (
            <span data-failed-decided className="font-normal text-ink-3">
              {item.decided}
            </span>
          ) : (
            item.decided
          )}
        </span>
        {red ? (
          <TrainingBadge level="bad" />
        ) : (
          item.conclusion.level !== null && (
            <span className="inline-flex shrink-0 items-center gap-1.5">
              <VerdictBadge
                text={item.conclusion.label ?? item.conclusion.level}
                level={item.conclusion.level}
              />
              {/* 黄はバッジのすぐ後に理由の文の頭を出す (「注意」だけでは何に注意するかが分からないため) */}
              {item.conclusion.head !== null && (
                <span data-verdict-head className="text-[13px] font-semibold text-label-warn-text">
                  {item.conclusion.head}
                </span>
              )}
            </span>
          )
        )}
        <ChevronRight size={16} className="ml-auto shrink-0 text-ink-3" aria-hidden />
        {!red && item.caution && (
          <span
            data-caution
            title={item.caution}
            className="line-clamp-2 basis-full text-[13px] text-label-warn-text"
          >
            {item.caution}
          </span>
        )}
      </OpenLink>
    </li>
  )
}

/** 実験と推論の結果 */
function ResultsSections({
  view,
  project,
  onReload,
  onOpen,
}: {
  view: Overview
  project: string
  onReload: () => void
  onOpen: OverviewOpen
}) {
  const parted = view.parts.length > 1
  return (
    <>
      <Section title="実験">
        {view.experiments === null ? (
          <Unreadable what="実験" onReload={onReload} />
        ) : (
          view.experiments.map((group, index) => (
            <ExperimentList
              key={group.part ?? `-${index}`}
              group={group}
              title={!parted ? null : partTitle(view.parts, group.part)}
              project={project}
              onOpen={onOpen}
            />
          ))
        )}
      </Section>
      <Section title="推論の結果">
        {view.results === null ? (
          <Unreadable what="推論の結果" onReload={onReload} />
        ) : (
          <div className="rounded-xl border border-line bg-surface px-5 py-3">
            {view.results.items.length === 0 ? (
              <p className="py-1 text-[15px] text-ink-3">まだ推論の結果はありません。</p>
            ) : (
              <ul className="flex flex-col">
                {view.results.items.map((item) => (
                  <ResultRow
                    key={item.id}
                    item={item}
                    showPart={parted}
                    parts={view.parts}
                    project={project}
                    onOpen={onOpen}
                  />
                ))}
              </ul>
            )}
            {view.results.more && (
              <p className="mt-2">
                <OpenLink
                  stage="infer"
                  path={null}
                  part={null}
                  project={project}
                  onOpen={onOpen}
                  className={`text-[15px] ${LINK}`}
                >
                  全ての推論の結果を見る
                </OpenLink>
              </p>
            )}
          </div>
        )}
      </Section>
    </>
  )
}

/**
 * 最新の結果 (次にすることのすぐ下). 最新の推論の結果と最新の実験を 1 行ずつ出す. 推論の結果が失敗なら
 * 太い赤の枠にし, 見出しの下に当てにできないことを印と文で出す. 実験も推論の結果も無ければ出さない
 */
function LatestSection({
  view,
  project,
  answer,
  onOpen,
}: {
  view: Overview
  project: string
  /** この結果から答えを確定する入り口 (次にすることの欄に出しているときは null) */
  answer: AnswerTarget | null
  onOpen: OverviewOpen
}) {
  const id = useId()
  const parted = view.parts.length > 1
  const result = view.results?.items[0] ?? null
  const experiment = latestExperimentOf(view.experiments)
  if (result === null && experiment === null) return null
  const failed = result !== null && isFailedResult(result)
  return (
    <section
      aria-labelledby={id}
      data-testid="overview-latest"
      data-failed={failed ? 'true' : undefined}
      className={`flex flex-col gap-2 rounded-xl bg-surface px-5 py-4 ${failed ? 'border-2 border-critical' : 'border border-line'}`}
    >
      <h2 id={id} className="text-[20px] font-bold text-ink">
        最新の結果
      </h2>
      {failed && (
        <p className="flex items-center gap-2 text-base font-bold text-critical-text">
          <CircleX size={18} className="shrink-0" aria-hidden />
          この結論は当てにできません。
        </p>
      )}
      {view.results !== null && (
        <div>
          <h3 className="text-[13px] text-ink-3">推論の結果</h3>
          {result === null ? (
            <p className="px-2 py-1 text-[15px] text-ink-3">まだ推論の結果はありません。</p>
          ) : (
            <ul className="flex flex-col">
              <ResultRow
                item={result}
                showPart={parted}
                parts={view.parts}
                project={project}
                onOpen={onOpen}
              />
            </ul>
          )}
        </div>
      )}
      {experiment !== null && (
        <div>
          <h3 className="text-[13px] text-ink-3">
            {parted ? `実験 (${partTitle(view.parts, experiment.part)})` : '実験'}
          </h3>
          <ul className="flex flex-col">
            <ExperimentRow
              item={experiment.item}
              part={experiment.part}
              project={project}
              onOpen={onOpen}
            />
          </ul>
        </div>
      )}
      {answer !== null && (
        <AnswerLink
          answer={answer}
          className="mt-1 self-start rounded-md border border-line bg-surface px-4 py-2 text-[15px] font-medium text-ink hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        />
      )}
    </section>
  )
}

/** 問題の設定の段階を開くリンク (一覧に無い問題と読めない問題の案内にも使う) */
function ProblemLink({
  project,
  onOpen,
  children,
}: {
  project: string | null
  onOpen: OverviewOpen
  children: ReactNode
}) {
  return (
    <a
      href={stageUrl('problem', project)}
      onClick={(event) => plainClick(event, () => onOpen('problem', null, null))}
      className={`text-[15px] ${LINK}`}
    >
      {children}
    </a>
  )
}

/** 読めないときの案内 (`emil` なら, 文の左に首をかしげるエミルを置く) */
function Notice({ emil = false, children }: { emil?: boolean; children: ReactNode }) {
  return (
    <div
      role="alert"
      className="flex items-start gap-4 rounded-xl border border-line bg-surface p-5"
    >
      {emil && <Emil pose="tilt" className="h-12" />}
      <div className="flex flex-col items-start gap-3">{children}</div>
    </div>
  )
}

/**
 * 問題のページ. 上から, 問題の名前と問題の設定の段階を開くリンク,
 * 次にすること, 段ごとの進み具合, 実験と推論の結果を並べる. 開くたびに値を読み直す
 *
 * @param project - 問題の識別子
 * @param openPart - 上部のバーの段の欄で今選んでいる段 (段が 1 つの問題は null)
 * @param answerTarget - 答えと次の問いについてすることと行き先を決める関数
 * @param onOpenTheme - テーマの画面を開く関数
 * @param onOpen - 段と段階を開く関数
 * @param onLeave - 問題を外してホームへ移る関数 (一覧に無い問題のとき)
 */
export function OverviewPage({
  project,
  openPart,
  answerTarget,
  onOpenTheme,
  onOpen,
  onLeave,
  onView,
}: {
  project: string
  openPart: string | null
  answerTarget: (view: Overview) => AnswerTarget | null
  onOpenTheme: (id: string) => void
  onOpen: OverviewOpen
  onLeave: () => void
  /**
   * 読んだ値を ML-Studio に知らせる (読めなければ null. 読み直しの間は知らせない). 上部のバーの段階の
   * 並びが, 進みの目印と薄く出す段階を決めるのに使う (同じ値を 2 度読まないため)
   */
  onView?: (view: Overview | null) => void
}) {
  const [load, reload] = useOverview(project)
  const loaded = load.status === 'ready' ? load.view : null
  const held = useHeldRows(loaded, project, reload)
  // 読み直しの間 (loading) は知らせない. ML-Studio が直前の値を保ち, 段階の並びの目印が一瞬消えないように
  // するため
  const reading = load.status === 'loading'
  useEffect(() => {
    if (!reading) onView?.(loaded)
  }, [reading, loaded, onView])
  return (
    <div className="h-full overflow-auto bg-bg">
      <main className="mx-auto flex max-w-[1040px] flex-col gap-7 px-6 py-6">
        {load.status === 'loading' && (
          <div role="status" className="flex items-center gap-2 py-12 text-sm text-ink-2">
            <LoaderCircle
              size={16}
              className="animate-spin motion-reduce:animate-none"
              aria-hidden
            />
            問題を読み込んでいます。
          </div>
        )}
        {load.status === 'missing' && (
          <Notice>
            <p className="font-medium">この問題は一覧にありません。</p>
            {/* 一覧に無い問題を URL に残したまま移らないよう, 先に問題を外してからホームへ移る */}
            <a
              href={HOME_PATH}
              onClick={(event) => plainClick(event, onLeave)}
              className={`text-[15px] ${LINK}`}
            >
              問題の一覧を開く
            </a>
          </Notice>
        )}
        {load.status === 'error' && (
          <Notice emil={load.message === SIGN_IN_NEEDED}>
            <p className="font-medium">{load.message}</p>
            <button
              type="button"
              onClick={reload}
              className="rounded-lg border border-line px-3 py-1 text-sm hover:bg-surface-2"
            >
              再読み込み
            </button>
          </Notice>
        )}
        {load.status === 'ready' && (
          <Ready
            view={load.view}
            openPart={openPart}
            answer={answerTarget(load.view)}
            held={held}
            onOpenTheme={onOpenTheme}
            onReload={reload}
            onOpen={onOpen}
          />
        )}
      </main>
    </div>
  )
}

/** 読めた問題のページの中身 */
function Ready({
  view,
  openPart,
  answer,
  held,
  onOpenTheme,
  onReload,
  onOpen,
}: {
  view: Overview
  openPart: string | null
  answer: AnswerTarget | null
  /** 問題のデータに入っている評価用の行 */
  held: Held
  onOpenTheme: (id: string) => void
  onReload: () => void
  onOpen: OverviewOpen
}) {
  const project = view.id
  const step = overviewStepOf(view, openPart)
  // 答えを確定するボタンは 1 つだけにする. 次にすることが別の画面 (推論の結果) を指す間は, 最新の結果に置く
  const boxed = answer !== null && (isLeading(answer.step) || step?.stage == null)
  const heldRows = held.found !== null && held.found.rows > 0 ? held.found : null
  // 除けなかった理由は, 上の知らせに出していれば, 進み具合の行では繰り返さない
  const given = view.theme?.passed ?? null
  const passed = given && {
    ...given,
    left: unsaid(given.left === null ? [] : [given.left], held.reasons)[0] ?? null,
  }
  return (
    <>
      <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
        <div className="min-w-0">
          <p className="text-[13px] text-ink-3">問題のページ</p>
          <h1 className="text-[28px] leading-tight font-bold break-words">{view.name}</h1>
          {view.parts.length > 1 && (
            <p className="mt-1 text-[15px] text-ink-2">
              {`${partListOf(view.parts)}の ${view.parts.length} つの段に分けた問題です。`}
            </p>
          )}
          {view.theme !== null && <ThemeLine theme={view.theme} onOpen={onOpenTheme} />}
        </div>
        <ProblemLink project={project} onOpen={onOpen}>
          問題の設定を開く
        </ProblemLink>
      </header>
      {view.broken ? (
        <Notice emil>
          <p className="font-medium">この問題は開けません。問題の設定の段階で直してください。</p>
          <ProblemLink project={project} onOpen={onOpen}>
            問題の設定を開く
          </ProblemLink>
        </Notice>
      ) : (
        <>
          {heldRows !== null ? (
            <HeldRowsStep held={held} rows={heldRows} className="rounded-xl border px-5 py-4" />
          ) : (
            <NextStepBox
              step={step}
              answer={boxed ? answer : null}
              parts={view.parts}
              project={project}
              onOpen={onOpen}
            />
          )}
          <HeldRowsNote held={held} className="-mt-3" />
          <LatestSection
            view={view}
            project={project}
            answer={boxed ? null : answer}
            onOpen={onOpen}
          />
          <ProgressSection
            view={view}
            // 別のデータに替えている間は, 評価に使う行を除いて渡したことを出さない
            passed={held.replaced ? null : passed}
            uncarried={view.theme?.uncarried === true}
            uncarriedSettings={view.theme?.uncarriedSettings === true}
            begun={view.theme?.begun ?? null}
            project={project}
            onReload={onReload}
            onOpen={onOpen}
          />
          <ResultsSections view={view} project={project} onReload={onReload} onOpen={onOpen} />
        </>
      )}
    </>
  )
}
