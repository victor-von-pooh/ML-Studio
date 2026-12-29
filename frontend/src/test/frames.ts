/**
 * 次に描く前の処理 (requestAnimationFrame) を, 返事を待った後の描き直しより先に済ませる. 描き直しが遅れると本当に
 * この順になるので, それでも動くかを確かめる. 終わったら vi.unstubAllGlobals で戻す
 */
export function drawFirst(): void {
  vi.stubGlobal('requestAnimationFrame', (run: FrameRequestCallback) => {
    queueMicrotask(() => run(0))
    return 0
  })
}

/**
 * 画面を戻した先を, 戻した順に集める (jsdom には scrollIntoView が無いので足し, テストが終わったら外す)
 *
 * @returns 戻した先の要素の並び (後から戻したものも入る)
 */
export function watchScroll(): Element[] {
  const shown: Element[] = []
  Object.defineProperty(Element.prototype, 'scrollIntoView', {
    configurable: true,
    value(this: Element) {
      shown.push(this)
    },
  })
  onTestFinished(() => {
    Reflect.deleteProperty(Element.prototype, 'scrollIntoView')
  })
  return shown
}
