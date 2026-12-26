import { useEffect, useRef, useState } from 'react'

import {
  measureBody,
  type AnswerForm,
  type AnswerSource,
  type MeasureBody,
  type Measured,
} from './answer'
import { callStudio } from './themes'

// 前のモデルと新しいモデルを同じ行で測った結果の受け取り. 画面を開いたら測り始め, 線や問い方を直したら
// 答えだけを求め直す (測り直すかは ML-Studio の API が決める)

/** 線を書いている途中の数で何度も送らないように待つ時間 (ミリ秒) */
const WAIT = 400

/** 前のモデルと同じ行で測った結果と, 今の問い方と線での答えを受け取る (測り終えていれば測り直さない) */
const readMeasured = (
  project: string,
  body: MeasureBody & { again: boolean },
  signal?: AbortSignal,
) =>
  callStudio<Measured>('POST', `/problems/${encodeURIComponent(project)}/measurement`, body, signal)

/**
 * 測った結果が, 画面で見ているものから変わったか (確定を断られたときに確かめる)
 *
 * @param project - 問題の識別子
 * @param source - 測った結果を重ねた, 画面の元の値
 * @param form - 欄の値
 */
export async function isRemeasured(
  project: string,
  source: AnswerSource,
  form: AnswerForm,
): Promise<boolean> {
  if (!source.measures) return false
  const reply = await readMeasured(project, { ...measureBody(form), again: false })
  return reply.ok && reply.body.measurement !== (source.measurement ?? null)
}

/** 測っている様子 */
export interface Measuring {
  /** 測り終えた結果 (まだか, 返事が無ければ null) */
  measured: Measured | null
  /** 測っているか (前に測った結果から, 線を直した後の答えを求めている間は偽) */
  starting: boolean
  /** 今の問い方と線での答えがまだ届いていないか */
  waiting: boolean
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
  failure: string | null
}

/**
 * 前のモデルと同じ行で測った結果を受け取る
 *
 * 線を直した後の答えが届くまでは, 前に届いた結果を出したままにする
 *
 * @param project - 問題の識別子
 * @param source - 画面の元の値 (替わったら測り直す)
 * @param form - 欄の値 (問い方, 線, 気にしない差の範囲を使う)
 */
export function useMeasured(project: string, source: AnswerSource, form: AnswerForm): Measuring {
  const asked = source.measures ? JSON.stringify(measureBody(form)) : null
  const [received, setReceived] = useState<Received | null>(null)
  // 「もう一度測る」を押した数と, 返事が届いた分の数
  const [count, setCount] = useState(0)
  const answered = useRef(0)
  const started = useRef(false)
  useEffect(() => {
    if (asked === null) return
    const controller = new AbortController()
    const send = async () => {
      started.current = true
      const body = { ...(JSON.parse(asked) as MeasureBody), again: count > answered.current }
      const reply = await readMeasured(project, body, controller.signal)
      if (controller.signal.aborted) return
      answered.current = count
      setReceived({
        source,
        asked,
        count,
        measured: reply.ok ? reply.body : null,
        failure: reply.ok ? null : reply.message,
      })
    }
    const timer = setTimeout(() => void send(), started.current ? WAIT : 0)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [project, source, asked, count])

  const now = received?.source === source ? received : null
  const measured = now?.measured ?? null
  const starting = source.measures && now?.count !== count
  return {
    measured,
    starting,
    waiting: starting || (source.measures && (measured === null || now?.asked !== asked)),
    failure: now?.failure ?? null,
    retry: () => setCount((before) => before + 1),
  }
}
