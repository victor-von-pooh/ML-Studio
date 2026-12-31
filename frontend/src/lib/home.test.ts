import { homeGroupsOf, homeStepOf, staleCount, toHomeItems } from './home'
import { toOverview, type Overview } from './overview'

/** 段階の進みの応答の 1 つ */
const mark = (state: string, summary = '', next: unknown = null) => ({
  state,
  summary,
  back: null,
  next,
})

const DONE = mark('done', '済みました。')

/** 応答の 1 件を読む */
function view(body: Record<string, unknown>): Overview {
  const read = toOverview({ id: '111111111111', name: '傘', updated_at: null, ...body })
  if (read === null) throw new Error('読めない応答')
  return read
}

/** 段が 1 つの問題 */
const single = (progress: Record<string, unknown>) =>
  view({
    parts: [],
    part_progress: [],
    progress: { problem: DONE, data: DONE, model: DONE, train: DONE, infer: DONE, ...progress },
  })

describe('ホームの 1 行の次にすること', () => {
  it('段階の next は「<段階>の段階で、<label>」にし, 段に分けた問題では段の名前を返す', () => {
    const next = { label: 'データセットを書き出す', detail: '', path: '/datasets' }
    const parted = view({
      parts: ['天気', '傘が要るか'],
      progress: { problem: DONE, data: DONE, model: DONE, train: DONE, infer: mark('blocked') },
      part_progress: [
        { part: '天気', progress: { problem: DONE, data: DONE, model: DONE, train: DONE } },
        {
          part: '傘が要るか',
          progress: {
            problem: DONE,
            data: mark('none', '', next),
            model: mark('none'),
            train: mark('none'),
          },
        },
      ],
    })
    expect(homeStepOf(parted)).toEqual({
      part: '傘が要るか',
      text: 'データの分析の段階で、データセットを書き出す',
    })
    // 段が 1 つの問題は段の名前を出さない
    expect(homeStepOf(single({ data: mark('none', '', next) }))).toEqual({
      part: null,
      text: 'データの分析の段階で、データセットを書き出す',
    })
  })

  it('動いている段階, 開くだけの既定, 全て済み, 読めない段階', () => {
    expect(homeStepOf(single({ train: mark('running', '1 件の学習') })).text).toBe(
      '学習・評価が動いています。',
    )
    expect(homeStepOf(single({ model: mark('stale', '古い') })).text).toBe(
      'モデルの作成・選定を開く',
    )
    expect(homeStepOf(single({})).text).toBe('全ての段階が済みました。')
    const skip = mark('skip')
    expect(
      homeStepOf(
        single({
          problem: mark('done', '機械学習を使わないと決めました (データでは確かめていません)。'),
          data: skip,
          model: skip,
          train: skip,
          infer: skip,
        }),
      ).text,
    ).toBe('機械学習を使わないと決めました (データでは確かめていません)。')
    expect(homeStepOf(single({ problem: null, data: mark('none') })).text).toBe(
      '読めない段階があるので、次にすることを選べませんでした。再読み込みしてください。',
    )
  })
})

describe('古い段階の数', () => {
  it('段と段階の組のうち stale の数を数え, 推論は問題に 1 つ', () => {
    const stale = mark('stale')
    const parted = view({
      parts: ['天気', '傘が要るか'],
      progress: { problem: stale, data: DONE, model: DONE, train: DONE, infer: stale },
      part_progress: [
        { part: '天気', progress: { problem: DONE, data: stale, model: stale, train: DONE } },
        { part: '傘が要るか', progress: { problem: DONE, data: stale, model: DONE, train: DONE } },
      ],
    })
    expect(staleCount(parted)).toBe(4)
    expect(staleCount(single({ data: stale, infer: stale }))).toBe(2)
    expect(staleCount(single({}))).toBe(0)
  })
})

describe('ホームの一覧の応答', () => {
  it('items を読み, 形の合わない行を除く. 形の合わない本文は null', () => {
    const items = toHomeItems({
      items: [
        {
          id: '111111111111',
          name: '傘',
          broken: true,
          parts: [],
          part_progress: [],
          progress: null,
        },
        { name: '識別子なし' },
      ],
    })
    expect(items?.map((item) => [item.id, item.broken])).toEqual([['111111111111', true]])
    expect(toHomeItems([])).toBeNull()
    expect(toHomeItems({ items: null })).toBeNull()
  })
})

describe('動いている段階の印', () => {
  it('detail の文でなく running の印で見分ける', () => {
    const step = homeStepOf(single({ train: mark('running', '') }))
    expect(step.text).toBe('学習・評価が動いています。')
    // 段階を開くだけの既定は, 理由の文が「…が動いています。」で始まっても動いているとみなさない
    expect(
      homeStepOf(single({ model: mark('stale', 'モデルの作成・選定が動いています。') })).text,
    ).toBe('モデルの作成・選定を開く')
  })
})

describe('前の問いで選んだモデルで答える問題', () => {
  it('段階が残っていても, 答えることを行に出し, 結果が出たら段階の次にすることへ戻る', () => {
    const theme = { id: 'aaaaaaaaaaaa', goal: '売り切れを減らす', order: 2, borrows: true }
    const text = (infer: unknown) =>
      homeStepOf(
        view({
          parts: [],
          part_progress: [],
          progress: { problem: DONE, data: mark('none'), model: DONE, train: DONE, infer },
          theme,
        }),
      ).text
    expect(text(mark('none'))).toBe('前の問いで選んだモデルで答える')
    expect(text(DONE)).toBe('データの分析を開く')
  })
})

describe('同じテーマの問題', () => {
  const themed = (id: string, order: number, changed: Record<string, unknown> = {}) =>
    view({
      id,
      parts: [],
      part_progress: [],
      progress: { problem: DONE, data: DONE, model: DONE, train: DONE, infer: DONE },
      theme: { id: 'aaaaaaaaaaaa', goal: '売り切れを減らす', order, answered: true, ...changed },
    })

  it('答えた問題の行は, 次の問いの文を付けずに短く出す', () => {
    const next = { question: 'q', text: '長い問いの文', problem: '222222222222' }
    // 次の問いの問題がもうあれば, することはその問題の行に出る
    expect(homeStepOf(themed('111111111111', 1, { next })).text).toBe('答えを確定しました。')
    expect(homeStepOf(themed('111111111111', 1, { next: { ...next, problem: null } })).text).toBe(
      'テーマの画面で次の問いへ進む',
    )
    expect(homeStepOf(themed('111111111111', 1)).text).toBe('次の問いへ進む')
    expect(homeStepOf(themed('111111111111', 1, { review: true })).text).toBe('答えを見直す')
    // 答えた後に新しい結果が出た問いは, 次の問いがあっても見直しを勧める
    const renewed = { renewed: true, decidable: true }
    expect(homeStepOf(themed('111111111111', 1, { ...renewed, next })).text).toBe('答えを見直す')
    // 新しい結果では確定し直せない問いは, 問題のページと同じに, 見直しを勧めない
    const held = { review: true, renewed: true, decidable: false }
    expect(homeStepOf(themed('111111111111', 1, { ...held, next })).text).toBe(
      '答えを確定しました。',
    )
    expect(homeStepOf(themed('111111111111', 1, held)).text).toBe('次の問いへ進む')
  })

  it('問いの順にまとめ, まとまりは最初に出る所に置く. 付いていない問題はそのまま並べる', () => {
    const alone = single({})
    const groups = homeGroupsOf([
      themed('222222222222', 2),
      alone,
      themed('111111111111', 1),
      single({}),
    ])
    expect(groups.map((group) => [group.theme?.goal ?? null, group.items.length])).toEqual([
      ['売り切れを減らす', 2],
      [null, 1],
      [null, 1],
    ])
    expect(groups[0]!.items.map((item) => item.id)).toEqual(['111111111111', '222222222222'])
    expect(groups[1]!.items[0]).toBe(alone)
  })
})
