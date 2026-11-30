import {
  nextRequiredStage,
  nextStageOf,
  nextStepOf,
  type ProgressMap,
  type ProgressState,
  type StageProgress,
} from './progress'

/** 段階ごとの状態から進みを作る (null は読めない段階) */
const map = (states: (ProgressState | null)[]): ProgressMap => {
  const [problem, data, model, train, infer] = states.map((state) =>
    state === null ? null : { state, summary: '', back: null, next: null },
  )
  return {
    problem: problem ?? null,
    data: data ?? null,
    model: model ?? null,
    train: train ?? null,
    infer: infer ?? null,
  }
}

describe('nextRequiredStage', () => {
  it('今の段階より後の最初の段階を選ぶ', () => {
    expect(nextRequiredStage(map(['done', 'done', 'none', 'none', 'none']), 'problem')).toBe('data')
  })

  it('不要 (skip) 段階を飛ばす', () => {
    expect(nextRequiredStage(map(['done', 'done', 'skip', 'none', 'none']), 'data')).toBe('train')
    expect(nextRequiredStage(map(['done', 'done', 'skip', 'skip', 'none']), 'data')).toBe('infer')
  })

  it('読めない段階は要るものとして扱う', () => {
    expect(nextRequiredStage(map(['done', null, 'skip', 'none', 'none']), 'problem')).toBe('data')
    expect(nextRequiredStage(map([null, null, null, null, null]), 'data')).toBe('model')
  })

  it('後ろに要る段階が無いときと最後の段階は null', () => {
    expect(nextRequiredStage(map(['done', 'done', 'done', 'skip', 'skip']), 'model')).toBeNull()
    expect(nextRequiredStage(map(['done', 'done', 'done', 'done', 'none']), 'infer')).toBeNull()
  })
})

/** 段階の進みを 1 つ作る */
const item = (state: ProgressState, extra: Partial<StageProgress> = {}): StageProgress => ({
  state,
  summary: '',
  back: null,
  next: null,
  ...extra,
})

describe('nextStepOf', () => {
  const choose = {
    label: 'データを選ぶ',
    detail: '足りないのはデータだけです',
    path: '/x?section=5',
  }

  it('最初の未着手の段階の next を出し, 段階の並びで目立たせる', () => {
    const progress = map(['done', 'none', 'none', 'blocked', 'blocked'])
    progress.data = item('none', { next: choose })
    expect(nextStepOf(progress)).toEqual({ stage: 'data', ...choose, marked: true })
    expect(nextStageOf(progress)).toBe('data')
  })

  it('next が無ければ「<段階の名前>を開く」と状態の短い文を出す', () => {
    const progress = map(['done', 'done', 'none', 'blocked', 'blocked'])
    progress.model = item('none', { summary: 'モデルの定義がまだありません' })
    expect(nextStepOf(progress)).toEqual({
      stage: 'model',
      label: 'モデルの作成・選定を開く',
      detail: 'モデルの定義がまだありません',
      path: null,
      marked: true,
    })
  })

  it('短い文も無ければ状態から理由の文を作る', () => {
    expect(nextStepOf(map(['done', 'none', 'blocked', 'blocked', 'blocked']))?.detail).toBe(
      'データの分析の段階はまだ始めていません',
    )
    expect(nextStepOf(map(['done', 'stale', 'done', 'done', 'done']))?.detail).toBe(
      'データの分析の段階の物が前の段階より古くなっています',
    )
  })

  it('古い段階も次の段階に採る', () => {
    const progress = map(['done', 'done', 'done', 'stale', 'done'])
    expect(nextStepOf(progress)).toMatchObject({ stage: 'train', label: '学習・評価を開く' })
    expect(nextStageOf(progress)).toBe('train')
  })

  it('前提が不足で戻る段階があれば戻る段階を採り, その段階の next を出す', () => {
    const progress = map(['done', 'done', 'blocked', 'blocked', 'blocked'])
    progress.model = item('blocked', { back: 'data', summary: 'データセットがありません' })
    progress.data = item('done', { next: { label: '書き出す', detail: '', path: null } })
    expect(nextStepOf(progress)).toEqual({
      stage: 'data',
      label: '書き出す',
      detail: '',
      path: null,
      marked: true,
    })
  })

  it('戻る段階が next を持たなければ戻る段階を開き, 理由は前提が不足の段階の文', () => {
    const progress = map(['done', 'done', 'blocked', 'blocked', 'blocked'])
    progress.model = item('blocked', { back: 'data', summary: 'データセットがありません' })
    expect(nextStepOf(progress)).toMatchObject({
      stage: 'data',
      label: 'データの分析を開く',
      detail: 'データセットがありません',
    })
    expect(nextStageOf(progress)).toBe('data')
  })

  it('前提が不足で戻る段階が無ければ, その段階を開く', () => {
    expect(nextStepOf(map(['done', 'blocked', 'none', 'none', 'none']))).toMatchObject({
      stage: 'data',
      label: 'データの分析を開く',
      detail: 'データの分析の段階の前提が足りません',
    })
  })

  it('実行中の段階が先にあれば, 動いていると出して段階を開き, 目立たせない', () => {
    const progress = map(['done', 'done', 'done', 'running', 'none'])
    progress.train = item('running', { summary: '残りは 5 分です' })
    expect(nextStepOf(progress)).toEqual({
      stage: 'train',
      label: '学習・評価を開く',
      detail: '学習・評価が動いています. 残りは 5 分です',
      path: null,
      marked: false,
    })
    expect(nextStageOf(progress)).toBeNull()
  })

  it('不要の段階は飛ばす', () => {
    expect(nextStepOf(map(['done', 'skip', 'skip', 'skip', 'none']))?.stage).toBe('infer')
  })

  it('全て済みか不要なら, 後ろから見て next を持つ最初の段階を出し, 目立たせない', () => {
    const progress = map(['done', 'done', 'done', 'done', 'done'])
    progress.train = item('done', { next: { label: '比べる', detail: '', path: null } })
    progress.infer = item('done', {
      next: { label: '推論する', detail: '一式はまだ使っていません', path: '/bundles/a' },
    })
    expect(nextStepOf(progress)).toEqual({
      stage: 'infer',
      label: '推論する',
      detail: '一式はまだ使っていません',
      path: '/bundles/a',
      marked: false,
    })
    expect(nextStageOf(progress)).toBeNull()
  })

  it('全て済みでどれも next を持たなければ, 全ての段階が済んだと出してボタンの行き先を持たない', () => {
    expect(nextStepOf(map(['done', 'skip', 'done', 'done', 'done']))).toEqual({
      stage: null,
      label: '',
      detail: '全ての段階が済みました',
      path: null,
      marked: false,
    })
  })

  it('読めない段階は飛ばし, 読めない段階があって他に出す物が無ければ決めない', () => {
    expect(nextStepOf(map([null, 'none', 'blocked', 'blocked', 'blocked']))?.stage).toBe('data')
    expect(nextStepOf(map(['done', null, 'done', 'done', 'done']))).toBeNull()
    expect(nextStepOf(map([null, null, null, null, null]))).toBeNull()
  })
})
