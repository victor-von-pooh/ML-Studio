import screenNames from './screen-names.json'
import themeNames from './theme-names.json'

// テーマの画面のテストで, ML-Studio の API の代わりに応答する fetch

/** 応答 (状態の数と本文) */
export type Answer = [status: number, body: unknown]

/** 送った要求 */
export interface Sent {
  method: string
  path: string
  body: Record<string, unknown> | null
}

/**
 * 「<メソッド> <パス>」ごとの応答を返す fetch に替える. 並びを渡した所は呼ぶたびに次の応答を返し,
 * 最後の応答を返し続ける. 名前の表はいつも応答し, ほかの決めていない要求は 404 にする
 *
 * @param replies - 応答の表
 * @returns 送った要求 (書き込みだけ. 送った順)
 */
export function stubStudio(replies: Record<string, Answer[]>): Sent[] {
  const sent: Sent[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      const path = url.replace('/api/studio', '')
      if (path === '/names')
        return new Response(JSON.stringify({ ...screenNames, ...themeNames }), { status: 200 })
      if (method !== 'GET')
        sent.push({
          method,
          path,
          body: typeof init?.body === 'string' ? JSON.parse(init.body) : null,
        })
      const list = replies[`${method} ${path}`] ?? [[404, { detail: '見つかりません。' }]]
      const [status, body] = (list.length > 1 ? list.shift() : list[0])!
      return new Response(JSON.stringify(body), { status })
    }),
  )
  return sent
}
