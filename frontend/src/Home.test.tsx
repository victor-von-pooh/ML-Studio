import { fireEvent, render, screen, within } from '@testing-library/react'

import { HomePage, type HomeActions } from './Home'
import { resetStudioVersion } from './lib/version'
import { firstOf, openConclusionOf, openOf, openThemeOf, themeOf } from './test/themes'

// ホームの始め方と, ボタンの強さを確かめる.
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
function renderHome(items: ReturnType<typeof item>[], tutorialOpen?: boolean) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(JSON.stringify({ items }), { status: 200 })),
  )
  const actions: HomeActions = {
    onOpenProblem: vi.fn(),
    onOpenProblemStage: vi.fn(),
    onOpenTutorial: vi.fn(),
    onOpenStart: vi.fn(),
    onOpenTheme: vi.fn(),
  }
  render(<HomePage {...actions} tutorialOpen={tutorialOpen} />)
  return actions
}

afterEach(() => {
  vi.unstubAllGlobals()
  resetStudioVersion()
})

describe('ホームのバージョン', () => {
  it('動いている ML-Studio のバージョンを, 端末と同じ文で一覧の下に出す', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string) =>
        input === '/api/studio/version'
          ? new Response(JSON.stringify({ label: 'v0.1.0 の後の 3 コミット (1a2b3c4)' }), {
              status: 200,
            })
          : new Response(JSON.stringify({ items: [item('111111111111', '需要')] }), {
              status: 200,
            }),
      ),
    )
    render(
      <HomePage
        onOpenProblem={vi.fn()}
        onOpenProblemStage={vi.fn()}
        onOpenTutorial={vi.fn()}
        onOpenStart={vi.fn()}
        onOpenTheme={vi.fn()}
      />,
    )
    expect(await screen.findByRole('contentinfo')).toHaveTextContent(
      'ML-Studio のバージョン: v0.1.0 の後の 3 コミット (1a2b3c4)',
    )
  })

  it('バージョンを読めなければ, 何も出さない', async () => {
    renderHome([])
    await screen.findByRole('heading', { level: 1, name: 'ML-Studio へようこそ' })
    expect(screen.queryByRole('contentinfo')).toBeNull()
  })
})

describe('ホームの始め方', () => {
  it('問題が無ければ, 3 つの始め方を 3 枚のカードに分け, チュートリアルだけを塗りのボタンにする', async () => {
    const actions = renderHome([])
    await screen.findByRole('heading', { level: 1, name: 'ML-Studio へようこそ' })
    const cards = screen.getAllByTestId('home-start')
    expect(cards).toHaveLength(3)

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
    // リポジトリから作る入口も同じカードに枠のボタンで置き, 問題の設定の段階の一覧 (作る欄がある所) を開く
    expect(create).toHaveTextContent(
      'リポジトリの ml-studio フォルダに書いた問題のファイルからも作れます。',
    )
    const repository = within(create).getByRole('link', { name: 'リポジトリから作る' })
    expect(repository).toHaveAttribute('href', '/problem')
    expect(repository).not.toHaveClass(FILLED)

    // 3 枚目は, 何を予測するかが決まっていない人の入口
    const start = cards[2]!
    expect(
      within(start).getByRole('heading', { level: 2, name: '今どうなっているかを確かめる' }),
    ).toBeInTheDocument()
    const ask = within(start).getByRole('link', { name: '問いから始める' })
    expect(ask).toHaveAttribute('href', '/themes/new')
    expect(ask).not.toHaveClass(FILLED)
    fireEvent.click(ask)
    expect(actions.onOpenStart).toHaveBeenCalledOnce()
    expect(document.querySelectorAll(`.${FILLED}`)).toHaveLength(1)
    // 初めて使う人は, 専門の語を知らなくても選べる
    expect(document.body).not.toHaveTextContent('テーマ')
  })

  it('チュートリアルの欄が見えている間は, 「チュートリアルで始める」も枠のボタンにする', async () => {
    // 欄の中の緑のボタンが次に押すものなので, ホームに緑を残さない (塗りの緑は 1 つの画面に 1 つだけ)
    renderHome([], true)
    const button = await screen.findByRole('button', { name: 'チュートリアルで始める' })
    expect(button).not.toHaveClass(FILLED)
    expect(document.querySelectorAll(`.${FILLED}`)).toHaveLength(0)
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

// マスコットのエミル. 飾りなので読み上げから外し, 1 つの画面に 1 つだけ出す
describe('ホームのエミル', () => {
  it('問題が無ければ, 入口の見出しの横に実を見上げるエミルを出す', async () => {
    renderHome([])
    await screen.findByRole('heading', { level: 1, name: 'ML-Studio へようこそ' })
    const emil = screen.getByTestId('emil')
    expect(emil).toHaveAttribute('data-pose', 'look-up')
    expect(emil).toHaveAttribute('alt', '')
    expect(screen.queryByRole('img')).toBeNull()
  })

  it('一覧が読めなければ, 文の横に首をかしげるエミルを出す', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('{}', { status: 502 })),
    )
    render(
      <HomePage
        onOpenProblem={vi.fn()}
        onOpenProblemStage={vi.fn()}
        onOpenTutorial={vi.fn()}
        onOpenStart={vi.fn()}
        onOpenTheme={vi.fn()}
      />,
    )
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('問題の一覧が読めませんでした。再読み込みしてください。')
    expect(within(alert).getByTestId('emil')).toHaveAttribute('data-pose', 'tilt')
  })

  it('次にすることを選べない行が 2 つあれば, 一番上の行だけにエミルを出す', async () => {
    const stuck = (id: string, name: string) => ({
      ...item(id, name),
      progress: { ...item(id, name).progress, data: null },
    })
    renderHome([
      item('111111111111', '需要'),
      stuck('222222222222', '解約') as unknown as ReturnType<typeof item>,
      stuck('333333333333', '傘') as unknown as ReturnType<typeof item>,
    ])
    await screen.findByRole('heading', { level: 1, name: '問題の一覧' })
    const rows = screen.getAllByTestId('home-problem')
    expect(rows[1]).toHaveTextContent('読めない段階があるので')
    expect(rows[2]).toHaveTextContent('読めない段階があるので')
    expect(screen.getAllByTestId('emil')).toHaveLength(1)
    expect(within(rows[1]!).getByTestId('emil')).toHaveAttribute('data-pose', 'tilt')
  })

  it('問題が読めれば, エミルを出さない', async () => {
    renderHome([item('111111111111', '需要')])
    await screen.findByRole('heading', { level: 1, name: '問題の一覧' })
    expect(screen.queryByTestId('emil')).toBeNull()
  })
})

describe('ホームの同じテーマの問題', () => {
  it('テーマの下に問いの順でまとめ, テーマの画面を開ける. 付いていない問題には何も添えない', async () => {
    const themed = (id: string, name: string, order: number) => ({
      ...item(id, name),
      theme: { id: 'aaaaaaaaaaaa', goal: '売り切れを減らす', order, answered: false },
    })
    const { onOpenTheme } = renderHome([
      themed('222222222222', '天気を足す', 2),
      item('333333333333', '解約'),
      themed('111111111111', '需要', 1),
    ])
    const group = await screen.findByTestId('home-theme')
    const rows = within(group).getAllByTestId('home-problem')
    expect(rows[0]).toHaveTextContent('1 つ目の問い需要')
    expect(rows[1]).toHaveTextContent('2 つ目の問い天気を足す')
    expect(screen.getAllByTestId('home-problem')[2]).not.toHaveTextContent('つ目の問い')
    fireEvent.click(within(group).getByRole('link', { name: '「売り切れを減らす」' }))
    expect(onOpenTheme).toHaveBeenCalledWith('aaaaaaaaaaaa')
  })

  it('テーマが 1 つも無ければ, テーマのことを何も出さない', async () => {
    renderHome([item('111111111111', '需要')])
    await screen.findByRole('heading', { level: 1, name: '問題の一覧' })
    expect(screen.queryByTestId('home-theme')).toBeNull()
    expect(document.body).not.toHaveTextContent('テーマ')
  })
})

describe('問題の付いていないテーマ', () => {
  /** 問題の一覧とテーマの一覧に, 別の応答を返す */
  function renderBoth(items: unknown[], themes: () => Response) {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string) =>
        input === '/api/studio/themes'
          ? themes()
          : new Response(JSON.stringify({ items }), { status: 200 }),
      ),
    )
    const actions: HomeActions = {
      onOpenProblem: vi.fn(),
      onOpenProblemStage: vi.fn(),
      onOpenTutorial: vi.fn(),
      onOpenStart: vi.fn(),
      onOpenTheme: vi.fn(),
    }
    render(<HomePage {...actions} />)
    return actions
  }
  const listOf = (items: unknown[]) => () => new Response(JSON.stringify({ items }))

  it('問題が 1 つも無くても, 次にすることと一緒に出し, 押すと続きを開く', async () => {
    const answered = openOf({ conclusions: [openConclusionOf()] })
    const actions = renderBoth(
      [],
      listOf([
        openThemeOf(),
        openThemeOf({ id: 'cccccccccccc', goal: '廃棄を減らす', questions: [answered] }),
        // 問題の付いたテーマは問題の一覧に出るので, 重ねて出さない. 読めないファイルのテーマも出さない
        themeOf({ id: 'dddddddddddd', goal: '問題のあるテーマ', questions: [firstOf()] }),
        openThemeOf({ id: 'eeeeeeeeeeee', goal: '読めないテーマ', broken: true }),
      ]),
    )
    await screen.findByRole('heading', { level: 1, name: '問題の一覧' })
    expect(screen.queryAllByTestId('home-start')).toHaveLength(0)
    expect(screen.getByText('問題はまだありません。')).toBeInTheDocument()
    // 消すものが無いので, 選んで消すボタンは出さない
    expect(screen.queryByRole('button', { name: '選んで消す' })).toBeNull()
    const rows = screen.getAllByTestId('home-open-theme')
    expect(rows.map((row) => row.textContent)).toEqual([
      '売り切れを減らす次にすること 「先月、売り切れは何回あったか」に答える',
      '廃棄を減らす次にすること 次の問いへ進む',
    ])
    fireEvent.click(within(rows[0]!).getByRole('link', { name: '売り切れを減らす' }))
    expect(actions.onOpenTheme).toHaveBeenCalledWith('aaaaaaaaaaaa')
  })

  it('問題の一覧と並べて出し, 消す問題を選ぶ間は隠す', async () => {
    renderBoth([item('111111111111', '需要')], listOf([openThemeOf()]))
    expect(await screen.findByTestId('home-open-theme')).toBeInTheDocument()
    expect(screen.getByTestId('home-problem')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '選んで消す' }))
    expect(screen.queryByTestId('home-open-theme')).toBeNull()
  })

  it('読めなくても入口と一覧は出し, 「テーマ」の語を使わずに知らせる', async () => {
    renderBoth([], () => new Response('{}', { status: 500 }))
    await screen.findByRole('heading', { level: 1, name: 'ML-Studio へようこそ' })
    expect(screen.getByRole('alert')).toHaveTextContent('問いから始めたものを読めませんでした。')
    expect(document.body).not.toHaveTextContent('テーマ')
  })
})
