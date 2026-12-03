import { prepareSampleData, SAMPLES_URL } from './samples'

/** fetch を 1 つの応答に替え, 呼んだ引数を返す */
function stub(response: () => Promise<Response>) {
  const fetchMock = vi.fn(response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('prepareSampleData', () => {
  it('見本の名前を体で送り, 返った場所を返す', async () => {
    const fetchMock = stub(async () => new Response(JSON.stringify({ path: '/s/churn.csv' })))
    await expect(prepareSampleData('解約の引き止め')).resolves.toBe('/s/churn.csv')
    expect(fetchMock).toHaveBeenCalledWith(SAMPLES_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ example: '解約の引き止め' }),
    })
  })

  it('当てるデータが無い見本は null', async () => {
    stub(async () => new Response(JSON.stringify({ path: null })))
    await expect(prepareSampleData('写真の仕分け (既製のモデル)')).resolves.toBeNull()
  })

  it('作れないときは理由の文がある Error で reject する', async () => {
    stub(
      async () => new Response(JSON.stringify({ detail: '利用者の物があります' }), { status: 409 }),
    )
    await expect(prepareSampleData('解約の引き止め')).rejects.toThrow('利用者の物があります')
  })

  it('理由の文が無いエラーと通信の失敗と形の違う応答も Error で reject する', async () => {
    stub(async () => new Response('oops', { status: 500 }))
    await expect(prepareSampleData('x')).rejects.toThrow(/用意できませんでした \(500\)/)
    stub(async () => {
      throw new TypeError('Failed to fetch')
    })
    await expect(prepareSampleData('x')).rejects.toThrow(/ML-Studio が動いているか/)
    stub(async () => new Response(JSON.stringify({ path: 3 })))
    await expect(prepareSampleData('x')).rejects.toThrow(/場所を読めませんでした/)
    stub(async () => new Response('[]'))
    await expect(prepareSampleData('x')).rejects.toThrow(/場所を読めませんでした/)
  })
})
