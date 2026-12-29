import { useEffect, useRef } from 'react'
import type { RefObject } from 'react'

/**
 * 部品がまだ画面に出ているか. 返事を待つ間にほかの画面へ移った人を, 返事が届いてから引き戻さないために見る
 *
 * @returns 出ている間だけ `current` が真になる入れ物
 */
export function useHere(): RefObject<boolean> {
  const here = useRef(true)
  useEffect(() => {
    here.current = true
    return () => {
      here.current = false
    }
  }, [])
  return here
}
