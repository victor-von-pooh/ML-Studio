import {
  BookOpen,
  ChevronRight,
  CircleQuestionMark,
  Ellipsis,
  FolderGit2,
  LoaderCircle,
  Plus,
  TriangleAlert,
} from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import type { KeyboardEvent, ReactNode } from 'react'

import { DeleteProblemsDialog, type DeleteTarget } from './DeleteProblems'
import { Emil } from './Emil'
import { plainClick } from './lib/click'
import {
  NO_STEP,
  homeGroupsOf,
  homeStepOf,
  openThemeStep,
  staleCount,
  useHomeList,
  useOpenThemes,
} from './lib/home'
import { formatTime, partNameOf, type Overview, type ThemeLink } from './lib/overview'
import { PROJECT_KEY, readStorage, writeStorage } from './lib/storage'
import { orderOf, type Theme } from './lib/themes'
import { useStudioVersion } from './lib/version'
import { START_PATH, overviewUrl, stageUrl, themeUrl } from './stages'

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
  /** 問いから始める画面を開く */
  onOpenStart: () => void
  /** テーマの画面を開く */
  onOpenTheme: (theme: string) => void
  /** 問題を消した (消せた問題の識別子. 上部のバーの問題の欄を読み直すため) */
  onDeleted?: (ids: string[]) => void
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

/**
 * 「リポジトリから作る」のボタン. リポジトリの ml-studio フォルダから作る欄は問題の設定の段階の一覧に
 * あるので, 「新しい問題を作る」と同じく問題を選ばずに問題の設定の段階を開く
 */
function RepositoryButton({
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
      <FolderGit2 size={16} aria-hidden />
      リポジトリから作る
    </a>
  )
}

/** 「問いから始める」のボタン (問題を作らずに, 確かめたいことから始める) */
function StartButton({ onOpenStart }: Pick<HomeActions, 'onOpenStart'>) {
  return (
    <a href={START_PATH} onClick={(event) => plainClick(event, onOpenStart)} className={SECONDARY}>
      <CircleQuestionMark size={16} aria-hidden />
      問いから始める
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
  wide = false,
  children,
}: {
  title: string
  text: string
  /** 横に並べずに, 1 枚で幅いっぱいに出すか */
  wide?: boolean
  children: ReactNode
}) {
  const id = useId()
  return (
    <section
      aria-labelledby={id}
      data-testid="home-start"
      className={`flex flex-col items-start gap-2 rounded-lg border border-line bg-bg p-4 ${wide ? 'sm:col-span-2' : ''}`}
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
  onOpenStart,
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
      {/* 3 つの始め方の違いを, ボタンの色でなく文で分かるようにする. 幅が狭いときは縦に並べる */}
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
          text="解きたい問題に名前を付けて、問題の設定から始めます。リポジトリの ml-studio フォルダに書いた問題のファイルからも作れます。"
        >
          {/* 2 つの作り方はどちらも問題の設定の段階で作るので, 同じカードに枠のボタンで並べる */}
          <div className="flex flex-wrap gap-2">
            <CreateButton onOpenProblemStage={onOpenProblemStage} className={SECONDARY} />
            <RepositoryButton onOpenProblemStage={onOpenProblemStage} className={SECONDARY} />
          </div>
        </StartCard>
        <StartCard
          wide
          title="今どうなっているかを確かめる"
          text="何を予測するかが決まっていないときは、目指すことと、確かめたい問いから始めます。モデルを作らなくても答えを残せて、必要になったら問題を作れます。"
        >
          <StartButton onOpenStart={onOpenStart} />
        </StartCard>
      </div>
    </section>
  )
}

/**
 * 一覧の行の「⋯」のメニュー (たまにしか使わない操作をまとめる. 今は「消す」だけ). 押すか下の矢印で開き,
 * 開いたら最初の操作へ focus を移す. Esc, 外を押す, もう一度「⋯」を押す, Tab で離れる, のどれでも閉じる.
 * 選んだときは「⋯」に focus を戻してから操作を呼ぶ (ダイアログを閉じた後にここへ戻れるように)
 */
function RowMenu({ name, onDelete }: { name: string; onDelete: () => void }) {
  const [open, setOpen] = useState(false)
  const menuId = useId()
  const rootRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const itemRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    itemRef.current?.focus()
    // 外を押したら閉じる
    const outside = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [open])

  const closeToTrigger = () => {
    setOpen(false)
    triggerRef.current?.focus()
  }
  const keyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape' && open) {
      event.stopPropagation()
      closeToTrigger()
    } else if (event.key === 'Tab') setOpen(false)
  }
  return (
    <div ref={rootRef} className="relative z-10" onKeyDown={keyDown}>
      <button
        ref={triggerRef}
        type="button"
        aria-label={`「${name}」の操作`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        data-testid="home-menu"
        onClick={() => setOpen((value) => !value)}
        onKeyDown={(event) => {
          if (event.key === 'ArrowDown' && !open) {
            event.preventDefault()
            setOpen(true)
          }
        }}
        // 見た目は 32px 角, 押せる範囲は擬似要素で 44px 角に広げる (指でも押せるように)
        className={`relative flex size-8 items-center justify-center rounded-md text-ink-2 before:absolute before:-inset-1.5 before:content-[''] hover:bg-surface-2 hover:text-ink ${FOCUS}`}
      >
        <Ellipsis size={18} aria-hidden />
      </button>
      {open && (
        <div
          id={menuId}
          role="menu"
          aria-label={`「${name}」の操作`}
          className="absolute top-full right-0 mt-1 min-w-32 rounded-md border border-line bg-surface py-1 shadow-lg"
        >
          <button
            ref={itemRef}
            type="button"
            role="menuitem"
            onClick={() => {
              closeToTrigger()
              onDelete()
            }}
            className="block w-full px-4 py-1.5 text-left text-[15px] text-critical-text hover:bg-critical/10 focus-visible:bg-critical/10 focus-visible:outline-none"
          >
            消す
          </button>
        </div>
      )}
    </div>
  )
}

/** 一覧の 1 行 (行のどこを押しても, 名前のリンクで開く) */
function ProblemRow({
  view,
  emil,
  onOpenProblem,
  onOpenProblemStage,
  selecting,
  selected,
  onToggle,
  onDelete,
}: {
  view: Overview
  /** 次にすることを選べない文の横にエミルを置くか (画面に 1 つだけにするため, 一番上の行だけ) */
  emil: boolean
  onOpenProblem: HomeActions['onOpenProblem']
  onOpenProblemStage: HomeActions['onOpenProblemStage']
  /** 消す問題を選んでいる間か (行を押すと選ぶ. 開かない) */
  selecting: boolean
  /** 消す問題に選んだか */
  selected: boolean
  /** 選ぶか外す */
  onToggle: () => void
  /** 「⋯」のメニューの「消す」 */
  onDelete: () => void
}) {
  const id = useId()
  // 名前のリンクの ::after で行の全体を覆い, 行を押しても開けるようにする. focus の枠も行の全体に出す.
  // 選んでいる間は, 選ぶ欄のラベルで行の全体を覆い, 行を押すと選ぶ
  const stretched =
    "after:absolute after:inset-0 after:rounded-xl after:content-[''] focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:outline-offset-2 focus-visible:after:outline-accent"
  const covered =
    "after:absolute after:inset-0 after:rounded-xl after:content-[''] has-focus-visible:after:outline-2 has-focus-visible:after:outline-offset-2 has-focus-visible:after:outline-accent"
  // テーマの囲みの中では, 問いの順を名前の上に出す
  const order = view.theme === null ? null : `${orderOf(view.theme.order)}の問い`
  const row = `relative rounded-xl border px-5 py-4 hover:bg-surface-2 ${selected ? 'border-accent bg-accent-soft' : 'border-line bg-surface'}`
  /** 選ぶ欄と名前 (選んでいる間だけ, 名前のリンクの代わりに出す) */
  const choice = (described: string) => (
    <label
      className={`flex min-w-0 cursor-pointer items-center gap-3 text-[17px] font-bold break-words text-ink ${covered}`}
    >
      <input
        type="checkbox"
        checked={selected}
        onChange={onToggle}
        aria-describedby={described}
        data-testid="home-select"
        className="relative z-10 size-4 shrink-0 focus-visible:outline-none"
      />
      {view.name}
    </label>
  )
  /** 行の右の「⋯」のメニュー (選んでいる間は出さない) */
  const menu = !selecting && <RowMenu name={view.name} onDelete={onDelete} />
  // 読めない問題は名前と「開けません」だけを出し, 直す手段のある問題の設定の段階を開く
  if (view.broken)
    return (
      <li className={row} data-testid="home-problem">
        <div className="flex items-center gap-3">
          <TriangleAlert size={16} className="shrink-0 text-critical-text" aria-hidden />
          {selecting ? (
            choice(id)
          ) : (
            <a
              href={stageUrl('problem', view.id)}
              onClick={(event) => plainClick(event, () => onOpenProblemStage(view.id))}
              aria-describedby={id}
              className={`min-w-0 text-[17px] font-bold break-words text-ink ${stretched}`}
            >
              {view.name}
            </a>
          )}
          <span id={id} className="text-[15px] text-critical-text">
            開けません (押すと問題の設定の段階で直せます)
          </span>
          <div className="ml-auto flex shrink-0 items-center gap-2">
            {menu}
            {!selecting && <ChevronRight size={18} className="text-ink-3" aria-hidden />}
          </div>
        </div>
      </li>
    )
  const step = homeStepOf(view)
  const stale = staleCount(view)
  const parted = view.parts.length > 1
  // 読み上げでも, 見えている段の数, 古い段階の数, 次にすること, 更新の時刻をリンクの説明として読む
  const described = [
    order !== null ? `${id}-order` : null,
    parted ? `${id}-parts` : null,
    stale > 0 ? `${id}-stale` : null,
    id,
    `${id}-time`,
  ]
    .filter((item) => item !== null)
    .join(' ')
  return (
    <li className={row} data-testid="home-problem">
      <div className="flex items-center gap-2">
        {/* 時刻は, 幅が広いときは行の右に出し, 狭いときは名前と次にすることの下に回す (名前を細い列に押し込まないため) */}
        <div className="grid min-w-0 flex-1 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1.5 sm:grid-cols-[minmax(0,1fr)_auto_auto]">
          <div className="col-start-1 row-start-1 flex min-w-0 flex-col gap-1.5">
            {order !== null && (
              <p id={`${id}-order`} className="-mb-1 text-[13px] text-ink-3">
                {order}
              </p>
            )}
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              {selecting ? (
                choice(described)
              ) : (
                <a
                  href={overviewUrl(view.id)}
                  onClick={(event) => plainClick(event, () => onOpenProblem(view.id))}
                  aria-describedby={described}
                  className={`min-w-0 text-[17px] font-bold break-words text-ink ${stretched}`}
                >
                  {view.name}
                </a>
              )}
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
              {/* 段の名前は, 次にすることのバーと同じ小さなラベルで文の前に出す (「: 」でつなぐと 1 つの文として読みにくいため) */}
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
          {!selecting && (
            <ChevronRight
              size={18}
              className="col-start-2 row-span-2 row-start-1 text-ink-3 sm:col-start-3 sm:row-span-1"
              aria-hidden
            />
          )}
        </div>
        {menu}
      </div>
    </li>
  )
}

/** 同じテーマの問題の囲み (上にテーマの目指すことを出し, 押すとテーマの画面を開く) */
function ThemeGroup({
  theme,
  onOpenTheme,
  children,
}: {
  theme: ThemeLink
  onOpenTheme: HomeActions['onOpenTheme']
  children: ReactNode
}) {
  return (
    <li data-testid="home-theme" className="rounded-xl border border-line bg-surface-2 p-3">
      <p className="mb-2 px-2 text-[15px] text-ink-2">
        テーマ
        <a
          href={themeUrl(theme.id)}
          onClick={(event) => plainClick(event, () => onOpenTheme(theme.id))}
          className={`font-bold break-words text-accent-text underline-offset-2 hover:underline ${FOCUS}`}
        >
          {`「${theme.goal}」`}
        </a>
      </p>
      <ul className="flex flex-col gap-2">{children}</ul>
    </li>
  )
}

/** 問題の付いていないテーマの並び (問題の一覧には出ないので, 続きから進められるように別に出す) */
function OpenThemes({
  items,
  onOpenTheme,
}: {
  items: Theme[]
  onOpenTheme: HomeActions['onOpenTheme']
}) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="text-[20px] font-bold">
        問題の無いテーマ
      </h2>
      <ul className="flex flex-col gap-3">
        {items.map((theme) => (
          <li
            key={theme.id}
            data-testid="home-open-theme"
            className="relative flex items-center gap-4 rounded-xl border border-line bg-surface px-5 py-4 hover:bg-surface-2 max-sm:px-4"
          >
            <div className="flex min-w-0 flex-1 flex-col gap-1.5">
              <a
                href={themeUrl(theme.id)}
                onClick={(event) => plainClick(event, () => onOpenTheme(theme.id))}
                aria-describedby={`${id}-${theme.id}`}
                className={`text-[17px] font-bold break-words text-ink after:absolute after:inset-0 after:rounded-xl after:content-[''] ${FOCUS}`}
              >
                {theme.goal}
              </a>
              <p id={`${id}-${theme.id}`} className="text-[15px] break-words text-ink">
                <span className="mr-2 text-[13px] font-bold text-next-label">次にすること</span>{' '}
                {openThemeStep(theme)}
              </p>
            </div>
            <ChevronRight size={18} className="shrink-0 text-ink-3" aria-hidden />
          </li>
        ))}
      </ul>
    </section>
  )
}

/** 消す問題を選ぶ間の状態と操作 (一覧の上の見出しに渡す) */
interface Selection {
  /** 選んでいる間か */
  selecting: boolean
  /** 選んだ数 */
  count: number
  /** 選び始める */
  onStart: () => void
  /** 選ぶのをやめる */
  onStop: () => void
  /** 選んだ問題を消す (確認のダイアログを開く) */
  onDelete: () => void
}

/** 小さな文字のボタン (チュートリアルを開く, 選んで消す) */
const TEXT_BUTTON = `rounded text-[15px] text-accent-text underline-offset-2 hover:underline ${FOCUS}`

/** 消すボタン (取り消せない操作なので赤の文字) */
const DANGER = `inline-flex items-center gap-2 rounded-md border border-line bg-surface px-4 py-2 text-[15px] font-bold text-critical-text hover:bg-critical/10 disabled:cursor-not-allowed disabled:opacity-50 ${FOCUS}`

/** 一覧の上に出す見出しと操作 */
function ListHeader({
  onOpenProblemStage,
  onOpenStart,
  onOpenTutorial,
  empty,
  selection,
}: HomeActions & {
  /** 問題が 1 つも無いか (消すものが無いので, 選んで消すボタンを出さない) */
  empty: boolean
  selection: Selection
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <h1 className="text-[28px] leading-tight font-bold">問題の一覧</h1>
        <p className="mt-1 text-[15px] text-ink-2">
          {selection.selecting
            ? '消す問題を選んでください。行を押すと選べます。'
            : empty
              ? '問題はまだありません。'
              : '問題を開くと、段ごとの進み具合と実験の結果が見られます。'}
        </p>
      </div>
      {selection.selecting ? (
        <div className="flex flex-wrap items-center gap-4">
          {/* 選び終えたら消す. 押すと確認のダイアログが開く */}
          <button
            type="button"
            onClick={selection.onDelete}
            disabled={selection.count === 0}
            data-return="home-select"
            className={DANGER}
          >
            {`選んだ ${selection.count} 個を消す`}
          </button>
          <button type="button" onClick={selection.onStop} className={SECONDARY}>
            やめる
          </button>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-4">
          {/* 2 回目からは一覧を先に見せ, チュートリアルへの入口も小さく残す */}
          <button type="button" onClick={() => onOpenTutorial()} className={TEXT_BUTTON}>
            チュートリアルを開く
          </button>
          {/* 片付けはたまにしかしないので, 小さな文字のボタンにする */}
          {!empty && (
            <button
              type="button"
              onClick={selection.onStart}
              data-return="home-select"
              className={TEXT_BUTTON}
            >
              選んで消す
            </button>
          )}
          <StartButton onOpenStart={onOpenStart} />
          {/* 一覧では自分の問題を探すのが主なので, 塗りでなく枠のボタンにする */}
          <CreateButton onOpenProblemStage={onOpenProblemStage} className={SECONDARY} />
        </div>
      )}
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
 * ホーム. 問題の一覧と, それぞれの次にすることを出す. 問題が無いときは
 * 初めての人への入口を出す. 開くたびに一覧を読み直す. `tutorialOpen` はチュートリアルの欄が見えているか
 */
export function HomePage({
  tutorialOpen = false,
  ...actions
}: HomeActions & { tutorialOpen?: boolean }) {
  const [list, reloadList] = useHomeList()
  const [themes, reloadThemes] = useOpenThemes()
  // 両方がそろってから出す (後から出したテーマの分だけ一覧がずれたり, 入口が一瞬出たりしないように)
  const load = list.status === 'ready' && themes.status === 'loading' ? themes : list
  const openThemes = themes.status === 'ready' ? themes.items : []
  const reload = () => {
    reloadList()
    reloadThemes()
  }
  const version = useStudioVersion()
  // 消す問題を選んでいる間か, 選んだ問題, 確認のダイアログで消す問題
  const [selecting, setSelecting] = useState(false)
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set())
  const [deleting, setDeleting] = useState<DeleteTarget[] | null>(null)
  const items = load.status === 'ready' ? load.items : []
  // 一覧に今ある問題だけを選んだ数に入れる (読み直して消えた問題を数えないため)
  const chosen = items.filter((view) => selected.has(view.id))
  const toggle = (id: string) =>
    setSelected((now) => {
      const next = new Set(now)
      if (!next.delete(id)) next.add(id)
      return next
    })
  const stopSelecting = () => {
    setSelecting(false)
    setSelected(new Set())
  }
  const deleted = (ids: string[]) => {
    // 選んだ問題を消したら, 選ぶのも終える. 消した問題を前に開いていたら, その記録も消す
    if (ids.length > 0) {
      for (const id of ids) if (readStorage(PROJECT_KEY) === id) writeStorage(PROJECT_KEY, null)
      setSelected((now) => new Set([...now].filter((id) => !ids.includes(id))))
      actions.onDeleted?.(ids)
    }
    reload()
  }
  const selection: Selection = {
    selecting,
    count: chosen.length,
    onStart: () => setSelecting(true),
    onStop: stopSelecting,
    onDelete: () => setDeleting(chosen.map(({ id, name }) => ({ id, name }))),
  }
  // 次にすることを選べない行のうち, 一番上の行 (エミルを置く行)
  const firstStuck =
    load.status === 'ready'
      ? load.items.find((view) => !view.broken && homeStepOf(view).text === NO_STEP)?.id
      : undefined
  const row = (view: Overview) => (
    <ProblemRow
      key={view.id}
      view={view}
      emil={view.id === firstStuck}
      onOpenProblem={actions.onOpenProblem}
      onOpenProblemStage={actions.onOpenProblemStage}
      selecting={selecting}
      selected={selected.has(view.id)}
      onToggle={() => toggle(view.id)}
      onDelete={() => setDeleting([{ id: view.id, name: view.name }])}
    />
  )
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
        {load.status === 'ready' && themes.status === 'error' && (
          <Notice>
            <p className="font-medium">
              問いから始めたものを読めませんでした。もう一度読み込んでください。
            </p>
            <button type="button" onClick={reload} className={SECONDARY}>
              再読み込み
            </button>
          </Notice>
        )}
        {load.status === 'ready' && load.items.length === 0 && openThemes.length === 0 && (
          <Welcome {...actions} tutorialOpen={tutorialOpen} />
        )}
        {load.status === 'ready' && load.items.length + openThemes.length > 0 && (
          <ListHeader {...actions} empty={load.items.length === 0} selection={selection} />
        )}
        {load.status === 'ready' && openThemes.length > 0 && !selecting && (
          <OpenThemes items={openThemes} onOpenTheme={actions.onOpenTheme} />
        )}
        {load.status === 'ready' && load.items.length > 0 && (
          <>
            {openThemes.length > 0 && !selecting && (
              <h2 className="-mb-3 text-[20px] font-bold">問題</h2>
            )}
            <ul aria-label="問題の一覧" className="flex flex-col gap-3">
              {homeGroupsOf(load.items).map(({ theme, items: rows }) =>
                theme === null ? (
                  rows.map(row)
                ) : (
                  <ThemeGroup key={theme.id} theme={theme} onOpenTheme={actions.onOpenTheme}>
                    {rows.map(row)}
                  </ThemeGroup>
                ),
              )}
            </ul>
          </>
        )}
      </main>
      {/* 消す前の確認 (1 つのときは行の「⋯」から, まとめてのときは「選んだ N 個を消す」から開く) */}
      {deleting !== null && (
        <DeleteProblemsDialog
          targets={deleting}
          onClose={() => {
            setDeleting(null)
            // まとめて消し終えたら, 選ぶのも終える
            if (deleting.length > 1 || selecting) stopSelecting()
          }}
          onDeleted={deleted}
        />
      )}
      {/* 動いている ML-Studio のバージョン (端末に出す文と同じ. 更新した後にどのバージョンで動いているかを確かめるため) */}
      {version !== null && (
        <footer className="mx-auto max-w-[1040px] px-6 pb-6 text-center text-xs text-ink-2">
          ML-Studio のバージョン: {version}
        </footer>
      )}
    </div>
  )
}
