import { act, renderHook } from '@testing-library/react'

import { INSTANT_GUIDE } from './driver'
import type { GuideContext, GuideStep } from './script'
import {
  GUIDE_OFF,
  GUIDE_TIMING,
  cursorTime,
  guideReducer,
  guideTiming,
  lineTime,
  useGuide,
  type GuideState,
} from './useGuide'

describe('画面の案内の進め方', () => {
  const started = guideReducer(GUIDE_OFF, { type: 'start' })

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

  it('手順の途中で使う人を待つ間は, 触られても止めず, 待ち終えたら文を戻す', () => {
    const asking = guideReducer(started, { type: 'ask', text: 'ファイルを選んでください。' })
    expect(asking).toMatchObject({ phase: 'running', asking: 'ファイルを選んでください。' })
    expect(guideReducer(asking, { type: 'touched' })).toBe(asking)
    const asked = guideReducer(asking, { type: 'asked' })
    expect(asked).toMatchObject({ phase: 'running', asking: null })
    // 待っている間に手順を終えたら, 待ちを外して「次へ」を待つ
    expect(guideReducer(asking, { type: 'finished', total: 3 })).toMatchObject({
      index: 0,
      phase: 'ready',
      asking: null,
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

  it('既定は見本の動画の速さで, e2e が目印を置いたときだけ全て 0 にする', () => {
    expect(GUIDE_TIMING).toMatchObject({ char: 90, beforePress: 400, afterPress: 900 })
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
      expect(reduced).toMatchObject({ fade: 0, cursorMax: 0, scroll: 0, motion: false })
      expect(reduced).toMatchObject({ beforePress: 400, afterPress: 900, lineMin: 2000, char: 90 })
      expect(cursorTime(500, reduced)).toBe(0)
    } finally {
      window.matchMedia = original
    }
  })

  it('文を出しておく時間は字数で決め, 短い文でも 2 秒は出す', () => {
    const timing = guideTiming()
    expect(lineTime('短い文。', timing)).toBe(2000)
    expect(lineTime('あ'.repeat(30), timing)).toBe(3600)
  })

  it('カーソルが動く時間は距離に合わせ, 下限と上限の間に収める', () => {
    const timing = guideTiming()
    expect(cursorTime(0, timing)).toBe(0)
    expect(cursorTime(10, timing)).toBe(GUIDE_TIMING.cursorMin)
    expect(cursorTime(1000, timing)).toBe(900)
    expect(cursorTime(5000, timing)).toBe(GUIDE_TIMING.cursorMax)
  })
})

describe('画面の案内の手順の流れ', () => {
  afterEach(() => {
    delete (window as unknown as Record<string, unknown>)[INSTANT_GUIDE]
    document.body.innerHTML = ''
    vi.useRealTimers()
  })

  /** 文を出した順を集める手順 */
  const recorder = (lines: string[], run: (ctx: GuideContext) => Promise<void>): GuideStep => ({
    lines,
    panelStep: null,
    target: () => null,
    run,
  })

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
})
