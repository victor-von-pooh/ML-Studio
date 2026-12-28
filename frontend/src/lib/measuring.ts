import { useEffect, useRef, useState } from 'react'

import {
  groundOf,
  measureBody,
  type AnswerForm,
  type AnswerSource,
  type Lineup,
  type MeasureBody,
  type Measured,
} from './answer'
import { comparedOf } from './compared'
import { callStudio } from './themes'
import { isMoving } from './trials'

// モデルを評価用の行か新しい期間で測った結果の受け取り (2 つ目からの問いでは, 前のモデルも同じ行か同じ期
// 間で測る). 画面を開いた
// ときと「もう一度測る」を押したときは測ってもらい (替わっていなければ, 推論の段階は前に測った結果をすぐ
// 返す), 線や問い方を直したときは, 答えだけを求め直す

/** 線を書いている途中の数で何度も送らないように待つ時間 (ミリ秒) */
const WAIT = 400

/** 方策を動かしている間に, 様子を読み直す間隔 (ミリ秒) */
const POLL = 3000

/** 評価用の行で測った結果と, 今の問い方と線での答えを受け取る (`reuse` が真なら, 答えだけを求め直す) */
const readMeasured = (
  project: string,
  body: MeasureBody & { reuse: boolean },
  signal?: AbortSignal,
) =>
  callStudio<Measured>('POST', `/problems/${encodeURIComponent(project)}/measurement`, body, signal)

/**
 * 測った結果が, 画面で見ているものからどう変わったかを文にする (確定を断られたときに確かめる)
 *
 * @param project - 問題の識別子
 * @param source - 測った結果を重ねた, 画面の元の値
 * @param form - 欄の値
 * @returns 変わった所の文 (変わっていないか, 確かめられなければ null)
 */
export async function remeasuredText(
  project: string,
  source: AnswerSource,
  form: AnswerForm,
): Promise<string | null> {
  if (!source.measures) return null
  const reply = await readMeasured(project, { ...measureBody(source, form), reuse: false })
  const before = source.measurement ?? null
  if (!reply.ok || reply.body.measurement === before) return null
  const compared = comparedOf(source)
  if (compared !== null) {
    const { lost, found, draft } = compared.outdated
    if (reply.body.measurement === null) return lost[0]
    return before === null ? found[0] : draft[0]
  }
  const ground = groundOf(source)
  if (reply.body.measurement === null) return `${ground}で測れなくなりました。`
  return before === null
    ? `${ground}で測れるようになりました。`
    : `${ground}で測った結果が変わりました。`
}

/** 測っている様子 */
export interface Measuring {
  /** 測り終えた結果 (まだか, 返事が無ければ null) */
  measured: Measured | null
  /** 測っているか (前に測った結果から, 線を直した後の答えを求めている間は偽) */
  starting: boolean
  /** 今の問い方と線での答えがまだ届いていないか */
  waiting: boolean
  /**
   * 同じ問題で作ったモデルを並べた様子 (並べないか, まだなら null). モデルを選び直しても表が消えないように,
   * 次の結果が届くまで前のものを残す
   */
  lineup: Lineup | null
  /** ML-Studio から返事を受け取れなかった理由 (受け取れていれば null) */
  failure: string | null
  /** もう一度測る */
  retry: () => void
}

/** 受け取った返事と, 送ったときの様子 */
interface Received {
  source: AnswerSource
  asked: string
  count: number
  measured: Measured | null
  lineup: Lineup | null
  failure: string | null
}

/** 元の値が, 同じ並びからモデルを選び直しただけで替わったか (前に測った結果をそのまま使える) */
const isRepicked = (before: AnswerSource, now: AnswerSource): boolean =>
  now.chosen !== undefined && now.chosen !== before.chosen

/**
 * 評価用の行で測った結果を受け取る
 *
 * 線を直した後の答えが届くまでは, 前に届いた結果を出したままにする
 *
 * @param project - 問題の識別子
 * @param source - 画面の元の値 (替わったら測り直す)
 * @param form - 欄の値 (問い方, 線, 気にしない差の範囲と, まだテーマが無ければ測る項目を使う)
 */
export function useMeasured(project: string, source: AnswerSource, form: AnswerForm): Measuring {
  const asked = source.measures ? JSON.stringify(measureBody(source, form)) : null
  const [received, setReceived] = useState<Received | null>(null)
  // 「もう一度測る」を押した数と, もう測ってもらったときの元の値と数
  const [count, setCount] = useState(0)
  const started = useRef<{ source: AnswerSource; count: number } | null>(null)
  // 方策が動き終わるまで, 様子を読み直した数
  const [polls, setPolls] = useState(0)
  useEffect(() => {
    if (asked === null) return
    const controller = new AbortController()
    const send = async () => {
      const { current } = started
      const reuse =
        current?.count === count &&
        (current.source === source || isRepicked(current.source, source))
      started.current = { source, count }
      const body = { ...(JSON.parse(asked) as MeasureBody), reuse }
      const reply = await readMeasured(project, body, controller.signal)
      if (controller.signal.aborted) return
      setReceived((before) => ({
        source,
        asked,
        count,
        measured: reply.ok ? reply.body : null,
        lineup: reply.ok ? reply.body.lineup : (before?.lineup ?? null),
        failure: reply.ok ? null : reply.message,
      }))
    }
    const timer = setTimeout(() => void send(), started.current === null ? 0 : WAIT)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [project, source, asked, count, polls])
  useEffect(() => {
    if (!isMoving(received?.measured?.trials)) return
    const timer = setTimeout(() => setPolls((before) => before + 1), POLL)
    return () => clearTimeout(timer)
  }, [received])

  const now = received?.source === source ? received : null
  const measured = now?.measured ?? null
  const starting = source.measures && now?.count !== count
  return {
    measured,
    starting,
    waiting: starting || (source.measures && (measured === null || now?.asked !== asked)),
    lineup: source.models > 1 ? (received?.lineup ?? null) : null,
    failure: now?.failure ?? null,
    retry: () => setCount((before) => before + 1),
  }
}
