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
