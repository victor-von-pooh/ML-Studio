import { useEffect, useState } from 'react'

// 裏で進むもの (方策を動かすこと, 層ごとの測定) の様子を, 終わるまで読み直す仕組み

/** 裏で進むものの様子を読み直す間隔 (ミリ秒) */
const POLL = 3000

/**
 * 裏で進むものの様子を, 終わるまで読み直すための数. 返事を受け取ってから `POLL` 待つたびに 1 つ増える
 *
 * @param moving - まだ終わっていないものがあるか (無ければ増えない)
 * @param received - 受け取った返事 (替わるたびに, 次の 1 回を数え始める)
 * @returns 読み直した数 (読む effect の依存に入れる)
 */
export function usePolls(moving: boolean, received: unknown): number {
  const [polls, setPolls] = useState(0)
  useEffect(() => {
    if (!moving) return
    const timer = setTimeout(() => setPolls((before) => before + 1), POLL)
    return () => clearTimeout(timer)
  }, [moving, received])
  return polls
}
