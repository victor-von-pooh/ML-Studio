import { Check } from 'lucide-react'
import type { ResultMark } from './lib/overview'
import type { ProgressState } from './stateLabels'
import type { StageKey } from './stages'

/**
 * 段階の状態の印の形と色. 上部のバーの丸と問題のページの点で同じものを使う (同じ状態が
 * 場所によって違う形に見えないようにするため). 形と色は共通の部品の「状態の印と色」に合わせる
 * (済みは灰の地の丸に緑のチェック, 実行中は主色の輪, 古いは黄の三角に「!」, 途中は左半分を
 * 灰で塗った灰の枠, 前提が不足と未着手は灰の枠, 不要は灰の破線の枠). 途中は, 段階のものは
 * あるが答えることが残る段階で, 済みのチェックと未着手の空の丸の間の形にする. 前提が不足は, まだ始めていない段階で失敗ではないので,
 * 未着手と同じ灰の枠にする (赤は失敗だけに使う. 違いは状態の文字で伝える). 古いは形でも分け,
 * 色が見分けにくくても読めるようにする. 済みを緑の地にしないのは, 緑の塗りの地をボタンだけに
 * 使うため. 読み上げから外す (状態はリンクの名前の文字で読む). SHAPE は上部のバーの暗い地に置くときの色
 */
const SHAPE: Record<ProgressState, string> = {
  done: 'rounded-full border border-[#6e7781] bg-[#424a53] text-[#4ac26b]',
  running: 'rounded-full border-2 border-[#54aeff] text-[#54aeff]',
  // 三角の地は中の SVG で描く (枠の形を丸にしないため)
  stale: 'pt-[3px] text-[#1f2328]',
  // 左半分を灰で塗る (番号は入れない. 塗った半分に番号が重なって読みにくいため)
  partial:
    'rounded-full border-2 border-[#8c959f] bg-[linear-gradient(90deg,#8c959f_50%,transparent_50%)]',
  blocked: 'rounded-full border-2 border-[#8c959f] text-[#d1d9e0]',
  skip: 'rounded-full border-2 border-dashed border-[#8c959f] text-[#8c959f]',
  none: 'rounded-full border-2 border-[#8c959f] text-[#d1d9e0]',
}

/**
 * 画面の地 (明るいテーマと暗いテーマ) に置くときの色. 形は SHAPE と同じで, 済みの地と
 * 実行中の輪だけを画面の色の変数から取る (済みの地を画面の地に合わせた灰にするため)
 */
const PAGE_SHAPE: Record<ProgressState, string> = {
  ...SHAPE,
  done: 'rounded-full border border-line bg-surface-2 text-label-done-text',
  running: 'rounded-full border-2 border-accent text-accent',
}

/** 推論の丸の右上に重ねる, 最新の推論の結果の点 (失敗は赤の丸に「×」, 注意は黄の三角に「!」) */
const RESULT_DOT: Record<ResultMark, { className: string; text: string }> = {
  failed: {
    className: 'rounded-full bg-[#ff8182] ring-2 ring-[var(--header-bg,#1f2328)]',
    text: '×',
  },
  caution: { className: 'pt-[2px]', text: '!' },
  // 判定できないは灰の丸に横線 (段階の丸の「判定できない」と同じ形)
  unknown: {
    className: 'rounded-full bg-[#d0d7de] ring-2 ring-[var(--header-bg,#1f2328)]',
    text: '−',
  },
}

/** 注意の三角の地 (「状態の印と色」の黄の三角). 外側の線はバーの地の色で, 隣の丸と離して見せる */
function Triangle({ outline = false }: { outline?: boolean }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 20 20"
      className="absolute inset-0 size-full overflow-visible"
      data-shape="triangle"
    >
      <path
        d="M10 1.5 L19 18 L1 18 Z"
        fill="#d4a72c"
        strokeLinejoin="round"
        stroke={outline ? 'var(--header-bg,#1f2328)' : '#d4a72c'}
        strokeWidth={outline ? 4 : 2}
        paintOrder="stroke"
      />
    </svg>
  )
}

/**
 * 状態の印の本体. `order` があれば, 実行中, 前提が不足, 未着手, 不要の丸に段階の番号を入れる
 * (済み, 古い, 途中には入れない).
 * `sizeClass` は大きさと文字の大きさ, `checkSize` は済みのチェックの大きさ
 */
function StageShape({
  stage,
  state,
  order,
  testId,
  dim,
  sizeClass,
  checkSize,
  onPage,
}: {
  stage: StageKey
  state: ProgressState
  order: number | null
  testId: string | undefined
  dim: boolean
  sizeClass: string
  checkSize: number
  /** 画面の地に置くか (false は上部のバーの暗い地) */
  onPage: boolean
}) {
  const mark =
    state === 'done' ? (
      <Check size={checkSize} strokeWidth={3.5} />
    ) : state === 'stale' ? (
      <span className="relative">!</span>
    ) : state === 'partial' ? null : (
      order
    )
  return (
    <span
      aria-hidden
      data-testid={testId ?? `stage-dot-${stage}`}
      data-dot={state}
      data-shape={state === 'stale' ? 'triangle' : 'circle'}
      className={`relative box-border flex shrink-0 items-center justify-center leading-none font-bold tabular-nums ${sizeClass} ${(onPage ? PAGE_SHAPE : SHAPE)[state]} ${dim ? 'opacity-60' : ''}`}
    >
      {state === 'stale' && <Triangle />}
      {mark}
    </span>
  )
}

/**
 * 問題のページの段階の行の点 (読み上げから外す. 状態はリンクの名前の文字で読む). 形は
 * 上部のバーの丸と同じで, 番号を入れない小さな大きさにする. 色は画面の地に合わせる. `testId` は省くと
 * `stage-dot-<段階の鍵>` (問題のページは同じ段階の点を段ごとに出すので別の名前を渡す).
 * `dim` は古い段階より後ろの済みの段階で, 点も薄く出す (名前の文字だけ薄くても, 点の色で済みと読めてしまうため)
 */
export function StageDot({
  stage,
  state,
  testId,
  dim = false,
}: {
  stage: StageKey
  state: ProgressState
  testId?: string
  dim?: boolean
}) {
  return (
    <StageShape
      stage={stage}
      state={state}
      order={null}
      testId={testId}
      dim={dim}
      sizeClass="size-4 text-[10px]"
      checkSize={10}
      onPage
    />
  )
}

/**
 * 上部のバーの段階の丸 (読み上げから外す). 番号の入った丸で, 形と色は StageDot と同じ.
 * `testId` は省くと `stage-dot-<段階の鍵>`. `dim` は古い段階より後ろの済みの段階で薄く出す.
 * `result` は推論の丸に重ねる最新の結果の点
 */
export function StageCircle({
  stage,
  state,
  order,
  testId,
  dim = false,
  result = null,
}: {
  stage: StageKey
  state: ProgressState
  /** 段階の番号 (1 から) */
  order: number
  testId?: string
  dim?: boolean
  result?: ResultMark | null
}) {
  return (
    <span aria-hidden className="relative flex shrink-0">
      <StageShape
        stage={stage}
        state={state}
        order={order}
        testId={testId}
        dim={dim}
        sizeClass="size-5 text-[11px] max-sm:size-[18px] max-sm:text-[10px]"
        checkSize={12}
        onPage={false}
      />
      {result !== null && (
        <span
          data-testid={`stage-result-${stage}`}
          data-result={result}
          data-shape={result === 'caution' ? 'triangle' : 'circle'}
          className={`absolute -top-1 -right-1.5 flex size-3 items-center justify-center text-[9px] leading-none font-bold text-[#1f2328] ${RESULT_DOT[result].className}`}
        >
          {result === 'caution' && <Triangle outline />}
          <span className="relative">{RESULT_DOT[result].text}</span>
        </span>
      )}
    </span>
  )
}
