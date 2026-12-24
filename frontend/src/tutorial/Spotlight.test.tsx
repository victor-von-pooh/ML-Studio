import { act, render, screen } from '@testing-library/react'

import { INSTANT_GUIDE } from './driver'
import { RING_GAP } from './place'
import type { GuideStep } from './script'
import { Spotlight } from './Spotlight'
import { GUIDE_ATTRIBUTE, GUIDE_TIMING, useGuide, type Guide } from './useGuide'

// 画面の案内の吹き出し (docs/DESIGN.md 12 の節の「画面の案内」) のボタンと, 描く先の入れ物を確かめる

/** テスト用の手順 */
const step = (handOff: boolean): GuideStep => ({
  lines: ['手順の文です。', '次の文です。'],
  panelStep: 0,
  target: () => null,
  run: async () => {},
  handOff,
})

/** テスト用の案内の値 */
function fakeGuide(over: Partial<Guide>): Guide {
  return {
    active: true,
    index: 0,
    phase: 'ready',
    message: null,
    attempt: 0,
    asking: null,
    waited: null,
    line: 0,
    available: true,
    step: step(false),
    total: 2,
    currentTarget: () => null,
    start: () => {},
    next: () => {},
    resume: () => {},
    stop: () => {},
    onShown: () => {},
    ...over,
  }
}

describe('画面の案内の吹き出し', () => {
  it('途中の手順は「次へ」と「案内をやめる」を出す', () => {
    render(<Spotlight guide={fakeGuide({})} />)
    expect(screen.getByRole('button', { name: '次へ' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '案内をやめる' })).toBeInTheDocument()
  })

  it('手順の文は line 番目の 1 つだけを出す', () => {
    render(<Spotlight guide={fakeGuide({ phase: 'running', line: 1 })} />)
    expect(screen.getByText('次の文です。')).toBeInTheDocument()
    expect(screen.queryByText('手順の文です。')).toBeNull()
    // 手順をしている間は「次へ」を押せない
    expect(screen.getByRole('button', { name: '次へ' })).toBeDisabled()
  })

  it('手順を流している間は触ると止まることを出し, 画面を操作しない章では出さない', () => {
    const { rerender } = render(<Spotlight guide={fakeGuide({ phase: 'running' })} />)
    expect(screen.getByRole('status')).toHaveTextContent(
      'アプリが操作している間に触ると止まります。',
    )
    // 読む章 (文ごとに光らせる所を決めた手順) はアプリが操作しないので, 触っても止まらない
    const reading = { ...step(false), lineTargets: [() => null, () => null] }
    rerender(<Spotlight guide={fakeGuide({ phase: 'running', step: reading })} />)
    expect(screen.queryByRole('status')).toBeNull()
    expect(screen.getByRole('button', { name: '次へ' })).toBeDisabled()
  })

  it('文が替わると, フェードアウトしてから次の文に替える', () => {
    vi.useFakeTimers()
    try {
      const { rerender } = render(<Spotlight guide={fakeGuide({ phase: 'running' })} />)
      rerender(<Spotlight guide={fakeGuide({ phase: 'running', line: 1 })} />)
      const shown = screen.getByText('手順の文です。')
      expect(shown).toHaveStyle({ opacity: '0' })
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade)
      })
      expect(screen.getByText('次の文です。')).toHaveStyle({ opacity: '1' })
    } finally {
      vi.useRealTimers()
    }
  })

  it('最後の手順を終えたら, 「次へ」を出さずに最後の文と「案内を閉じる」だけを出す', () => {
    render(<Spotlight guide={fakeGuide({ index: 1, step: step(true), phase: 'done', line: 1 })} />)
    expect(screen.getByText('次の文です。')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '次へ' })).toBeNull()
    expect(screen.getByRole('button', { name: '案内を閉じる' })).toBeInTheDocument()
  })

  it('案内をやめたら描く先の入れ物を外す', () => {
    const { rerender } = render(<Spotlight guide={fakeGuide({})} />)
    expect(document.querySelectorAll(`[${GUIDE_ATTRIBUTE}]`)).toHaveLength(1)
    rerender(<Spotlight guide={fakeGuide({ active: false })} />)
    expect(document.querySelectorAll(`[${GUIDE_ATTRIBUTE}]`)).toHaveLength(0)
  })

  it('使う人を待っている間は, 待つ文と「案内をやめる」だけを出す', () => {
    render(
      <Spotlight guide={fakeGuide({ phase: 'running', asking: 'ファイルを選んでください。' })} />,
    )
    expect(screen.getByText('ファイルを選んでください。')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '次へ' })).toBeNull()
    expect(screen.queryByRole('status')).toBeNull()
    expect(screen.getByRole('button', { name: '案内をやめる' })).toBeInTheDocument()
  })

  describe('「次へ」を待つ間に光らせる所が替わったとき', () => {
    /** 画面の枠を持つボタン (jsdom は描画しないので枠を持たせる) */
    const boxed = (top: number, left: number) => {
      const element = document.createElement('button')
      element.getBoundingClientRect = () =>
        DOMRect.fromRect({ x: left, y: top, width: 80, height: 30 })
      document.body.append(element)
      return element
    }
    afterEach(() => {
      vi.useRealTimers()
      document.body.innerHTML = ''
    })

    it('吹き出しをフェードアウトしてから, 新しく光らせる所の近くへ移してフェードインする', () => {
      vi.useFakeTimers()
      const last = boxed(100, 40)
      const coming = boxed(500, 40)
      let target: Element = last
      const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      const before = region().style.top
      expect(region()).toHaveStyle({ opacity: '1' })
      // 手順を終えて「次へ」を待つ形になり, 次の手順で押す所を光らせる
      target = coming
      rerender(<Spotlight guide={{ ...guide, phase: 'ready' }} />)
      // フェードアウトの間は, 前の所に残る
      expect(region()).toHaveStyle({ opacity: '0' })
      expect(region().style.top).toBe(before)
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 50)
      })
      // 新しい所の近くへ移ってフェードインする
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(region().style.top).not.toBe(before)
      expect(Number.parseFloat(region().style.top)).toBeGreaterThan(400)
    })

    it('フェードアウトしている間に前の所がスクロールで動いても, 吹き出しは前の置き場所から動かさない', () => {
      vi.useFakeTimers()
      let top = 100
      const first = document.createElement('button')
      first.getBoundingClientRect = () => DOMRect.fromRect({ x: 40, y: top, width: 80, height: 30 })
      document.body.append(first)
      const second = boxed(500, 40)
      const reading: GuideStep = {
        ...step(false),
        lines: ['最初の文です。', '次の文です。'],
        lineTargets: [() => first, () => second],
      }
      let target: Element = first
      const guide = fakeGuide({ phase: 'running', step: reading, currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      act(() => {
        vi.advanceTimersByTime(50)
      })
      const before = { top: region().style.top, left: region().style.left }
      // 次の文に替わってフェードアウトを始めた後に, 前の所がスクロールで動く
      target = second
      rerender(<Spotlight guide={{ ...guide, line: 1 }} />)
      act(() => {
        vi.advanceTimersByTime(20)
      })
      top = 300
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade / 2)
      })
      expect(region()).toHaveStyle({ opacity: '0' })
      expect({ top: region().style.top, left: region().style.left }).toEqual(before)
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade)
      })
      // フェードアウトを終えたら, 新しい所の近くへ移す
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(Number.parseFloat(region().style.top)).toBeGreaterThan(400)
    })

    it('移す先の所がスクロールで動いている間は, フェードアウトを終えても止まるまで移さない', () => {
      vi.useFakeTimers()
      const first = boxed(100, 40)
      // 次の所は, 文が替わってからフェードの長さより 300ms 長くスクロールで動き続ける
      let start = 0
      const second = document.createElement('button')
      second.getBoundingClientRect = () => {
        const moved = start === 0 ? 0 : Math.min(Date.now() - start, GUIDE_TIMING.fade + 300)
        return DOMRect.fromRect({ x: 40, y: 600 - moved / 2, width: 80, height: 30 })
      }
      document.body.append(second)
      const reading: GuideStep = {
        ...step(false),
        lines: ['最初の文です。', '次の文です。'],
        lineTargets: [() => first, () => second],
      }
      let target: Element = first
      const guide = fakeGuide({ phase: 'running', step: reading, currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      act(() => {
        vi.advanceTimersByTime(50)
      })
      target = second
      start = Date.now()
      rerender(<Spotlight guide={{ ...guide, line: 1 }} />)
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 100)
      })
      // フェードアウトを終えても, 次の所が動いている間は消したまま待つ
      expect(region()).toHaveStyle({ opacity: '0' })
      act(() => {
        vi.advanceTimersByTime(400)
      })
      // 止まったら, 止まった所の近くへ移して出す
      expect(region()).toHaveStyle({ opacity: '1' })
      const stopped = 600 - (GUIDE_TIMING.fade + 300) / 2
      expect(Math.abs(Number.parseFloat(region().style.top) - stopped)).toBeLessThan(80)
    })

    it('移す先の所が動き続けても, フェードアウトを終えてから 1 秒で待つのをやめて移す', () => {
      vi.useFakeTimers()
      const first = boxed(100, 40)
      let start = 0
      const second = document.createElement('button')
      second.getBoundingClientRect = () =>
        DOMRect.fromRect({ x: 40, y: 600 - ((Date.now() - start) % 200), width: 80, height: 30 })
      document.body.append(second)
      let target: Element = first
      const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      target = second
      start = Date.now()
      rerender(<Spotlight guide={{ ...guide, phase: 'ready' }} />)
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 900)
      })
      // 移す先が動き続けている間は消したまま待つ
      expect(region()).toHaveStyle({ opacity: '0' })
      act(() => {
        vi.advanceTimersByTime(200)
      })
      // 待つ長さの上限を過ぎたら, 動いていても移して出す
      expect(region()).toHaveStyle({ opacity: '1' })
    })

    it('フェードの長さが過ぎても吹き出しが消えきっていなければ, 消えきるまで移さない', () => {
      vi.useFakeTimers()
      const last = boxed(100, 40)
      const coming = boxed(500, 40)
      let target: Element = last
      const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      const before = region().style.top
      // 画面の描き直しが重く, フェードアウトが遅れて始まった (吹き出しがまだ半分見えている)
      const real = window.getComputedStyle.bind(window)
      let halfShown = true
      vi.spyOn(window, 'getComputedStyle').mockImplementation((element, pseudo) => {
        const style = real(element, pseudo)
        if (!halfShown || element.getAttribute('aria-label') !== '画面の案内') return style
        return new Proxy(style, {
          get: (source, key) => {
            if (key === 'opacity') return '0.5'
            const value: unknown = Reflect.get(source, key, source)
            return typeof value === 'function' ? value.bind(source) : value
          },
        })
      })
      const advance = (ms: number) => {
        for (let spent = 0; spent < ms; spent += 50)
          act(() => {
            vi.advanceTimersByTime(50)
          })
      }
      target = coming
      rerender(<Spotlight guide={{ ...guide, phase: 'ready' }} />)
      advance(GUIDE_TIMING.fade + 100)
      // 半分見えている間は, 前の置き場所から動かさない
      expect(region().style.top).toBe(before)
      halfShown = false
      advance(100)
      // 消えきったら, 新しい所の近くへ移す
      expect(Number.parseFloat(region().style.top)).toBeGreaterThan(400)
    })

    it('移して出した後に移す先が少し動いても, 吹き出しを消し直さずに付いて動かす', () => {
      vi.useFakeTimers()
      const first = boxed(100, 40)
      let y = 500
      const second = document.createElement('button')
      second.getBoundingClientRect = () => DOMRect.fromRect({ x: 40, y, width: 80, height: 30 })
      document.body.append(second)
      let target: Element = first
      const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      target = second
      rerender(<Spotlight guide={{ ...guide, phase: 'ready' }} />)
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 100)
      })
      expect(region()).toHaveStyle({ opacity: '1' })
      const before = Number.parseFloat(region().style.top)
      // 移した後に, 読み込みで画面がずれて移す先が 40px 下がる
      y = 540
      for (let i = 0; i < 10; i++) {
        act(() => {
          vi.advanceTimersByTime(20)
        })
        expect(region()).toHaveStyle({ opacity: '1' })
      }
      expect(Number.parseFloat(region().style.top)).toBe(before + 40)
    })

    it('吹き出しを消して移している間は押せず, 「次へ」への focus は出してから移す', () => {
      vi.useFakeTimers()
      const first = boxed(100, 40)
      const second = boxed(500, 40)
      let target: Element = first
      const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      // 手順を終えて「次へ」を待つ形になり, 次の手順で押す所へ移す
      target = second
      rerender(<Spotlight guide={{ ...guide, phase: 'ready' }} />)
      act(() => {
        vi.advanceTimersByTime(50)
      })
      expect(region()).toHaveStyle({ opacity: '0', pointerEvents: 'none' })
      expect(screen.getByRole('button', { name: '次へ' })).not.toHaveFocus()
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 100)
      })
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(region().style.pointerEvents).toBe('')
      expect(screen.getByRole('button', { name: '次へ' })).toHaveFocus()
    })

    it('吹き出しを出すまでの間に使う人が別の所へ focus を移していたら, 「次へ」へ focus を移さない', () => {
      vi.useFakeTimers()
      const first = boxed(100, 40)
      const second = boxed(500, 40)
      const field = document.createElement('input')
      document.body.append(field)
      let target: Element = first
      const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      target = second
      rerender(<Spotlight guide={{ ...guide, phase: 'ready' }} />)
      act(() => {
        vi.advanceTimersByTime(50)
      })
      // 吹き出しを消して移している間に, 使う人が欄に focus を移す
      field.focus()
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 100)
      })
      expect(screen.getByRole('region', { name: '画面の案内' })).toHaveStyle({ opacity: '1' })
      expect(field).toHaveFocus()
      expect(screen.getByRole('button', { name: '次へ' })).not.toHaveFocus()
    })

    it('focus があった所が吹き出しを出すまでの間に画面から消えて body に戻ったら, 「次へ」へ focus を移す', () => {
      vi.useFakeTimers()
      const first = boxed(100, 40)
      const second = boxed(500, 40)
      // 手順を終えたときに focus があった所 (押した後に描き直されるボタンなど)
      const pressed = document.createElement('button')
      document.body.append(pressed)
      pressed.focus()
      let target: Element = first
      const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      target = second
      rerender(<Spotlight guide={{ ...guide, phase: 'ready' }} />)
      act(() => {
        vi.advanceTimersByTime(50)
      })
      // 吹き出しを消して移している間に, focus があった所が画面から消え, focus は body に戻る
      pressed.remove()
      expect(document.activeElement).toBe(document.body)
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 100)
      })
      expect(screen.getByRole('region', { name: '画面の案内' })).toHaveStyle({ opacity: '1' })
      expect(screen.getByRole('button', { name: '次へ' })).toHaveFocus()
    })

    it('文ごとに光らせる所を決めた手順で, 移す先が動いて吹き出しを消している間に替わった文は, 出してから時間を測る', () => {
      vi.useFakeTimers()
      const first = boxed(100, 40)
      let start = 0
      const second = document.createElement('button')
      // 次の所は, 文が替わってからフェードの長さより 300ms 長くスクロールで動き続ける
      second.getBoundingClientRect = () => {
        const moved = start === 0 ? 0 : Math.min(Date.now() - start, GUIDE_TIMING.fade + 300)
        return DOMRect.fromRect({ x: 40, y: 600 - moved / 2, width: 80, height: 30 })
      }
      document.body.append(second)
      const reading: GuideStep = {
        ...step(false),
        lines: ['最初の文です。', '次の文です。'],
        lineTargets: [() => first, () => second],
      }
      const shownAt: { text: string; visible: string }[] = []
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      let target: Element = first
      const guide = fakeGuide({
        phase: 'running',
        step: reading,
        currentTarget: () => target,
        onShown: (text) =>
          shownAt.push({
            text,
            visible:
              document.querySelector<HTMLElement>('[aria-label="画面の案内"]')?.style.opacity ?? '',
          }),
      })
      const { rerender } = render(<Spotlight guide={guide} />)
      act(() => {
        vi.advanceTimersByTime(50)
      })
      target = second
      start = Date.now()
      rerender(<Spotlight guide={{ ...guide, line: 1 }} />)
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 100)
      })
      // 文は替わったが, 吹き出しを消している間は見え始めたことにしない
      expect(region()).toHaveTextContent('次の文です。')
      expect(shownAt.map((item) => item.text)).toEqual(['最初の文です。'])
      act(() => {
        vi.advanceTimersByTime(400)
      })
      // 吹き出しを出したときに, 見え始めたことにする
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(shownAt.at(-1)).toEqual({ text: '次の文です。', visible: '1' })
      expect(shownAt.filter((item) => item.text === '次の文です。')).toHaveLength(1)
    })

    it('文ごとに光らせる所を決めた手順で同じ所を光らせたまま短い文に替わっても, 吹き出しを長い文の所に残す', () => {
      vi.useFakeTimers()
      // jsdom は描画しないので, 吹き出しの高さを文の長さで決める (長い文は 2 行)
      const height = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'offsetHeight')
      Object.defineProperty(HTMLElement.prototype, 'offsetHeight', {
        configurable: true,
        get(this: HTMLElement) {
          if (this.getAttribute('aria-label') !== '画面の案内') return 0
          return this.textContent?.includes('長い') ? 160 : 120
        },
      })
      try {
        // 縦に長い所 (右にも下にも入らず, 上には短い文の吹き出しだけが入る. 長い文の吹き出しは左に置く)
        const tall = document.createElement('li')
        tall.getBoundingClientRect = () =>
          DOMRect.fromRect({ x: 600, y: 150, width: 300, height: 560 })
        document.body.append(tall)
        const reading: GuideStep = {
          ...step(false),
          lines: ['短い文です。', '長い文で、吹き出しが 2 行になります。', '次の短い文です。'],
          lineTargets: [() => tall, () => tall, () => tall],
        }
        const guide = fakeGuide({ phase: 'running', step: reading, currentTarget: () => tall })
        const { rerender } = render(<Spotlight guide={guide} />)
        const region = () => screen.getByRole('region', { name: '画面の案内' })
        act(() => {
          vi.advanceTimersByTime(50)
        })
        // 短い文は光らせる所の上に置く
        expect(region().style.left).toBe('600px')
        rerender(<Spotlight guide={{ ...guide, line: 1 }} />)
        act(() => {
          vi.advanceTimersByTime(GUIDE_TIMING.fade + 50)
        })
        // 長い文は上に入らないので左に置く
        expect(region()).toHaveTextContent('長い文で')
        const left = region().style.left
        expect(Number.parseFloat(left)).toBeLessThan(600)
        rerender(<Spotlight guide={{ ...guide, line: 2 }} />)
        act(() => {
          vi.advanceTimersByTime(GUIDE_TIMING.fade + 50)
        })
        // 次の短い文でも, 上へ戻さずに左に残す
        expect(region()).toHaveTextContent('次の短い文です。')
        expect(region().style.left).toBe(left)
      } finally {
        if (height) Object.defineProperty(HTMLElement.prototype, 'offsetHeight', height)
      }
    })

    it('光らせる所が替わったら, 前の所で測った一番高い高さを使わない', () => {
      vi.useFakeTimers()
      const height = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'offsetHeight')
      Object.defineProperty(HTMLElement.prototype, 'offsetHeight', {
        configurable: true,
        get(this: HTMLElement) {
          if (this.getAttribute('aria-label') !== '画面の案内') return 0
          return this.textContent?.includes('長い') ? 160 : 120
        },
      })
      try {
        // 縦に長い所を 2 つ (同じ置き場所. 上には短い文の吹き出しだけが入る)
        const tall = () => {
          const element = document.createElement('li')
          element.getBoundingClientRect = () =>
            DOMRect.fromRect({ x: 600, y: 150, width: 300, height: 560 })
          document.body.append(element)
          return element
        }
        const first = tall()
        const second = tall()
        const reading: GuideStep = {
          ...step(false),
          lines: ['長い文で、吹き出しが 2 行になります。', '次の短い文です。'],
          lineTargets: [() => first, () => second],
        }
        let target: Element = first
        const guide = fakeGuide({ phase: 'running', step: reading, currentTarget: () => target })
        const { rerender } = render(<Spotlight guide={guide} />)
        const region = () => screen.getByRole('region', { name: '画面の案内' })
        act(() => {
          vi.advanceTimersByTime(50)
        })
        expect(Number.parseFloat(region().style.left)).toBeLessThan(600)
        target = second
        rerender(<Spotlight guide={{ ...guide, line: 1 }} />)
        // 画面と同じく, フレームごとに描き直す (吹き出しが消えきってから移すので, 消えた形を描いてから進める)
        for (let spent = 0; spent < GUIDE_TIMING.fade + 200; spent += 50)
          act(() => {
            vi.advanceTimersByTime(50)
          })
        // 新しい所では短い文の高さで置くので, 上に置く
        expect(region()).toHaveTextContent('次の短い文です。')
        expect(region().style.left).toBe('600px')
      } finally {
        if (height) Object.defineProperty(HTMLElement.prototype, 'offsetHeight', height)
      }
    })

    it('案内をやめたら光らせた所と一番高い高さを戻し, 次に始めたときに前の回の高さで置かない', () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const height = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'offsetHeight')
      Object.defineProperty(HTMLElement.prototype, 'offsetHeight', {
        configurable: true,
        get(this: HTMLElement) {
          if (this.getAttribute('aria-label') !== '画面の案内') return 0
          return this.textContent?.includes('長い') ? 160 : 120
        },
      })
      try {
        // 縦に長い所 (上には短い文の吹き出しだけが入る. 長い文の吹き出しは左に置く)
        const tall = document.createElement('li')
        tall.getBoundingClientRect = () =>
          DOMRect.fromRect({ x: 600, y: 150, width: 300, height: 560 })
        document.body.append(tall)
        const reading: GuideStep = {
          ...step(false),
          lines: ['長い文で、吹き出しが 2 行になります。', '短い文です。'],
          lineTargets: [() => tall, () => tall],
        }
        const guide = fakeGuide({ phase: 'running', step: reading, currentTarget: () => tall })
        const { rerender } = render(<Spotlight guide={guide} />)
        const region = () => screen.getByRole('region', { name: '画面の案内' })
        expect(Number.parseFloat(region().style.left)).toBeLessThan(600)
        // 同じ回のうちは, 短い文でも長い文の所に残す
        rerender(<Spotlight guide={{ ...guide, line: 1 }} />)
        expect(Number.parseFloat(region().style.left)).toBeLessThan(600)
        // やめて, 同じ所の短い文から始め直す
        rerender(<Spotlight guide={{ ...guide, active: false }} />)
        expect(screen.queryByRole('region', { name: '画面の案内' })).toBeNull()
        rerender(<Spotlight guide={{ ...guide, line: 1 }} />)
        // 前の回の長い文の高さを使わず, 短い文の高さで上に置く
        expect(region()).toHaveTextContent('短い文です。')
        expect(region().style.left).toBe('600px')
      } finally {
        if (height) Object.defineProperty(HTMLElement.prototype, 'offsetHeight', height)
        delete (window as unknown as Record<string, unknown>)[INSTANT_GUIDE]
      }
    })

    it('チュートリアルの欄の中を光らせるときは, 吹き出しを欄の左に置く', () => {
      const panel = document.createElement('aside')
      panel.id = 'tutorial-panel'
      panel.getBoundingClientRect = () =>
        DOMRect.fromRect({ x: 664, y: 0, width: 360, height: 768 })
      const link = document.createElement('a')
      link.getBoundingClientRect = () =>
        DOMRect.fromRect({ x: 680, y: 120, width: 300, height: 20 })
      panel.append(link)
      document.body.append(panel)
      render(<Spotlight guide={fakeGuide({ phase: 'running', currentTarget: () => link })} />)
      const region = screen.getByRole('region', { name: '画面の案内' })
      // 下 (欄の見出しの並び) に置かず, 欄の左に置く
      expect(Number.parseFloat(region.style.left) + 340).toBeLessThanOrEqual(664)
      expect(Number.parseFloat(region.style.top)).toBe(120 - RING_GAP)
    })

    it('文ごとに光らせる所を決めていない手順 (3 章から 6 章) では, 一番高い高さを使わずに置き直す', () => {
      vi.useFakeTimers()
      const height = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'offsetHeight')
      Object.defineProperty(HTMLElement.prototype, 'offsetHeight', {
        configurable: true,
        get(this: HTMLElement) {
          if (this.getAttribute('aria-label') !== '画面の案内') return 0
          return this.textContent?.includes('長い') ? 160 : 120
        },
      })
      try {
        const tall = document.createElement('li')
        tall.getBoundingClientRect = () =>
          DOMRect.fromRect({ x: 600, y: 150, width: 300, height: 560 })
        document.body.append(tall)
        const operating: GuideStep = {
          ...step(false),
          lines: ['短い文です。', '長い文で、吹き出しが 2 行になります。', '次の短い文です。'],
        }
        const guide = fakeGuide({ phase: 'running', step: operating, currentTarget: () => tall })
        const { rerender } = render(<Spotlight guide={guide} />)
        const region = () => screen.getByRole('region', { name: '画面の案内' })
        act(() => {
          vi.advanceTimersByTime(50)
        })
        expect(region().style.left).toBe('600px')
        rerender(<Spotlight guide={{ ...guide, line: 1 }} />)
        act(() => {
          vi.advanceTimersByTime(GUIDE_TIMING.fade + 50)
        })
        expect(Number.parseFloat(region().style.left)).toBeLessThan(600)
        rerender(<Spotlight guide={{ ...guide, line: 2 }} />)
        act(() => {
          vi.advanceTimersByTime(GUIDE_TIMING.fade + 50)
        })
        // 短い文に戻ったら, 前と同じく上に置き直す
        expect(region().style.left).toBe('600px')
      } finally {
        if (height) Object.defineProperty(HTMLElement.prototype, 'offsetHeight', height)
      }
    })

    it('上に置いた吹き出しは, フェードの後に出した文の高さで置き直し, 光らせる所に重ならない', () => {
      vi.useFakeTimers()
      // jsdom は描画しないので, 吹き出しの高さを文の長さで決める (長い文は 2 行)
      const height = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'offsetHeight')
      Object.defineProperty(HTMLElement.prototype, 'offsetHeight', {
        configurable: true,
        get(this: HTMLElement) {
          if (this.getAttribute('aria-label') !== '画面の案内') return 0
          return this.textContent?.includes('長い') ? 160 : 120
        },
      })
      try {
        // 画面の右下の所 (右にも下にも入らないので, 吹き出しは上に置く)
        const corner = boxed(700, 900)
        const reading: GuideStep = {
          ...step(false),
          lines: ['短い文です。', '長い文で、吹き出しが 2 行になります。'],
          lineTargets: [() => corner, () => corner],
        }
        const guide = fakeGuide({ phase: 'running', step: reading, currentTarget: () => corner })
        const { rerender } = render(<Spotlight guide={guide} />)
        const region = () => screen.getByRole('region', { name: '画面の案内' })
        act(() => {
          vi.advanceTimersByTime(50)
        })
        // 吹き出しの下の端は, 枠の上の端 (要素の上から RING_GAP) より上
        const ringTop = 700 - RING_GAP
        const bottom = () => Number.parseFloat(region().style.top) + region().offsetHeight
        expect(bottom()).toBeLessThan(ringTop)
        rerender(<Spotlight guide={{ ...guide, line: 1 }} />)
        act(() => {
          vi.advanceTimersByTime(GUIDE_TIMING.fade + 50)
        })
        expect(region()).toHaveTextContent('長い文で')
        expect(bottom()).toBeLessThan(ringTop)
      } finally {
        if (height) Object.defineProperty(HTMLElement.prototype, 'offsetHeight', height)
      }
    })

    it('光らせる所が無かった後に次に押す所が出たときも, フェードしてから移す', () => {
      vi.useFakeTimers()
      const coming = boxed(500, 40)
      let target: Element | null = null
      const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      const before = region().style.top
      target = coming
      rerender(<Spotlight guide={{ ...guide, phase: 'ready' }} />)
      expect(region()).toHaveStyle({ opacity: '0' })
      expect(region().style.top).toBe(before)
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 50)
      })
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(region().style.top).not.toBe(before)
      expect(Number.parseFloat(region().style.top)).toBeGreaterThan(400)
    })

    it('前に光らせていた所が画面から消えていても, 前の置き場所でフェードアウトしてから移す', () => {
      vi.useFakeTimers()
      const last = boxed(100, 40)
      const coming = boxed(500, 40)
      let target: Element = last
      const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      const before = region().style.top
      // 押した後に描き直されて, 押した所が画面から消えた (大きさが 0 の枠になる)
      last.remove()
      last.getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 0, width: 0, height: 0 })
      target = coming
      rerender(<Spotlight guide={{ ...guide, currentTarget: () => target }} />)
      expect(region()).toHaveStyle({ opacity: '0' })
      expect(region().style.top).toBe(before)
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 50)
      })
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(Number.parseFloat(region().style.top)).toBeGreaterThan(400)
    })

    it('光らせている所が見えなくなったら, 枠を消し, 吹き出しは前の置き場所に残す', () => {
      vi.useFakeTimers()
      const pressed = boxed(500, 40)
      const guide = fakeGuide({ phase: 'running', currentTarget: () => pressed })
      render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      const before = region().style.top
      expect(Number.parseFloat(before)).toBeGreaterThan(400)
      expect(screen.getByTestId('tutorial-spotlight')).toBeInTheDocument()
      // 押した所が畳まれて見えなくなった (大きさが 0 の枠になる)
      pressed.getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 0, width: 0, height: 0 })
      act(() => {
        vi.advanceTimersByTime(100)
      })
      expect(screen.queryByTestId('tutorial-spotlight')).toBeNull()
      // 吹き出しは画面の下の中ほどへ跳ばず, 見えたまま前の置き場所に残る
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(region().style.top).toBe(before)
    })

    it('光らせている所が消えて次に光らせる所がまだ無い間は, 吹き出しを前の置き場所に残し, 次の所が出たら消してから移す', () => {
      vi.useFakeTimers()
      const pressed = boxed(100, 40)
      let target: Element | null = pressed
      const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
      render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      const before = region().style.top
      // 押した所が描き直されて画面から消え, 次に光らせる所はまだ描かれていない
      pressed.remove()
      pressed.getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 0, width: 0, height: 0 })
      target = null
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 200)
      })
      // 枠は消すが, 吹き出しは消さずに前の置き場所に残す (画面の下の中ほどへ移ってから次の所へもう一度移らない)
      expect(screen.queryByTestId('tutorial-spotlight')).toBeNull()
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(region().style.top).toBe(before)
      // 次に光らせる所が出たら, 前の置き場所で消してから移す
      target = boxed(500, 40)
      act(() => {
        vi.advanceTimersByTime(50)
      })
      expect(region()).toHaveStyle({ opacity: '0' })
      expect(region().style.top).toBe(before)
      for (let spent = 0; spent < GUIDE_TIMING.fade + 100; spent += 50)
        act(() => {
          vi.advanceTimersByTime(50)
        })
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(Number.parseFloat(region().style.top)).toBeGreaterThan(400)
    })

    it.each([
      ['「次へ」を待つ形になった', { phase: 'ready' as const }],
      ['次の手順に替わった', { phase: 'running' as const, index: 1 }],
      ['最後の手順を終えた', { phase: 'done' as const }],
    ])(
      '光らせている所が消えた後, 光らせる所の無いまま%sら, 前の置き場所で消してから画面の下の中ほどへ移す',
      (_, change) => {
        vi.useFakeTimers()
        const pressed = boxed(100, 40)
        let target: Element | null = pressed
        const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
        const { rerender } = render(<Spotlight guide={guide} />)
        const region = () => screen.getByRole('region', { name: '画面の案内' })
        const before = region().style.top
        // 押した所が画面から消え, 次に光らせる所が無いまま手順を終える
        pressed.remove()
        pressed.getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 0, width: 0, height: 0 })
        target = null
        act(() => {
          vi.advanceTimersByTime(GUIDE_TIMING.fade + 200)
        })
        expect(region().style.top).toBe(before)
        rerender(<Spotlight guide={{ ...guide, ...change }} />)
        // 前の置き場所に残した吹き出しは, 見えたまま跳ばず, そこで消えてから移る
        expect(region()).toHaveStyle({ opacity: '0' })
        expect(region().style.top).toBe(before)
        for (let spent = 0; spent < GUIDE_TIMING.fade + 100; spent += 50)
          act(() => {
            vi.advanceTimersByTime(50)
          })
        expect(region()).toHaveStyle({ opacity: '1' })
        expect(Number.parseFloat(region().style.top)).toBeGreaterThan(400)
      },
    )

    it.each([
      ['止めた', { phase: 'paused' as const }],
      ['エラーになった', { phase: 'error' as const, message: '画面が案内の想定と違います。' }],
    ])(
      '光らせている所が消えて前の置き場所に残している間に%sら, 吹き出しをそこに残す',
      (_, change) => {
        vi.useFakeTimers()
        const pressed = boxed(100, 40)
        let target: Element | null = pressed
        const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
        const { rerender } = render(<Spotlight guide={guide} />)
        const region = () => screen.getByRole('region', { name: '画面の案内' })
        const before = region().style.top
        // 押した所が画面から消え, 次に光らせる所がまだ無い間に止まった
        pressed.remove()
        pressed.getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 0, width: 0, height: 0 })
        target = null
        act(() => {
          vi.advanceTimersByTime(GUIDE_TIMING.fade + 200)
        })
        rerender(<Spotlight guide={{ ...guide, ...change }} />)
        // 止めた後は吹き出しを消してから移す動きをしないので, 画面の下の中ほどへ見えたまま跳ばさず, 前の置き場所に残す
        for (let spent = 0; spent < GUIDE_TIMING.fade + 200; spent += 50)
          act(() => {
            vi.advanceTimersByTime(50)
          })
        expect(region()).toHaveStyle({ opacity: '1' })
        expect(region().style.top).toBe(before)
      },
    )

    it('前の手順で光らせた所が隠れたまま画面に残り, 次の手順に光らせる所が無ければ, 前の置き場所で消してから画面の下の中ほどへ移す', () => {
      vi.useFakeTimers()
      const folded = boxed(100, 40)
      let target: Element | null = folded
      const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      const before = region().style.top
      // 光らせた所が畳まれて見えなくなったが, 画面からは外れず, 「次へ」を待つ間も光らせる所として返る
      folded.getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 0, width: 0, height: 0 })
      rerender(<Spotlight guide={{ ...guide, phase: 'ready' }} />)
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 200)
      })
      expect(region().style.top).toBe(before)
      // 次の手順には光らせる所が無い. 前の手順で光らせた所が隠れていても, 前の置き場所には残さない
      target = null
      rerender(<Spotlight guide={{ ...guide, phase: 'running', index: 1 }} />)
      expect(region()).toHaveStyle({ opacity: '0' })
      expect(region().style.top).toBe(before)
      for (let spent = 0; spent < GUIDE_TIMING.fade + 100; spent += 50)
        act(() => {
          vi.advanceTimersByTime(50)
        })
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(Number.parseFloat(region().style.top)).toBeGreaterThan(400)
    })

    it('「次へ」を待つ間に光らせた所を次の手順で押して画面から消えたときも, 吹き出しを前の置き場所に残す', () => {
      vi.useFakeTimers()
      const coming = boxed(100, 40)
      let target: Element | null = coming
      const guide = fakeGuide({ phase: 'ready', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 200)
      })
      const before = region().style.top
      // 「次へ」の後も同じ所を光らせ, アプリが押すと描き直されて画面から消えた. 次に光らせる所はまだ無い
      rerender(<Spotlight guide={{ ...guide, phase: 'running', index: 1 }} />)
      act(() => {
        vi.advanceTimersByTime(100)
      })
      coming.remove()
      coming.getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 0, width: 0, height: 0 })
      target = null
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 200)
      })
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(region().style.top).toBe(before)
    })

    it('動きを減らす設定では, 前の置き場所に残していた後に「次へ」を待つ形になると, すぐ画面の下の中ほどに置く', () => {
      vi.useFakeTimers()
      const original = window.matchMedia
      window.matchMedia = ((query: string) => ({
        matches: query.includes('reduce'),
      })) as unknown as typeof window.matchMedia
      try {
        const pressed = boxed(100, 40)
        let target: Element | null = pressed
        const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
        const { rerender } = render(<Spotlight guide={guide} />)
        const region = () => screen.getByRole('region', { name: '画面の案内' })
        const before = region().style.top
        pressed.remove()
        pressed.getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 0, width: 0, height: 0 })
        target = null
        act(() => {
          vi.advanceTimersByTime(100)
        })
        expect(region().style.top).toBe(before)
        rerender(<Spotlight guide={{ ...guide, phase: 'ready' }} />)
        expect(region()).toHaveStyle({ opacity: '1' })
        expect(Number.parseFloat(region().style.top)).toBeGreaterThan(400)
      } finally {
        window.matchMedia = original
      }
    })

    it('チュートリアルの欄の中で光らせていた所が消えて次に光らせる所がまだ無い間も, 吹き出しを欄の左に残す', () => {
      vi.useFakeTimers()
      const panel = document.createElement('aside')
      panel.id = 'tutorial-panel'
      panel.getBoundingClientRect = () =>
        DOMRect.fromRect({ x: 664, y: 0, width: 360, height: 768 })
      const link = document.createElement('a')
      link.getBoundingClientRect = () =>
        DOMRect.fromRect({ x: 680, y: 120, width: 300, height: 20 })
      panel.append(link)
      document.body.append(panel)
      let target: Element | null = link
      render(<Spotlight guide={fakeGuide({ phase: 'running', currentTarget: () => target })} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      const before = { top: region().style.top, left: region().style.left }
      expect(Number.parseFloat(before.left) + 340).toBeLessThanOrEqual(664)
      // 欄の中の所が描き直されて消え, 次に光らせる所はまだ描かれていない
      link.remove()
      link.getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 0, width: 0, height: 0 })
      target = null
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 200)
      })
      // 欄に重ねず, 欄の左の前の置き場所に残す
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(region().style.left).toBe(before.left)
      expect(region().style.top).toBe(before.top)
    })

    it('アプリが手順をしている間にダイアログが開いて描く先が替わったら, 吹き出しを消してから出す', () => {
      vi.useFakeTimers()
      const outside = boxed(100, 40)
      const dialog = document.createElement('dialog')
      const inner = document.createElement('button')
      inner.getBoundingClientRect = () => DOMRect.fromRect({ x: 40, y: 500, width: 80, height: 30 })
      dialog.append(inner)
      document.body.append(dialog)
      let target: Element = outside
      const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      expect(region()).toHaveStyle({ opacity: '1' })
      // 押した所の外にダイアログが開いた. ダイアログの中に描き直した吹き出しは, 消した形から出す
      dialog.setAttribute('open', '')
      act(() => {
        vi.advanceTimersByTime(20)
      })
      expect(dialog.contains(region())).toBe(true)
      expect(region()).toHaveStyle({ opacity: '0' })
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 50)
      })
      expect(region()).toHaveStyle({ opacity: '1' })
      // ダイアログの中の所を指したときも, フェードアウトしてから移す
      target = inner
      rerender(<Spotlight guide={{ ...guide, currentTarget: () => target }} />)
      expect(region()).toHaveStyle({ opacity: '0' })
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 50)
      })
      expect(region()).toHaveStyle({ opacity: '1' })
    })

    it('ダイアログの中で押した所がダイアログと一緒に消えたら, 前の置き場所に残さず, 消してから画面の下の中ほどに出す', () => {
      vi.useFakeTimers()
      const dialog = document.createElement('dialog')
      const inner = document.createElement('button')
      inner.getBoundingClientRect = () => DOMRect.fromRect({ x: 40, y: 100, width: 80, height: 30 })
      dialog.append(inner)
      dialog.setAttribute('open', '')
      document.body.append(dialog)
      let target: Element | null = inner
      const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
      render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      expect(dialog.contains(region())).toBe(true)
      // 押すとダイアログが閉じ, 押した所も一緒に消えた. 次に光らせる所はまだ無い
      inner.remove()
      inner.getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 0, width: 0, height: 0 })
      dialog.remove()
      target = null
      for (let spent = 0; spent < GUIDE_TIMING.fade + 150; spent += 50)
        act(() => {
          vi.advanceTimersByTime(50)
        })
      expect(document.body.contains(region())).toBe(true)
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(Number.parseFloat(region().style.top)).toBeGreaterThan(400)
    })

    it('動きを減らす設定では, フェードせずにすぐ移す', () => {
      vi.useFakeTimers()
      const original = window.matchMedia
      window.matchMedia = ((query: string) => ({
        matches: query.includes('reduce'),
      })) as unknown as typeof window.matchMedia
      try {
        const last = boxed(100, 40)
        const coming = boxed(500, 40)
        let target: Element = last
        const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
        const { rerender } = render(<Spotlight guide={guide} />)
        target = coming
        rerender(<Spotlight guide={{ ...guide, phase: 'ready' }} />)
        const region = screen.getByRole('region', { name: '画面の案内' })
        expect(region).toHaveStyle({ opacity: '1' })
        expect(Number.parseFloat(region.style.top)).toBeGreaterThan(400)
      } finally {
        window.matchMedia = original
      }
    })

    it('「次へ」を押した直後に, 枠が前の手順で押した所へ戻らない', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      try {
        const last = boxed(100, 40)
        const coming = boxed(500, 40)
        const steps: GuideStep[] = [
          {
            lines: ['押します。'],
            panelStep: null,
            target: () => last,
            run: (ctx) => ctx.press(last),
          },
          {
            lines: ['次を押します。'],
            panelStep: null,
            target: () => coming,
            run: (ctx) => ctx.press(coming),
          },
          { lines: ['終わりです。'], panelStep: null, target: () => null, run: async () => {} },
        ]
        const holder: { guide: Guide | null } = { guide: null }
        function Both() {
          const guide = useGuide(steps)
          holder.guide = guide
          return <Spotlight guide={guide} />
        }
        render(<Both />)
        act(() => holder.guide!.start())
        await vi.waitFor(() => expect(holder.guide!.phase).toBe('ready'))
        const ring = () => Number.parseFloat(screen.getByTestId('tutorial-spotlight').style.top)
        await vi.waitFor(() => expect(ring()).toBeGreaterThan(400))
        // 「次へ」の後, 吹き出しの描き直しの最初のフレームでも, 枠は待つ間に光らせていた所に残る
        act(() => holder.guide!.next())
        expect(holder.guide!.phase).toBe('running')
        expect(ring()).toBeGreaterThan(400)
        act(() => holder.guide!.stop())
      } finally {
        delete (window as unknown as Record<string, unknown>)[INSTANT_GUIDE]
      }
    })

    it('文ごとに光らせる所を決めた手順は, 流している間も新しく光らせる所を見える所までスクロールする', () => {
      const first = boxed(100, 40)
      const second = boxed(500, 40)
      const scrolled: Element[] = []
      for (const element of [first, second])
        element.scrollIntoView = function (this: Element) {
          scrolled.push(this)
        }
      let target: Element = first
      // 画面を操作する章の手順は, 流している間はスクロールしない (アプリが押す所へスクロールするため)
      const operating = fakeGuide({ phase: 'running', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={operating} />)
      target = second
      rerender(<Spotlight guide={{ ...operating, currentTarget: () => target }} />)
      expect(scrolled).toEqual([])
      // 読む章の手順 (lineTargets) は, 文と一緒に光らせる所が替わったらスクロールする
      const reading = { ...step(false), lineTargets: [() => first, () => second] }
      target = first
      rerender(<Spotlight guide={{ ...operating, step: reading, currentTarget: () => target }} />)
      target = second
      rerender(
        <Spotlight guide={{ ...operating, step: reading, line: 1, currentTarget: () => target }} />,
      )
      expect(scrolled).toEqual([first, second])
    })

    it('画面の半分より高い要素は頭を見せ, それより低い要素は真ん中に合わせてスクロールする', () => {
      const small = boxed(100, 40)
      const tall = boxed(100, 40)
      tall.getBoundingClientRect = () =>
        DOMRect.fromRect({ x: 40, y: 100, width: 300, height: window.innerHeight })
      const blocks: [Element, ScrollLogicalPosition | undefined][] = []
      for (const element of [small, tall])
        element.scrollIntoView = function (
          this: Element,
          options?: boolean | ScrollIntoViewOptions,
        ) {
          blocks.push([this, typeof options === 'object' ? options.block : undefined])
        }
      let target: Element = small
      const guide = fakeGuide({ phase: 'ready', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      target = tall
      rerender(<Spotlight guide={{ ...guide, currentTarget: () => target }} />)
      expect(blocks).toEqual([
        [small, 'center'],
        [tall, 'start'],
      ])
    })

    it('動きを減らす設定では, 光らせる所へ動きを付けずにスクロールする', () => {
      const original = window.matchMedia
      window.matchMedia = ((query: string) => ({
        matches: query.includes('reduce'),
      })) as unknown as typeof window.matchMedia
      try {
        const element = boxed(100, 40)
        const behaviors: (ScrollBehavior | undefined)[] = []
        element.scrollIntoView = (options?: boolean | ScrollIntoViewOptions) => {
          behaviors.push(typeof options === 'object' ? options.behavior : undefined)
        }
        render(<Spotlight guide={fakeGuide({ phase: 'ready', currentTarget: () => element })} />)
        expect(behaviors).toEqual(['auto'])
      } finally {
        window.matchMedia = original
      }
    })

    it('文ごとに光らせる所を決めた手順は, 流している間も吹き出しをフェードアウトしてから移す', () => {
      vi.useFakeTimers()
      const first = boxed(100, 40)
      const second = boxed(500, 40)
      let target: Element | null = first
      const reading: GuideStep = {
        ...step(false),
        lines: ['1 つ目の文です。', '2 つ目の文です。', '3 つ目の文です。'],
        lineTargets: [() => first, () => second, () => null],
      }
      const guide = fakeGuide({ phase: 'running', step: reading, currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      // 案内を始めた所では, フェードせずにすぐ置く
      expect(region()).toHaveStyle({ opacity: '1' })
      const before = region().style.top
      expect(Number.parseFloat(before)).toBeLessThan(400)
      // 文が替わり, 光らせる所も替わる. フェードアウトの間は, 前の所に残る
      target = second
      rerender(<Spotlight guide={{ ...guide, line: 1, currentTarget: () => target }} />)
      expect(region()).toHaveStyle({ opacity: '0' })
      expect(region().style.top).toBe(before)
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 50)
      })
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(region()).toHaveTextContent('2 つ目の文です。')
      expect(Number.parseFloat(region().style.top)).toBeGreaterThan(400)
      // 光らせる所が無くなるときも, フェードアウトしてから吹き出しを移す
      const placed = region().style.top
      target = null
      rerender(<Spotlight guide={{ ...guide, line: 2, currentTarget: () => target }} />)
      expect(region()).toHaveStyle({ opacity: '0' })
      expect(region().style.top).toBe(placed)
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 50)
      })
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(region().style.top).not.toBe(placed)
    })

    it('アプリが手順をしている間に光らせる所が替わったときも, 吹き出しをフェードアウトしてから移す', () => {
      vi.useFakeTimers()
      const last = boxed(100, 40)
      const coming = boxed(500, 40)
      let target: Element = last
      const guide = fakeGuide({ phase: 'running', currentTarget: () => target })
      const { rerender } = render(<Spotlight guide={guide} />)
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      const before = region().style.top
      // アプリが次に押す所を指す. フェードアウトの間は, 前の所に残る
      target = coming
      rerender(<Spotlight guide={{ ...guide, currentTarget: () => target }} />)
      expect(region()).toHaveStyle({ opacity: '0' })
      expect(region().style.top).toBe(before)
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 50)
      })
      expect(region()).toHaveStyle({ opacity: '1' })
      expect(Number.parseFloat(region().style.top)).toBeGreaterThan(400)
    })

    it('文を出している途中で吹き出しを消して移したときは, 消していた間だけ見せ始めた時刻をずらして伝える', () => {
      vi.useFakeTimers()
      const last = boxed(100, 40)
      const coming = boxed(500, 40)
      let target: Element = last
      const reported: [string, number][] = []
      const guide = fakeGuide({
        phase: 'running',
        currentTarget: () => target,
        onShown: (text, at) => reported.push([text, at ?? -1]),
      })
      const { rerender } = render(<Spotlight guide={guide} />)
      const start = Date.now()
      expect(reported).toEqual([['手順の文です。', start]])
      act(() => {
        vi.advanceTimersByTime(1_000)
      })
      // 同じ文のまま, アプリが次に押す所を指したので吹き出しを消して移す
      target = coming
      rerender(<Spotlight guide={{ ...guide, currentTarget: () => target }} />)
      act(() => {
        vi.advanceTimersByTime(GUIDE_TIMING.fade + 50)
      })
      expect(screen.getByRole('region', { name: '画面の案内' })).toHaveStyle({ opacity: '1' })
      // 出し直した時刻から測り直さず, 消していた間 (フェードアウトの長さほど) だけずらす
      expect(reported).toHaveLength(2)
      const [text, at] = reported[1]!
      expect(text).toBe('手順の文です。')
      expect(at - start).toBeGreaterThanOrEqual(GUIDE_TIMING.fade)
      expect(at - start).toBeLessThan(GUIDE_TIMING.fade + 100)
    })

    /** useGuide と吹き出しを一緒に描き, 案内の値を holder に置く */
    const renderBoth = (steps: readonly GuideStep[]) => {
      const holder: { guide: Guide | null } = { guide: null }
      function Both() {
        const guide = useGuide(steps)
        holder.guide = guide
        return <Spotlight guide={guide} />
      }
      render(<Both />)
      return holder
    }
    // React の描き直しを act の区切りごとに流すので, 時間は 50ms ずつ進める (文のフェードのタイマーは, 描き
    // 直した後に置かれるため)
    const advance = async (ms: number) => {
      for (let passed = 0; passed < ms; passed += 50)
        await act(async () => {
          await vi.advanceTimersByTimeAsync(Math.min(50, ms - passed))
        })
    }

    it('押す所と一緒に出す文では, 吹き出しは前の文のまま押す所へ移らず, 前の所で消えてから新しい所に出る', async () => {
      vi.useFakeTimers()
      const first = boxed(100, 40)
      const second = boxed(500, 40)
      const holder = renderBoth([
        {
          lines: ['一つ目の文です。', '押す所の文です。'],
          panelStep: null,
          target: () => first,
          run: async (ctx) => {
            await ctx.say(0, first)
            await ctx.say(1, second)
          },
        },
      ])
      act(() => holder.guide!.start())
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      // 吹き出しが見えている間, 押す所の近く (下) に出すのは押す所の文だけ. 一つ目の文は上にある所 (first) の近くに出す
      const seen = new Set<string>()
      for (let t = 0; t < 15_000; t += 50) {
        await advance(50)
        if (Number.parseFloat(region().style.opacity || '1') === 0) continue
        const text = region().querySelector('p[aria-live]')
        if (text === null || (text as HTMLElement).style.opacity === '0') continue
        const low = Number.parseFloat(region().style.top) > 400
        seen.add(`${text.textContent} ${low ? '下' : '上'}`)
      }
      expect(seen).toEqual(new Set(['一つ目の文です。 上', '押す所の文です。 下']))
      act(() => holder.guide!.stop())
    })

    it('使う人を待ち終えた後は, 待つ前の文に戻さず, 次の文まで待つ文を出しておく', async () => {
      vi.useFakeTimers()
      // 使う人がファイルを選ぶダイアログ (選ぶと閉じる. 閉じた後は, 次の文まで 3 秒の間を置く)
      const picker = document.createElement('dialog')
      picker.setAttribute('open', '')
      document.body.append(picker)
      let picked = false
      const holder = renderBoth([
        {
          lines: ['ファイルは自分で選びます。', '選んだファイルを読みます。'],
          panelStep: null,
          target: () => null,
          run: async (ctx) => {
            await ctx.waitUser(
              () => null,
              '「選ぶ」を押すと、案内が続きます。',
              () => picked,
            )
            await ctx.say(1)
          },
        },
      ])
      act(() => holder.guide!.start())
      const region = () => screen.getByRole('region', { name: '画面の案内' })
      await advance(GUIDE_TIMING.fade * 2 + GUIDE_TIMING.lineMin + 2_000)
      expect(region()).toHaveTextContent('「選ぶ」を押すと、案内が続きます。')
      picked = true
      picker.removeAttribute('open')
      // 待ち終えてから次の文が出るまでに, 待つ前の文を出さない
      const texts: string[] = []
      for (let t = 0; t < 15_000; t += 100) {
        await advance(100)
        texts.push(region().querySelector('p[aria-live]')?.textContent ?? '')
      }
      expect(texts).not.toContain('ファイルは自分で選びます。')
      expect(texts.at(-1)).toBe('選んだファイルを読みます。')
      act(() => holder.guide!.stop())
    })
  })

  describe('ダイアログが画面の全てを占めるとき', () => {
    let dialog: HTMLDialogElement
    beforeEach(() => {
      dialog = document.createElement('dialog')
      dialog.setAttribute('open', '')
      dialog.getBoundingClientRect = () =>
        DOMRect.fromRect({ x: 0, y: 0, width: window.innerWidth, height: window.innerHeight })
      document.body.append(dialog)
    })
    afterEach(() => dialog.remove())

    it('途中の手順は 1 行に畳み, 「文を読む」を出す', () => {
      render(<Spotlight guide={fakeGuide({})} />)
      expect(screen.getByRole('region', { name: '画面の案内' })).toHaveAttribute('data-compact')
      expect(screen.getByRole('button', { name: '文を読む' })).toBeInTheDocument()
    })

    it.each([
      ['止まったとき', { phase: 'paused' as const }, '続きを任せる'],
      ['失敗したとき', { phase: 'error' as const, message: '続けられません。' }, 'もう一度試す'],
      [
        '最後の手順を終えたとき',
        { index: 1, step: step(true), phase: 'done' as const },
        '案内を閉じる',
      ],
    ])('%sは畳まずに開いて出し, 吹き出しのボタンを見せる', (_, over, button) => {
      render(<Spotlight guide={fakeGuide(over)} />)
      expect(screen.getByRole('region', { name: '画面の案内' })).not.toHaveAttribute('data-compact')
      expect(screen.getByRole('button', { name: button })).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: '文を読む' })).toBeNull()
    })
  })
})
