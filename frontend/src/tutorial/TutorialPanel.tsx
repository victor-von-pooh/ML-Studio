import {
  BookOpen,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  MousePointerClick,
  PanelRightClose,
  X,
} from 'lucide-react'
import { useEffect, useRef } from 'react'
import type { ReactNode, RefObject } from 'react'

import { CHAPTERS, chapterHeading, chapterPosition, type TutorialStep } from './chapters'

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

/** 画面の案内が今している手順の行の見た目 (左に青い線を引き, 地を淡くする) */
const CURRENT_STEP = '-ml-2 rounded-r-md border-l-4 border-accent bg-accent-soft py-1 pr-1 pl-1'

/** 手順の 1 行 (current は画面の案内が今している行か) */
function Step({ step, current }: { step: TutorialStep; current: boolean }) {
  const mark = current ? { 'aria-current': 'step' as const, className: CURRENT_STEP } : {}
  if (typeof step === 'string') return <li {...mark}>{richText(step)}</li>
  return (
    <li {...mark}>
      {richText(step.text)}
      <ul className="mt-1 list-disc space-y-0.5 pl-5 text-ink-2">
        {step.items.map((item) => (
          <li key={item}>{richText(item)}</li>
        ))}
      </ul>
    </li>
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
 * チュートリアルの欄 (docs/DESIGN.md の 12 の節). 章の題, 今の位置, この章で決めること, 手順,
 * 自分の課題なら, 傘の課題での答えと, 前の章, 次の章, 閉じるのボタンを出す. 広い画面では段階の画面の右に並べ, 狭い画面では重ねて出す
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
   * 画面に値を入れない読むだけの章の台本か (0 章, 1 章, 2 章, 7 章, 付録)
   */
  guide: {
    available: boolean
    active: boolean
    panelStep: number | null
    reading?: boolean
    onStart: () => void
  }
}) {
  const item = CHAPTERS[chapter - 1] ?? CHAPTERS[0]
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
        <h3 className="mt-3 text-sm font-bold">この章で決めること</h3>
        <p className="mt-1 text-sm">{item.summary}</p>
        {guide.available && (
          <div className="mt-3 flex flex-wrap items-center gap-2 rounded-md border border-line px-3 py-2 text-sm">
            {guide.active ? (
              <span className="min-w-0 flex-1">
                {guide.reading
                  ? '画面で案内しています。吹き出しを読んで「次へ」を押すと、次の要点へ進みます。'
                  : '画面で案内しています。手順ごとに止まるので、吹き出しの「次へ」で次の手順へ進みます。'}
              </span>
            ) : (
              <>
                <span className="min-w-0 flex-1">
                  {guide.reading
                    ? 'この章の要点を吹き出しで 1 つずつ出します。アプリは画面に何も入れず、「次へ」で進みます。'
                    : 'アプリがカーソルを動かし、値を入れてボタンを押して見せます。手順ごとに止まり、「次へ」で次の手順へ進みます。ファイルを選ぶ所と、自分で決める所は自分で押します。'}
                </span>
                <button
                  type="button"
                  onClick={guide.onStart}
                  className={`inline-flex shrink-0 items-center gap-1 rounded-md border px-3 py-1 text-sm ${guideFilled ? FILL : 'border-line hover:bg-surface-2'} focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent`}
                >
                  <MousePointerClick size={14} aria-hidden />
                  画面で案内する
                </button>
              </>
            )}
          </div>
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
        {item.links && (
          <ul className="mt-3 space-y-1 text-sm">
            {item.links.map((link) => (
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
        )}
        <h3 className="mt-4 text-sm font-bold">手順</h3>
        <ol className="mt-1 list-decimal space-y-2 pl-5 text-sm">
          {item.steps.map((step, index) => (
            <Step
              key={typeof step === 'string' ? step : step.text}
              step={step}
              current={guide.active && guide.panelStep === index}
            />
          ))}
        </ol>
        <Notes title="自分の課題なら" notes={item.own} />
        <Notes title="傘の課題での答え (例)" notes={item.example} />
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
