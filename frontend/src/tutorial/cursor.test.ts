import { createCursor } from './cursor'

describe('画面の案内のカーソル', () => {
  afterEach(() => {
    document.body.innerHTML = ''
    vi.restoreAllMocks()
  })

  it('ダイアログが開くたびに, popover でカーソルを最上の層へ出し直す', async () => {
    // jsdom には popover が無いので, 開いた数を数える形で置く
    const shown = vi.fn()
    const proto = HTMLElement.prototype as unknown as Record<string, unknown>
    const before = { show: proto.showPopover, hide: proto.hidePopover }
    proto.showPopover = shown
    proto.hidePopover = vi.fn()
    try {
      const cursor = createCursor(document, 'data-tutorial-guide')
      expect(shown).toHaveBeenCalledTimes(1)
      const dialog = document.createElement('dialog')
      document.body.append(dialog)
      dialog.setAttribute('open', '')
      await vi.waitFor(() => expect(shown).toHaveBeenCalledTimes(2))
      cursor.remove()
    } finally {
      proto.showPopover = before.show
      proto.hidePopover = before.hide
    }
  })

  it('作ったときは隠していて, 最初に指す所でフェードインして出す (画面の中ほどから動いてこない)', () => {
    const cursor = createCursor(document, 'data-tutorial-guide')
    const dot = document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')!
    expect(cursor.hidden()).toBe(true)
    expect(dot.style.opacity).toBe('0')
    cursor.move(10, 20, 0, 300)
    expect(cursor.hidden()).toBe(false)
    expect(dot.style.opacity).toBe('1')
    expect(dot.style.left).toBe('10px')
    expect(dot.style.top).toBe('20px')
    // 位置は動きで替えず, 濃さだけをフェードで替える
    expect(dot.style.transition).toBe('opacity 300ms ease-in')
    cursor.remove()
  })

  it('隠したカーソルは, 次に動かすときに出す', () => {
    const cursor = createCursor(document, 'data-tutorial-guide')
    const dot = document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')!
    cursor.move(400, 300, 0)
    expect(cursor.hidden()).toBe(false)
    cursor.hide()
    expect(dot.style.transition).toBe('opacity 400ms ease-out')
    expect(cursor.hidden()).toBe(true)
    expect(dot.style.opacity).toBe('0')
    cursor.move(10, 20, 0, 300)
    expect(cursor.hidden()).toBe(false)
    expect(dot.style.opacity).toBe('1')
    expect(dot.style.left).toBe('10px')
    cursor.remove()
  })

  it('隠している途中で次に指しても, 半分見えたまま跳ばずに, 濃さ 0 から指す所で出す', () => {
    const cursor = createCursor(document, 'data-tutorial-guide')
    const dot = document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')!
    cursor.move(100, 100, 0)
    // フェードアウトを始めた直後 (400ms の途中) に, 次の所を指す
    cursor.hide()
    const watcher = new MutationObserver(() => {})
    watcher.observe(dot, { attributes: true, attributeFilter: ['style'], attributeOldValue: true })
    cursor.move(500, 300, 0, 300)
    // style が替わるたびの形 (替わる前の形を順に並べ, 最後に今の形を足す)
    const states = [
      ...watcher.takeRecords().map((record) => record.oldValue ?? ''),
      dot.getAttribute('style') ?? '',
    ].map((style) => {
      const probe = document.createElement('div')
      probe.setAttribute('style', style)
      return {
        left: probe.style.left,
        opacity: probe.style.opacity,
        transition: probe.style.transition,
      }
    })
    watcher.disconnect()
    // 新しい位置に替わったときは, 濃さが 0 で動きも無い (フェードアウトの途中の濃さのまま跳ばない)
    const moved = states.find((state) => state.left === '500px')
    expect(moved).toMatchObject({ opacity: '0', transition: 'none' })
    // その後に, 濃さだけをフェードで替えて出す
    expect(states.at(-1)).toMatchObject({
      left: '500px',
      opacity: '1',
      transition: 'opacity 300ms ease-in',
    })
    cursor.remove()
  })

  it('動きを減らす設定では, フェードせずにすぐ出してすぐ隠す', () => {
    const cursor = createCursor(document, 'data-tutorial-guide')
    const dot = document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')!
    // 動きを減らす設定ではフェードの長さが 0 になる
    cursor.move(10, 20, 0, 0)
    expect(dot.style.transition).toBe('none')
    expect(dot.style.opacity).toBe('1')
    cursor.hide(false)
    expect(dot.style.transition).toBe('none')
    expect(dot.style.opacity).toBe('0')
    cursor.remove()
  })
})
