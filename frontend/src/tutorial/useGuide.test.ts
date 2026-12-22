import { INSTANT_GUIDE } from './driver'
import {
  CHAR_DELAY,
  GUIDE_OFF,
  POINT_DELAY,
  guideDelays,
  guideReducer,
  type GuideState,
} from './useGuide'

describe('画面の案内の進め方', () => {
  const started = guideReducer(GUIDE_OFF, { type: 'start' })

  it('始めると最初の手順で「次へ」を待ち, 「次へ」で手順をして, 終えたら次の手順を待つ', () => {
    expect(started).toMatchObject({ active: true, index: 0, phase: 'ready' })
    const running = guideReducer(started, { type: 'next' })
    expect(running).toMatchObject({ index: 0, phase: 'running', attempt: 1 })
    // 手順をしている間の「次へ」は受けない
    expect(guideReducer(running, { type: 'next' })).toBe(running)
    expect(guideReducer(running, { type: 'finished', total: 3 })).toMatchObject({
      index: 1,
      phase: 'ready',
    })
  })

  it('最後の手順を終えたら done にし, 位置は最後の手順に留める', () => {
    const last: GuideState = { ...started, index: 2, phase: 'running' }
    expect(guideReducer(last, { type: 'finished', total: 3 })).toMatchObject({
      index: 2,
      phase: 'done',
    })
  })

  it('手順の途中で触られたら止め, 続きを任されたら同じ手順をやり直す', () => {
    const running = guideReducer(started, { type: 'next' })
    const paused = guideReducer(running, { type: 'touched' })
    expect(paused).toMatchObject({ index: 0, phase: 'paused' })
    // 止めた後に届いた手順の終わりは受けない
    expect(guideReducer(paused, { type: 'finished', total: 3 })).toBe(paused)
    const resumed = guideReducer(paused, { type: 'resume' })
    expect(resumed).toMatchObject({ index: 0, phase: 'running', attempt: 2 })
  })

  it('画面が台本と合わなければ理由を持って止め, もう一度試せる', () => {
    const running = guideReducer(started, { type: 'next' })
    const failed = guideReducer(running, {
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
    expect(guideReducer(GUIDE_OFF, { type: 'next' })).toBe(GUIDE_OFF)
    expect(guideReducer(GUIDE_OFF, { type: 'touched' })).toBe(GUIDE_OFF)
  })

  it('手順の途中で使う人を待つ間は, 触られても止めず, 待ち終えたら文を戻す', () => {
    const running = guideReducer(started, { type: 'next' })
    const asking = guideReducer(running, { type: 'ask', text: 'ファイルを選んでください。' })
    expect(asking).toMatchObject({ phase: 'running', asking: 'ファイルを選んでください。' })
    expect(guideReducer(asking, { type: 'touched' })).toBe(asking)
    const asked = guideReducer(asking, { type: 'asked' })
    expect(asked).toMatchObject({ phase: 'running', asking: null })
    // 待っている間に手順を終えたら, 次の手順は待たない形で始める
    expect(guideReducer(asking, { type: 'finished', total: 3 })).toMatchObject({
      index: 1,
      phase: 'ready',
      asking: null,
    })
    // 手順をしていないときの待ちは受けない
    expect(guideReducer(started, { type: 'ask', text: '文' })).toBe(started)
  })
})

describe('画面の案内の待ち', () => {
  afterEach(() => {
    delete (window as unknown as Record<string, unknown>)[INSTANT_GUIDE]
  })

  it('既定は 1 字 45ms と光らせてから 0.45 秒で, e2e が目印を置いたときだけ 0 にする', () => {
    expect(guideDelays()).toEqual({ char: CHAR_DELAY, point: POINT_DELAY })
    expect(CHAR_DELAY).toBe(45)
    expect(POINT_DELAY).toBe(450)
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
    expect(guideDelays()).toEqual({ char: 0, point: 0 })
    // true 以外の値では縮めない
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = 'yes'
    expect(guideDelays()).toEqual({ char: CHAR_DELAY, point: POINT_DELAY })
  })
})
