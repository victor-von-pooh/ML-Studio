import {
  BookOpen,
  ChevronRight,
  ClipboardList,
  House,
  LoaderCircle,
  Moon,
  Sun,
  TriangleAlert,
} from 'lucide-react'
import type { StageAppProps } from 'ml-pathfinder-frontend'
import { Component, Suspense, lazy, useCallback, useEffect, useRef, useState } from 'react'
import type { ChangeEvent, ComponentType, MouseEvent, ReactNode } from 'react'

import {
  currentHref,
  hrefWithoutPart,
  isOwnPopState,
  isSamePlace,
  rewindData,
  safeStagePath,
  stagePathUrl,
  useStageLocation,
} from './lib/location'
import {
  answerStepOf,
  isDimmedDone,
  overviewStepOf,
  partNameOf,
  partTitleOf,
  RESULT_MARK_LABELS,
  resultMarkOf,
  stageProgressOf,
  stepButtonName,
  stepPartOf,
  useOverviewView,
  type AnswerTarget,
  type Overview,
  type OverviewStep,
  type ResultMark,
} from './lib/overview'
import {
  AFTER_STALE_LABEL,
  AFTER_STALE_NOTE,
  EMPTY,
  STATE_LABELS,
  isWaiting,
  labelOf,
  nextRequiredStage,
  type ProgressMap,
} from './lib/progress'
import { plainClick } from './lib/click'
import { GLOW_FRAMES, GLOW_MS, useReducedMotion } from './lib/emil'
import { useHeldRows } from './lib/heldRows'
import { isSidesPath } from './lib/sides'
import { useProjects, useSelectedProject, type ProjectItem } from './lib/projects'
import { useMobileDevices } from './lib/mobileDevices'
import { useTheme } from './lib/theme'
import studioLogo from '../../docs/brand/logo-studio-dark.svg'
import { AnswerPage } from './Answer'
import { Emil } from './Emil'
import { HeldRowsNote, HeldRowsStep } from './HeldRows'
import { SidesStep } from './SidesCard'
import { HomePage } from './Home'
import { MobileDevicesButton, MobileDevicesPanel } from './MobileDevices'
import { OverviewPage, type OverviewOpen } from './Overview'
import { StageCircle } from './StageDot'
import { StartPage } from './Start'
import { ThemePage } from './ThemePage'
import {
  HOME_PATH,
  STAGES,
  answerUrl,
  overviewUrl,
  partFromSearch,
  stageApiBase,
  stageBase,
  stageUrl,
  themeUrl,
  type StageKey,
} from './stages'
import { CHAPTERS, reachedPanelStep } from './tutorial/chapters'
import { useTutorial, useWide } from './tutorial/state'
import { isOutlineGuide, isReadingGuide } from './tutorial/reading'
import { guideFor } from './tutorial/script'
import { Spotlight } from './tutorial/Spotlight'
import { TutorialPanel } from './tutorial/TutorialPanel'
import { useGuide } from './tutorial/useGuide'

/** ML-Studio がルートの部品に渡す props (段階の進みを読み直す知らせの受け口と, 段階を移る受け口と行き先を加える) */
// onStageChange と nextStage は各アプリの StageAppProps に同じ型を足すまでの間, ML-Studio の型にアプリ側と
// 同じ型を書く (各アプリの型は各アプリのボタンの PR で足す)
type ShellStageProps = StageAppProps & {
  /** 問題の設定の段階の API のベース URL (推論の段階の「この値を問題に反映する」が使う. 他の段階は読まない) */
  problemApiBase?: string
  /** 段に分けた問題で選んだ段の名前 (各アプリの型に足すまでの間, ML-Studio の型に書く) */
  part?: string | null
  onProgressChange?: () => void
  onStageChange?: (stage: StageKey, path?: string) => void
  nextStage?: StageKey | null
}

/** 選んでいないことを表す問題の欄の値 */
const NONE = ''

/** 段階のルートの部品を読む (段階ごとに別のチャンクにして, 開いたときに読む) */
const lazyStage = (load: () => Promise<{ StageApp: ComponentType<ShellStageProps> }>) =>
  lazy(async () => ({ default: (await load()).StageApp }))

/** 段階のルートの部品 */
const STAGE_APPS: Record<StageKey, ComponentType<ShellStageProps>> = {
  problem: lazyStage(() => import('ml-pathfinder-frontend')),
  data: lazyStage(() => import('ml-fathom-frontend')),
  model: lazyStage(() => import('ml-createarchitecture-frontend')),
  train: lazyStage(() => import('ml-dashboard-frontend')),
  infer: lazyStage(() => import('ml-provide-frontend')),
}

/** 段階の画面を読む間に段階の場所に出す表示 */
function StageLoading() {
  return (
    <div role="status" className="flex h-full items-center justify-center gap-2 text-sm text-ink-2">
      <LoaderCircle size={16} className="animate-spin motion-reduce:animate-none" aria-hidden />
      段階の画面を読み込んでいます。
    </div>
  )
}

/**
 * 段階の画面のエラーの境界. 段階の画面を読めないときと段階の部品が描く途中で例外を
 * 出したときに, ML-Studio のバーを残して段階の場所に理由と再読み込みのボタンを出す
 */
class StageBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null }

  static getDerivedStateFromError(error: unknown) {
    return { error: error instanceof Error ? error : new Error(String(error)) }
  }

  render() {
    const { error } = this.state
    if (error === null) return this.props.children
    // 読めなかったチャンクは React が失敗を覚えるので, ページごと読み直す
    return (
      <div className="flex h-full items-center justify-center p-6">
        <div
          role="alert"
          className="flex max-w-lg flex-col items-start gap-3 rounded-lg border border-line bg-surface p-4"
        >
          <p className="flex items-center gap-2 font-medium text-critical-text">
            <TriangleAlert size={16} aria-hidden />
            段階の画面を出せません。再読み込みしてください。
          </p>
          <p className="text-sm break-all text-ink-2">{error.message}</p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="rounded-lg border border-line px-3 py-1 text-sm hover:bg-surface-2"
          >
            再読み込み
          </button>
        </div>
      </div>
    )
  }
}

/**
 * 段に分けた問題での, 問題の欄と段の欄の名前 (「問題」と「段」). 1280px 以上 1536px より狭い画面では読み上げだけに
 * して, 空いた幅を問題の欄に回す. バーを 1 行に収めるこの幅では, 左のロゴと段の欄に幅を取られて問題の名前が
 * 4 文字ほどしか読めないため. 欄の中身 (問題の名前と「1 段目」) で何の欄かは分かり, 名前はホバーでも読める
 */
const PARTED_LABEL = 'xl:max-[1536px]:sr-only'

/** 問題の欄 (問題の設定の段階の一覧から選ぶ. 画面の語は「問題」, コードの名前は project) */
function ProjectSelect({
  items,
  loaded,
  error,
  project,
  parted,
  onSelect,
}: {
  items: ProjectItem[]
  /** 問題の一覧を読み終えたか */
  loaded: boolean
  error: string | null
  project: string | null
  /** 段の欄も並べるか (スマホの幅では 2 つの欄をバーの 2 行目に置く) */
  parted: boolean
  onSelect: (project: string | null) => void
}) {
  // 一覧に無い選び (消されたか, 一覧を読む前か, 読めなかった) も欄に出す
  const missing = project !== null && !items.some((item) => item.id === project)
  const note = error === null && items.length > 0 ? ' (一覧に無い)' : ''
  const change = (event: ChangeEvent<HTMLSelectElement>) =>
    onSelect(event.target.value === NONE ? null : event.target.value)
  const labelHidden = project !== null && !parted
  return (
    // 広い画面でバーを 1 行に収めるとき, 入りきらない分はこの欄を詰める. 名前の頭 (全角 10 文字ほど) が
    // 読める幅 (min-w-44) は残す. スマホの幅では 1 行目の残りの幅を使う (basis-0 にして, 中身が長くても欄を
    // 次の行へ送らない. 名前の頭を読める幅 (min-w-32) は残す). 段の欄があるときは, 2 つの欄をまとめた行
    // (`PartedFields`) に置き, その行の残りの幅を使う. 段の無い問題を選んでいるときは, 欄に問題の名前が出るので,
    // 欄の名前「問題」は読み上げだけにして 1 行目の幅を欄に回す. --mobile の起動でスマホのボタンが増えても,
    // 問題の名前の頭が読める幅 (min-w-24) を 1 行目に残すため
    <div
      className={`flex min-w-0 items-center gap-2 max-sm:grow max-sm:basis-0 max-sm:gap-1.5 xl:min-w-44 ${parted ? 'max-sm:min-w-32' : labelHidden ? 'max-sm:min-w-24' : 'max-sm:min-w-32'}`}
    >
      <label
        htmlFor="studio-project"
        className={`shrink-0 text-sm ${labelHidden ? 'max-sm:sr-only' : ''} ${parted ? PARTED_LABEL : ''} ${BAR.muted}`}
      >
        問題
      </label>
      <select
        id="studio-project"
        value={project ?? NONE}
        // 欄が詰まって名前が切れても, ホバーで全体を読めるようにする
        title={items.find((item) => item.id === project)?.name}
        onChange={change}
        aria-describedby={error ? 'studio-project-error' : undefined}
        className={`h-8 max-w-56 min-w-0 rounded-md border border-[#8c959f] bg-[#2d333b] px-2 text-sm text-white max-sm:w-full max-sm:max-w-none max-sm:px-1.5 dark:bg-[#151b23] ${BAR.focus}`}
      >
        <option value={NONE}>-</option>
        {items.map((item) => (
          <option key={item.id} value={item.id}>
            {item.name}
          </option>
        ))}
        {/* 一覧を読む間は識別子を出さない (ユーザーには意味が分からず, 違う問題を開いたように見えるため) */}
        {missing && (
          <option value={project}>
            {!loaded && error === null ? '読み込み中' : `${project}${note}`}
          </option>
        )}
      </select>
      {error && (
        <span id="studio-project-error" role="alert" className="text-[13px] text-[#ff8182]">
          {error}
        </span>
      )}
    </div>
  )
}

/**
 * 段に分けた問題での, 問題の欄と段の欄をまとめる行. スマホの幅 (640px より狭い画面) では, 2 つの欄をこの行に
 * 入れてバーの 2 行目に並べる (1 行目の右のボタンの後ろに問題の欄が押し込まれると, 長い名前の頭が読めないため).
 * 640px 以上の画面と段の無い問題では `contents` にして, 2 つの欄をバーに直に並べたときと同じ形にする
 */
function PartedFields({ parted, children }: { parted: boolean; children: ReactNode }) {
  return (
    <div
      className={`contents ${parted ? 'max-sm:order-1 max-sm:flex max-sm:w-full max-sm:min-w-0 max-sm:items-center max-sm:gap-1.5' : ''}`}
    >
      {children}
    </div>
  )
}

/** 段の欄 (段に分けた問題を選んだときだけ. 選んだ段で段階の並びの進捗と段階の画面を決める) */
function PartSelect({
  parts,
  part,
  onSelect,
}: {
  parts: string[]
  part: string
  onSelect: (part: string) => void
}) {
  const index = Math.max(0, parts.indexOf(part))
  return (
    // スマホの幅では問題の欄と並べてバーの 2 行目に置き, 選んでいる段の名前の幅にする (残りの幅を問題の欄に
    // 回すため. 上限は行の 45%). 広い画面でも, 欄の幅は一番長い選択肢でなく選んでいる段の名前で決め, 上限
    // (max-w-36) を付ける. 一番長い選択肢の幅にすると, 「1 段目」を選んでいても問題の欄の幅を取り, 問題の名前が
    // 数文字しか読めないため. 上限を超える長い名前は title で全体を読む
    <div className="flex min-w-0 shrink-0 items-center gap-2 max-sm:max-w-[45%] max-sm:gap-1.5">
      <label htmlFor="studio-part" className={`shrink-0 text-sm ${PARTED_LABEL} ${BAR.muted}`}>
        段
      </label>
      <select
        id="studio-part"
        value={part}
        title={partTitleOf(index, part)}
        onChange={(event) => onSelect(event.target.value)}
        className={`field-sizing-content h-8 max-w-36 min-w-0 rounded-md border border-[#8c959f] bg-[#2d333b] px-2 text-sm text-white max-sm:max-w-full max-sm:px-1.5 dark:bg-[#151b23] ${BAR.focus}`}
      >
        {parts.map((name, index) => (
          <option key={name} value={name}>
            {partTitleOf(index, name)}
          </option>
        ))}
      </select>
    </div>
  )
}

/**
 * 上部のバーと次にすることの帯の色. 色の変数 (index.css) が無い間も同じ見た目になるよう, 変数に代わりの値を
 * 付けて使う. 上部のバーはライトモードでもダークモードでも暗い帯なので, 段階の目印の点は決まった色にする
 */
const BAR = {
  header:
    'bg-[var(--header-bg,#1f2328)] text-[var(--header-text,#ffffff)] dark:bg-[var(--header-bg,#010409)] dark:text-[var(--header-text,#f0f6fc)] dark:border-b dark:border-[#3d444d]',
  muted: 'text-[var(--header-muted,#d1d9e0)]',
  dim: 'text-[#8c959f]',
  // 古い段階より後ろの済みの段階. 待ちと不要より一段明るくし, まだ先の段階と見分けられるようにする
  dimDone: 'text-[#afb8c1]',
  hover:
    'hover:bg-[var(--header-active-bg,#373e47)] dark:hover:bg-[var(--header-active-bg,#262c36)]',
  active:
    'bg-[var(--header-active-bg,#373e47)] font-bold text-[var(--header-text,#ffffff)] dark:bg-[var(--header-active-bg,#262c36)] dark:text-[var(--header-text,#f0f6fc)]',
  focus: 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#54aeff]',
  next: 'border-[var(--next-border,#54aeff)] bg-[var(--next-bg,#ddf4ff)] dark:border-[var(--next-border,#1f6feb)] dark:bg-[var(--next-bg,#121d2f)]',
  nextLabel: 'text-[var(--next-label,#0550ae)] dark:text-[var(--next-label,#79c0ff)]',
  primary:
    'border-[var(--primary-border,#1a7f37)] bg-[var(--primary-bg,#1f883d)] text-[var(--primary-text,#ffffff)] dark:border-[var(--primary-border,#2ea043)] dark:bg-[var(--primary-bg,#238636)]',
} as const

/** 次にすることのバーのボタン */
const STEP_BUTTON = `mt-0.5 shrink-0 rounded-md border px-4 py-1.5 text-[15px] font-bold hover:brightness-110 max-sm:mt-0 max-sm:px-3 max-sm:py-1 max-sm:text-sm ${BAR.primary} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent`

/** 段階の並び (`stage` は今の段階. 問題のページでは null) */
function StageNav({
  stage,
  project,
  part,
  progress,
  next,
  afterStale,
  result,
  onGo,
}: {
  stage: StageKey | null
  project: string | null
  /** 開いている段 (段が 1 つの問題は null. 新しいタブで開いても同じ段になるよう URL に入れる) */
  part: string | null
  progress: ProgressMap
  next: StageKey | null
  /** 古い段階より後ろの済みの段階か (薄く出し, 古いかもしれないと添える) */
  afterStale: (key: StageKey) => boolean
  /** 推論の丸に重ねる最新の推論の結果の印 (良いときと結果が無いときは null) */
  result: ResultMark | null
  onGo: (stage: StageKey) => void
}) {
  // 新しいタブで開くなどの操作はブラウザに任せ, 普通に押したときだけ ML-Studio が移る
  const click = (key: StageKey) => (event: MouseEvent<HTMLAnchorElement>) =>
    plainClick(event, () => onGo(key))
  const anyAfterStale = STAGES.some((item) => afterStale(item.key))
  return (
    <nav
      aria-label="段階"
      className="order-last flex w-full min-w-0 flex-wrap items-center gap-x-3 gap-y-1 max-sm:gap-y-0.5 xl:order-none xl:w-auto xl:min-w-max xl:flex-1"
    >
      {/* 狭い画面ではバーの 2 行目で折り返して, 5 つの段階を全て見せる. スマホの幅では短い名前で 1 行に
          収め, 入りきらないときだけ横にスクロールする. 広い画面では 1 行に並べ, 入りきらない分は問題と段の
          欄を詰める */}
      <ol className="relative flex flex-wrap items-center gap-1.5 text-[13px] max-sm:w-full max-sm:flex-nowrap max-sm:gap-0.5 max-sm:overflow-x-auto xl:flex-nowrap xl:gap-0.5 min-[1536px]:gap-1">
        {STAGES.map((item, index) => {
          const mark = progress[item.key]
          const isNext = item.key === next
          const isCurrent = item.key === stage
          // 前の段階が済んでいないための前提の不足は「未着手」と薄く出し, 理由の文を出さない
          const waiting = isWaiting(progress, item.key)
          const shown = waiting ? 'none' : mark?.state
          const summary = waiting ? '' : (mark?.summary ?? '')
          // 古い段階より後ろの済みの段階は, 古いと言い切らずに薄く出す (読み上げでは状態の文字の後に足す)
          const dimDone = afterStale(item.key)
          // 点は色だけに頼らず, 状態の文字を読み上げ用にリンクの名前に含める (次にする段階は文字も足す)
          // 推論の段階には最新の推論の結果の良し悪しも足す (丸の点は色と記号なので, 文字でも伝える)
          const resultMark = item.key === 'infer' ? result : null
          const resultText = resultMark === null ? null : RESULT_MARK_LABELS[resultMark]
          const markText =
            [
              shown ? STATE_LABELS[shown] : null,
              shown && dimDone ? AFTER_STALE_LABEL : null,
              shown && isNext ? '次にする段階' : null,
              resultText,
            ]
              .filter((text) => text !== null)
              .join('、') || null
          const hint = [dimDone ? summary + AFTER_STALE_NOTE : summary, resultText ?? '']
            .filter((text) => text !== '')
            .join('\n')
          const described = [
            summary ? `stage-summary-${item.key}` : null,
            dimDone ? 'stage-after-stale-note' : null,
          ].filter((id) => id !== null)
          const dim = mark?.state === 'skip' || waiting
          const tone = dimDone ? BAR.dimDone : dim ? BAR.dim : BAR.muted
          const color = isCurrent ? BAR.active : `${tone} ${BAR.hover}`
          return (
            <li key={item.key} className="flex shrink-0 items-center">
              {/* 段階の間の矢印 (順に進むものと読めるようにするため. 読み上げは番号付きの並びで順を伝える) */}
              {index > 0 && (
                <ChevronRight
                  size={12}
                  aria-hidden
                  className={`shrink-0 max-sm:hidden min-[1536px]:mr-0.5 min-[1536px]:size-3.5 ${BAR.dim}`}
                />
              )}
              <a
                href={stageUrl(item.key, project, part)}
                onClick={click(item.key)}
                aria-current={isCurrent ? 'step' : undefined}
                aria-describedby={described.length > 0 ? described.join(' ') : undefined}
                // 状態の理由は常には出さず, ホバーで見せる (読み上げでは説明として読む).
                // 薄く出す済みの段階は, 理由の後ろに古いかもしれないことも足す
                // 推論の段階は最新の結果の良し悪しも足す
                title={hint || undefined}
                data-state={mark?.state}
                data-waiting={waiting ? 'true' : undefined}
                data-after-stale={dimDone ? 'true' : undefined}
                data-next={isNext ? 'true' : undefined}
                data-result={resultMark ?? undefined}
                className={`flex items-center gap-1.5 rounded-full py-1 pr-2.5 pl-1 max-sm:gap-1 max-sm:pr-1.5 max-sm:pl-0.5 max-sm:focus-visible:outline-offset-[-2px] xl:pr-1 xl:pl-0.5 min-[1536px]:pr-2 min-[1536px]:pl-1 ${color} ${BAR.focus} ${isNext ? 'ring-1 ring-[#54aeff] ring-inset' : ''} ${mark?.state === 'skip' ? 'italic' : ''}`}
              >
                <StageCircle
                  stage={item.key}
                  state={shown ?? 'none'}
                  order={index + 1}
                  dim={dimDone}
                  result={resultMark}
                />
                {/* スマホの幅では短い名前を見せる (読み上げの名前は元の名前のまま) */}
                <span className="max-sm:sr-only">{item.label}</span>
                <span aria-hidden className="whitespace-nowrap sm:hidden">
                  {item.short}
                </span>
                {/* 今の段階は状態の文字も見える形で小さく出す (読み上げは下の見えない文字で読む) */}
                {isCurrent && shown && (
                  <span
                    aria-hidden
                    data-testid="stage-current-state"
                    className="font-normal opacity-80"
                  >
                    {STATE_LABELS[shown]}
                  </span>
                )}
                {/* 名前と状態の間の空白は span の外に置く (span の中の頭の空白は名前の計算で落ちるため) */}
                {markText && ' '}
                {markText && <span className="sr-only">{`(${markText})`}</span>}
              </a>
              {/* 状態の理由はリンクの説明 (aria-describedby) に結ぶだけで, 画面には出さない */}
              {summary && (
                <span
                  id={`stage-summary-${item.key}`}
                  hidden
                  data-testid={`stage-summary-${item.key}`}
                >
                  {summary}
                </span>
              )}
            </li>
          )
        })}
      </ol>
      {/* 古い段階より後ろに済みの段階があるときだけ, 並びの下の行に添える. w-0 と min-w-full で, 並びの
          幅を広げずに並びの下の 1 行を占める. 頭に薄く出した済みの点を凡例として置き, どの段階の話かを示す */}
      {anyAfterStale && (
        <p
          id="stage-after-stale-note"
          data-testid="stage-after-stale-note"
          className={`flex w-0 min-w-full basis-full items-center gap-1.5 px-1 text-[12px] max-sm:text-[11px] max-sm:leading-4 ${BAR.muted}`}
        >
          <StageCircle stage="model" state="done" order={3} dim testId="stage-after-stale-legend" />
          <span>{AFTER_STALE_NOTE}</span>
        </p>
      )}
      {/* 問題を選んでいないときだけ出す (一覧を読む間と一覧に無い問題を選んでいるときは, 選んでいるので出さない) */}
      {project === null && (
        <p className={`shrink-0 text-[13px] ${BAR.muted}`}>問題を選ぶと進捗が出ます。</p>
      )}
    </nav>
  )
}

/**
 * 次にすることのバーの題 (1 行目). 段に分けた問題では段の呼び名を頭に
 * 付け, 開いている段と別の段なら「<段>に切り替えて、」と書く (段の欄と違う段の話だと, 頭で分かるようにするため)
 */
function NextStepTitle({
  step,
  here,
  inStage,
  partName,
  samePart,
}: {
  step: OverviewStep
  /** 行き先の画面にいるか */
  here: boolean
  /** 行き先の段階 (開いている段の) にいて, 行き先の画面にはいないか */
  inStage: boolean
  /** 行き先の段の呼び名 (段の無い行き先は null) */
  partName: string | null
  /** 行き先の段が開いている段か */
  samePart: boolean
}) {
  const target = step.stage
  // 全ての段階が済んだときは, 本文を題にする
  if (target === null) return <>{step.detail}</>
  if (here) {
    // 既定の「<段階の名前>を開く」は, その段階にいれば開く必要が無いので言い換える
    if (!step.opens) return <>この画面で、{step.label}</>
    return step.running ? (
      <>この画面で、{labelOf(target)}の進みを見る</>
    ) : (
      <>この画面で、{labelOf(target)}を進める</>
    )
  }
  // 既定の「<段階の名前>を開く」は段階の名前を含むので, 「の段階で、」を挟まない. 段の無い行き先で,
  // 今いる段階の中の別の画面なら「この段階で、」にする (段の名前を付けるときは段階の名前で書く)
  const action = step.opens
    ? step.label
    : inStage && partName === null
      ? `この段階で、${step.label}`
      : `${labelOf(target)}の段階で、${step.label}`
  if (partName === null) return <>{action}</>
  return (
    <>
      <span data-testid="next-step-part">{partName}</span>
      {samePart ? 'の' : 'に切り替えて、'}
      {action}
    </>
  )
}

/**
 * 次にすることのバー (上部のバーの下に 1 つだけ出す). 1 行目に何をするか (題), 2 行目に理由 (本文),
 * 3 行目にそこへ行く緑のボタンを出す. 行き先にいるときは 3 行目を「この画面です ↓」にする.
 * 段に分けた問題では, 段をまたいで選んだ次にすることを出し, ボタンで段も替える. 推論の結果を見ている間と,
 * 全ての段階が済んだときは, そこで終わらずに答えを確定して次の問いへ進むボタンを出す. 答えを
 * 確定した問題では, どの画面でも次の問いへ進むこと (か答えの見直し) を出す
 */
function NextStepBar({
  step,
  stage,
  part,
  parts,
  href,
  project,
  answer,
  onGo,
}: {
  step: OverviewStep
  stage: StageKey
  /** 今開いている段 (段が 1 つの問題は null) */
  part: string | null
  /** 次にすることを選んだ値の段の並び (段の名前を段の欄の選択肢と同じ形で出すため) */
  parts: string[]
  href: string
  project: string | null
  /** 答えと次の問いについてすること (まだ答えを確定する所まで進んでいなければ null) */
  answer: AnswerTarget | null
  onGo: OverviewOpen
}) {
  // 答えを確定した問題では, 結論を見ることの代わりに, その先へ進むことを出す. 前の問いで選んだモデルで答える問題
  // では, モデルを作り直している途中のことがあるので, 段階ですることを出す
  const after = answer?.step.answered && !answer.step.borrows ? answer : null
  // 行き先の段階の頭でよい既定 (path が null) は, その段階にいればどこでも出さない
  // (段階の中で作業している所から頭へ戻さないため). 段階の中の行き先は同じ経路にいるときだけ出さない.
  // 段階の外を指す行き先は段階の頭とみなす. 別の段の段階は, 同じ段階にいても別の場所とみなす
  const target = step.stage
  const path = target === null ? null : safeStagePath(target, step.path)
  const shownPart = stepPartOf(step)
  // 段の名前は段の欄の選択肢と同じ形 (「2 段目「傘」」) で出す
  const shownName = shownPart === null ? null : partNameOf(parts, shownPart)
  const samePart = shownPart === null || shownPart === part
  const here =
    after !== null
      ? false
      : target === null
        ? true
        : samePart && (path === null ? stage === target : isSamePlace(href, target, path))
  const click = (event: MouseEvent<HTMLAnchorElement>) => {
    if (target === null) return
    plainClick(event, () => onGo(target, path, shownPart))
  }
  // スマホの幅では題を 1 行に切り詰め, 本文は「詳しく」で開く (上の帯を低く保つため).
  // 640px 以上ではいつも全て出す. 全ての段階が済んだときは本文を題にするので, 本文の行と開閉を出さない
  const [open, setOpen] = useState(false)
  const done = target === null && after === null
  // エミルの場面 (眠る, 実をくわえる, この画面, 指すの順に見て最初に当たるもの)
  const scene = step.running ? 'sleep' : done ? 'fruit' : here ? 'here' : 'point'
  // 次にすることの中身 (段, 段階, label, path) が替わった時と, バーを出した時だけ首を伸ばす. 題の頭の
  // 「この段階で、」のように今いる場所で替わる部分は比べない (同じ行き先のまま段階を移るたびに動かないため)
  const contentKey = [
    shownPart ?? '',
    target ?? '',
    step.label,
    step.path ?? '',
    after?.step.title ?? '',
  ].join('\u0000')
  const reduced = useReducedMotion()
  const [play, setPlay] = useState(() => ({
    key: contentKey,
    count: 1,
    armed: scene === 'point' && !reduced,
  }))
  if (play.key !== contentKey)
    setPlay({ key: contentKey, count: play.count + 1, armed: scene === 'point' && !reduced })
  else if (play.armed && (scene !== 'point' || reduced))
    // 一度動かした後で, 指す場面を離れたとき, または動きを減らす設定にしたときは, 戻っても動かさない
    setPlay({ ...play, armed: false })
  const moving = play.key === contentKey && play.armed && scene === 'point' && !reduced
  const pose =
    scene === 'sleep' ? 'sleep' : scene === 'fruit' ? 'fruit' : moving ? 'point' : 'point-still'
  // 首が伸びきる時刻にボタンのまわりを光らせる (動かすときだけ)
  const goRef = useRef<HTMLAnchorElement>(null)
  useEffect(() => {
    const button = goRef.current
    if (!moving || button === null || typeof button.animate !== 'function') return
    const glow = button.animate(GLOW_FRAMES, { duration: GLOW_MS })
    return () => glow.cancel()
  }, [moving, play.count])
  return (
    <section aria-labelledby="next-step-name" className={`shrink-0 border-b text-ink ${BAR.next}`}>
      <div className="mx-auto flex max-w-[1280px] gap-x-5 px-4 py-3 max-sm:flex-col max-sm:gap-y-1 max-sm:py-2 sm:px-6">
        <div className="flex shrink-0 items-start justify-between sm:pt-1">
          <span id="next-step-name" className={`text-[13px] font-bold ${BAR.nextLabel}`}>
            次にすること
          </span>
          {/* 開いていない間も本文は読み上げでは読むので, ボタンは見た目の開閉だけを伝える */}
          {!done && (
            <button
              type="button"
              onClick={() => setOpen(!open)}
              aria-expanded={open}
              aria-controls="next-step-detail"
              data-testid="next-step-more"
              className={`shrink-0 rounded-md px-1.5 text-[13px] underline sm:hidden ${BAR.nextLabel} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent`}
            >
              {open ? '閉じる' : '詳しく'}
            </button>
          )}
        </div>
        {/* エミルは 3 行の左に置き, 下の端を 3 行目 (無ければ 1 行目) にそろえる (鼻先が次に押す所に向くため) */}
        <div className="flex min-w-0 flex-1 items-end gap-3 max-sm:gap-2">
          <Emil
            pose={pose}
            play={play.count}
            className="h-16 w-[85px] object-contain object-left-bottom max-sm:h-12 max-sm:w-16"
          />
          <div className="flex min-w-0 flex-1 flex-col items-start gap-1.5 max-sm:gap-0.5">
            {/* 1 行目: 何をするか (題). 2 行目: なぜするか (本文). 行を分ける (同じ行に並べると, 題の終わりと
              本文の頭が 1 文につながって読めるため) */}
            <p
              data-testid="next-step-title"
              className={`text-base font-bold max-sm:text-sm ${open ? '' : 'max-sm:line-clamp-1'}`}
            >
              {after !== null ? (
                after.step.title
              ) : (
                <NextStepTitle
                  step={step}
                  here={here}
                  inStage={!here && samePart && target === stage}
                  partName={shownName}
                  samePart={samePart}
                />
              )}
            </p>
            {!done && (
              <p
                id="next-step-detail"
                data-testid="next-step-detail"
                className={`text-[15px] text-ink-2 max-sm:text-sm ${open ? '' : 'max-sm:sr-only'}`}
              >
                {after?.step.detail ?? step.detail}
              </p>
            )}
            {/* 3 行目: そこへ行くボタン. 行き先にいるときは, ボタンの代わりに今の画面ですることを示す */}
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
              {here && !done && (
                <p data-testid="next-step-here" className="py-1 text-[13px] text-ink-3">
                  この画面です
                  <span aria-hidden> ↓</span>
                </p>
              )}
              {!here && target !== null && after === null && (
                <a
                  ref={goRef}
                  href={stagePathUrl(target, path, project, shownPart ?? part)}
                  onClick={click}
                  aria-label={stepButtonName(step, parts)}
                  className={STEP_BUTTON}
                >
                  {step.label}
                </a>
              )}
              {/* 結論を見ている間も, 見終えた後の行き先を出す (結論の画面で行き止まりにしないため) */}
              {answer !== null && (here || after !== null) && (
                <a
                  ref={after === null ? undefined : goRef}
                  href={answer.href}
                  onClick={(event) => plainClick(event, answer.open)}
                  data-testid="answer-step"
                  className={STEP_BUTTON}
                >
                  {answer.step.label}
                </a>
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}

/**
 * ML-Studio の画面. 上に共通のバー (名前, 問題の欄, 段階の並び, ライトモードとダークモードの切り替え),
 * その下にホーム, 問題のページ, 答えと次の問いを決める画面, テーマの画面, 経路の頭で選んだ段階の
 * ルートの部品のどれかを置く
 */
export function Shell() {
  const {
    location,
    go,
    changeProject,
    openOverview,
    goHome,
    openAnswer,
    openStart,
    openTheme,
    openStage,
    changePart,
  } = useStageLocation()
  const projects = useProjects()
  const [project, selectInBar, acceptProject] = useSelectedProject(
    projects,
    location.project,
    changeProject,
  )
  // 問題を選んでいない画面 (ホームと, 問いから始める画面と, いくつもの問題をまとめるテーマの画面)
  const outside = location.home || location.start || location.theme !== null
  // 段階のアプリの画面を開いているか
  const onStage = !outside && !location.overview && !location.answer
  // 問題を選んでいない画面の問題の欄で選んだときは, その問題の問題のページを開く
  const selectProject = (next: string | null) => {
    if (outside) {
      if (next !== null) openOverview(next)
      return
    }
    selectInBar(next)
  }
  const [theme, toggleTheme] = useTheme()
  // つないでいるスマホの欄 (--mobile の起動だけ. 欄を閉じたら開いたボタンに focus を戻す)
  const devices = useMobileDevices()
  const [devicesOpen, setDevicesOpen] = useState(false)
  const devicesButton = useRef<HTMLButtonElement>(null)
  const showDevices = devices.available && devicesOpen
  const closeDevices = useCallback(() => {
    setDevicesOpen(false)
    devicesButton.current?.focus()
  }, [])
  const StageApp = STAGE_APPS[location.stage]
  // 一覧を読めるまでと, 一覧に無い問題 (消されたか, 読めなかった) を選んでいるときは,
  // 問題を選んでいない扱いにする (進みを読まず, 目印を出さない)
  const listed =
    project !== null && projects.loaded && projects.items.some((item) => item.id === project)
  const parts = projects.items.find((item) => item.id === project)?.parts ?? []
  // 次にすることは, 問題のページと同じ値と規則で段をまたいで選ぶ. 問題のページでは
  // ページの中に出すので読まない
  const [view, reloadView, viewSettled] = useOverviewView(
    listed && !location.overview ? project : null,
    // 答えを確定する画面から同じ問題の画面へ移ったときも読み直す (答えたかどうかが替わるため)
    location.answer ? 'answer' : location.stage,
  )
  // 問題のページを開いている間は, ページが読んだ同じ値を受け取る (段階の並びで薄く出す段階を決めるため.
  // 同じ値を 2 度読まない)
  const [pageView, setPageView] = useState<{ project: string; view: Overview | null } | null>(null)
  const onPageView = useCallback(
    (value: Overview | null) => {
      if (project !== null) setPageView({ project, view: value })
    },
    [project],
  )
  // 学習の前に, 問題のデータに入っている評価用の行を除けるようにする (問題のページは自分で確かめる)
  const onRowsTaken = useCallback(() => {
    rewindData()
    reloadView()
  }, [reloadView])
  const held = useHeldRows(view, `${location.key}\u0000${project}`, onRowsTaken)
  const barView = location.overview ? (pageView?.project === project ? pageView.view : null) : view
  // 次にすることの値を読み終えたか (読めなかったときも読み終えたとする)
  const barSettled = location.overview ? pageView?.project === project : viewSettled
  // 段に分けた問題で開いている段は URL の `part` を正にする.
  // URL に段が無いか問題に無い段のときは, 次にすることの段にする. 次にすることが無いか推論の段階なら
  // 1 段目にする. 決めた段は履歴を増やさずに URL に入れる (下の useEffect)
  const parted = listed && parts.length > 1
  const urlPart =
    parted && location.part !== null && parts.includes(location.part) ? location.part : null
  // 段を決めるまで (問題の一覧と次にすることを読むまで) は, 段階の画面を出さない (違う段の部品が
  // API を呼ばないため. 一覧を読めなかったときは待たない)
  const listPending = project !== null && !projects.loaded && projects.error === null
  const partPending = listPending || (parted && urlPart === null && !barSettled)
  const guessStep = barView !== null && urlPart === null ? overviewStepOf(barView, null) : null
  const guessPart = stepPartOf(guessStep)
  // 合わせる段 (問題の設定の段階で次にすることの段が替わったときと, 推論の結果を開いたとき) と,
  // 決めたときの URL を替えた回数. URL を置き換えるまでの描画でも, 先にこの段で描く. URL が替われば
  // (同じ URL へ移ったときも) URL の段を使う
  const [followedPart, setFollowedPart] = useState<{
    project: string
    part: string
    moves: number
  } | null>(null)
  const followed =
    followedPart !== null &&
    followedPart.project === project &&
    followedPart.moves === location.moves &&
    parts.includes(followedPart.part)
      ? followedPart.part
      : null
  const part = !parted
    ? null
    : (followed ??
      urlPart ??
      (guessPart !== null && parts.includes(guessPart) ? guessPart : (parts[0] ?? null)))
  const step = listed && view !== null ? overviewStepOf(view, part) : null
  // 段階の並びの進み (開いている段) も同じ値から出す. 段階の進みの API を別に読まない (段階を移った
  // ときと部品が進捗を通知したときに, 同じ進みを 2 回読まないため)
  const progress = listed ? stageProgressOf(barView, part) : EMPTY
  // 段階の並びは開いている段の進みなので, 次にすることが別の段の段階なら目立たせない
  const stepPart = stepPartOf(step)
  const next = step?.marked && (stepPart === null || stepPart === part) ? step.stage : null
  // 古い段階より後ろの済みの段階は薄く出す (判定は問題のページと同じ関数)
  const afterStale = (key: StageKey) => isDimmedDone(progress, key, barView)
  // 問題の設定の段階にいる間に, 次にすることが指す段か段階が替わり, 別の段を指すようになったら, 段の欄も
  // その段に合わせる (読み方を変えた直後に, 次にすることは 2 段目「傘」の話なのに, 段階の並びが 1 段目の
  // 済み・古いの表示を出さないため). 比べるのは段と段階だけにする (題と本文は「動いています。」の後ろの
  // 進みのように替わりやすく, 替わるたびに合わせると, 使う人が欄で選んだ段を引き戻すため). 開いた直後と,
  // 使う人が欄で段を選び直した後は, 段か段階が替わるまで触らない. 問題の設定の段階の画面は段を替えても
  // 作り直さないので, 答えている途中の状態は消えない. 他の段階の画面は段を替えると作り直すので, 見ている
  // 画面を替えないよう合わせない
  const stepKey = step === null ? null : `${stepPart ?? ''}\u0000${step.stage ?? ''}`
  // 最後に見た次にすることと, 合わせた段 (描く間に比べて替える. 合わせた段は描いた後に残す)
  const [seenStep, setSeenStep] = useState<{
    project: string
    key: string
    parted: boolean
  } | null>(null)
  const onProblemStage = onStage && location.stage === 'problem'
  if (
    project !== null &&
    stepKey !== null &&
    (seenStep?.project !== project || seenStep.key !== stepKey)
  ) {
    // 前に見た値が段が 1 つの問題の値だったときは合わせない. 段を足した直後に次にすることが段を指す
    // ようになっても, 別の段へ移ったのではないため. 段の欄で選び直した段を, 遅れて届いた値で戻さない
    const follow =
      seenStep?.project === project &&
      seenStep.parted &&
      onProblemStage &&
      stepPart !== null &&
      stepPart !== part
    // 指す段がまだ段の並びに無い (問題の一覧が次にすることより遅れて届く) 間は, 見たことにしない.
    // 段の並びが届いたときに合わせるため
    if (!follow || parts.includes(stepPart)) {
      setSeenStep({ project, key: stepKey, parted: (view?.parts.length ?? 0) > 0 })
      if (follow) setFollowedPart({ project, part: stepPart, moves: location.moves })
    }
  }
  // 推論の段階で結果の画面を開いたら, 段の欄をその結果が答えを出す段に合わせる.
  // 結果の URL を直接開いたときに 2 段目の結果なのに 1 段目を出すと, どの段の結果か分からなくなる.
  // 段階の並びから違う段の画面へ移ることもある.
  // 合わせるのは, その URL に初めて来たときの 1 回だけにする. 次の URL は合わせない URL に入れる.
  // - 合わせた URL
  // - 使う人が段の欄を触った URL
  // - ブラウザの戻る, 進むで移った, 段の入った URL (URL の段を使うため)
  // A → B → A と移ったときに, A で選び直した段を引き戻さないため. URL は `part` を外した形で比べる
  // (段の欄で段を替えると URL の `part` が替わるため).
  // 問題のページの API が返す結果の一覧に結果が無い間は合わせない. 一覧が届く前に欄を触ったら,
  // 届いた後も引き戻さない
  const resultPart =
    view !== null && onStage && location.stage === 'infer'
      ? (view.results?.items.find(
          (item) => item.path !== null && isSamePlace(location.href, 'infer', item.path),
        )?.answerPart ?? null)
      : null
  // 合わせない URL の集まり. 開いた URL に段があれば, 開いた URL も入れる.
  // 再読み込みと新しいタブで, URL の段を残すため
  const [settledHrefs, setSettledHrefs] = useState<ReadonlySet<string>>(() =>
    partFromSearch(window.location.search) !== null
      ? new Set([hrefWithoutPart(currentHref())])
      : new Set(),
  )
  const hrefKey = hrefWithoutPart(location.href)
  const settleHref = useCallback(
    (href: string) => {
      setSettledHrefs((prev) => (prev.has(href) ? prev : new Set(prev).add(href)))
    },
    [setSettledHrefs],
  )
  const unsettleHref = useCallback(
    (href: string) => {
      setSettledHrefs((prev) => {
        if (!prev.has(href)) return prev
        const next = new Set(prev)
        next.delete(href)
        return next
      })
    },
    [setSettledHrefs],
  )
  if (
    project !== null &&
    resultPart !== null &&
    parts.includes(resultPart) &&
    !settledHrefs.has(hrefKey)
  ) {
    setSettledHrefs(new Set(settledHrefs).add(hrefKey))
    if (resultPart !== part) setFollowedPart({ project, part: resultPart, moves: location.moves })
  }
  // 決めた段と合わせた段を, 履歴を増やさずに URL に入れる. 段が 1 つの問題では `part` を外す.
  // 段を決めるまでと, 問題が一覧に無い間は触らない
  const settlePart = listed && !partPending && !location.answer
  useEffect(() => {
    if (!settlePart) return
    if (location.part !== part) changePart(part, 'replace')
  }, [settlePart, location.part, part, changePart])
  // 部品が進捗を通知したら, 段階の並びと次にすることの値 (同じ 1 つの値) を読み直す
  const reloadAll = reloadView
  // 部品には段階と段階の中の行き先を受け取る形で渡す (モデルの作成・選定の段階の戻るボタンが, 答える問いの節を
  // 開くため). 行き先は go が段階ごとに確かめてから使う
  const goStage = useCallback((key: StageKey, path?: string) => go(key, path ?? null), [go])
  const nextStage = nextRequiredStage(progress, location.stage)
  // チュートリアルの欄 (開いたら章の題に, 閉じたらバーのボタンに focus を移す)
  const tutorial = useTutorial()
  const wide = useWide()
  const tutorialButton = useRef<HTMLButtonElement>(null)
  const tutorialHeading = useRef<HTMLHeadingElement>(null)
  const focusTutorial = useRef(false)
  const tutorialShown = tutorial.open && (wide || !tutorial.collapsed)
  // 広い幅で開いた後に窓を重ねる幅まで狭めたら畳む (開いたままの欄が段階の画面を覆わないため)
  const { setCollapsed: setTutorialCollapsed } = tutorial
  useEffect(() => {
    setTutorialCollapsed(!wide)
  }, [wide, setTutorialCollapsed])
  useEffect(() => {
    if (!focusTutorial.current || !tutorialShown) return
    focusTutorial.current = false
    tutorialHeading.current?.focus()
  }, [tutorialShown])
  const { show: openTutorial, hide: closeTutorial } = tutorial
  const showTutorial = useCallback(
    (chapter?: number) => {
      focusTutorial.current = true
      openTutorial(chapter)
    },
    [openTutorial],
  )
  const hideTutorial = useCallback(() => {
    closeTutorial()
    tutorialButton.current?.focus()
  }, [closeTutorial])
  // 画面の案内. 欄を開いている章に台本があれば出せる. 章を替えるか欄を閉じたらやめる
  const guideChapter = tutorial.open ? CHAPTERS[tutorial.chapter - 1] : undefined
  const guideSteps = guideChapter === undefined ? null : guideFor(guideChapter.number)
  const guide = useGuide(guideSteps)
  // 案内を始めたら, 重ねる幅では欄を畳む (欄が光らせる所を覆わず, 後ろの画面に inert を付けないため)
  const { start: startGuide } = guide
  const beginGuide = useCallback(() => {
    if (!wide) setTutorialCollapsed(true)
    startGuide()
  }, [wide, setTutorialCollapsed, startGuide])
  // 章が画面でする章なら, 今の画面がその段階と段かを見る. 段の名前は使う人が決めるので順で引き,
  // 段に分けていない問題と, 段が足りない問題では段を見ない
  const place = CHAPTERS[tutorial.chapter - 1]?.place ?? null
  const placePart =
    place?.part != null && project !== null && parts.length > place.part
      ? (parts[place.part] ?? null)
      : null
  const atPlace =
    place === null ||
    (project === null
      ? onStage && location.stage === 'problem'
      : onStage && location.stage === place.stage && (placePart === null || part === placePart))
  // ホームでは, 問題の設定の段階の章は問題を作りに行けるが, 他の段階の章は問題を開いてから進める
  // (ホームの一覧から問題を開くと問題のページが出るため, 問題を選ばずに段階を開くボタンは出さない)
  const homeNeedsProblem = outside && place !== null && place.stage !== 'problem'
  const placeText =
    place === null || atPlace
      ? null
      : homeNeedsProblem
        ? `この章は「${labelOf(place.stage)}」の段階でする。まず問題の一覧から問題を開く。`
        : outside
          ? `この章は「${labelOf(place.stage)}」の段階でする。`
          : project === null
            ? `この章は「${labelOf(place.stage)}」の段階でする。まず問題の設定の段階で問題を選ぶ。`
            : `この章は「${labelOf(place.stage)}」の段階${placePart === null || place.part === null ? '' : ` (${place.part + 1} 段目) `}でする。`
  // 「この画面を開く」. 問題を選んでいなければ問題の設定の段階を開く (問題を作る章より前は問題が無いため).
  // 段は行き先の段を URL に入れて開く
  const openPlace = () => {
    if (place === null) return
    if (project === null) {
      go('problem')
      return
    }
    // 段を替えるときは, 次にすることのボタンと同じに履歴を増やす (戻るで前の段に戻すため)
    openWithPart(place.stage, null, placePart)
  }
  // 問題のページから段と段階を開く. 行き先の段を URL に入れて開く
  // 問題のページで問題の欄を「-」にしたときは, 問題の一覧のあるホームへ移す
  // (問題のページは問題が無いと出せないため). 問題を外した履歴を置き換え, 戻るで問題のページに
  // 戻れるようにする (問題の無い問題のページの履歴を残さない)
  const leaveOverview = (location.overview || location.answer) && project === null
  useEffect(() => {
    if (leaveOverview) goHome('replace')
  }, [leaveOverview, goHome])
  // 次にすることのバーのボタンも同じに, 行き先の段を URL に入れて開く. 段を替える移動は履歴を増やす
  // (戻るで前の段に戻すため)
  const openWithPart: OverviewOpen = (key, path, name) => {
    if (project === null || name === null || name === part || !parts.includes(name)) {
      go(key, path, 'push', part ?? undefined)
      return
    }
    go(key, path, 'push', name)
  }
  // 段の欄を出すか (答えは問題に 1 つなので, 答えを決める画面では出さない)
  const showParts = project !== null && part !== null && !location.answer
  // 答えと次の問いについてすることと, その行き先 (問題のページと次にすることのバーで同じにする)
  const answerTarget = (value: Overview | null): AnswerTarget | null => {
    const target = value === null ? null : answerStepOf(value, overviewStepOf(value, part))
    if (value === null || target === null) return null
    const { theme } = value
    const next = theme?.next?.problem ?? null
    if (target.to === 'problem' && next !== null)
      return { step: target, href: overviewUrl(next), open: () => openOverview(next) }
    if (target.to === 'theme' && theme !== null)
      return { step: target, href: themeUrl(theme.id), open: () => openTheme(theme.id) }
    return { step: target, href: answerUrl(value.id), open: () => openAnswer(value.id) }
  }
  // 答えを決めるために 2 つのモデルを見比べている間は, 次にすることの代わりに, 答えを決める画面への
  // 戻り道を出す (見比べ終えた後に, 答えを決める画面を探さずに済むように)
  const comparing =
    onStage &&
    location.stage === 'infer' &&
    isSidesPath(location.href.slice(stageBase('infer').length)) &&
    view !== null &&
    view.theme !== null
  // 次の問いの問題を作ったら, 欄に足してから (欄に名前が出るように) 問題の設定の段階を開く. もう答えられる問題
  // (選んだモデルを作り直さずに使う問題) では, 答えの画面を開く
  const openMade = (made: string) => projects.include(made, () => openStage('problem', made))
  const openMadeAnswer = (made: string) => projects.include(made, () => openAnswer(made))
  // ブラウザの戻る, 進むで段の入った URL に来たら, URL の段を使い, 結果の段には合わせない.
  // 段の無い URL では, 合わせない URL から外し, もう一度結果の段に合わせる (前の画面の段のまま,
  // 別の段の結果を見せないため). ML-Studio が段階の中の行き先へ移るときに送る popstate は除く
  // (次にすることのボタンで結果を開いたときは, 結果の段に合わせるため)
  useEffect(() => {
    const onPopState = () => {
      if (isOwnPopState()) return
      const key = hrefWithoutPart(currentHref())
      if (partFromSearch(window.location.search) === null) unsettleHref(key)
      else settleHref(key)
    }
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [settleHref, unsettleHref])
  return (
    <div className="flex h-full flex-col">
      <a
        href="#stage"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:rounded focus:bg-surface focus:px-3 focus:py-2"
      >
        {!onStage && !location.overview
          ? '本文へ移る'
          : location.overview
            ? '問題のページへ移る'
            : '段階の画面へ移る'}
      </a>
      <header
        className={`flex shrink-0 flex-wrap items-center gap-x-5 gap-y-3 px-4 py-3 max-sm:gap-x-1.5 max-sm:gap-y-1.5 max-sm:py-2 sm:px-6 xl:flex-nowrap xl:gap-x-2.5 ${BAR.header}`}
      >
        {/* アプリの名前はホームへのリンク (どの画面からも問題の一覧に戻れるようにするため) */}
        <a
          href={HOME_PATH}
          onClick={(event) => plainClick(event, () => goHome())}
          aria-current={location.home ? 'page' : undefined}
          title="ホーム (問題の一覧)"
          className={`flex shrink-0 items-center gap-1.5 rounded-md px-1 max-sm:gap-1 max-sm:px-0.5 ${BAR.hover} ${BAR.focus}`}
        >
          {/* 家の絵で, ここを押すとホームに戻れると分かるようにする.
              スマホの幅では家の絵だけにして, 1 行目に問題の欄の幅を残す */}
          <House size={18} aria-hidden className="shrink-0 max-sm:size-5" />
          {/* 名前はロゴの絵で出す (バーは暗い地なので暗い背景用).
              高さはバーの行より 8px 高い 40px にし, 上下の余白に 4px ずつはみ出して, バーの高さを変えない.
              読み上げの名前は「ML-Studio」の文字で持つ */}
          <img
            src={studioLogo}
            alt=""
            width={107}
            height={40}
            className="-my-1 h-10 w-auto shrink-0 max-sm:hidden"
          />
          <span className="sr-only">ML-Studio</span>
        </a>
        <PartedFields parted={showParts}>
          <ProjectSelect
            items={projects.items}
            loaded={projects.loaded}
            error={projects.error}
            project={project}
            parted={showParts}
            onSelect={selectProject}
          />
          {showParts && part !== null && (
            <PartSelect
              parts={parts}
              part={part}
              onSelect={(name) => {
                // 欄で替えた段は履歴を増やして URL に入れる (戻るで前の段に戻すため).
                // 推論の結果の画面でも, 欄で選んだ段を結果の段に引き戻さない
                settleHref(hrefKey)
                changePart(name, 'push')
              }}
            />
          )}
        </PartedFields>
        {project !== null && (
          <a
            href={overviewUrl(project, part)}
            onClick={(event) => plainClick(event, () => openOverview())}
            aria-current={location.overview ? 'page' : undefined}
            title="問題のページ"
            className={`flex h-8 shrink-0 items-center rounded-md px-1.5 text-[13px] min-[1536px]:px-2.5 ${location.overview ? BAR.active : `${BAR.muted} ${BAR.hover}`} ${BAR.focus}`}
          >
            {/* 1536px より狭い画面では絵だけにして, 段階の並びと問題の欄の幅を残す (名前は読み上げとホバーで出す) */}
            <ClipboardList size={18} aria-hidden className="min-[1536px]:hidden" />
            <span className="max-[1536px]:sr-only">問題のページ</span>
          </a>
        )}
        {/* 問題のページのリンクと段階の並びの間の区切り (リンクが 6 つ目の段階に見えないようにするため).
            1536px より狭い画面では, 段階の並びの幅を残すため出さない (リンクが絵だけになり, 段階と見分けられる) */}
        {!outside && project !== null && (
          <span aria-hidden className="h-5 w-px shrink-0 bg-[#59636e] max-[1536px]:hidden" />
        )}
        {/* ホームとテーマの画面では段階の並びを出さない (段階は問題を開いてから進むため) */}
        {!outside && (
          <StageNav
            stage={onStage ? location.stage : null}
            project={project}
            part={part}
            progress={progress}
            next={next}
            afterStale={afterStale}
            result={listed ? resultMarkOf(barView) : null}
            onGo={go}
          />
        )}
        {/* 右にスマホのボタンとライトモードとダークモードの切り替え (段階の並びが折り返しても右上に残す) */}
        <div className="ml-auto flex shrink-0 items-center gap-2 max-sm:gap-0.5">
          <button
            type="button"
            ref={tutorialButton}
            onClick={() => (tutorialShown ? hideTutorial() : showTutorial())}
            aria-expanded={tutorialShown}
            aria-controls={tutorialShown ? 'tutorial-panel' : undefined}
            title="チュートリアル"
            className={`flex h-8 items-center gap-1.5 rounded-md border border-[#59636e] px-3 text-[13px] max-sm:px-1.5 text-[var(--header-text,#ffffff)] dark:border-[#3d444d] dark:text-[var(--header-text,#f0f6fc)] ${BAR.hover} ${BAR.focus} ${tutorialShown ? BAR.active : ''}`}
          >
            <BookOpen size={16} aria-hidden />
            {/* 1400px より狭い画面では絵だけにして, 段階の並びを 1 行に収める */}
            <span className="sr-only min-[1400px]:not-sr-only">チュートリアル</span>
          </button>
          {devices.available && (
            <MobileDevicesButton
              count={devices.items.length}
              open={showDevices}
              onToggle={() => {
                // 開くたびに一覧を読み直す (スマホのつなぎ直しや使った時刻を反映するため)
                if (!devicesOpen) devices.reload()
                setDevicesOpen(!devicesOpen)
              }}
              buttonRef={devicesButton}
            />
          )}
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'ライトモードにする' : 'ダークモードにする'}
            className={`rounded-md p-1.5 ${BAR.muted} ${BAR.hover} ${BAR.focus}`}
          >
            {theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}
          </button>
        </div>
      </header>
      {showDevices && <MobileDevicesPanel devices={devices} onClose={closeDevices} />}
      {/* 段階の画面の右にチュートリアルの欄. 狭い画面では欄を段階の画面の上に重ねる */}
      <div className="relative flex min-h-0 flex-1">
        {/* 重ねている間は, 後ろの次にすることのバーと段階の画面を操作と読み上げから外す (inert) */}
        <div className="flex min-w-0 flex-1 flex-col" inert={tutorialShown && !wide}>
          {/* 問題のページでは次にすることをページの中に出すので, バーを出さない. 答えを決める画面とテーマの
              画面も, 次に押すものを画面の中に出す */}
          {comparing && project !== null && (
            <SidesStep
              project={project}
              onOpenAnswer={openAnswer}
              className="shrink-0 border-b px-4 py-3 sm:px-6"
            />
          )}
          {step &&
            onStage &&
            !comparing &&
            (held.found !== null && held.found.rows > 0 ? (
              <HeldRowsStep
                held={held}
                rows={held.found}
                className="shrink-0 border-b px-4 py-3 sm:px-6"
              />
            ) : (
              <NextStepBar
                step={step}
                stage={location.stage}
                part={part}
                parts={view?.parts ?? parts}
                href={location.href}
                project={project}
                answer={answerTarget(view)}
                onGo={openWithPart}
              />
            ))}
          {onStage && (
            <HeldRowsNote
              held={held}
              className="shrink-0 border-b border-line bg-surface px-4 py-2 sm:px-6"
            />
          )}
          {/* relative + overflow-clip: 段階の中の位置を決めた (absolute) 見えない要素 (sr-only の欄の名前など) が,
              段階の中の画面のスクロールの枠を抜けて ページ全体のスクロールを作らないよう, 段階の枠で受ける */}
          <div
            id="stage"
            tabIndex={-1}
            className="relative min-h-0 flex-1 overflow-clip outline-none"
          >
            {location.home ? (
              <HomePage
                key={location.key}
                onOpenProblem={openOverview}
                onOpenProblemStage={(id) => openStage('problem', id)}
                onOpenTutorial={showTutorial}
                onOpenStart={openStart}
                onOpenTheme={openTheme}
                tutorialOpen={tutorialShown}
                // 消した問題を上部のバーの問題の欄からも外す
                onDeleted={projects.reload}
              />
            ) : location.overview ? (
              project !== null && (
                <OverviewPage
                  key={location.key}
                  project={project}
                  openPart={part}
                  answerTarget={answerTarget}
                  onOpenTheme={openTheme}
                  onOpen={openWithPart}
                  onLeave={() => selectProject(null)}
                  onView={onPageView}
                />
              )
            ) : location.answer ? (
              project !== null && (
                <AnswerPage
                  key={`${location.key}\u0000${project}`}
                  project={project}
                  onOpenStage={go}
                  onOpenProblem={openOverview}
                  onOpenTheme={openTheme}
                  onOpenAnswer={openMadeAnswer}
                  onNext={openMade}
                  onLeave={() => selectProject(null)}
                />
              )
            ) : location.start ? (
              <StartPage
                key={location.key}
                // 始めた後に戻るを押したとき, 空の欄でなくホームへ戻るようにする
                onStarted={(theme) => openTheme(theme, 'replace')}
                onLeave={() => goHome()}
              />
            ) : location.theme !== null ? (
              <ThemePage
                key={location.key}
                id={location.theme}
                onOpenProblem={openOverview}
                onOpenAnswer={openAnswer}
                onOpenStage={openStage}
                onMade={openMade}
                onLeave={() => goHome()}
              />
            ) : (
              <>
                {/* 段階を移ると境界も作り直し, 前の段階のエラーを残さない. 段を替えたときも作り直す
                    (部品の中の読み込みのキャッシュを, 前の段の問題で残さないため).
                    問題の設定の段階は段を読まないので作り直さない (段を足した直後に, 答えている途中の状態を消さないため).
                    推論の段階も段を読まないので作り直さない (結果の画面で段の欄を結果の段に合わせたときに,
                    開いた欄や書きかけの名前を消さないため) */}
                {/* 段を決めるまでは段階の画面を出さない (違う段の部品が, その段の API を呼ばないため).
                    問題の設定の段階は段で作り直さないので待たない */}
                {partPending && location.stage !== 'problem' ? (
                  <StageLoading />
                ) : (
                  <StageBoundary
                    key={[
                      location.key,
                      ...(part === null ||
                      location.stage === 'problem' ||
                      location.stage === 'infer'
                        ? []
                        : [part]),
                      // データを替えた後は, 前のデータを出したままにしないよう作り直す
                      held.times,
                    ].join('\u0000')}
                  >
                    <Suspense fallback={<StageLoading />}>
                      <StageApp
                        basename={stageBase(location.stage)}
                        apiBase={stageApiBase(location.stage)}
                        problemApiBase={stageApiBase('problem')}
                        project={project}
                        part={part}
                        onProjectChange={acceptProject}
                        onProjectsChange={projects.reload}
                        onProgressChange={reloadAll}
                        onStageChange={goStage}
                        nextStage={nextStage}
                        embedded
                      />
                    </Suspense>
                  </StageBoundary>
                )}
              </>
            )}
          </div>
        </div>
        {tutorial.open && (
          <TutorialPanel
            chapter={tutorial.chapter}
            wide={wide}
            collapsed={tutorial.collapsed}
            place={placeText}
            placeButton={
              homeNeedsProblem ? null : project === null ? '問題の設定を開く' : 'この画面を開く'
            }
            onCollapse={tutorial.setCollapsed}
            onChapter={tutorial.goChapter}
            onClose={hideTutorial}
            onOpenPlace={openPlace}
            headingRef={tutorialHeading}
            guide={{
              available: guide.available,
              active: guide.active,
              panelStep: guide.step?.panelStep ?? null,
              reached:
                guide.active && guideSteps !== null
                  ? reachedPanelStep(guideSteps, guide.index)
                  : null,
              reading: isReadingGuide(guideSteps),
              outline: isOutlineGuide(guideSteps),
              onStart: beginGuide,
            }}
          />
        )}
        <Spotlight guide={guide} />
      </div>
    </div>
  )
}
