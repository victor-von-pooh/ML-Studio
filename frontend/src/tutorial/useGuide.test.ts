import { act, renderHook } from '@testing-library/react'

import { GuideMismatch, INSTANT_GUIDE } from './driver'
import type { GuideContext, GuideStep } from './script'
import { GUIDE_TRACE, type TraceEntry } from './trace'
import {
  FOLLOW_MS,
  GUIDE_OFF,
  GUIDE_TIMING,
  cursorTime,
  goneReason,
  guideEvents,
  guideReducer,
  guideTiming,
  lineTime,
  touchStops,
  useGuide,
  type GuideState,
} from './useGuide'

describe('画面の案内の進め方', () => {
  it('手順の無い台本では始めない', () => {
    expect(guideReducer(GUIDE_OFF, { type: 'start', total: 0 })).toBe(GUIDE_OFF)
  })

  const started = guideReducer(GUIDE_OFF, { type: 'start', total: 3 })

  it('始めると最初の手順が流れ, 終えたら最後の文のまま「次へ」を待ち, 「次へ」で次の手順が流れる', () => {
    expect(started).toMatchObject({ active: true, index: 0, phase: 'running', line: 0 })
    // 手順をしている間の「次へ」は受けない
    expect(guideReducer(started, { type: 'next', total: 3 })).toBe(started)
    const shown = guideReducer(started, { type: 'line', line: 2 })
    expect(shown.line).toBe(2)
    // 文は戻さない
    expect(guideReducer(shown, { type: 'line', line: 1 })).toBe(shown)
    const ready = guideReducer(shown, { type: 'finished', total: 3 })
    expect(ready).toMatchObject({ index: 0, phase: 'ready', line: 2 })
    // 手順を終えた後は文を替えない
    expect(guideReducer(ready, { type: 'line', line: 3 })).toBe(ready)
    expect(guideReducer(ready, { type: 'next', total: 3 })).toMatchObject({
      index: 1,
      phase: 'running',
      line: 0,
      attempt: 2,
    })
  })

  it('最後の手順を終えたら done にし, 位置は最後の手順に留める', () => {
    const last: GuideState = { ...started, index: 2, phase: 'running' }
    const done = guideReducer(last, { type: 'finished', total: 3 })
    expect(done).toMatchObject({ index: 2, phase: 'done' })
    expect(guideReducer(done, { type: 'next', total: 3 })).toBe(done)
  })

  it('手順の途中で触られたら止め, 続きを任されたら同じ手順を最初の文からやり直す', () => {
    const running = guideReducer(started, { type: 'line', line: 1 })
    const paused = guideReducer(running, { type: 'touched' })
    expect(paused).toMatchObject({ index: 0, phase: 'paused' })
    // 止めた後に届いた手順の終わりは受けない
    expect(guideReducer(paused, { type: 'finished', total: 3 })).toBe(paused)
    const resumed = guideReducer(paused, { type: 'resume' })
    expect(resumed).toMatchObject({ index: 0, phase: 'running', attempt: 2, line: 0 })
  })

  it('画面が台本と合わなければ理由を持って止め, もう一度試せる', () => {
    const failed = guideReducer(started, {
      type: 'failed',
      message: '「作る」が画面に出ませんでした。',
    })
    expect(failed).toMatchObject({ phase: 'error', message: '「作る」が画面に出ませんでした。' })
    expect(guideReducer(failed, { type: 'resume' })).toMatchObject({
      phase: 'running',
      message: null,
    })
  })

  it('やめると出さない状態に戻り, 出していない間の操作は受けない', () => {
    expect(guideReducer(started, { type: 'stop' })).toEqual(GUIDE_OFF)
    expect(guideReducer(GUIDE_OFF, { type: 'next', total: 3 })).toBe(GUIDE_OFF)
    expect(guideReducer(GUIDE_OFF, { type: 'touched' })).toBe(GUIDE_OFF)
    expect(guideReducer(GUIDE_OFF, { type: 'line', line: 1 })).toBe(GUIDE_OFF)
  })

  it('手順の途中で使う人を待つ間は, 触られても止めず, 待ち終えたら次の文を出すまで待つ文を出しておく', () => {
    const asking = guideReducer(started, { type: 'ask', text: 'ファイルを選んでください。' })
    expect(asking).toMatchObject({ phase: 'running', asking: 'ファイルを選んでください。' })
    expect(guideReducer(asking, { type: 'touched' })).toBe(asking)
    // 待ち終えても, 待つ前の文 (line) へ戻さず, 最後の待つ文を出しておく
    const asked = guideReducer(asking, { type: 'asked' })
    expect(asked).toMatchObject({
      phase: 'running',
      asking: null,
      waited: 'ファイルを選んでください。',
      line: 0,
    })
    // 次の文を出したら, 出しておいた待つ文を外す
    expect(guideReducer(asked, { type: 'line', line: 1 })).toMatchObject({ line: 1, waited: null })
    // 手順を終えたら, 最後の文を出して「次へ」を待つ
    expect(guideReducer(asked, { type: 'finished', total: 3 })).toMatchObject({
      phase: 'ready',
      waited: null,
    })
    // 次に待つときと, 止まったときも外す
    expect(guideReducer(asked, { type: 'ask', text: '次の待つ文。' }).waited).toBeNull()
    expect(guideReducer(asked, { type: 'touched' })).toMatchObject({
      phase: 'paused',
      waited: null,
    })
    expect(guideReducer(asked, { type: 'failed', message: '止まりました。' }).waited).toBeNull()
    // 待っている間に手順を終えたら, 待ちを外して「次へ」を待つ
    expect(guideReducer(asking, { type: 'finished', total: 3 })).toMatchObject({
      index: 0,
      phase: 'ready',
      asking: null,
      waited: null,
    })
    // 手順をしていないときの待ちは受けない
    const ready = guideReducer(started, { type: 'finished', total: 3 })
    expect(guideReducer(ready, { type: 'ask', text: '文' })).toBe(ready)
  })
})

describe('画面の案内の速さ', () => {
  afterEach(() => {
    delete (window as unknown as Record<string, unknown>)[INSTANT_GUIDE]
  })

  it('既定は目で追える速さで, e2e が目印を置いたときだけ全て 0 にする', () => {
    expect(GUIDE_TIMING).toMatchObject({
      cursorMin: 1000,
      cursorMax: 2000,
      beforePress: 3000,
      afterPress: 3000,
      linePerChar: 250,
      lineMin: 5000,
      char: 90,
    })
    expect(guideTiming()).toMatchObject({ ...GUIDE_TIMING, motion: true })
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
    const instant = guideTiming()
    for (const key of Object.keys(GUIDE_TIMING))
      expect(instant[key as keyof typeof GUIDE_TIMING], key).toBe(0)
    expect(instant.motion).toBe(false)
    // true 以外の値では縮めない
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = 'yes'
    expect(guideTiming()).toMatchObject(GUIDE_TIMING)
  })

  it('動きを減らす設定では, フェードとカーソルの移動を省き, 間は残す', () => {
    const original = window.matchMedia
    window.matchMedia = ((query: string) => ({
      matches: query.includes('reduce'),
    })) as unknown as typeof window.matchMedia
    try {
      const reduced = guideTiming()
      expect(reduced).toMatchObject({
        fade: 0,
        cursorMin: 0,
        cursorMax: 0,
        scroll: 0,
        motion: false,
      })
      expect(reduced).toMatchObject({
        beforePress: 3000,
        afterPress: 3000,
        lineMin: 5000,
        char: 90,
      })
      expect(cursorTime(500, reduced, 1600)).toBe(0)
    } finally {
      window.matchMedia = original
    }
  })

  it('文を出しておく時間は字数で決め, 短い文でも 5 秒は出す', () => {
    const timing = guideTiming()
    expect(lineTime('短い文。', timing)).toBe(5000)
    expect(lineTime('あ'.repeat(30), timing)).toBe(7500)
  })

  it('カーソルが動く時間は, 近い所で 1 秒, 画面の幅だけ離れると 2 秒で, 動かさなくてよいときは 0', () => {
    const timing = guideTiming()
    expect(cursorTime(0, timing, 1600)).toBe(0)
    expect(cursorTime(16, timing, 1600)).toBe(1010)
    expect(cursorTime(800, timing, 1600)).toBe(1500)
    expect(cursorTime(1600, timing, 1600)).toBe(2000)
    // 画面の幅より遠くても 2 秒まで
    expect(cursorTime(3000, timing, 1600)).toBe(2000)
  })
})

describe('画面の案内の手順の流れ', () => {
  afterEach(() => {
    delete (window as unknown as Record<string, unknown>)[INSTANT_GUIDE]
    document.body.innerHTML = ''
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  /** 文を出した順を集める手順 */
  const recorder = (lines: string[], run: (ctx: GuideContext) => Promise<void>): GuideStep => ({
    lines,
    panelStep: null,
    target: () => null,
    run,
  })

  /** 要素に画面の枠を持たせる (jsdom は描画しないので, 枠の大きさが全て 0 になるため) */
  const boxed = <T extends Element>(element: T, top = 100, left = 50): T => {
    element.getBoundingClientRect = () =>
      ({ top, left, width: 40, height: 20, right: left + 40, bottom: top + 20 }) as DOMRect
    return element
  }

  it('待ちを 0 にすると, 文を 1 つずつ出し, カーソルを当てて押し, 最後の文のまま止まる', async () => {
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
    const button = document.createElement('button')
    button.textContent = '作る'
    document.body.append(button)
    const clicked = vi.fn()
    button.addEventListener('click', clicked)
    const seen: number[] = []
    const steps = [
      recorder(['一つ目。', '二つ目。', '三つ目。'], async (ctx) => {
        await ctx.say(1)
        await ctx.press(button)
      }),
      recorder(['次の手順。'], async () => {}),
    ]
    const { result } = renderHook(() => {
      const guide = useGuide(steps)
      seen.push(guide.line)
      return guide
    })
    act(() => result.current.start())
    await vi.waitFor(() => expect(result.current.phase).toBe('ready'))
    expect(clicked).toHaveBeenCalledTimes(1)
    // 手順の後に残った文も出してから止まる
    expect(result.current.line).toBe(2)
    expect(new Set(seen)).toEqual(new Set([0, 1, 2]))
    // カーソルを置き, 押した所へ動かした
    const cursor = document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')
    expect(cursor).not.toBeNull()
    act(() => result.current.next())
    await vi.waitFor(() => expect(result.current.phase).toBe('done'))
    expect(result.current).toMatchObject({ index: 1, line: 0 })
    act(() => result.current.stop())
    // やめるとカーソルを外す
    expect(document.querySelector('[data-testid="tutorial-cursor"]')).toBeNull()
  })

  it('出した文をもう一度頼んでも止まらず, 次の文へ進める', async () => {
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
    const steps = [
      recorder(['一つ目。', '二つ目。', '三つ目。'], async (ctx) => {
        // 既に出した文を頼むと, 何もせずに戻る (文を進める処理が空回りしない)
        await ctx.say(0)
        ctx.cue(0)
        await ctx.say(1)
        await ctx.say(1)
        ctx.cue(1)
        await ctx.say(2)
      }),
    ]
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    await vi.waitFor(() => expect(result.current.phase).toBe('done'))
    expect(result.current.line).toBe(2)
  })

  it('止まった手順を続けるときは, 手順が決めた初めの文から出す', async () => {
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
    let fail = true
    const seen: number[] = []
    const steps = [
      {
        ...recorder(['一つ目。', '二つ目。', '三つ目。'], async (ctx) => {
          await ctx.say(1)
          if (fail) throw new GuideMismatch('止まりました。')
          await ctx.say(2)
        }),
        firstLine: () => (fail ? 0 : 1),
      },
    ]
    const { result } = renderHook(() => {
      const guide = useGuide(steps)
      seen.push(guide.line)
      return guide
    })
    act(() => result.current.start())
    await vi.waitFor(() => expect(result.current.phase).toBe('error'))
    fail = false
    seen.length = 0
    // 続けた後に案内が出した文を, 動きの記録で見る (reducer の line だけでなく, 手順を流す側が出す文も
    // 初めの文から始まるかを見るため)
    const log: TraceEntry[] = []
    ;(window as unknown as Record<string, unknown>)[GUIDE_TRACE] = log
    try {
      act(() => result.current.resume())
      await vi.waitFor(() => expect(result.current.phase).toBe('done'))
    } finally {
      delete (window as unknown as Record<string, unknown>)[GUIDE_TRACE]
    }
    // 続けた後は, 初めの文 (0) を出さずに 1 から出す
    expect(seen).not.toContain(0)
    expect(result.current.line).toBe(2)
    expect(log.find((entry) => entry.kind === 'step')?.text).toBe('二つ目。')
    expect(log.filter((entry) => entry.kind === 'line').map((entry) => entry.line)).toEqual([2])
  })

  it('jump で飛ばした文は出さず, 次に頼んだ文から出す', async () => {
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
    const button = document.createElement('button')
    document.body.append(button)
    const seen: number[] = []
    const steps = [
      recorder(['一つ目。', '二つ目。', '三つ目。', '四つ目。'], async (ctx) => {
        ctx.jump(2)
        await ctx.say(2)
        await ctx.press(button)
      }),
    ]
    const { result } = renderHook(() => {
      const guide = useGuide(steps)
      seen.push(guide.line)
      return guide
    })
    act(() => result.current.start())
    await vi.waitFor(() => expect(result.current.phase).toBe('done'))
    expect(result.current.line).toBe(3)
    expect(seen).not.toContain(1)
    expect(new Set(seen)).toEqual(new Set([0, 2, 3]))
  })

  it('本当の速さでは, 前の文を字数で決めた時間だけ出してから次の文に替える', async () => {
    vi.useFakeTimers()
    const steps = [
      recorder(['一つ目の文です。', '二つ目。'], async (ctx) => {
        await ctx.say(1)
      }),
    ]
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    const first = GUIDE_TIMING.fade * 2 + GUIDE_TIMING.lineMin
    await act(async () => {
      await vi.advanceTimersByTimeAsync(first - 100)
    })
    expect(result.current.line).toBe(0)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(200)
    })
    expect(result.current.line).toBe(1)
    // 最後の文も, 出しておく時間を終えてから「次へ」を待つ形にする
    await act(async () => {
      await vi.advanceTimersByTimeAsync(GUIDE_TIMING.fade * 2 + GUIDE_TIMING.lineMin - 300)
    })
    expect(result.current.phase).toBe('running')
    await act(async () => {
      await vi.advanceTimersByTimeAsync(400)
    })
    expect(result.current.phase).toBe('done')
  })

  it('触って止めるのは, アプリが画面を操作している間に, 吹き出しの外を使う人が触ったときだけ', () => {
    vi.spyOn(guideEvents, 'byUser').mockReturnValue(true)
    const bubble = document.createElement('div')
    bubble.setAttribute('data-tutorial-guide', '')
    document.body.append(bubble)
    const outside = new MouseEvent('pointerdown', { bubbles: true })
    Object.defineProperty(outside, 'target', { value: document.body })
    const inside = new MouseEvent('pointerdown', { bubbles: true })
    Object.defineProperty(inside, 'target', { value: bubble })
    expect(touchStops(outside, 1, false)).toBe(true)
    // 文を出して待っているだけの間, 使う人を待つ間, 吹き出しの中の操作では止めない
    expect(touchStops(outside, 0, false)).toBe(false)
    expect(touchStops(outside, 1, true)).toBe(false)
    expect(touchStops(inside, 1, false)).toBe(false)
    // 案内が送るイベント (isTrusted が false) では止めない
    vi.spyOn(guideEvents, 'byUser').mockReturnValue(false)
    expect(touchStops(outside, 1, false)).toBe(false)
  })

  it('文を出しているだけの間に画面を触っても止めず, 操作の中で触ったら止めて文も進めない', async () => {
    vi.useFakeTimers()
    vi.spyOn(guideEvents, 'byUser').mockReturnValue(true)
    const button = document.createElement('button')
    document.body.append(button)
    const clicked = vi.fn()
    button.addEventListener('click', clicked)
    const steps = [
      recorder(['一つ目。', '二つ目。', '三つ目。'], async (ctx) => {
        await ctx.say(1)
        await ctx.press(button)
        await ctx.say(2)
      }),
    ]
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    // 一つ目の文を出している間 (操作の前) に触っても止めない
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500)
      document.body.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true }))
    })
    expect(result.current.phase).toBe('running')
    // 二つ目の文に替わり, カーソルが押す所へ動いている間に触ると止める
    const second = GUIDE_TIMING.fade * 2 + GUIDE_TIMING.lineMin
    await act(async () => {
      await vi.advanceTimersByTimeAsync(second - 500 + GUIDE_TIMING.fade * 2 + 700)
    })
    expect(result.current.line).toBe(1)
    await act(async () => {
      document.body.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true }))
      await vi.advanceTimersByTimeAsync(20_000)
    })
    expect(result.current.phase).toBe('paused')
    expect(result.current.line).toBe(1)
    expect(clicked).not.toHaveBeenCalled()
  })

  it('文が 1 つの手順は, 文を出しておく時間を待たずに「次へ」を押せる', async () => {
    vi.useFakeTimers()
    const steps = [recorder(['長い文を読んでから次へ進む手順の文です。'], async () => {})]
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10)
    })
    expect(result.current.phase).toBe('done')
  })

  it('文ごとに光らせる所を決めた手順は, 吹き出しに出している文の所を光らせ, 文を替えるときに一緒に替える', async () => {
    vi.useFakeTimers()
    const bar = boxed(document.createElement('header'), 10)
    const panel = boxed(document.createElement('aside'), 300)
    const next = boxed(document.createElement('button'), 500)
    document.body.append(bar, panel, next)
    const steps: GuideStep[] = [
      {
        ...recorder(['上部のバーです。', '上部のバーの文です。', '欄の文です。'], (ctx) =>
          ctx.say(2),
        ),
        lineTargets: [() => bar, () => bar, () => panel],
      },
      {
        ...recorder(['光らせる所が無い文です。', '次の章の文です。'], (ctx) => ctx.say(1)),
        lineTargets: [() => null, () => next],
      },
    ]
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    expect(result.current.currentTarget()).toBe(bar)
    // 1 つ目の文を出しておく時間の間は, 次の区切りの所 (欄) を先に光らせない
    const shown = GUIDE_TIMING.fade * 2 + GUIDE_TIMING.lineMin
    await act(async () => {
      await vi.advanceTimersByTimeAsync(shown + 100)
    })
    expect(result.current.line).toBe(1)
    expect(result.current.currentTarget()).toBe(bar)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(GUIDE_TIMING.lineMin - 400)
    })
    expect(result.current.line).toBe(1)
    expect(result.current.currentTarget()).toBe(bar)
    // 文を替えるときに, 光らせる所も替える
    await act(async () => {
      await vi.advanceTimersByTimeAsync(GUIDE_TIMING.fade * 2 + 400)
    })
    expect(result.current.line).toBe(2)
    expect(result.current.currentTarget()).toBe(panel)
    // 「次へ」を待つ間は, 最後の文の所を光らせたまま (読む所を指して終えた手順のため)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(GUIDE_TIMING.fade * 2 + GUIDE_TIMING.lineMin)
    })
    expect(result.current.phase).toBe('ready')
    expect(result.current.currentTarget()).toBe(panel)
    // 次の手順は, 最初の文の所 (光らせる所が無い) から始める
    act(() => result.current.next())
    expect(result.current.currentTarget()).toBeNull()
    await act(async () => {
      await vi.advanceTimersByTimeAsync((GUIDE_TIMING.fade * 2 + GUIDE_TIMING.lineMin) * 2 + 100)
    })
    expect(result.current.phase).toBe('done')
    expect(result.current.currentTarget()).toBe(next)
  })

  it('何も操作しなかった手順 (済んだ所を飛ばした) は, 途中の文を出さずに最後の文にする', async () => {
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
    const seen: number[] = []
    const steps = [
      recorder(['「作る」を押します。', '画面が開きます。', '済みました。'], async () => {}),
    ]
    const { result } = renderHook(() => {
      const guide = useGuide(steps)
      seen.push(guide.line)
      return guide
    })
    act(() => result.current.start())
    await vi.waitFor(() => expect(result.current.phase).toBe('done'))
    expect(result.current.line).toBe(2)
    expect(seen).not.toContain(1)
  })

  it('cue で文を頼んでから何も操作せずに終えた手順も, 頼んだ途中の文を流さずに最後の文にする', async () => {
    vi.useFakeTimers()
    const seen: number[] = []
    const steps = [
      recorder(['「作る」を押します。', '画面が開きます。', '済みました。'], async (ctx) => {
        ctx.cue(2)
      }),
    ]
    const { result } = renderHook(() => {
      const guide = useGuide(steps)
      seen.push(guide.line)
      return guide
    })
    act(() => result.current.start())
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000)
    })
    expect(result.current).toMatchObject({ phase: 'done', line: 2 })
    expect(seen).not.toContain(1)
  })

  it('使う人を待つ前に今の文を出し終え, 待つ間の文も 1 つずつ出して最後の文で待つ', async () => {
    vi.useFakeTimers()
    let picked = false
    const steps = [
      recorder(['ファイルを選びます。'], async (ctx) => {
        await ctx.waitUser(
          () => null,
          ['一つ目の待つ文。', '二つ目の待つ文。'],
          () => picked,
        )
      }),
    ]
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    const once = GUIDE_TIMING.fade * 2 + GUIDE_TIMING.lineMin
    await act(async () => {
      await vi.advanceTimersByTimeAsync(once - 100)
    })
    // 手順の文を出しておく時間の間は, 待つ文に替えない
    expect(result.current.asking).toBeNull()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(200)
    })
    expect(result.current.asking).toBe('一つ目の待つ文。')
    await act(async () => {
      await vi.advanceTimersByTimeAsync(once)
    })
    expect(result.current.asking).toBe('二つ目の待つ文。')
    // 最後の文のまま待ち続ける
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000)
    })
    expect(result.current).toMatchObject({ phase: 'running', asking: '二つ目の待つ文。' })
    picked = true
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500)
    })
    expect(result.current).toMatchObject({ phase: 'done', asking: null })
  })

  it('待ち終えたら待つ前の文へ戻さず, 最後の待つ文を出しておく時間が過ぎてから次の文を出す', async () => {
    vi.useFakeTimers()
    let picked = false
    const steps = [
      recorder(['ファイルを選びます。', '選んだファイルを読みます。'], async (ctx) => {
        await ctx.waitUser(
          () => null,
          ['一つ目の待つ文。', '最後の待つ文。'],
          () => picked,
        )
        await ctx.say(1)
      }),
    ]
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    // 手順の文と一つ目の待つ文を出しておく時間が過ぎ, 最後の待つ文を出す
    const once = GUIDE_TIMING.fade * 2 + GUIDE_TIMING.lineMin
    await act(async () => {
      await vi.advanceTimersByTimeAsync(once * 2 + 100)
    })
    expect(result.current.asking).toBe('最後の待つ文。')
    // 最後の待つ文を出してから 1 秒で使う人が済ませる
    picked = true
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000)
    })
    // 待つ前の文 (line 0) へ戻さず, 最後の待つ文を出しておく
    expect(result.current).toMatchObject({
      phase: 'running',
      asking: null,
      waited: '最後の待つ文。',
      line: 0,
    })
    // 次の文は, 最後の待つ文を出しておく時間が過ぎてから出す (待つ前の文の時間をもう一度取らない)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(once - 1_000 - 300)
    })
    expect(result.current).toMatchObject({ waited: '最後の待つ文。', line: 0 })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(400)
    })
    expect(result.current).toMatchObject({ waited: null, line: 1 })
  })

  it('前の文を出し終える前に使う人が済ませていたら, 待つ文を出さない', async () => {
    vi.useFakeTimers()
    let picked = false
    const asked: (string | null)[] = []
    const steps = [
      recorder(['ファイルを選びます。', '選んだファイルを読みます。'], async (ctx) => {
        await ctx.waitUser(
          () => null,
          '待つ文。',
          () => picked,
        )
        await ctx.say(1)
      }),
    ]
    const log: TraceEntry[] = []
    ;(window as unknown as Record<string, unknown>)[GUIDE_TRACE] = log
    try {
      const { result } = renderHook(() => {
        const guide = useGuide(steps)
        asked.push(guide.asking, guide.waited)
        return guide
      })
      act(() => result.current.start())
      // 手順の文を出している間に, 使う人が済ませる
      await act(async () => {
        await vi.advanceTimersByTimeAsync(2_000)
      })
      picked = true
      await act(async () => {
        await vi.advanceTimersByTimeAsync(GUIDE_TIMING.fade * 2 + GUIDE_TIMING.lineMin)
      })
      expect(result.current.line).toBe(1)
    } finally {
      delete (window as unknown as Record<string, unknown>)[GUIDE_TRACE]
    }
    expect(asked.filter((text) => text !== null)).toEqual([])
    expect(log.filter((entry) => entry.kind === 'ask')).toEqual([])
  })

  it('押す所と一緒に出す文は, 前の文を出し終えてから, 押す所を光らせて出す', async () => {
    vi.useFakeTimers()
    const first = boxed(document.createElement('button'), 100)
    const second = boxed(document.createElement('button'), 500)
    // 画面の外にある押す所 (スクロールして見せる)
    const outside = boxed(document.createElement('button'), 2_000)
    const scrolled = vi.fn()
    outside.scrollIntoView = scrolled
    document.body.append(first, second, outside)
    const steps = [
      recorder(
        ['一つ目の文です。', '二つ目の押す所の文。', '三つ目の押す所の文。'],
        async (ctx) => {
          await ctx.say(0, first)
          await ctx.say(1, second)
          await ctx.say(2, outside)
        },
      ),
    ]
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    const once = GUIDE_TIMING.fade * 2 + GUIDE_TIMING.lineMin
    // 既に出している文の押す所は, すぐ光らせる
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100)
    })
    expect(result.current.currentTarget()).toBe(first)
    // 一つ目の文を出している間は, 二つ目の文の押す所を先に光らせない
    await act(async () => {
      await vi.advanceTimersByTimeAsync(once - 300)
    })
    expect(result.current).toMatchObject({ line: 0 })
    expect(result.current.currentTarget()).toBe(first)
    // 文を替えるときに, 光らせる所も替える
    await act(async () => {
      await vi.advanceTimersByTimeAsync(400)
    })
    expect(result.current).toMatchObject({ line: 1 })
    expect(result.current.currentTarget()).toBe(second)
    // 画面の外にある押す所も, 前の文を出している間はスクロールせず, 文を替えるときにスクロールする
    await act(async () => {
      await vi.advanceTimersByTimeAsync(once - 400)
    })
    expect(result.current).toMatchObject({ line: 1 })
    expect(result.current.currentTarget()).toBe(second)
    expect(scrolled).not.toHaveBeenCalled()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(400)
    })
    expect(result.current).toMatchObject({ line: 2 })
    expect(result.current.currentTarget()).toBe(outside)
    expect(scrolled).toHaveBeenCalledTimes(1)
  })

  it('画面が読み直していて押せないボタンは, 押せるようになるのを待ってから 1 回だけ押す', async () => {
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
    const button = boxed(document.createElement('button'))
    button.textContent = '学習のプロジェクトへ書き出す'
    button.disabled = true
    document.body.append(button)
    const press = vi.spyOn(button, 'click')
    const clicked = vi.fn()
    button.addEventListener('click', clicked)
    const steps = [recorder(['押します。'], async (ctx) => ctx.press(button))]
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    // カーソルを当てた後も, 押せない間は押さずに待つ
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 250))
    })
    expect(result.current.currentTarget()).toBe(button)
    expect(press).not.toHaveBeenCalled()
    expect(result.current.phase).toBe('running')
    button.disabled = false
    await vi.waitFor(() => expect(result.current.phase).toBe('done'))
    expect(clicked).toHaveBeenCalledTimes(1)
  })

  it('ボタンが押せないままなら, 画面の文を読むように知らせて止まる', async () => {
    vi.useFakeTimers()
    const button = boxed(document.createElement('button'))
    button.textContent = '学習のプロジェクトへ書き出す'
    button.disabled = true
    document.body.append(button)
    const steps = [recorder(['押します。'], async (ctx) => ctx.press(button))]
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    await act(async () => {
      await vi.advanceTimersByTimeAsync(80_000)
    })
    expect(result.current).toMatchObject({
      phase: 'error',
      message:
        '「学習のプロジェクトへ書き出す」を押せるようになりませんでした。画面の文を読んでください。',
    })
  })

  it('ダイアログが開いたらカーソルを隠し, 次に指す所で出し直す', async () => {
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
    const dialog = document.createElement('dialog')
    const open = boxed(document.createElement('button'), 200)
    open.addEventListener('click', () => dialog.setAttribute('open', ''))
    const inner = boxed(document.createElement('button'))
    dialog.append(inner)
    document.body.append(open, dialog)
    let atOpen = ''
    let afterOpen = ''
    let atInner = ''
    const steps = [
      recorder(['開きます。', '中を押します。'], async (ctx) => {
        await ctx.point(open)
        atOpen = cursorElement()?.style.opacity ?? ''
        await ctx.press(open)
        await new Promise((resolve) => setTimeout(resolve, 0))
        afterOpen = cursorElement()?.style.opacity ?? ''
        await ctx.say(1)
        await ctx.press(inner)
        atInner = cursorElement()?.style.opacity ?? ''
      }),
    ]
    const cursorElement = () =>
      document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    await vi.waitFor(() => expect(result.current.phase).toBe('done'))
    expect(atOpen).toBe('1')
    expect(afterOpen).toBe('0')
    expect(atInner).toBe('1')
  })

  it('当てた要素が動いたらカーソルも付いていき, 消えたら隠す', async () => {
    vi.useFakeTimers()
    const button = document.createElement('button')
    document.body.append(button)
    let top = 100
    button.getBoundingClientRect = () =>
      ({ top, left: 50, width: 40, height: 20, right: 90, bottom: top + 20 }) as DOMRect
    const steps = [
      recorder(['押します。'], async (ctx) => {
        await ctx.press(button)
      }),
    ]
    const cursorElement = () =>
      document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')!
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    // カーソルが着いた後 (押す前の間) に, 要素が下へ動く
    await act(async () => {
      await vi.advanceTimersByTimeAsync(GUIDE_TIMING.cursorMax + 500)
    })
    expect(cursorElement().style.top).toBe('110px')
    top = 300
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100)
    })
    expect(cursorElement().style.top).toBe('310px')
    expect(cursorElement().style.left).toBe('70px')
    // 30px より大きく動いたときは, 短く動いて付いていく
    expect(cursorElement().style.transition).toContain(`top ${FOLLOW_MS}ms`)
    // 当てた要素が画面から消えたら, 次に指す所までカーソルを隠す
    button.remove()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100)
    })
    expect(cursorElement().style.opacity).toBe('0')
    act(() => result.current.stop())
  })

  it('当てた要素が画面に残ったまま見えなくなったら, 左上の角へ動かさずに隠す', async () => {
    vi.useFakeTimers()
    const section = document.createElement('section')
    const zero = boxed(document.createElement('button'))
    const folded = boxed(document.createElement('button'))
    section.append(folded)
    document.body.append(zero, section)
    const steps = [
      recorder(['一つ目を指します。'], async (ctx) => {
        await ctx.point(zero)
      }),
      recorder(['二つ目を指します。'], async (ctx) => {
        await ctx.point(folded)
      }),
    ]
    const cursorElement = () =>
      document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')!
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    await act(async () => {
      await vi.advanceTimersByTimeAsync(GUIDE_TIMING.cursorMax + 500)
    })
    expect(cursorElement().style.opacity).not.toBe('0')
    // 閉じたダイアログの中のように, 要素が残ったまま大きさが全て 0 になる
    zero.getBoundingClientRect = () =>
      ({ top: 0, left: 0, width: 0, height: 0, right: 0, bottom: 0 }) as DOMRect
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100)
    })
    expect(cursorElement().style.opacity).toBe('0')
    expect(cursorElement().style.top).toBe('110px')
    expect(cursorElement().style.left).toBe('70px')
    // 次に指す所で出し直し, 畳んだ欄 (hidden) の中に入ったときも隠す
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000)
    })
    expect(result.current.phase).toBe('ready')
    act(() => result.current.next())
    await act(async () => {
      await vi.advanceTimersByTimeAsync(GUIDE_TIMING.cursorMax + 500)
    })
    expect(cursorElement().style.opacity).toBe('1')
    section.hidden = true
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100)
    })
    expect(cursorElement().style.opacity).toBe('0')
    expect(cursorElement().style.top).toBe('110px')
    act(() => result.current.stop())
  })

  it('見えない要素を指すときは, カーソルを左上の角へ動かさずに隠したまま, 押して先へ進む', async () => {
    vi.useFakeTimers()
    const shown = boxed(document.createElement('button'))
    const folded = document.createElement('section')
    folded.hidden = true
    const inside = document.createElement('button')
    const clicked = vi.fn()
    inside.addEventListener('click', clicked)
    folded.append(inside)
    document.body.append(shown, folded)
    const steps = [
      recorder(['見える所を指します。', '見えない所を押します。'], async (ctx) => {
        await ctx.point(shown)
        await ctx.say(1)
        await ctx.press(inside)
      }),
    ]
    const cursorElement = () =>
      document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')!
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    await act(async () => {
      await vi.advanceTimersByTimeAsync(GUIDE_TIMING.cursorMax + 500)
    })
    expect(cursorElement().style.opacity).not.toBe('0')
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000)
    })
    expect(result.current.phase).toBe('done')
    expect(clicked).toHaveBeenCalledTimes(1)
    // 見えない要素の枠 (全て 0) へは動かず, 前に指した所で隠れている
    expect(cursorElement().style.opacity).toBe('0')
    expect(cursorElement().style.top).toBe('110px')
    expect(cursorElement().style.left).toBe('70px')
    act(() => result.current.stop())
  })

  it('カーソルが動いている間に指す要素が見えなくなったら, 左上の角へ動かさずに隠す', async () => {
    vi.useFakeTimers()
    const button = boxed(document.createElement('button'))
    document.body.append(button)
    const steps = [
      recorder(['指します。'], async (ctx) => {
        await ctx.point(button)
      }),
    ]
    const cursorElement = () =>
      document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    // カーソルが要素へ動き始めるまで進める (動く時間は 1 秒以上)
    for (let i = 0; i < 100 && cursorElement()?.style.top !== '110px'; i++) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10)
      })
    }
    expect(cursorElement()?.style.top).toBe('110px')
    expect(cursorElement()?.style.opacity).not.toBe('0')
    // 動いている間に, 閉じたダイアログの中のように大きさが全て 0 になる
    button.getBoundingClientRect = () =>
      ({ top: 0, left: 0, width: 0, height: 0, right: 0, bottom: 0 }) as DOMRect
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000)
    })
    expect(result.current.phase).toBe('done')
    expect(cursorElement()?.style.opacity).toBe('0')
    expect(cursorElement()?.style.top).toBe('110px')
    expect(cursorElement()?.style.left).toBe('70px')
    act(() => result.current.stop())
  })

  it('カーソルが動いている間にダイアログが開いてカーソルを隠したら, 着いたときに置き直さずに隠したままにする', async () => {
    vi.useFakeTimers()
    let top = 100
    const button = document.createElement('button')
    button.getBoundingClientRect = () =>
      ({ top, left: 50, width: 40, height: 20, right: 90, bottom: top + 20 }) as DOMRect
    const dialog = document.createElement('dialog')
    document.body.append(button, dialog)
    const steps = [
      recorder(['一つ目を指します。', '二つ目を指します。'], async (ctx) => {
        await ctx.point(button)
        await ctx.say(1)
        top = 300
        await ctx.point(button)
      }),
    ]
    const cursorElement = () =>
      document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')!
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    // 1 つ目で出し, 2 つ目へ動き始めるまで進める (要素が下へ動いたので, カーソルが動く)
    for (let i = 0; i < 2000 && cursorElement().style.top !== '310px'; i++) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10)
      })
    }
    expect(cursorElement().style.top).toBe('310px')
    expect(cursorElement().style.opacity).toBe('1')
    // 動いている間に, ダイアログが開いてカーソルを隠し, 指す要素も描き直されて少しずれる
    await act(async () => {
      dialog.setAttribute('open', '')
      top = 320
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(cursorElement().style.opacity).toBe('0')
    await act(async () => {
      await vi.advanceTimersByTimeAsync(GUIDE_TIMING.cursorMax + 100)
    })
    // 着いた所で置き直さないので, 隠したまま (置き直すと, その場でカーソルが出る)
    expect(cursorElement().style.opacity).toBe('0')
    expect(cursorElement().style.top).toBe('310px')
    act(() => result.current.stop())
  })

  it('当てた要素の大きさと見え方から, カーソルを置いておけるかを決める', () => {
    const button = document.createElement('button')
    expect(goneReason(button)).toBe('removed')
    document.body.append(button)
    // jsdom は描画しないので枠の大きさが 0 で, 見えないときと同じに扱う
    expect(goneReason(button)).toBe('hidden')
    boxed(button)
    expect(goneReason(button)).toBeNull()
    button.hidden = true
    expect(goneReason(button)).toBe('hidden')
  })

  it('動きを減らす設定では, 当てた要素が大きく動いても, 時間をかけずにすぐ合わせる', async () => {
    vi.useFakeTimers()
    const original = window.matchMedia
    window.matchMedia = ((query: string) => ({
      matches: query.includes('reduce'),
    })) as unknown as typeof window.matchMedia
    try {
      const button = document.createElement('button')
      document.body.append(button)
      let top = 100
      button.getBoundingClientRect = () =>
        ({ top, left: 50, width: 40, height: 20, right: 90, bottom: top + 20 }) as DOMRect
      const steps = [
        recorder(['押します。'], async (ctx) => {
          await ctx.press(button)
        }),
      ]
      const cursorElement = () =>
        document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')!
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await act(async () => {
        await vi.advanceTimersByTimeAsync(500)
      })
      expect(cursorElement().style.top).toBe('110px')
      // 30px より大きく動いても, 時間をかけずに合わせる
      top = 400
      await act(async () => {
        await vi.advanceTimersByTimeAsync(100)
      })
      expect(cursorElement().style.top).toBe('410px')
      expect(cursorElement().style.transition).toBe('none')
      act(() => result.current.stop())
    } finally {
      window.matchMedia = original
    }
  })

  it('画面 (URL) が替わったら, 次に指す所までカーソルを隠す', async () => {
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
    const go = boxed(document.createElement('button'), 200)
    go.addEventListener('click', () => window.history.pushState(null, '', '/next-page'))
    const after = boxed(document.createElement('button'))
    document.body.append(go, after)
    let atGo = ''
    let afterGo = ''
    let atAfter = ''
    const steps = [
      recorder(['移ります。', '次を押します。'], async (ctx) => {
        await ctx.point(go)
        atGo = cursorElement()?.style.opacity ?? ''
        await ctx.press(go)
        // URL の変化は 50ms ごとに見る
        await new Promise((resolve) => setTimeout(resolve, 120))
        afterGo = cursorElement()?.style.opacity ?? ''
        await ctx.say(1)
        await ctx.press(after)
        atAfter = cursorElement()?.style.opacity ?? ''
      }),
    ]
    const cursorElement = () =>
      document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    await vi.waitFor(() => expect(result.current.phase).toBe('done'))
    expect(atGo).toBe('1')
    expect(afterGo).toBe('0')
    expect(atAfter).toBe('1')
    window.history.pushState(null, '', '/')
  })

  it('押して画面 (URL) が替わったら, タイマーを待たずにすぐカーソルを隠す', async () => {
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
    // URL を見るタイマーを止め, 押した直後に見る所だけで隠すかを確かめる
    const interval = window.setInterval.bind(window)
    vi.spyOn(window, 'setInterval').mockImplementation(((
      handler: TimerHandler,
      ms?: number,
      ...rest: unknown[]
    ) => (ms === 50 ? 0 : interval(handler, ms, ...rest))) as typeof window.setInterval)
    const go = boxed(document.createElement('button'), 200)
    go.addEventListener('click', () => window.history.pushState(null, '', '/pressed-page'))
    document.body.append(go)
    let afterGo = ''
    const steps = [
      recorder(['移ります。'], async (ctx) => {
        await ctx.press(go)
        afterGo = cursorElement()?.style.opacity ?? ''
      }),
    ]
    const cursorElement = () =>
      document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    await vi.waitFor(() => expect(result.current.phase).toBe('done'))
    expect(afterGo).toBe('0')
    window.history.pushState(null, '', '/')
  })

  it('押さずに画面 (URL) が替わっても, Navigation API のイベントが届いたらタイマーを待たずにすぐカーソルを隠す', async () => {
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
    const interval = window.setInterval.bind(window)
    vi.spyOn(window, 'setInterval').mockImplementation(((
      handler: TimerHandler,
      ms?: number,
      ...rest: unknown[]
    ) => (ms === 50 ? 0 : interval(handler, ms, ...rest))) as typeof window.setInterval)
    // Navigation API の代わり (jsdom には無い). URL が替わると currententrychange のイベントを送る
    const navigation = new EventTarget()
    ;(window as unknown as Record<string, unknown>).navigation = navigation
    try {
      const button = boxed(document.createElement('button'), 200)
      document.body.append(button)
      let atButton = ''
      let afterMove = ''
      const steps = [
        recorder(['指します。'], async (ctx) => {
          await ctx.point(button)
          atButton = cursorElement()?.style.opacity ?? ''
          // 段階の画面が自分で移る (保存の後に次の画面へ移るなど)
          window.history.pushState(null, '', '/moved-page')
          navigation.dispatchEvent(new Event('currententrychange'))
          afterMove = cursorElement()?.style.opacity ?? ''
        }),
      ]
      const cursorElement = () =>
        document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await vi.waitFor(() => expect(result.current.phase).toBe('done'))
      expect(atButton).toBe('1')
      expect(afterMove).toBe('0')
    } finally {
      delete (window as unknown as Record<string, unknown>).navigation
      window.history.pushState(null, '', '/')
    }
  })

  describe('カーソルは指すときだけ出す', () => {
    const cursorElement = () =>
      document.querySelector<HTMLElement>('[data-testid="tutorial-cursor"]')!

    it('指さない手順 (読むだけの章) では, カーソルを一度も出さない', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const panel = boxed(document.createElement('section'))
      document.body.append(panel)
      const steps = [
        { ...recorder(['一つ目を読みます。'], async () => {}), target: () => panel },
        { ...recorder(['二つ目を読みます。'], async () => {}), centered: true },
      ]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      // 作ったときから隠していて, その後も濃さを替えない
      expect(cursorElement().style.opacity).toBe('0')
      const seen: string[] = []
      const watcher = new MutationObserver(() => seen.push(cursorElement().style.opacity))
      watcher.observe(cursorElement(), { attributes: true, attributeFilter: ['style'] })
      await vi.waitFor(() => expect(result.current.phase).toBe('ready'))
      act(() => result.current.next())
      await vi.waitFor(() => expect(result.current.phase).toBe('done'))
      await new Promise((resolve) => setTimeout(resolve, 0))
      watcher.disconnect()
      expect(seen.filter((opacity) => opacity !== '0')).toEqual([])
      expect(cursorElement().style.opacity).toBe('0')
    })

    it('最初に指す所でフェードインして出し, 画面の中ほどから動いてこない', async () => {
      vi.useFakeTimers()
      const button = boxed(document.createElement('button'))
      document.body.append(button)
      const steps = [recorder(['押します。'], async (ctx) => ctx.press(button))]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10)
      })
      expect(cursorElement().style.opacity).toBe('1')
      expect(cursorElement().style.left).toBe('70px')
      expect(cursorElement().style.top).toBe('110px')
      // 位置は動きで替えず (left と top の transition が無い), 濃さだけをフェードで替える
      expect(cursorElement().style.transition).toBe(`opacity ${GUIDE_TIMING.fade}ms ease-in`)
      act(() => result.current.stop())
    })

    it('手順を終えて「次へ」を待つ間は隠し, 次の手順で最初に指す所でまたフェードインして出す', async () => {
      vi.useFakeTimers()
      const first = boxed(document.createElement('button'), 100)
      const second = boxed(document.createElement('button'), 300)
      document.body.append(first, second)
      const steps = [
        recorder(['一つ目を押します。'], async (ctx) => ctx.press(first)),
        recorder(['二つ目を押します。'], async (ctx) => ctx.press(second)),
      ]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await act(async () => {
        await vi.advanceTimersByTimeAsync(GUIDE_TIMING.beforePress)
      })
      expect(result.current.phase).toBe('running')
      expect(cursorElement().style.opacity).toBe('1')
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10_000)
      })
      // 「次へ」を待つ間は, 押した所に残さずにフェードアウトして隠す
      expect(result.current.phase).toBe('ready')
      expect(cursorElement().style.opacity).toBe('0')
      expect(cursorElement().style.transition).toBe('opacity 400ms ease-out')
      act(() => result.current.next())
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10)
      })
      // 次の手順で最初に指す所で, 前に押した所から動かずにフェードインして出す
      expect(cursorElement().style.opacity).toBe('1')
      expect(cursorElement().style.top).toBe('310px')
      expect(cursorElement().style.transition).toBe(`opacity ${GUIDE_TIMING.fade}ms ease-in`)
      // 最後の手順を終えた後も隠す
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10_000)
      })
      expect(result.current.phase).toBe('done')
      expect(cursorElement().style.opacity).toBe('0')
      act(() => result.current.stop())
    })

    it('動きを減らす設定では, フェードせずにすぐ出してすぐ隠す', async () => {
      vi.useFakeTimers()
      const original = window.matchMedia
      window.matchMedia = ((query: string) => ({
        matches: query.includes('reduce'),
      })) as unknown as typeof window.matchMedia
      try {
        const button = boxed(document.createElement('button'))
        document.body.append(button)
        const steps = [
          recorder(['押します。'], async (ctx) => ctx.press(button)),
          recorder(['読みます。'], async () => {}),
        ]
        const { result } = renderHook(() => useGuide(steps))
        act(() => result.current.start())
        await act(async () => {
          await vi.advanceTimersByTimeAsync(10)
        })
        expect(cursorElement().style.opacity).toBe('1')
        expect(cursorElement().style.transition).toBe('none')
        await act(async () => {
          await vi.advanceTimersByTimeAsync(10_000)
        })
        expect(result.current.phase).toBe('ready')
        expect(cursorElement().style.opacity).toBe('0')
        expect(cursorElement().style.transition).toBe('none')
        act(() => result.current.stop())
      } finally {
        window.matchMedia = original
      }
    })

    it('触って止めた間も隠し, 続きを任せると指す所でまた出す', async () => {
      vi.useFakeTimers()
      vi.spyOn(guideEvents, 'byUser').mockReturnValue(true)
      const button = boxed(document.createElement('button'))
      document.body.append(button)
      const steps = [recorder(['押します。'], async (ctx) => ctx.press(button))]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      // 当ててから押すまでの間に触る
      await act(async () => {
        await vi.advanceTimersByTimeAsync(GUIDE_TIMING.fade + 500)
      })
      expect(cursorElement().style.opacity).toBe('1')
      await act(async () => {
        document.body.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true }))
        await vi.advanceTimersByTimeAsync(10)
      })
      expect(result.current.phase).toBe('paused')
      expect(cursorElement().style.opacity).toBe('0')
      act(() => result.current.resume())
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10)
      })
      expect(result.current.phase).toBe('running')
      expect(cursorElement().style.opacity).toBe('1')
      act(() => result.current.stop())
    })
  })

  it('案内をやめると, 文を出している途中でも止める合図で手順を抜ける', async () => {
    vi.useFakeTimers()
    let reached = false
    const steps = [
      recorder(['一つ目。', '二つ目。'], async (ctx) => {
        await ctx.say(1)
        reached = true
      }),
    ]
    const { result } = renderHook(() => useGuide(steps))
    act(() => result.current.start())
    act(() => result.current.stop())
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000)
    })
    expect(reached).toBe(false)
    expect(result.current.active).toBe(false)
  })

  describe('「次へ」を待つ間に光らせる所', () => {
    /** target を持つ手順 */
    const aimed = (
      target: (doc: Document) => Element | null,
      run: (ctx: GuideContext) => Promise<void> = async () => {},
    ): GuideStep => ({ lines: ['文。'], panelStep: null, target, run })

    /** 押す所 (last) と, 次の手順で押す所 (coming) を置く */
    const place = () => {
      const last = boxed(document.createElement('button'), 100)
      const coming = boxed(document.createElement('button'), 400)
      document.body.append(last, coming)
      return { last, coming }
    }

    it('押して終えた手順の後は, 次の手順で押す所を光らせ, 「次へ」の後もそこから始める', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const { last, coming } = place()
      const steps = [
        aimed(
          () => last,
          (ctx) => ctx.press(last),
        ),
        aimed(
          () => coming,
          (ctx) => ctx.press(coming),
        ),
        aimed(() => null),
      ]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await vi.waitFor(() => expect(result.current.phase).toBe('ready'))
      expect(result.current.currentTarget()).toBe(coming)
      // 「次へ」の後は, 前の手順で押した所へ戻らずに, 次の手順の光らせる所から始める
      act(() => result.current.next())
      expect(result.current.currentTarget()).toBe(coming)
      await vi.waitFor(() => expect(result.current.phase).toBe('ready'))
      expect(result.current.index).toBe(1)
    })

    it('入れて終えた手順の後も, 次の手順で押す所を光らせる', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const { coming } = place()
      const field = boxed(document.createElement('input'), 200)
      document.body.append(field)
      const steps = [
        aimed(
          () => field,
          (ctx) => ctx.type(field, 'abc'),
        ),
        aimed(() => coming),
      ]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await vi.waitFor(() => expect(result.current.phase).toBe('ready'))
      expect(field.value).toBe('abc')
      expect(result.current.currentTarget()).toBe(coming)
    })

    it('既に同じ値が入っていて入れ直さなかった欄も, 入れて終えた手順として扱う', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const { coming } = place()
      const field = boxed(document.createElement('input'), 200)
      field.value = 'abc'
      document.body.append(field)
      const steps = [
        aimed(
          () => field,
          async (ctx) => {
            await ctx.press(coming)
            // 押した後に, 既に同じ値の欄を指す (入れ直さない)
            await ctx.type(field, 'abc')
          },
        ),
        aimed(() => coming),
      ]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await vi.waitFor(() => expect(result.current.phase).toBe('ready'))
      expect(result.current.currentTarget()).toBe(coming)
    })

    it('選択の欄で選んで終えた手順も, 入れて終えた手順として扱う', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const { coming } = place()
      const select = boxed(document.createElement('select'), 200)
      select.innerHTML = '<option value="a">a</option><option value="b">b</option>'
      document.body.append(select)
      const changed = vi.fn()
      select.addEventListener('change', changed)
      const steps = [
        aimed(
          () => select,
          (ctx) => ctx.choose(select, 'b'),
        ),
        aimed(() => coming),
      ]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await vi.waitFor(() => expect(result.current.phase).toBe('ready'))
      expect(select.value).toBe('b')
      expect(changed).toHaveBeenCalledTimes(1)
      expect(result.current.currentTarget()).toBe(coming)
    })

    it('押した後に画面が台本と合わずに止まったときは, 次の手順で押す所を光らせない', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const { last, coming } = place()
      const steps = [
        aimed(
          () => last,
          async (ctx) => {
            await ctx.press(last)
            throw new GuideMismatch('合いません。')
          },
        ),
        aimed(() => coming),
      ]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await vi.waitFor(() => expect(result.current.phase).toBe('error'))
      expect(result.current.currentTarget()).toBe(last)
    })

    it('読む所を指して終えた手順の後は, 読む所を光らせたままにする', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const { last, coming } = place()
      const card = boxed(document.createElement('section'), 250)
      document.body.append(card)
      const steps = [
        aimed(
          () => card,
          async (ctx) => {
            await ctx.press(last)
            // 押した後に読む所を指して終える (判定のカードを読む所など)
            await ctx.point(card)
          },
        ),
        aimed(() => coming),
      ]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await vi.waitFor(() => expect(result.current.phase).toBe('ready'))
      expect(result.current.currentTarget()).toBe(card)
    })

    it('次の手順で押す所が画面に無いか見えないときは, 最後に押した所を光らせたままにする', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const { last, coming } = place()
      coming.remove()
      const steps = [
        aimed(
          () => last,
          (ctx) => ctx.press(last),
        ),
        aimed(() => coming),
      ]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await vi.waitFor(() => expect(result.current.phase).toBe('ready'))
      expect(result.current.currentTarget()).toBe(last)
      // 画面に出たら, そこを光らせる
      document.body.append(coming)
      expect(result.current.currentTarget()).toBe(coming)
      // 見えなくなったら (畳んだ欄の中など), 最後に押した所に戻す
      coming.hidden = true
      expect(result.current.currentTarget()).toBe(last)
    })

    it('開いているダイアログの外にある所は, 次の手順で押す所でも光らせない', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const { coming } = place()
      const dialog = document.createElement('dialog')
      const inner = boxed(document.createElement('button'), 300)
      dialog.append(inner)
      document.body.append(dialog)
      const steps = [
        aimed(
          () => inner,
          async (ctx) => {
            dialog.setAttribute('open', '')
            await ctx.press(inner)
          },
        ),
        aimed(() => coming),
      ]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await vi.waitFor(() => expect(result.current.phase).toBe('ready'))
      expect(result.current.currentTarget()).toBe(inner)
    })

    it('次の手順に firstTarget があれば, target でなくそこを光らせる', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const { last, coming } = place()
      const later = boxed(document.createElement('button'), 600)
      document.body.append(later)
      const steps = [
        aimed(
          () => last,
          (ctx) => ctx.press(last),
        ),
        { ...aimed(() => later), firstTarget: () => coming },
      ]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await vi.waitFor(() => expect(result.current.phase).toBe('ready'))
      expect(result.current.currentTarget()).toBe(coming)
      // 「次へ」の後も, まだ何も指していない間は firstTarget を光らせる (待つ間と同じ所)
      act(() => result.current.next())
      expect(result.current.phase).toBe('running')
      expect(result.current.currentTarget()).toBe(coming)
    })

    it('使う人を待って終えた手順の後も, 「次へ」を待つ間は, 使う人を待つ間に光らせた所でなく次の手順で押す所を光らせる', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const { last, coming } = place()
      let decided = false
      const steps = [
        aimed(
          () => last,
          async (ctx) => {
            // 押す所の近くに文を出してから, 押すかを使う人に任せる (上書きの確認など)
            await ctx.say(0, last)
            setTimeout(() => {
              decided = true
            }, 50)
            await ctx.waitUser(
              () => last,
              '使う人が押します。',
              () => decided,
            )
          },
        ),
        aimed(() => coming),
      ]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await vi.waitFor(() => expect(result.current.phase).toBe('ready'))
      expect(result.current.currentTarget()).toBe(coming)
    })

    it('待つ文を出す前に使う人が済ませても, 「次へ」を待つ間は次の手順で押す所を光らせる', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const { last, coming } = place()
      // 待ち始めたときはまだ済んでおらず, 今の文を出し終えたときには済んでいる
      let checks = 0
      const steps = [
        aimed(
          () => last,
          async (ctx) => {
            await ctx.say(0, last)
            await ctx.waitUser(
              () => last,
              '使う人が押します。',
              () => {
                checks += 1
                return checks > 1
              },
            )
          },
        ),
        aimed(() => coming),
      ]
      const asked: (string | null)[] = []
      const { result } = renderHook(() => {
        const guide = useGuide(steps)
        asked.push(guide.asking)
        return guide
      })
      act(() => result.current.start())
      await vi.waitFor(() => expect(result.current.phase).toBe('ready'))
      // 待つ文は出さずに終え, 使う人を待って終えた手順と同じく, 次の手順で押す所を光らせる
      expect(checks).toBe(2)
      expect(asked).not.toContain('使う人が押します。')
      expect(result.current.currentTarget()).toBe(coming)
    })

    it('何も指さないまま止まったときは, 手順の最初に押す所でなく手順の光らせる所に吹き出しを置く', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const { last, coming } = place()
      const steps = [
        {
          // 区切りをつないだ手順のように, 最初に押す所 (前の区切りの物) と光らせる所 (止まった区切りの物) が違う
          ...aimed(
            () => coming,
            async () => {
              throw new GuideMismatch('合いません。')
            },
          ),
          firstTarget: () => last,
        },
      ]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await vi.waitFor(() => expect(result.current.phase).toBe('error'))
      expect(result.current.currentTarget()).toBe(coming)
      // もう一度試して, 何も指さないうちにまた止まっても同じ
      act(() => result.current.resume())
      await vi.waitFor(() => expect(result.current.phase).toBe('error'))
      expect(result.current.attempt).toBe(2)
      expect(result.current.currentTarget()).toBe(coming)
    })

    it('最後の手順を終えたときは, 最後に押した所を光らせたままにする', async () => {
      ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
      const { last } = place()
      const steps = [
        aimed(
          () => null,
          (ctx) => ctx.press(last),
        ),
      ]
      const { result } = renderHook(() => useGuide(steps))
      act(() => result.current.start())
      await vi.waitFor(() => expect(result.current.phase).toBe('done'))
      expect(result.current.currentTarget()).toBe(last)
    })
  })
})
