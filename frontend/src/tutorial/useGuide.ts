import { useCallback, useEffect, useMemo, useReducer, useRef } from 'react'

import { GuideAborted, GuideMismatch, INSTANT_GUIDE, sleep, typeText } from './driver'
import type { GuideContext, GuideMemo, GuideStep } from './script'

/**
 * 画面の案内の進め方 (docs/DESIGN.md の 12 の節の「画面の案内」).
 * - ready: 手順の文を出し, 光らせて「次へ」を待つ
 * - running: アプリが手順をしている (「次へ」は押せない). asking が null でなければ, 手順の途中で使う人が
 *   する所 (ファイルを選ぶ, 使う人が決める確認) を待っている
 * - paused: アプリがしている間に使う人が画面を触ったので止めた (続きを任せるか, 自分で進めるかを選ぶ)
 * - error: 画面が台本の思う形にならなかった (もう一度試すか, やめるかを選ぶ)
 * - done: 台本の最後まで来た
 */
export type GuidePhase = 'ready' | 'running' | 'paused' | 'error' | 'done'

/** 案内の状態 (active が false の間は案内を出さない) */
export interface GuideState {
  active: boolean
  /** 今の手順の位置 (0 から) */
  index: number
  phase: GuidePhase
  /** error のときの理由 (画面の文) */
  message: string | null
  /** 手順を始めた回数 (同じ手順をやり直すときに, 手順を動かし直すため) */
  attempt: number
  /** 手順の途中で使う人を待っている間の, 吹き出しの文 (待っていなければ null) */
  asking: string | null
}

/** 案内の状態を替える操作 */
export type GuideAction =
  | { type: 'start' }
  | { type: 'next' }
  | { type: 'finished'; total: number }
  | { type: 'touched' }
  | { type: 'failed'; message: string }
  | { type: 'resume' }
  | { type: 'stop' }
  | { type: 'ask'; text: string }
  | { type: 'asked' }

/** 案内を出していないときの状態 */
export const GUIDE_OFF: GuideState = {
  active: false,
  index: 0,
  phase: 'ready',
  message: null,
  attempt: 0,
  asking: null,
}

/** 案内の状態を 1 つの操作で替える (使う人の操作と, 手順の終わりの両方をここで受ける) */
export function guideReducer(state: GuideState, action: GuideAction): GuideState {
  switch (action.type) {
    case 'start':
      return { ...GUIDE_OFF, active: true }
    case 'stop':
      return GUIDE_OFF
    case 'next':
      if (!state.active || state.phase !== 'ready') return state
      return { ...state, phase: 'running', attempt: state.attempt + 1 }
    case 'resume':
      if (!state.active || (state.phase !== 'paused' && state.phase !== 'error')) return state
      return { ...state, phase: 'running', message: null, attempt: state.attempt + 1 }
    case 'finished': {
      if (!state.active || state.phase !== 'running') return state
      const index = state.index + 1
      return index >= action.total
        ? { ...state, index: action.total - 1, phase: 'done', asking: null }
        : { ...state, index, phase: 'ready', asking: null }
    }
    case 'touched':
      return state.active && state.phase === 'running' && state.asking === null
        ? { ...state, phase: 'paused' }
        : state
    case 'failed':
      return state.active && state.phase === 'running'
        ? { ...state, phase: 'error', message: action.message, asking: null }
        : state
    case 'ask':
      return state.active && state.phase === 'running' ? { ...state, asking: action.text } : state
    case 'asked':
      return state.asking === null ? state : { ...state, asking: null }
  }
}

/** 1 字を入れる間 (ms. 打っていく様子が目で追える速さ) */
export const CHAR_DELAY = 45
/** 光らせてから押すか入れるまでの間 (ms. どこを触るかを目で追えるように) */
export const POINT_DELAY = 450

/** 1 字を入れる間と, 光らせてから押すまでの間 (ms. INSTANT_GUIDE を置いたときは 0) */
export function guideDelays(): { char: number; point: number } {
  const instant = (window as unknown as Record<string, unknown>)[INSTANT_GUIDE] === true
  return instant ? { char: 0, point: 0 } : { char: CHAR_DELAY, point: POINT_DELAY }
}

/** 案内の部品 (吹き出し) の要素に付ける目印. この中の操作は「使う人が触った」に数えない */
export const GUIDE_ATTRIBUTE = 'data-tutorial-guide'

/**
 * 画面の案内. steps は今の章の台本 (無ければ null). 台本が替わったら (章を替えた, 欄を閉じた) 案内をやめる
 */
export function useGuide(steps: readonly GuideStep[] | null) {
  const [state, dispatch] = useReducer(guideReducer, GUIDE_OFF)
  // アプリが光らせている要素 (手順をしている間)
  const pointed = useRef<Element | null>(null)
  // 案内を始めてから覚えておく値 (案内が作った問題). 始め直すと空に戻す
  const memo = useRef<GuideMemo>({ problem: null })
  // 使う人を待っている間に光らせる所の探し方 (待っていなければ null)
  const asked = useRef<((doc: Document) => Element | null) | null>(null)
  // 台本が替わったら案内をやめる
  useEffect(() => {
    dispatch({ type: 'stop' })
  }, [steps])
  const step = state.active && steps ? (steps[state.index] ?? null) : null
  const total = steps?.length ?? 0
  // 手順をする. 手順が替わるか止めたら (phase が running でなくなったら) 止める合図を送る
  const running = state.active && state.phase === 'running' && step !== null
  useEffect(() => {
    if (!running || step === null) return
    const controller = new AbortController()
    const { signal } = controller
    const delays = guideDelays()
    const point = async (element: Element) => {
      pointed.current = element
      element.scrollIntoView?.({ block: 'center', behavior: 'smooth' })
      await sleep(delays.point, signal)
    }
    const ctx: GuideContext = {
      signal,
      doc: document,
      memo: memo.current,
      point,
      type: async (element, text) => {
        await point(element)
        await typeText(element, text, signal, delays.char)
      },
      press: async (element) => {
        await point(element)
        if (signal.aborted) throw new GuideAborted()
        element.click()
      },
      waitUser: async (target, text, done) => {
        if (done()) return
        asked.current = target
        dispatch({ type: 'ask', text })
        try {
          // 使う人がするのを待つので, 時間の上限は置かない (止める合図で抜ける)
          while (!done()) await sleep(200, signal)
        } finally {
          asked.current = null
          if (!signal.aborted) dispatch({ type: 'asked' })
        }
      },
    }
    // 使う人が画面を触ったら止める (案内が送るイベントは isTrusted が false. 吹き出しの中の操作と,
    // 使う人を待っている間の操作は除く)
    const onTouch = (event: Event) => {
      if (!event.isTrusted || asked.current !== null) return
      if (event.target instanceof Element && event.target.closest(`[${GUIDE_ATTRIBUTE}]`)) return
      controller.abort()
      dispatch({ type: 'touched' })
    }
    document.addEventListener('pointerdown', onTouch, true)
    document.addEventListener('keydown', onTouch, true)
    step
      .run(ctx)
      .then(() => {
        if (!signal.aborted) dispatch({ type: 'finished', total })
      })
      .catch((error: unknown) => {
        if (signal.aborted || error instanceof GuideAborted) return
        dispatch({
          type: 'failed',
          message:
            error instanceof GuideMismatch
              ? error.message
              : '画面が案内の想定と違い、続けられませんでした。もう一度試すか、案内をやめて欄の手順で進めてください。',
        })
      })
    return () => {
      document.removeEventListener('pointerdown', onTouch, true)
      document.removeEventListener('keydown', onTouch, true)
      controller.abort()
    }
    // attempt が替わったら同じ手順でもやり直す
  }, [running, step, total, state.attempt])
  // 手順を替えたら, 前の手順で光らせた要素を外す
  useEffect(() => {
    pointed.current = null
  }, [state.index, state.active])
  /** 今光らせる要素. 手順をしている間はアプリが指した所, 待っている間は手順の光らせる所 */
  const currentTarget = useCallback((): Element | null => {
    if (step === null) return null
    if (state.phase === 'running' && asked.current !== null) return asked.current(document)
    if (state.phase === 'running') return pointed.current
    const target = step.target(document)
    return target ?? (pointed.current?.isConnected ? pointed.current : null)
  }, [step, state.phase])
  const start = useCallback(() => {
    memo.current = { problem: null }
    dispatch({ type: 'start' })
  }, [])
  const next = useCallback(() => dispatch({ type: 'next' }), [])
  const resume = useCallback(() => dispatch({ type: 'resume' }), [])
  const stop = useCallback(() => dispatch({ type: 'stop' }), [])
  return useMemo(
    () => ({
      ...state,
      available: steps !== null,
      step,
      total,
      currentTarget,
      start,
      next,
      resume,
      stop,
    }),
    [state, steps, step, total, currentTarget, start, next, resume, stop],
  )
}

/** useGuide が返す値 */
export type Guide = ReturnType<typeof useGuide>
