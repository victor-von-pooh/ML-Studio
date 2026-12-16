import { BookOpen, ChevronRight, LoaderCircle, Plus, TriangleAlert } from 'lucide-react'
import { useId } from 'react'
import type { ReactNode } from 'react'

import { Emil } from './Emil'
import { plainClick } from './lib/click'
import { NO_STEP, homeStepOf, staleCount, useHomeList } from './lib/home'
import { formatTime, partNameOf, type Overview } from './lib/overview'
import { useStudioVersion } from './lib/version'
import { overviewUrl, stageUrl } from './stages'

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

/** 塗りのボタン (`primary`. 1 つの画面に 1 つ) と, 枠のボタン (`secondary`) */
const PRIMARY = `inline-flex items-center gap-2 rounded-md border border-primary-border bg-primary-bg px-4 py-2 text-[15px] font-bold text-primary-text hover:brightness-110 ${FOCUS}`
const SECONDARY = `inline-flex items-center gap-2 rounded-md border border-line bg-surface px-4 py-2 text-[15px] font-medium text-ink hover:bg-surface-2 ${FOCUS}`

/** ホームから開く先 */
export interface HomeActions {
  /** 問題のページを開く */
  onOpenProblem: (project: string) => void
  /** 問題の設定の段階を開く (問題を決めずに開くなら null. 読めない問題を直すときは問題を渡す) */
  onOpenProblemStage: (project: string | null) => void
  /** チュートリアルの欄を開く (章を省けば, 前に読んでいた章から) */
  onOpenTutorial: (chapter?: number) => void
}

/** 「新しい問題を作る」のボタン (問題を作る画面は問題の設定の段階が持つ) */
function CreateButton({
  onOpenProblemStage,
  className,
}: {
  onOpenProblemStage: HomeActions['onOpenProblemStage']
  className: string
}) {
  return (
    <a
      href={stageUrl('problem', null)}
      onClick={(event) => plainClick(event, () => onOpenProblemStage(null))}
      className={className}
    >
      <Plus size={16} aria-hidden />
      新しい問題を作る
    </a>
  )
}

/** 入口の文 (このアプリでできることと, 初めての人がすること) */
const WELCOME = [
  'ML-Studio では、解きたい問題を決めて、データの分析から推論までを進めます。コードは書かず、画面の操作だけで進められます。',
  '初めてなら、まずチュートリアルで流れを覚えてください。',
]

/** 入口の始め方のカード (何から始めるかの 1 行と, そこへ進むボタン) */
function StartCard({
  title,
  text,
  children,
}: {
  title: string
  text: string
  children: ReactNode
}) {
  const id = useId()
  return (
    <section
      aria-labelledby={id}
      data-testid="home-start"
      className="flex flex-col items-start gap-2 rounded-lg border border-line bg-bg p-4"
    >
      <h2 id={id} className="text-[17px] font-bold">
        {title}
      </h2>
      <p className="text-[15px] text-ink-2">{text}</p>
      {/* 文の長さが違っても, 横に並べた 2 枚のボタンの高さをそろえる */}
      <div className="mt-auto pt-2">{children}</div>
    </section>
  )
}

/**
 * 問題が 1 つも無いときの, 初めての人への入口. `tutorialOpen` はチュートリアルの欄が見えているか
 * (見えている間は, 欄の中の緑のボタンが次に押すものなので, 「チュートリアルで始める」を枠のボタンにする)
 */
function Welcome({
  onOpenProblemStage,
  onOpenTutorial,
  tutorialOpen,
}: HomeActions & { tutorialOpen: boolean }) {
  return (
    <section
      aria-labelledby="home-welcome"
      className="mx-auto flex w-full max-w-[720px] flex-col gap-4 rounded-xl border border-line bg-surface px-5 py-6 sm:px-6 sm:py-8"
    >
      {/* これから高い枝の実を取りに行く最初の場面なので, 実を見上げるエミルを見出しの左に置く */}
      {/* 狭い画面で見出しの途中で折り返さないよう, 入らなければエミルの下に見出しを回す */}
      <div className="flex flex-wrap items-end gap-x-3 gap-y-1">
        <Emil pose="look-up" className="h-12 sm:h-16" />
        <h1 id="home-welcome" className="text-[24px] leading-tight font-bold sm:text-[28px]">
          ML-Studio へようこそ
        </h1>
      </div>
      <div className="flex flex-col gap-2 text-base text-ink">
        <p>{WELCOME[0]}</p>
        <p>{WELCOME[1]}</p>
      </div>
      {/* 2 つの始め方の違いを, ボタンの色でなく文で分かるようにする. 幅が狭いときは縦に並べる */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <StartCard
          title="傘の課題で流れを覚える"
          text="気象庁のデータで、「3 日後に折り畳み傘を持っていくべきか」を最後まで解きます。"
        >
          {/* 塗りの緑は 1 つの画面に 1 つだけ. チュートリアルを始めた後は欄の緑のボタンに譲る */}
          <button
            type="button"
            onClick={() => onOpenTutorial(1)}
            className={tutorialOpen ? SECONDARY : PRIMARY}
          >
            <BookOpen size={16} aria-hidden />
            チュートリアルで始める
          </button>
        </StartCard>
        <StartCard
          title="自分の課題で始める"
          text="解きたい問題に名前を付けて、問題の設定から始めます。"
        >
          <CreateButton onOpenProblemStage={onOpenProblemStage} className={SECONDARY} />
        </StartCard>
      </div>
    </section>
  )
}

/** 一覧の 1 行 (行のどこを押しても, 名前のリンクで開く) */
function ProblemRow({
  view,
  emil,
  onOpenProblem,
  onOpenProblemStage,
}: {
  view: Overview
  /** 次にすることを選べない文の横にエミルを置くか (画面に 1 つだけにするため, 一番上の行だけ) */
  emil: boolean
  onOpenProblem: HomeActions['onOpenProblem']
  onOpenProblemStage: HomeActions['onOpenProblemStage']
}) {
  const id = useId()
  // 名前のリンクの ::after で行の全体を覆い, 行を押しても開けるようにする. focus の枠も行の全体に出す
  const stretched =
    "after:absolute after:inset-0 after:rounded-xl after:content-[''] focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:outline-offset-2 focus-visible:after:outline-accent"
  const row = 'relative rounded-xl border border-line bg-surface px-5 py-4 hover:bg-surface-2'
  // 読めない問題は名前と「開けません」だけを出し, 直す手段のある問題の設定の段階を開く
  if (view.broken)
    return (
      <li className={row} data-testid="home-problem">
        <div className="flex items-center gap-3">
          <TriangleAlert size={16} className="shrink-0 text-critical-text" aria-hidden />
          <a
            href={stageUrl('problem', view.id)}
            onClick={(event) => plainClick(event, () => onOpenProblemStage(view.id))}
            aria-describedby={id}
            className={`min-w-0 text-[17px] font-bold break-words text-ink ${stretched}`}
          >
            {view.name}
          </a>
          <span id={id} className="text-[15px] text-critical-text">
            開けません (押すと問題の設定の段階で直せます)
          </span>
          <ChevronRight size={18} className="ml-auto shrink-0 text-ink-3" aria-hidden />
        </div>
      </li>
    )
  const step = homeStepOf(view)
  const stale = staleCount(view)
  const parted = view.parts.length > 1
  // 読み上げでも, 見えている段の数, 古い段階の数, 次にすること, 更新の時刻をリンクの説明として読む
  const described = [
    parted ? `${id}-parts` : null,
    stale > 0 ? `${id}-stale` : null,
    id,
    `${id}-time`,
  ]
    .filter((item) => item !== null)
    .join(' ')
  return (
    <li className={row} data-testid="home-problem">
      {/* 時刻は, 幅が広いときは行の右に出し, 狭いときは名前と次にすることの下に回す (名前を細い列に押し込まないため) */}
      <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1.5 sm:grid-cols-[minmax(0,1fr)_auto_auto]">
        <div className="col-start-1 row-start-1 flex min-w-0 flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <a
              href={overviewUrl(view.id)}
              onClick={(event) => plainClick(event, () => onOpenProblem(view.id))}
              aria-describedby={described}
              className={`min-w-0 text-[17px] font-bold break-words text-ink ${stretched}`}
            >
              {view.name}
            </a>
            {parted && (
              <span
                id={`${id}-parts`}
                className="rounded-full border border-line px-2.5 py-0.5 text-[13px] text-ink-2"
              >
                {`${view.parts.length} つの段に分けた問題`}
              </span>
            )}
            {/* 作り直しが要る問題を, 開かずに見つけられるようにする */}
            {stale > 0 && (
              <span
                id={`${id}-stale`}
                data-testid="home-stale"
                className="inline-flex items-center gap-1 rounded-full border border-label-warn-border bg-label-warn-bg px-2.5 py-0.5 text-[13px] font-semibold whitespace-nowrap text-label-warn-text"
              >
                {/* 古いの印は段階の並びと同じ三角 (「状態の印と色」の注意) */}
                <TriangleAlert size={14} className="shrink-0" aria-hidden data-shape="triangle" />
                {`古い段階 ${stale}`}
              </span>
            )}
          </div>
          <p id={id} data-testid="home-next" className="text-[15px] text-ink">
            {emil && step.text === NO_STEP && (
              <Emil pose="tilt" className="mr-2 inline-block h-8 align-middle" />
            )}
            <span className="mr-2 text-[13px] font-bold text-next-label">次にすること</span>{' '}
            {/* 段の名前は, 次にすることのバーと同じ小さなラベルで文の前に出す (「: 」でつなぐと 1 文として読みにくいため) */}
            {step.part !== null && (
              <>
                <span data-testid="home-next-part" className="mr-2 text-[13px] text-ink-2">
                  {partNameOf(view.parts, step.part)}
                </span>{' '}
              </>
            )}
            {step.text}
          </p>
        </div>
        <span
          id={`${id}-time`}
          data-testid="home-time"
          className="col-start-1 row-start-2 text-[13px] text-ink-3 sm:col-start-2 sm:row-start-1"
        >
          {`更新 ${formatTime(view.updatedAt)}`}
        </span>
        <ChevronRight
          size={18}
          className="col-start-2 row-span-2 row-start-1 text-ink-3 sm:col-start-3 sm:row-span-1"
          aria-hidden
        />
      </div>
    </li>
  )
}

/** 一覧の上に出す見出しと操作 */
function ListHeader({ onOpenProblemStage, onOpenTutorial }: HomeActions) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <h1 className="text-[28px] leading-tight font-bold">問題の一覧</h1>
        <p className="mt-1 text-[15px] text-ink-2">
          問題を開くと、段ごとの進み具合と実験の結果が見られます。
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-4">
        {/* 2 回目からは一覧を先に見せ, チュートリアルへの入口も小さく残す */}
        <button
          type="button"
          onClick={() => onOpenTutorial()}
          className={`rounded text-[15px] text-accent-text underline-offset-2 hover:underline ${FOCUS}`}
        >
          チュートリアルを開く
        </button>
        {/* 一覧では自分の問題を探すのが主なので, 塗りでなく枠のボタンにする */}
        <CreateButton onOpenProblemStage={onOpenProblemStage} className={SECONDARY} />
      </div>
    </header>
  )
}

/** 読めないときの案内 */
function Notice({ children }: { children: ReactNode }) {
  return (
    <div
      role="alert"
      className="flex items-start gap-4 rounded-xl border border-line bg-surface p-5"
    >
      {/* 読めないことを知らせる文の左に, 首をかしげるエミルを置く */}
      <Emil pose="tilt" className="h-12" />
      <div className="flex flex-col items-start gap-3">{children}</div>
    </div>
  )
}

/**
 * ホーム (docs/DESIGN.md 12 の節). 問題の一覧と, それぞれの次にすることを出す. 問題が無いときは
 * 初めての人への入口を出す. 開くたびに一覧を読み直す. `tutorialOpen` はチュートリアルの欄が見えているか
 */
export function HomePage({
  tutorialOpen = false,
  ...actions
}: HomeActions & { tutorialOpen?: boolean }) {
  const [load, reload] = useHomeList()
  const version = useStudioVersion()
  // 次にすることを選べない行のうち, 一番上の行 (エミルを置く行)
  const firstStuck =
    load.status === 'ready'
      ? load.items.find((view) => !view.broken && homeStepOf(view).text === NO_STEP)?.id
      : undefined
  return (
    <div className="h-full overflow-auto bg-bg">
      <main className="mx-auto flex max-w-[1040px] flex-col gap-6 px-6 py-6">
        {load.status === 'loading' && (
          <div role="status" className="flex items-center gap-2 py-12 text-sm text-ink-2">
            <LoaderCircle
              size={16}
              className="animate-spin motion-reduce:animate-none"
              aria-hidden
            />
            問題の一覧を読み込んでいます。
          </div>
        )}
        {load.status === 'error' && (
          <Notice>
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
        {load.status === 'ready' && load.items.length === 0 && (
          <Welcome {...actions} tutorialOpen={tutorialOpen} />
        )}
        {load.status === 'ready' && load.items.length > 0 && (
          <>
            <ListHeader {...actions} />
            <ul aria-label="問題の一覧" className="flex flex-col gap-3">
              {load.items.map((view) => (
                <ProblemRow
                  key={view.id}
                  view={view}
                  emil={view.id === firstStuck}
                  onOpenProblem={actions.onOpenProblem}
                  onOpenProblemStage={actions.onOpenProblemStage}
                />
              ))}
            </ul>
          </>
        )}
      </main>
      {/* 動いている ML-Studio のバージョン (端末に出す文と同じ. 更新した後にどのバージョンで動いているかを確かめるため) */}
      {version !== null && (
        <footer className="mx-auto max-w-[1040px] px-6 pb-6 text-center text-xs text-ink-2">
          ML-Studio のバージョン: {version}
        </footer>
      )}
    </div>
  )
}
