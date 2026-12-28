import { useCallback, useEffect, useRef, useState } from 'react'

import { stageApiBase } from '../stages'
import { SIGNED_OUT, failureText } from './auth'
import type { ProjectChange } from './location'

/** 問題の欄の 1 つ (問題の識別子と名前) */
export interface ProjectItem {
  id: string
  name: string
  /** 段に分けた問題の段の名前 (段が 1 つの問題では空) */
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
  /** 一覧を読み直す (読んでいる途中なら, 読み終えてからもう 1 回だけ読む) */
  reload: () => void
  /**
   * 一覧に無い問題をその 1 件だけ読んで一覧に足し, 一覧にあるかを渡す. 新しく作った問題を,
   * 全ての問題を確かめ直す一覧の読み直しを待たずに欄に出すため. 1 件を読めなかったときは,
   * 一覧を読み直して確かめる
   */
  include: (id: string, done: (found: boolean) => void) => void
}

/** 読み直した後に一覧を渡す相手 */
interface Waiter {
  /** 待つ読み直しの番号 (これより後の読み直しでもよい) */
  version: number
  done: (items: ProjectItem[] | null) => void
}

/** 1 件だけ読んで足した問題 */
interface Added {
  item: ProjectItem
  /** 足す前に一覧を読み始めた回数 */
  starts: number
}

/**
 * 読んでいる途中の一覧を待つ時間 (ミリ秒). 過ぎた後に読み直しを頼まれたら, 途中の分をやめて読み直す
 * (応答が返らないまま止まったときに, 後の読み直しまで止めないため)
 */
const LIST_WAIT_MS = 15_000

/**
 * 問題 1 件の応答から識別子と名前だけを取り出す (ML-Studio は問題の設定の形を読まない).
 * 段は, 一覧では名前の並び, 1 件の応答では名前を持つ値の並び
 */
function toItem(row: unknown): ProjectItem | null {
  if (!row || typeof row !== 'object') return null
  const { id, name, parts } = row as { id?: unknown; name?: unknown; parts?: unknown }
  if (typeof id !== 'string') return null
  const names = Array.isArray(parts)
    ? parts.map((part: unknown) =>
        part && typeof part === 'object' ? (part as { name?: unknown }).name : part,
      )
    : []
  return {
    id,
    name: typeof name === 'string' && name ? name : id,
    // 名前が文字でない段は選べないので除く (段が 1 つになれば段の欄を出さない)
    parts: names.filter((part): part is string => typeof part === 'string' && part !== ''),
  }
}

/** 一覧の応答から問題を取り出す */
function toItems(body: unknown): ProjectItem[] {
  if (!Array.isArray(body)) return []
  return body.flatMap((row: unknown) => toItem(row) ?? [])
}

/** 足した問題のうち, 一覧に無いものを先頭に入れる (一覧は更新の新しい順) */
function withAdded(items: ProjectItem[], added: Added[]): ProjectItem[] {
  const fresh = added.map((entry) => entry.item)
  return [...fresh.filter((item) => items.every((row) => row.id !== item.id)), ...items]
}

/** 問題 1 件を読む (読めなければ null) */
async function fetchItem(id: string): Promise<ProjectItem | null> {
  try {
    const response = await fetch(`${stageApiBase('problem')}/problems/${encodeURIComponent(id)}`)
    const item = response.ok ? toItem(await response.json()) : null
    return item?.id === id ? item : null
  } catch {
    return null
  }
}

/** 問題の設定の段階の API から問題の一覧を読む */
export function useProjects(): Projects {
  const [items, setItems] = useState<ProjectItem[]>([])
  const [error, setError] = useState<string | null>(null)
  const [listed, setListed] = useState(false)
  // 読み始めるたびに増やす (増えたら読む)
  const [turn, setTurn] = useState(0)
  // 最後に頼まれた読み直しの番号
  const latest = useRef(0)
  // 読んでいる途中か. 途中に頼まれた読み直しは, 重ねずに読み終えてから 1 回だけ読む
  // (取り消してもサーバーは計算を続けるので, 重ねると後の読み直しほど遅くなるため)
  const reading = useRef(true)
  // 読み始めた時刻と回数
  const startedAt = useRef(Infinity)
  const starts = useRef(0)
  // 読み直した後に一覧を渡す相手
  const waiters = useRef<Waiter[]>([])
  // 1 件だけ読んで足した問題 (足した後に読み始めた一覧が届くまで残す)
  const added = useRef<Added[]>([])

  useEffect(() => {
    const controller = new AbortController()
    reading.current = true
    startedAt.current = Date.now()
    starts.current += 1
    const start = starts.current
    // ここまでに頼まれた読み直しは, この 1 回で済む
    const version = latest.current
    // 待つ読み直しの番号がこの読み直しまでの相手に一覧を渡し, 途中に頼まれた分があれば読む
    const settle = (loaded: ProjectItem[] | null) => {
      const ready = waiters.current.filter((waiter) => waiter.version <= version)
      waiters.current = waiters.current.filter((waiter) => waiter.version > version)
      for (const waiter of ready) waiter.done(loaded)
      if (latest.current > version) setTurn((count) => count + 1)
      else reading.current = false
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
        const body = toItems(await response.json())
        if (controller.signal.aborted) return
        // 読み始めた後に足した問題は, この一覧にまだ無いことがあるので残す
        added.current = added.current.filter((entry) => entry.starts >= start)
        const loaded = withAdded(body, added.current)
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
  }, [turn])

  const reload = useCallback(() => {
    latest.current += 1
    if (reading.current && Date.now() - startedAt.current < LIST_WAIT_MS) return
    reading.current = true
    setTurn((count) => count + 1)
  }, [])

  const include = useCallback(
    (id: string, done: (found: boolean) => void) => {
      void fetchItem(id).then((item) => {
        if (item === null) {
          const has = (loaded: ProjectItem[] | null) =>
            loaded?.some((row) => row.id === id) ?? false
          waiters.current.push({ version: latest.current + 1, done: (loaded) => done(has(loaded)) })
          reload()
          return
        }
        const entry = { item, starts: starts.current }
        added.current = [entry, ...added.current.filter((other) => other.item.id !== id)]
        setItems((prev) => withAdded(prev, [entry]))
        done(true)
      })
    },
    [reload],
  )

  return { items, loaded: listed, error, reload, include }
}

/**
 * ML-Studio で選んだ問題 (URL の検索の引数が持つ) と, 選びを替える関数
 *
 * 欄で選んだときは履歴を増やして段階の頭を開く. 部品の `onProjectChange` で受けた値は一覧に
 * あるか null のときだけ採り, 履歴を置き換えて段階の中の経路を残す. 一覧に無いときはその 1 件を
 * 読んで確かめ, 無ければ選びを替えない (ML-Studio の project は替わらず, 部品には知らせが届かない)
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
  // 選びを頼んだ回数 (確かめる間に別の選びが入ったら, 前の知らせを採らないため)
  const asked = useRef(0)
  // 部品の知らせを確かめる一覧 (知らせる関数を替えずに今の一覧を読むため)
  const known = useRef(projects.items)
  useEffect(() => {
    known.current = projects.items
  }, [projects.items])
  const { include } = projects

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
      if (next === null || known.current.some((item) => item.id === next)) {
        change(next, 'replace')
        return
      }
      // 新しく作った問題は一覧の読み直しより先に知らせが届きうるので, 1 件だけ読んで確かめる
      const ticket = asked.current
      include(next, (found) => {
        if (ticket === asked.current && found) change(next, 'replace')
      })
    },
    [change, include],
  )

  return [project, select, accept]
}
