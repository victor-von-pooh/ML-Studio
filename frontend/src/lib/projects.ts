import { useCallback, useEffect, useRef, useState } from 'react'

import { stageApiBase } from '../stages'
import { SIGNED_OUT, failureText } from './auth'
import type { ProjectChange } from './location'

/** 問題の欄の 1 つ (問題の識別子と名前) */
export interface ProjectItem {
  id: string
  name: string
  /** 段に分けた問題の段の名前 (段が 1 つの問題では空. docs/DESIGN.md の「問題と段」) */
  parts: string[]
}

/** 問題の一覧の状態 */
export interface Projects {
  /** 一覧 (読み込む前は空. 読めなかったときは前に読めた一覧) */
  items: ProjectItem[]
  /** 一覧を読めたことがあるか (読む前と読めないままの間は false) */
  loaded: boolean
  /** 読めなかったときの文 (読めたら null) */
  error: string | null
  /** 一覧を読み直す */
  reload: () => void
  /**
   * 一覧を読み直し, 読み直した後の一覧を渡す (読めなかったときは null. 途中で次の読み直しが
   * 始まったときは, その読み直しの後に渡す)
   */
  reloadThen: (done: (items: ProjectItem[] | null) => void) => void
}

/** 読み直した後に一覧を渡す相手 */
interface Waiter {
  /** 待つ読み直しの番号 (これより後の読み直しでもよい) */
  version: number
  done: (items: ProjectItem[] | null) => void
}

/** 一覧の応答から識別子と名前だけを取り出す (ML-Studio は問題の設定の形を読まない) */
function toItems(body: unknown): ProjectItem[] {
  if (!Array.isArray(body)) return []
  return body.flatMap((row: unknown) => {
    if (!row || typeof row !== 'object') return []
    const { id, name, parts } = row as { id?: unknown; name?: unknown; parts?: unknown }
    if (typeof id !== 'string') return []
    return [
      {
        id,
        name: typeof name === 'string' && name ? name : id,
        // 名前が文字でない段は選べないので除く (段が 1 つになれば段の欄を出さない)
        parts: Array.isArray(parts)
          ? parts.filter((part): part is string => typeof part === 'string' && part !== '')
          : [],
      },
    ]
  })
}

/** 問題の設定の段階の API から問題の一覧を読む */
export function useProjects(): Projects {
  const [items, setItems] = useState<ProjectItem[]>([])
  const [error, setError] = useState<string | null>(null)
  const [listed, setListed] = useState(false)
  // 読み直すたびに増やす (増えたら読む)
  const [version, setVersion] = useState(0)
  // 最後に頼んだ読み直しの番号 (読み直しを頼んだ相手に番号を渡すため)
  const latest = useRef(0)
  // 読み直した後に一覧を渡す相手
  const waiters = useRef<Waiter[]>([])

  useEffect(() => {
    const controller = new AbortController()
    // 待つ読み直しの番号がこの読み直しまでの相手に一覧を渡す
    const settle = (loaded: ProjectItem[] | null) => {
      const ready = waiters.current.filter((waiter) => waiter.version <= version)
      waiters.current = waiters.current.filter((waiter) => waiter.version > version)
      for (const waiter of ready) waiter.done(loaded)
    }
    fetch(`${stageApiBase('problem')}/problems`, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok)
          throw new Error(
            failureText(
              response,
              `問題の一覧を読めません (${response.status})。画面を開き直してください。`,
              // 上部のバーの欄なので短い文にする (開く URL は本文の欄が知らせる)
              SIGNED_OUT,
            ),
          )
        const loaded = toItems(await response.json())
        if (controller.signal.aborted) return
        setItems(loaded)
        setListed(true)
        setError(null)
        settle(loaded)
      })
      .catch((reason: unknown) => {
        // 読めなかったときは前の一覧を残す (選びが一覧に無いように見せないため)
        if (controller.signal.aborted) return
        setError(reason instanceof Error ? reason.message : String(reason))
        settle(null)
      })
    return () => controller.abort()
  }, [version])

  const reload = useCallback(() => {
    latest.current += 1
    setVersion(latest.current)
  }, [])

  const reloadThen = useCallback(
    (done: (loaded: ProjectItem[] | null) => void) => {
      waiters.current.push({ version: latest.current + 1, done })
      reload()
    },
    [reload],
  )

  return { items, loaded: listed, error, reload, reloadThen }
}

/**
 * ML-Studio で選んだ問題 (URL の検索の引数が持つ) と, 選びを替える関数
 *
 * 欄で選んだときは履歴を増やして段階の頭を開く. 部品の `onProjectChange` で受けた値は一覧に
 * あるか null のときだけ採り, 履歴を置き換えて段階の中の経路を残す. 一覧に無いときは一覧を
 * 読み直し, 読み直しても無ければ選びを替えない (ML-Studio の project は替わらず, 部品には知らせが届かない)
 *
 * @param projects - 問題の一覧
 * @param project - URL の検索の引数で選んだ問題
 * @param change - URL の問題を替える関数
 * @returns 選んだ問題, 欄で選んだときの関数, 部品が知らせたときの関数
 */
export function useSelectedProject(
  projects: Projects,
  project: string | null,
  change: ProjectChange,
): [string | null, (project: string | null) => void, (project: string | null) => void] {
  // 選びを頼んだ回数 (読み直しの間に別の選びが入ったら, 前の知らせを採らないため)
  const asked = useRef(0)
  // 部品の知らせを確かめる一覧 (知らせる関数を替えずに今の一覧を読むため)
  const known = useRef(projects.items)
  useEffect(() => {
    known.current = projects.items
  }, [projects.items])
  const { reloadThen } = projects

  const select = useCallback(
    (next: string | null) => {
      asked.current += 1
      change(next, 'push')
    },
    [change],
  )

  const accept = useCallback(
    (next: string | null) => {
      asked.current += 1
      const has = (items: ProjectItem[]) => items.some((item) => item.id === next)
      if (next === null || has(known.current)) {
        change(next, 'replace')
        return
      }
      // 新しく作った問題は一覧の読み直しより先に知らせが届きうるので, 読み直して確かめる
      const ticket = asked.current
      reloadThen((items) => {
        if (ticket === asked.current && items !== null && has(items)) change(next, 'replace')
      })
    },
    [change, reloadThen],
  )

  return [project, select, accept]
}
