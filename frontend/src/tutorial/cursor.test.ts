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

  it('隠したカーソルは, 次に動かすときに出す', () => {
    const cursor = createCursor(document, 'data-tutorial-guide')
    const dot = document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')!
    cursor.hide()
    expect(cursor.hidden()).toBe(true)
    expect(dot.style.opacity).toBe('0')
    cursor.move(10, 20, 0, 300)
    expect(cursor.hidden()).toBe(false)
    expect(dot.style.opacity).toBe('1')
    expect(dot.style.left).toBe('10px')
    cursor.remove()
  })

  it('動きを減らす設定では, フェードせずにすぐ隠す', () => {
    const cursor = createCursor(document, 'data-tutorial-guide')
    const dot = document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')!
    cursor.hide(false)
    expect(dot.style.transition).toBe('none')
    expect(dot.style.opacity).toBe('0')
    cursor.remove()
  })
})
