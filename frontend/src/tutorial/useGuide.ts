import { useCallback, useEffect, useMemo, useReducer, useRef } from 'react'

import { createCursor, type GuideCursor } from './cursor'
import {
  GuideAborted,
  GuideMismatch,
  INSTANT_GUIDE,
  checkAbort,
  isVisible,
  openDialog,
  selectValue,
  sleep,
  typeText,
  waitPressable,
} from './driver'
import type { Box } from './place'
import { trace } from './trace'
import type { GuideContext, GuideMemo, GuideStep } from './script'

/**
 * 画面の案内の進め方. 「画面で案内する」で最初の手順が流れ,
 * 手順を終えたら最後の文を出したまま「次へ」を待つ. 「次へ」で次の手順が流れる.
 * - running: アプリが手順をしている (文を 1 つずつ替え, カーソルを動かして押す. 「次へ」は押せない).
 *   asking が null でなければ, 手順の途中で使う人がする所 (ファイルを選ぶ, 使う人が決める確認) を待っている
 * - ready: 手順を終え, 最後の文を出したまま「次へ」を待つ
 * - paused: アプリがしている間に使う人が画面を触ったので止めた (続きを任せるか, 自分で進めるかを選ぶ)
 * - error: 画面が台本どおりの形にならなかった (もう一度試すか, やめるかを選ぶ)
 * - done: 台本の最後の手順を終えた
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
  /**
   * 使う人を待ち終えた後も, 手順の次の文を出すまで吹き出しに出しておく, 最後に出した待つ文 (無ければ null).
   * 待ち終えたときに待つ前の文へ戻すと, 済んだ操作を語る文をもう一度出すため
   */
  waited: string | null
  /** 吹き出しに出している, 手順の文 (lines) の位置 (0 から) */
  line: number
}

/** 案内の状態を替える操作 */
export type GuideAction =
  | { type: 'start'; total: number }
  | { type: 'next'; total: number }
  | { type: 'finished'; total: number }
  | { type: 'touched' }
  | { type: 'failed'; message: string }
  | { type: 'resume'; line?: number }
  | { type: 'stop' }
  | { type: 'ask'; text: string }
  | { type: 'asked' }
  | { type: 'line'; line: number }

/** 案内を出していないときの状態 */
export const GUIDE_OFF: GuideState = {
  active: false,
  index: 0,
  phase: 'ready',
  message: null,
  attempt: 0,
  asking: null,
  waited: null,
  line: 0,
}

/** 案内の状態を 1 つの操作で替える (使う人の操作と, 手順の終わりの両方をここで受ける) */
export function guideReducer(state: GuideState, action: GuideAction): GuideState {
  switch (action.type) {
    case 'start':
      // 手順の無い台本では始めない (running のまま何も起きない形にしないため)
      if (action.total <= 0) return state
      return { ...GUIDE_OFF, active: true, phase: 'running', attempt: 1 }
    case 'stop':
      return GUIDE_OFF
    case 'next':
      if (!state.active || state.phase !== 'ready' || state.index + 1 >= action.total) return state
      return {
        ...state,
        index: state.index + 1,
        phase: 'running',
        attempt: state.attempt + 1,
        line: 0,
        waited: null,
      }
    case 'resume':
      if (!state.active || (state.phase !== 'paused' && state.phase !== 'error')) return state
      // 続ける手順の初めの文 (区切りの途中から流し直す手順は, 済んだ区切りの文を出さない)
      return {
        ...state,
        phase: 'running',
        message: null,
        attempt: state.attempt + 1,
        line: Math.max(0, action.line ?? 0),
        waited: null,
      }
    case 'finished':
      if (!state.active || state.phase !== 'running') return state
      // 「次へ」を待つ間は, 手順の最後の文を出す
      return {
        ...state,
        phase: state.index + 1 >= action.total ? 'done' : 'ready',
        asking: null,
        waited: null,
      }
    case 'touched':
      return state.active && state.phase === 'running' && state.asking === null
        ? { ...state, phase: 'paused', waited: null }
        : state
    case 'failed':
      return state.active && state.phase === 'running'
        ? { ...state, phase: 'error', message: action.message, asking: null, waited: null }
        : state
    case 'ask':
      return state.active && state.phase === 'running'
        ? { ...state, asking: action.text, waited: null }
        : state
    case 'asked':
      // 待ち終えても待つ前の文へ戻さず, 次の文を出すまで最後の待つ文を出しておく
      return state.asking === null ? state : { ...state, asking: null, waited: state.asking }
    case 'line':
      return state.active && state.phase === 'running' && action.line > state.line
        ? { ...state, line: action.line, waited: null }
        : state
  }
}

/**
 * 案内の速さ (ms). ユーザーが見て遅い, 早いと言ったら, ここだけを直す.
 * 目で追えるよう, カーソルは 1 秒から 2 秒 (画面の端から端まで) かけて動かし, 当ててから 3 秒置いて押し,
 * 押した後と画面が替わった後も 3 秒置く. 文は 1 字 250ms, 最低 5 秒出す. 入れる字は 1 字 90ms
 * (ユーザーが見て決めた値)
 */
export const GUIDE_TIMING = {
  /** 文を出しておく時間の, 1 字あたりの長さ */
  linePerChar: 250,
  /** 文を出しておく時間の下限 */
  lineMin: 5000,
  /** 文を替えるときのフェードアウトとフェードインの長さ (それぞれ) */
  fade: 300,
  /**
   * カーソルが押す所まで動く時間. 近い所は cursorMin, 画面の幅だけ離れた所は cursorMax で, 間は距離に
   * 合わせる (動かさなくてよいときは 0)
   */
  cursorMin: 1000,
  cursorMax: 2000,
  /**
   * 押す所が画面の外にあるときに, スクロールし終えるのを待つ時間. ブラウザがスクロールの終わり (scrollend) を
   * 知らせないときに使う. 知らせるときは, 知らせが来るまで scrollMax を上限に待つ
   */
  scroll: 600,
  scrollMax: 1500,
  /** カーソルを当ててから押すか入れるまでの間 */
  beforePress: 3000,
  /** 押した後と, 画面が替わった後の間 (画面が替わるのを目で追えるように) */
  afterPress: 3000,
  /** 1 字を入れる間 */
  char: 90,
  /** 入れ終えた後の間 */
  afterType: 500,
} as const

/** 案内の速さの値 (GUIDE_TIMING と同じ形) */
export type GuideTiming = { [key in keyof typeof GUIDE_TIMING]: number } & {
  /** フェード, カーソルの移動, スクロールを動きで見せるか */
  motion: boolean
}

/**
 * 今使う案内の速さ. e2e が INSTANT_GUIDE を置いたときは全て 0 にする (画面に出る文と操作は変えない).
 * 動きを減らす設定 (prefers-reduced-motion) のときは, フェード, カーソルの移動, スクロールの動きを省き,
 * 文を出しておく時間と押す前後の間は残す
 */
export function guideTiming(): GuideTiming {
  const instant = (window as unknown as Record<string, unknown>)[INSTANT_GUIDE] === true
  if (instant) {
    const zero = Object.fromEntries(Object.keys(GUIDE_TIMING).map((key) => [key, 0]))
    return { ...(zero as { [key in keyof typeof GUIDE_TIMING]: number }), motion: false }
  }
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true
  if (reduced)
    return {
      ...GUIDE_TIMING,
      fade: 0,
      cursorMin: 0,
      cursorMax: 0,
      scroll: 0,
      scrollMax: 0,
      motion: false,
    }
  return { ...GUIDE_TIMING, motion: true }
}

/** 文 text を出しておく時間 (ms. 字数で決め, 下限は lineMin) */
export function lineTime(text: string, timing: GuideTiming): number {
  return Math.max(timing.lineMin, Array.from(text).length * timing.linePerChar)
}

/**
 * カーソルが distance px 動く時間 (ms). cursorMin に, 画面の幅 width に対する距離の割合 (1 まで) だけ
 * cursorMax との差を足す. 動かさなくてよいときは 0
 */
export function cursorTime(
  distance: number,
  timing: GuideTiming,
  width = window.innerWidth,
): number {
  if (distance < 1) return 0
  const share = Math.min(1, distance / Math.max(1, width))
  return timing.cursorMin + (timing.cursorMax - timing.cursorMin) * share
}

/** カーソルを当てる位置 (幅の広い要素は左寄り) と, 要素の枠 (記録のため) */
function spotOf(element: Element): { x: number; y: number; rect: Box } {
  const rect = element.getBoundingClientRect()
  return {
    x: rect.left + Math.min(rect.width / 2, 60),
    y: rect.top + rect.height / 2,
    rect: { top: rect.top, left: rect.left, width: rect.width, height: rect.height },
  }
}

/** 当てた要素が大きく動いたときに, カーソルが付いていく時間 (ms) */
export const FOLLOW_MS = 150

/**
 * 当てたままの要素にカーソルを置いておけない理由. 画面から消えたら removed, 画面に残ったまま見えなくなったか
 * 大きさが 0 になったら (畳んだ欄, 閉じたダイアログの中) hidden. 置いておけるなら null
 */
export function goneReason(element: Element): 'removed' | 'hidden' | null {
  if (!element.isConnected) return 'removed'
  if (!isVisible(element)) return 'hidden'
  const rect = element.getBoundingClientRect()
  return rect.width === 0 && rect.height === 0 ? 'hidden' : null
}

/** 要素が画面の中に全て見えているか (見えていなければ, 押す前にスクロールする) */
function inView(element: Element): boolean {
  const rect = element.getBoundingClientRect()
  if (rect.width + rect.height === 0) return true
  return (
    rect.top >= 0 &&
    rect.left >= 0 &&
    rect.bottom <= window.innerHeight &&
    rect.right <= window.innerWidth
  )
}

/** 案内の部品 (吹き出し) の要素に付ける目印. この中の操作は「使う人が触った」に数えない */
export const GUIDE_ATTRIBUTE = 'data-tutorial-guide'

/**
 * 画面のイベントが使う人の操作か (案内が送るイベントは isTrusted が false). 単体テストで差し替えられるよう,
 * オブジェクトの関数にしておく (jsdom では isTrusted を true にできないため)
 */
export const guideEvents = {
  byUser: (event: Event): boolean => event.isTrusted,
}

/**
 * アプリが画面を操作している間 (operating が 1 以上) に使う人が画面を触ったら, 案内を止めるか. 吹き出しの中の
 * 操作と, 使う人を待っている間の操作は除く. 文を出して待っているだけの間は止めない
 */
export function touchStops(event: Event, operating: number, asking: boolean): boolean {
  if (operating <= 0 || asking || !guideEvents.byUser(event)) return false
  return !(event.target instanceof Element && event.target.closest(`[${GUIDE_ATTRIBUTE}]`))
}

/**
 * 画面の案内. steps は今の章の台本 (無ければ null). 台本が替わったら (章を替えた, 欄を閉じた) 案内をやめる
 */
export function useGuide(steps: readonly GuideStep[] | null) {
  const [state, dispatch] = useReducer(guideReducer, GUIDE_OFF)
  // アプリが光らせている要素 (手順をしている間と, 手順を終えて「次へ」を待つ間)
  const pointed = useRef<Element | null>(null)
  // 手順の最後にアプリがしたことが, 押すか入れるかだったか (読む所を指して終えた手順と分けるため). 使う人の
  // 操作か処理 (学習など) を待って済んだ所 (waitUser) も, 押して終えた所と同じく true にする. true の手順を
  // 終えて「次へ」を待つ間は, 次の手順で押す所を光らせる (nextTarget)
  const acted = useRef(false)
  // 案内を始めてから覚えておく値 (案内が作った問題). 始め直すと空に戻す
  const memo = useRef<GuideMemo>({ problem: null })
  // 使う人を待っている間に光らせる所の探し方 (待っていなければ null)
  const asked = useRef<((doc: Document) => Element | null) | null>(null)
  // カーソル (案内を出している間だけ置く)
  const cursor = useRef<GuideCursor | null>(null)
  // 吹き出しが最後に文を見せ始めた時刻 (フェードインを始めた時刻. 文を出しておく時間を, 見え始めてから測るため)
  const visible = useRef<{ text: string; at: number }>({ text: '', at: 0 })
  // 台本が替わったら案内をやめる
  useEffect(() => {
    dispatch({ type: 'stop' })
  }, [steps])
  // カーソルを当てたまま置いている要素 (着いてから, 次に動かすまで. 無ければ null)
  const resting = useRef<Element | null>(null)
  // 次に流す手順の初めの文の位置 (続けるときに手順が決める. 「次へ」と始めるときは 0)
  const startLine = useRef(0)
  // 案内を出している間だけカーソルを置く. 当てた要素がスクロール, 描き直し, 大きさの変化で動いたら,
  // カーソルも毎フレーム付いていく (光らせる枠は要素に付いて動くので, カーソルだけが離れて見えないように)
  useEffect(() => {
    if (!state.active) return
    const made = createCursor(document, GUIDE_ATTRIBUTE)
    cursor.current = made
    let request = 0
    const follow = () => {
      const element = resting.current
      const gone = element === null ? null : goneReason(element)
      if (gone !== null) {
        // 当てた要素が画面から消えたか, 残ったまま見えなくなった (押した後に描き直された, 欄を畳んだ,
        // ダイアログを閉じた) ときは, カーソルを次に指す所まで隠す (消えた要素の場所に残るか, 大きさが 0 の
        // 枠の位置 (画面の左上の角) へ動くと, 光らせる枠と離れて関係の無い所を指して見えるため)
        resting.current = null
        made.hide(guideTiming().motion)
        trace('rest-end', { reason: gone })
        trace('hide', { reason: gone })
      } else if (element !== null && !made.hidden()) {
        const at = spotOf(element)
        const now = made.position()
        const gap = Math.hypot(at.x - now.x, at.y - now.y)
        if (gap > 1) {
          // 押した後にボタンが動いた (「確定」が「修正」に替わって上へ移るなど) ように大きく動いたときは,
          // 跳ばずに短く動いて付いていく. 少しのずれ (スクロール) と, 動きを減らす設定のときはすぐ合わせる
          made.move(at.x, at.y, gap > 30 && guideTiming().motion ? FOLLOW_MS : 0)
          trace('follow', { x: at.x, y: at.y, rect: at.rect })
        }
      }
      request = window.requestAnimationFrame(follow)
    }
    request = window.requestAnimationFrame(follow)
    return () => {
      window.cancelAnimationFrame(request)
      resting.current = null
      made.remove()
      if (cursor.current === made) cursor.current = null
    }
  }, [state.active])
  // カーソルは指すときだけ出す. 手順を終えて「次へ」を待つ間, 止めた間, 最後の手順を終えた後 (running でない
  // 間) は隠し, 次に指す所 (point) でフェードインして出す. 待つ間は吹き出しと光らせる所が次に押す所へ移るので,
  // 前に押した所に残ると, そこを指して見えるため
  useEffect(() => {
    if (!state.active || state.phase === 'running') return
    resting.current = null
    const made = cursor.current
    if (made === null || made.hidden()) return
    made.hide(guideTiming().motion)
    trace('hide', { reason: state.phase })
  }, [state.active, state.phase])
  const step = state.active && steps ? (steps[state.index] ?? null) : null
  const total = steps?.length ?? 0
  // 手順をする. 手順が替わるか止めたら (phase が running でなくなったら) 止める合図を送る
  const running = state.active && state.phase === 'running' && step !== null
  useEffect(() => {
    if (!running || step === null) return
    const controller = new AbortController()
    const { signal } = controller
    const timing = guideTiming()
    const lines = step.lines
    pointed.current = null
    acted.current = false
    // 出している文の位置と, その文を出した時刻 (続けるときは, 手順が決めた初めの文から)
    const firstLine = Math.min(startLine.current, lines.length - 1)
    let shown = firstLine
    let shownAt = Date.now()
    // 使う人を待ち終えた後に出しておく待つ文と, その文を出した時刻 (次の文を出すまで. 無ければ null)
    let held: { text: string; at: number } | null = null
    // 文を出し終える時刻. 吹き出しが文を見せ始めてから (フェードインを終えてから), 文を出しておく時間だけ
    // 出す. 吹き出しがまだ見せていなければ, フェードアウトとフェードインの間を足した時刻で見積もる
    const untilShown = (text: string, at: number) => {
      const seen = visible.current
      const start =
        seen.text === text && seen.at >= at ? seen.at + timing.fade : at + timing.fade * 2
      return start + lineTime(text, timing)
    }
    // 今出している文を出し終える時刻 (待ち終えた後は, 出しておく待つ文の物)
    const shownUntil = () =>
      held !== null ? untilShown(held.text, held.at) : untilShown(lines[shown] ?? '', shownAt)
    // アプリが画面を操作している数 (point, type, press の中). 使う人が触って止めるのは, この間だけ
    let operating = 0
    // 手順の中で一度でも画面を操作したか (済んだ所を飛ばした手順では, 起きていない操作を語る文を流さない)
    let operated = false
    const operate = async <T>(work: () => Promise<T>): Promise<T> => {
      operating += 1
      operated = true
      try {
        return await work()
      } finally {
        operating -= 1
      }
    }
    // ctx.say で押す所と一緒に出すよう頼まれた文と, その押す所. 押す所は, その文を出すときに光らせる
    // (前の文を出している間に光らせる所を移すと, 吹き出しの文と光らせる所が食い違うため)
    let nearFor: { line: number; element: Element } | null = null
    // 押した時刻か, 画面が替わった (URL が替わった, ダイアログが開いたか閉じた) 時刻. その後は, 次の文と
    // カーソルの動きまで間を置く (押した所と替わった画面を目で追えるように)
    let changedAt = 0
    const watcher = new MutationObserver((records) => {
      if (!records.some((record) => (record.target as Element).tagName === 'DIALOG')) return
      changedAt = Date.now()
      // ダイアログが開いたか閉じたら, カーソルは次に指す所まで出さない (元の場所に残ると, 吹き出しなど
      // 関係の無い所を指して見えるため)
      cursor.current?.hide(timing.motion)
      trace('hide', { reason: 'dialog' })
    })
    watcher.observe(document.body, { subtree: true, attributes: true, attributeFilter: ['open'] })
    // 画面 (URL) が替わったときも, ダイアログの開閉と同じく次に指す所までカーソルを隠す. 新しい画面を描き終わるのを
    // 待たずに, 替わったらすぐ隠す (描く間はタイマーが遅れるので, タイマーで見るとカーソルが押した所に残るため).
    // 替わったことは, Navigation API のイベント (currententrychange) と, 押した直後に URL を見ることで, すぐ
    // 分かる. イベントの無いブラウザでは, 次のタイマーで見る
    let hiddenPath = document.location?.pathname ?? ''
    const hideOnUrl = () => {
      const now = document.location?.pathname ?? ''
      if (now === hiddenPath) return
      hiddenPath = now
      cursor.current?.hide(timing.motion)
      trace('hide', { reason: 'url' })
    }
    const navigation = (window as unknown as { navigation?: EventTarget }).navigation
    navigation?.addEventListener('currententrychange', hideOnUrl)
    // 間を置く起点 (changedAt) は, タイマーで URL を見て, 画面が替わったと分かった時刻にする (タイマーは新しい画面を
    // 描き終えてから動くので, 描き終えた画面を目で追う間を置ける)
    let path = hiddenPath
    const poll = window.setInterval(() => {
      hideOnUrl()
      const now = document.location?.pathname ?? ''
      if (now === path) return
      path = now
      changedAt = Date.now()
    }, 50)
    const settle = async (until: () => number = () => 0) => {
      for (;;) {
        const wait = Math.max(until(), changedAt + timing.afterPress) - Date.now()
        if (wait <= 0) return
        await sleep(wait, signal)
      }
    }
    // 押す所が画面の外にあれば, 画面の中ほどへスクロールし, スクロールし終えるまで待つ
    const reveal = async (element: Element) => {
      if (inView(element)) return
      if (!timing.motion) {
        element.scrollIntoView?.({ block: 'center', behavior: 'auto' })
        await sleep(timing.scroll, signal)
        return
      }
      // スクロールの終わりの知らせ, 上限の時間, 止める合図のうち, 先に来たもので抜ける
      const limit = 'onscrollend' in window ? timing.scrollMax : timing.scroll
      let ended = () => {}
      let timer = 0
      const done = new Promise<void>((resolve) => {
        ended = () => resolve()
        timer = window.setTimeout(resolve, limit)
      })
      document.addEventListener('scrollend', ended, true)
      signal.addEventListener('abort', ended)
      try {
        element.scrollIntoView?.({ block: 'center', behavior: 'smooth' })
        await done
        checkAbort(signal)
      } finally {
        window.clearTimeout(timer)
        document.removeEventListener('scrollend', ended, true)
        signal.removeEventListener('abort', ended)
      }
    }
    // 出すよう頼まれた文の位置 (cue と say). 文は前の文を出し終えてから, 1 つずつ出す
    const last = lines.length - 1
    let goal = firstLine
    // 何も操作しなかった手順で最後の文に替えたら, cue で頼まれていた文を流さない
    let skipping = false
    // 次に出す文の番号の下限 (jump で飛ばした文は出さない)
    let floor = firstLine
    let pumping: Promise<void> | null = null
    // 押す所 near を光らせる (吹き出しもその近くへ移る)
    const aim = (near: Element) => {
      pointed.current = near
      acted.current = false
      trace('point', { near: true })
    }
    // 光らせた押す所が画面の外にあればスクロールし, スクロールし終えたときに画面の中にあるかを記録する
    const show = async (near: Element, line: number) => {
      await reveal(near)
      trace('near', { line, inView: inView(near) })
    }
    const pump = (): Promise<void> => {
      if (pumping !== null) return pumping
      if (shown >= goal) return Promise.resolve()
      let run: Promise<void> | null = null
      run = (async () => {
        try {
          while (shown < goal && !skipping) {
            await settle(shownUntil)
            if (skipping) break
            shown = Math.max(shown + 1, floor)
            shownAt = Date.now()
            held = null
            // 押す所と一緒に頼まれた文を出すときは, 文と一緒に押す所を光らせる. 画面の外にあれば, 文を替えて
            // からスクロールする (光らせる所が替わるときは, 吹き出しは光らせる所が止まってから出る.
            // Spotlight.tsx)
            const near = nearFor !== null && shown >= nearFor.line ? nearFor.element : null
            if (near !== null) {
              nearFor = null
              aim(near)
            }
            trace('line', {
              index: state.index,
              line: shown,
              text: lines[shown],
              near: near !== null,
            })
            dispatch({ type: 'line', line: shown })
            if (near !== null) await show(near, shown)
          }
        } finally {
          // 終えた後に頼まれた文は, 次の pump で出す
          if (pumping === run) pumping = null
        }
      })()
      pumping = run
      return run
    }
    const cue = (line: number) => {
      goal = Math.max(goal, Math.min(line, last))
      // 止める合図で抜けたときは, 手順の方が GuideAborted で止まるので, ここでは受け流す
      pump().catch(() => {})
    }
    const jump = (line: number) => {
      floor = Math.max(floor, Math.min(line, last))
    }
    const say = async (line: number, near?: Element | null) => {
      const want = Math.min(line, last)
      if (near && shown >= want) {
        // 既に出した文の番号で頼まれたときは, 押す所をすぐ光らせる
        aim(near)
        await show(near, shown)
      } else if (near) nearFor = { line: want, element: near }
      cue(line)
      while (shown < want) {
        checkAbort(signal)
        await pump()
      }
      // 替えた文がフェードインし終えるまで待つ
      await sleep(Math.max(0, shownAt + timing.fade * 2 - Date.now()), signal)
    }
    // カーソルを当てる位置 (幅の広い要素は左寄り)
    const point = async (element: Element) => {
      await settle()
      await operate(async () => {
        pointed.current = element
        acted.current = false
        resting.current = null
        trace('point', { near: false })
        await reveal(element)
        // 指す要素が見えない (畳んだ欄, 閉じたダイアログの中で大きさが 0) ときは, カーソルを動かさずに隠したまま
        // にする (大きさが 0 の枠の位置, 画面の左上の角へ動くと, 関係の無い所を指して見えるため). 案内の流れは
        // 見えるときと同じく進める
        const hide = (reason: 'removed' | 'hidden') => {
          cursor.current?.hide(timing.motion)
          trace('hide', { reason })
        }
        const before = goneReason(element)
        if (before !== null) {
          hide(before)
          await sleep(timing.beforePress, signal)
          return
        }
        const { x, y } = spotOf(element)
        const now = cursor.current?.position() ?? { x, y }
        // 隠しているカーソル (作ったばかりのとき, 「次へ」を待つ間に隠したとき, ダイアログの開閉で隠したとき)
        // は, 動かさずに当てる所でフェードインして出す
        const hidden = cursor.current?.hidden() === true
        const ms = hidden ? timing.fade : cursorTime(Math.hypot(x - now.x, y - now.y), timing)
        trace('move', { from: now, to: { x, y }, ms, inView: inView(element), appear: hidden })
        cursor.current?.move(x, y, hidden ? 0 : ms, hidden ? timing.fade : 0)
        await sleep(ms, signal)
        // 動いている間にスクロールか描き直しで要素がずれたら, 着いた所で置き直す. 着いた後は, 要素が動いても
        // 付いていく (resting). 動いている間に見えなくなったら, そこで隠す
        const after = goneReason(element)
        if (after !== null) {
          hide(after)
          await sleep(timing.beforePress, signal)
          return
        }
        const at = spotOf(element)
        // 動いている間にダイアログが開くか画面が替わってカーソルを隠したときは, 置き直さない (隠したカーソルを
        // 動かすと, その場で出るため)
        if (cursor.current?.hidden() !== true && Math.hypot(at.x - x, at.y - y) > 2)
          cursor.current?.move(at.x, at.y, 0)
        resting.current = element
        trace('arrive', at)
        await sleep(timing.beforePress, signal)
      })
    }
    const ctx: GuideContext = {
      signal,
      doc: document,
      memo: memo.current,
      say,
      cue,
      jump,
      point,
      type: async (element, text) => {
        await point(element)
        if (element.value === text) {
          // 既に入っている値は入れ直さないが, 入れ終えた所として扱う
          acted.current = true
          return
        }
        await operate(async () => {
          trace('type', { chars: Array.from(text).length })
          await typeText(element, text, signal, timing.char)
          trace('typed')
        })
        acted.current = true
        await sleep(timing.afterType, signal)
      },
      press: async (element) => {
        await point(element)
        await waitPressable(element, signal)
        if (signal.aborted) throw new GuideAborted()
        await operate(async () => {
          cursor.current?.tap(timing.motion)
          trace('press', {
            name: element.textContent?.trim().slice(0, 30) ?? '',
            inView: inView(element),
          })
          element.click()
          // 押して画面が替わったら, タイマーを待たずにすぐカーソルを隠す
          hideOnUrl()
        })
        acted.current = true
        // 押した後も, 画面が替わった後と同じく, 次の文とカーソルの動きまで間を置く
        changedAt = Date.now()
        await sleep(timing.afterPress, signal)
      },
      choose: async (element, value) => {
        await point(element)
        if (signal.aborted) throw new GuideAborted()
        await operate(async () => {
          trace('choose', { value })
          selectValue(element, value)
        })
        acted.current = true
      },
      waitUser: async (target, text, done) => {
        if (done()) return
        // 今の文を出し終えてから, 待つ文に替える. 出し終えるまでに使う人が済ませていたら, 待つ文は出さない
        await settle(shownUntil)
        if (done()) {
          // 使う人がしたことか待った処理で済んだので, 下で待ち終えたときと同じく扱う
          acted.current = true
          return
        }
        asked.current = target
        const texts = typeof text === 'string' ? [text] : text
        // 最後に出した待つ文と, その文を出した時刻
        let said: { text: string; at: number } | null = null
        try {
          // 待つ間の文も 1 つずつ替え (前の文を出しておく時間を待つ), 最後の文を出したまま待つ.
          // 使う人が先に済ませたら, 残りの文は出さない
          for (const [index, line] of texts.entries()) {
            const at = Date.now()
            const final = index === texts.length - 1
            said = { text: line, at }
            trace('ask', { text: line, last: final })
            dispatch({ type: 'ask', text: line })
            if (final) break
            while (!done() && Date.now() < untilShown(line, at))
              await sleep(Math.min(200, Math.max(1, untilShown(line, at) - Date.now())), signal)
            if (done()) break
          }
          // 使う人がするのを待つので, 時間の上限は置かない (止める合図で抜ける)
          while (!done()) await sleep(200, signal)
          // 使う人がしたこと (押す, チェックを入れる) か待った処理で済んだので, 押して終えた手順と同じく扱う. この
          // 待ちで手順を終えたら, 「次へ」を待つ間は, 使う人を待つ間に光らせた所でなく, 次の手順で押す所を光らせる
          acted.current = true
          // 待ち終えたら, 待つ前の文へ戻さず, 次の文を出すまで最後の待つ文を出しておく (次の文は, その文を
          // 出しておく時間が過ぎてから出す)
          held = said
          trace('asked', { text: said?.text })
        } finally {
          asked.current = null
          if (!signal.aborted) dispatch({ type: 'asked' })
        }
      },
    }
    // アプリが画面を操作している間に使う人が画面を触ったら止める (touchStops)
    const onTouch = (event: Event) => {
      if (!touchStops(event, operating, asked.current !== null)) return
      controller.abort()
      dispatch({ type: 'touched' })
    }
    // 済んだ所を飛ばして何も操作しなかった手順は, 途中の文 (起きていない操作) を流さず, 最後の文に替える
    const skipToLast = async () => {
      if (shown >= last) return
      // cue で頼まれて流れている途中の文も止め, 最後の文に替える
      skipping = true
      await settle()
      checkAbort(signal)
      goal = last
      shown = last
      shownAt = Date.now()
      held = null
      trace('line', {
        index: state.index,
        line: shown,
        text: lines[shown],
        near: false,
        skipped: true,
      })
      dispatch({ type: 'line', line: shown })
    }
    document.addEventListener('pointerdown', onTouch, true)
    document.addEventListener('keydown', onTouch, true)
    trace('step', { index: state.index, text: lines[shown] })
    step
      .run(ctx)
      // 手順の後に残った文も, 順に出してから止まる. 何も操作しなかった手順は最後の文だけを出す
      .then(() => (operated ? say(last) : skipToLast()))
      // 最後の文を出しておく時間が過ぎてから「次へ」を押せるようにする. 文が 1 つだけの手順は待たずに
      // 「次へ」を押せるようにする (長い文を読み終えた人を待たせないため)
      .then(() => (lines.length > 1 ? settle(shownUntil) : undefined))
      .then(() => {
        if (signal.aborted) return
        trace('ready', {
          index: state.index,
          line: shown,
          last: shown === last,
          acted: acted.current,
        })
        dispatch({ type: 'finished', total })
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
      watcher.disconnect()
      navigation?.removeEventListener('currententrychange', hideOnUrl)
      window.clearInterval(poll)
      document.removeEventListener('pointerdown', onTouch, true)
      document.removeEventListener('keydown', onTouch, true)
      controller.abort()
    }
    // attempt が替わったら同じ手順でもやり直す
  }, [running, step, total, state.attempt, state.index])
  // 案内をやめたら, 光らせた要素を外す
  useEffect(() => {
    if (!state.active) pointed.current = null
  }, [state.active])
  /**
   * 「次へ」を待つ間に光らせる, 次の手順で最初に押す所 (次の手順の firstTarget, 無ければ target). 押すか入れるか,
   * 使う人か処理を待つかで終えた手順の後だけ使う (読む所を指して終えた手順では, 読む所を光らせたままにするため).
   * 次の手順で押す所がまだ画面に無いか見えないとき, 開いているダイアログの外にあるときは null (前の置き方の
   * ままにする)
   */
  const nextTarget = useCallback((): Element | null => {
    if (state.phase !== 'ready' || !acted.current || steps === null) return null
    const coming = steps[state.index + 1]
    const element = (coming?.firstTarget ?? coming?.target)?.(document) ?? null
    if (element === null || goneReason(element) !== null) return null
    const dialog = openDialog()
    return dialog === null || dialog.contains(element) ? element : null
  }, [steps, state.index, state.phase])
  /**
   * 今光らせる要素. 使う人を待っている間は待つ所. 押すか入れるかで手順を終えて「次へ」を待つ間は, 次の手順で
   * 押す所 (nextTarget. 吹き出しもその近くへ移る). 文ごとに光らせる所を決めた手順 (lineTargets) は, 吹き出しに
   * 出している文の物. 他はアプリが最後に指した所. まだ指していなければ手順で最初に押す所 (firstTarget, 無ければ
   * target), 指した所が画面から消えたときは手順の光らせる所 (target). 何も指さないまま止まったとき (paused,
   * error) も, 手順の光らせる所 (target)
   */
  const currentTarget = useCallback((): Element | null => {
    if (step === null) return null
    if (state.phase === 'running' && asked.current !== null) return asked.current(document)
    const ahead = nextTarget()
    if (ahead !== null) return ahead
    if (step.lineTargets !== undefined) return step.lineTargets[state.line]?.(document) ?? null
    const last = pointed.current
    if (last !== null) return last.isConnected ? last : step.target(document)
    // 止まったときは, 手順の光らせる所 (target). 区切りをつないだ手順 (joinParts) の firstTarget は, 流していない間は
    // 最初の区切りの物を返すので, 止まった区切りより前の区切りの所 (手順の最初の欄など) に吹き出しが寄るため
    if (state.phase === 'paused' || state.phase === 'error') return step.target(document)
    // まだ何も指していなければ, 手順で最初に押す所 (「次へ」を待つ間に光らせていた所)
    return (step.firstTarget ?? step.target)(document)
  }, [step, state.phase, state.line, nextTarget])
  const start = useCallback(() => {
    memo.current = { problem: null }
    startLine.current = 0
    dispatch({ type: 'start', total })
  }, [total])
  const next = useCallback(() => {
    // 次の手順が流れ始めたときに, 前の手順で指した所へ枠と吹き出しが一度戻らないよう, 先に外す
    // (次の手順では, 指すまで手順で最初に押す所 (firstTarget, 無ければ target), つまり待つ間に光らせていた所を
    // 光らせる)
    pointed.current = null
    startLine.current = 0
    dispatch({ type: 'next', total })
  }, [total])
  const resume = useCallback(() => {
    const line = step?.firstLine?.(memo.current, document) ?? 0
    startLine.current = line
    dispatch({ type: 'resume', line })
  }, [step])
  const stop = useCallback(() => dispatch({ type: 'stop' }), [])
  /**
   * 吹き出しが文 text を見せ始めたときに呼ぶ (Spotlight.tsx). at は見せ始めた時刻. 文を出している途中で
   * 吹き出しを消して移したときは, 消していた間だけ後ろへずらした時刻
   */
  const onShown = useCallback((text: string, at: number = Date.now()) => {
    visible.current = { text, at }
  }, [])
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
      onShown,
    }),
    [state, steps, step, total, currentTarget, start, next, resume, stop, onShown],
  )
}

/** useGuide が返す値 */
export type Guide = ReturnType<typeof useGuide>
