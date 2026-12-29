import {
  hrefWithoutPart,
  isSamePlace,
  resolveLocation,
  safeStagePath,
  stagePathUrl,
} from './location'

describe('段階の中の行き先', () => {
  it('検索の引数は書き方のまま残し, project の組だけを今の問題にする', () => {
    expect(stagePathUrl('data', '/x?tab=2', '111111111111')).toBe(
      '/data/x?tab=2&project=111111111111',
    )
    expect(stagePathUrl('data', '/x?project=222222222222&tab=2', '111111111111')).toBe(
      '/data/x?project=111111111111&tab=2',
    )
  })

  it('段を渡すと part の組を今の段にし, path の中の part を二重にしない', () => {
    expect(stagePathUrl('data', '/x?part=a&tab=2', '111111111111', '傘')).toBe(
      '/data/x?part=%E5%82%98&tab=2&project=111111111111',
    )
    expect(stagePathUrl('data', null, '111111111111', '傘')).toBe(
      '/data?project=111111111111&part=%E5%82%98',
    )
    // 段を渡さないときと問題が無いときは, path の中の part も外す
    expect(stagePathUrl('data', '/x?part=a', '111111111111')).toBe('/data/x?project=111111111111')
    expect(stagePathUrl('data', '/x', null, '傘')).toBe('/data/x')
  })

  it('part を外した場所は, 段だけが違う URL を同じに扱う', () => {
    expect(hrefWithoutPart('/infer/results/a?project=111111111111&part=%E5%82%98')).toBe(
      '/infer/results/a?project=111111111111',
    )
    expect(hrefWithoutPart('/infer/results/a?part=x')).toBe('/infer/results/a')
  })

  it('問題が null なら, path の中の project を外す', () => {
    expect(stagePathUrl('data', '/x?project=222222222222&tab=2', null)).toBe('/data/x?tab=2')
    expect(stagePathUrl('data', null, null)).toBe('/data')
  })

  it('段階の外を指す path (.. と %2e%2e) は段階の頭にする', () => {
    for (const path of ['/../x', '/%2e%2e/x', '/a/../../infer', '/%2E%2E/train']) {
      expect(safeStagePath('data', path)).toBeNull()
      expect(stagePathUrl('data', path, '111111111111')).toBe('/data?project=111111111111')
    }
    expect(safeStagePath('data', '/a/../b')).toBe('/a/../b')
    expect(stagePathUrl('data', '/a/../b', null)).toBe('/data/b')
  })

  it('同じ場所は project と引数の順と末尾の / を見ずに比べる', () => {
    expect(isSamePlace('/data/x/?b=2&a=1&project=111111111111', 'data', '/x?a=1&b=2')).toBe(true)
    expect(isSamePlace('/data/x?a=2', 'data', '/x?a=1')).toBe(false)
    // 見ない引数 (問題の画面の節) は今の URL にだけあっても同じ. 他の引数は今の URL にだけ
    // あっても, 行き先にだけあっても違う
    expect(isSamePlace('/problem/problems/a?section=3', 'problem', '/problems/a')).toBe(true)
    // 段は次にすることのバーが別に比べるので, ここでは見ない
    expect(isSamePlace('/data/x?part=%E5%82%98', 'data', '/x?part=a')).toBe(true)
    expect(isSamePlace('/train/projects/x/launch?run=r', 'train', '/projects/x/launch')).toBe(false)
    expect(isSamePlace('/data/sources/a', 'data', '/sources/a?tab=recipe')).toBe(false)
    expect(isSamePlace('/data/x?a=1&a=2', 'data', '/x?a=1')).toBe(false)
    expect(isSamePlace('/data', 'data', null)).toBe(true)
  })
})

describe('答えと次の問いの画面と, テーマの画面の URL', () => {
  /** URL を開いたときの画面と, 置き換えた後の URL */
  const open = (url: string) => {
    window.history.replaceState(null, '', url)
    const { answer, home, theme, project } = resolveLocation(false)
    return { answer, home, theme, project, url: window.location.pathname + window.location.search }
  }

  it('答えは問題に 1 つなので, 段を外して開く. 問題が無ければホームへ移す', () => {
    expect(open('/themes/next?project=111111111111&part=a')).toEqual({
      answer: true,
      home: false,
      theme: null,
      project: '111111111111',
      url: '/themes/next?project=111111111111',
    })
    expect(open('/themes/next')).toMatchObject({ answer: false, home: true, url: '/' })
  })

  it('テーマはいくつもの問題をまとめるので, 問題を外して開く. 識別子の形でなければホームへ移す', () => {
    expect(open('/themes/aaaaaaaaaaaa?project=111111111111')).toEqual({
      answer: false,
      home: false,
      theme: 'aaaaaaaaaaaa',
      project: null,
      url: '/themes/aaaaaaaaaaaa',
    })
    expect(open('/themes/AAAA')).toMatchObject({ home: true, theme: null, url: '/' })
  })

  it('問いから始める画面は, 開いたときの問題と段を外して開く', () => {
    window.history.replaceState(null, '', '/themes/new/?project=111111111111&part=a')
    expect(resolveLocation(true)).toMatchObject({
      start: true,
      home: false,
      theme: null,
      project: null,
      replaced: true,
    })
    expect(window.location.pathname + window.location.search).toBe('/themes/new')
    expect(resolveLocation(false)).toMatchObject({ start: true, replaced: false })
  })
})
