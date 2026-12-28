import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useProjects } from './projects'

const LIST = '/api/problem/problems'
const OLD = { id: '111111111111', name: '需要', parts: [] }
const MADE = { id: '333333333333', name: '新しい問題', parts: [] }

/** 一覧の要求 (応答は reply を呼ぶまで返さない) */
interface ListCall {
  signal: AbortSignal
  reply: (rows: unknown, status?: number) => Promise<void>
}

let lists: ListCall[]
/** 問題 1 件の応答 (無い問題は 404) */
let singles: Record<string, unknown>

beforeEach(() => {
  lists = []
  singles = {}
  vi.stubGlobal(
    'fetch',
    vi.fn((input: string, init?: RequestInit) => {
      if (input !== LIST) {
        const body = singles[input.slice(LIST.length + 1)]
        return Promise.resolve(
          new Response(JSON.stringify(body ?? {}), { status: body ? 200 : 404 }),
        )
      }
      return new Promise<Response>((resolve) => {
        lists.push({
          signal: init?.signal as AbortSignal,
          reply: (rows, status = 200) =>
            act(async () => resolve(new Response(JSON.stringify(rows), { status }))),
        })
      })
    }),
  )
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('useProjects', () => {
  it('読んでいる途中に続けて頼まれた読み直しは, 重ねずに読み終えてから 1 回だけ読む', async () => {
    const { result } = renderHook(() => useProjects())
    expect(lists).toHaveLength(1)
    act(() => {
      for (let count = 0; count < 5; count += 1) result.current.reload()
    })
    expect(lists).toHaveLength(1)
    expect(lists[0]?.signal.aborted).toBe(false)

    await lists[0]?.reply([OLD])
    expect(result.current.items).toEqual([OLD])
    // 途中に頼まれた 5 回は, 頼まれた後に読み始めた 1 回で済ませる
    expect(lists).toHaveLength(2)
    await lists[1]?.reply([MADE, OLD])
    expect(result.current.items).toEqual([MADE, OLD])
    expect(lists).toHaveLength(2)

    act(() => result.current.reload())
    expect(lists).toHaveLength(3)
  })

  it('読めなかったときも, 途中に頼まれた読み直しを読む', async () => {
    const { result } = renderHook(() => useProjects())
    act(() => result.current.reload())
    await lists[0]?.reply({}, 500)
    expect(result.current.error).toContain('500')
    expect(lists).toHaveLength(2)
    await lists[1]?.reply([OLD])
    expect(result.current.error).toBeNull()
    expect(result.current.items).toEqual([OLD])
  })

  it('応答が返らないまま時間が過ぎた読み直しは, 次に頼まれたときにやめて読み直す', () => {
    vi.useFakeTimers()
    const { result } = renderHook(() => useProjects())
    vi.advanceTimersByTime(14_000)
    act(() => result.current.reload())
    expect(lists).toHaveLength(1)
    vi.advanceTimersByTime(2_000)
    act(() => result.current.reload())
    expect(lists).toHaveLength(2)
    expect(lists[0]?.signal.aborted).toBe(true)
  })

  it('一覧に無い問題は, 一覧の読み直しを待たずに 1 件だけ読んで足す', async () => {
    const { result } = renderHook(() => useProjects())
    await lists[0]?.reply([OLD])
    act(() => result.current.reload())
    expect(lists).toHaveLength(2)

    // 1 件の応答の段は, 名前を持つ値の並び
    singles[MADE.id] = { ...MADE, parts: [{ name: '件数' }, { name: '金額' }, {}] }
    const made = { ...MADE, parts: ['件数', '金額'] }
    const done = vi.fn()
    act(() => result.current.include(MADE.id, done))
    await waitFor(() => expect(done).toHaveBeenCalledWith(true))
    expect(result.current.items).toEqual([made, OLD])
    expect(lists).toHaveLength(2)

    // 作る前に読み始めた一覧が後から届いても, 足した問題は消えない
    await lists[1]?.reply([OLD])
    expect(result.current.items).toEqual([made, OLD])

    // 足した後に読み始めた一覧に無ければ, 消された問題なので残さない
    act(() => result.current.reload())
    await lists[2]?.reply([OLD])
    expect(result.current.items).toEqual([OLD])
  })

  it('1 件を読めないときは一覧を読み直して確かめ, 一覧にも無ければ無いと渡す', async () => {
    const { result } = renderHook(() => useProjects())
    await lists[0]?.reply([OLD])
    const done = vi.fn()
    act(() => result.current.include(MADE.id, done))
    await waitFor(() => expect(lists).toHaveLength(2))
    expect(done).not.toHaveBeenCalled()
    await lists[1]?.reply([MADE, OLD])
    expect(done).toHaveBeenLastCalledWith(true)

    act(() => result.current.include('ffffffffffff', done))
    await waitFor(() => expect(lists).toHaveLength(3))
    await lists[2]?.reply([MADE, OLD])
    expect(done).toHaveBeenLastCalledWith(false)
    expect(result.current.items).toEqual([MADE, OLD])
  })
})
