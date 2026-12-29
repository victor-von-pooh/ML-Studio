/**
 * 次に描く前の処理 (requestAnimationFrame) を, 頼まれたときにすぐ行わせる. 描き直しが遅れると, 描く前の処理が
 * 先に済むことがあるので, その順でも動くかを確かめる. 終わったら vi.unstubAllGlobals で戻す
 */
export function drawAtOnce(): void {
  vi.stubGlobal('requestAnimationFrame', (run: FrameRequestCallback) => {
    run(0)
    return 0
  })
}
