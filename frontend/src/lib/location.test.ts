import { isSamePlace, safeStagePath, stagePathUrl } from './location'

describe('段階の中の行き先', () => {
  it('検索の引数は書き方のまま残し, project の組だけを今の問題にする', () => {
    expect(stagePathUrl('data', '/x?tab=2', '111111111111')).toBe(
      '/data/x?tab=2&project=111111111111',
    )
    expect(stagePathUrl('data', '/x?project=222222222222&tab=2', '111111111111')).toBe(
      '/data/x?project=111111111111&tab=2',
    )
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
    expect(isSamePlace('/train/projects/x/launch?run=r', 'train', '/projects/x/launch')).toBe(false)
    expect(isSamePlace('/data/sources/a', 'data', '/sources/a?tab=recipe')).toBe(false)
    expect(isSamePlace('/data/x?a=1&a=2', 'data', '/x?a=1')).toBe(false)
    expect(isSamePlace('/data', 'data', null)).toBe(true)
  })
})
