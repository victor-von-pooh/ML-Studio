import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { HomePage } from './Home'
import { registrationsOf, totalOf, toProblemOwned } from './lib/deleteProblems'
import { PROJECT_KEY } from './lib/storage'
import { resetStudioVersion } from './lib/version'

// ホームから問題を消す操作を確かめる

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

const A = '111111111111'
const B = '222222222222'

/** 数える API の応答 (busy は学習・評価の段階の途中の処理の文) */
const owned = (busy: string | null = null, reason: string | null = null) => ({
  id: A,
  stages: [
    {
      stage: 'problem',
      name: '問題の設定',
      remove: [{ label: '問題', count: 1 }],
      keep: [],
      busy: null,
    },
    {
      stage: 'data',
      name: 'データの分析',
      remove: [{ label: 'データ', count: 2 }],
      keep: [],
      busy: null,
    },
    {
      stage: 'train',
      name: '学習・評価',
      remove: [{ label: '学習のプロジェクトの登録', count: 1 }],
      keep: [],
      busy,
    },
    {
      stage: 'infer',
      name: '推論',
      remove: [{ label: '推論パッケージの登録', count: 1 }],
      keep: [
        { label: '推論パッケージ', count: 1, reason: 'ほかの問題でも使っているので残ります。' },
      ],
      busy: null,
    },
  ],
  projects: [
    {
      path: '/srv/me/ml-projects/umbrella',
      shown: '~/ml-projects/umbrella',
      part: null,
      shared: false,
      reason,
    },
  ],
})

/** API の呼び出しの記録と, 応答を決めるもの */
interface Fake {
  calls: { url: string; method: string }[]
  items: ReturnType<typeof item>[]
}

/**
 * fetch を差し替えてホームを出す
 *
 * @param fake - 一覧と呼び出しの記録
 * @param answer - 数える API と消す API の応答 (識別子とメソッドから決める)
 */
function renderHome(
  fake: Fake,
  answer: (id: string, method: string) => Response,
  onDeleted = vi.fn(),
) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      fake.calls.push({ url: input, method })
      if (input === '/api/studio/problems')
        return new Response(JSON.stringify({ items: fake.items }), { status: 200 })
      const match = /^\/api\/studio\/problems\/([0-9a-f]+)/.exec(input)
      if (match?.[1]) return answer(match[1], method)
      return new Response('{}', { status: 404 })
    }),
  )
  render(
    <HomePage
      onOpenProblem={vi.fn()}
      onOpenProblemStage={vi.fn()}
      onOpenTutorial={vi.fn()}
      onOpenStart={vi.fn()}
      onOpenTheme={vi.fn()}
      onDeleted={onDeleted}
    />,
  )
  return onDeleted
}

/** JSON の応答 */
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

afterEach(() => {
  vi.unstubAllGlobals()
  resetStudioVersion()
  localStorage.clear()
})

describe('1 つの問題を消す', () => {
  it('行の「⋯」から開くと、段階ごとに一緒に消える物と残る物を出し、印の無いまま消す', async () => {
    const fake: Fake = { calls: [], items: [item(A, '傘'), item(B, '需要')] }
    localStorage.setItem(PROJECT_KEY, A)
    const onDeleted = renderHome(fake, (id, method) => {
      if (method === 'DELETE') {
        fake.items = fake.items.filter((row) => row.id !== id)
        return json({ id, stages: [] })
      }
      return json(owned())
    })
    fireEvent.click(await screen.findByRole('button', { name: '「傘」の操作' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '消す' }))
    const dialog = await screen.findByRole('dialog', { name: '「傘」を消しますか' })
    const removing = await within(dialog).findByRole('region', { name: '一緒に消える物' })
    const rows = within(removing)
      .getAllByRole('row')
      .slice(1)
      .map((row) => row.textContent)
    expect(rows).toEqual([
      '問題の設定問題1',
      'データの分析データ2',
      '学習・評価学習のプロジェクトの登録1',
      '推論推論パッケージの登録1',
    ])
    // 「…の登録」はファイルが残ると補う
    expect(within(dialog).getByTestId('delete-registrations')).toHaveTextContent(
      '「学習のプロジェクトの登録」と「推論パッケージの登録」は、段階の一覧から外すだけです。ファイルは消えません。',
    )
    expect(within(dialog).getByRole('region', { name: '残る物' })).toHaveTextContent(
      'ほかの問題でも使っているので残ります。',
    )
    const folder = within(dialog).getByRole('checkbox', {
      name: '学習のプロジェクトのフォルダも消す',
    })
    expect(folder).not.toBeChecked()
    expect(dialog).toHaveTextContent('~/ml-projects/umbrella')

    fireEvent.click(within(dialog).getByRole('button', { name: '消す' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(fake.calls).toContainEqual({
      url: `/api/studio/problems/${A}?projects=false`,
      method: 'DELETE',
    })
    expect(onDeleted).toHaveBeenCalledWith([A])
    // 一覧を読み直し, 消した問題を前に開いた記録も消す
    await waitFor(() => expect(screen.getAllByTestId('home-problem')).toHaveLength(1))
    expect(localStorage.getItem(PROJECT_KEY)).toBeNull()
  })

  it('フォルダの欄に印を付けると、フォルダも消すよう頼む', async () => {
    const fake: Fake = { calls: [], items: [item(A, '傘')] }
    renderHome(fake, (id, method) =>
      method === 'DELETE' ? json({ id, stages: [] }) : json(owned()),
    )
    fireEvent.click(await screen.findByRole('button', { name: '「傘」の操作' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '消す' }))
    const dialog = await screen.findByRole('dialog')
    fireEvent.click(await within(dialog).findByRole('checkbox'))
    fireEvent.click(within(dialog).getByRole('button', { name: '消す' }))
    await waitFor(() =>
      expect(fake.calls).toContainEqual({
        url: `/api/studio/problems/${A}?projects=true`,
        method: 'DELETE',
      }),
    )
  })

  it('消さない理由のあるフォルダだけなら、欄を出さずに理由を出す', async () => {
    const fake: Fake = { calls: [], items: [item(A, '傘')] }
    renderHome(fake, () => json(owned(null, '手元のデータが入っているので残ります。')))
    fireEvent.click(await screen.findByRole('button', { name: '「傘」の操作' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '消す' }))
    const dialog = await screen.findByRole('dialog')
    await within(dialog).findByText('手元のデータが入っているので残ります。')
    expect(within(dialog).queryByRole('checkbox')).toBeNull()
    expect(dialog).toHaveTextContent('次のフォルダは消しません。')
    expect(dialog).not.toHaveTextContent('印を付けても残ります。')
  })

  it('途中の処理があれば、理由を出して消すボタンを押せなくする', async () => {
    const fake: Fake = { calls: [], items: [item(A, '傘')] }
    renderHome(fake, () => json(owned('学習が終わってから消してください。')))
    fireEvent.click(await screen.findByRole('button', { name: '「傘」の操作' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '消す' }))
    const dialog = await screen.findByRole('dialog')
    expect(
      await within(dialog).findByText('学習・評価の段階: 学習が終わってから消してください。'),
    ).toBeVisible()
    expect(within(dialog).getByRole('button', { name: '消す' })).toBeDisabled()
    fireEvent.click(within(dialog).getByRole('button', { name: 'やめる' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(fake.calls.some((call) => call.method === 'DELETE')).toBe(false)
  })

  it('消せなかったら、段階の文を出したまま開いておく', async () => {
    const fake: Fake = { calls: [], items: [item(A, '傘')] }
    const detail =
      '推論の段階の物は消しました。学習・評価の段階で消せなかったので、問題は一覧に残っています。'
    renderHome(fake, (_, method) => (method === 'DELETE' ? json({ detail }, 500) : json(owned())))
    fireEvent.click(await screen.findByRole('button', { name: '「傘」の操作' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '消す' }))
    const dialog = await screen.findByRole('dialog')
    await within(dialog).findByRole('region', { name: '一緒に消える物' })
    fireEvent.click(within(dialog).getByRole('button', { name: '消す' }))
    expect(await within(dialog).findByText(detail)).toBeVisible()
    expect(within(dialog).getByRole('region', { name: '消せなかった問題' })).toHaveTextContent(
      '「傘」',
    )
  })
})

describe('モデルを次の問いが使っている問題を消す', () => {
  const borrowers = [
    { text: '使ってよいか', answered: false },
    { text: '休日も使ってよいか', answered: true },
  ]
  const [later, answered] = [
    '問い「使ってよいか」は、その問いの問題でモデルを作り直すまで答えられなくなります。',
    '問い「休日も使ってよいか」の答えは残りますが、答えの元にしたモデルを測り直せなくなります。',
  ]

  it('消す前に, どの問いがどうなるかを出す. 消すことはできる', async () => {
    renderHome({ calls: [], items: [item(A, '傘'), item(B, '需要')] }, (id) =>
      json({ ...owned(), borrowers: id === A ? borrowers : [] }),
    )
    fireEvent.click(await screen.findByRole('button', { name: '「傘」の操作' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '消す' }))
    const dialog = await screen.findByRole('dialog', { name: '「傘」を消しますか' })
    const note = await within(dialog).findByTestId('delete-borrowers')
    expect(note).toHaveTextContent(
      `この問題で作ったモデルを、次の問いが作り直さずに使っています。${later}${answered}`,
    )
    expect(within(dialog).getByRole('button', { name: '消す' })).toBeEnabled()
    fireEvent.click(within(dialog).getByRole('button', { name: 'やめる' }))

    fireEvent.click(await screen.findByRole('button', { name: '「需要」の操作' }))
    fireEvent.click(screen.getByRole('menuitem', { name: '消す' }))
    await screen.findByRole('region', { name: '一緒に消える物' })
    expect(screen.queryByTestId('delete-borrowers')).toBeNull()
  })

  it('まとめて消すときは, どの問題のことかも出す', async () => {
    renderHome({ calls: [], items: [item(A, '傘'), item(B, '需要')] }, (id) =>
      json({ ...owned(), borrowers: id === A ? borrowers.slice(0, 1) : [] }),
    )
    fireEvent.click(await screen.findByRole('button', { name: '選んで消す' }))
    fireEvent.click(screen.getByRole('checkbox', { name: '傘' }))
    fireEvent.click(screen.getByRole('checkbox', { name: '需要' }))
    fireEvent.click(screen.getByRole('button', { name: '選んだ 2 個を消す' }))
    expect(await screen.findByTestId('delete-borrowers')).toHaveTextContent(`「傘」: ${later}`)
  })
})

describe('まとめて消す', () => {
  it('選んだ問題の物を足して出し、1 つずつ順に消して、消せなかった問題と理由を出す', async () => {
    const fake: Fake = {
      calls: [],
      items: [item(A, '傘'), item(B, '需要'), item('333333333333', '残す')],
    }
    renderHome(fake, (id, method) => {
      if (method === 'DELETE')
        return id === B ? json({ detail: '推論の途中です。' }, 409) : json({ id, stages: [] })
      return json({ ...owned(), id })
    })
    fireEvent.click(await screen.findByRole('button', { name: '選んで消す' }))
    const button = screen.getByRole('button', { name: '選んだ 0 個を消す' })
    expect(button).toBeDisabled()
    // 選んでいる間は「⋯」を出さない
    expect(screen.queryByTestId('home-menu')).toBeNull()
    fireEvent.click(screen.getByRole('checkbox', { name: '傘' }))
    fireEvent.click(screen.getByRole('checkbox', { name: '需要' }))
    fireEvent.click(screen.getByRole('button', { name: '選んだ 2 個を消す' }))
    const dialog = await screen.findByRole('dialog', { name: '選んだ 2 個の問題を消しますか' })
    const removing = await within(dialog).findByRole('region', { name: '一緒に消える物' })
    await waitFor(() =>
      expect(within(removing).getByText('問題').closest('tr')).toHaveTextContent('2'),
    )
    fireEvent.click(within(dialog).getByRole('button', { name: '消す' }))
    const failed = await within(dialog).findByRole('region', { name: '消せなかった問題' })
    expect(failed).toHaveTextContent('「需要」推論の途中です。')
    expect(dialog).toHaveTextContent('ほかの問題は消しました。')
    const deletes = fake.calls.filter((call) => call.method === 'DELETE').map((call) => call.url)
    expect(deletes).toEqual([
      `/api/studio/problems/${A}?projects=false`,
      `/api/studio/problems/${B}?projects=false`,
    ])
  })
})

describe('数えた物の読み方', () => {
  it('形の合わない行と 0 の行を除き、段階と名前ごとに足す', () => {
    const one = toProblemOwned({
      stages: [
        {
          stage: 'data',
          name: 'データの分析',
          remove: [{ label: 'データ', count: 2 }, { label: 'x', count: 0 }, 'y'],
          keep: [],
          busy: '',
        },
      ],
      projects: [{ path: '/p', part: null, reason: null }, { part: 'a' }],
      borrowers: [{ text: '使ってよいか', answered: true }, { answered: true }, null],
    })
    expect(one).toEqual({
      stages: [
        {
          stage: 'data',
          name: 'データの分析',
          remove: [{ label: 'データ', count: 2 }],
          keep: [],
          busy: null,
        },
      ],
      projects: [{ path: '/p', shown: '/p', part: null, reason: null }],
      borrowers: [{ text: '使ってよいか', answered: true }],
    })
    expect(toProblemOwned({ stages: 'x' })).toBeNull()
    const totals = totalOf([one!, one!])
    expect(totals).toEqual([
      { stage: 'data', name: 'データの分析', remove: [{ label: 'データ', count: 4 }], keep: [] },
    ])
    // 足しても元の値を書き換えない
    expect(one!.stages[0]!.remove[0]!.count).toBe(2)
    expect(registrationsOf(totals)).toEqual([])
  })
})
