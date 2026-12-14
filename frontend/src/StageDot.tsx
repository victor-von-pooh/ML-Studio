import { Check } from 'lucide-react'
import type { ResultMark } from './lib/overview'
import type { ProgressState } from './stateLabels'
import type { StageKey } from './stages'

/**
 * 段階の目印の点の形. 色の差が見えなくても状態を見分けられるよう, 状態ごとに形を変える
 * (済みは塗った丸, 実行中は回る輪, 古いは半分だけ塗った丸, 前提が不足は「!」の入った四角, 不要は破線の丸,
 * 未着手は枠だけの丸). 状態はリンクの名前の文字でも伝える
 */
const DOT: Record<ProgressState, string> = {
  done: 'size-2.5 rounded-full bg-[#4ac26b]',
  running:
    'size-2.5 rounded-full border-2 border-[#54aeff] border-t-transparent animate-spin motion-reduce:animate-none',
  stale:
    'size-2.5 rounded-full border-2 border-[#d4a72c] bg-[linear-gradient(90deg,#d4a72c_50%,transparent_50%)]',
  blocked:
    'flex size-3 items-center justify-center rounded-[3px] bg-[#ff8182] text-[9px] leading-none font-bold text-[#1f2328]',
  skip: 'size-2.5 rounded-full border-2 border-dashed border-[#8c959f]',
  none: 'size-2.5 rounded-full border-2 border-[#8c959f]',
}

/**
 * 段階の目印の点 (読み上げから外す. 状態はリンクの名前の文字で読む). `testId` は省くと
 * `stage-dot-<段階の鍵>` (上部のバーの段階の並び. 問題のページは同じ段階の点を段ごとに出すので別の名前にする).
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
    <span
      aria-hidden
      data-testid={testId ?? `stage-dot-${stage}`}
      data-dot={state}
      className={`box-border shrink-0 ${DOT[state]} ${dim ? 'opacity-60' : ''}`}
    >
      {state === 'blocked' ? '!' : null}
    </span>
  )
}

/**
 * 上部のバーの段階の丸. 番号の入った丸で, 状態ごとに形と色を替える. 形と色は共通の部品の
 * 「状態の印と色」に合わせる (済みは灰の地の丸に緑のチェック, 実行中は主色の輪, 古いは黄の三角に「!」,
 * 前提が不足は赤の丸に「×」, 未着手は灰の枠, 不要は灰の破線の枠). 古いと前提が不足は形でも分け,
 * 色が見分けにくくても読めるようにする. 済みを緑の地にしないのは, 緑の塗りの地をボタンだけに使うため.
 * 読み上げから外す (状態はリンクの名前の文字で読む)
 */
const CIRCLE: Record<ProgressState, string> = {
  done: 'rounded-full border border-[#6e7781] bg-[#424a53] text-[#4ac26b]',
  running: 'rounded-full border-2 border-[#54aeff] text-[#54aeff]',
  // 三角の地は中の SVG で描く (枠の形を丸にしないため)
  stale: 'pt-[3px] text-[#1f2328]',
  blocked: 'rounded-full bg-[#ff8182] text-[#1f2328]',
  skip: 'rounded-full border-2 border-dashed border-[#8c959f] text-[#8c959f]',
  none: 'rounded-full border-2 border-[#8c959f] text-[#d1d9e0]',
}

/** 推論の丸の右上に重ねる, 最新の推論の結果の点 (失敗は赤の丸に「×」, 注意は黄の三角に「!」) */
const RESULT_DOT: Record<ResultMark, { className: string; text: string }> = {
  failed: {
    className: 'rounded-full bg-[#ff8182] ring-2 ring-[var(--header-bg,#1f2328)]',
    text: '×',
  },
  caution: { className: 'pt-[2px]', text: '!' },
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
 * 上部のバーの段階の丸 (読み上げから外す). `testId` は省くと `stage-dot-<段階の鍵>`.
 * `dim` は古い段階より後ろの済みの段階で薄く出す. `result` は推論の丸に重ねる最新の結果の点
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
  const mark =
    state === 'done' ? (
      <Check size={12} strokeWidth={3.5} />
    ) : state === 'stale' ? (
      <span className="relative">!</span>
    ) : state === 'blocked' ? (
      '×'
    ) : (
      order
    )
  return (
    <span aria-hidden className="relative flex shrink-0">
      <span
        aria-hidden
        data-testid={testId ?? `stage-dot-${stage}`}
        data-dot={state}
        data-shape={state === 'stale' ? 'triangle' : 'circle'}
        className={`relative box-border flex size-5 items-center justify-center text-[11px] leading-none font-bold tabular-nums max-sm:size-[18px] max-sm:text-[10px] ${CIRCLE[state]} ${dim ? 'opacity-60' : ''}`}
      >
        {state === 'stale' && <Triangle />}
        {mark}
      </span>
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
