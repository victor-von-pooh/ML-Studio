import {
  isAfterStale,
  isWaiting,
  nextRequiredStage,
  nextStepOf,
  toProgress,
  type ProgressMap,
  type ProgressState,
  type StageProgress,
} from './progress'

/** 次にする段階 (次にすることが未着手, 古い, 前提が不足から選んだ段階. 無ければ null) */
const nextStageOf = (progress: ProgressMap) => {
  const step = nextStepOf(progress)
  return step?.marked ? step.stage : null
}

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
    expect(nextRequiredStage(map(['done', 'none', 'none', 'none', 'none']), 'problem')).toBe('data')
  })

  it('不要 (skip) 段階を飛ばす', () => {
    expect(nextRequiredStage(map(['done', 'done', 'skip', 'none', 'none']), 'data')).toBe('train')
    expect(nextRequiredStage(map(['done', 'done', 'skip', 'skip', 'none']), 'data')).toBe('infer')
  })

  it('読めない段階は要るものとして扱う', () => {
    expect(nextRequiredStage(map(['done', null, 'skip', 'none', 'none']), 'problem')).toBe('data')
    expect(nextRequiredStage(map([null, null, null, null, null]), 'data')).toBe('model')
  })

  it('済みの段階を飛ばして次を選ぶ', () => {
    // 書き出し直した後でモデルの定義がそのまま使えるときは学習・評価へ
    expect(nextRequiredStage(map(['done', 'done', 'done', 'stale', 'stale']), 'data')).toBe('train')
    expect(nextRequiredStage(map(['done', 'done', 'done', 'running', 'none']), 'data')).toBe(
      'train',
    )
    expect(nextRequiredStage(map(['done', 'done', 'skip', 'done', 'stale']), 'data')).toBe('infer')
  })

  it('前提が不足の段階の戻る段階が今より後ろなら, バーと同じく戻る段階を選ぶ', () => {
    const progress = map(['done', 'done', 'done', 'blocked', 'none'])
    progress.train = { ...progress.train!, back: 'model' }
    expect(nextRequiredStage(progress, 'data')).toBe('model')
    expect(nextStepOf(progress)?.stage).toBe('model')
  })

  it('前提が不足の段階の戻る段階が今の段階か前なら, 前提が不足の段階のまま', () => {
    const own = map(['done', 'done', 'done', 'blocked', 'none'])
    own.train = { ...own.train!, back: 'data' }
    expect(nextRequiredStage(own, 'data')).toBe('train')
    const before = map(['done', 'done', 'done', 'blocked', 'none'])
    before.train = { ...before.train!, back: 'problem' }
    expect(nextRequiredStage(before, 'data')).toBe('train')
    // 戻る段階が無い前提が不足もその段階のまま
    expect(nextRequiredStage(map(['done', 'done', 'done', 'blocked', 'none']), 'data')).toBe(
      'train',
    )
  })

  it('読めない段階は済みでない段階として選ぶ (バーは案内を出さないが揃えない)', () => {
    expect(nextRequiredStage(map(['done', 'done', null, 'stale', 'none']), 'data')).toBe('model')
    expect(nextStepOf(map(['done', 'done', null, 'stale', 'none']))).toBeNull()
  })

  it('後ろの要る段階が全て済みなら不要でない最初の段階', () => {
    expect(nextRequiredStage(map(['done', 'done', 'done', 'done', 'done']), 'data')).toBe('model')
    expect(nextRequiredStage(map(['done', 'done', 'skip', 'done', 'done']), 'data')).toBe('train')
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

describe('isWaiting', () => {
  /** 前提が不足の段階に戻る段階を付ける */
  const withBack = (
    progress: ProgressMap,
    backs: Partial<Record<keyof ProgressMap, keyof ProgressMap>>,
  ): ProgressMap => {
    const result = { ...progress }
    for (const [key, back] of Object.entries(backs) as [keyof ProgressMap, keyof ProgressMap][])
      result[key] = { ...result[key]!, back }
    return result
  }

  it('始めた直後の後ろの段階は, 戻る段階が済んでいないので待つ扱い', () => {
    const progress = withBack(map(['none', 'blocked', 'blocked', 'blocked', 'blocked']), {
      data: 'problem',
      model: 'problem',
      train: 'problem',
      infer: 'train',
    })
    expect(
      ['data', 'model', 'train', 'infer'].map((key) => isWaiting(progress, key as never)),
    ).toEqual([true, true, true, true])
  })

  it('戻る段階が実行中か前提が不足なら待つ扱い', () => {
    const progress = withBack(map(['done', 'done', 'done', 'running', 'blocked']), {
      infer: 'train',
    })
    expect(isWaiting(progress, 'infer')).toBe(true)
  })

  it('戻る段階が済みか古いのに前提が不足なら, 利用者が直す不足として待つ扱いにしない', () => {
    const done = withBack(map(['done', 'blocked', 'none', 'none', 'none']), { data: 'problem' })
    expect(isWaiting(done, 'data')).toBe(false)
    const stale = withBack(map(['stale', 'done', 'blocked', 'none', 'none']), { model: 'problem' })
    expect(isWaiting(stale, 'model')).toBe(false)
  })

  it('戻る段階が無いか読めないときと, 前提が不足でない段階は待つ扱いにしない', () => {
    expect(isWaiting(map(['none', 'blocked', 'none', 'none', 'none']), 'data')).toBe(false)
    const unread = withBack(map([null, 'blocked', 'none', 'none', 'none']), { data: 'problem' })
    expect(isWaiting(unread, 'data')).toBe(false)
    expect(isWaiting(map(['none', 'none', 'none', 'none', 'none']), 'data')).toBe(false)
  })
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
    expect(nextStepOf(progress)).toEqual({ stage: 'data', ...choose, marked: true, opens: false })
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
      opens: true,
    })
  })

  it('短い文も無ければ状態から理由の文を作る', () => {
    expect(nextStepOf(map(['done', 'none', 'blocked', 'blocked', 'blocked']))?.detail).toBe(
      'データの分析の段階はまだ始めていません。',
    )
    expect(nextStepOf(map(['done', 'stale', 'done', 'done', 'done']))?.detail).toBe(
      'データの分析の段階の成果物が前の段階より古くなっています。',
    )
  })

  it('途中の段階も次の段階に採り, その段階の next を出す', () => {
    const answer = {
      label: '問いに答える',
      detail: '答えていない問いがあります',
      path: '/p?section=2',
    }
    const progress = map(['partial', 'none', 'blocked', 'blocked', 'blocked'])
    progress.problem = item('partial', { next: answer })
    expect(nextStepOf(progress)).toEqual({
      stage: 'problem',
      ...answer,
      marked: true,
      opens: false,
    })
    expect(nextStageOf(progress)).toBe('problem')
    expect(nextStepOf(map(['partial', 'none', 'blocked', 'blocked', 'blocked']))?.detail).toBe(
      '問題の設定の段階に、まだ答えることが残っています。',
    )
    // 途中は済みでないので, 問題の設定の段階から見た次に進む段階は今までどおり
    expect(nextRequiredStage(progress, 'problem')).toBe('data')
  })

  it('古い段階も次の段階に採る', () => {
    const progress = map(['done', 'done', 'done', 'stale', 'done'])
    expect(nextStepOf(progress)).toMatchObject({ stage: 'train', label: '学習・評価を開く' })
    expect(nextStageOf(progress)).toBe('train')
  })

  it('前提が不足の段階が短い文を持たなければ, 戻る段階を採り, その段階の next を出す', () => {
    const progress = map(['done', 'done', 'blocked', 'blocked', 'blocked'])
    progress.model = item('blocked', { back: 'data', summary: '' })
    progress.data = item('done', { next: { label: '書き出す', detail: '', path: null } })
    // detail が空なら, 前提が不足の段階の状態から作る文に戻す
    expect(nextStepOf(progress)).toEqual({
      stage: 'data',
      label: '書き出す',
      detail: 'モデルの作成・選定の段階の前提が足りません。',
      path: null,
      marked: true,
      opens: false,
    })
  })

  it('前提が不足の段階が短い文を持てば, 戻る段階の next を使わず, その文と戻る段階を開くボタンを出す', () => {
    const progress = map(['done', 'done', 'blocked', 'blocked', 'blocked'])
    progress.model = item('blocked', { back: 'data', summary: 'データセットがありません' })
    progress.data = item('done', { next: { label: '書き出す', detail: '別の事柄', path: '/x' } })
    expect(nextStepOf(progress)).toEqual({
      stage: 'data',
      label: 'データの分析を開く',
      detail: 'データセットがありません',
      path: null,
      marked: true,
      opens: true,
    })
  })

  it('前提が不足の段階の短い文が空白だけなら, 状態から作る文を出す', () => {
    const progress = map(['done', 'done', 'blocked', 'blocked', 'blocked'])
    progress.model = item('blocked', { back: 'data', summary: '  ' })
    expect(nextStepOf(progress)).toMatchObject({
      stage: 'data',
      label: 'データの分析を開く',
      detail: 'モデルの作成・選定の段階の前提が足りません。',
    })
  })

  it('1 段目だけ学習して判定が赤でも, 推論の理由の文と学習・評価を開くボタンを出す', () => {
    // 学習・評価の段階の next は赤の直し方で, 推論の段階の理由とは別の事柄
    const progress = map(['done', 'done', 'done', 'done', 'blocked'])
    progress.train = item('done', {
      next: {
        label: '直し方を見る',
        detail: '最新の学習が比べる相手を明らかに下回りました。',
        path: '/projects/1/runs/a',
      },
    })
    progress.infer = item('blocked', {
      back: 'train',
      summary: '2 段目「傘」の学習がまだ済んでいません。',
    })
    const step = nextStepOf(progress)
    expect(step).toMatchObject({
      stage: 'train',
      label: '学習・評価を開く',
      detail: '2 段目「傘」の学習がまだ済んでいません。',
      path: null,
    })
    expect(step?.stage).not.toBe('infer')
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
      detail: 'データの分析の段階の前提が足りません。',
    })
  })

  it('実行中の段階が先にあれば, 動いていると出して段階を開き, 目立たせない', () => {
    const progress = map(['done', 'done', 'done', 'running', 'none'])
    progress.train = item('running', { summary: '残りは 5 分です' })
    expect(nextStepOf(progress)).toEqual({
      stage: 'train',
      label: '学習・評価を開く',
      detail: '学習・評価が動いています。残りは 5 分です',
      path: null,
      marked: false,
      opens: true,
      running: true,
    })
    expect(nextStageOf(progress)).toBeNull()
  })

  it('不要の段階は飛ばす', () => {
    expect(nextStepOf(map(['done', 'skip', 'skip', 'skip', 'none']))?.stage).toBe('infer')
  })

  it('全て済みか不要なら, 後ろから見て next がある最初の段階を出し, 目立たせない', () => {
    const progress = map(['done', 'done', 'done', 'done', 'done'])
    progress.train = item('done', { next: { label: '比べる', detail: '', path: null } })
    progress.infer = item('done', {
      next: { label: '推論する', detail: '推論パッケージはまだ使っていません', path: '/bundles/a' },
    })
    expect(nextStepOf(progress)).toEqual({
      stage: 'infer',
      label: '推論する',
      detail: '推論パッケージはまだ使っていません',
      path: '/bundles/a',
      marked: false,
      opens: false,
    })
    expect(nextStageOf(progress)).toBeNull()
  })

  it('全て済みでどれも next を持たなければ, 全ての段階が済んだと出してボタンの行き先が無い', () => {
    expect(nextStepOf(map(['done', 'skip', 'done', 'done', 'done']))).toEqual({
      stage: null,
      label: '',
      detail: '全ての段階が済みました。',
      path: null,
      marked: false,
      opens: true,
    })
  })

  it('後ろの段階が全て不要なら, 全て済んだと出さずに問題の設定の段階の短い文を出す', () => {
    const progress = map(['done', 'skip', 'skip', 'skip', 'skip'])
    progress.problem = item('done', {
      summary: '機械学習を使わないと決めました (データでは確かめていません)。',
    })
    expect(nextStepOf(progress)).toEqual({
      stage: null,
      label: '',
      detail: '機械学習を使わないと決めました (データでは確かめていません)。',
      path: null,
      marked: false,
      opens: true,
    })
    // 短い文が空なら既定の文. 済んだ段階が 1 つでもあれば既定の文
    expect(nextStepOf(map(['done', 'skip', 'skip', 'skip', 'skip']))?.detail).toBe(
      '全ての段階が済みました。',
    )
    const some = map(['done', 'skip', 'skip', 'skip', 'done'])
    some.problem = item('done', { summary: '書き出しました。' })
    expect(nextStepOf(some)?.detail).toBe('全ての段階が済みました。')
  })

  it('選んだ段階より前に読めない段階があれば決めず, 後ろの読めない段階は見ない', () => {
    expect(nextStepOf(map([null, 'none', 'blocked', 'blocked', 'blocked']))).toBeNull()
    expect(nextStepOf(map(['done', null, 'done', 'done', 'done']))).toBeNull()
    expect(nextStepOf(map([null, null, null, null, null]))).toBeNull()
    expect(nextStepOf(map(['done', 'none', null, null, null]))?.stage).toBe('data')
  })

  it('前提が不足で戻る段階を読めなければ決めない', () => {
    const progress = map(['done', 'done', 'none', 'blocked', 'blocked'])
    progress.data = null
    progress.model = item('blocked', { back: 'data' })
    // 戻る段階が選んだ段階より前で読めないので決めない
    expect(nextStepOf(progress)).toBeNull()
    const later = map(['done', 'done', 'done', 'blocked', null])
    later.train = item('blocked', { back: 'infer' })
    expect(nextStepOf(later)).toBeNull()
  })

  it('next の detail が空なら段階の短い文か ML-Studio の文に戻す', () => {
    const progress = map(['done', 'none', 'blocked', 'blocked', 'blocked'])
    progress.data = item('none', { next: { label: '選ぶ', detail: '  ', path: null } })
    expect(nextStepOf(progress)?.detail).toBe('データの分析の段階はまだ始めていません。')
    progress.data = item('none', {
      summary: 'データがありません',
      next: { label: '選ぶ', detail: '', path: null },
    })
    expect(nextStepOf(progress)?.detail).toBe('データがありません')
  })
})

describe('toProgress', () => {
  const read = (next: unknown) => toProgress({ state: 'none', summary: '', back: null, next })

  it('形の崩れた next は無いものとして扱う', () => {
    for (const next of [
      null,
      [],
      ['データを選ぶ'],
      'データを選ぶ',
      { label: '   ' },
      { detail: 'x' },
    ])
      expect(read(next)?.next).toBeNull()
  })

  it('文字でない detail は空にし, 段階の外を指しうる path は null にする', () => {
    expect(read({ label: '選ぶ', detail: 3, path: '/a' })?.next).toEqual({
      label: '選ぶ',
      detail: '',
      path: '/a',
    })
    for (const path of [5, '//evil.com', '/a\\b', '\\\\evil', 'a/b', ''])
      expect(read({ label: '選ぶ', detail: '', path })?.next?.path).toBeNull()
  })

  it('段の名前 part は文字のときだけ読む', () => {
    expect(read({ label: '答える', detail: '', path: null, part: '1 段目' })?.next?.part).toBe(
      '1 段目',
    )
    for (const part of [3, '', null])
      expect(read({ label: '答える', detail: '', path: null, part })?.next).not.toHaveProperty(
        'part',
      )
  })

  it('知らない back は null にする', () => {
    expect(toProgress({ state: 'blocked', summary: '', back: 'other' })?.back).toBeNull()
    expect(toProgress({ state: 'blocked', summary: '', back: 'data' })?.back).toBe('data')
  })
})

describe('isAfterStale', () => {
  /** 5 つの段階のうち, 古い段階より後ろの済みの段階とみなす段階の鍵 */
  const dimmed = (progress: ProgressMap) =>
    (['problem', 'data', 'model', 'train', 'infer'] as const).filter((key) =>
      isAfterStale(progress, key),
    )

  it('古い段階が無ければ, どの段階も薄くしない', () => {
    expect(dimmed(map(['done', 'done', 'done', 'done', 'done']))).toEqual([])
    expect(dimmed(map(['done', 'none', 'blocked', 'skip', 'none']))).toEqual([])
  })

  it('古い段階が 1 つあれば, それより後ろの済みの段階だけを薄くする', () => {
    expect(dimmed(map(['done', 'stale', 'done', 'done', 'done']))).toEqual([
      'model',
      'train',
      'infer',
    ])
    // 前の済みの段階, 古い段階そのもの, 後ろの済みでない段階は薄くしない
    expect(dimmed(map(['done', 'stale', 'done', 'none', 'skip']))).toEqual(['model'])
  })

  it('古い段階が 2 つあれば, 最初の古い段階より後ろの済みの段階を薄くする', () => {
    expect(dimmed(map(['stale', 'done', 'done', 'stale', 'done']))).toEqual([
      'data',
      'model',
      'infer',
    ])
  })

  it('古い段階が最後なら, どの段階も薄くしない', () => {
    expect(dimmed(map(['done', 'done', 'done', 'done', 'stale']))).toEqual([])
  })

  it('前に読めない段階があっても, 古い段階より後ろの済みの段階は薄くする', () => {
    expect(dimmed(map(['stale', null, 'done', 'none', 'none']))).toEqual(['model'])
  })
})
