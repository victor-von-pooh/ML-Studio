import { resolveLocation } from './lib/location'
import {
  STAGES,
  overviewUrl,
  partFromSearch,
  projectFromSearch,
  searchWithPart,
  searchWithProject,
  stageApiBase,
  stageBase,
  stageFromPath,
  stageUrl,
} from './stages'

describe('段階の選び方', () => {
  it('経路の最初の区切りで, ML-Studio に載っている段階を選ぶ', () => {
    expect(stageFromPath('/problem')).toBe('problem')
    expect(stageFromPath('/problem/problems/abc')).toBe('problem')
    expect(stageFromPath('/')).toBeNull()
    expect(stageFromPath('/unknown')).toBeNull()
    // 頭の一部だけが合うものは選ばない
    expect(stageFromPath('/problems')).toBeNull()
    expect(stageFromPath('/data')).toBe('data')
    expect(stageFromPath('/data/sources/abc')).toBe('data')
    expect(stageFromPath('/model')).toBe('model')
    expect(stageFromPath('/train')).toBe('train')
    expect(stageFromPath('/train/projects/abc')).toBe('train')
    expect(stageFromPath('/infer')).toBe('infer')
    expect(stageFromPath('/infer/results/abc')).toBe('infer')
  })

  it('5 つの段階を決まった順で並べ, 頭を段階の鍵から作る', () => {
    expect(STAGES.map((stage) => stage.key)).toEqual(['problem', 'data', 'model', 'train', 'infer'])
    expect(stageBase('problem')).toBe('/problem')
    expect(stageApiBase('problem')).toBe('/api/problem')
    expect(stageBase('data')).toBe('/data')
    expect(stageApiBase('data')).toBe('/api/data')
    expect(stageBase('model')).toBe('/model')
    expect(stageApiBase('model')).toBe('/api/model')
    expect(stageBase('train')).toBe('/train')
    expect(stageApiBase('train')).toBe('/api/train')
    expect(stageBase('infer')).toBe('/infer')
    expect(stageApiBase('infer')).toBe('/api/infer')
  })

  it('/ はホームにし, 段階に合わない経路はホームに置き換える', () => {
    localStorage.setItem('studio-project', '111111111111')
    window.history.replaceState(null, '', '/')
    expect(resolveLocation(true)).toMatchObject({ home: true, project: null, replaced: false })
    expect(window.location.pathname).toBe('/')

    window.history.replaceState(null, '', '/unknown/x?project=111111111111')
    expect(resolveLocation(true)).toMatchObject({ home: true, project: null, replaced: true })
    expect(window.location.pathname + window.location.search).toBe('/')
    localStorage.clear()

    // 段階の中の経路はそのまま
    window.history.replaceState(null, '', '/problem/problems/abc')
    expect(resolveLocation(true).stage).toBe('problem')
    expect(window.location.pathname).toBe('/problem/problems/abc')
  })
})

describe('検索の引数の問題', () => {
  it('問題を読み, 他の引数を残して入れ替える', () => {
    expect(projectFromSearch('?project=111111111111&a=1')).toBe('111111111111')
    expect(projectFromSearch('?a=1')).toBeNull()
    expect(projectFromSearch('?project=')).toBeNull()
    expect(searchWithProject('?a=1', '111111111111')).toBe('?a=1&project=111111111111')
    expect(searchWithProject('?project=111111111111&a=1', '222222222222')).toBe(
      '?project=222222222222&a=1',
    )
    expect(searchWithProject('?project=111111111111', null)).toBe('')
    // 識別子の形でない値は読まない
    expect(projectFromSearch('?project=..')).toBeNull()
    expect(projectFromSearch('?project=ABCDEF012345')).toBeNull()
    // 他の引数の書き方は変えず, project の組だけを替える
    expect(searchWithProject('?a=%20b&project=111111111111&c=d+e', '222222222222')).toBe(
      '?a=%20b&project=222222222222&c=d+e',
    )
    expect(searchWithProject('?a=%20b&project=111111111111&c=d+e', null)).toBe('?a=%20b&c=d+e')
  })

  it('段を読み, 他の引数を残して入れ替える', () => {
    expect(partFromSearch('?project=111111111111&part=%E5%82%98')).toBe('傘')
    expect(partFromSearch('?part=1+%E6%AE%B5%E7%9B%AE')).toBe('1 段目')
    expect(partFromSearch('?part=')).toBeNull()
    expect(partFromSearch('?a=1')).toBeNull()
    expect(searchWithPart('?project=111111111111', '傘')).toBe(
      '?project=111111111111&part=%E5%82%98',
    )
    expect(searchWithPart('?part=a&project=111111111111', 'b')).toBe('?part=b&project=111111111111')
    // 符号化した名前の組も同じ引数として替え, 二重にしない
    expect(searchWithPart('?%70art=a&tab=2', null)).toBe('?tab=2')
    expect(searchWithPart('?part=a&tab=2', null)).toBe('?tab=2')
  })

  it('段階の頭と問題のページの URL に段を入れる (問題が無ければ入れない)', () => {
    expect(stageUrl('data', '111111111111', '傘')).toBe('/data?project=111111111111&part=%E5%82%98')
    expect(stageUrl('data', null, '傘')).toBe('/data')
    expect(overviewUrl('111111111111', '傘')).toBe('/overview?project=111111111111&part=%E5%82%98')
    expect(overviewUrl('111111111111')).toBe('/overview?project=111111111111')
  })

  it('段階の頭の URL に問題を入れる (頭の経路は変えない)', () => {
    expect(stageUrl('train', '111111111111')).toBe('/train?project=111111111111')
    expect(stageUrl('train', null)).toBe('/train')
    expect(stageBase('train')).toBe('/train')
  })
})
