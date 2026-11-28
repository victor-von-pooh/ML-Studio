import { readStage } from './lib/location'
import {
  STAGES,
  projectFromSearch,
  searchWithProject,
  stageApiBase,
  stageBase,
  stageFromPath,
  stageUrl,
} from './stages'

describe('段階の選び方', () => {
  it('経路の最初の区切りで, 殻に載っている段階を選ぶ', () => {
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

  it('段階に合わない経路は最初の段階の頭に置き換える', () => {
    window.history.replaceState(null, '', '/')
    expect(readStage()).toBe('problem')
    expect(window.location.pathname).toBe('/problem')

    window.history.replaceState(null, '', '/unknown/x')
    expect(readStage()).toBe('problem')
    expect(window.location.pathname).toBe('/problem')

    // 段階の中の経路はそのまま
    window.history.replaceState(null, '', '/problem/problems/abc')
    expect(readStage()).toBe('problem')
    expect(window.location.pathname).toBe('/problem/problems/abc')
  })
})

describe('検索の引数の問題', () => {
  it('問題を読み, 他の引数を残して入れ替える', () => {
    expect(projectFromSearch('?project=p1&a=1')).toBe('p1')
    expect(projectFromSearch('?a=1')).toBeNull()
    expect(projectFromSearch('?project=')).toBeNull()
    expect(searchWithProject('?a=1', 'p1')).toBe('?a=1&project=p1')
    expect(searchWithProject('?project=p1&a=1', 'p2')).toBe('?project=p2&a=1')
    expect(searchWithProject('?project=p1', null)).toBe('')
    // 区切りや空白を含む識別子も往復できる
    expect(projectFromSearch(searchWithProject('', 'a/b c&d'))).toBe('a/b c&d')
  })

  it('段階の頭の URL に問題を入れる (頭の経路は変えない)', () => {
    expect(stageUrl('train', 'p1')).toBe('/train?project=p1')
    expect(stageUrl('train', null)).toBe('/train')
    expect(stageBase('train')).toBe('/train')
  })
})
