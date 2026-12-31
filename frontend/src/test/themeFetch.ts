import screenNames from './screen-names.json'
import themeNames from './theme-names.json'
import type { AnswerBody, AnswerSource } from '../lib/answer'
import { CLUES } from './layers'
import {
  FIRST,
  NEXT_PROBLEM,
  PROBLEM,
  conclusionOf,
  firstOf,
  secondOf,
  sourceOf,
  themeOf,
} from './themes'

// テーマの画面のテストで, ML-Studio の API の代わりに応答する fetch

/** 応答 (状態の数と本文) */
export type Answer = [status: number, body: unknown]

/** すぐに返す応答か, 後から返す応答 */
type Later = Answer | Promise<Answer>

/** 送った要求 */
export interface Sent {
  method: string
  path: string
  body: Record<string, unknown> | null
}

/** 問いで頼んだ層ごとの測定を読むパスか (画面を開くと読むので, 決めていなければ, 1 つも頼んでいないことにする) */
const readsLayers = (method: string, path: string) => method === 'GET' && path.endsWith('/layers')

/**
 * 「<メソッド> <パス>」ごとの応答を返す fetch に替える. 並びを渡した所は呼ぶたびに次の応答を返し,
 * 最後の応答を返し続ける. 名前の表と, 層ごとの測定の様子はいつも応答し, ほかの決めていない要求は 404 にする
 *
 * @param replies - 応答の表
 * @returns 送った要求 (書き込みだけ. 送った順)
 */
export function stubStudio(replies: Record<string, Later[]>): Sent[] {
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
      const other: Answer = readsLayers(method, path)
        ? [200, { items: [], clue_metrics: CLUES }]
        : [404, { detail: '見つかりません。' }]
      const list = replies[`${method} ${path}`] ?? [other]
      const [status, body] = await (list.length > 1 ? list.shift() : list[0])!
      return new Response(JSON.stringify(body), { status })
    }),
  )
  return sent
}

/** 確定の API の代わり */
export interface AnswerStore {
  /** 今の画面の元の値 */
  source: AnswerSource
  /** 真にすると, 次の確定を残した後に返事を返さない */
  silent: boolean
  /** 受けた確定 (断ったものも含む) */
  sent: AnswerBody[]
}

/**
 * 確定した答えを本当に残す, 確定の API に替える. 開いている全ての画面が同じ中身を読み書きするので, 2 つの
 * 画面で同じ問いを開いたときと, 返事が届かなかったときを通せる. 断り方は ML-Studio と同じに, 見ていた
 * テーマのバージョンか推論の結果が今と違えば 409 にする
 *
 * @param source - 初めの画面の元の値
 */
export function stubAnswers(source: AnswerSource = sourceOf()): AnswerStore {
  const store: AnswerStore = { source, silent: false, sent: [] }
  const confirm = (body: AnswerBody): [number, unknown] => {
    const { theme, result } = store.source
    const seen = 'revision' in body ? body.revision : null
    if (seen !== (theme?.revision ?? null))
      return [409, { detail: 'ほかの画面で、記録が変わっていました。' }]
    if (body.conclusion !== null && body.result !== (result?.id ?? null))
      return [409, { detail: '推論の結果が新しくなりました。' }]
    const before = theme?.questions[0]
    const conclusions = [...(before?.conclusions ?? [])]
    const problem = { id: PROBLEM, name: '需要', missing: false }
    if (body.conclusion !== null)
      conclusions.push(
        conclusionOf({
          ...body.conclusion,
          version: conclusions.length + 1,
          evidence: body.conclusion.evidence.map((item) =>
            item.kind === 'numbers' ? item : { ...item, problem },
          ),
        }),
      )
    const following = theme?.questions.slice(1) ?? []
    const next = body.next_question
    // 問題も作るので, 前に使った評価を選んだ問いには, その評価がすぐに付く
    const choice = next?.evaluation_choice ?? null
    const measured =
      choice === null
        ? {}
        : choice === 'new'
          ? { evaluation: null, evaluation_choice: choice }
          : { evaluation: choice, evaluation_choice: null }
    const same = following.find(
      (item) => item.text === next?.text && (item.evaluation_choice ?? null) === choice,
    )
    if (next !== null && same === undefined)
      following.push(
        secondOf({
          ...next,
          ...measured,
          problem: { id: NEXT_PROBLEM, name: next.text, missing: false },
          premises: [{ question: FIRST, conclusion: conclusions.length }],
        }),
      )
    const made = themeOf({
      goal: theme?.goal ?? ('goal' in body ? body.goal : ''),
      revision: `r${store.sent.length}`,
      evaluations:
        theme?.evaluations ??
        (body.evaluation !== undefined
          ? [
              {
                ...body.evaluation,
                id: 'eeeeeeeeeeee',
                set_aside: null,
                simulated_at: null,
                added: [],
                dropped: [],
              },
            ]
          : []),
      questions: [firstOf({ ...body.question, conclusions }), ...following],
    })
    store.source = { ...store.source, theme: made, question: FIRST, renewed: false }
    const answered = {
      theme: made,
      question: FIRST,
      next:
        next === null
          ? null
          : {
              question: following.at(-1)!.id,
              problem: NEXT_PROBLEM,
              borrows: 'borrows' in body && body.borrows,
            },
      failure: null,
    }
    return [201, answered]
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status })
      if (url.endsWith('/names')) return json(200, { ...screenNames, ...themeNames })
      if (readsLayers(init?.method ?? 'GET', url)) return json(200, { items: [] })
      if (init?.method !== 'POST') return json(200, store.source)
      const body = JSON.parse(String(init.body)) as AnswerBody
      store.sent.push(body)
      const reply = confirm(body)
      if (!store.silent) return json(...reply)
      store.silent = false
      throw new TypeError('Failed to fetch')
    }),
  )
  return store
}
