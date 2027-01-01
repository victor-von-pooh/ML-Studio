import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { StrictMode } from 'react'
import type { StageAppProps } from 'ml-pathfinder-frontend'

import { SIGNED_OUT, SIGN_IN_NEEDED } from './lib/auth'
import { resetScreenNames } from './lib/names'
import { resetStudioVersion } from './lib/version'
import { OVERVIEW_TIMEOUT_MS } from './lib/overview'
import { Shell } from './Shell'
import { INSTANT_GUIDE } from './tutorial/driver'
import { CHAPTERS } from './tutorial/chapters'
import { CHAPTER0_GUIDE, CHAPTER1_GUIDE } from './tutorial/reading'
import type { StageKey } from './stages'
import screenNames from './test/screen-names.json'
import { FIRST, SECOND, THEME, openOf, openThemeOf, sourceOf, themeOf } from './test/themes'

/** 最後に描いたルートの部品の props と段階のアプリ, 作った回数, 描くと例外を出すアプリ */
const stage = vi.hoisted(() => ({
  props: null as
    | (StageAppProps & {
        part?: string | null
        onProgressChange?: () => void
        onStageChange?: (stage: StageKey, path?: string) => void
        nextStage?: StageKey | null
      })
    | null,
  app: null as string | null,
  mounts: 0,
  fail: null as string | null,
}))

/** ルートの部品の代わりに, 受け取った props を覚えて出す部品を作る */
const mockStageApp = vi.hoisted(() => async (app: string) => {
  const { useEffect } = await import('react')
  return {
    StageApp: (props: StageAppProps) => {
      if (stage.fail === app) throw new Error(`${app} の画面のエラー`)
      stage.props = props as typeof stage.props
      stage.app = app
      useEffect(() => {
        stage.mounts += 1
      }, [])
      return (
        <div>
          <p>
            {app} project: {props.project ?? '(none)'}
          </p>
          <button type="button" onClick={() => props.onProjectChange('222222222222')}>
            部品の中で開く
          </button>
          <button type="button" onClick={() => props.onProjectChange('333333333333')}>
            部品の中で作る
          </button>
          <button type="button" onClick={() => props.onProjectChange('ffffffffffff')}>
            一覧に無いものを開く
          </button>
          <button type="button" onClick={() => props.onProjectChange(null)}>
            部品の中で消す
          </button>
          <button type="button" onClick={() => props.onProjectsChange()}>
            一覧が変わった
          </button>
        </div>
      )
    },
  }
})

vi.mock('ml-pathfinder-frontend', () => mockStageApp('ML-Pathfinder'))
vi.mock('ml-fathom-frontend', () => mockStageApp('ML-Fathom'))
vi.mock('ml-createarchitecture-frontend', () => mockStageApp('ML-CreateArchitecture'))
vi.mock('ml-dashboard-frontend', () => mockStageApp('ML-Dashboard'))
vi.mock('ml-provide-frontend', () => mockStageApp('ML-Provide'))

/** 段階の進みの API の応答 (段階の鍵ごと. 無い段階は 404). 呼んだ URL も覚える */
const progress = vi.hoisted(() => ({
  replies: {} as Record<string, { status: number; body: unknown }>,
  urls: [] as string[],
  /** 問題の識別子ごとに応答を保留する間の待ち (解放すると応答する) */
  hold: {} as Record<string, Promise<void>>,
}))

/**
 * 問題のページの API (`/api/studio/problems/{識別子}`) の応答. 呼んだ URL も記録する. null なら
 * 段階の進みの応答 (progress.replies) から, 段が 1 つの問題の応答を組む (次にすることのバーが
 * この API を読むため)
 */
const studio = vi.hoisted(() => ({
  reply: null as { status: number; body: unknown } | null,
  /** 問題ごとの応答 (reply より先に使う) */
  byId: {} as Record<string, { status: number; body: unknown }>,
  /** 問題の設定の段階の問題 1 件 (`/api/problem/problems/{識別子}`) の応答 */
  single: {} as Record<string, unknown>,
  /** ホームの一覧 (`/api/studio/problems`) の応答 */
  list: { status: 200, body: { items: [] } } as { status: number; body: unknown },
  /** 答えの確定 (`POST /api/studio/problems/{識別子}/answer`) の応答 */
  confirmed: null as unknown,
  urls: [] as string[],
}))

/** 段階の進みの応答から組む, 段が 1 つの問題の問題のページの応答 */
function derivedOverview(id: string) {
  const keys = ['problem', 'data', 'model', 'train', 'infer']
  const read = (key: string) => {
    const reply = progress.replies[key]
    return reply && reply.status === 200 ? reply.body : null
  }
  return {
    id,
    name: id,
    updated_at: null,
    broken: false,
    parts: [],
    progress: Object.fromEntries(keys.map((key) => [key, read(key)])),
    part_progress: [],
    experiments: [],
    results: { items: [], more: false },
  }
}

/** 進みの API は段階ごとの応答を返し, それ以外は一覧の応答 (list) に回す fetch を作る */
function stubFetch(list: () => Promise<Response>) {
  const listMock = vi.fn(list)
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init?: RequestInit) => {
      if (init?.method === 'POST' && input.endsWith('/answer'))
        return new Response(JSON.stringify(studio.confirmed), { status: 201 })
      // --mobile の起動ではない (つないでいるスマホの欄を出さない)
      if (input === '/api/mobile-enabled')
        return new Response(JSON.stringify({ enabled: false }), { status: 200 })
      // 画面が出す名前の表 (バックエンドの screen_names と同じ中身. backend のテストが確かめる)
      if (input === '/api/studio/names')
        return new Response(JSON.stringify(screenNames), { status: 200 })
      // 動いている ML-Studio のバージョン (ホームの下に出す)
      if (input === '/api/studio/version')
        return new Response(JSON.stringify({ label: 'v0.1.0' }), { status: 200 })
      if (input === '/api/studio/problems') {
        studio.urls.push(input)
        return new Response(JSON.stringify(studio.list.body), { status: studio.list.status })
      }
      if (input.startsWith('/api/studio/')) {
        studio.urls.push(input)
        const id = input.split('/').pop() ?? ''
        const wait = progress.hold[id]
        const reply = studio.byId[id] ?? studio.reply ?? { status: 200, body: derivedOverview(id) }
        if (wait) await wait
        return new Response(JSON.stringify(reply.body), { status: reply.status })
      }
      // 問題 1 件 (ML-Studio の欄に足すために読む). 用意していない問題は 404
      const single = input.match(/^\/api\/problem\/problems\/([^/?]+)$/)
      if (single) {
        const body = studio.single[single[1] ?? '']
        return new Response(JSON.stringify(body ?? {}), { status: body ? 200 : 404 })
      }
      if (!input.includes('/progress?')) return listMock()
      progress.urls.push(input)
      const key = input.split('/')[2] ?? ''
      const wait = progress.hold[input.split('problem=')[1] ?? '']
      // 応答は保留の前に決める (保留の間に替えた応答を前の問題の応答に混ぜないため)
      const reply = progress.replies[key] ?? { status: 404, body: { detail: 'Not Found' } }
      if (wait) await wait
      // 通信の失敗 (fetch が例外で終わる)
      if (reply.status === 0) throw new TypeError('Failed to fetch')
      return new Response(JSON.stringify(reply.body), { status: reply.status })
    }),
  )
  return listMock
}

/** 一覧の API の応答 (呼ばれるたびに次の一覧を返す) */
function mockProblems(...lists: { id: string; name: string; parts?: string[] }[][]) {
  return stubFetch(async () => {
    const body = lists.length > 1 ? lists.shift() : lists[0]
    return new Response(JSON.stringify(body), { status: 200 })
  })
}

beforeEach(() => {
  stage.props = null
  stage.app = null
  stage.mounts = 0
  stage.fail = null
  progress.replies = {}
  progress.urls = []
  progress.hold = {}
  studio.reply = null
  studio.byId = {}
  studio.single = {}
  studio.list = { status: 200, body: { items: [] } }
  studio.confirmed = null
  studio.urls = []
  localStorage.clear()
  sessionStorage.clear()
  document.documentElement.classList.remove('dark')
  window.history.replaceState(null, '', '/problem')
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  resetScreenNames()
  resetStudioVersion()
  // 画面の案内の待ちを 0 にする目印は, テストが途中で落ちても後のテストに残さない
  delete (window as unknown as Record<string, unknown>)[INSTANT_GUIDE]
})

/**
 * 段階のアプリのルートの部品を画面に出すまで待つ (ルートの部品は段階ごとに分けて読み,
 * React は読み込み中の表示を少しの間保つので, 描いた後の画面を見る)
 */
async function waitForStage(app?: string) {
  await waitFor(() => {
    expect(screen.queryByRole('status')).toBeNull()
    expect(screen.getByText(new RegExp(`^${app ?? '.+'} project:`))).toBeInTheDocument()
  })
}

/** 段の名前を URL に入れた形 (段に分けた問題の 1 段目と 2 段目) */
const WEATHER = `part=${encodeURIComponent('天気')}`
const UMBRELLA = `part=${encodeURIComponent('傘が要るか')}`

/** 今の URL の段の名前 (無ければ null) */
const urlPart = () => new URLSearchParams(window.location.search).get('part')

/** ML-Studio を描き, 段階のルートの部品を出すまで待つ */
async function renderShell() {
  render(<Shell />)
  await waitForStage()
}

describe('段に分けた問題', () => {
  it('既定の名前の段は, 段の欄で番号を 2 つ並べない', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['1 段目', '傘'] }])
    studio.byId['111111111111'] = { status: 200, body: partedOverview() }
    window.history.replaceState(null, '', '/data?project=111111111111')
    await renderShell()
    const select = await screen.findByRole('combobox', { name: '段' })
    // 「1. 1 段目」だと「1.1 段目」(小数) のようにも読めるので, 名前が既定の形なら名前を付けない
    expect(
      within(select)
        .getAllByRole('option')
        .map((option) => option.textContent),
    ).toEqual(['1 段目', '2 段目「傘」'])
    expect(select).toHaveValue('1 段目')
  })

  it('問題の欄と段の欄は, 選んでいる名前の全体を title に持つ', async () => {
    mockProblems([
      { id: '111111111111', name: '3 日後に折り畳み傘を持っていくか', parts: ['1 段目', '傘'] },
    ])
    studio.byId['111111111111'] = { status: 200, body: partedOverview() }
    window.history.replaceState(null, '', '/data?project=111111111111')
    await renderShell()
    const select = await screen.findByRole('combobox', { name: '段' })
    expect(select).toHaveAttribute('title', '1 段目')
    fireEvent.change(select, { target: { value: '傘' } })
    await waitFor(() => expect(select).toHaveAttribute('title', '2 段目「傘」'))
    expect(screen.getByRole('combobox', { name: '問題' })).toHaveAttribute(
      'title',
      '3 日後に折り畳み傘を持っていくか',
    )
  })

  it('段の欄を出し, 選んだ段を部品と進捗に渡す', async () => {
    mockProblems([
      { id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] },
      { id: '222222222222', name: '解約', parts: [] },
    ])
    // 1 段目は全て済み, 2 段目はデータの分析が未着手
    studio.byId['111111111111'] = { status: 200, body: partedOverview() }
    window.history.replaceState(null, '', `/data?project=111111111111&${WEATHER}`)
    await renderShell()
    const dataLink = () =>
      within(screen.getByRole('navigation', { name: '段階' })).getByRole('link', {
        name: /^データの分析/,
      })

    // 最初は 1 段目. 部品に段の名前を渡し, 段階の並びは 1 段目の進みを出す
    const select = await screen.findByRole('combobox', { name: '段' })
    expect(select).toHaveValue('天気')
    // 選択肢は「<段の順> 段目「<段の名前>」」. 値は段の名前のまま
    expect(
      within(select)
        .getAllByRole('option')
        .map((option) => option.textContent),
    ).toEqual(['1 段目「天気」', '2 段目「傘が要るか」'])
    await waitFor(() => expect(stage.props?.part).toBe('天気'))
    await waitFor(() => expect(dataLink()).toHaveAttribute('data-state', 'done'))

    // 段を替えると, 履歴を増やして URL の段を替え, 部品を作り直す. 部品に渡す段も, 段階の並びが出す段も
    // 替わる. 段ごとの進みは問題の値に全てあるので, 段を替えても読み直さない
    const mounts = stage.mounts
    const reads = studio.urls.length
    const entries = window.history.length
    fireEvent.change(select, { target: { value: '傘が要るか' } })
    expect(window.location.search).toBe(`?project=111111111111&${UMBRELLA}`)
    expect(window.history.length).toBe(entries + 1)
    await waitFor(() => expect(stage.props?.part).toBe('傘が要るか'))
    expect(stage.mounts).toBe(mounts + 1)
    await waitFor(() => expect(dataLink()).toHaveAttribute('data-state', 'none'))
    expect(studio.urls).toHaveLength(reads)
    // 段階ごとの進みの API は読まない (問題の値に同じ進みがあり, 2 度読まないため)
    expect(progress.urls).toEqual([])

    // 段が 1 つの問題では段の欄を出さず, 段を渡さない
    fireEvent.change(screen.getByRole('combobox', { name: '問題' }), {
      target: { value: '222222222222' },
    })
    await waitFor(() => expect(stage.props?.project).toBe('222222222222'))
    expect(screen.queryByRole('combobox', { name: '段' })).toBeNull()
    expect(stage.props?.part).toBeNull()
    // 段は問題ごとなので, 別の問題へ移ると URL から段を外す
    expect(urlPart()).toBeNull()
    await waitFor(() => expect(studio.urls).toContain('/api/studio/problems/222222222222'))
    expect(progress.urls).toEqual([])
  })

  it('選んだ段を URL に入れ, 開き直しても新しいタブでも同じ段で開く', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.byId['111111111111'] = { status: 200, body: partedOverview() }
    window.history.replaceState(null, '', `/data?project=111111111111&${WEATHER}`)
    const { unmount } = render(<Shell />)
    await waitForStage()
    fireEvent.change(await screen.findByRole('combobox', { name: '段' }), {
      target: { value: '傘が要るか' },
    })
    await waitFor(() => expect(stage.props?.part).toBe('傘が要るか'))
    expect(urlPart()).toBe('傘が要るか')
    // 段をタブの外に残さない
    expect(sessionStorage.length).toBe(0)

    // 開き直すと, URL の段で開く
    unmount()
    await renderShell()
    expect(await screen.findByRole('combobox', { name: '段' })).toHaveValue('傘が要るか')
    await waitFor(() => expect(stage.props?.part).toBe('傘が要るか'))
    cleanup()

    // 新しいタブで, 次にすること (2 段目) と違う段の URL を開いても, URL の段で開く
    window.history.replaceState(null, '', `/data?project=111111111111&${WEATHER}`)
    await renderShell()
    expect(await screen.findByRole('combobox', { name: '段' })).toHaveValue('天気')
    await waitFor(() => expect(stage.props?.part).toBe('天気'))
    expect(urlPart()).toBe('天気')
  })

  it('段階の並び, 問題のページ, 次にすることのリンクは, 新しいタブでも同じ段で開くよう URL に段を入れる', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.byId['111111111111'] = { status: 200, body: partedOverview() }
    window.history.replaceState(null, '', `/train?project=111111111111&${WEATHER}`)
    await renderShell()
    const nav = screen.getByRole('navigation', { name: '段階' })
    expect(within(nav).getByRole('link', { name: /^データの分析/ })).toHaveAttribute(
      'href',
      `/data?project=111111111111&${WEATHER}`,
    )
    expect(screen.getByRole('link', { name: '問題のページ' })).toHaveAttribute(
      'href',
      `/overview?project=111111111111&${WEATHER}`,
    )
    // 次にすることのボタンは行き先の段 (2 段目) を入れる
    const next = await within(
      await screen.findByRole('region', { name: '次にすること' }),
    ).findByRole('link', {
      name: '2 段目「傘が要るか」で、データの分析の段階を開いて、データセットを書き出す',
    })
    expect(next).toHaveAttribute('href', `/data/datasets?project=111111111111&${UMBRELLA}`)
  })

  it('URL に段が無いときは次にすることの段で開き, 決めるまで段階の画面を出さない', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.byId['111111111111'] = { status: 200, body: partedOverview() }
    let release = () => {}
    progress.hold['111111111111'] = new Promise<void>((resolve) => {
      release = resolve
    })
    window.history.replaceState(null, '', '/data?project=111111111111')
    const entries = window.history.length
    render(<Shell />)
    // 次にすることを読むまでは, 違う段の部品を作らない
    expect(await screen.findByRole('combobox', { name: '段' })).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('段階の画面を読み込んでいます。')
    expect(stage.props).toBeNull()
    act(() => release())
    // 次にすることは 2 段目のデータの分析なので, 2 段目で開き, 履歴を増やさずに URL に段を入れる
    await waitForStage('ML-Fathom')
    expect(stage.props?.part).toBe('傘が要るか')
    // 作った回数は描いた後の effect で数えるので待つ
    await waitFor(() => expect(stage.mounts).toBe(1))
    expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('傘が要るか')
    await waitFor(() => expect(urlPart()).toBe('傘が要るか'))
    expect(window.history.length).toBe(entries)
  })

  it('URL の段が問題に無ければ置き換え, 戻ると進むで同じ置き換えを繰り返さない', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.byId['111111111111'] = { status: 200, body: partedOverview() }
    window.history.replaceState(null, '', `/train?project=111111111111&${WEATHER}`)
    window.history.pushState(
      null,
      '',
      `/data?project=111111111111&part=${encodeURIComponent('消した段')}`,
    )
    const entries = window.history.length
    await renderShell()
    // 消した段の名前は, 次にすることの段 (2 段目) に, 履歴を増やさずに置き換える
    await waitFor(() => expect(urlPart()).toBe('傘が要るか'))
    expect(window.location.pathname).toBe('/data')
    expect(window.history.length).toBe(entries)
    expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('傘が要るか')

    // 戻ると前の履歴 (1 段目の学習・評価) に着き, その段のまま開く
    window.history.back()
    await waitFor(() => expect(window.location.pathname).toBe('/train'))
    await waitFor(() => expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('天気'))
    expect(urlPart()).toBe('天気')
    // 進むと置き換えた URL に着く (消した段の URL に戻って, もう一度置き換えることはない)
    window.history.forward()
    await waitFor(() => expect(window.location.pathname).toBe('/data'))
    expect(urlPart()).toBe('傘が要るか')
    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('傘が要るか'),
    )
    expect(window.history.length).toBe(entries)
  })

  it('段が 1 つの問題では URL から段を外す', async () => {
    mockProblems([{ id: '111111111111', name: '解約', parts: [] }])
    window.history.replaceState(null, '', `/data?project=111111111111&${WEATHER}`)
    await renderShell()
    await waitFor(() => expect(urlPart()).toBeNull())
    expect(window.location.search).toBe('?project=111111111111')
    expect(stage.props?.part).toBeNull()
  })

  it('段のある URL で問題を替えると, 前の問題の段を URL から外す', async () => {
    mockProblems([
      { id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] },
      { id: '333333333333', name: '服', parts: ['気温', '服'] },
    ])
    studio.byId['111111111111'] = { status: 200, body: partedOverview() }
    window.history.replaceState(null, '', `/data?project=111111111111&${UMBRELLA}`)
    await renderShell()
    await waitFor(() => expect(stage.props?.part).toBe('傘が要るか'))
    fireEvent.change(screen.getByRole('combobox', { name: '問題' }), {
      target: { value: '333333333333' },
    })
    // 前の問題の段の名前は, 次の問題に持ち込まない
    expect(urlPart()).not.toBe('傘が要るか')
    await waitFor(() => expect(stage.props?.project).toBe('333333333333'))
    await waitFor(() => expect(urlPart()).toBe('気温'))
    expect(stage.props?.part).toBe('気温')
  })

  it('URL に段が無く次にすることを読めない (500) ときは, 読み込み中で止まらず 1 段目で開く', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.byId['111111111111'] = { status: 500, body: { detail: 'Internal Server Error' } }
    window.history.replaceState(null, '', '/data?project=111111111111')
    await renderShell()
    expect(stage.props?.part).toBe('天気')
    expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('天気')
    await waitFor(() => expect(urlPart()).toBe('天気'))
  })

  it('URL に段が無く次にすることの応答が来ないときは, 時間を過ぎたら 1 段目で開く', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
      studio.byId['111111111111'] = { status: 200, body: partedOverview() }
      // 問題の値の応答を返さない
      progress.hold['111111111111'] = new Promise<void>(() => {})
      window.history.replaceState(null, '', '/data?project=111111111111')
      render(<Shell />)
      expect(await screen.findByRole('combobox', { name: '段' })).toBeInTheDocument()
      expect(screen.getByRole('status')).toHaveTextContent('段階の画面を読み込んでいます。')
      expect(stage.props).toBeNull()
      // 問題の値を読み始めてから (時間の制限のタイマーを置いてから) 時間を進める. 読み始めるのは問題の
      // 一覧を読んだ後なので, 先に進めるとタイマーより前に時間が過ぎ, 制限が効かない
      await waitFor(() => expect(studio.urls).toContain('/api/studio/problems/111111111111'))
      act(() => {
        vi.advanceTimersByTime(OVERVIEW_TIMEOUT_MS)
      })
      await waitForStage('ML-Fathom')
      expect(stage.props?.part).toBe('天気')
      await waitFor(() => expect(urlPart()).toBe('天気'))
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('ML-Studio の画面', () => {
  it('/problem は問題の設定の根の部品に頭と ML-Studio の値を渡す', async () => {
    mockProblems([])
    await renderShell()
    expect(window.location.pathname).toBe('/problem')
    expect(stage.props).toMatchObject({
      basename: '/problem',
      apiBase: '/api/problem',
      project: null,
      embedded: true,
    })
    await waitFor(() =>
      expect(fetch).toHaveBeenCalledWith('/api/problem/problems', expect.anything()),
    )
  })

  it('段階の並びは 5 つの段階を出し, どれも押せる', async () => {
    mockProblems([])
    await renderShell()
    const nav = screen.getByRole('navigation', { name: '段階' })
    expect(within(nav).getAllByRole('link')).toHaveLength(5)
    const current = screen.getByRole('link', { name: '問題の設定' })
    expect(current).toHaveAttribute('aria-current', 'step')
    expect(screen.getByRole('link', { name: 'データの分析' })).toHaveAttribute('href', '/data')
    expect(screen.getByRole('link', { name: 'モデルの作成・選定' })).toHaveAttribute(
      'href',
      '/model',
    )
    expect(screen.getByRole('link', { name: '学習・評価' })).toHaveAttribute('href', '/train')
    expect(screen.getByRole('link', { name: '推論' })).toHaveAttribute('href', '/infer')
  })

  it('モデルの作成・選定を押すと, 選んだ問題を引き継いで ML-CreateArchitecture の根の部品を出す', async () => {
    localStorage.setItem('studio-project', '111111111111')
    mockProblems([
      { id: '111111111111', name: '需要' },
      { id: '222222222222', name: '解約' },
    ])
    await renderShell()
    fireEvent.click(screen.getByRole('link', { name: 'モデルの作成・選定' }))
    expect(window.location.pathname).toBe('/model')
    await waitForStage('ML-CreateArchitecture')
    expect(screen.getByRole('link', { name: 'モデルの作成・選定' })).toHaveAttribute(
      'aria-current',
      'step',
    )
    expect(stage.app).toBe('ML-CreateArchitecture')
    expect(stage.props).toMatchObject({
      basename: '/model',
      apiBase: '/api/model',
      project: '111111111111',
      embedded: true,
    })

    // 部品の onProjectChange で ML-Studio の選びを替える
    await screen.findByRole('option', { name: '需要' })
    fireEvent.click(screen.getByRole('button', { name: '部品の中で開く' }))
    expect(stage.props?.project).toBe('222222222222')
    expect(localStorage.getItem('studio-project')).toBe('222222222222')
  })

  it('部品が段階と行き先を渡すと, その段階の中の行き先を開く. 段階の外を指す行き先は段階の頭を開く', async () => {
    localStorage.setItem('studio-project', '111111111111')
    mockProblems([{ id: '111111111111', name: '需要' }])
    await renderShell()
    fireEvent.click(screen.getByRole('link', { name: 'モデルの作成・選定' }))
    await waitForStage('ML-CreateArchitecture')

    // 戻るボタンが答える問いの節を指す (モデルの作成・選定の段階の前提が不足のとき)
    act(() => stage.props?.onStageChange?.('problem', '/problems/111111111111?section=5'))
    await waitForStage('ML-Pathfinder')
    expect(window.location.pathname).toBe('/problem/problems/111111111111')
    expect(new URLSearchParams(window.location.search).get('section')).toBe('5')

    fireEvent.click(screen.getByRole('link', { name: 'モデルの作成・選定' }))
    await waitForStage('ML-CreateArchitecture')
    act(() => stage.props?.onStageChange?.('problem', '/../train'))
    await waitForStage('ML-Pathfinder')
    expect(window.location.pathname).toBe('/problem')
  })

  it('学習・評価を押すと, 選んだ問題を引き継いで ML-Dashboard の根の部品を出す', async () => {
    localStorage.setItem('studio-project', '111111111111')
    mockProblems([
      { id: '111111111111', name: '需要' },
      { id: '222222222222', name: '解約' },
    ])
    await renderShell()
    fireEvent.click(screen.getByRole('link', { name: '学習・評価' }))
    expect(window.location.pathname).toBe('/train')
    await waitForStage('ML-Dashboard')
    expect(screen.getByRole('link', { name: '学習・評価' })).toHaveAttribute('aria-current', 'step')
    expect(stage.props).toMatchObject({
      basename: '/train',
      apiBase: '/api/train',
      project: '111111111111',
      embedded: true,
    })

    // 部品の onProjectChange で ML-Studio の選びを替える
    await screen.findByRole('option', { name: '需要' })
    fireEvent.click(screen.getByRole('button', { name: '部品の中で開く' }))
    expect(stage.props?.project).toBe('222222222222')
    expect(localStorage.getItem('studio-project')).toBe('222222222222')
  })

  it('データの分析を押すと, 選んだ問題を引き継いで ML-Fathom の根の部品を出す', async () => {
    localStorage.setItem('studio-project', '111111111111')
    mockProblems([
      { id: '111111111111', name: '需要' },
      { id: '222222222222', name: '解約' },
    ])
    await renderShell()
    expect(stage.app).toBe('ML-Pathfinder')
    const length = window.history.length
    fireEvent.click(screen.getByRole('link', { name: 'データの分析' }))
    expect(window.location.pathname).toBe('/data')
    await waitForStage('ML-Fathom')
    expect(window.history.length).toBe(length + 1)
    expect(screen.getByRole('link', { name: 'データの分析' })).toHaveAttribute(
      'aria-current',
      'step',
    )
    expect(stage.app).toBe('ML-Fathom')
    expect(stage.props).toMatchObject({
      basename: '/data',
      apiBase: '/api/data',
      project: '111111111111',
      embedded: true,
    })

    // 部品の onProjectChange で ML-Studio の選びを替える
    await screen.findByRole('option', { name: '需要' })
    fireEvent.click(screen.getByRole('button', { name: '部品の中で開く' }))
    expect(stage.props?.project).toBe('222222222222')
    expect(localStorage.getItem('studio-project')).toBe('222222222222')

    // 戻ると問題の設定の段階を作り直す
    act(() => {
      window.history.back()
    })
    await waitForStage('ML-Pathfinder')
    expect(window.location.pathname).toBe('/problem')
  })

  it('/data で開くと, データの分析の段階から始める', async () => {
    mockProblems([])
    window.history.replaceState(null, '', '/data/sources/s1')
    await renderShell()
    expect(window.location.pathname).toBe('/data/sources/s1')
    expect(stage.app).toBe('ML-Fathom')
    expect(stage.props?.basename).toBe('/data')
  })

  it('/model で開くと, モデルの作成・選定の段階から始める', async () => {
    mockProblems([])
    window.history.replaceState(null, '', '/model')
    await renderShell()
    expect(window.location.pathname).toBe('/model')
    expect(stage.app).toBe('ML-CreateArchitecture')
    expect(stage.props?.basename).toBe('/model')
    expect(stage.props?.apiBase).toBe('/api/model')
  })

  it('推論を押すと, 選んだ問題を引き継いで ML-Provide の根の部品を出す', async () => {
    localStorage.setItem('studio-project', '111111111111')
    mockProblems([
      { id: '111111111111', name: '需要' },
      { id: '222222222222', name: '解約' },
    ])
    await renderShell()
    fireEvent.click(screen.getByRole('link', { name: '推論' }))
    expect(window.location.pathname).toBe('/infer')
    await waitForStage('ML-Provide')
    expect(screen.getByRole('link', { name: '推論' })).toHaveAttribute('aria-current', 'step')
    expect(stage.props).toMatchObject({
      basename: '/infer',
      apiBase: '/api/infer',
      project: '111111111111',
      embedded: true,
    })

    // 部品の onProjectChange で ML-Studio の選びを替える
    await screen.findByRole('option', { name: '需要' })
    fireEvent.click(screen.getByRole('button', { name: '部品の中で開く' }))
    expect(stage.props?.project).toBe('222222222222')
    expect(localStorage.getItem('studio-project')).toBe('222222222222')
  })

  it('/infer の下で開くと, 推論の段階から始める', async () => {
    mockProblems([])
    window.history.replaceState(null, '', '/infer/results/x')
    await renderShell()
    expect(window.location.pathname).toBe('/infer/results/x')
    expect(stage.app).toBe('ML-Provide')
    expect(stage.props?.basename).toBe('/infer')
    expect(stage.props?.apiBase).toBe('/api/infer')
  })

  it('/train の下で開くと, 学習・評価の段階から始める', async () => {
    mockProblems([])
    window.history.replaceState(null, '', '/train/projects/x')
    await renderShell()
    expect(window.location.pathname).toBe('/train/projects/x')
    expect(stage.app).toBe('ML-Dashboard')
    expect(stage.props?.basename).toBe('/train')
    expect(stage.props?.apiBase).toBe('/api/train')
  })

  it('問題の欄で選ぶと部品に渡し, localStorage に残す', async () => {
    mockProblems([
      { id: '111111111111', name: '需要' },
      { id: '222222222222', name: '解約' },
    ])
    await renderShell()
    const select = screen.getByLabelText('問題')
    await screen.findByRole('option', { name: '解約' })
    fireEvent.change(select, { target: { value: '222222222222' } })
    expect(stage.props?.project).toBe('222222222222')
    expect(localStorage.getItem('studio-project')).toBe('222222222222')

    // 選んでいない形に戻す (選ばない選択肢は「-」)
    expect(within(select).getByRole('option', { name: '-' })).toHaveAttribute('value', '')
    fireEvent.change(select, { target: { value: '' } })
    expect(select).toHaveValue('')
    expect(stage.props?.project).toBeNull()
    expect(localStorage.getItem('studio-project')).toBeNull()
  })

  it('残した選びで始め, 部品の onProjectChange で ML-Studio の選びを替える', async () => {
    localStorage.setItem('studio-project', '111111111111')
    mockProblems([
      { id: '111111111111', name: '需要' },
      { id: '222222222222', name: '解約' },
    ])
    await renderShell()
    expect(stage.props?.project).toBe('111111111111')
    await screen.findByRole('option', { name: '解約' })

    fireEvent.click(screen.getByRole('button', { name: '部品の中で開く' }))
    expect(stage.props?.project).toBe('222222222222')
    expect(screen.getByLabelText('問題')).toHaveValue('222222222222')
    expect(localStorage.getItem('studio-project')).toBe('222222222222')
  })

  it('部品が知らせた値が一覧に無いときは, 一覧を読み直しても無ければ採らずに今の値を保つ', async () => {
    localStorage.setItem('studio-project', '111111111111')
    const fetchMock = mockProblems([{ id: '111111111111', name: '需要' }])
    await renderShell()
    await screen.findByRole('option', { name: '需要' })
    expect(fetchMock).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('button', { name: '一覧に無いものを開く' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
    expect(stage.props?.project).toBe('111111111111')
    expect(screen.getByLabelText('問題')).toHaveValue('111111111111')
    expect(localStorage.getItem('studio-project')).toBe('111111111111')
    expect(screen.queryByRole('option', { name: /ffffffffffff/ })).toBeNull()
  })

  it('部品が新しく作った問題は, 一覧の読み直しより先に知らせが届いても, 読み直した後で採る', async () => {
    localStorage.setItem('studio-project', '111111111111')
    const fetchMock = mockProblems(
      [{ id: '111111111111', name: '需要' }],
      [
        { id: '111111111111', name: '需要' },
        { id: '333333333333', name: '新しい問題' },
      ],
    )
    await renderShell()
    await screen.findByRole('option', { name: '需要' })

    // 一覧が変わった知らせより先に, 作った問題を開いた知らせが届く
    fireEvent.click(screen.getByRole('button', { name: '部品の中で作る' }))
    expect(stage.props?.project).toBe('111111111111')
    fireEvent.click(screen.getByRole('button', { name: '一覧が変わった' }))
    // ML-Studio の欄と localStorage は選びを採った後の描画の副作用で替わるので, まとめて待つ
    await waitFor(() => {
      expect(stage.props?.project).toBe('333333333333')
      expect(screen.getByLabelText('問題')).toHaveValue('333333333333')
      expect(localStorage.getItem('studio-project')).toBe('333333333333')
    })
    expect(fetchMock).toHaveBeenCalledTimes(3)
  })

  it('部品が新しく作った問題は, 一覧の読み直しが終わる前に欄に出して選ぶ', async () => {
    localStorage.setItem('studio-project', '111111111111')
    let calls = 0
    stubFetch(async () => {
      calls += 1
      // 2 度目からの読み直しは終わらない
      if (calls > 1) await new Promise(() => {})
      return new Response(JSON.stringify([{ id: '111111111111', name: '需要' }]), { status: 200 })
    })
    studio.single['333333333333'] = { id: '333333333333', name: '新しい問題', parts: [] }
    await renderShell()
    await screen.findByRole('option', { name: '需要' })

    fireEvent.click(screen.getByRole('button', { name: '一覧が変わった' }))
    fireEvent.click(screen.getByRole('button', { name: '部品の中で作る' }))
    expect(await screen.findByRole('option', { name: '新しい問題' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByLabelText('問題')).toHaveValue('333333333333'))
    expect(stage.props?.project).toBe('333333333333')
    expect(calls).toBe(2)
  })

  it('部品が知らせた null (消した問題) は採る', async () => {
    localStorage.setItem('studio-project', '111111111111')
    mockProblems([{ id: '111111111111', name: '需要' }])
    await renderShell()
    await screen.findByRole('option', { name: '需要' })
    fireEvent.click(screen.getByRole('button', { name: '部品の中で消す' }))
    expect(stage.props?.project).toBeNull()
    expect(screen.getByLabelText('問題')).toHaveValue('')
    expect(localStorage.getItem('studio-project')).toBeNull()
  })

  it('一覧の読み直しの間に別の選びが入ったら, 前の知らせを採らない', async () => {
    localStorage.setItem('studio-project', '111111111111')
    // 2 度目の読み直し (知らせを確かめる読み直し) の応答を止めておく
    const lists = [
      [
        { id: '111111111111', name: '需要' },
        { id: '222222222222', name: '解約' },
      ],
      [
        { id: '111111111111', name: '需要' },
        { id: '222222222222', name: '解約' },
        { id: '333333333333', name: '新しい問題' },
      ],
    ]
    let release = () => {}
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    let calls = 0
    stubFetch(async () => {
      calls += 1
      const body = lists[Math.min(calls, 2) - 1]
      if (calls === 2) await held
      return new Response(JSON.stringify(body), { status: 200 })
    })
    await renderShell()
    await screen.findByRole('option', { name: '解約' })

    fireEvent.click(screen.getByRole('button', { name: '部品の中で作る' }))
    await waitFor(() => expect(calls).toBe(2))
    fireEvent.change(screen.getByLabelText('問題'), { target: { value: '222222222222' } })
    expect(stage.props?.project).toBe('222222222222')

    await act(async () => {
      release()
      await held
    })
    await screen.findByRole('option', { name: '新しい問題' })
    expect(stage.props?.project).toBe('222222222222')
    expect(localStorage.getItem('studio-project')).toBe('222222222222')
  })

  it('部品の onProjectsChange で一覧を読み直す', async () => {
    const fetchMock = mockProblems([], [{ id: '333333333333', name: '新しい問題' }])
    await renderShell()
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    fireEvent.click(screen.getByRole('button', { name: '一覧が変わった' }))
    expect(await screen.findByRole('option', { name: '新しい問題' })).toBeInTheDocument()
  })

  it('一覧が 401 のときは, 欄にまだ入っていないことを短く出す', async () => {
    stubFetch(async () => new Response('{}', { status: 401 }))
    await renderShell()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(SIGNED_OUT)
    // 開く URL を知らせる長い文は本文の欄だけに出す
    expect(alert).not.toHaveTextContent('make serve')
  })

  it('一覧が 401 以外で読めないときは, ステータスコードと開き直すことを欄に出す', async () => {
    stubFetch(async () => new Response('{}', { status: 500 }))
    await renderShell()
    expect(await screen.findByRole('alert')).toHaveTextContent(
      '問題の一覧を読めません (500)。画面を開き直してください。',
    )
  })

  it('段階を押し直すと履歴を増やさずに頭に戻して部品を作り直す', async () => {
    mockProblems([])
    window.history.replaceState(null, '', '/problem/problems/111111111111')
    await renderShell()
    const mounts = stage.mounts
    const length = window.history.length
    fireEvent.click(screen.getByRole('link', { name: '問題の設定' }))
    expect(window.location.pathname).toBe('/problem')
    expect(window.history.length).toBe(length)
    await waitFor(() => expect(stage.mounts).toBe(mounts + 1))

    // 修飾キー付きで押したときはブラウザに任せる
    fireEvent.click(screen.getByRole('link', { name: '問題の設定' }), { ctrlKey: true })
    expect(stage.mounts).toBe(mounts + 1)
  })

  it('戻ると進むで, 段階の中の移動では作り直さず, ML-Studio が経路を置き換えたときは作り直す', async () => {
    mockProblems([])
    await renderShell()
    const mounts = stage.mounts

    // 段階の中の経路 (部品のルーターが読む)
    act(() => {
      window.history.pushState(null, '', '/problem/problems/111111111111')
      window.dispatchEvent(new PopStateEvent('popstate'))
    })
    expect(stage.mounts).toBe(mounts)

    // 段階に合わない経路に戻ると, ホームに置き換えて段階の画面を外す
    act(() => {
      window.history.pushState(null, '', '/unknown')
      window.dispatchEvent(new PopStateEvent('popstate'))
    })
    expect(window.location.pathname).toBe('/')
    expect(await screen.findByRole('heading', { name: 'ML-Studio へようこそ' })).toBeInTheDocument()
    expect(screen.queryByText(/^ML-Pathfinder project:/)).toBeNull()

    // 戻ると, 段階の画面を作り直す
    act(() => window.history.back())
    await waitForStage('ML-Pathfinder')
    expect(stage.mounts).toBe(mounts + 1)
  })

  it('一覧に無い選びも欄に出す', async () => {
    localStorage.setItem('studio-project', 'eeeeeeeeeeee')
    mockProblems([{ id: '111111111111', name: '需要' }])
    await renderShell()
    expect(
      await screen.findByRole('option', { name: 'eeeeeeeeeeee (一覧に無い)' }),
    ).toBeInTheDocument()
    expect(screen.getByLabelText('問題')).toHaveValue('eeeeeeeeeeee')
  })

  it('段階の画面を読む間は, ML-Studio の上部のバーを出したまま段階の場所に読み込み中と出す', async () => {
    mockProblems([])
    // 前のテストで読んだルートの部品を覚えていない ML-Studio を読み直す
    vi.resetModules()
    const { Shell: FreshShell } = await import('./Shell')
    render(<FreshShell />)
    expect(screen.getByRole('navigation', { name: '段階' })).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('段階の画面を読み込んでいます')
    await waitForStage('ML-Pathfinder')
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('段階の画面を出せないときは, ML-Studio の上部のバーを残して理由を出し, 別の段階に移ると出し直す', async () => {
    // React と境界が出すエラーの記録を抑える
    vi.spyOn(console, 'error').mockImplementation(() => {})
    mockProblems([])
    stage.fail = 'ML-Fathom'
    window.history.replaceState(null, '', '/data')
    render(<Shell />)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('段階の画面を出せません')
    expect(alert).toHaveTextContent('ML-Fathom の画面のエラー')
    expect(screen.getByRole('button', { name: '再読み込み' })).toBeInTheDocument()
    expect(screen.getByLabelText('問題')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('link', { name: '問題の設定' }))
    await waitForStage('ML-Pathfinder')
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('段階の画面を読めないときも, ML-Studio の上部のバーを残して理由を出す', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    mockProblems([])
    window.history.replaceState(null, '', '/data')
    // データの分析の段階の画面を読めない ML-Studio を読み直す
    vi.resetModules()
    vi.doMock('ml-fathom-frontend', () => Promise.reject(new Error('チャンクを読めない')))
    try {
      const { Shell: FreshShell } = await import('./Shell')
      render(<FreshShell />)
      const alert = await screen.findByRole('alert')
      expect(alert).toHaveTextContent('段階の画面を出せません')
      // (理由の文は vitest が包むので, 出せないことだけを見る)
      expect(screen.getByRole('navigation', { name: '段階' })).toBeInTheDocument()
    } finally {
      vi.doMock('ml-fathom-frontend', () => mockStageApp('ML-Fathom'))
    }
  })

  it('ライトモードとダークモードの切り替えは html の dark と localStorage の theme に置く', async () => {
    mockProblems([])
    await renderShell()
    fireEvent.click(screen.getByRole('button', { name: 'ダークモードにする' }))
    expect(document.documentElement).toHaveClass('dark')
    expect(localStorage.getItem('theme')).toBe('dark')
    fireEvent.click(screen.getByRole('button', { name: 'ライトモードにする' }))
    expect(document.documentElement).not.toHaveClass('dark')
    expect(localStorage.getItem('theme')).toBe('light')
  })

  describe('段階の状態の表示', () => {
    /** 5 つの段階の応答を決める */
    function reply(states: Record<string, [string, string]>) {
      for (const [key, [state, summary]] of Object.entries(states))
        progress.replies[key] = { status: 200, body: { state, summary, back: null } }
    }
    const projects = [{ id: '111111111111', name: '需要' }]

    it('状態ごとの表示を名前に含め, 短い文を結ぶ', async () => {
      localStorage.setItem('studio-project', '111111111111')
      reply({
        problem: ['done', '問題を仕上げました'],
        data: ['stale', '問題の答えが変わりました'],
        model: ['blocked', 'データセットがありません'],
        train: ['running', '学習が動いています'],
        infer: ['none', '推論パッケージがありません'],
      })
      mockProblems(projects)
      await renderShell()
      const link = (name: RegExp) => screen.findByRole('link', { name })
      expect(await link(/^問題の設定 \(済み\)$/)).toBeInTheDocument()
      // 最初の古い段階が次にする段階 (未着手の推論より前)
      const data = await link(/^データの分析 \(古い、次にする段階\)$/)
      expect(data).toHaveAccessibleDescription('問題の答えが変わりました')
      expect(await link(/^モデルの作成・選定 \(前提が不足\)$/)).toBeInTheDocument()
      expect(await link(/^学習・評価 \(実行中\)$/)).toBeInTheDocument()
      expect(await link(/^推論 \(未着手\)$/)).toBeInTheDocument()
      // 状態の短い文は常には出さず, ホバーで見える title に持つ (読み上げはリンクの説明で読む)
      const summary = screen.getByTestId('stage-summary-data')
      expect(summary).not.toBeVisible()
      expect(summary).toHaveTextContent('問題の答えが変わりました')
      expect(data).toHaveAttribute('title', '問題の答えが変わりました')
      // 状態は点の色だけに頼らず, 名前の文字で伝える (点は読み上げから外す)
      expect(screen.getByTestId('stage-dot-data')).toHaveAttribute('aria-hidden', 'true')
      // 点は状態ごとに形を変える (色の差が見えなくても見分けられるように)
      const dot = (key: string) => screen.getByTestId(`stage-dot-${key}`)
      expect(dot('problem')).toHaveAttribute('data-dot', 'done')
      // 済みは灰の地に緑のチェック (緑の塗りの地はボタンだけに使う)
      expect(dot('problem')).toHaveClass('bg-[#424a53]', 'text-[#4ac26b]')
      expect(dot('problem')).not.toHaveClass('bg-[#4ac26b]')
      // 古いは黄の三角に「!」(色だけでなく形でも分ける). 前提が不足は失敗でないので, 未着手と同じ灰の枠に番号
      // (赤は失敗だけに使う)
      expect(dot('data')).toHaveAttribute('data-dot', 'stale')
      expect(dot('data')).toHaveAttribute('data-shape', 'triangle')
      expect(dot('data')).toHaveTextContent('!')
      expect(dot('model')).toHaveAttribute('data-dot', 'blocked')
      expect(dot('model')).toHaveAttribute('data-shape', 'circle')
      expect(dot('model')).toHaveTextContent(/^3$/)
      expect(dot('model')).toHaveClass('border-2', 'border-[#8c959f]', 'rounded-full')
      expect(dot('model').className).not.toContain('ff8182')
      expect(dot('train')).toHaveAttribute('data-dot', 'running')
      expect(dot('train')).toHaveClass('border-[#54aeff]')
      expect(dot('infer')).toHaveAttribute('data-dot', 'none')
      expect(dot('infer')).toHaveClass('border-2')
      expect(dot('infer')).not.toHaveClass('border-dashed')
      // 済みはチェックの絵, 済みでない丸は段階の番号を出す (順に進むものと読めるように)
      expect(dot('problem').querySelector('svg')).not.toBeNull()
      expect(dot('train')).toHaveTextContent(/^4$/)
      expect(dot('infer')).toHaveTextContent(/^5$/)
      // 形の class は前提が不足と未着手のほかは全て違う (前提が不足と未着手は同じ灰の枠で, 文字で見分ける)
      expect(
        new Set(['problem', 'data', 'model', 'train', 'infer'].map((k) => dot(k).className)).size,
      ).toBe(4)
      expect(dot('model').className).toBe(dot('infer').className)
      // 今の段階 (問題の設定) は状態の文字を見える形でも出す. 読み上げは名前の文字で読むので外す
      const current = screen.getByTestId('stage-current-state')
      expect(current).toHaveTextContent('済み')
      expect(current).toHaveAttribute('aria-hidden', 'true')
      // 段階の並びの進みは, 次にすることのバーと同じ問題の値から出す
      expect(studio.urls).toContain('/api/studio/problems/111111111111')
      expect(progress.urls).toEqual([])
    })

    it('不要の段階は薄く出し, 次にする段階に選ばず押せる', async () => {
      localStorage.setItem('studio-project', '111111111111')
      reply({
        problem: ['done', ''],
        data: ['done', ''],
        model: ['skip', 'モデルの定義は必要ありません'],
        train: ['none', ''],
        infer: ['none', ''],
      })
      mockProblems(projects)
      await renderShell()
      const skip = await screen.findByRole('link', { name: /^モデルの作成・選定 \(不要\)$/ })
      expect(skip).toHaveAttribute('data-state', 'skip')
      expect(skip).toHaveClass('text-[#8c959f]')
      expect(screen.getByTestId('stage-dot-model')).toHaveAttribute('data-dot', 'skip')
      expect(screen.getByTestId('stage-dot-model')).toHaveClass('border-dashed')
      expect(skip).not.toHaveAttribute('data-next')
      expect(skip).toHaveAttribute('href', '/model?project=111111111111')
      // 最初の「未着手」は学習・評価で, 次の推論は選ばない
      expect(
        await screen.findByRole('link', { name: /^学習・評価 \(未着手、次にする段階\)$/ }),
      ).toHaveAttribute('data-next', 'true')
      expect(screen.getByRole('link', { name: /^推論 \(未着手\)$/ })).not.toHaveAttribute(
        'data-next',
      )
    })

    it('古い段階より後ろの済みの段階は薄く出し, 古いかもしれないと並びの下に添える', async () => {
      localStorage.setItem('studio-project', '111111111111')
      reply({
        problem: ['done', ''],
        data: ['stale', '問題の答えが変わりました'],
        model: ['done', '定義を保存しました'],
        train: ['done', ''],
        infer: ['done', ''],
      })
      mockProblems(projects)
      await renderShell()
      // 読み上げでは「済み」の後に古いかもしれないことを足し, 並びの下の文をリンクの説明にする
      const model = await screen.findByRole('link', {
        name: /^モデルの作成・選定 \(済み、古いかもしれない\)$/,
      })
      expect(model).toHaveAttribute('data-state', 'done')
      expect(model).toHaveAttribute('data-after-stale', 'true')
      // 文字は待ちと不要より一段明るくし, まだ先の段階と見分けられるようにする
      expect(model).toHaveClass('text-[#afb8c1]')
      expect(model).not.toHaveClass('text-[#8c959f]')
      expect(model).toHaveAccessibleDescription(
        '定義を保存しました 前の段階を作り直すと、この後の段階も古くなることがあります。',
      )
      // ホバーの title は, 理由の後ろに古いかもしれないことを足す
      expect(model).toHaveAttribute(
        'title',
        '定義を保存しました前の段階を作り直すと、この後の段階も古くなることがあります。',
      )
      expect(screen.getByTestId('stage-dot-model')).toHaveAttribute('data-dot', 'done')
      expect(screen.getByTestId('stage-dot-model')).toHaveClass('opacity-60')
      expect(
        screen.getByRole('link', { name: /^学習・評価 \(済み、古いかもしれない\)$/ }),
      ).toHaveAttribute('data-after-stale', 'true')
      expect(
        screen.getByRole('link', { name: /^推論 \(済み、古いかもしれない\)$/ }),
      ).toHaveAttribute('data-after-stale', 'true')
      // 古い段階より前の済みと, 古い段階そのものは薄くしない
      const problem = screen.getByRole('link', { name: /^問題の設定 \(済み\)$/ })
      expect(problem).not.toHaveAttribute('data-after-stale')
      expect(screen.getByRole('link', { name: /^データの分析 \(古い/ })).not.toHaveAttribute(
        'data-after-stale',
      )
      expect(screen.getByTestId('stage-after-stale-note')).toHaveTextContent(
        '前の段階を作り直すと、この後の段階も古くなることがあります。',
      )
      // 一言の頭には, 薄く出した済みの点を凡例として置く
      const legend = screen.getByTestId('stage-after-stale-legend')
      expect(legend).toHaveAttribute('data-dot', 'done')
      expect(legend).toHaveClass('opacity-60')
      expect(legend).toHaveAttribute('aria-hidden', 'true')
    })

    it('古い段階が無ければ, 済みの段階を薄くせず並びの下の文も出さない', async () => {
      localStorage.setItem('studio-project', '111111111111')
      reply({
        problem: ['done', ''],
        data: ['done', ''],
        model: ['done', ''],
        train: ['done', ''],
        infer: ['stale', ''],
      })
      mockProblems(projects)
      await renderShell()
      expect(
        await screen.findByRole('link', { name: /^学習・評価 \(済み\)$/ }),
      ).not.toHaveAttribute('data-after-stale')
      expect(screen.queryByTestId('stage-after-stale-note')).toBeNull()
    })

    it('戻る段階が済んでいない前提が不足は未着手と薄く出し, 理由の文を出さない', async () => {
      localStorage.setItem('studio-project', '111111111111')
      const blocked = (summary: string, back: string) => ({
        status: 200,
        body: { state: 'blocked', summary, back },
      })
      progress.replies = {
        problem: { status: 200, body: { state: 'none', summary: '', back: null } },
        data: blocked('学習のプロジェクトを書き出していません', 'problem'),
        model: blocked('データセットがありません', 'problem'),
        train: blocked('学習のプロジェクトの記録がありません', 'problem'),
        infer: blocked('推論パッケージがある実験がありません', 'train'),
      }
      mockProblems(projects)
      await renderShell()
      await screen.findByRole('link', { name: /^問題の設定 \(未着手、次にする段階\)$/ })
      for (const label of ['データの分析', 'モデルの作成・選定', '学習・評価', '推論']) {
        const link = screen.getByRole('link', { name: `${label} (未着手)` })
        // 応答の状態はそのまま持ち, 待つ扱いの目印を足す
        expect(link).toHaveAttribute('data-state', 'blocked')
        expect(link).toHaveAttribute('data-waiting', 'true')
        expect(link).toHaveClass('text-[#8c959f]')
        expect(link).not.toHaveAccessibleDescription()
      }
      expect(screen.queryByTestId('stage-summary-model')).toBeNull()

      // 問題の設定が済んだのに前提が足りない段階は, 利用者が直す不足として理由を出す
      progress.replies['problem'] = {
        status: 200,
        body: { state: 'done', summary: '', back: null },
      }
      act(() => stage.props?.onProgressChange?.())
      const data = await screen.findByRole('link', { name: /^データの分析 \(前提が不足\)$/ })
      expect(data).not.toHaveAttribute('data-waiting')
      expect(data).toHaveAccessibleDescription('学習のプロジェクトを書き出していません')
      expect(data).toHaveAttribute('title', '学習のプロジェクトを書き出していません')
    })

    it('404 と 422 の段階と形の合わない応答の段階は状態の表示を出さない', async () => {
      localStorage.setItem('studio-project', '111111111111')
      progress.replies = {
        problem: { status: 200, body: { state: 'done', summary: '', back: null } },
        data: { status: 422, body: { detail: '読めません' } },
        model: { status: 200, body: { state: 'unknown' } },
      }
      mockProblems(projects)
      await renderShell()
      await screen.findByRole('link', { name: /^問題の設定 \(済み\)$/ })
      expect(screen.getByRole('link', { name: 'データの分析' })).not.toHaveAttribute('data-state')
      expect(screen.getByRole('link', { name: 'モデルの作成・選定' })).not.toHaveAttribute(
        'data-state',
      )
      expect(screen.getByRole('link', { name: '学習・評価' })).toBeInTheDocument()
      expect(screen.getByRole('link', { name: '推論' })).toBeInTheDocument()
    })

    it('問題を選んでいないときと一覧に無い問題のときは, 読まずに案内を出す', async () => {
      mockProblems(projects)
      await renderShell()
      expect(screen.getByText(/問題を選ぶと進捗が出/)).toBeInTheDocument()
      expect(progress.urls).toEqual([])
      // 一覧に無い問題を選ぶ
      fireEvent.click(screen.getByRole('button', { name: '一覧に無いものを開く' }))
      await waitFor(() => expect(screen.getByText(/問題を選ぶと進捗が出/)).toBeInTheDocument())
      expect(progress.urls).toEqual([])
    })

    it('一覧を読めないときは, 選んだ問題があっても進みを読まず状態の表示を出さない', async () => {
      localStorage.setItem('studio-project', '111111111111')
      reply({ problem: ['done', ''] })
      stubFetch(async () => new Response('{}', { status: 401 }))
      await renderShell()
      await screen.findByRole('alert')
      // 問題は選んでいるので, 「問題を選ぶと進捗が出ます。」は出さない
      expect(screen.queryByText(/問題を選ぶと進捗が出/)).toBeNull()
      expect(progress.urls).toEqual([])
      expect(screen.getByRole('link', { name: '問題の設定' })).not.toHaveAttribute('data-state')
    })

    it('一覧を読む間は, 選んだ問題の識別子を出さず読み込み中と出し, 選ぶと進捗が出るとも書かない', async () => {
      localStorage.setItem('studio-project', '111111111111')
      reply({ problem: ['done', ''] })
      stubFetch(() => new Promise<Response>(() => {}))
      await renderShell()
      const select = screen.getByRole('combobox', { name: '問題' })
      expect(select).toHaveValue('111111111111')
      expect(screen.getByRole('option', { name: '読み込み中' })).toBeInTheDocument()
      expect(screen.queryByRole('option', { name: /111111111111/ })).toBeNull()
      expect(screen.queryByText(/問題を選ぶと進捗が出/)).toBeNull()
    })

    it('5xx と通信の失敗の段階だけ状態の表示を出さず, 他の段階の状態の表示は残る', async () => {
      localStorage.setItem('studio-project', '111111111111')
      reply({ problem: ['done', ''], infer: ['none', ''] })
      progress.replies['data'] = { status: 500, body: { detail: 'error' } }
      progress.replies['model'] = { status: 0, body: null }
      mockProblems(projects)
      await renderShell()
      await screen.findByRole('link', { name: /^問題の設定 \(済み\)$/ })
      // 前に読めない段階があるので, 次にする段階と次にすることを決めない (誤った案内をしないため)
      await screen.findByRole('link', { name: /^推論 \(未着手\)$/ })
      expect(screen.queryByRole('region', { name: '次にすること' })).toBeNull()
      expect(screen.getByRole('link', { name: 'データの分析' })).not.toHaveAttribute('data-state')
      expect(screen.getByRole('link', { name: 'モデルの作成・選定' })).not.toHaveAttribute(
        'data-state',
      )
    })

    it('遅れて返った前の問題の進みは, 選び直した後の問題の状態の表示にしない', async () => {
      localStorage.setItem('studio-project', '111111111111')
      let release = () => {}
      progress.hold['111111111111'] = new Promise<void>((resolve) => {
        release = resolve
      })
      reply({ problem: ['done', ''] })
      mockProblems([
        { id: '111111111111', name: '需要' },
        { id: '222222222222', name: '解約' },
      ])
      await renderShell()
      await screen.findByRole('option', { name: '解約' })
      await waitFor(() => expect(studio.urls).toContain('/api/studio/problems/111111111111'))
      // 保留の間に問題 B を選ぶと, B の進みが出る
      progress.replies['problem'] = { status: 200, body: { state: 'stale', summary: '' } }
      fireEvent.change(screen.getByLabelText('問題'), { target: { value: '222222222222' } })
      await screen.findByRole('link', { name: /^問題の設定 \(古い、次にする段階\)$/ })
      // 問題 A の応答を解放しても, A の目印 (済み) は出ない
      await act(async () => {
        release()
        await progress.hold['111111111111']
      })
      expect(
        screen.getByRole('link', { name: /^問題の設定 \(古い、次にする段階\)$/ }),
      ).toBeInTheDocument()
      expect(screen.queryByRole('link', { name: /\(済み\)/ })).toBeNull()
    })

    it('問題を選んだとき, 段階を移ったとき, onProgressChange のときに, 進みを 1 回だけ読み直す', async () => {
      reply({ problem: ['done', ''] })
      mockProblems(projects)
      await renderShell()
      await screen.findByRole('option', { name: '需要' })
      const problemReads = () =>
        studio.urls.filter((url) => url === '/api/studio/problems/111111111111').length
      expect(problemReads()).toBe(0)
      fireEvent.change(screen.getByLabelText('問題'), { target: { value: '111111111111' } })
      await screen.findByRole('link', { name: /^問題の設定 \(済み\)$/ })
      expect(screen.queryByText(/問題を選ぶと進捗が出/)).toBeNull()
      // 段階の並びとバーは同じ 1 つの値を使う. 段階ごとの進みの API は読まない
      expect(problemReads()).toBe(1)

      fireEvent.click(screen.getByRole('link', { name: /^データの分析/ }))
      await waitForStage('ML-Fathom')
      await waitFor(() => expect(problemReads()).toBe(2))

      progress.replies['data'] = { status: 200, body: { state: 'stale', summary: '' } }
      act(() => stage.props?.onProgressChange?.())
      await screen.findByRole('link', { name: /^データの分析 \(古い、次にする段階\)$/ })
      expect(problemReads()).toBe(3)
      expect(progress.urls).toEqual([])
    })

    it('nextStage は今の段階より後で不要の段階を飛ばした最初の段階を渡し, 進みを読み直すと渡し直す', async () => {
      localStorage.setItem('studio-project', '111111111111')
      reply({
        problem: ['done', ''],
        data: ['done', ''],
        model: ['skip', ''],
        train: ['none', ''],
        infer: ['none', ''],
      })
      mockProblems(projects)
      window.history.replaceState(null, '', '/data')
      await renderShell()
      // モデルの作成・選定は要らないので学習・評価を渡す
      await waitFor(() => expect(stage.props?.nextStage).toBe('train'))

      // 学習・評価も要らなくなると推論
      progress.replies['train'] = { status: 200, body: { state: 'skip', summary: '' } }
      act(() => stage.props?.onProgressChange?.())
      await waitFor(() => expect(stage.props?.nextStage).toBe('infer'))

      // 推論の段階は後ろが無いので null
      fireEvent.click(
        within(screen.getByRole('navigation', { name: '段階' })).getByRole('link', {
          name: /^推論/,
        }),
      )
      await waitForStage('ML-Provide')
      expect(stage.props?.nextStage).toBeNull()
    })

    it('読めない段階は要るものとして nextStage にし, 問題を選んでいないときも後ろの段階を渡す', async () => {
      mockProblems(projects)
      await renderShell()
      expect(stage.props?.nextStage).toBe('data')
    })

    describe('次の 1 手', () => {
      /** 次にすることのバー */
      const bar = () => screen.getByRole('region', { name: '次にすること' })

      it('段階の next を出し, ボタンで段階の中の行き先へ問題を保って移る', async () => {
        localStorage.setItem('studio-project', '111111111111')
        reply({ problem: ['done', ''], model: ['blocked', ''], train: ['blocked', ''] })
        progress.replies['data'] = {
          status: 200,
          body: {
            state: 'none',
            summary: 'データセットがまだありません',
            back: null,
            next: { label: '書き出す', detail: '前処理を決めて書き出します', path: '/x?tab=2' },
          },
        }
        mockProblems(projects)
        await renderShell()
        await screen.findByRole('region', { name: '次にすること' })
        expect(bar()).toHaveTextContent('前処理を決めて書き出します')
        const button = within(bar()).getByRole('link', { name: '書き出す' })
        expect(button).toHaveAttribute('href', '/data/x?tab=2&project=111111111111')
        const mounts = stage.mounts
        const length = window.history.length
        fireEvent.click(button)
        await waitForStage('ML-Fathom')
        expect(window.location.pathname).toBe('/data/x')
        expect(window.location.search).toBe('?tab=2&project=111111111111')
        expect(window.history.length).toBe(length + 1)
        expect(stage.mounts).toBe(mounts + 1)
        expect(stage.props?.project).toBe('111111111111')
        // 行き先にいる間はボタンを出さず, 何をするかを文字で残す. 段階の中で移るとまた出す
        await waitFor(() => expect(within(bar()).queryByRole('link')).toBeNull())
        expect(bar()).toHaveTextContent('この画面で、書き出す前処理を決めて書き出します')
        act(() => window.history.pushState(null, '', '/data/y'))
        expect(await within(bar()).findByRole('link', { name: '書き出す' })).toBeInTheDocument()
        expect(screen.queryByText(/この画面で/)).toBeNull()
      })

      it('スマホの幅では本文を「詳しく」で開き, 閉じている間も読み上げでは読む', async () => {
        localStorage.setItem('studio-project', '111111111111')
        reply({ problem: ['done', ''], data: ['done', ''], train: ['blocked', ''] })
        progress.replies['model'] = {
          status: 200,
          body: {
            state: 'none',
            summary: '',
            back: null,
            next: { label: '入力と出力を作る', detail: '作った後に保存します', path: null },
          },
        }
        mockProblems(projects)
        window.history.replaceState(null, '', '/data?project=111111111111')
        await renderShell()
        await screen.findByRole('region', { name: '次にすること' })
        const more = await within(bar()).findByRole('button', { name: '詳しく' })
        expect(more).toHaveAttribute('aria-expanded', 'false')
        expect(more).toHaveAttribute('aria-controls', 'next-step-detail')
        // 題があるときは, 閉じている間の本文を見えない文字にする (読み上げでは読む)
        const detail = screen.getByTestId('next-step-detail')
        expect(detail).toHaveClass('max-sm:sr-only')
        expect(screen.getByTestId('next-step-title')).toHaveClass('max-sm:line-clamp-1')
        fireEvent.click(more)
        expect(within(bar()).getByRole('button', { name: '閉じる' })).toHaveAttribute(
          'aria-expanded',
          'true',
        )
        expect(detail).not.toHaveClass('max-sm:sr-only')
        expect(screen.getByTestId('next-step-title')).not.toHaveClass('max-sm:line-clamp-1')
      })

      it('スマホの幅の段階の並びは短い名前を見せ, 読み上げの名前は元の名前のまま', async () => {
        mockProblems([])
        await renderShell()
        const nav = screen.getByRole('navigation', { name: '段階' })
        const model = within(nav).getByRole('link', { name: 'モデルの作成・選定' })
        expect(within(model).getByText('モデル')).toHaveAttribute('aria-hidden', 'true')
        expect(within(model).getByText('モデルの作成・選定')).toHaveClass('max-sm:sr-only')
      })

      it('別の段階の next は, どの段階でするかを理由の前に出す', async () => {
        localStorage.setItem('studio-project', '111111111111')
        reply({ problem: ['done', ''], data: ['done', ''], train: ['blocked', ''] })
        progress.replies['model'] = {
          status: 200,
          body: {
            state: 'none',
            summary: '',
            back: null,
            next: {
              label: '入力と出力を作る',
              detail: '作った後, 「この場所に保存」で保存します',
              path: '/?dialog=project',
            },
          },
        }
        mockProblems(projects)
        window.history.replaceState(null, '', '/data?project=111111111111')
        await renderShell()
        await screen.findByRole('region', { name: '次にすること' })
        expect(await screen.findByTestId('next-step-title')).toHaveTextContent(
          'モデルの作成・選定の段階で、入力と出力を作る',
        )
        expect(bar()).toHaveTextContent('作った後, 「この場所に保存」で保存します')
        // 題と本文は別の段落に分ける (同じ行に並べると, 題と本文の頭が 1 文につながって読めるため)
        const there = screen.getByTestId('next-step-title')
        const detail = screen.getByTestId('next-step-detail')
        expect(there.tagName).toBe('P')
        expect(detail.tagName).toBe('P')
        expect(there.contains(detail) || detail.contains(there)).toBe(false)
        expect(detail).toHaveTextContent(/^作った後, 「この場所に保存」で保存します$/)
        expect(within(bar()).getByRole('link', { name: '入力と出力を作る' })).toHaveAttribute(
          'href',
          '/model/?dialog=project&project=111111111111',
        )
        // 行き先の段階にいて行き先の画面にいないときは, 段階の名前の代わりに「この段階で、」と出す
        fireEvent.click(
          within(screen.getByRole('navigation', { name: '段階' })).getByRole('link', {
            name: /^モデルの作成・選定/,
          }),
        )
        await waitForStage('ML-CreateArchitecture')
        await waitFor(() =>
          expect(screen.getByTestId('next-step-title')).toHaveTextContent(
            /^この段階で、入力と出力を作る$/,
          ),
        )
        expect(within(bar()).getByRole('link', { name: '入力と出力を作る' })).toBeInTheDocument()
      })

      it('段階を開く既定の次にすることには段階の名前を足さない', async () => {
        localStorage.setItem('studio-project', '111111111111')
        reply({ problem: ['done', ''], data: ['none', 'データセットがまだありません'] })
        mockProblems(projects)
        await renderShell()
        await within(await screen.findByRole('region', { name: '次にすること' })).findByRole(
          'link',
          { name: 'データの分析を開く' },
        )
        expect(screen.getByTestId('next-step-title')).toHaveTextContent(/^データの分析を開く$/)
      })

      it('同じ段階の中の行き先へは部品を作り直さず, popstate で部品のルーターに知らせる', async () => {
        localStorage.setItem('studio-project', '111111111111')
        reply({ problem: ['done', ''], model: ['blocked', ''], train: ['blocked', ''] })
        progress.replies['data'] = {
          status: 200,
          body: {
            state: 'none',
            summary: '',
            back: null,
            next: { label: '書き出す', detail: '前処理を決めます', path: '/x?tab=2' },
          },
        }
        mockProblems(projects)
        window.history.replaceState(null, '', '/data')
        await renderShell()
        const button = await within(
          await screen.findByRole('region', { name: '次にすること' }),
        ).findByRole('link', { name: '書き出す' })
        const mounts = stage.mounts
        const length = window.history.length
        const pops: string[] = []
        const listen = () => pops.push(window.location.pathname + window.location.search)
        window.addEventListener('popstate', listen)
        fireEvent.click(button)
        window.removeEventListener('popstate', listen)
        expect(pops).toEqual(['/data/x?tab=2&project=111111111111'])
        expect(window.history.length).toBe(length + 1)
        await waitFor(() => expect(within(bar()).queryByRole('link')).toBeNull())
        expect(bar()).toHaveTextContent('この画面で、書き出す')
        expect(stage.mounts).toBe(mounts)
        expect(stage.app).toBe('ML-Fathom')
      })

      it('path の検索の引数は残し, project の組は二重にせず今の問題にする', async () => {
        localStorage.setItem('studio-project', '111111111111')
        reply({ problem: ['done', ''] })
        progress.replies['data'] = {
          status: 200,
          body: {
            state: 'none',
            summary: '',
            back: null,
            next: {
              label: '書き出す',
              detail: '',
              path: '/datasets/export?form=a&project=222222222222&problem=%2Fp%2Fproblem.yaml',
            },
          },
        }
        mockProblems(projects)
        await renderShell()
        const button = await within(
          await screen.findByRole('region', { name: '次にすること' }),
        ).findByRole('link', { name: '書き出す' })
        expect(button).toHaveAttribute(
          'href',
          '/data/datasets/export?form=a&project=111111111111&problem=%2Fp%2Fproblem.yaml',
        )
        fireEvent.click(button)
        await waitForStage('ML-Fathom')
        expect(window.location.search).toBe(
          '?form=a&project=111111111111&problem=%2Fp%2Fproblem.yaml',
        )
        // 検索の引数の順が違っても同じ場所としてボタンを出さず, 引数が違えば出す
        act(() =>
          window.history.replaceState(
            null,
            '',
            '/data/datasets/export?problem=%2Fp%2Fproblem.yaml&form=a',
          ),
        )
        expect(within(bar()).queryByRole('link')).toBeNull()
        act(() => window.history.pushState(null, '', '/data/datasets/export?form=b'))
        expect(await within(bar()).findByRole('link', { name: '書き出す' })).toBeInTheDocument()
      })

      it('next が無ければ「<段階の名前>を開く」と短い文を出し, その段階にいる間はボタンを出さない', async () => {
        localStorage.setItem('studio-project', '111111111111')
        reply({
          problem: ['none', '問いの答えがまだ足りません'],
          data: ['blocked', ''],
        })
        mockProblems(projects)
        await renderShell()
        await screen.findByRole('region', { name: '次にすること' })
        expect(bar()).toHaveTextContent('問いの答えがまだ足りません')
        // 問題の設定の段階にいるのでボタンは無く, 既定の「開く」の文は「進める」に言い換える
        expect(within(bar()).queryByRole('link')).toBeNull()
        expect(screen.getByTestId('next-step-title')).toHaveTextContent(
          /^この画面で、問題の設定を進める$/,
        )
        expect(screen.getByTestId('next-step-here')).toHaveTextContent('この画面です')
        // 段階の中を移ってもその段階にいる間は出さない
        act(() => window.history.pushState(null, '', '/problem/problems/111111111111'))
        expect(within(bar()).queryByRole('link')).toBeNull()

        fireEvent.click(
          within(screen.getByRole('navigation', { name: '段階' })).getByRole('link', {
            name: /^データの分析/,
          }),
        )
        await waitForStage('ML-Fathom')
        const button = await within(bar()).findByRole('link', { name: '問題の設定を開く' })
        expect(button).toHaveAttribute('href', '/problem?project=111111111111')
        fireEvent.click(button)
        await waitForStage('ML-Pathfinder')
        expect(window.location.pathname).toBe('/problem')
      })

      it('実行中の段階が先にあれば動いていると出す', async () => {
        localStorage.setItem('studio-project', '111111111111')
        reply({
          problem: ['done', ''],
          data: ['done', ''],
          model: ['done', ''],
          train: ['running', '残りは 5 分です'],
          infer: ['blocked', ''],
        })
        mockProblems(projects)
        await renderShell()
        await screen.findByRole('region', { name: '次にすること' })
        expect(bar()).toHaveTextContent('学習・評価が動いています。残りは 5 分です')
        expect(within(bar()).getByRole('link', { name: '学習・評価を開く' })).toHaveAttribute(
          'href',
          '/train?project=111111111111',
        )
      })

      /** 答えを確定する画面を開くボタン (行き止まりにしないため, 段階のボタンが無くても出す) */
      const expectAnswerStep = () => {
        const link = within(bar()).getByRole('link', { name: '結論を確定して、次の問いへ進む' })
        expect(link).toHaveAttribute('href', '/themes/next?project=111111111111')
        expect(within(bar()).getAllByRole('link')).toEqual([link])
      }

      it('全ての段階が済んで next が無ければ, 済んだと出して, 次の問いへ進むボタンだけを出す', async () => {
        localStorage.setItem('studio-project', '111111111111')
        reply({
          problem: ['done', ''],
          data: ['done', ''],
          model: ['skip', ''],
          train: ['done', ''],
          infer: ['done', ''],
        })
        mockProblems(projects)
        await renderShell()
        await screen.findByRole('region', { name: '次にすること' })
        // 本文を題にし, 理由とボタンの行は出さない
        expect(screen.getByTestId('next-step-title')).toHaveTextContent(
          /^全ての段階が済みました。$/,
        )
        expect(screen.queryByTestId('next-step-detail')).toBeNull()
        expect(screen.queryByTestId('next-step-here')).toBeNull()
        expectAnswerStep()
      })

      it('後ろの段階が全て不要なら, 問題の設定の段階の短い文を出して, 次の問いへ進むボタンだけを出す', async () => {
        localStorage.setItem('studio-project', '111111111111')
        reply({
          problem: ['done', '機械学習を使わないと決めました (データでは確かめていません)。'],
          data: ['skip', ''],
          model: ['skip', ''],
          train: ['skip', ''],
          infer: ['skip', ''],
        })
        mockProblems(projects)
        await renderShell()
        await screen.findByRole('region', { name: '次にすること' })
        expect(screen.getByTestId('next-step-title')).toHaveTextContent(
          /^機械学習を使わないと決めました \(データでは確かめていません\)。$/,
        )
        expect(screen.queryByTestId('next-step-detail')).toBeNull()
        expectAnswerStep()
      })

      // マスコットのエミル. 場面で絵を替え, 中身が替わった時とバーを出した時だけ動かす
      describe('エミル', () => {
        const emil = () => within(bar()).getByTestId('emil')
        /** ボタンを光らせた回数 (jsdom には Element.animate が無いので代わりを置く) */
        let glows: ReturnType<typeof vi.fn>
        beforeEach(() => {
          glows = vi.fn(() => ({ cancel: () => {} }))
          Object.defineProperty(HTMLElement.prototype, 'animate', {
            value: glows,
            configurable: true,
          })
        })
        afterEach(() => {
          delete (HTMLElement.prototype as { animate?: unknown }).animate
        })

        /** 光らせた回数が `count` になるまで待つ (画面に出た後の処理で光らせるため, すぐには数えない) */
        const waitForGlows = (count: number) =>
          waitFor(() => expect(glows).toHaveBeenCalledTimes(count))

        /** データの分析の段階の next が `label` の問題を, 問題の設定の段階で開く */
        async function openWithNext(label: string) {
          localStorage.setItem('studio-project', '111111111111')
          reply({ problem: ['done', ''], model: ['blocked', ''], train: ['blocked', ''] })
          progress.replies['data'] = {
            status: 200,
            body: {
              state: 'none',
              summary: '',
              back: null,
              next: { label, detail: '前処理を決めて書き出します', path: '/x' },
            },
          }
          mockProblems(projects)
          await renderShell()
          await screen.findByRole('region', { name: '次にすること' })
        }

        it('バーを出すと首を伸ばしてボタンを光らせ, 読み上げからは外す', async () => {
          await openWithNext('書き出す')
          expect(emil()).toHaveAttribute('data-pose', 'point')
          expect(emil()).toHaveAttribute('alt', '')
          expect(emil()).toHaveAttribute('aria-hidden', 'true')
          expect(emil().getAttribute('src')).toMatch(/^data:image\/svg\+xml/)
          await waitForGlows(1)
          expect(glows.mock.instances[0]).toBe(
            within(bar()).getByRole('link', { name: '書き出す' }),
          )
          expect(screen.getAllByTestId('emil')).toHaveLength(1)
        })

        it('中身が替わると動かし直し, 同じ中身のまま段階を移っても動かさない', async () => {
          await openWithNext('書き出す')
          await waitForGlows(1)
          expect(emil()).toHaveAttribute('data-play', '1')
          // 段階を移っても行き先が同じなら, 絵を置き直さない
          fireEvent.click(
            within(screen.getByRole('navigation', { name: '段階' })).getByRole('link', {
              name: /^モデルの作成・選定/,
            }),
          )
          await waitForStage('ML-CreateArchitecture')
          expect(emil()).toHaveAttribute('data-play', '1')
          expect(glows).toHaveBeenCalledTimes(1)
          // 次にすることのボタンの文が替わると, 置き直してもう一度光らせる
          const data = progress.replies['data']!.body as { next: { label: string } }
          data.next.label = '書き出し直す'
          act(() => stage.props?.onProgressChange?.())
          await within(bar()).findByRole('link', { name: '書き出し直す' })
          expect(emil()).toHaveAttribute('data-pose', 'point')
          expect(emil()).toHaveAttribute('data-play', '2')
          await waitForGlows(2)
        })

        it('行き先の画面では止まった絵にし, 離れても同じ中身なら動かさない', async () => {
          await openWithNext('書き出す')
          await waitForGlows(1)
          fireEvent.click(within(bar()).getByRole('link', { name: '書き出す' }))
          await waitForStage('ML-Fathom')
          await waitFor(() => expect(emil()).toHaveAttribute('data-pose', 'point-still'))
          act(() => window.history.pushState(null, '', '/data/y'))
          await within(bar()).findByRole('link', { name: '書き出す' })
          expect(emil()).toHaveAttribute('data-pose', 'point-still')
          expect(glows).toHaveBeenCalledTimes(1)
        })

        it('動きを減らす設定では止まった絵にし, ボタンを光らせない', async () => {
          vi.stubGlobal(
            'matchMedia',
            vi.fn((query: string) => ({
              matches: query === '(prefers-reduced-motion: reduce)',
              addEventListener: () => {},
              removeEventListener: () => {},
            })),
          )
          await openWithNext('書き出す')
          expect(emil()).toHaveAttribute('data-pose', 'point-still')
          expect(glows).not.toHaveBeenCalled()
        })

        it('動いている段階を出すときは眠り, 全ての段階が済めば実をくわえる', async () => {
          localStorage.setItem('studio-project', '111111111111')
          reply({
            problem: ['done', ''],
            data: ['done', ''],
            model: ['done', ''],
            train: ['running', '残りは 5 分です'],
            infer: ['blocked', ''],
          })
          mockProblems(projects)
          await renderShell()
          await screen.findByRole('region', { name: '次にすること' })
          expect(emil()).toHaveAttribute('data-pose', 'sleep')
          expect(glows).not.toHaveBeenCalled()
          reply({ train: ['done', ''], infer: ['done', ''] })
          act(() => stage.props?.onProgressChange?.())
          await waitFor(() => expect(emil()).toHaveAttribute('data-pose', 'fruit'))
        })
      })

      it('問題を選んでいないときと進みを読めないときはバーを出さない', async () => {
        mockProblems(projects)
        await renderShell()
        expect(screen.queryByRole('region', { name: '次にすること' })).toBeNull()
        fireEvent.change(screen.getByLabelText('問題'), { target: { value: '111111111111' } })
        await waitFor(() => expect(studio.urls).toContain('/api/studio/problems/111111111111'))
        expect(screen.queryByRole('region', { name: '次にすること' })).toBeNull()
      })
    })

    it('onStageChange で段階の並びを押したときと同じに移り, 選んだ問題を保つ', async () => {
      localStorage.setItem('studio-project', '111111111111')
      mockProblems(projects)
      await renderShell()
      await screen.findByRole('option', { name: '需要' })
      const mounts = stage.mounts
      const length = window.history.length
      act(() => stage.props?.onStageChange?.('train'))
      await waitForStage('ML-Dashboard')
      expect(window.location.pathname).toBe('/train')
      expect(window.history.length).toBe(length + 1)
      expect(stage.props?.project).toBe('111111111111')
      expect(screen.getByLabelText('問題')).toHaveValue('111111111111')
      expect(stage.mounts).toBe(mounts + 1)
      expect(screen.getByRole('link', { name: /^学習・評価/ })).toHaveAttribute(
        'aria-current',
        'step',
      )
    })
  })
})

describe('選んだ問題の URL', () => {
  const lists = [
    { id: '111111111111', name: '需要' },
    { id: '222222222222', name: '解約' },
  ]

  it('URL の問題を localStorage より先にし, localStorage に残す', async () => {
    localStorage.setItem('studio-project', '111111111111')
    mockProblems(lists)
    window.history.replaceState(null, '', '/data?project=222222222222')
    await renderShell()
    expect(window.location.pathname + window.location.search).toBe('/data?project=222222222222')
    expect(stage.app).toBe('ML-Fathom')
    expect(stage.props).toMatchObject({
      basename: '/data',
      apiBase: '/api/data',
      project: '222222222222',
    })
    expect(localStorage.getItem('studio-project')).toBe('222222222222')
    expect(screen.getByLabelText('問題')).toHaveValue('222222222222')
  })

  it('古い URL (/<段階>) は localStorage の問題を足した URL に置き換え, 他の部分を残す', async () => {
    localStorage.setItem('studio-project', '111111111111')
    mockProblems(lists)
    window.history.replaceState(null, '', '/train/projects/x?a=1#h')
    const length = window.history.length
    await renderShell()
    expect(window.location.pathname + window.location.search + window.location.hash).toBe(
      '/train/projects/x?a=1&project=111111111111#h',
    )
    expect(window.history.length).toBe(length)
    expect(stage.props).toMatchObject({ basename: '/train', project: '111111111111' })
  })

  it('URL にも localStorage にも問題が無ければ選んでいない', async () => {
    mockProblems(lists)
    window.history.replaceState(null, '', '/data')
    await renderShell()
    expect(window.location.pathname + window.location.search).toBe('/data')
    expect(stage.props).toMatchObject({ basename: '/data', project: null })
  })

  it('欄で選ぶと履歴を増やし, 戻ると進むで前の問題に戻る (戻ると進むでは部品を作り直す)', async () => {
    mockProblems(lists)
    window.history.replaceState(null, '', '/data/sources/s1?project=111111111111')
    await renderShell()
    await screen.findByRole('option', { name: '解約' })
    const mounts = stage.mounts
    const length = window.history.length
    fireEvent.change(screen.getByLabelText('問題'), { target: { value: '222222222222' } })
    expect(window.location.pathname + window.location.search).toBe(
      '/data/sources/s1?project=222222222222',
    )
    expect(window.history.length).toBe(length + 1)
    expect(stage.props).toMatchObject({ basename: '/data', project: '222222222222' })
    // 欄で選んだときは作り直さない (部品が問題の替わりに合わせて移る)
    expect(stage.mounts).toBe(mounts)

    act(() => {
      window.history.back()
    })
    await waitFor(() => expect(stage.props?.project).toBe('111111111111'))
    expect(window.location.search).toBe('?project=111111111111')
    expect(screen.getByLabelText('問題')).toHaveValue('111111111111')
    expect(localStorage.getItem('studio-project')).toBe('111111111111')

    // 戻ると進むで問題が替わると作り直す (部品が欄での選び直しと取り違えて, 戻った先の画面を置き換えないため)
    await waitFor(() => expect(stage.mounts).toBe(mounts + 1))
    expect(window.location.pathname).toBe('/data/sources/s1')

    act(() => {
      window.history.forward()
    })
    await waitFor(() => expect(stage.props?.project).toBe('222222222222'))
    expect(window.location.search).toBe('?project=222222222222')
    await waitFor(() => expect(stage.mounts).toBe(mounts + 2))

    // 選んでいないに戻すと, URL から問題が外れる
    fireEvent.change(screen.getByLabelText('問題'), { target: { value: '' } })
    expect(window.location.pathname + window.location.search).toBe('/data/sources/s1')
    expect(stage.props?.project).toBeNull()
    expect(localStorage.getItem('studio-project')).toBeNull()
  })

  it('部品が知らせた問題は履歴を置き換え, 段階の中の経路を残す', async () => {
    mockProblems(lists)
    window.history.replaceState(null, '', '/problem/problems/111111111111?project=111111111111')
    await renderShell()
    await screen.findByRole('option', { name: '解約' })
    const length = window.history.length
    fireEvent.click(screen.getByRole('button', { name: '部品の中で開く' }))
    expect(window.location.pathname + window.location.search).toBe(
      '/problem/problems/111111111111?project=222222222222',
    )
    expect(window.history.length).toBe(length)
  })

  it('部品のルーターが検索の引数を落とした移動にも, 今の問題を足し戻す', async () => {
    mockProblems(lists)
    window.history.replaceState(null, '', '/train?project=111111111111')
    await renderShell()
    window.history.pushState(null, '', '/train/jobs?x=1')
    expect(window.location.pathname + window.location.search).toBe(
      '/train/jobs?x=1&project=111111111111',
    )
    window.history.replaceState(null, '', '/train')
    expect(window.location.search).toBe('?project=111111111111')
    // 選んでいないときは足さない
    fireEvent.change(screen.getByLabelText('問題'), { target: { value: '' } })
    window.history.pushState(null, '', '/train/jobs')
    expect(window.location.search).toBe('')
  })

  it('段階を移っても問題を保ち, 同じ段階を押し直すと履歴を増やさず頭から作り直す', async () => {
    mockProblems(lists)
    window.history.replaceState(null, '', '/problem/problems/x?project=222222222222')
    await renderShell()
    fireEvent.click(screen.getByRole('link', { name: 'モデルの作成・選定' }))
    expect(window.location.pathname + window.location.search).toBe('/model?project=222222222222')
    const length = window.history.length
    fireEvent.click(screen.getByRole('link', { name: 'モデルの作成・選定' }))
    expect(window.location.pathname + window.location.search).toBe('/model?project=222222222222')
    expect(window.history.length).toBe(length)
  })

  it('一覧に無い問題の URL は欄に「一覧に無い」と出し, 進みは読まない', async () => {
    mockProblems(lists)
    window.history.replaceState(null, '', '/train?project=ffffffffffff')
    await renderShell()
    expect(stage.props?.project).toBe('ffffffffffff')
    expect(
      await screen.findByRole('option', { name: 'ffffffffffff (一覧に無い)' }),
    ).toBeInTheDocument()
    expect(progress.urls).toEqual([])
  })

  it('知らない頭はホームに移し, 問題は選ばない', async () => {
    mockProblems(lists)
    window.history.replaceState(null, '', '/unknown?project=222222222222')
    render(<Shell />)
    expect(await screen.findByRole('heading', { name: 'ML-Studio へようこそ' })).toBeInTheDocument()
    expect(window.location.pathname + window.location.search).toBe('/')
    expect(screen.getByRole('combobox', { name: '問題' })).toHaveValue('')
  })

  it('識別子の形でない値は URL から外し, 部品には null を渡す (他の引数は残す)', async () => {
    localStorage.setItem('studio-project', '../x')
    mockProblems(lists)
    window.history.replaceState(null, '', '/data?a=1&project=%2e%2e&b=2#h')
    await renderShell()
    expect(window.location.pathname + window.location.search + window.location.hash).toBe(
      '/data?a=1&b=2#h',
    )
    expect(stage.props?.project).toBeNull()
  })

  it('段階に合わない経路をホームに直すときは, # だけを残す', async () => {
    mockProblems(lists)
    window.history.replaceState(null, '', '/unknown?x=%20y&project=222222222222#h')
    render(<Shell />)
    await screen.findByRole('heading', { name: 'ML-Studio へようこそ' })
    expect(window.location.pathname + window.location.search + window.location.hash).toBe('/#h')
  })
})

describe('履歴を包んで問題の引数を保つ', () => {
  const id = '111111111111'
  const lists = [{ id, name: '需要' }]

  it('別の origin と // の URL は触らず, 元の関数に渡す', async () => {
    mockProblems(lists)
    window.history.replaceState(null, '', `/train?project=${id}`)
    await renderShell()
    expect(() => window.history.pushState(null, '', '//evil.example/train')).toThrow()
    expect(() => window.history.pushState(null, '', 'https://evil.example/train')).toThrow()
    expect(window.location.pathname + window.location.search).toBe(`/train?project=${id}`)
  })

  it('相対の URL (引数だけ, # だけ) にも足し, 足さないものは書いたまま渡す', async () => {
    mockProblems(lists)
    window.history.replaceState(null, '', `/train/jobs?project=${id}`)
    await renderShell()
    window.history.pushState(null, '', '?x=1')
    expect(window.location.pathname + window.location.search).toBe(`/train/jobs?x=1&project=${id}`)
    window.history.pushState(null, '', '#h')
    expect(window.location.search).toBe(`?x=1&project=${id}`)
    expect(window.location.hash).toBe('#h')
    // 他の引数の書き方は変えない
    window.history.pushState(null, '', '/train?a=%20b&c=d+e')
    expect(window.location.search).toBe(`?a=%20b&c=d+e&project=${id}`)
  })

  it('段階の頭以外への移動には足さない', async () => {
    mockProblems(lists)
    window.history.replaceState(null, '', `/train?project=${id}`)
    await renderShell()
    window.history.pushState(null, '', '/other?x=1')
    expect(window.location.pathname + window.location.search).toBe('/other?x=1')
  })

  it('外すと包む前の関数に戻り, StrictMode の mount と cleanup の後も二重に包まない', async () => {
    const before = window.history.pushState
    mockProblems(lists)
    window.history.replaceState(null, '', `/train?project=${id}`)
    const view = render(
      <StrictMode>
        <Shell />
      </StrictMode>,
    )
    await waitForStage()
    expect(window.history.pushState).not.toBe(before)
    view.unmount()
    expect(window.history.pushState).toBe(before)
  })
})

describe('チュートリアルの欄', () => {
  /** 上部のバーのチュートリアルのボタン */
  const tutorialButton = () => screen.getByRole('button', { name: 'チュートリアル' })
  /** 欄 */
  const panel = () => screen.getByRole('complementary', { name: /^(\d+\.|付録) / })

  it('バーのボタンで開き, 段階を移っても同じ章で残り, 閉じるとボタンに focus を戻す', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    window.history.replaceState(null, '', '/problem?project=111111111111')
    await renderShell()
    expect(screen.queryByRole('complementary')).toBeNull()
    expect(tutorialButton()).toHaveAttribute('aria-expanded', 'false')

    fireEvent.click(tutorialButton())
    expect(tutorialButton()).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('heading', { name: '0. はじめに' })).toHaveFocus()
    expect(within(panel()).getByText('0 / 7')).toBeInTheDocument()
    // 最初の章では前の章を押せない
    expect(within(panel()).getByRole('button', { name: '前の章' })).toBeDisabled()

    fireEvent.click(within(panel()).getByRole('button', { name: '次の章' }))
    // 章を替えると, 新しい章の題から読めるよう focus を移す
    expect(within(panel()).getByRole('heading', { name: '1. 課題を段に分けるか' })).toHaveFocus()
    fireEvent.click(within(panel()).getByRole('button', { name: '次の章' }))
    expect(within(panel()).getByRole('heading', { name: '2. データを用意する' })).toHaveFocus()
    expect(JSON.parse(localStorage.getItem('studio-tutorial') ?? 'null')).toEqual({
      open: true,
      chapter: 3,
    })

    // 段階を移っても, 同じ章で開いたまま
    fireEvent.click(screen.getByRole('link', { name: /^データの分析/ }))
    await waitForStage('ML-Fathom')
    expect(
      within(panel()).getByRole('heading', { name: '2. データを用意する' }),
    ).toBeInTheDocument()

    fireEvent.click(within(panel()).getByRole('button', { name: '閉じる' }))
    expect(screen.queryByRole('complementary')).toBeNull()
    expect(tutorialButton()).toHaveFocus()
    // 閉じても章は残し, 次に開くと同じ章から読める
    expect(JSON.parse(localStorage.getItem('studio-tutorial') ?? 'null')).toEqual({
      open: false,
      chapter: 3,
    })
    fireEvent.click(tutorialButton())
    expect(screen.getByRole('heading', { name: '2. データを用意する' })).toBeInTheDocument()
  })

  it('開き直しても残した章で開き, 最後の章では次の章を押せない', async () => {
    mockProblems([])
    localStorage.setItem('studio-tutorial', JSON.stringify({ open: true, chapter: 9 }))
    await renderShell()
    expect(within(panel()).getByText('付録')).toBeInTheDocument()
    expect(within(panel()).getByRole('button', { name: '次の章' })).toBeDisabled()
    // 最後の章は「次の章」も押せないので, 緑のボタンを出さない
    expect(within(panel()).getByRole('button', { name: '次の章' })).not.toHaveClass(
      'bg-[var(--primary-bg,#1f883d)]',
    )
    expect(
      within(panel()).getByRole('heading', { name: '付録 傘の課題の答えの一覧' }),
    ).toBeVisible()
    // 気象庁のページは新しいタブで開く
    fireEvent.click(within(panel()).getByRole('button', { name: '前の章' }))
    expect(
      within(panel()).getByRole('link', { name: /気象庁ホームページについて/ }),
    ).toHaveAttribute('target', '_blank')
  })

  it('壊れた値と範囲の外の章は, 閉じた最初の章か端の章にする', async () => {
    mockProblems([])
    localStorage.setItem('studio-tutorial', '{')
    const { unmount } = render(<Shell />)
    await waitForStage()
    expect(screen.queryByRole('complementary')).toBeNull()
    unmount()
    localStorage.setItem('studio-tutorial', JSON.stringify({ open: true, chapter: 99 }))
    await renderShell()
    expect(within(panel()).getByText('付録')).toBeInTheDocument()
  })

  it('「この画面を開く」は, 章の段階と段 (段の順) を開く', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    // 2 段目を開いている所から, 1 段目のデータの分析でする章 (4. 分析から学習まで) を開く
    window.history.replaceState(null, '', `/problem?project=111111111111&${UMBRELLA}`)
    localStorage.setItem('studio-tutorial', JSON.stringify({ open: true, chapter: 5 }))
    await renderShell()
    expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('傘が要るか')
    expect(
      within(panel()).getByText('この章は「データの分析」の段階 (1 段目) でする。'),
    ).toBeInTheDocument()
    // 4 章は台本があるので「画面で案内する」を緑にし, 「この画面を開く」と「次の章」は枠のまま
    // (欄の中の緑は 1 つだけ)
    expect(within(panel()).getByRole('button', { name: '画面で案内する' })).toHaveClass(
      'bg-[var(--primary-bg,#1f883d)]',
    )
    for (const name of ['この画面を開く', '次の章'])
      expect(within(panel()).getByRole('button', { name })).not.toHaveClass(
        'bg-[var(--primary-bg,#1f883d)]',
      )
    fireEvent.click(within(panel()).getByRole('button', { name: 'この画面を開く' }))
    await waitForStage('ML-Fathom')
    await waitFor(() => expect(stage.props?.part).toBe('天気'))
    expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('天気')
    // 着いたら出さない
    expect(within(panel()).queryByRole('button', { name: 'この画面を開く' })).toBeNull()
    // 戻ると, 段階も段も前に戻る
    window.history.back()
    await waitFor(() => expect(window.location.pathname).toBe('/problem'))
    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('傘が要るか'),
    )
    window.history.forward()
    await waitFor(() => expect(window.location.pathname).toBe('/data'))
    await waitFor(() => expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('天気'))

    // 3 章 (問題の設定) へ戻る
    fireEvent.click(within(panel()).getByRole('button', { name: '前の章' }))
    fireEvent.click(within(panel()).getByRole('button', { name: 'この画面を開く' }))
    await waitForStage('ML-Pathfinder')
    // 画面の外の章では出さない
    fireEvent.click(within(panel()).getByRole('button', { name: '前の章' }))
    expect(within(panel()).queryByRole('button', { name: 'この画面を開く' })).toBeNull()
  })

  it('問題を選んでいなければ, ボタンを「問題の設定を開く」にして問題の設定の段階を開く', async () => {
    mockProblems([])
    window.history.replaceState(null, '', '/train')
    localStorage.setItem('studio-tutorial', JSON.stringify({ open: true, chapter: 5 }))
    await renderShell()
    expect(
      within(panel()).getByText(
        'この章は「データの分析」の段階でする。まず問題の設定の段階で問題を選ぶ。',
      ),
    ).toBeInTheDocument()
    expect(within(panel()).queryByRole('button', { name: 'この画面を開く' })).toBeNull()
    fireEvent.click(within(panel()).getByRole('button', { name: '問題の設定を開く' }))
    await waitForStage('ML-Pathfinder')
    expect(within(panel()).queryByRole('button', { name: '問題の設定を開く' })).toBeNull()
  })

  it('狭い画面では重ねて出し, 後ろを inert にし, 畳むと右の端のつまみになる', async () => {
    vi.stubGlobal(
      'matchMedia',
      vi.fn(() => ({
        matches: false,
        addEventListener: () => {},
        removeEventListener: () => {},
      })),
    )
    mockProblems([])
    const { unmount } = render(<Shell />)
    await waitForStage()
    fireEvent.click(tutorialButton())
    // 重ねている間は, 段階の画面を操作と読み上げから外す
    expect(document.getElementById('stage')?.closest('[inert]')).not.toBeNull()
    fireEvent.click(within(panel()).getByRole('button', { name: '畳む' }))
    expect(screen.queryByRole('complementary')).toBeNull()
    // 畳んだら, つまみに focus が移る
    expect(screen.getByRole('button', { name: 'チュートリアルを広げる (0 / 7)' })).toHaveFocus()
    expect(document.getElementById('stage')?.closest('[inert]')).toBeNull()
    expect(tutorialButton()).toHaveAttribute('aria-expanded', 'false')
    // 畳んでも開いたままの扱い (章と open は残す)
    expect(JSON.parse(localStorage.getItem('studio-tutorial') ?? 'null')).toEqual({
      open: true,
      chapter: 1,
    })
    fireEvent.click(screen.getByRole('button', { name: 'チュートリアルを広げる (0 / 7)' }))
    expect(within(panel()).getByText('0 / 7')).toBeInTheDocument()
    // 畳んだ後にバーのボタンを押しても広げる
    fireEvent.click(within(panel()).getByRole('button', { name: '畳む' }))
    fireEvent.click(tutorialButton())
    expect(screen.getByRole('heading', { name: '0. はじめに' })).toHaveFocus()

    // 重ねる幅で開き直すと, 畳んだ形で始める
    unmount()
    await renderShell()
    expect(screen.queryByRole('complementary')).toBeNull()
    expect(
      screen.getByRole('button', { name: 'チュートリアルを広げる (0 / 7)' }),
    ).toBeInTheDocument()
  })

  it('広い幅で開いた後に重ねる幅まで狭めると, 欄を畳む', async () => {
    let matches = true
    const listeners = new Set<() => void>()
    vi.stubGlobal(
      'matchMedia',
      vi.fn(() => ({
        get matches() {
          return matches
        },
        addEventListener: (_: string, listener: () => void) => listeners.add(listener),
        removeEventListener: (_: string, listener: () => void) => listeners.delete(listener),
      })),
    )
    await renderShell()
    fireEvent.click(tutorialButton())
    expect(panel()).toBeInTheDocument()
    expect(within(panel()).queryByRole('button', { name: '畳む' })).toBeNull()
    matches = false
    act(() => listeners.forEach((listener) => listener()))
    expect(screen.queryByRole('complementary')).toBeNull()
    expect(
      screen.getByRole('button', { name: 'チュートリアルを広げる (0 / 7)' }),
    ).toBeInTheDocument()
    // 広げれば重ねて読める
    fireEvent.click(screen.getByRole('button', { name: 'チュートリアルを広げる (0 / 7)' }))
    expect(within(panel()).getByRole('button', { name: '畳む' })).toBeInTheDocument()
  })
})

/** 段階の進みの 1 つ */
const mark = (state: string, summary = '', next: unknown = null) => ({
  state,
  summary,
  back: null,
  next,
})

/** 段に分けた問題の, 問題のページの応答 (1 段目は済み, 2 段目はデータの分析が未着手) */
function partedOverview() {
  const done = mark('done', '済みました。')
  return {
    id: '111111111111',
    name: '傘',
    updated_at: null,
    broken: false,
    parts: ['天気', '傘が要るか'],
    progress: { problem: done, data: done, model: done, train: done, infer: mark('none') },
    part_progress: [
      { part: '天気', progress: { problem: done, data: done, model: done, train: done } },
      {
        part: '傘が要るか',
        progress: {
          problem: done,
          data: mark('none', 'データセットがありません。', {
            label: 'データセットを書き出す',
            detail: '',
            path: '/datasets',
          }),
          model: mark('none'),
          train: null,
        },
      },
    ],
    experiments: [
      {
        part: '天気',
        items: [
          {
            job: 'aaaaaaaaaaaa',
            state: 'completed',
            state_name: '完了',
            started_at: null,
            name: '傘は5mm以上',
            model: 'mlp',
            verdict: { level: 'bad', reason: '比べる相手を明らかに下回りました' },
            path: '/projects/p/runs/x/2026-12-09/08-00-00',
          },
        ],
        more: false,
        path: '/projects/p',
      },
      { part: '傘が要るか', items: [], more: false, path: null },
    ],
    results: {
      items: [
        {
          id: 'bbbbbbbbbbbb',
          created_at: null,
          part: null,
          chain: { final: '傘が要るか', parts: ['天気', '傘が要るか'] },
          brief: {
            decided: '持っていく',
            verdict: 'unreliable',
            level: 'bad',
            reason: '',
            next: '',
          },
          experiment_verdict: { level: 'bad', reason: '比べる相手を明らかに下回りました' },
          path: '/results/bbbbbbbbbbbb',
        },
      ],
      more: false,
    },
  }
}

describe('問題のページ', () => {
  it('上部のバーのリンクで開き, 段ごとのカードと次にすることを出す', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.reply = { status: 200, body: partedOverview() }
    window.history.replaceState(null, '', `/data?project=111111111111&${WEATHER}`)
    await renderShell()

    fireEvent.click(await screen.findByRole('link', { name: '問題のページ' }))
    expect(window.location.pathname + window.location.search).toBe(
      `/overview?project=111111111111&${WEATHER}`,
    )
    expect(await screen.findByRole('heading', { level: 1, name: '傘' })).toBeInTheDocument()
    expect(studio.urls).toContain('/api/studio/problems/111111111111')
    expect(screen.getByRole('link', { name: '問題のページ' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    // 段階の並びには今の段階を出さず, 次にすることのバーも出さない (ページの中に出す)
    expect(
      within(screen.getByRole('navigation', { name: '段階' })).queryByRole('link', {
        current: 'step',
      }),
    ).toBeNull()
    expect(screen.queryByTestId('next-step-detail')).toBeNull()

    // 見出しの下の文も, 段のカードの題と同じ形で段を並べる (同じ段が 2 通りの名前に見えないように)
    expect(
      screen.getByText('1 段目「天気」と 2 段目「傘が要るか」の 2 つの段に分けた問題です。'),
    ).toBeInTheDocument()

    // 次にすることは 2 段目のデータの分析. 太字の上に段の名前を小さく出す
    const next = screen.getByRole('region', { name: '次にすること' })
    expect(within(next).getByTestId('overview-next-part')).toHaveTextContent('2 段目「傘が要るか」')
    expect(next).toHaveTextContent('データの分析の段階で、データセットを書き出す')
    // 何をするか (題) は本文と別の段落に出す (つながって 1 文に読めないようにするため)
    expect(within(next).getByText('データの分析の段階で、データセットを書き出す').tagName).toBe('P')
    // 済んだ段は 1 行に畳み, 済んでいない段は頭に今の様子の 1 文を出す
    const first = screen.getByRole('region', { name: '1 段目「天気」' })
    const folded = within(first).getByText('学習まで済みました (4 つの段階が全て済み)')
    expect(folded.closest('details')).not.toHaveAttribute('open')
    const second = screen.getByRole('region', { name: '2 段目「傘が要るか」' })
    expect(within(second).getByTestId('overview-part-headline')).toHaveTextContent(
      'データセットがありません。',
    )
    // 読めない段階は「進みが読めませんでした。」
    expect(within(second).getByTestId('overview-row-train')).toHaveTextContent(
      '進みが読めませんでした。再読み込みしてください。',
    )
    // 段の行のリンクの読み上げの名前に段の名前を入れる (見た目は「開く」)
    expect(
      within(second).getByRole('link', { name: '2 段目「傘が要るか」のデータの分析を開く' }),
    ).toHaveTextContent('開く')
    // 推論は前提が不足でないので, 状態をそのまま出す
    expect(screen.getByTestId('overview-infer')).toHaveTextContent('未着手')
    // 名前のある実験は名前を出す
    const experiments = screen.getByRole('region', { name: '実験' })
    expect(within(experiments).getByText('傘は5mm以上')).toBeInTheDocument()
    // 実験の良し悪しは短い形のバッジにし, 判定の見出しはバッジの外に出す
    expect(within(experiments).getByText('学習の評価: 失敗')).toHaveAttribute('data-verdict', 'bad')
    expect(within(experiments).getByText('比べる相手を明らかに下回りました')).not.toHaveAttribute(
      'data-verdict',
    )
    // 判定が赤の推論の結果は結論の文を出さず, ラベルも学習の評価の判定にする
    const results = screen.getByRole('region', { name: '推論の結果' })
    expect(screen.queryByText('持っていく')).toBeNull()
    expect(within(results).getByText('判定が赤のため、結論は出していません。')).toBeInTheDocument()
    expect(within(results).getByText('学習の評価: 失敗')).toBeInTheDocument()
    // 次にすることのすぐ下の最新の結果は, 推論の結果が失敗なので赤の枠と当てにできないことを出す
    const latest = screen.getByRole('region', { name: '最新の結果' })
    expect(latest).toHaveAttribute('data-failed', 'true')
    expect(latest).toHaveTextContent('この結論は当てにできません。')
    expect(within(latest).getByText('傘は5mm以上')).toBeInTheDocument()
    expect(within(latest).getByText('実験 (1 段目「天気」)')).toBeInTheDocument()
    expect(next.compareDocumentPosition(latest) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()

    // 次にすることのボタンは, 読み上げの名前に段の名前を入れ, 行き先の段を URL に入れて段階の中の
    // 行き先を開く
    const button = within(next).getByRole('link', {
      name: '2 段目「傘が要るか」で、データの分析の段階を開いて、データセットを書き出す',
    })
    expect(button).toHaveTextContent('データセットを書き出す')
    fireEvent.click(button)
    await waitForStage('ML-Fathom')
    expect(window.location.pathname).toBe('/data/datasets')
    expect(urlPart()).toBe('傘が要るか')
    expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('傘が要るか')
    expect(stage.props?.part).toBe('傘が要るか')
  })

  it('古い段階より後ろの済みの段階の行は薄く出し, 進み具合の下に古いかもしれないと添える', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    const body = partedOverview()
    const done = mark('done', '済みました。')
    // 1 段目の問題の設定を書き出し直し, データの分析が古いと出た所. 2 段目は全て済み
    body.part_progress = [
      {
        part: '天気',
        progress: {
          problem: done,
          data: mark('stale', '問題の答えが変わりました。'),
          model: done,
          train: done,
        },
      },
      { part: '傘が要るか', progress: { problem: done, data: done, model: done, train: done } },
    ]
    body.progress = { ...body.progress, infer: done }
    studio.reply = { status: 200, body }
    for (const key of ['problem', 'data', 'model', 'train', 'infer'])
      progress.replies[key] = { status: 200, body: done }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    render(<Shell />)

    const first = await screen.findByRole('region', { name: '1 段目「天気」' })
    const row = (scope: HTMLElement, stage: string) =>
      within(scope).getByTestId(`overview-row-${stage}`)
    expect(row(first, 'model')).toHaveAttribute('data-after-stale', 'true')
    expect(row(first, 'model')).toHaveTextContent('済み、古いかもしれない')
    expect(row(first, 'train')).toHaveAttribute('data-after-stale', 'true')
    expect(row(first, 'problem')).not.toHaveAttribute('data-after-stale')
    expect(row(first, 'data')).not.toHaveAttribute('data-after-stale')
    // 推論はどの段の学習からも作るので, 1 段目の古い段階で薄く出す
    expect(row(screen.getByTestId('overview-infer'), 'infer')).toHaveAttribute(
      'data-after-stale',
      'true',
    )
    // 問題のページを開いている間も, バーの段階の並びで推論の段階を薄く出す. 段階の並びは, 問題の
    // ページが読んだ値から開いている段 (1 段目) の進みを出すので, 古い段階の後ろの学習・評価も薄く出す
    const bar = screen.getByRole('navigation', { name: '段階' })
    expect(
      await within(bar).findByRole('link', {
        name: /^推論 \(済み、古いかもしれない、最新の結果: 失敗\)$/,
      }),
    ).toHaveAttribute('data-after-stale', 'true')
    expect(
      within(bar).getByRole('link', { name: /^学習・評価 \(済み、古いかもしれない\)$/ }),
    ).toHaveAttribute('data-after-stale', 'true')
    expect(progress.urls).toEqual([])
    expect(screen.getByTestId('overview-after-stale-note')).toHaveTextContent(
      '前の段階を作り直すと、この後の段階も古くなることがあります。',
    )
  })

  it('問題のページを読み直している間も, 段階の並びは直前の値の目印を出したままにする', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    // 実験が読めず「再読み込み」のボタンが出る値
    studio.reply = { status: 200, body: { ...partedOverview(), experiments: null } }
    window.history.replaceState(null, '', `/overview?project=111111111111&${WEATHER}`)
    render(<Shell />)
    const bar = screen.getByRole('navigation', { name: '段階' })
    const data = () => within(bar).getByRole('link', { name: /^データの分析/ })
    await waitFor(() => expect(data()).toHaveAttribute('data-state', 'done'))

    // 読み直しの応答を止めている間も, 目印は消えない
    let release = () => {}
    progress.hold['111111111111'] = new Promise<void>((resolve) => {
      release = resolve
    })
    const count = studio.urls.length
    fireEvent.click(screen.getByRole('button', { name: '再読み込み' }))
    await waitFor(() => expect(studio.urls.length).toBeGreaterThan(count))
    expect(screen.getByText('問題を読み込んでいます。')).toBeInTheDocument()
    expect(data()).toHaveAttribute('data-state', 'done')
    act(() => release())
    await waitFor(() => expect(screen.queryByText('問題を読み込んでいます。')).toBeNull())
    expect(data()).toHaveAttribute('data-state', 'done')
  })

  it('直に開くと URL の問題で開き, 一覧に無い問題は「この問題は一覧にありません。」', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    studio.reply = { status: 404, body: { detail: 'この問題は一覧にありません。' } }
    window.history.replaceState(null, '', '/overview?project=222222222222')
    render(<Shell />)
    expect(await screen.findByText('この問題は一覧にありません。')).toBeInTheDocument()
    const list = screen.getByRole('link', { name: '問題の一覧を開く' })
    expect(list).toHaveAttribute('href', '/')
    // 押すと, 一覧に無い問題を URL から外してからホームへ移る
    fireEvent.click(list)
    expect(await screen.findByRole('heading', { name: 'ML-Studio へようこそ' })).toBeInTheDocument()
    expect(window.location.pathname + window.location.search).toBe('/')
    expect(screen.getByRole('combobox', { name: '問題' })).toHaveValue('')
  })

  it('問題が決まらなければホームへ移し, localStorage の問題があればそれで開く', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    window.history.replaceState(null, '', '/overview')
    render(<Shell />)
    await screen.findByRole('heading', { name: 'ML-Studio へようこそ' })
    expect(window.location.pathname).toBe('/')
    cleanup()

    localStorage.setItem('studio-project', '111111111111')
    window.history.replaceState(null, '', '/overview/')
    render(<Shell />)
    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe(
        '/overview?project=111111111111',
      ),
    )
  })

  it('問題の欄を「-」にするとホームへ移り, 履歴は 1 つだけ増える', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    studio.reply = { status: 200, body: { ...partedOverview(), parts: [], part_progress: [] } }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    render(<Shell />)
    const before = window.history.length
    fireEvent.change(await screen.findByRole('combobox', { name: '問題' }), {
      target: { value: '' },
    })
    await screen.findByRole('heading', { name: 'ML-Studio へようこそ' })
    expect(window.location.pathname + window.location.search).toBe('/')
    // 問題を外した問題のページの履歴は置き換えるので, 戻ると問題のページに戻る
    expect(window.history.length).toBe(before + 1)
    window.history.back()
    await waitFor(() =>
      expect(window.location.pathname + window.location.search).toBe(
        '/overview?project=111111111111',
      ),
    )
    expect(await screen.findByRole('heading', { level: 1, name: '傘' })).toBeInTheDocument()
  })

  it('推論の結果の行は, 意思決定の後の答えと結論の画面と同じ良し悪しのラベルを出す', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    const body = partedOverview()
    body.results.items = [
      {
        ...body.results.items[0]!,
        brief: {
          decided: '2026-12-12 は傘を持っていく。',
          verdict: 'unknown',
          level: 'unclear',
          reason: '',
          next: '',
        },
        experiment_verdict: { level: 'good', reason: '比べる相手を上回りました' },
      },
    ]
    studio.reply = { status: 200, body }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    render(<Shell />)
    const results = await screen.findByRole('region', { name: '推論の結果' })
    const row = within(results).getByText('2026-12-12 は傘を持っていく。').closest('li')
    expect(row).not.toBeNull()
    // 学習の評価でなく, 結論の良し悪しを出す
    expect(within(row!).getByText('この結果: 注意')).toHaveAttribute('data-verdict', 'unclear')
    // 黄はバッジのすぐ後に理由の文の頭を出す
    expect(within(row!).getByText('差がはっきりしない')).toHaveAttribute('data-verdict-head')
    expect(within(row!).queryByText('比べる相手を上回りました')).toBeNull()
    // 注意の結果は失敗でないので, 最新の結果の欄は赤の枠にしない
    expect(screen.getByRole('region', { name: '最新の結果' })).not.toHaveAttribute('data-failed')
  })

  it('失敗した推論の結果は「決めたこと」を灰の文字で出し, 最新の結果を赤の枠にする', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    const body = partedOverview()
    body.results.items = [
      {
        ...body.results.items[0]!,
        chain: null as unknown as (typeof body.results.items)[0]['chain'],
        brief: {
          decided: '12 件のうち 12 件を選ぶ。',
          verdict: 'unreliable',
          level: 'bad',
          reason: '',
          next: '',
        },
        experiment_verdict: { level: 'good', reason: '比べる相手を上回りました' },
      },
    ]
    studio.reply = { status: 200, body: { ...body, parts: [], part_progress: [] } }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    render(<Shell />)
    const latest = await screen.findByRole('region', { name: '最新の結果' })
    expect(latest).toHaveAttribute('data-failed', 'true')
    expect(latest).toHaveTextContent('この結論は当てにできません。')
    // 段が 1 つの問題では, 実験の小見出しに段を付けない
    expect(within(latest).getByText('実験', { selector: 'h3' })).toBeInTheDocument()
    for (const scope of [latest, screen.getByRole('region', { name: '推論の結果' })]) {
      const decided = within(scope).getByText('12 件のうち 12 件を選ぶ。')
      expect(decided).toHaveAttribute('data-failed-decided')
      expect(decided).toHaveClass('text-ink-3')
      expect(within(scope).getByText('この結果: 失敗')).toHaveAttribute('data-verdict', 'bad')
    }
  })

  it('実験も推論の結果も無い問題では, 最新の結果の欄を出さない', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    studio.reply = {
      status: 200,
      body: {
        ...partedOverview(),
        parts: [],
        part_progress: [],
        experiments: [{ part: null, items: [], more: false, path: null }],
        results: { items: [], more: false },
      },
    }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    render(<Shell />)
    await screen.findByRole('region', { name: '推論の結果' })
    expect(screen.queryByRole('region', { name: '最新の結果' })).toBeNull()
  })

  it('段が 1 つの問題では, 済んだ段階を 1 行に畳み, 手を入れる段階だけを上に出す', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    const done = mark('done', '済みました。')
    const all = { problem: done, data: done, model: done, train: done, infer: done }
    studio.reply = {
      status: 200,
      body: { ...partedOverview(), parts: [], part_progress: [], progress: all },
    }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    render(<Shell />)
    const folded = await screen.findByText('推論まで済みました (5 つの段階が全て済み)')
    expect(folded.closest('details')).not.toHaveAttribute('open')
    cleanup()

    // 後ろの段階が全て不要 (機械学習を使わない) なら, 推論まで済んだとは出さない
    const skip = mark('skip', '')
    studio.reply = {
      status: 200,
      body: {
        ...partedOverview(),
        parts: [],
        part_progress: [],
        progress: { problem: done, data: skip, model: skip, train: skip, infer: skip },
      },
    }
    render(<Shell />)
    await screen.findByText('問題の設定で終えました (後ろの段階は不要)')
    cleanup()

    // 推論だけ古いときは, 推論の行を開いて上に出し, 済んだ 4 つを畳む
    studio.reply = {
      status: 200,
      body: {
        ...partedOverview(),
        parts: [],
        part_progress: [],
        progress: { ...all, infer: mark('stale', '学習をやり直しました。') },
      },
    }
    render(<Shell />)
    const section = await screen.findByRole('region', { name: '進み具合' })
    const infer = within(section).getByTestId('overview-row-infer')
    expect(infer.closest('details')).toBeNull()
    const rest = within(section).getByTestId('overview-done-stages')
    expect(rest).not.toHaveAttribute('open')
    expect(rest).toHaveTextContent(
      '済んだ段階: 問題の設定、データの分析、モデルの作成・選定、学習・評価',
    )
    expect(within(rest).getByTestId('overview-row-problem')).toBeInTheDocument()
    cleanup()

    // 2 つだけ済んだときは, 済んだ段階の名前を並べた 1 行に畳む
    studio.reply = {
      status: 200,
      body: {
        ...partedOverview(),
        parts: [],
        part_progress: [],
        progress: {
          problem: done,
          data: done,
          model: mark('none', 'モデルの定義がありません。'),
          train: mark('none'),
          infer: mark('none'),
        },
      },
    }
    render(<Shell />)
    const partly = await screen.findByTestId('overview-done-stages')
    expect(partly.querySelector('summary')).toHaveTextContent(
      /^済んだ段階: 問題の設定、データの分析$/,
    )
    expect(partly).not.toHaveAttribute('open')
    const open = within(screen.getByRole('region', { name: '進み具合' }))
    for (const stage of ['model', 'train', 'infer'])
      expect(open.getByTestId(`overview-row-${stage}`).closest('details')).toBeNull()
  })

  it('段階の進みが読めないときも, 進み具合の欄に読めなかったことと再読み込みを出す', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.reply = { status: 200, body: { ...partedOverview(), progress: null } }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    render(<Shell />)
    const section = await screen.findByRole('region', { name: '段ごとの進み具合' })
    expect(section).toHaveTextContent('段階の進みが読めませんでした。再読み込みしてください。')
    expect(within(section).getByRole('button', { name: '再読み込み' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: '次にすること' })).toHaveTextContent(
      '読めない段階があるので、次にすることを選べませんでした。再読み込みしてください。',
    )
    // 文の横に首をかしげるエミルを 1 つだけ出す
    const emil = within(screen.getByRole('region', { name: '次にすること' })).getByTestId('emil')
    expect(emil).toHaveAttribute('data-pose', 'tilt')
    expect(screen.getAllByTestId('emil')).toHaveLength(1)
  })

  it('推論は前の段が済んでいなければ未着手, 全ての段が済んだのに前提が不足なら前提が不足と理由を出す', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    const blocked = mark('blocked', '問題の設定が仕上がっていません。', { back: 'problem' })
    const body = partedOverview()
    studio.reply = {
      status: 200,
      body: { ...body, progress: { ...body.progress, infer: blocked } },
    }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    render(<Shell />)
    const infer = await screen.findByTestId('overview-infer')
    expect(within(infer).getByTestId('overview-row-infer')).toHaveAttribute('data-state', 'none')
    expect(infer).toHaveTextContent('全ての段の学習が済むと、段をつないで推論できます。')
    cleanup()

    const done = mark('done', '済みました。')
    const finished = { problem: done, data: done, model: done, train: done }
    studio.reply = {
      status: 200,
      body: {
        ...body,
        progress: { ...body.progress, infer: blocked },
        part_progress: [
          { part: '天気', progress: finished },
          { part: '傘が要るか', progress: finished },
        ],
      },
    }
    render(<Shell />)
    const row = await screen.findByTestId('overview-row-infer')
    expect(row).toHaveAttribute('data-state', 'blocked')
    expect(row).toHaveTextContent('問題の設定が仕上がっていません。')
  })

  it('実験が多い段は「全ての実験を見る」で学習・評価の段階を開き, 段の並びに無い段は番号を付けない', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    const body = partedOverview()
    studio.reply = {
      status: 200,
      body: {
        ...body,
        experiments: [
          { ...body.experiments[0], more: true },
          { part: '消した段', items: [], more: false, path: null },
          { part: null, items: [], more: false, path: null },
        ],
      },
    }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    render(<Shell />)
    const all = await screen.findByRole('link', { name: '全ての実験を見る' })
    expect(screen.getByText('消した段')).toBeInTheDocument()
    expect(screen.getByText('どの段か分からない実験')).toBeInTheDocument()
    fireEvent.click(all)
    await waitForStage('ML-Dashboard')
    expect(window.location.pathname).toBe('/train/projects/p')
  })

  it('読めないときは再読み込みのボタンで読み直す', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    studio.reply = { status: 502, body: { detail: '応答しません。' } }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    render(<Shell />)
    expect(
      await screen.findByText('問題が読めませんでした。再読み込みしてください。'),
    ).toBeInTheDocument()
    studio.reply = { status: 200, body: { ...partedOverview(), parts: [], part_progress: [] } }
    fireEvent.click(screen.getByRole('button', { name: '再読み込み' }))
    expect(await screen.findByRole('heading', { level: 2, name: '進み具合' })).toBeInTheDocument()
    expect(studio.urls).toHaveLength(2)
  })

  it('問題が 401 のときは, どの URL を開けば入れるかを出す', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    studio.reply = { status: 401, body: { detail: SIGN_IN_NEEDED } }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    render(<Shell />)
    expect(await screen.findByText(SIGN_IN_NEEDED)).toBeInTheDocument()
    expect(
      screen.queryByText('問題が読めませんでした。再読み込みしてください。'),
    ).not.toBeInTheDocument()
    expect(within(screen.getByRole('alert')).getByTestId('emil')).toHaveAttribute(
      'data-pose',
      'tilt',
    )
  })

  it('401 でない読めない応答と, 一覧に無い問題ではエミルを出さない', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    studio.reply = { status: 502, body: { detail: 'Bad Gateway' } }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    render(<Shell />)
    expect(
      await screen.findByText('問題が読めませんでした。再読み込みしてください。'),
    ).toBeInTheDocument()
    expect(screen.queryByTestId('emil')).toBeNull()
  })

  it('開けない問題では, 直し方の文の横に首をかしげるエミルを出す', async () => {
    mockProblems([{ id: '111111111111', name: '壊れた問題', parts: [] }])
    studio.reply = {
      status: 200,
      body: { ...derivedOverview('111111111111'), broken: true, progress: null },
    }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    render(<Shell />)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('この問題は開けません。問題の設定の段階で直してください。')
    expect(within(alert).getByTestId('emil')).toHaveAttribute('data-pose', 'tilt')
    expect(screen.getAllByTestId('emil')).toHaveLength(1)
  })
})

describe('段をまたぐ次にすることのバー', () => {
  /** 次にすることのバー */
  const bar = () => screen.getByRole('region', { name: '次にすること' })

  it('1 段目が済み 2 段目が手付かずなら 2 段目の段階を出し, 押すと段も替えてその段階を開く', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.reply = { status: 200, body: partedOverview() }
    // 1 段目の学習・評価の段階にいる (段の欄は 1 段目)
    window.history.replaceState(null, '', `/train?project=111111111111&${WEATHER}`)
    await renderShell()
    expect(await screen.findByRole('combobox', { name: '段' })).toHaveValue('天気')

    // 推論へは誘わず, 2 段目のデータの分析を出す. 段の欄 (1 段目) と違う段なので, 題の頭で段を替えると書く
    await waitFor(() => expect(bar()).toHaveTextContent('データセットを書き出す'))
    expect(within(bar()).getByTestId('next-step-part')).toHaveTextContent('2 段目「傘が要るか」')
    expect(within(bar()).getByTestId('next-step-title')).toHaveTextContent(
      /^2 段目「傘が要るか」に切り替えて、データの分析の段階で、データセットを書き出す$/,
    )
    expect(studio.urls).toContain('/api/studio/problems/111111111111')
    // 段階の並びは開いている段 (1 段目) の進みなので, 別の段の段階を目立たせない
    const nav = screen.getByRole('navigation', { name: '段階' })
    expect(within(nav).queryByRole('link', { name: /次にする段階/ })).toBeNull()

    // ボタンの読み上げの名前に段の名前を入れる. 押すと段が 2 段目に替わり, 段階の中の行き先が開く
    const button = within(bar()).getByRole('link', {
      name: '2 段目「傘が要るか」で、データの分析の段階を開いて、データセットを書き出す',
    })
    expect(button).toHaveTextContent('データセットを書き出す')
    fireEvent.click(button)
    await waitForStage('ML-Fathom')
    expect(window.location.pathname + window.location.search).toBe(
      `/data/datasets?project=111111111111&${UMBRELLA}`,
    )
    expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('傘が要るか')
    expect(stage.props?.part).toBe('傘が要るか')
    // 行き先に着いたら, ボタンの代わりに「この画面で、」と出す
    await waitFor(() =>
      expect(within(bar()).getByTestId('next-step-title')).toHaveTextContent(
        'この画面で、データセットを書き出す',
      ),
    )
    // 「この画面で、」の題も, 本文とは別の段落に出す
    expect(within(bar()).getByTestId('next-step-title').tagName).toBe('P')
    expect(within(bar()).getByTestId('next-step-detail')).not.toHaveTextContent('この画面で、')
    expect(within(bar()).queryByRole('link')).toBeNull()
  })

  it('開いている段の別の段階の次にすることは, 題の頭に段の名前を付けて段を替えるとは書かない', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.reply = { status: 200, body: partedOverview() }
    window.history.replaceState(null, '', `/problem?project=111111111111&${UMBRELLA}`)
    await renderShell()
    await waitFor(() =>
      expect(within(bar()).getByTestId('next-step-title')).toHaveTextContent(
        /^2 段目「傘が要るか」のデータの分析の段階で、データセットを書き出す$/,
      ),
    )
    // 3 行目は行き先へ移るボタン
    expect(within(bar()).getByRole('link')).toHaveTextContent('データセットを書き出す')
    expect(within(bar()).queryByTestId('next-step-here')).toBeNull()
  })

  it('別の段の同じ段階にいるときもボタンを出し, 押すと段だけを替える', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    const body = partedOverview()
    const open = mark('none', 'データセットがありません。')
    studio.reply = {
      status: 200,
      body: {
        ...body,
        part_progress: [
          body.part_progress[0],
          {
            part: '傘が要るか',
            progress: { ...body.part_progress[1]!.progress, data: open },
          },
        ],
      },
    }
    window.history.replaceState(null, '', `/data?project=111111111111&${WEATHER}`)
    await renderShell()
    // 段階を開くだけの既定の文. 1 段目のデータの分析にいても, 2 段目のものなのでボタンを出す
    const button = await within(
      await screen.findByRole('region', { name: '次にすること' }),
    ).findByRole('link', { name: '2 段目「傘が要るか」で、データの分析を開く' })
    expect(button).toHaveTextContent('データの分析を開く')
    const mounts = stage.mounts
    fireEvent.click(button)
    await waitFor(() => expect(stage.props?.part).toBe('傘が要るか'))
    expect(window.location.pathname).toBe('/data')
    // 段が替わったので部品を作り直す
    expect(stage.mounts).toBeGreaterThan(mounts)
    await waitFor(() => expect(within(bar()).queryByRole('link')).toBeNull())
  })

  it('全ての段が済めば推論を出し, 段の名前は出さない. 部品の onProgressChange で読み直す', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    const body = partedOverview()
    const done = mark('done', '済みました。')
    const finished = { problem: done, data: done, model: done, train: done }
    studio.reply = {
      status: 200,
      body: {
        ...body,
        part_progress: [
          { part: '天気', progress: finished },
          { part: '傘が要るか', progress: finished },
        ],
      },
    }
    window.history.replaceState(null, '', '/train?project=111111111111')
    await renderShell()
    const link = await within(
      await screen.findByRole('region', { name: '次にすること' }),
    ).findByRole('link', { name: '推論を開く' })
    expect(link).toBeInTheDocument()
    expect(within(bar()).queryByTestId('next-step-part')).toBeNull()

    const count = studio.urls.length
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() => expect(studio.urls.length).toBe(count + 1))
  })

  /** 全ての段が済んだ応答と, 2 段目の問題の設定だけが古くなった応答 (読み方を変えた直後) */
  function umbrellaReplies() {
    const body = partedOverview()
    const done = mark('done', '済みました。')
    const finished = { problem: done, data: done, model: done, train: done }
    const all = {
      ...body,
      part_progress: [
        { part: '天気', progress: finished },
        { part: '傘が要るか', progress: finished },
      ],
    }
    const stale = {
      ...all,
      part_progress: [
        { part: '天気', progress: finished },
        {
          part: '傘が要るか',
          progress: {
            ...finished,
            problem: mark('stale', '書き出した後に問題の答えが変わりました。', {
              label: '書き出し直す',
              detail: '書き出した後に問題の答えが変わりました。',
              path: '/?section=5&handoff=1&export=1',
              part: '傘が要るか',
            }),
          },
        },
      ],
    }
    return { all, stale }
  }

  it('問題の設定の段階で次にすることが別の段を指すように替わると, 段の欄もその段に合わせる', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    const { all, stale } = umbrellaReplies()
    studio.reply = { status: 200, body: all }
    window.history.replaceState(null, '', '/problem?project=111111111111')
    await renderShell()
    const part = await screen.findByRole('combobox', { name: '段' })
    await within(await screen.findByRole('region', { name: '次にすること' })).findByRole('link', {
      name: '推論を開く',
    })
    expect(part).toHaveValue('天気')
    const mounts = stage.mounts
    const entries = window.history.length

    // 2 段目の読み方を変えると, 次にすることが 2 段目の書き出し直しになり, 段の欄も 2 段目に替わる
    studio.reply = { status: 200, body: stale }
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() => expect(part).toHaveValue('傘が要るか'))
    expect(stage.props?.part).toBe('傘が要るか')
    expect(within(bar()).getByTestId('next-step-part')).toHaveTextContent('2 段目「傘が要るか」')
    // 問題の設定の段階の画面は作り直さない (答えている途中の状態を消さないため)
    expect(stage.mounts).toBe(mounts)
    // 履歴を増やさずに URL の段を置き換える
    await waitFor(() => expect(urlPart()).toBe('傘が要るか'))
    expect(window.history.length).toBe(entries)

    // 使う人が欄で 1 段目に戻したら, 次にすることが同じ間は 2 段目に戻さない
    fireEvent.change(part, { target: { value: '天気' } })
    const count = studio.urls.length
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() => expect(studio.urls.length).toBeGreaterThan(count))
    await waitFor(() => expect(within(bar()).getByTestId('next-step-part')).toBeInTheDocument())
    expect(part).toHaveValue('天気')

    // 段と段階が同じまま本文だけが替わっても, 2 段目に戻さない
    const changed = structuredClone(stale)
    const umbrella = changed.part_progress[1]!.progress.problem
    changed.part_progress[1]!.progress.problem = {
      ...umbrella,
      summary: '答えが変わりました。',
      next: { ...(umbrella.next as object), detail: '答えが変わりました。' },
    }
    studio.reply = { status: 200, body: changed }
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() =>
      expect(within(bar()).getByTestId('next-step-detail')).toHaveTextContent(
        '答えが変わりました。',
      ),
    )
    expect(part).toHaveValue('天気')
  })

  it('段の並びが次にすることより遅れて届いたときも, 届いた後に段の欄を合わせる', async () => {
    // 最初の一覧は 2 段目をまだ持たない. 読み直した一覧で 2 段目が届く
    mockProblems(
      [{ id: '111111111111', name: '傘', parts: ['天気', '1 段目の次'] }],
      [{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }],
    )
    const { all, stale } = umbrellaReplies()
    studio.reply = { status: 200, body: all }
    window.history.replaceState(null, '', '/problem?project=111111111111')
    await renderShell()
    const part = await screen.findByRole('combobox', { name: '段' })
    await within(await screen.findByRole('region', { name: '次にすること' })).findByRole('link', {
      name: '推論を開く',
    })

    // 次にすることが 2 段目を指しても, 段の並びに無い間は合わせない
    studio.reply = { status: 200, body: stale }
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() =>
      expect(within(bar()).getByTestId('next-step-part')).toHaveTextContent('2 段目「傘が要るか」'),
    )
    expect(part).toHaveValue('天気')

    // 段の並びが届くと合わせる
    act(() => stage.props?.onProjectsChange())
    await waitFor(() => expect(part).toHaveValue('傘が要るか'))
  })

  it('段を足した直後に欄で選んだ段を, 遅れて届いた段に分けた問題の値で引き戻さない', async () => {
    // 段が 1 つの問題の値を見た後に段を足し, 一覧が先に 2 段を返す. 問題の値は後から届く
    mockProblems(
      [{ id: '111111111111', name: '傘', parts: [] }],
      [{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }],
    )
    const body = partedOverview()
    const single = {
      ...body,
      parts: [],
      part_progress: [],
      progress: { ...body.progress, problem: mark('none', '答えていません。') },
    }
    studio.reply = { status: 200, body: single }
    window.history.replaceState(null, '', '/problem?project=111111111111')
    await renderShell()
    await waitFor(() =>
      expect(within(bar()).getByTestId('next-step-detail')).toHaveTextContent('答えていません。'),
    )
    expect(screen.queryByRole('combobox', { name: '段' })).toBeNull()

    // 一覧だけが届いて段の欄が出る. 使う人が 2 段目を選ぶ
    act(() => stage.props?.onProjectsChange())
    const part = await screen.findByRole('combobox', { name: '段' })
    fireEvent.change(part, { target: { value: '傘が要るか' } })
    expect(part).toHaveValue('傘が要るか')

    // 1 段目の問題の設定を指す, 段に分けた問題の値が後から届いても, 選んだ段のまま
    const parted = {
      ...body,
      part_progress: [
        {
          part: '天気',
          progress: {
            ...body.part_progress[0]!.progress,
            problem: mark('none', '答えていません。'),
          },
        },
        body.part_progress[1]!,
      ],
    }
    studio.reply = { status: 200, body: parted }
    const count = studio.urls.length
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() => expect(studio.urls.length).toBeGreaterThan(count))
    await waitFor(() =>
      expect(within(bar()).getByTestId('next-step-part')).toHaveTextContent('1 段目「天気」'),
    )
    expect(part).toHaveValue('傘が要るか')
  })

  it('開いた直後と問題の設定でない段階では, 次にすることが別の段を指しても段の欄を替えない', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    const { all, stale } = umbrellaReplies()
    // 開いた直後に別の段を指していても, URL の段 (1 段目) のまま
    studio.reply = { status: 200, body: stale }
    window.history.replaceState(null, '', `/problem?project=111111111111&${WEATHER}`)
    await renderShell()
    const part = await screen.findByRole('combobox', { name: '段' })
    await waitFor(() =>
      expect(within(bar()).getByTestId('next-step-part')).toHaveTextContent('2 段目「傘が要るか」'),
    )
    expect(part).toHaveValue('天気')
    cleanup()

    // 学習・評価の段階では, 次にすることが替わっても段の欄を替えない (段を替えると画面を作り直すため)
    studio.reply = { status: 200, body: all }
    window.history.replaceState(null, '', '/train?project=111111111111')
    await renderShell()
    const trainPart = await screen.findByRole('combobox', { name: '段' })
    await within(await screen.findByRole('region', { name: '次にすること' })).findByRole('link', {
      name: '推論を開く',
    })
    studio.reply = { status: 200, body: stale }
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() =>
      expect(within(bar()).getByTestId('next-step-part')).toHaveTextContent('2 段目「傘が要るか」'),
    )
    expect(trainPart).toHaveValue('天気')
  })

  it('推論の結果の URL を直接開くと, 段の欄をその結果が答えを出す段に合わせ, 選び直した段は引き戻さない', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    const body = partedOverview()
    // 1 段目の推論パッケージを単独で使った結果も足す
    const items: Record<string, unknown>[] = body.results.items
    items.push({
      ...body.results.items[0]!,
      id: 'cccccccccccc',
      part: '天気',
      chain: null,
      path: '/results/cccccccccccc',
    })
    studio.reply = { status: 200, body }
    // 段をつないだ結果は, 最終の答えを決める段 (2 段目) に合わせる
    window.history.replaceState(null, '', '/infer/results/bbbbbbbbbbbb?project=111111111111')
    await renderShell()
    const part = await screen.findByRole('combobox', { name: '段' })
    await waitFor(() => expect(part).toHaveValue('傘が要るか'))
    await waitFor(() => expect(urlPart()).toBe('傘が要るか'))

    // 使う人が欄で 1 段目に戻したら, 同じ URL にいる間は 2 段目に戻さない
    fireEvent.change(part, { target: { value: '天気' } })
    const count = studio.urls.length
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() => expect(studio.urls.length).toBeGreaterThan(count))
    expect(part).toHaveValue('天気')
    cleanup()

    // 段の推論パッケージを単独で使った結果は, 次にすることの段 (2 段目) より結果の段を出す
    window.history.replaceState(null, '', '/infer/results/cccccccccccc?project=111111111111')
    await renderShell()
    const single = await screen.findByRole('combobox', { name: '段' })
    await waitFor(() => expect(studio.urls).toContain('/api/studio/problems/111111111111'))
    await waitFor(() => expect(single).toHaveValue('天気'))
    cleanup()

    // 結果でない推論の段階の画面では, URL の段のままにする
    window.history.replaceState(null, '', `/infer?project=111111111111&${UMBRELLA}`)
    await renderShell()
    const top = await screen.findByRole('combobox', { name: '段' })
    const before = studio.urls.length
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() => expect(studio.urls.length).toBeGreaterThan(before))
    expect(top).toHaveValue('傘が要るか')
  })

  /** 段をつないだ結果 (2 段目) と, 1 段目の推論パッケージを単独で使った結果を持つ問題のページの応答 */
  function resultsOverview() {
    const body = partedOverview()
    const items: Record<string, unknown>[] = body.results.items
    items.push({
      ...body.results.items[0]!,
      id: 'cccccccccccc',
      part: '天気',
      chain: null,
      path: '/results/cccccccccccc',
    })
    return body
  }
  const chainUrl = '/infer/results/bbbbbbbbbbbb?project=111111111111'
  const singleUrl = '/infer/results/cccccccccccc?project=111111111111'
  /** 読み直した値を描き終えるまで待つ */
  const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 50)))

  it('結果の段に合わせるのは初めて来た URL だけで, A → B → A と戻っても A では合わせない', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.reply = { status: 200, body: resultsOverview() }
    window.history.replaceState(null, '', singleUrl)
    await renderShell()
    const part = await screen.findByRole('combobox', { name: '段' })
    await waitFor(() => expect(part).toHaveValue('天気'))

    // 部品のルーターで B (2 段目の結果) へ移ると, 初めての URL なので合わせる
    act(() => window.history.pushState(null, '', chainUrl))
    await waitFor(() => expect(part).toHaveValue('傘が要るか'))

    // 部品のルーターで A へ移っても, 一度合わせた URL なので合わせない
    act(() => window.history.pushState(null, '', singleUrl))
    const count = studio.urls.length
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() => expect(studio.urls.length).toBeGreaterThan(count))
    await settle()
    expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('傘が要るか')
  })

  it('ブラウザの戻る, 進むで初めて来た結果の URL では, URL の段を優先する', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.reply = { status: 200, body: resultsOverview() }
    // 1 段目の結果の URL に 2 段目を入れ, 推論の段階の頭 (1 段目) へ進んだ所で開く
    window.history.replaceState(null, '', `${singleUrl}&${UMBRELLA}`)
    window.history.pushState(null, '', `/infer?project=111111111111&${WEATHER}`)
    await renderShell()
    const part = await screen.findByRole('combobox', { name: '段' })
    await waitFor(() => expect(studio.urls).toContain('/api/studio/problems/111111111111'))
    await settle()
    expect(part).toHaveValue('天気')

    // ブラウザの戻るで移ると, 結果の段 (1 段目) でなく URL の段 (2 段目) にする
    window.history.back()
    await waitFor(() => expect(window.location.pathname).toBe('/infer/results/cccccccccccc'))
    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('傘が要るか'),
    )
    const count = studio.urls.length
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() => expect(studio.urls.length).toBeGreaterThan(count))
    await settle()
    expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('傘が要るか')
  })

  it('ブラウザの戻るで段の無い履歴へ移ったときは, 一度合わせた結果の URL でも結果の段に合わせ直す', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.reply = { status: 200, body: resultsOverview() }
    // 推論の段階の頭から, 部品のルーターで 1 段目の結果を開く
    window.history.replaceState(null, '', '/infer?project=111111111111')
    await renderShell()
    const part = await screen.findByRole('combobox', { name: '段' })
    await waitFor(() => expect(studio.urls).toContain('/api/studio/problems/111111111111'))
    act(() => window.history.pushState({ usr: null, key: 'a', idx: 1 }, '', singleUrl))
    await settle()
    expect(part).toHaveValue('天気')

    // 部品のルーターで 2 段目の結果へ移ると, 段の欄が 2 段目に替わる
    act(() => window.history.pushState({ usr: null, key: 'b', idx: 2 }, '', chainUrl))
    await waitFor(() => expect(part).toHaveValue('傘が要るか'))

    // ブラウザの戻るで段の無い 1 段目の結果の履歴へ移ると, 1 段目に合わせ直す
    window.history.back()
    await waitFor(() => expect(window.location.pathname).toBe('/infer/results/cccccccccccc'))
    await waitFor(() => expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('天気'))
  })

  it('結果の画面で段の欄を結果の段に合わせても, 推論の段階の部品を作り直さない', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    // 推論した直後で, 問題のページの値の一覧にまだ結果が無い (URL に段が無いので, 次にすることの段で開く)
    const empty = partedOverview()
    empty.results.items = []
    studio.reply = { status: 200, body: empty }
    window.history.replaceState(null, '', singleUrl)
    await renderShell()
    const part = await screen.findByRole('combobox', { name: '段' })
    await waitFor(() => expect(studio.urls).toContain('/api/studio/problems/111111111111'))
    await settle()
    expect(part).toHaveValue('傘が要るか')
    await waitFor(() => expect(stage.mounts).toBe(1))

    // 結果が一覧に届くと段の欄を結果の段 (1 段目) に合わせるが, 部品は作り直さない
    // (作り直すと, 結果の画面で開いた欄や書きかけの名前が消えるため)
    studio.reply = { status: 200, body: resultsOverview() }
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() => expect(part).toHaveValue('天気'))
    await waitFor(() => expect(urlPart()).toBe('天気'))
    await settle()
    expect(stage.mounts).toBe(1)
    expect(stage.props?.part).toBe('天気')
  })

  it('結果が一覧に届く前に段の欄を触ったら, 届いた後も結果の段に合わせない', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    // 推論した直後で, 問題のページの値の一覧にまだ結果が無い
    const empty = partedOverview()
    empty.results.items = []
    studio.reply = { status: 200, body: empty }
    // URL に段が無いので, 次にすることの段 (2 段目) で開く
    window.history.replaceState(null, '', singleUrl)
    await renderShell()
    const part = await screen.findByRole('combobox', { name: '段' })
    await waitFor(() => expect(studio.urls).toContain('/api/studio/problems/111111111111'))
    await settle()
    expect(part).toHaveValue('傘が要るか')
    fireEvent.change(part, { target: { value: '天気' } })
    fireEvent.change(part, { target: { value: '傘が要るか' } })

    // 一覧が届いても, 使う人が触った段のまま
    studio.reply = { status: 200, body: resultsOverview() }
    const count = studio.urls.length
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() => expect(studio.urls.length).toBeGreaterThan(count))
    await settle()
    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('傘が要るか'),
    )
  })

  it('戻るで前の段に戻り, 進むで次にすることの段に戻る', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.reply = { status: 200, body: partedOverview() }
    window.history.replaceState(null, '', `/train?project=111111111111&${WEATHER}`)
    await renderShell()
    const part = await screen.findByRole('combobox', { name: '段' })
    expect(part).toHaveValue('天気')
    fireEvent.click(
      await within(await screen.findByRole('region', { name: '次にすること' })).findByRole('link', {
        name: '2 段目「傘が要るか」で、データの分析の段階を開いて、データセットを書き出す',
      }),
    )
    await waitForStage('ML-Fathom')
    expect(part).toHaveValue('傘が要るか')

    // 戻ると, 学習・評価の段階に戻り, 段も前の段に戻る
    window.history.back()
    await waitFor(() => expect(window.location.pathname).toBe('/train'))
    await waitFor(() => expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('天気'))
    await waitFor(() => expect(stage.props?.part).toBe('天気'))
    // 進むと, 段も次にすることの段に戻る
    window.history.forward()
    await waitFor(() => expect(window.location.pathname).toBe('/data/datasets'))
    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: '段' })).toHaveValue('傘が要るか'),
    )
  })

  it('遅れて届いた前の問題の応答で, 選び直した問題のバーを上書きしない', async () => {
    mockProblems([
      { id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] },
      { id: '222222222222', name: '解約', parts: [] },
    ])
    studio.byId['111111111111'] = { status: 200, body: partedOverview() }
    progress.replies = {
      problem: { status: 200, body: mark('none', '問題の答えが足りません。') },
    }
    let release = () => {}
    progress.hold['111111111111'] = new Promise<void>((resolve) => {
      release = resolve
    })
    // 段は URL で決まっているので, 応答を待たずに段階の画面を出す
    window.history.replaceState(null, '', `/train?project=111111111111&${WEATHER}`)
    await renderShell()
    fireEvent.change(await screen.findByRole('combobox', { name: '問題' }), {
      target: { value: '222222222222' },
    })
    await waitFor(() => expect(bar()).toHaveTextContent('問題の答えが足りません。'))
    await act(async () => release())
    // 前の問題 (段に分けた問題) の応答が届いても, 今の問題のバーのまま
    await waitFor(() => expect(studio.urls).toContain('/api/studio/problems/111111111111'))
    expect(bar()).toHaveTextContent('問題の答えが足りません。')
    expect(within(bar()).queryByTestId('next-step-part')).toBeNull()
  })

  it('読めないときは, 前に読めた値が無ければ出さず, あれば残す', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.reply = { status: 500, body: { detail: '応答しません。' } }
    window.history.replaceState(null, '', '/train?project=111111111111')
    await renderShell()
    await waitFor(() => expect(studio.urls.length).toBeGreaterThan(0))
    expect(screen.queryByRole('region', { name: '次にすること' })).toBeNull()

    // 読めた後に読み直しが失敗しても, 前の値を出したままにする
    studio.reply = { status: 200, body: partedOverview() }
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() => expect(bar()).toHaveTextContent('データセットを書き出す'))
    studio.reply = { status: 500, body: { detail: '応答しません。' } }
    const count = studio.urls.length
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() => expect(studio.urls.length).toBe(count + 1))
    await act(async () => {})
    expect(bar()).toHaveTextContent('データセットを書き出す')
  })

  it('問題の欄を「-」にするとバーを消す', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.reply = { status: 200, body: partedOverview() }
    window.history.replaceState(null, '', '/train?project=111111111111')
    await renderShell()
    await waitFor(() => expect(bar()).toHaveTextContent('データセットを書き出す'))
    fireEvent.change(screen.getByRole('combobox', { name: '問題' }), { target: { value: '' } })
    await waitFor(() => expect(screen.queryByRole('region', { name: '次にすること' })).toBeNull())
  })

  /** 上部のバーの段の欄 */
  const partSelect = () => screen.getByRole('combobox', { name: '段' })

  /** 1 段目の学習・評価からバーで 2 段目のデータの分析へ移る */
  async function openSecondPart() {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.reply = { status: 200, body: partedOverview() }
    window.history.replaceState(null, '', `/train?project=111111111111&${WEATHER}`)
    await renderShell()
    fireEvent.click(
      await within(await screen.findByRole('region', { name: '次にすること' })).findByRole('link', {
        name: '2 段目「傘が要るか」で、データの分析の段階を開いて、データセットを書き出す',
      }),
    )
    await waitForStage('ML-Fathom')
    expect(partSelect()).toHaveValue('傘が要るか')
  }

  it('部品のルーターが履歴を置き換えても増やしても, 段とルーターの state を残す', async () => {
    await openSecondPart()
    // React Router と同じ形の state で置き換える
    act(() => window.history.replaceState({ usr: null, key: 'a', idx: 1 }, '', '/data/x'))
    expect(window.history.state).toMatchObject({ usr: null, key: 'a', idx: 1 })
    expect(urlPart()).toBe('傘が要るか')
    // 増やした履歴にも URL の段を引き継ぐ
    act(() => window.history.pushState({ usr: null, key: 'b', idx: 2 }, '', '/data/y'))
    expect(window.history.state).toMatchObject({ usr: null, key: 'b', idx: 2 })
    expect(urlPart()).toBe('傘が要るか')
    // 戻るの長押しのように 2 つ飛んでも, 段と段階がそろう
    window.history.go(-2)
    await waitFor(() => expect(window.location.pathname).toBe('/train'))
    await waitFor(() => expect(partSelect()).toHaveValue('天気'))
    window.history.go(2)
    await waitFor(() => expect(window.location.pathname).toBe('/data/y'))
    await waitFor(() => expect(partSelect()).toHaveValue('傘が要るか'))
  })

  it('戻ると進むを繰り返しても, 段と段階がそろう', async () => {
    await openSecondPart()
    for (let round = 0; round < 2; round += 1) {
      window.history.back()
      await waitFor(() => expect(window.location.pathname).toBe('/train'))
      await waitFor(() => expect(partSelect()).toHaveValue('天気'))
      window.history.forward()
      await waitFor(() => expect(window.location.pathname).toBe('/data/datasets'))
      await waitFor(() => expect(partSelect()).toHaveValue('傘が要るか'))
    }
    window.history.back()
    await waitFor(() => expect(window.location.pathname).toBe('/train'))
    await waitFor(() => expect(partSelect()).toHaveValue('天気'))
  })

  it('同じ段階の頭で段だけを替えるときも履歴を増やし, 押し直した後も段がそろう', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    const body = partedOverview()
    studio.reply = {
      status: 200,
      body: {
        ...body,
        part_progress: [
          body.part_progress[0],
          {
            part: '傘が要るか',
            progress: { ...body.part_progress[1]!.progress, data: mark('none', 'まだです。') },
          },
        ],
      },
    }
    window.history.replaceState(null, '', `/data?project=111111111111&${WEATHER}`)
    await renderShell()
    fireEvent.click(
      await within(await screen.findByRole('region', { name: '次にすること' })).findByRole('link', {
        name: '2 段目「傘が要るか」で、データの分析を開く',
      }),
    )
    await waitFor(() => expect(partSelect()).toHaveValue('傘が要るか'))
    expect(urlPart()).toBe('傘が要るか')

    // 段階の並びで同じ段階を押し直す (履歴は置き換え, 段は残す)
    fireEvent.click(screen.getByRole('link', { name: /^データの分析/ }))
    await waitForStage('ML-Fathom')
    expect(urlPart()).toBe('傘が要るか')
    // 段を替えた移動は履歴を増やしたので, 戻ると同じ段階の 1 段目の履歴に着く
    window.history.back()
    await waitFor(() => expect(partSelect()).toHaveValue('天気'))
    expect(window.location.pathname + window.location.search).toBe(
      `/data?project=111111111111&${WEATHER}`,
    )
    window.history.forward()
    await waitFor(() => expect(partSelect()).toHaveValue('傘が要るか'))
    expect(window.location.pathname).toBe('/data')
  })

  it('読めた後に 404 が返ったらバーを消す', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] }])
    studio.reply = { status: 200, body: partedOverview() }
    window.history.replaceState(null, '', '/train?project=111111111111')
    await renderShell()
    await waitFor(() => expect(bar()).toHaveTextContent('データセットを書き出す'))
    studio.reply = { status: 404, body: { detail: 'この問題は一覧にありません。' } }
    act(() => stage.props?.onProgressChange?.())
    await waitFor(() => expect(screen.queryByRole('region', { name: '次にすること' })).toBeNull())
  })
})

describe('ホーム', () => {
  /** 一覧の 1 件 (段が 1 つの問題) */
  const singleItem = (id: string, name: string, data = mark('stale', '古い')) => ({
    id,
    name,
    updated_at: '2026-12-09T10:00:00',
    broken: false,
    parts: [],
    progress: {
      problem: mark('done'),
      data,
      model: mark('none'),
      train: mark('none'),
      infer: mark('none'),
    },
    part_progress: [],
  })

  it('問題が無ければ入口を出し, 段階の並びと次にすることのバーを出さない', async () => {
    mockProblems([])
    window.history.replaceState(null, '', '/')
    render(<Shell />)
    expect(await screen.findByRole('heading', { name: 'ML-Studio へようこそ' })).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: '段階' })).toBeNull()
    expect(screen.queryByRole('region', { name: '次にすること' })).toBeNull()
    expect(screen.getByRole('link', { name: 'ML-Studio' })).toHaveAttribute('aria-current', 'page')

    // 「チュートリアルで始める」は欄を最初の章 (はじめに) から開く
    localStorage.setItem('studio-tutorial', JSON.stringify({ open: false, chapter: 5 }))
    fireEvent.click(screen.getByRole('button', { name: 'チュートリアルで始める' }))
    expect(await screen.findByRole('heading', { name: /^0\. / })).toBeInTheDocument()
    // 始めた後は, 欄の中の緑のボタンに譲り, 「チュートリアルで始める」を枠のボタンにする (緑は 1 つだけ)
    expect(screen.getByRole('button', { name: 'チュートリアルで始める' })).not.toHaveClass(
      'bg-primary-bg',
    )
    // 0 章にも台本があるので, 欄の「画面で案内する」を緑にし, 画面の緑をちょうど 1 つにする
    const tutorialPanel = screen.getByRole('complementary', { name: /^0\. / })
    expect(within(tutorialPanel).getByRole('button', { name: '画面で案内する' })).toHaveClass(
      'bg-[var(--primary-bg,#1f883d)]',
    )
    expect(within(tutorialPanel).getByRole('button', { name: '次の章' })).not.toHaveClass(
      'bg-[var(--primary-bg,#1f883d)]',
    )
    expect(
      document.querySelectorAll('.bg-primary-bg, [class*="bg-[var(--primary-bg"]'),
    ).toHaveLength(1)
    // 欄には手順の見出しだけを並べ, 章の説明の全文は「この章の説明を読む」で開いたときだけ出す
    const steps = within(tutorialPanel).getByRole('list', { name: '手順' })
    expect(
      within(steps)
        .getAllByRole('listitem')
        .map((item) => item.textContent),
    ).toEqual(CHAPTERS[0]!.steps.map((step, index) => `${index + 1}. ${step.heading}`))
    expect(tutorialPanel).not.toHaveTextContent('この章で決めること')
    expect(tutorialPanel).not.toHaveTextContent(CHAPTERS[0]!.steps[0]!.text)
    const detail = within(tutorialPanel).getByRole('button', { name: 'この章の説明を読む' })
    expect(detail).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(detail)
    expect(detail).toHaveAttribute('aria-expanded', 'true')
    expect(tutorialPanel).toHaveTextContent('この章で決めること')
    expect(tutorialPanel).toHaveTextContent(CHAPTERS[0]!.steps[0]!.text)
    // 0 章の案内は読むだけの章の文を出し, 「次へ」で次の見出しへ進む. 何も入れない
    expect(tutorialPanel).toHaveTextContent('アプリは画面に何も入れず')
    // 案内の待ち (文を出しておく時間など) は 0 にする (e2e と同じ目印)
    ;(window as unknown as Record<string, unknown>)[INSTANT_GUIDE] = true
    fireEvent.click(within(tutorialPanel).getByRole('button', { name: '画面で案内する' }))
    const bubble = await screen.findByRole('region', { name: '画面の案内' })
    expect(bubble).toHaveTextContent(`1 / ${CHAPTER0_GUIDE.length}`)
    // 吹き出しの文はフェードインで出し, 手順の文を出しきったら最後の文のまま「次へ」を押せる形で止まる
    await waitFor(() => expect(bubble).toHaveTextContent(CHAPTER0_GUIDE[0]!.lines.at(-1)!))
    expect(tutorialPanel).toHaveTextContent(
      '見出しごとに止まるので、吹き出しの「次へ」で次の見出しへ進みます。',
    )
    await waitFor(() => expect(within(bubble).getByRole('button', { name: '次へ' })).toBeEnabled())
    fireEvent.click(within(bubble).getByRole('button', { name: '次へ' }))
    await waitFor(() => expect(bubble).toHaveTextContent(`2 / ${CHAPTER0_GUIDE.length}`))
    // 0 章の案内も見出しの順に進むので, 今の見出しに印を付ける. 0 章の見出しは後の章でする作業の紹介なので,
    // 読み終えた見出しは済みにしない
    const rows0 = within(steps).getAllByRole('listitem')
    expect(rows0[1]).toHaveAttribute('aria-current', 'step')
    expect(rows0.filter((item) => item.textContent?.endsWith('(済み)'))).toEqual([])
    fireEvent.click(within(bubble).getByRole('button', { name: '案内をやめる' }))
    expect(screen.queryByRole('region', { name: '画面の案内' })).toBeNull()

    // 1 章の案内が欄の手順を指したら, その行に今の印を付け, それより前の行を済みにする
    fireEvent.click(within(tutorialPanel).getByRole('button', { name: '次の章' }))
    const chapter1 = screen.getByRole('complementary', { name: /^1\. / })
    fireEvent.click(within(chapter1).getByRole('button', { name: '画面で案内する' }))
    const bubble1 = await screen.findByRole('region', { name: '画面の案内' })
    const pointed = CHAPTER1_GUIDE.findIndex((step) => (step.panelStep ?? 0) > 0)
    const row = CHAPTER1_GUIDE[pointed]!.panelStep!
    for (let index = 1; index <= pointed; index++) {
      await waitFor(() =>
        expect(within(bubble1).getByRole('button', { name: '次へ' })).toBeEnabled(),
      )
      fireEvent.click(within(bubble1).getByRole('button', { name: '次へ' }))
      await waitFor(() =>
        expect(bubble1).toHaveTextContent(`${index + 1} / ${CHAPTER1_GUIDE.length}`),
      )
    }
    const list1 = within(chapter1).getByRole('list', { name: '手順' })
    const rows = within(list1).getAllByRole('listitem')
    expect(rows[row]).toHaveAttribute('aria-current', 'step')
    expect(rows.filter((item) => item.textContent?.endsWith('(済み)'))).toEqual(rows.slice(0, row))
    fireEvent.click(within(bubble1).getByRole('button', { name: '案内をやめる' }))
    // 案内をやめたら印を外す
    expect(within(list1).queryByText(/\(済み\)/)).toBeNull()
    expect(rows[row]).not.toHaveAttribute('aria-current')
    expect(screen.queryByRole('region', { name: '画面の案内' })).toBeNull()

    // 「新しい問題を作る」は問題の設定の段階を問題を選ばずに開く
    fireEvent.click(screen.getByRole('link', { name: '新しい問題を作る' }))
    await waitForStage('ML-Pathfinder')
    expect(window.location.pathname + window.location.search).toBe('/problem')
    expect(stage.props?.project).toBeNull()
  })

  it('問題が無いときの「リポジトリから作る」は, 問題の設定の段階を問題を選ばずに開く', async () => {
    // リポジトリの ml-studio フォルダから作る欄は, 問題の設定の段階の一覧にある
    mockProblems([])
    window.history.replaceState(null, '', '/')
    render(<Shell />)
    await screen.findByRole('heading', { name: 'ML-Studio へようこそ' })
    fireEvent.click(screen.getByRole('link', { name: 'リポジトリから作る' }))
    await waitForStage('ML-Pathfinder')
    expect(window.location.pathname + window.location.search).toBe('/problem')
    expect(stage.props?.project).toBeNull()
  })

  it('localStorage に問題があっても, / はホームを出し, 残した問題を消さない', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    studio.list = { status: 200, body: { items: [singleItem('111111111111', '傘')] } }
    localStorage.setItem('studio-project', '111111111111')
    window.history.replaceState(null, '', '/')
    render(<Shell />)
    expect(await screen.findByRole('heading', { name: '問題の一覧' })).toBeInTheDocument()
    expect(window.location.pathname + window.location.search).toBe('/')
    expect(screen.getByRole('combobox', { name: '問題' })).toHaveValue('')
    expect(localStorage.getItem('studio-project')).toBe('111111111111')
    expect(stage.app).toBeNull()

    // 「新しい問題を作る」で問題を選ばずに段階を開いても, 残した問題を消さない
    fireEvent.click(screen.getByRole('link', { name: '新しい問題を作る' }))
    await waitForStage('ML-Pathfinder')
    expect(stage.props?.project).toBeNull()
    expect(localStorage.getItem('studio-project')).toBe('111111111111')
  })

  it('行のリンクの説明に, 段の数, 古い段階の数, 次にすること, 更新の時刻を入れる', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    studio.list = { status: 200, body: { items: [singleItem('111111111111', '傘')] } }
    window.history.replaceState(null, '', '/')
    render(<Shell />)
    const link = await screen.findByRole('link', { name: '傘' })
    expect(link).toHaveAccessibleDescription(/^古い段階 1 次にすること.+ 更新 /)
  })

  it('ホームのチュートリアルの欄は, 問題の設定でない段階の章では問題を開くよう書き, ボタンを出さない', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    studio.list = { status: 200, body: { items: [singleItem('111111111111', '傘')] } }
    localStorage.setItem('studio-tutorial', JSON.stringify({ open: true, chapter: 5 }))
    window.history.replaceState(null, '', '/')
    render(<Shell />)
    const panel = await screen.findByRole('complementary', { name: /^4\. / })
    expect(panel).toHaveTextContent(
      'この章は「データの分析」の段階でする。まず問題の一覧から問題を開く。',
    )
    expect(within(panel).queryByRole('button', { name: /を開く$/ })).toBeNull()
  })

  it('一覧の行に名前, 段の数, 次にすること, 古い段階の数, 更新の時刻を出し, 押すと問題のページを開く', async () => {
    mockProblems([
      { id: '111111111111', name: '傘', parts: ['天気', '傘が要るか'] },
      { id: '222222222222', name: '売上', parts: [] },
      { id: '333333333333', name: '壊れた問題', parts: [] },
    ])
    const parted = partedOverview()
    studio.list = {
      status: 200,
      body: {
        items: [
          {
            ...parted,
            part_progress: [
              parted.part_progress[0],
              {
                part: '傘が要るか',
                progress: { ...parted.part_progress[1]!.progress, model: mark('stale') },
              },
            ],
          },
          singleItem('222222222222', '売上'),
          {
            id: '333333333333',
            name: '壊れた問題',
            updated_at: null,
            broken: true,
            parts: [],
            progress: null,
            part_progress: [],
          },
        ],
      },
    }
    studio.reply = { status: 200, body: partedOverview() }
    window.history.replaceState(null, '', '/')
    render(<Shell />)
    const list = await screen.findByRole('list', { name: '問題の一覧' })
    const rows = within(list).getAllByRole('listitem')
    expect(rows).toHaveLength(3)
    expect(rows[0]).toHaveTextContent('2 つの段に分けた問題')
    expect(within(rows[0]!).getByTestId('home-next')).toHaveTextContent(
      '次にすること 2 段目「傘が要るか」 データの分析の段階で、データセットを書き出す',
    )
    // 2 段目のモデルの作成・選定が古いので 1 つ (次にすることは, 段階の順で先にあるデータの分析)
    expect(within(rows[0]!).getByTestId('home-stale')).toHaveTextContent('古い段階 1')
    // 古いの印は段階の並びと同じ三角 (色だけで伝えない)
    expect(
      within(rows[0]!).getByTestId('home-stale').querySelector('[data-shape="triangle"]'),
    ).not.toBeNull()
    expect(rows[1]).not.toHaveTextContent('つの段')
    expect(within(rows[1]!).getByTestId('home-stale')).toHaveTextContent('古い段階 1')
    expect(rows[1]).toHaveTextContent(/更新 2026-12-09 \d\d:\d\d/)
    // 読めない問題は名前と「開けません」だけで, 押すと問題の設定の段階をその問題で開く
    expect(within(rows[2]!).getByRole('link', { name: '壊れた問題' })).toHaveAttribute(
      'href',
      '/problem?project=333333333333',
    )
    expect(rows[2]).toHaveTextContent('開けません')
    expect(within(rows[2]!).queryByTestId('home-next')).toBeNull()

    // 行を押すと問題のページを開く
    const link = within(rows[0]!).getByRole('link', { name: '傘' })
    expect(link).toHaveAttribute('href', '/overview?project=111111111111')
    fireEvent.click(link)
    expect(await screen.findByRole('heading', { level: 1, name: '傘' })).toBeInTheDocument()
    expect(window.location.pathname + window.location.search).toBe('/overview?project=111111111111')

    // アプリの名前でホームに戻り, 一覧を読み直す
    const reads = studio.urls.filter((url) => url === '/api/studio/problems').length
    fireEvent.click(screen.getByRole('link', { name: 'ML-Studio' }))
    expect(await screen.findByRole('heading', { name: '問題の一覧' })).toBeInTheDocument()
    expect(window.location.pathname).toBe('/')
    expect(studio.urls.filter((url) => url === '/api/studio/problems')).toHaveLength(reads + 1)

    // 読めない問題の行は問題の設定の段階を開く
    fireEvent.click(await screen.findByRole('link', { name: '壊れた問題' }))
    await waitForStage('ML-Pathfinder')
    expect(stage.props?.project).toBe('333333333333')
  })

  it('段階の画面からアプリの名前でホームに戻り, 戻るで段階の画面に戻る', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    studio.list = { status: 200, body: { items: [singleItem('111111111111', '傘')] } }
    window.history.replaceState(null, '', '/data?project=111111111111')
    await renderShell()
    const home = screen.getByRole('link', { name: 'ML-Studio' })
    expect(home).toHaveAttribute('href', '/')
    fireEvent.click(home)
    expect(await screen.findByRole('heading', { name: '問題の一覧' })).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: '段階' })).toBeNull()
    expect(screen.queryByRole('link', { name: '問題のページ' })).toBeNull()
    act(() => window.history.back())
    await waitForStage('ML-Fathom')
    expect(window.location.pathname + window.location.search).toBe('/data?project=111111111111')
  })

  it('ホームの問題の欄で選ぶと, その問題の問題のページを開く', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    studio.list = { status: 200, body: { items: [singleItem('111111111111', '傘')] } }
    studio.reply = { status: 200, body: { ...partedOverview(), parts: [], part_progress: [] } }
    window.history.replaceState(null, '', '/')
    render(<Shell />)
    await screen.findByRole('heading', { name: '問題の一覧' })
    fireEvent.change(await screen.findByRole('combobox', { name: '問題' }), {
      target: { value: '111111111111' },
    })
    expect(await screen.findByRole('heading', { level: 1, name: '傘' })).toBeInTheDocument()
    expect(window.location.pathname + window.location.search).toBe('/overview?project=111111111111')
  })

  it('一覧を読めないときは読めなかったことと再読み込みを出し, 押すと読み直す', async () => {
    mockProblems([])
    studio.list = { status: 502, body: { detail: '問題の設定の段階が応答しません。' } }
    window.history.replaceState(null, '', '/')
    render(<Shell />)
    expect(
      await screen.findByText('問題の一覧が読めませんでした。再読み込みしてください。'),
    ).toBeInTheDocument()
    studio.list = { status: 200, body: { items: [] } }
    fireEvent.click(screen.getByRole('button', { name: '再読み込み' }))
    expect(await screen.findByRole('heading', { name: 'ML-Studio へようこそ' })).toBeInTheDocument()
  })

  it('一覧が 401 のときは, 読めなかった文の代わりにどの URL を開けば入れるかを出す', async () => {
    mockProblems([])
    studio.list = { status: 401, body: { detail: SIGN_IN_NEEDED } }
    window.history.replaceState(null, '', '/')
    render(<Shell />)
    expect(await screen.findByText(SIGN_IN_NEEDED)).toBeInTheDocument()
    expect(
      screen.queryByText('問題の一覧が読めませんでした。再読み込みしてください。'),
    ).not.toBeInTheDocument()
  })

  it('問題があるときも, 一覧の上のリンクでチュートリアルを前に読んでいた章から開く', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    studio.list = { status: 200, body: { items: [singleItem('111111111111', '傘')] } }
    localStorage.setItem('studio-tutorial', JSON.stringify({ open: false, chapter: 3 }))
    window.history.replaceState(null, '', '/')
    render(<Shell />)
    fireEvent.click(await screen.findByRole('button', { name: 'チュートリアルを開く' }))
    expect(await screen.findByRole('heading', { name: /^2\. / })).toBeInTheDocument()
  })
})

describe('残した問題を消すとき', () => {
  it('URL に問題が無くても, 部品が問題を消したと知らせたら studio-project を消す', async () => {
    mockProblems([{ id: '111111111111', name: '傘', parts: [] }])
    window.history.replaceState(null, '', '/data')
    await renderShell()
    expect(stage.props?.project).toBeNull()
    // 別のタブで選んだ問題が残っている (この後に部品が, その問題を消したと知らせる)
    localStorage.setItem('studio-project', '111111111111')
    fireEvent.click(screen.getByRole('button', { name: '部品の中で消す' }))
    expect(localStorage.getItem('studio-project')).toBeNull()
    expect(window.location.pathname + window.location.search).toBe('/data')
  })
})

describe('上部のバーの段階の丸と家の絵', () => {
  /** 推論の結果が 1 件ある問題の値 (結論と学習の評価の良し悪しを渡す) */
  function withResult(conclusion: string | null, verdict: string | null, level?: string) {
    const body = derivedOverview('111111111111')
    body.results = {
      items: [
        {
          id: 'r1',
          created_at: null,
          part: null,
          chained: false,
          answer_part: null,
          brief: conclusion === null ? null : { decided: '傘を持つ', verdict: conclusion, level },
          experiment_verdict: verdict === null ? null : { level: verdict, reason: '' },
          path: '/results/r1',
        },
      ] as never[],
      more: false,
    }
    return body
  }

  /** 段階の並びの推論のリンク */
  const infer = () =>
    within(screen.getByRole('navigation', { name: '段階' })).getByRole('link', { name: /^推論/ })

  it('最新の推論の結果が失敗なら, 推論の丸に赤の点を重ね, 読み上げとホバーで失敗と伝える', async () => {
    mockProblems([{ id: '111111111111', name: '解約' }])
    studio.byId['111111111111'] = { status: 200, body: withResult('unreliable', null) }
    window.history.replaceState(null, '', '/data?project=111111111111')
    await renderShell()
    await waitFor(() => expect(infer()).toHaveAttribute('data-result', 'failed'))
    expect(infer()).toHaveAccessibleName(/最新の結果: 失敗\)$/)
    expect(infer().getAttribute('title')).toContain('最新の結果: 失敗')
    const dot = screen.getByTestId('stage-result-infer')
    expect(dot).toHaveTextContent('×')
    expect(dot).toHaveClass('bg-[#ff8182]')
    expect(dot).toHaveAttribute('data-shape', 'circle')
    // 点は読み上げから外す (名前の文字で読む)
    expect(dot.closest('[aria-hidden="true"]')).not.toBeNull()
  })

  it('学習の評価が赤の結果も失敗にする', async () => {
    mockProblems([{ id: '111111111111', name: '解約' }])
    studio.byId['111111111111'] = { status: 200, body: withResult('reliable', 'bad') }
    window.history.replaceState(null, '', '/data?project=111111111111')
    await renderShell()
    await waitFor(() => expect(infer()).toHaveAttribute('data-result', 'failed'))
  })

  it('最新の推論の結果が注意なら黄の三角に「!」, 良いときと結果が無いときは点を出さない', async () => {
    mockProblems([{ id: '111111111111', name: '解約' }])
    studio.byId['111111111111'] = { status: 200, body: withResult('unknown', null, 'unclear') }
    window.history.replaceState(null, '', '/data?project=111111111111')
    const { unmount } = render(<Shell />)
    await waitForStage()
    await waitFor(() => expect(infer()).toHaveAttribute('data-result', 'caution'))
    expect(infer()).toHaveAccessibleName(/最新の結果: 注意\)$/)
    expect(screen.getByTestId('stage-result-infer')).toHaveTextContent('!')
    expect(screen.getByTestId('stage-result-infer')).toHaveAttribute('data-shape', 'triangle')
    unmount()

    // 推論の段階の状態が出たら, 問題の値を読み終えている
    progress.replies['infer'] = { status: 200, body: mark('done', '済みました。') }
    studio.byId['111111111111'] = { status: 200, body: withResult('reliable', 'good') }
    await renderShell()
    await waitFor(() => expect(infer()).toHaveAttribute('data-state', 'done'))
    expect(infer()).not.toHaveAttribute('data-result')
    expect(screen.queryByTestId('stage-result-infer')).toBeNull()
    expect(infer()).not.toHaveAccessibleName(/最新の結果/)
  })

  it('最新の推論の結果が判定できないなら灰の丸に横線を重ね, 注意と分ける', async () => {
    mockProblems([{ id: '111111111111', name: '解約' }])
    studio.byId['111111111111'] = { status: 200, body: withResult('unknown', null, 'unknown') }
    window.history.replaceState(null, '', '/data?project=111111111111')
    await renderShell()
    await waitFor(() => expect(infer()).toHaveAttribute('data-result', 'unknown'))
    expect(infer()).toHaveAccessibleName(/最新の結果: 判定できない\)$/)
    const dot = screen.getByTestId('stage-result-infer')
    expect(dot).toHaveTextContent('−')
    expect(dot).toHaveAttribute('data-shape', 'circle')
  })

  it('アプリの名前のリンクは家の絵とロゴでホームへ移り, 名前は「ML-Studio」のまま読む', async () => {
    mockProblems([{ id: '111111111111', name: '解約' }])
    window.history.replaceState(null, '', '/data?project=111111111111')
    await renderShell()
    const home = screen.getByRole('link', { name: 'ML-Studio' })
    expect(home).toHaveAttribute('href', '/')
    expect(home).toHaveAttribute('title', 'ホーム (問題の一覧)')
    expect(home.querySelector('svg.lucide-house')).not.toBeNull()
    // ロゴは docs/brand の暗い背景用の絵を読み, 読み上げでは飛ばす (名前は「ML-Studio」の文字で読む)
    const logo = home.querySelector('img')
    expect(logo?.getAttribute('src')).toMatch(/logo-studio-dark\.svg$/)
    expect(logo).toHaveAttribute('alt', '')
  })

  it('段階の間に矢印を置き, 読み上げでは番号付きの並びとして読む', async () => {
    mockProblems([])
    await renderShell()
    const nav = screen.getByRole('navigation', { name: '段階' })
    const list = within(nav).getByRole('list')
    expect(list.tagName).toBe('OL')
    expect(list.querySelectorAll('svg.lucide-chevron-right')).toHaveLength(4)
    for (const arrow of Array.from(list.querySelectorAll('svg.lucide-chevron-right')))
      expect(arrow).toHaveAttribute('aria-hidden', 'true')
  })
})

describe('答えを確定して次の問いへ進む', () => {
  const NEXT = '222222222222'
  const done = mark('done', '済みました。')

  /** 推論まで済んだ問題のページの応答 (次にすることは, 最も新しい推論の結果の結論を見ること) */
  const concluded = (theme: unknown = null) => ({
    ...derivedOverview('111111111111'),
    name: '需要',
    theme,
    progress: {
      problem: done,
      data: done,
      model: done,
      train: done,
      infer: {
        ...done,
        next: { label: '結論を見る', detail: '結論と根拠を見ます。', path: '/results/r' },
      },
    },
  })

  /** 推論の結果の一覧 */
  const results = {
    more: false,
    items: [
      {
        id: 'r',
        kind: 'classification',
        chained: false,
        part: null,
        created_at: '2026-12-01T09:00:00',
        decided: '3 店で発注を増やす。',
        verdict: { level: 'good', headline: '' },
        path: '/results/r',
      },
    ],
  }

  /** 1 つ目の問いに答え, 2 つ目の問いへ進んだテーマとのつながり */
  const link = {
    id: THEME,
    goal: '売り切れを減らす',
    question: FIRST,
    order: 1,
    answered: true,
    review: false,
    next: { question: SECOND, text: '天気を足すと誤差が下がるか', problem: NEXT },
  }
  const first = { id: '111111111111', name: '需要' }
  const second = { id: NEXT, name: '天気を足すと誤差が下がるか' }
  const here = () => window.location.pathname + window.location.search

  it('結論を見ている画面から答えを確定すると, 次の問いの問題の設定が開く', async () => {
    mockProblems([first], [first, second])
    studio.byId['111111111111'] = { status: 200, body: concluded() }
    studio.byId['answer'] = { status: 200, body: sourceOf() }
    studio.confirmed = {
      theme: themeOf(),
      question: FIRST,
      next: { question: SECOND, problem: NEXT },
      failure: null,
    }
    window.history.replaceState(null, '', '/infer/results/r?project=111111111111')
    await renderShell()
    const bar = await screen.findByRole('region', { name: '次にすること' })
    const button = await within(bar).findByRole('link', { name: '結論を確定して、次の問いへ進む' })
    fireEvent.click(button)
    expect(here()).toBe('/themes/next?project=111111111111')
    const next = await screen.findByRole('textbox', { name: '次の問い' })
    // 次に押すものは画面の中の 1 つだけにし, バーは出さない. 段階の並びはどこも今の段階にしない
    expect(screen.queryByRole('region', { name: '次にすること' })).toBeNull()
    expect(
      within(screen.getByRole('navigation', { name: '段階' })).queryByRole('link', {
        current: 'step',
      }),
    ).toBeNull()

    fireEvent.change(next, { target: { value: second.name } })
    fireEvent.click(screen.getByRole('button', { name: '確定して次の問いへ進む' }))
    await waitForStage('ML-Pathfinder')
    expect(here()).toBe(`/problem?project=${NEXT}`)
    expect(stage.props?.project).toBe(NEXT)
    // 作ったばかりの問題の名前が, 問題の欄に出ている
    expect(screen.getByRole('combobox', { name: '問題' })).toHaveDisplayValue(second.name)
  })

  it('選んだモデルを次の問いでそのまま使うと, 次の問いの答えの画面が開き, 問題の欄にも名前が出る', async () => {
    mockProblems([first], [first, second])
    studio.byId['111111111111'] = { status: 200, body: concluded() }
    studio.byId['answer'] = { status: 200, body: sourceOf() }
    studio.confirmed = {
      theme: themeOf(),
      question: FIRST,
      next: { question: SECOND, problem: NEXT, borrows: true },
      failure: null,
    }
    window.history.replaceState(null, '', '/themes/next?project=111111111111')
    render(<Shell />)
    const next = await screen.findByRole('textbox', { name: '次の問い' })
    fireEvent.change(next, { target: { value: second.name } })
    fireEvent.click(screen.getByRole('button', { name: '確定して次の問いへ進む' }))
    await waitFor(() => expect(here()).toBe(`/themes/next?project=${NEXT}`))
    expect(screen.getByRole('combobox', { name: '問題' })).toHaveDisplayValue(second.name)
  })

  it('前の問いで選んだモデルで答えられる問題では, 問題のページは答えることを, 段階は段階ですることを出す', async () => {
    mockProblems([first, second])
    const none = mark('none', 'まだです。', { label: '書き出す', detail: '', path: '/datasets' })
    studio.byId[NEXT] = {
      status: 200,
      body: {
        ...derivedOverview(NEXT),
        name: second.name,
        theme: { ...link, order: 2, answered: false, next: null, borrows: true },
        progress: { problem: done, data: none, model: none, train: none, infer: mark('none') },
        results: { items: [], more: false },
      },
    }
    window.history.replaceState(null, '', `/overview?project=${NEXT}`)
    render(<Shell />)
    const box = await screen.findByRole('region', { name: '次にすること' })
    expect(box).toHaveTextContent('モデルを作り直すときは、下の段階を順に進めてください。')
    const target = within(box).getByRole('link', { name: '前の問いで選んだモデルで答える' })
    expect(target).toHaveAttribute('href', `/themes/next?project=${NEXT}`)
    // 作り直している間は, 段階の画面では段階ですることを出す
    fireEvent.click(
      within(screen.getByRole('navigation', { name: '段階' })).getByRole('link', {
        name: /データの分析/,
      }),
    )
    const bar = await screen.findByTestId('next-step-title')
    expect(bar).toHaveTextContent('書き出す')
  })

  it('答えた問題では, バーも問題のページも次の問いへ進むことを出す', async () => {
    mockProblems([first, second])
    studio.byId['111111111111'] = { status: 200, body: { ...concluded(link), results } }
    studio.byId[THEME] = { status: 200, body: themeOf() }
    window.history.replaceState(null, '', '/data?project=111111111111')
    await renderShell()
    const bar = await screen.findByRole('region', { name: '次にすること' })
    expect(within(bar).getByTestId('next-step-title')).toHaveTextContent(
      '次の問い「天気を足すと誤差が下がるか」へ進む',
    )
    expect(within(bar).getByRole('link', { name: '次の問いを開く' })).toHaveAttribute(
      'href',
      `/overview?project=${NEXT}`,
    )

    fireEvent.click(screen.getByRole('link', { name: '問題のページ' }))
    const line = await screen.findByTestId('overview-theme')
    expect(line).toHaveTextContent('テーマ「売り切れを減らす」の 1 つ目の問い')
    const step = screen.getByRole('region', { name: '次にすること' })
    expect(within(step).getByRole('link', { name: '次の問いを開く' })).toBeInTheDocument()
    // 次にすることに出ているので, 最新の結果には入り口を重ねない
    expect(screen.getAllByTestId('answer-step')).toHaveLength(1)

    // テーマの画面は問題を持たない. 問題の欄で選ぶと, その問題のページを開く
    fireEvent.click(within(line).getByRole('link'))
    expect(here()).toBe(`/themes/${THEME}`)
    expect(
      await screen.findByRole('heading', { level: 1, name: '売り切れを減らす' }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: '段階' })).toBeNull()
    fireEvent.change(screen.getByRole('combobox', { name: '問題' }), { target: { value: NEXT } })
    expect(here()).toBe(`/overview?project=${NEXT}`)
  })

  describe('列を足したデータに, 評価用の行が入っているとき', () => {
    const held = {
      rows: 360,
      total: 360,
      others: 0,
      rest_rows: 2040,
      columns: ['calls'],
      reason: null,
      unsure: null,
      unit: '行',
      replaced: true,
    }
    const passed = { evaluation_rows: 360, rest_rows: 2040, excluded_rows: 0, reason: null }
    const TITLE = '学習の前に、評価用の 360 行をデータから除く'
    const TAKE = '評価用の行を除いたデータに替える'
    const asked = () => studio.urls.filter((url) => url.endsWith('/evaluation-rows'))

    /** 2 つ目の問いの問題. 学習の段階の状態と, 答えを確定したかを替えられる */
    const show = (train: string, answered = false, rows: unknown = held, data = 'done') => {
      mockProblems([second])
      const progress = { problem: done, data: mark(data), model: done, train: mark(train) }
      const theme = { ...link, order: 2, answered, next: null, passed }
      const body = { ...derivedOverview(NEXT), name: second.name, theme, progress }
      studio.byId[NEXT] = { status: 200, body }
      studio.byId['evaluation-rows'] = { status: 200, body: rows }
    }

    it('段階の画面で学習の前に知らせ, 除いたデータに替えて画面を作り直す', async () => {
      show('none')
      // データの分析の段階は, 開いたデータの画面の URL に移っている
      window.history.replaceState(null, '', `/data/sources/old?tab=recipe&project=${NEXT}`)
      render(<Shell />)
      const bar = await screen.findByTestId('held-rows')
      expect(bar).toHaveTextContent(TITLE)
      expect(bar).not.toHaveTextContent('一緒に除きます')
      // 次にすることは 1 つだけ出す
      expect(screen.getAllByRole('region', { name: '次にすること' })).toEqual([bar])

      const mounts = stage.mounts
      studio.byId[NEXT]!.body = { ...(studio.byId[NEXT]!.body as object), updated_at: '新しい' }
      fireEvent.click(within(bar).getByRole('button', { name: TAKE }))
      expect(await screen.findByTestId('held-rows-note')).toHaveTextContent(
        '評価用の 360 行を除いた 2,040 行に替えました。',
      )
      await waitFor(() => expect(stage.mounts).toBe(mounts + 1))
      // 消えた前のデータの画面ではなく, 段階の頭から開き直す
      expect(here()).toBe(`/data?project=${NEXT}`)
      // 別の段階へ移ったら, 替えたことの知らせは消える
      fireEvent.click(
        within(screen.getByRole('navigation', { name: '段階' })).getByRole('link', {
          name: /問題の設定/,
        }),
      )
      await waitFor(() => expect(screen.queryByTestId('held-rows-note')).toBeNull())
    })

    it('ほかの段階では, 開いている画面のまま作り直す', async () => {
      show('none')
      const place = `/model/designs/1?project=${NEXT}`
      window.history.replaceState(null, '', place)
      render(<Shell />)
      const mounts = stage.mounts
      fireEvent.click(await screen.findByRole('button', { name: TAKE }))
      await waitFor(() => expect(stage.mounts).toBeGreaterThan(mounts))
      expect(await screen.findByTestId('held-rows-note')).toBeInTheDocument()
      expect(here()).toBe(place)
    })

    it('問題のページでも知らせ, 除いて引き継いだとは書かない', async () => {
      show('none')
      window.history.replaceState(null, '', `/overview?project=${NEXT}`)
      render(<Shell />)
      expect(await screen.findByTestId('held-rows')).toHaveTextContent(TITLE)
      expect(screen.queryByTestId('overview-next')).toBeNull()
      expect(screen.queryByTestId('overview-note-data')).toBeNull()
    })

    it('評価用の行が入っていなくても, 替えたデータのことを引き継いだとは書かない', async () => {
      for (const replaced of [true, false]) {
        show('none', false, { ...held, rows: 0, rest_rows: 0, columns: [], replaced })
        window.history.replaceState(null, '', `/overview?project=${NEXT}`)
        const { unmount } = render(<Shell />)
        const note = '評価に使う 360 行を除いた 2,040 行を、この問題に渡しました。'
        // 確かめ終わるまでは, 替えたかが分からない
        expect(await screen.findByTestId('overview-next')).toBeInTheDocument()
        await waitFor(() => expect(asked()).not.toEqual([]))
        if (replaced) await waitFor(() => expect(screen.queryByText(note)).toBeNull())
        else expect(screen.getByTestId('overview-note-data')).toHaveTextContent(note)
        unmount()
      }
    })

    it('データを替えていなくても, ほかの評価に使う行が後から取り分けられていれば知らせる', async () => {
      const unsure =
        '評価「客数」に使う行を見分けられません。評価に使う行が入ったまま学習したモデルは、その評価では正しく比べられません。'
      show('none', false, { ...held, columns: [], replaced: false, unsure })
      window.history.replaceState(null, '', `/overview?project=${NEXT}`)
      render(<Shell />)
      const bar = await screen.findByTestId('held-rows')
      // 比べる前のモデルが無い問いにも出るので, 前のモデルと比べるためとも, 替えたデータのこととも書かない
      expect(bar).toHaveTextContent(
        'この問題のデータには、モデルを比べるために取り分けた 360 行が入っています。',
      )
      expect(bar).not.toHaveTextContent(/前のモデル|替えたデータ/)
      expect(screen.getByTestId('held-rows-note')).toHaveTextContent(new RegExp(`^${unsure}$`))
      // 初めに除いた行の数は, 今のデータでも正しい
      expect(screen.getByTestId('overview-note-data')).toHaveTextContent(
        '評価に使う 360 行を除いた 2,040 行を、この問題に渡しました。',
      )
    })

    it('同じ会員の行なども一緒に除くときは, その行の数も書く', async () => {
      show('none', false, { ...held, others: 240, rest_rows: 1800 })
      window.history.replaceState(null, '', `/overview?project=${NEXT}`)
      render(<Shell />)
      const bar = await screen.findByTestId('held-rows')
      expect(bar).toHaveTextContent(
        '評価用の行と同じ会員の行など、分けて学習に使えない 240 行も一緒に除きます。',
      )
      fireEvent.click(within(bar).getByRole('button', { name: TAKE }))
      expect(await screen.findByTestId('held-rows-note')).toHaveTextContent(
        '評価用の 360 行と、同じ会員の行など、分けて学習に使えない 240 行を除いた 1,800 行に替えました。',
      )
    })

    it('学習した後にデータを替えて, 前の段階が古くなったときも知らせる', async () => {
      show('done', false, held, 'stale')
      window.history.replaceState(null, '', `/overview?project=${NEXT}`)
      render(<Shell />)
      expect(await screen.findByTestId('held-rows')).toHaveTextContent(TITLE)
    })

    it('学習した後と, 答えを確定した後は確かめない', async () => {
      for (const [train, answered] of [
        ['done', false],
        ['running', false],
        ['none', true],
      ] as const) {
        show(train, answered)
        window.history.replaceState(null, '', `/overview?project=${NEXT}`)
        const { unmount } = render(<Shell />)
        await screen.findByTestId('overview-next')
        expect(asked()).toEqual([])
        unmount()
      }
    })

    it('画像や音声のフォルダでは, 除いたフォルダに替えると書き, 「行」とは書かない', async () => {
      const folder = { ...held, columns: [], unit: '件' }
      show('none', false, { ...folder, others: 240, rest_rows: 1800 })
      window.history.replaceState(null, '', `/overview?project=${NEXT}`)
      const shown = render(<Shell />)
      const bar = await screen.findByTestId('held-rows')
      expect(bar).toHaveTextContent('学習の前に、評価用の 360 件をデータから除く')
      expect(bar).toHaveTextContent(
        '比べられなくなります。重複として使わないものなど、分けて学習に使えない 240 件も一緒に除きます。',
      )
      expect(bar.textContent).not.toContain('行')
      const take = { name: '評価用のデータを除いたフォルダに替える' }
      fireEvent.click(within(bar).getByRole('button', take))
      const note = await screen.findByTestId('held-rows-note')
      expect(note).toHaveTextContent('1,800 件')
      expect(note.textContent).not.toContain('行')
      shown.unmount()
      // フォルダの理由は, それだけで読める文なので, 前に何も足さない
      const reason = '評価用のデータを自動では除けません。'
      show('none', false, { ...folder, rows: 0, rest_rows: 0, reason })
      window.history.replaceState(null, '', `/data?project=${NEXT}`)
      render(<Shell />)
      expect(await screen.findByTestId('held-rows-note')).toHaveTextContent(
        new RegExp(`^${reason}$`),
      )
    })

    it('評価用の行に値を入れられないときは, 理由だけを出す', async () => {
      const reason = '評価用の行が、新しいデータに見つかりません。'
      show('none', false, { ...held, rows: 0, rest_rows: 0, reason })
      window.history.replaceState(null, '', `/data?project=${NEXT}`)
      render(<Shell />)
      expect(await screen.findByTestId('held-rows-note')).toHaveTextContent(
        `このまま学習しても、評価用の行では正しく測れません。${reason}`,
      )
      expect(screen.queryByRole('button', { name: TAKE })).toBeNull()
    })

    describe('この問いの評価の行は除けず, ほかの評価に使う行だけを除けるとき', () => {
      const reason = '列「calls」の値を、評価用の行に入れられません。'
      const unsure = '評価「客数」に使う行のうち 3 行を見分けられません。'
      const ENDING = '評価に使う行が入ったまま学習したモデルは、その評価では正しく比べられません。'
      const why = `このまま学習しても、評価用の行では正しく測れません。${reason}`
      const partly = { ...held, rows: 75, total: 175, rest_rows: 325, reason, unsure }
      /** 除いた後の, 問いの記録. 除けなかった理由が残り, 評価の行の数は消える */
      const kept = '「需要」の評価に使う 100 行は、除けずに、この問題のデータに残っています。'
      const left = `${kept}${reason}${unsure}${ENDING}`
      const none = { evaluation_rows: null, rest_rows: null, excluded_rows: null, reason: null }
      const recorded = { ...none, dropped_rows: 75, left }
      const GIVEN = 'テーマの評価に使う 75 行を除いた残りを、この問題に渡しました。'
      const count = (text: string) => document.body.textContent!.split(text).length - 1

      /** 除くボタンを押し, 問いの記録と, 除いた後に確かめた値 (届かなければ null) を替える */
      const take = async (rows: unknown) => {
        const button = await screen.findByRole('button', { name: TAKE })
        const body = studio.byId[NEXT]!.body as { theme: object }
        const theme = { ...body.theme, passed: recorded }
        studio.byId[NEXT]!.body = { ...body, theme, updated_at: '新しい' }
        const times = asked().length
        fireEvent.click(button)
        if (rows === null) progress.hold['evaluation-rows'] = new Promise(() => {})
        else studio.byId['evaluation-rows'] = { status: 200, body: rows }
        await screen.findByText('評価用の 75 行を除いた 325 行に替えました。')
        await waitFor(() => expect(asked()).toHaveLength(times + 2))
        expect(screen.queryByTestId('held-rows')).toBeNull()
      }

      it('除く前から理由も出す', async () => {
        for (const path of ['/data', '/overview']) {
          show('none', false, partly)
          window.history.replaceState(null, '', `${path}?project=${NEXT}`)
          const { unmount } = render(<Shell />)
          expect(await screen.findByTestId('held-rows')).toHaveTextContent('評価用の 75 行')
          const note = screen.getByTestId('held-rows-note')
          expect(note).toHaveTextContent(new RegExp(`^${why}${unsure}$`))
          for (const text of [reason, unsure]) expect(count(text)).toBe(1)
          unmount()
        }
      })

      it.each([
        ['記録と同じデータとみなされ, 理由を繰り返さないとき', { reason: null, unsure: null }],
        ['記録と同じデータとみなされても, 理由が届くとき', { reason, unsure: null }],
        ['替わったデータとみなされ, 理由がまた届くとき', { reason, unsure, replaced: true }],
      ])('除いた後も, 残った理由を 1 度ずつ出す: %s', async (_, changed) => {
        for (const path of ['/data', '/overview']) {
          show('none', false, partly)
          window.history.replaceState(null, '', `${path}?project=${NEXT}`)
          const { unmount } = render(<Shell />)
          await take({ ...partly, rows: 0, rest_rows: 0, replaced: false, ...changed })
          await waitFor(() => {
            for (const text of [reason, unsure]) expect(count(text)).toBe(1)
          })
          expect(screen.getByTestId('held-rows-note')).toHaveTextContent(
            /^評価用の 75 行を除いた 325 行に替えました。/,
          )
          expect(screen.getByTestId('held-rows-note')).toHaveTextContent(reason)
          const row = screen.queryByTestId('overview-note-data')
          if (path === '/data' || 'replaced' in changed) expect(row).toBeNull()
          else expect(row).toHaveTextContent(new RegExp(`^${GIVEN}$`))
          unmount()
        }
      })

      it('除いた後に確かめた値で, 見分けられない行の数が替わったら, 今の数だけを出す', async () => {
        show('none', false, partly)
        window.history.replaceState(null, '', `/data?project=${NEXT}`)
        render(<Shell />)
        const now = '評価「客数」に使う行のうち 2 行を見分けられません。'
        await take({ ...partly, rows: 0, rest_rows: 0, unsure: now })
        await waitFor(() => expect(count(now)).toBe(1))
        expect(count(unsure)).toBe(0)
      })

      it('問題を作ったときに除けなかった理由は, データの所にだけ出す', async () => {
        show('none', false, { ...held, rows: 0, rest_rows: 0, columns: [], replaced: false })
        const body = studio.byId[NEXT]!.body as { theme: object }
        studio.byId[NEXT]!.body = { ...body, theme: { ...body.theme, passed: recorded } }
        window.history.replaceState(null, '', `/overview?project=${NEXT}`)
        render(<Shell />)
        await waitFor(() => expect(asked()).toHaveLength(1))
        // 確かめた値が届いた後も同じ
        await act(async () => {})
        expect(screen.getByTestId('overview-note-data')).toHaveTextContent(`${GIVEN}${left}`)
        expect(screen.queryByTestId('held-rows-note')).toBeNull()
      })

      it('記録に残した理由だけがまた届いたら, 知らせにだけ出し, 進み具合に空の行を残さない', async () => {
        const text = `${unsure}${ENDING}`
        const same = { rows: 0, rest_rows: 0, columns: [], replaced: false, unsure: text }
        show('none', false, { ...held, ...same })
        const body = studio.byId[NEXT]!.body as { theme: object }
        const theme = { ...body.theme, passed: { ...none, dropped_rows: null, left: text } }
        studio.byId[NEXT]!.body = { ...body, theme }
        window.history.replaceState(null, '', `/overview?project=${NEXT}`)
        render(<Shell />)
        expect(await screen.findByTestId('held-rows-note')).toHaveTextContent(text)
        expect(screen.queryByTestId('overview-note-data')).toBeNull()
      })

      it('除いた後の値を確かめ終わるまでも, 除いたときの理由を 1 度ずつ出す', async () => {
        for (const path of ['/data', '/overview']) {
          show('none', false, partly)
          window.history.replaceState(null, '', `${path}?project=${NEXT}`)
          const { unmount } = render(<Shell />)
          await take(null)
          const note = screen.getByTestId('held-rows-note')
          expect(note).toHaveTextContent(`替えました。${why}${unsure}`)
          for (const text of [reason, unsure]) expect(count(text)).toBe(1)
          unmount()
          progress.hold = {}
        }
      })

      it('学習が済んで確かめるのをやめた後は, 渡したことと残った理由を, データの所に出す', async () => {
        show('done')
        const body = studio.byId[NEXT]!.body as { theme: object }
        studio.byId[NEXT]!.body = { ...body, theme: { ...body.theme, passed: recorded } }
        window.history.replaceState(null, '', `/overview?project=${NEXT}`)
        render(<Shell />)
        expect(await screen.findByTestId('overview-note-data')).toHaveTextContent(
          new RegExp(`^${GIVEN}${left}$`),
        )
        expect(screen.queryByTestId('held-rows-note')).toBeNull()
        expect(asked()).toEqual([])
      })
    })

    it('新しい行を見分けられないときは, 除く行があってもなくても, 学習の前に知らせる', async () => {
      const unsure = '新しい行か、評価用の行の値が変わったものかを見分けられません。'
      for (const [rows, path] of [
        [0, '/data'],
        [0, '/overview'],
        [360, '/overview'],
      ] as const) {
        show('none', false, { ...held, rows, unsure })
        window.history.replaceState(null, '', `${path}?project=${NEXT}`)
        const { unmount } = render(<Shell />)
        const note = await screen.findByTestId('held-rows-note')
        expect(note).toHaveTextContent(new RegExp(`^${unsure}$`))
        expect(screen.queryAllByRole('button', { name: TAKE })).toHaveLength(rows > 0 ? 1 : 0)
        unmount()
      }
    })
  })

  it('推論の段階で 2 つのモデルを見比べている間だけ, 答えを決める画面へ戻る所を出す', async () => {
    mockProblems([second])
    const theme = { ...link, order: 2, answered: false, next: null }
    const progress = { problem: done, data: done, model: done, train: done, infer: mark('none') }
    const show = (value: unknown) => {
      const body = { ...derivedOverview(NEXT), name: second.name, theme: value, progress }
      studio.byId[NEXT] = { status: 200, body }
    }
    show(theme)
    window.history.replaceState(null, '', `/infer/side-by-side/s1?project=${NEXT}`)
    const { unmount } = render(<Shell />)
    const bar = await screen.findByTestId('sides-step')
    // 次にすることは 1 つだけ出す
    expect(screen.getAllByRole('region', { name: '次にすること' })).toEqual([bar])
    fireEvent.click(within(bar).getByRole('link', { name: '答えを決める画面へ戻る' }))
    expect(here()).toBe(`/themes/next?project=${NEXT}`)
    expect(screen.queryByTestId('sides-step')).toBeNull()
    unmount()

    // 推論の段階のほかの画面と, テーマの無い問題では, いつもの次にすることを出す
    for (const [path, value] of [
      ['/infer/bundles', theme],
      ['/infer/side-by-side/s1', null],
    ] as const) {
      show(value)
      window.history.replaceState(null, '', `${path}?project=${NEXT}`)
      const shown = render(<Shell />)
      expect(await screen.findByTestId('next-step-title')).toBeInTheDocument()
      expect(screen.queryByTestId('sides-step')).toBeNull()
      shown.unmount()
    }
  })

  it('評価に使う行を除いて作った問題では, データの所にその行の数を出す', async () => {
    mockProblems([first, second])
    const passed = { evaluation_rows: 598, rest_rows: 2402, excluded_rows: 0, reason: null }
    const body = (theme: unknown) => ({ ...derivedOverview(NEXT), name: second.name, theme })
    studio.byId[NEXT] = { status: 200, body: body({ ...link, order: 2, next: null, passed }) }
    studio.byId['111111111111'] = {
      status: 200,
      body: body({
        ...link,
        passed: { evaluation_rows: null, rest_rows: null, excluded_rows: null, reason: '理由' },
      }),
    }
    window.history.replaceState(null, '', `/overview?project=${NEXT}`)
    render(<Shell />)
    expect(await screen.findByTestId('overview-note-data')).toHaveTextContent(
      '評価に使う 598 行を除いた 2,402 行を、この問題に渡しました。',
    )
    fireEvent.change(screen.getByRole('combobox', { name: '問題' }), {
      target: { value: '111111111111' },
    })
    await screen.findByText(/1 つ目の問い/)
    expect(screen.queryByTestId('overview-note-data')).toBeNull()
  })

  it('ほかの評価に使う行だけを除いて作った問題でも, データの所にその行の数を出す', async () => {
    mockProblems([second])
    const rows = { evaluation_rows: null, rest_rows: null, excluded_rows: null, reason: null }
    const theme = { ...link, order: 2, next: null, passed: { ...rows, dropped_rows: 600 } }
    const body = { ...derivedOverview(NEXT), name: second.name, theme }
    studio.byId[NEXT] = { status: 200, body }
    window.history.replaceState(null, '', `/overview?project=${NEXT}`)
    render(<Shell />)
    expect(await screen.findByTestId('overview-note-data')).toHaveTextContent(
      'テーマの評価に使う 600 行を除いた残りを、この問題に渡しました。',
    )
  })

  it('ほかの評価に使う行を除けなかった問題では, データの所にその理由を出す', async () => {
    mockProblems([second])
    const left =
      '評価「客数」に使う行のファイルが、消えたか変わっているので、この問題のデータから除けませんでした。評価に使う行が入ったまま学習したモデルは、その評価では正しく比べられません。'
    const rows = { evaluation_rows: null, rest_rows: null, excluded_rows: null, reason: null }
    const theme = { ...link, order: 2, next: null, passed: { ...rows, dropped_rows: null, left } }
    const body = { ...derivedOverview(NEXT), name: second.name, theme }
    studio.byId[NEXT] = { status: 200, body }
    window.history.replaceState(null, '', `/overview?project=${NEXT}`)
    render(<Shell />)
    expect(await screen.findByTestId('overview-note-data')).toHaveTextContent(left)
  })

  it('画像や音声のフォルダから作った問題では, 引き継いだ数を「件」で出す', async () => {
    mockProblems([second])
    const passed = { evaluation_rows: 598, rest_rows: 2402, excluded_rows: 0, reason: null }
    const theme = { ...link, order: 2, next: null, passed, unit: '件' }
    const body = { ...derivedOverview(NEXT), name: second.name, theme }
    studio.byId[NEXT] = { status: 200, body }
    window.history.replaceState(null, '', `/overview?project=${NEXT}`)
    render(<Shell />)
    expect(await screen.findByTestId('overview-note-data')).toHaveTextContent(
      '評価に使う 598 件を除いた 2,402 件を、この問題に渡しました。',
    )
  })

  it.each([
    [
      'モデルの定義',
      'uncarried',
      'model',
      /^前の問題で選んだモデルの定義は引き継げませんでした。テンプレートから作るので、/,
    ],
    [
      '学習の設定',
      'uncarried_settings',
      'train',
      /^前の問題で選んだモデルの学習の設定は引き継げませんでした。テンプレートの値から始まるので、/,
    ],
  ])(
    '前の問題の%sを引き継げなかった問題では, その段階の行だけで伝える',
    async (_, key, stage, note) => {
      mockProblems([first, second])
      const body = (theme: unknown) => ({ ...derivedOverview(NEXT), name: second.name, theme })
      const none = { uncarried: false, uncarried_settings: false }
      studio.byId[NEXT] = {
        status: 200,
        body: body({ ...link, order: 2, next: null, ...none, [key]: true }),
      }
      studio.byId['111111111111'] = { status: 200, body: body({ ...link, ...none }) }
      window.history.replaceState(null, '', `/overview?project=${NEXT}`)
      render(<Shell />)
      expect(await screen.findByTestId(`overview-note-${stage}`)).toHaveTextContent(note)
      expect(screen.getAllByTestId(/^overview-note-/)).toHaveLength(1)
      fireEvent.change(screen.getByRole('combobox', { name: '問題' }), {
        target: { value: '111111111111' },
      })
      await screen.findByText(/1 つ目の問い/)
      expect(screen.queryByTestId(/^overview-note-/)).toBeNull()
    },
  )

  describe('前の答えで選んだ層から始めた問題', () => {
    const begun = {
      question: '222222222222',
      measure: 'a'.repeat(32),
      model: { kind: 'audio', name: 'someone/speech', revision: 'main', commit: null },
      layer: { name: '層 8', node: null, layer: 8 },
      data: { source: '/data/voices', loader: null, options: null },
      placed: true,
      left: null,
      unset: null,
      used: true,
      drafted: false,
      unused: null,
    }
    const show = async (changed: object, parts = {}) => {
      mockProblems([second])
      const theme = { ...link, order: 2, next: null, begun: { ...begun, ...changed } }
      const body = { ...derivedOverview(NEXT), name: second.name, theme, ...parts }
      studio.byId[NEXT] = { status: 200, body }
      window.history.replaceState(null, '', `/overview?project=${NEXT}`)
      render(<Shell />)
      await screen.findByText(/2 つ目の問い/)
    }

    it('モデルの段階の所に, どの層から組むかを出す', async () => {
      await show({})
      expect(screen.getByTestId('overview-note-model')).toHaveTextContent(
        'someone/speech の層 8 からモデルを組みます。モデルの名前と層の番号は、問題の設定に入っています。',
      )
      expect(screen.getByTestId('overview-note-model')).not.toHaveTextContent('手順の下書き')
      expect(screen.getAllByTestId(/^overview-note-/)).toHaveLength(1)
    })

    it('手順の下書きも層に合わせて作るときだけ, そのことも出す', async () => {
      await show({ drafted: true })
      expect(screen.getByTestId('overview-note-model')).toHaveTextContent(
        /からモデルを組みます。.*データの分析の手順の下書きも、この層に合わせて作ります。$/,
      )
    })

    it('今の問題の設定で層を使わなければ, 組むとは書かずに, 使わない理由を出す', async () => {
      const unused = '今の作り方「一から学習」では使いません。'
      await show({ used: false, unused })
      const note = screen.getByTestId('overview-note-model')
      expect(note).toHaveTextContent(
        `someone/speech の層 8 を選んで始めた問題です。モデルの名前と層の番号は、問題の設定に入れてありますが、${unused}`,
      )
      expect(note).not.toHaveTextContent('組みます')
    })

    it('層を使うかを読めなければ, 組むとは言い切らない', async () => {
      await show({ used: null })
      const note = screen.getByTestId('overview-note-model')
      expect(note).toHaveTextContent(
        'someone/speech の層 8 を選んで始めた問題です。モデルの名前と層の番号は、問題の設定に入れました。使うかどうかは、問題の設定で確かめてください。',
      )
      expect(note).not.toHaveTextContent('組みます')
    })

    it('データや, モデルと層を入れられなかったら, その段階の所に理由を出す', async () => {
      const left = '層を測ったデータを、問題に入れられませんでした。'
      const unset = '選んだモデルと層を、問題の設定に書けませんでした。'
      // (前の問題から引き継いだ別の層が残っていると, 段階は使うと答える)
      await show({ left, unset })
      // データは問題の設定で入れる
      expect(screen.getByTestId('overview-note-problem')).toHaveTextContent(left)
      expect(screen.getByTestId('overview-note-model')).toHaveTextContent(unset)
      expect(screen.getByTestId('overview-note-model')).not.toHaveTextContent('組みます')
      expect(screen.queryByTestId('overview-note-data')).toBeNull()
    })

    it('評価に使う行を除いて入れたことは, データの分析の所に出す', async () => {
      const passed = {
        evaluation_rows: null,
        rest_rows: null,
        excluded_rows: null,
        dropped_rows: 100,
        left: null,
      }
      mockProblems([second])
      const theme = { ...link, order: 2, next: null, begun, passed, unit: '行' }
      const body = { ...derivedOverview(NEXT), name: second.name, theme }
      studio.byId[NEXT] = { status: 200, body }
      window.history.replaceState(null, '', `/overview?project=${NEXT}`)
      render(<Shell />)
      expect(await screen.findByTestId('overview-note-data')).toHaveTextContent(
        'テーマの評価に使う 100 行を除いた残りを、この問題に渡しました。',
      )
      expect(screen.queryByTestId('overview-note-problem')).toBeNull()
    })

    it('段に分けた問題では, 段の並びの上に出す', async () => {
      const left = '層を測ったデータを、問題に入れられませんでした。'
      const { progress } = derivedOverview(NEXT)
      const parts = ['天気', '傘']
      await show({ left }, { parts, part_progress: parts.map((part) => ({ part, progress })) })
      const section = screen.getByRole('region', { name: '段ごとの進み具合' })
      expect(section).toHaveTextContent(`${left}someone/speech の層 8 からモデルを組みます。`)
    })

    it('推論パッケージの記録のように, モデルの名前が無ければ出さない', async () => {
      await show({ model: { ...begun.model, name: null } })
      expect(screen.queryByTestId(/^overview-note-/)).toBeNull()
    })
  })

  it('答えた後に新しい推論の結果が出たら, バーも問題のページも答えの見直しへ進める', async () => {
    mockProblems([first, second])
    studio.byId['111111111111'] = {
      status: 200,
      body: { ...concluded({ ...link, renewed: true }), results },
    }
    window.history.replaceState(null, '', '/data?project=111111111111')
    await renderShell()
    const bar = await screen.findByRole('region', { name: '次にすること' })
    expect(within(bar).getByTestId('next-step-title')).toHaveTextContent(
      '新しい推論の結果があります。',
    )
    expect(bar).toHaveTextContent('答えを見直してください。')
    fireEvent.click(screen.getByRole('link', { name: '問題のページ' }))
    const step = await screen.findByRole('region', { name: '次にすること' })
    expect(step).toHaveTextContent('新しい推論の結果があります。答えを見直してください。')
    fireEvent.click(within(step).getByRole('link', { name: '答えを見直す' }))
    expect(here()).toBe('/themes/next?project=111111111111')
  })

  it('新しい結果では答えを確定し直せないとき, 次の問いを開くか, 次の問いを足す画面へ進める', async () => {
    mockProblems([first, second])
    const held = { ...link, renewed: true, decidable: false }
    studio.byId['111111111111'] = { status: 200, body: { ...concluded(held), results } }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    const { unmount } = render(<Shell />)
    const step = await screen.findByRole('region', { name: '次にすること' })
    expect(within(step).getByRole('link', { name: '次の問いを開く' })).toBeInTheDocument()
    expect(step).not.toHaveTextContent('見直')
    unmount()

    studio.byId['111111111111'] = {
      status: 200,
      body: { ...concluded({ ...held, next: null }), results },
    }
    render(<Shell />)
    const alone = await screen.findByRole('region', { name: '次にすること' })
    expect(alone).toHaveTextContent(
      '新しい推論の結果があります。この結果からは、まだ答えを決められません。前の答えのまま、次の問いへ進めます。',
    )
    fireEvent.click(within(alone).getByRole('link', { name: '次の問いへ進む' }))
    expect(here()).toBe('/themes/next?project=111111111111')
  })

  it('答えた問いのバーと問題のページとホームは, 同じことを勧める', async () => {
    const renewed = { renewed: true, decidable: true }
    // 元にしたものだけが変わり, 今の結果では確定し直せない (測り方を替えたときなど)
    const held = { review: true, renewed: false, decidable: false }
    for (const [changed, label, row] of [
      [renewed, '答えを見直す', '答えを見直す'],
      [{ ...renewed, next: null }, '答えを見直す', '答えを見直す'],
      [{ review: true }, '答えを見直す', '答えを見直す'],
      // 次の問いの問題がもうあるので, ホームではすることをその問題の行に出す
      [{}, '次の問いを開く', '答えを確定しました。'],
      [held, '次の問いを開く', '答えを確定しました。'],
      [{ ...held, renewed: true }, '次の問いを開く', '答えを確定しました。'],
      [{ ...held, next: null }, '次の問いへ進む', '次の問いへ進む'],
      [{ ...held, renewed: true, next: null }, '次の問いへ進む', '次の問いへ進む'],
    ] as const) {
      const item = concluded({ ...link, ...changed })
      mockProblems([first, second])
      studio.list = { status: 200, body: { items: [item] } }
      studio.byId['111111111111'] = { status: 200, body: { ...item, results } }
      window.history.replaceState(null, '', '/data?project=111111111111')
      const { unmount } = render(<Shell />)
      for (const place of ['バー', '問題のページ']) {
        if (place !== 'バー') fireEvent.click(screen.getByRole('link', { name: place }))
        const step = await screen.findByRole('region', { name: '次にすること' })
        expect(await within(step).findByRole('link', { name: label })).toBeInTheDocument()
      }
      fireEvent.click(screen.getByRole('link', { name: 'ML-Studio' }))
      expect(await screen.findByTestId('home-next')).toHaveTextContent(row)
      unmount()
    }
  })

  it('まだ答えていない問題のページは, テーマの行を出さず, 最新の結果に入り口を出す', async () => {
    mockProblems([first])
    studio.byId['111111111111'] = {
      status: 200,
      body: { ...concluded(), results },
    }
    window.history.replaceState(null, '', '/overview?project=111111111111')
    render(<Shell />)
    const latest = await screen.findByRole('region', { name: '最新の結果' })
    expect(screen.queryByTestId('overview-theme')).toBeNull()
    expect(document.body).not.toHaveTextContent('テーマ')
    fireEvent.click(within(latest).getByRole('link', { name: '結論を確定して、次の問いへ進む' }))
    expect(here()).toBe('/themes/next?project=111111111111')
  })

  it('問題が無くても, ホームから問いを書いて始められ, 戻るとホームに戻る', async () => {
    mockProblems([])
    studio.byId['themes'] = { status: 201, body: openThemeOf() }
    studio.byId[THEME] = { status: 200, body: openThemeOf() }
    window.history.replaceState(null, '', '/')
    render(<Shell />)
    fireEvent.click(await screen.findByRole('link', { name: '問いから始める' }))
    expect(here()).toBe('/themes/new')
    expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent('問いから始める')
    // 始めるまでは, 画面のどこにも専門の語を出さない
    expect(document.body).not.toHaveTextContent('テーマ')
    expect(screen.queryByRole('navigation', { name: '段階' })).toBeNull()
    for (const [name, value] of [
      ['目指すこと', '売り切れを減らす'],
      ['最初の問い', openOf().text],
    ] as const)
      fireEvent.change(screen.getByRole('textbox', { name }), { target: { value } })
    fireEvent.click(screen.getByRole('button', { name: 'この問いで始める' }))
    expect(
      await screen.findByRole('heading', { level: 1, name: '売り切れを減らす' }),
    ).toBeInTheDocument()
    expect(here()).toBe(`/themes/${THEME}`)
    // 始めた後は, 空の欄に戻らない
    window.history.back()
    expect(await screen.findByRole('heading', { name: 'ML-Studio へようこそ' })).toBeInTheDocument()
    expect(here()).toBe('/')
  })

  it('問題の決まらない答えの画面と, 形の違うテーマの URL はホームへ移す', async () => {
    for (const path of ['/themes/next', '/themes', '/themes/none']) {
      mockProblems([])
      window.history.replaceState(null, '', path)
      const { unmount } = render(<Shell />)
      expect(
        await screen.findByRole('heading', { name: 'ML-Studio へようこそ' }),
      ).toBeInTheDocument()
      expect(here()).toBe('/')
      unmount()
    }
  })
})
