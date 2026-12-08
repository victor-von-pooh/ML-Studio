import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { formatTime, REFRESH_MS } from './lib/mobileDevices'
import { MobileDevicesPanel } from './MobileDevices'
import type { MobileDevices } from './lib/mobileDevices'
import { Shell } from './Shell'

// 段階の画面は読み込まず, 上の帯だけを確かめる
vi.mock('ml-pathfinder-frontend', () => ({ StageApp: () => <p>問題の設定の画面</p> }))
vi.mock('ml-fathom-frontend', () => ({ StageApp: () => null }))
vi.mock('ml-createarchitecture-frontend', () => ({ StageApp: () => null }))
vi.mock('ml-dashboard-frontend', () => ({ StageApp: () => null }))
vi.mock('ml-provide-frontend', () => ({ StageApp: () => null }))

/** 一覧の API の応答の 1 台 */
const phone = (id: string, name: string, used: string | null = null, fixed = false) => ({
  id,
  name,
  paired_at: '2026-12-01T09:30:12+09:00',
  last_used_at: used,
  fixed,
})

/** 一覧と切り離しの応答を持つ fetch を作る (一覧は呼ぶたびに今の台を返す) */
function stubDevices(rows: ReturnType<typeof phone>[] | null) {
  const calls: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init?: RequestInit) => {
      if (input === '/api/mobile-enabled') {
        calls.push('ENABLED')
        return new Response(JSON.stringify({ enabled: rows !== null }), { status: 200 })
      }
      if (input.startsWith('/api/mobile-devices') && rows !== null) {
        if (init?.method === 'DELETE') {
          const id = input.split('/').pop()!
          calls.push(`DELETE ${id}`)
          const index = rows.findIndex((row) => row.id === id)
          if (index < 0)
            return new Response(
              JSON.stringify({
                detail: 'そのスマホはつながっていません。一覧を読み直してください。',
              }),
              { status: 404 },
            )
          rows.splice(index, 1)
          return new Response(JSON.stringify({ id }), { status: 200 })
        }
        calls.push('GET')
        return new Response(JSON.stringify({ items: rows }), { status: 200 })
      }
      // 問題の一覧と進み
      return new Response(input.endsWith('/problems') ? '[]' : '{}', {
        status: input.endsWith('/problems') ? 200 : 404,
      })
    }),
  )
  return calls
}

beforeEach(() => {
  localStorage.clear()
  window.history.replaceState(null, '', '/problem')
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('つないでいるスマホ', () => {
  it('--mobile の起動でないときは一覧を呼ばず, ボタンを出さない', async () => {
    const calls = stubDevices(null)
    render(<Shell />)
    await screen.findByText('問題の設定の画面')
    await waitFor(() => expect(calls).toEqual(['ENABLED']))
    expect(screen.queryByRole('button', { name: /スマホ/ })).toBeNull()
  })

  it('ボタンで欄を開き, 名前と時刻 (無ければ「-」) と固定のトークンの行を出す', async () => {
    stubDevices([
      phone('aaaa1111', 'Pixel 8', '2026-12-01T10:00:00+09:00'),
      phone('fixed', '固定のトークン (手で決めた値)', null, true),
    ])
    render(<Shell />)
    const toggle = await screen.findByRole('button', { name: 'スマホ (2 台)' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    const region = await screen.findByRole('region', { name: 'つないでいるスマホ' })
    expect(within(region).getByRole('heading', { name: 'つないでいるスマホ' })).toHaveFocus()
    for (const name of ['名前', 'つないだ時刻', '最後に使った時刻'])
      expect(within(region).getByRole('columnheader', { name })).toBeInTheDocument()
    const row = within(region).getByRole('row', { name: /Pixel 8/ })
    expect(within(row).getByText('2026-12-01 09:30')).toBeInTheDocument()
    expect(within(row).getByText('2026-12-01 10:00')).toBeInTheDocument()
    const fixed = within(region).getByRole('row', { name: /固定のトークン/ })
    expect(within(fixed).getByText('-')).toBeInTheDocument()
    expect(within(region).getByText(/起動し直すと戻ります/)).toBeInTheDocument()
    expect(
      within(region).getByRole('button', { name: '固定のトークン (手で決めた値) を切り離す' }),
    ).toBeInTheDocument()
  })

  it('切り離しは確認の窓で止められ, 確認すると 1 台だけ切り離して一覧を読み直す', async () => {
    const calls = stubDevices([phone('aaaa1111', 'Pixel 8'), phone('bbbb2222', 'Galaxy')])
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValue(true)
    render(<Shell />)
    fireEvent.click(await screen.findByRole('button', { name: 'スマホ (2 台)' }))
    const region = await screen.findByRole('region', { name: 'つないでいるスマホ' })
    const detach = within(region).getByRole('button', { name: 'Pixel 8 を切り離す' })
    fireEvent.click(detach)
    expect(confirm).toHaveBeenLastCalledWith(
      'Pixel 8 を切り離しますか (このスマホは ML-Studio を使えなくなります)',
    )
    expect(calls.filter((call) => call.startsWith('DELETE'))).toEqual([])
    fireEvent.click(detach)
    await waitFor(() =>
      expect(within(region).queryByRole('button', { name: 'Pixel 8 を切り離す' })).toBeNull(),
    )
    expect(calls.filter((call) => call.startsWith('DELETE'))).toEqual(['DELETE aaaa1111'])
    expect(within(region).getByRole('button', { name: 'Galaxy を切り離す' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'スマホ (1 台)' })).toBeInTheDocument()
    // 行が消えても focus は欄の見出しに残る
    expect(within(region).getByRole('heading', { name: 'つないでいるスマホ' })).toHaveFocus()
  })

  it('すでに無いスマホの切り離しは理由を出し, 一覧を読み直す', async () => {
    const rows = [phone('aaaa1111', 'Pixel 8')]
    stubDevices(rows)
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    render(<Shell />)
    fireEvent.click(await screen.findByRole('button', { name: 'スマホ (1 台)' }))
    const region = await screen.findByRole('region', { name: 'つないでいるスマホ' })
    // 押す前に別の所で切り離された
    rows.length = 0
    fireEvent.click(within(region).getByRole('button', { name: 'Pixel 8 を切り離す' }))
    expect(await within(region).findByRole('alert')).toHaveTextContent(
      'そのスマホはつながっていません。一覧を読み直してください。',
    )
    await waitFor(() =>
      expect(within(region).getByText('つないでいるスマホはありません。')).toBeInTheDocument(),
    )
  })

  it('画面が見えている間は一定の間隔で読み直し, 台数を更新する', async () => {
    const rows: ReturnType<typeof phone>[] = []
    const calls = stubDevices(rows)
    // 読み直しの間隔のタイマーだけを取り出す (他のタイマーはそのまま動かす)
    const ticks: (() => void)[] = []
    const original = window.setInterval.bind(window)
    vi.spyOn(window, 'setInterval').mockImplementation(((handler: () => void, delay?: number) => {
      if (delay === REFRESH_MS) {
        ticks.push(handler)
        return 0
      }
      return original(handler, delay)
    }) as typeof window.setInterval)
    let state: DocumentVisibilityState = 'visible'
    vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => state)
    render(<Shell />)
    await screen.findByRole('button', { name: 'スマホ (0 台)' })
    // 間隔のタイマーは描画の後の effect で登録するので, 登録されるまで待つ
    await waitFor(() => expect(ticks).toHaveLength(1))
    // QR コードで 1 台つないだ後の読み直しで, ボタンを押さずに台数が変わる
    rows.push(phone('aaaa1111', 'Pixel 8'))
    act(() => ticks[0]!())
    await screen.findByRole('button', { name: 'スマホ (1 台)' })
    // 隠れている間は読まない (一覧の fetch は microtask の中で呼ぶので, 流してから数える)
    state = 'hidden'
    rows.length = 0
    const gets = () => calls.filter((call) => call === 'GET').length
    const before = gets()
    await act(async () => {
      ticks[0]!()
      document.dispatchEvent(new Event('visibilitychange'))
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
    expect(gets()).toBe(before)
    expect(screen.getByRole('button', { name: 'スマホ (1 台)' })).toBeInTheDocument()
    // 見えたらすぐ読み直す
    state = 'visible'
    await act(async () => {
      document.dispatchEvent(new Event('visibilitychange'))
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
    await screen.findByRole('button', { name: 'スマホ (0 台)' })
    expect(gets()).toBe(before + 1)
  })

  it('一覧が 404 になったらボタンを隠し, 読み直しのタイマーを止める', async () => {
    let gone = false
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string) => {
        if (input === '/api/mobile-enabled')
          return new Response(JSON.stringify({ enabled: true }), { status: 200 })
        if (input === '/api/mobile-devices')
          return gone
            ? new Response(JSON.stringify({ detail: 'Not Found' }), { status: 404 })
            : new Response(JSON.stringify({ items: [phone('aaaa1111', 'Pixel 8')] }), {
                status: 200,
              })
        return new Response(input.endsWith('/problems') ? '[]' : '{}', {
          status: input.endsWith('/problems') ? 200 : 404,
        })
      }),
    )
    const ticks: (() => void)[] = []
    const original = window.setInterval.bind(window)
    vi.spyOn(window, 'setInterval').mockImplementation(((handler: () => void, delay?: number) => {
      if (delay === REFRESH_MS) {
        ticks.push(handler)
        return 4242
      }
      return original(handler, delay)
    }) as typeof window.setInterval)
    const clear = vi.spyOn(window, 'clearInterval')
    render(<Shell />)
    await screen.findByRole('button', { name: 'スマホ (1 台)' })
    // 間隔のタイマーは描画の後の effect で登録するので, 登録されるまで待つ
    await waitFor(() => expect(ticks).toHaveLength(1))
    // --mobile 無しで起動し直された
    gone = true
    await act(async () => {
      ticks[0]!()
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
    await waitFor(() => expect(screen.queryByRole('button', { name: /スマホ/ })).toBeNull())
    expect(clear).toHaveBeenCalledWith(4242)
  })

  it('画面を閉じたら読み直しのタイマーと見え方の知らせを外す', async () => {
    stubDevices([phone('aaaa1111', 'Pixel 8')])
    const original = window.setInterval.bind(window)
    vi.spyOn(window, 'setInterval').mockImplementation(((handler: () => void, delay?: number) =>
      delay === REFRESH_MS ? 4343 : original(handler, delay)) as typeof window.setInterval)
    const clear = vi.spyOn(window, 'clearInterval')
    const add = vi.spyOn(document, 'addEventListener')
    const remove = vi.spyOn(document, 'removeEventListener')
    const { unmount } = render(<Shell />)
    await screen.findByRole('button', { name: 'スマホ (1 台)' })
    // 見え方の知らせは描画の後の effect で登録するので, 登録されるまで待つ
    const listener = await waitFor(() => {
      const found = add.mock.calls.find(([type]) => type === 'visibilitychange')?.[1]
      expect(found).toBeDefined()
      return found
    })
    expect(clear).not.toHaveBeenCalledWith(4343)
    unmount()
    expect(clear).toHaveBeenCalledWith(4343)
    expect(remove).toHaveBeenCalledWith('visibilitychange', listener)
  })

  it('Esc で欄を閉じ, 開いたボタンに focus を戻す', async () => {
    stubDevices([phone('aaaa1111', 'Pixel 8')])
    render(<Shell />)
    const toggle = await screen.findByRole('button', { name: 'スマホ (1 台)' })
    fireEvent.click(toggle)
    const region = await screen.findByRole('region', { name: 'つないでいるスマホ' })
    fireEvent.keyDown(region, { key: 'Escape' })
    expect(screen.queryByRole('region', { name: 'つないでいるスマホ' })).toBeNull()
    expect(toggle).toHaveFocus()
  })
})

describe('つないでいるスマホの欄', () => {
  const base: MobileDevices = {
    available: true,
    items: [],
    error: null,
    reloading: false,
    reload: () => undefined,
    detach: async () => null,
  }

  it('32 台に達したときだけ上限の案内を出す', () => {
    const rows = (count: number) =>
      Array.from({ length: count }, (_, index) => ({
        id: `id${index}`,
        name: `スマホ ${index}`,
        pairedAt: null,
        lastUsedAt: null,
        fixed: false,
      }))
    const view = render(
      <MobileDevicesPanel devices={{ ...base, items: rows(31) }} onClose={() => undefined} />,
    )
    expect(screen.queryByText(/32 台まで/)).toBeNull()
    view.rerender(
      <MobileDevicesPanel devices={{ ...base, items: rows(32) }} onClose={() => undefined} />,
    )
    expect(screen.getByText(/32 台までです/)).toBeInTheDocument()
  })

  it('時刻は年月日と時分に整え, 読めない値は null', () => {
    expect(formatTime('2026-12-01T09:30:12+09:00')).toBe('2026-12-01 09:30')
    expect(formatTime(null)).toBeNull()
    expect(formatTime('昨日')).toBeNull()
  })
})
