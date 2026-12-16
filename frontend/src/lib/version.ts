import { useEffect, useState } from 'react'

/** 動いている ML-Studio のバージョンのエンドポイント (docs/DESIGN.md 8 の節の「ML-Studio のバージョン」) */
const VERSION_URL = '/api/studio/version'

/** バージョンを待つ時間の上限 (ミリ秒) */
const VERSION_TIMEOUT_MS = 10_000

/** 読み終えたバージョンの文 (端末と同じ文). サーバーの起動の間は変わらないので 1 回だけ読む */
let cached: Promise<string | null> | null = null

async function requestVersion(): Promise<string | null> {
  try {
    const response = await fetch(VERSION_URL, { signal: AbortSignal.timeout(VERSION_TIMEOUT_MS) })
    if (!response.ok) return null
    const body: unknown = await response.json()
    if (typeof body !== 'object' || body === null) return null
    const { label } = body as Record<string, unknown>
    return typeof label === 'string' && label !== '' ? label : null
  } catch {
    return null
  }
}

/** テストの間で, 読んだバージョンを捨てる */
export function resetStudioVersion(): void {
  cached = null
}

/**
 * 動いている ML-Studio のバージョンの文を返すフック. 読み終わるまでと読めなかったときは null
 * (読めなかったときは, 次に使う画面を開いたときに読み直す)
 *
 * @returns バージョンの文 (「v0.1.0」など)
 */
export function useStudioVersion(): string | null {
  const [label, setLabel] = useState<string | null>(null)
  useEffect(() => {
    let alive = true
    if (cached === null) {
      cached = requestVersion().then((value) => {
        if (value === null) cached = null
        return value
      })
    }
    void cached.then((value) => {
      if (alive) setLabel(value)
    })
    return () => {
      alive = false
    }
  }, [])
  return label
}
