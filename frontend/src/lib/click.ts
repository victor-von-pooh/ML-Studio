import type { MouseEvent } from 'react'

/**
 * 修飾キーの無い, 主ボタンの押下か (新しいタブで開くなどの操作はブラウザに任せるため, 普通に
 * 押したときだけ ML-Studio が移る)
 *
 * @param event - 押したときの事象
 */
export const isPlainClick = (event: MouseEvent<Element>) =>
  event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey

/**
 * 普通に押したときだけ, ブラウザの既定の移動を止めて `open` を呼ぶ
 *
 * @param event - 押したときの事象
 * @param open - ML-Studio が移る関数
 */
export function plainClick(event: MouseEvent<Element>, open: () => void): void {
  if (!isPlainClick(event)) return
  event.preventDefault()
  open()
}
