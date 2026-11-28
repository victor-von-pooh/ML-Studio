import { nextRequiredStage, type ProgressMap, type ProgressState } from './progress'

/** 段階ごとの状態から進みを作る (null は読めない段階) */
const map = (states: (ProgressState | null)[]): ProgressMap => {
  const [problem, data, model, train, infer] = states.map((state) =>
    state === null ? null : { state, summary: '' },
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

  it('要らない (skip) 段階を飛ばす', () => {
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
