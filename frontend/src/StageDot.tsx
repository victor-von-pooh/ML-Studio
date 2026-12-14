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
 * 上部のバーの段階の丸. 番号の入った丸で, 状態ごとに形と色を替える (済みは緑の丸にチェック, 実行中は
 * 主色の輪, 古いは黄の丸に「!」, 前提が不足は赤の丸に「!」, 未着手は灰の枠, 不要は灰の破線の枠).
 * 読み上げから外す (状態はリンクの名前の文字で読む)
 */
const CIRCLE: Record<ProgressState, string> = {
  done: 'bg-[#4ac26b] text-[#1f2328]',
  running: 'border-2 border-[#54aeff] text-[#54aeff]',
  stale: 'bg-[#d4a72c] text-[#1f2328]',
  blocked: 'bg-[#ff8182] text-[#1f2328]',
  skip: 'border-2 border-dashed border-[#8c959f] text-[#8c959f]',
  none: 'border-2 border-[#8c959f] text-[#d1d9e0]',
}

/** 推論の丸の右上に重ねる, 最新の推論の結果の点 (失敗は赤に「×」, 注意は黄に「!」) */
const RESULT_DOT: Record<ResultMark, { className: string; text: string }> = {
  failed: { className: 'bg-[#ff8182]', text: '×' },
  caution: { className: 'bg-[#d4a72c]', text: '!' },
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
    ) : state === 'stale' || state === 'blocked' ? (
      '!'
    ) : (
      order
    )
  return (
    <span aria-hidden className="relative flex shrink-0">
      <span
        aria-hidden
        data-testid={testId ?? `stage-dot-${stage}`}
        data-dot={state}
        className={`box-border flex size-5 items-center justify-center rounded-full text-[11px] leading-none font-bold tabular-nums max-sm:size-[18px] max-sm:text-[10px] ${CIRCLE[state]} ${dim ? 'opacity-60' : ''}`}
      >
        {mark}
      </span>
      {result !== null && (
        <span
          data-testid={`stage-result-${stage}`}
          data-result={result}
          className={`absolute -top-1 -right-1.5 flex size-3 items-center justify-center rounded-full text-[9px] leading-none font-bold text-[#1f2328] ring-2 ring-[var(--header-bg,#1f2328)] ${RESULT_DOT[result].className}`}
        >
          {RESULT_DOT[result].text}
        </span>
      )}
    </span>
  )
}
