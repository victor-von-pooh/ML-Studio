import { useCallback, useEffect, useRef, useState } from 'react'

import { failureText } from './auth'

/** つないでいるスマホの 1 台 (一覧の応答から画面が使う値だけ) */
export interface MobileDevice {
  id: string
  name: string
  /** つないだ時刻 (時差付きの ISO 8601. 読めないときは null) */
  pairedAt: string | null
  /** 最後に使った時刻 (まだ使っていないときは null) */
  lastUsedAt: string | null
  /** 手で決めた固定のトークンの 1 台か */
  fixed: boolean
}

/** つないでいるスマホの一覧の状態 */
export interface MobileDevices {
  /** 一覧を出せるか (--mobile で起動したときだけ true. 読めないときは false) */
  available: boolean
  /** 一覧 (交換が新しい順) */
  items: MobileDevice[]
  /** 一覧を読み直せなかったときの文 (読めたら null) */
  error: string | null
  /** 切り離しの後の読み直しが終わるまで true */
  reloading: boolean
  /** 一覧を読み直す */
  reload: () => void
  /** 1 台を切り離して一覧を読み直す (切り離せなかったときの文を返す. 成功は null) */
  detach: (id: string) => Promise<string | null>
}

/** つないでいるスマホの API の経路 (--mobile の起動だけに載る) */
export const DEVICES_URL = '/api/mobile-devices'

/** --mobile の起動かを返す経路 (載っていないときも 404 にならない) */
export const ENABLED_URL = '/api/mobile-enabled'

/** 画面が見えている間に一覧を読み直す間隔 (ミリ秒) */
export const REFRESH_MS = 30_000

/** 切り離せなかったときの既定の文 */
const DETACH_FAILED = 'スマホを切り離せませんでした。もう一度試してください。'

/** 時刻の文字から画面に出す 「年-月-日 時:分」を作る (読めないときは null) */
export function formatTime(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const match = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(value)
  return match ? `${match[1]} ${match[2]}` : null
}

/** 一覧の応答から 1 台ずつの値を取り出す (トークンは応答に無い) */
function toDevices(body: unknown): MobileDevice[] {
  const rows = (body as { items?: unknown } | null)?.items
  if (!Array.isArray(rows)) return []
  return rows.flatMap((row: unknown) => {
    if (!row || typeof row !== 'object') return []
    const { id, name, paired_at, last_used_at, fixed } = row as Record<string, unknown>
    if (typeof id !== 'string') return []
    return [
      {
        id,
        name: typeof name === 'string' && name ? name : id,
        pairedAt: formatTime(paired_at),
        lastUsedAt: formatTime(last_used_at),
        fixed: fixed === true,
      },
    ]
  })
}

/** 応答の `detail` が文ならそれを返す (無ければ null) */
async function detailOf(response: Response): Promise<string | null> {
  try {
    const body: unknown = await response.json()
    const detail = (body as { detail?: unknown } | null)?.detail
    return typeof detail === 'string' ? detail : null
  } catch {
    return null
  }
}

/**
 * つないでいるスマホの一覧を読む (画面のトークンの Cookie で呼ぶ)
 *
 * --mobile の起動かを先に読み (読めなかったときも出さない), 起動のときだけ一覧を読む
 * (載っていない一覧を呼んで 404 を出さないため). 一覧を読めなかったとき
 * (通信の失敗など) は, 最初なら出さず, 一度読めた後なら前の一覧を残して理由を出す.
 * 読めた後は, 画面が見えている間だけ REFRESH_MS ごとに読み直す
 */
export function useMobileDevices(): MobileDevices {
  const [available, setAvailable] = useState(false)
  const [items, setItems] = useState<MobileDevice[]>([])
  const [error, setError] = useState<string | null>(null)
  const [version, setVersion] = useState(0)
  const [reloading, setReloading] = useState(false)
  const loaded = useRef(false)
  // --mobile の起動と分かったか
  const known = useRef(false)

  useEffect(() => {
    const controller = new AbortController()
    const enabled = async () => {
      const response = await fetch(ENABLED_URL, { signal: controller.signal })
      if (!response.ok) return false
      const body: unknown = await response.json()
      return (body as { enabled?: unknown } | null)?.enabled === true
    }
    // --mobile の起動と分かった後の読み直しでは, 起動かの確認を省く
    const start = known.current ? Promise.resolve(true) : enabled()
    start
      .then(async (on) => {
        if (!on || controller.signal.aborted) return
        known.current = true
        const response = await fetch(DEVICES_URL, { signal: controller.signal })
        if (controller.signal.aborted) return
        // 404 は --mobile 無しで起動し直された後の古い画面. ボタンを隠し, 読み直しの時計を止める
        // (載っていない一覧を呼び続けて 404 をブラウザのエラーの記録に出さないため)
        if (response.status === 404) {
          known.current = false
          loaded.current = false
          setAvailable(false)
          setItems([])
          setError(null)
          return
        }
        if (!response.ok) {
          throw new Error(
            failureText(
              response,
              (await detailOf(response)) ??
                'つないでいるスマホの一覧を読めません。画面を開き直してください。',
            ),
          )
        }
        const body: unknown = await response.json()
        if (controller.signal.aborted) return
        loaded.current = true
        setItems(toDevices(body))
        setAvailable(true)
        setError(null)
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return
        // 一度も読めていないなら出さず, 読めた後なら前の一覧を残して理由を出す
        if (loaded.current)
          setError(
            reason instanceof Error ? reason.message : 'つないでいるスマホの一覧を読めません。',
          )
      })
      .finally(() => {
        if (!controller.signal.aborted) setReloading(false)
      })
    return () => controller.abort()
  }, [version])

  const reload = useCallback(() => setVersion((value) => value + 1), [])

  // --mobile の起動のときだけ, 画面が見えている間は一定の間隔で読み直す
  // (QR コードでつないだスマホや切り離しを, ボタンを押さずに台数へ出すため).
  // 隠れている間は読まず, 見えたときにすぐ読み直す (余計な通信をしないため)
  useEffect(() => {
    if (!available) return
    const visible = () => document.visibilityState === 'visible'
    const timer = window.setInterval(() => {
      if (visible()) reload()
    }, REFRESH_MS)
    const onVisibility = () => {
      if (visible()) reload()
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [available, reload])

  const detach = useCallback(
    async (id: string) => {
      let failure: string | null = null
      try {
        const response = await fetch(`${DEVICES_URL}/${encodeURIComponent(id)}`, {
          method: 'DELETE',
        })
        if (!response.ok)
          failure = failureText(response, (await detailOf(response)) ?? DETACH_FAILED)
      } catch {
        failure = DETACH_FAILED
      }
      // 成功でも 404 (もう無い) でも, 今の一覧に読み直す (読み直しが終わるまで行のボタンを止める)
      setReloading(true)
      reload()
      return failure
    },
    [reload],
  )

  return { available, items, error, reloading, reload, detach }
}
