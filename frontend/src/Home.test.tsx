import { render, screen, within } from '@testing-library/react'

import { HomePage, type HomeActions } from './Home'

// ホーム (docs/DESIGN.md 12 の節の「ホーム」) の始め方と, ボタンの強さを確かめる.
// 押した後の移り先は Shell.test.tsx が確かめる

/** 塗りのボタン (`primary`) の印になる class */
const FILLED = 'bg-primary-bg'

/** 一覧の API の応答の 1 件 */
const item = (id: string, name: string) => ({
  id,
  name,
  updated_at: '2026-12-09T10:00:00',
  broken: false,
  parts: [],
  progress: {
    problem: { state: 'done', summary: '', back: null, next: null },
    data: { state: 'none', summary: '', back: null, next: null },
    model: { state: 'none', summary: '', back: null, next: null },
    train: { state: 'none', summary: '', back: null, next: null },
    infer: { state: 'none', summary: '', back: null, next: null },
  },
  part_progress: [],
})

/** 一覧の API が `items` を返すようにして, ホームを出す */
function renderHome(items: ReturnType<typeof item>[]) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(JSON.stringify({ items }), { status: 200 })),
  )
  const actions: HomeActions = {
    onOpenProblem: vi.fn(),
    onOpenProblemStage: vi.fn(),
    onOpenTutorial: vi.fn(),
  }
  render(<HomePage {...actions} />)
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('ホームの始め方', () => {
  it('問題が無ければ, 2 つの始め方を 2 枚のカードに分け, チュートリアルだけを塗りのボタンにする', async () => {
    renderHome([])
    await screen.findByRole('heading', { level: 1, name: 'ML-Studio へようこそ' })
    const cards = screen.getAllByTestId('home-start')
    expect(cards).toHaveLength(2)

    // 1 枚目はチュートリアル. 何から始めるかの 1 行と, 塗りのボタン
    const tutorial = cards[0]!
    expect(
      within(tutorial).getByRole('heading', { level: 2, name: '傘の課題で流れを覚える' }),
    ).toBeInTheDocument()
    expect(tutorial).toHaveTextContent(
      '「3 日後に折り畳み傘を持っていくべきか」を最後まで解きます。',
    )
    expect(within(tutorial).getByRole('button', { name: 'チュートリアルで始める' })).toHaveClass(
      FILLED,
    )

    // 2 枚目は自分の課題. 枠のボタン (塗りの緑は 1 つの画面に 1 つだけ)
    const create = cards[1]!
    expect(
      within(create).getByRole('heading', { level: 2, name: '自分の課題で始める' }),
    ).toBeInTheDocument()
    expect(create).toHaveTextContent('解きたい問題に名前を付けて、問題の設定から始めます。')
    const link = within(create).getByRole('link', { name: '新しい問題を作る' })
    expect(link).toHaveAttribute('href', '/problem')
    expect(link).not.toHaveClass(FILLED)
    expect(document.querySelectorAll(`.${FILLED}`)).toHaveLength(1)
  })

  it('問題があれば, 「新しい問題を作る」を枠のボタンにし, 塗りのボタンを置かない', async () => {
    renderHome([item('111111111111', '3 日後に折り畳み傘を持っていくか')])
    await screen.findByRole('heading', { level: 1, name: '問題の一覧' })
    expect(screen.queryAllByTestId('home-start')).toHaveLength(0)
    expect(screen.getByRole('link', { name: '新しい問題を作る' })).not.toHaveClass(FILLED)
    expect(document.querySelectorAll(`.${FILLED}`)).toHaveLength(0)

    // 時刻は名前と別の欄にし, 狭い幅では名前と次にすることの下 (2 行目) に回す
    const row = within(screen.getByRole('list', { name: '問題の一覧' })).getByTestId('home-problem')
    const time = within(row).getByTestId('home-time')
    expect(time).toHaveTextContent(/^更新 2026-12-09 \d\d:\d\d$/)
    expect(time).toHaveClass('row-start-2', 'sm:row-start-1')
    expect(
      within(row).getByRole('link', { name: '3 日後に折り畳み傘を持っていくか' }),
    ).not.toContainElement(time)
  })
})
