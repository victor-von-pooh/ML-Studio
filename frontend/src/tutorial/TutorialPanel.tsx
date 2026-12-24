import {
  BookOpen,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  MousePointerClick,
  PanelRightClose,
  Play,
  X,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { ReactNode, RefObject } from 'react'

import {
  CHAPTERS,
  TROUBLE,
  chapterHeading,
  chapterPosition,
  type TutorialLink,
  type TutorialStep,
} from './chapters'

/** 手順の文の `` で囲んだ所を等幅の字にする (列の名前などの入れる値) */
function richText(text: string): ReactNode[] {
  return text.split('`').map((piece, index) =>
    index % 2 === 1 ? (
      <code key={index} className="rounded bg-surface-2 px-1 font-mono text-[0.92em]">
        {piece}
      </code>
    ) : (
      piece
    ),
  )
}

/** 画面の案内が今している手順の見出しの見た目 (左に青い線を引き, 地を淡くする) */
const CURRENT_STEP = 'rounded-r-md border-l-4 border-accent bg-accent-soft font-bold'

/**
 * 手順の見出しの 1 行. mark は画面の案内から見た行の様子 (current は今している行, done は済んだ行, null は
 * 案内をしていないか, まだ先の行)
 */
function StepHeading({
  step,
  number,
  mark,
}: {
  step: TutorialStep
  number: number
  mark: 'current' | 'done' | null
}) {
  return (
    <li
      aria-current={mark === 'current' ? 'step' : undefined}
      className={`flex items-center gap-1.5 py-1 pr-1 pl-1 ${mark === 'current' ? CURRENT_STEP : 'border-l-4 border-transparent'} ${mark === 'done' ? 'text-ink-2' : ''}`}
    >
      <span aria-hidden className="inline-flex w-4 shrink-0 justify-center">
        {mark === 'done' && <Check size={14} className="text-good-text" />}
        {mark === 'current' && <Play size={12} className="fill-current text-accent-text" />}
      </span>
      <span className="min-w-0">
        {number}. {step.heading}
        {mark === 'done' && <span className="sr-only"> (済み)</span>}
      </span>
    </li>
  )
}

/** 手順の全文の 1 行 (「この章の説明を読む」の中に出す) */
function StepText({ step }: { step: TutorialStep }) {
  return (
    <li>
      {richText(step.text)}
      {step.items !== undefined && (
        <ul className="mt-1 list-disc space-y-0.5 pl-5 text-ink-2">
          {step.items.map((item) => (
            <li key={item}>{richText(item)}</li>
          ))}
        </ul>
      )}
    </li>
  )
}

/** 新しいタブで開くリンクの並び */
function Links({ links }: { links: readonly TutorialLink[] }) {
  if (links.length === 0) return null
  return (
    <ul className="mt-3 space-y-1 text-sm">
      {links.map((link) => (
        <li key={link.href}>
          <a
            href={link.href}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-accent-text underline"
          >
            {link.label}
            <ExternalLink size={12} aria-hidden />
            <span className="sr-only">(新しいタブで開く)</span>
          </a>
        </li>
      ))}
    </ul>
  )
}

/** 手順の後に出す, 箇条の枠 (自分の課題なら, 傘の課題での答え) */
function Notes({ title, notes }: { title: string; notes: string[] | undefined }) {
  if (notes === undefined || notes.length === 0) return null
  return (
    <div className="mt-4 rounded-md border border-line px-3 py-2 text-sm">
      <h3 className="font-bold">{title}</h3>
      <ul className="mt-1 list-disc space-y-1 pl-5 text-ink-2">
        {notes.map((note) => (
          <li key={note}>{richText(note)}</li>
        ))}
      </ul>
    </div>
  )
}

/** 「この章の説明を読む」の中に出す, 画面の案内の注意 (案内をしている間は, 今どう進むかを出す) */
function guideNote(active: boolean, reading: boolean): string {
  if (active)
    return reading
      ? '画面で案内しています。見出しごとに止まるので、吹き出しの「次へ」で次の見出しへ進みます。'
      : '画面で案内しています。手順ごとに止まるので、吹き出しの「次へ」で次の手順へ進みます。'
  return reading
    ? '「画面で案内する」を押すと、この章の要点を吹き出しで 1 つずつ出します。アプリは画面に何も入れず、見出しごとに止まって「次へ」で進みます。'
    : '「画面で案内する」を押すと、アプリがカーソルを動かし、値を入れてボタンを押して見せます。手順ごとに止まり、「次へ」で次の手順へ進みます。ファイルを選ぶ所と、自分で決める所は自分で押します。'
}

/** 欄の下と頭のボタンの見た目 */
const BUTTON =
  'inline-flex items-center gap-1 rounded-md border border-line px-2.5 py-1 text-sm hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

/**
 * 塗りの緑の色 (「画面で案内する」, 「この画面を開く」, それらが無い章の「次の章」. 欄の中の緑はどの章でも 1 つだけ.
 * 画面の案内をしている間は, 次に押すものは吹き出しの「次へ」なので欄には出さない)
 */
const FILL =
  'border-[var(--primary-border,#1a7f37)] bg-[var(--primary-bg,#1f883d)] font-bold text-[var(--primary-text,#ffffff)] hover:brightness-110'

/** 「次の章」を塗りの緑にしたボタンの見た目 (BUTTON と同じ形で, 色だけを塗りにする) */
const NEXT_FILLED = `inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-sm ${FILL} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent`

/**
 * チュートリアルの欄 (docs/DESIGN.md の 12 の節). 章の題, 今の位置, 手順の見出しと, 前の章, 次の章, 閉じるのボタンを
 * 出す. この章で決めること, 画面の案内の注意, 止まったときの戻り方, 手順の全文, 自分の課題なら, 傘の課題での答えは,
 * 「この章の説明を読む」で開いたときだけ出す. 広い画面では段階の画面の右に並べ, 狭い画面では重ねて出す
 */
export function TutorialPanel({
  chapter,
  wide,
  collapsed,
  place,
  placeButton,
  onCollapse,
  onChapter,
  onClose,
  onOpenPlace,
  headingRef,
  guide,
}: {
  /** 開いている章の欄の中の位置 (1 から. 章の題の番号とは別) */
  chapter: number
  /** 広い画面か (狭い画面だけ畳める) */
  wide: boolean
  /** 狭い画面で右の端のつまみに畳んでいるか */
  collapsed: boolean
  /** 今の画面が章の段階と違うときに出す, 章を進める画面の文 (同じ画面か, 画面の外の章なら null) */
  place: string | null
  /**
   * 「この画面を開く」のボタンの文 (問題を選んでいないときは「問題の設定を開く」). null はボタンを出さない
   * (ホームで, 問題を開いてから進める章)
   */
  placeButton: string | null
  onCollapse: (collapsed: boolean) => void
  onChapter: (chapter: number) => void
  onClose: () => void
  onOpenPlace: () => void
  headingRef: RefObject<HTMLHeadingElement | null>
  /**
   * 画面の案内 (docs/DESIGN.md の 12 の節の「画面の案内」). available はこの章に台本があるか, active は案内を
   * 出しているか, panelStep は案内が今している手順の行の位置 (0 から. 案内していなければ null), reading は
   * 画面に値を入れない読むだけの章の台本か (0 章, 1 章, 2 章, 7 章, 付録). reached は, 案内が今までに指した行の
   * うち一番後ろの行の位置 (それより前の行と, その行を済みとして見せる. 案内していなければ null). outline は,
   * 見出しが後の章でする作業の紹介になっている章 (0 章) かどうか. そうなら, 読み終えた見出しに済みの印を
   * 付けない
   */
  guide: {
    available: boolean
    active: boolean
    panelStep: number | null
    reached?: number | null
    reading?: boolean
    outline?: boolean
    onStart: () => void
  }
}) {
  const item = CHAPTERS[chapter - 1] ?? CHAPTERS[0]
  // 「この章の説明を読む」を開いているか (章を替えても開いたままにする. 案内を使わずに全文を読みながら進める人のため)
  const [expanded, setExpanded] = useState(false)
  const body = useRef<HTMLDivElement>(null)
  const heading = useRef<HTMLHeadingElement | null>(null)
  // 「前の章」「次の章」で替えたか (替えたときだけ章の題に focus を移す. 開いた直後や再読み込みでは移さない)
  const turned = useRef(false)
  // 章を替えたら本文を頭から読めるようにし, ボタンで替えたときは新しい章の題から読めるようにする
  // (押したボタンが最初や最後の章で押せなくなり, focus が行き場を失うことも防ぐ)
  useEffect(() => {
    body.current?.scrollTo?.({ top: 0 })
    if (turned.current) heading.current?.focus()
    turned.current = false
  }, [chapter])
  const turn = (next: number) => {
    turned.current = true
    onChapter(next)
  }
  // 「畳む」を押したら, 畳んだつまみに focus を移す (押したボタンが消えて focus が行き場を失わないように)
  const handle = useRef<HTMLButtonElement>(null)
  const folding = useRef(false)
  useEffect(() => {
    if (collapsed && folding.current) handle.current?.focus()
    folding.current = false
  }, [collapsed])
  const fold = () => {
    folding.current = true
    onCollapse(true)
  }
  // 章の題は欄の中の focus と, ML-Studio が開いたときに focus を移す受け口の両方で使う
  const setHeading = (node: HTMLHeadingElement | null) => {
    heading.current = node
    headingRef.current = node
  }
  if (item === undefined) return null
  if (!wide && collapsed) {
    return (
      <button
        ref={handle}
        type="button"
        onClick={() => onCollapse(false)}
        aria-label={`チュートリアルを広げる (${chapterPosition(item, CHAPTERS)})`}
        data-testid="tutorial-handle"
        className="absolute top-1/2 right-0 z-30 -translate-y-1/2 flex flex-col items-center gap-1 rounded-l-md border border-r-0 border-line bg-surface px-1.5 py-3 text-xs text-ink shadow-md hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-accent [writing-mode:vertical-rl]"
      >
        <BookOpen size={14} aria-hidden />
        チュートリアル
      </button>
    )
  }
  const last = CHAPTERS.length
  // 移る先のボタン (「この画面を開く」) が無い章は, 「次の章」を緑にする (欄の中の緑を, 次に押すもの 1 つにするため.
  // 最後の章は「次の章」も押せないので緑を出さない)
  // 台本のある章では「画面で案内する」を緑にする. 案内をしている間は欄に緑を出さない
  const guideFilled = guide.available && !guide.active
  const placeFilled = !guide.available && place !== null && placeButton !== null
  const nextFilled = !guide.available && (place === null || placeButton === null) && chapter < last
  // 案内をしている間は「この画面を開く」を出さない (案内が自分で画面を移るため)
  const placeShown = guide.active ? null : place
  // 案内をしている間だけ, 今の行と済んだ行に印を付ける
  const reached = guide.reached ?? guide.panelStep
  const stepMark = (index: number): 'current' | 'done' | null => {
    if (!guide.active) return null
    if (guide.panelStep === index) return 'current'
    // 0 章の見出しは後の章でする作業の紹介なので, 読み終えても済みにしない (まだしていない作業を済んだように
    // 見せないため)
    if (guide.outline === true) return null
    return reached !== null && index <= reached ? 'done' : null
  }
  return (
    <aside
      id="tutorial-panel"
      aria-labelledby="tutorial-title"
      data-testid="tutorial-panel"
      className={`flex w-[360px] max-w-full shrink-0 flex-col border-l border-line bg-surface text-ink ${
        wide ? 'h-full' : 'absolute inset-y-0 right-0 z-30 shadow-xl'
      }`}
    >
      <div className="flex items-center gap-2 border-b border-line px-4 py-2">
        <BookOpen size={16} aria-hidden className="text-accent-text" />
        <span className="text-sm font-bold">チュートリアル</span>
        <span data-testid="tutorial-position" className="text-sm text-ink-2">
          {chapterPosition(item, CHAPTERS)}
        </span>
        {!wide && (
          <button
            type="button"
            onClick={fold}
            aria-expanded
            aria-controls="tutorial-panel"
            className={`ml-auto ${BUTTON}`}
          >
            <PanelRightClose size={14} aria-hidden />
            畳む
          </button>
        )}
      </div>
      <div ref={body} className="relative min-h-0 flex-1 overflow-y-auto px-4 py-3">
        <h2
          id="tutorial-title"
          ref={setHeading}
          tabIndex={-1}
          className="text-base font-bold outline-none"
        >
          {chapterHeading(item)}
        </h2>
        {guide.available && !guide.active && (
          <button
            type="button"
            onClick={guide.onStart}
            className={`mt-3 inline-flex items-center gap-1 rounded-md border px-3 py-1 text-sm ${guideFilled ? FILL : 'border-line hover:bg-surface-2'} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent`}
          >
            <MousePointerClick size={14} aria-hidden />
            画面で案内する
          </button>
        )}
        {placeShown !== null && (
          <div className="mt-3 flex flex-wrap items-center gap-2 rounded-md border border-line bg-surface-2 px-3 py-2 text-sm">
            <span className="min-w-0 flex-1">{placeShown}</span>
            {placeButton !== null && (
              <button
                type="button"
                onClick={onOpenPlace}
                className={`shrink-0 rounded-md border px-3 py-1 text-sm ${placeFilled ? FILL : 'border-line hover:bg-surface-2'} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent`}
              >
                {placeButton}
              </button>
            )}
          </div>
        )}
        <Links links={item.links ?? []} />
        <ol aria-label="手順" className="mt-3 space-y-0.5 text-sm">
          {item.steps.map((step, index) => (
            <StepHeading key={step.heading} step={step} number={index + 1} mark={stepMark(index)} />
          ))}
        </ol>
        <button
          type="button"
          onClick={() => setExpanded(!expanded)}
          aria-expanded={expanded}
          aria-controls={expanded ? 'tutorial-detail' : undefined}
          className="mt-3 inline-flex items-center gap-1 rounded-md px-1 py-0.5 text-sm text-accent-text hover:underline focus-visible:outline-2 focus-visible:outline-accent"
        >
          {expanded ? (
            <ChevronDown size={14} aria-hidden />
          ) : (
            <ChevronRight size={14} aria-hidden />
          )}
          この章の説明を読む
        </button>
        {expanded && (
          <div
            id="tutorial-detail"
            data-testid="tutorial-detail"
            className="mt-2 border-t border-line pt-2"
          >
            <h3 className="text-sm font-bold">この章で決めること</h3>
            <p className="mt-1 text-sm">{item.summary}</p>
            {guide.available && (
              <p className="mt-3 rounded-md border border-line px-3 py-2 text-sm">
                {guideNote(guide.active, guide.reading === true)}
              </p>
            )}
            {item.place !== null && <Links links={[TROUBLE]} />}
            <h3 className="mt-4 text-sm font-bold">手順</h3>
            <ol aria-label="手順の全文" className="mt-1 list-decimal space-y-2 pl-5 text-sm">
              {item.steps.map((step) => (
                <StepText key={step.heading} step={step} />
              ))}
            </ol>
            <Notes title="自分の課題なら" notes={item.own} />
            <Notes title="傘の課題での答え (例)" notes={item.example} />
          </div>
        )}
      </div>
      <div className="flex items-center gap-2 border-t border-line px-4 py-2">
        <button
          type="button"
          onClick={() => turn(chapter - 1)}
          disabled={chapter <= 1}
          className={BUTTON}
        >
          <ChevronLeft size={14} aria-hidden />
          前の章
        </button>
        <button
          type="button"
          onClick={() => turn(chapter + 1)}
          disabled={chapter >= last}
          className={nextFilled ? NEXT_FILLED : BUTTON}
        >
          次の章
          <ChevronRight size={14} aria-hidden />
        </button>
        <button type="button" onClick={onClose} className={`ml-auto ${BUTTON}`}>
          <X size={14} aria-hidden />
          閉じる
        </button>
      </div>
    </aside>
  )
}
