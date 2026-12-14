import { useCallback, useEffect, useState, useSyncExternalStore } from 'react'

import { readStorage, writeStorage } from '../lib/storage'
import { CHAPTERS } from './chapters'

/** チュートリアルの欄が開いているかと章の位置を残す localStorage の鍵 */
export const TUTORIAL_KEY = 'studio-tutorial'

/** チュートリアルの欄の状態 (chapter は欄の中の章の位置で 1 から数える. 0 から振る章の題の番号とは別) */
export interface TutorialState {
  open: boolean
  chapter: number
}

/** 欄を一度も開いていないときの状態 */
const INITIAL: TutorialState = { open: false, chapter: 1 }

/** 章の位置を 1 から章の数までに収める (章を減らした後の古い値でも開けるようにするため) */
export function clampChapter(chapter: number): number {
  if (!Number.isInteger(chapter)) return 1
  return Math.min(Math.max(chapter, 1), CHAPTERS.length)
}

/** localStorage から欄の状態を読む (読めない環境と形の合わない値では閉じた最初の章) */
export function readTutorial(): TutorialState {
  const raw = readStorage(TUTORIAL_KEY)
  if (raw === null) return INITIAL
  try {
    const value: unknown = JSON.parse(raw)
    if (typeof value !== 'object' || value === null) return INITIAL
    const { open, chapter } = value as Record<string, unknown>
    return {
      open: open === true,
      chapter: typeof chapter === 'number' ? clampChapter(chapter) : 1,
    }
  } catch {
    return INITIAL
  }
}

/**
 * チュートリアルの欄の状態. 開いているかと章は localStorage に残し, 再読み込みやアプリを開き直しても
 * 同じ章で開いたままにする. 畳んでいるかは残さず, 開き直したときは画面の幅で決める (重ねる幅では畳む)
 */
export function useTutorial() {
  const [state, setState] = useState<TutorialState>(readTutorial)
  // 重ねる幅で開き直したときは畳んだ形で始める (開いたままの欄が段階の画面を覆わないため)
  const [collapsed, setCollapsed] = useState(() => !isWide())
  // 別のタブで欄の開閉か章を替えたら読み直し, この欄も合わせる (他方の再読み込みで急に章が替わらないため).
  // storage のイベントは書いたタブには届かず, 他のタブにだけ届く. 鍵が null なのは localStorage を全て消したとき
  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key === TUTORIAL_KEY || event.key === null) setState(readTutorial())
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])
  const update = useCallback((next: TutorialState) => {
    writeStorage(TUTORIAL_KEY, JSON.stringify(next))
    setState(next)
  }, [])
  /** 欄を開く (章を渡さなければ前に読んでいた章) */
  const show = useCallback(
    (chapter?: number) => {
      setCollapsed(false)
      update({ open: true, chapter: clampChapter(chapter ?? state.chapter) })
    },
    [update, state.chapter],
  )
  /** 欄を閉じる (章は残し, 次に開いたときに同じ章から読めるようにする) */
  const hide = useCallback(() => {
    setCollapsed(false)
    update({ open: false, chapter: state.chapter })
  }, [update, state.chapter])
  /** 章を替える */
  const goChapter = useCallback(
    (chapter: number) => update({ open: true, chapter: clampChapter(chapter) }),
    [update],
  )
  return { ...state, collapsed, setCollapsed, show, hide, goChapter }
}

/**
 * 画面の幅が広い (960px 以上) か. 広い画面では欄 (360px) を段階の画面の横に並べ, 狭い画面では重ねて出す.
 * 960px なら段階の画面に 600px が残る
 */
export const WIDE_QUERY = '(min-width: 960px)'

/** 今の画面の幅が WIDE_QUERY に合うか (matchMedia の無い環境では広いとみなす) */
function isWide(): boolean {
  return typeof window.matchMedia === 'function' ? window.matchMedia(WIDE_QUERY).matches : true
}

/** 画面の幅が WIDE_QUERY に合うか (matchMedia の無い環境では広いとみなす) */
export function useWide(): boolean {
  return useSyncExternalStore((onChange) => {
    if (typeof window.matchMedia !== 'function') return () => {}
    const query = window.matchMedia(WIDE_QUERY)
    query.addEventListener('change', onChange)
    return () => query.removeEventListener('change', onChange)
  }, isWide)
}

/**
 * GitHub の docs/TUTORIAL.md へのリンクか. 段階の画面 (問題の設定の「まだ問題がありません」) が出すリンクを,
 * GitHub を開かずにチュートリアルの欄で開くために見分ける
 */
export function isTutorialDocUrl(href: string): boolean {
  try {
    const url = new URL(href)
    return (
      url.hostname === 'github.com' &&
      /\/ML-Studio\/blob\/[^/]+\/docs\/TUTORIAL\.md$/.test(url.pathname)
    )
  } catch {
    return false
  }
}
