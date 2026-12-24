/**
 * 画面の案内のカーソル (docs/DESIGN.md の 12 の節の「画面の案内」). 案内が押す所と入れる欄へ動く, 半透明の
 * 赤い丸. 指すときだけ出すので, 隠した形で作り, 最初に指す所で出す. 押せない形 (pointer-events: none)
 * にし, 使う人の操作を妨げない. 段階の画面のダイアログ (showModal) は最上の層に出るので, カーソルも popover
 * で最上の層に置き, ダイアログが開くたびに上へ出し直す. React の外で DOM を直に動かす (位置を毎フレーム
 * 描き直さずに, CSS の transition で動かすため)
 */

/** カーソルの丸の直径 (px) */
export const CURSOR_SIZE = 28

/** 画面の案内のカーソル */
export interface GuideCursor {
  /** 今の位置 (画面の左上から. まだ動かしていなければ画面の中ほど) */
  position: () => { x: number; y: number }
  /**
   * ms かけて (x, y) へ動かす. 0 ならすぐ移す. 隠していたら (隠している途中も), ms によらずすぐ移し, そこで
   * 出す (appear ms かけて濃さ 0 からフェードインする. 0 ならすぐ出す)
   */
  move: (x: number, y: number, ms: number, appear?: number) => void
  /**
   * 次に動かすまで隠す (指していない間. 元の場所に残ると, 関係の無い所を指して見えるため). animate が
   * false (動きを減らす設定) ならすぐ消す
   */
  hide: (animate?: boolean) => void
  /** 隠しているか */
  hidden: () => boolean
  /** 押した所が分かるように波紋を出す. animate が false なら, 動かさずに色だけを一瞬替える */
  tap: (animate: boolean) => void
  /** 外す */
  remove: () => void
}

/** popover を持つ要素か (jsdom など popover の無い環境では最上の層に置かない) */
function canPopover(element: HTMLElement): boolean {
  return typeof element.showPopover === 'function' && typeof element.hidePopover === 'function'
}

/**
 * カーソルを隠した形で doc の body に足す (最初に指すときに出す). marker は案内の部品に付ける目印 (この中の
 * 操作は使う人の操作に数えない)
 */
export function createCursor(doc: Document, marker: string): GuideCursor {
  const view = doc.defaultView
  let x = (view?.innerWidth ?? 1200) / 2
  let y = (view?.innerHeight ?? 800) / 2
  const dot = doc.createElement('div')
  dot.setAttribute(marker, '')
  dot.setAttribute('aria-hidden', 'true')
  dot.dataset.testid = 'tutorial-cursor'
  // popover の既定の形 (画面の中ほど, 枠, 余白) を打ち消す
  Object.assign(dot.style, {
    position: 'fixed',
    inset: 'auto',
    left: `${x}px`,
    top: `${y}px`,
    width: `${CURSOR_SIZE}px`,
    height: `${CURSOR_SIZE}px`,
    margin: `${-CURSOR_SIZE / 2}px 0 0 ${-CURSOR_SIZE / 2}px`,
    padding: '0',
    overflow: 'visible',
    borderRadius: '50%',
    border: '2px solid rgba(200, 0, 0, 0.7)',
    background: 'rgba(230, 30, 30, 0.45)',
    pointerEvents: 'none',
    zIndex: '2147483647',
    boxSizing: 'border-box',
    // 指すまで出さない (どこも指していないのに画面の中ほどに出ていると, そこを指して見えるため)
    opacity: '0',
  })
  const ring = doc.createElement('span')
  Object.assign(ring.style, {
    position: 'absolute',
    inset: '-2px',
    borderRadius: '50%',
    border: '3px solid rgba(220, 20, 20, 0.8)',
    opacity: '0',
    pointerEvents: 'none',
  })
  dot.append(ring)
  doc.body.append(dot)
  const layered = canPopover(dot)
  const raise = () => {
    if (!layered || !dot.isConnected) return
    if (dot.matches(':popover-open')) dot.hidePopover()
    dot.showPopover()
  }
  let observer: MutationObserver | null = null
  if (layered) {
    dot.popover = 'manual'
    raise()
    // ダイアログが開くと最上の層の一番上に積まれるので, カーソルを上へ出し直す
    observer = new MutationObserver((records) => {
      if (records.some((record) => record.target !== dot)) raise()
    })
    observer.observe(doc.body, { subtree: true, attributes: true, attributeFilter: ['open'] })
  }
  let hidden = true
  return {
    position: () => ({ x, y }),
    move: (nextX, nextY, ms, appear = 0) => {
      x = nextX
      y = nextY
      if (hidden) {
        // 隠している途中 (フェードアウトの途中) でも, 先に濃さを 0 にしてから位置を移し, 描かせてから
        // フェードインする (半分見えたカーソルが, 新しい位置へ跳んで見えないように)
        hidden = false
        dot.style.transition = 'none'
        dot.style.opacity = '0'
        dot.style.left = `${x}px`
        dot.style.top = `${y}px`
        // 要素の枠を読み, 濃さ 0 と新しい位置をここで確定させる (読まないと, 次の transition が
        // フェードアウトの途中の濃さから効く)
        dot.getBoundingClientRect()
        dot.style.transition = appear > 0 ? `opacity ${appear}ms ease-in` : 'none'
        dot.style.opacity = '1'
        return
      }
      dot.style.transition = ms > 0 ? `left ${ms}ms ease-in-out, top ${ms}ms ease-in-out` : 'none'
      dot.style.left = `${x}px`
      dot.style.top = `${y}px`
    },
    hide: (animate = true) => {
      if (hidden) return
      hidden = true
      // 押した直後に開くことが多いので, 波紋が見えるようにゆっくり消す
      dot.style.transition = animate ? 'opacity 400ms ease-out' : 'none'
      dot.style.opacity = '0'
    },
    hidden: () => hidden,
    tap: (animate) => {
      if (animate && typeof ring.animate === 'function') {
        ring.animate(
          [
            { transform: 'scale(0.6)', opacity: 0.9 },
            { transform: 'scale(2.4)', opacity: 0 },
          ],
          { duration: 600, easing: 'ease-out' },
        )
        if (typeof dot.animate === 'function')
          dot.animate(
            [{ transform: 'scale(1)' }, { transform: 'scale(0.8)' }, { transform: 'scale(1)' }],
            {
              duration: 250,
            },
          )
        return
      }
      // 動きを減らす設定のときは, 色だけを一瞬濃くする
      dot.style.background = 'rgba(200, 0, 0, 0.85)'
      view?.setTimeout(() => {
        dot.style.background = 'rgba(230, 30, 30, 0.45)'
      }, 250)
    },
    remove: () => {
      observer?.disconnect()
      dot.remove()
    },
  }
}
