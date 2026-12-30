import {
  FIRST,
  SECOND,
  baselineOf,
  carriedOf,
  evaluationOf,
  firstOf,
  layerSourceOf,
  layersOf,
  openOf,
  startLayerOf,
  tableOf,
  themeOf,
} from '../test/themes'
import {
  beginOptions,
  begunNotes,
  chosenBegin,
  nextLayers,
  startBody,
  WITHOUT_LAYER,
} from './begin'
import { answerTableOf } from './numbers'
import type { StartLayer } from './themes'

// 問いの問題を, 前提の答えで選んだ層から始めるか, 前の問題から続けるかの値

const MEASURE = 'a'.repeat(32)
const KEY = `${FIRST}:${MEASURE}`
const LABEL = 'someone/speech の層 8 から組む (測ったデータ: voices)'
const SENT = { question: FIRST, measure: MEASURE, layer: startLayerOf().layer }
const blank = openOf({ id: SECOND })
const carried = openOf({ id: SECOND, ...carriedOf() })
const theme = themeOf({ questions: [firstOf(), blank] })
const labels = (asked: typeof blank, layers: StartLayer[], found = theme) =>
  beginOptions(found, asked, layers).map((item) => item.label)

describe('何から始めるかの選択肢', () => {
  it('引き継ぐ問題が無ければ層から組むのを先に, あれば前のモデルから続けるのを先にする', () => {
    const layer = startLayerOf()
    expect(labels(blank, [layer])).toEqual([LABEL, '層を使わずに作る'])
    expect(labels(carried, [layer])).toEqual(['前のモデルから続ける', LABEL])
    const evaluation = evaluationOf({
      method: 'environment',
      data: { source: '/work/walk', loader: null, options: { episodes: 100 } },
    })
    expect(labels(carried, [layer], { ...theme, evaluations: [evaluation] })[0]).toBe(
      '前の方策から続ける',
    )
  })

  it('選んだ層が無いか, 問題を作れなければ, 選ばせない', () => {
    expect(labels(blank, [])).toEqual([])
    expect(labels(openOf({ start: null }), [startLayerOf()])).toEqual([])
    expect(startBody(chosenBegin([], null))).toBeNull()
  })

  it('同じモデルの同じ層を 2 度選んでいれば, どの問いで何を測ったかで見分けられる', () => {
    const other = startLayerOf({ question: SECOND, measure: 'b'.repeat(32), target: '長さ' })
    const third = startLayerOf({
      measure: 'c'.repeat(32),
      layer: { name: '層 12', node: null, layer: 12 },
    })
    expect(labels(blank, [startLayerOf(), other, third]).slice(0, 3)).toEqual([
      'someone/speech の層 8 から組む (1 つ目の問いで「高さ」を測った層。測ったデータ: voices)',
      'someone/speech の層 8 から組む (2 つ目の問いで「長さ」を測った層。測ったデータ: voices)',
      'someone/speech の層 12 から組む (測ったデータ: voices)',
    ])
  })

  it('同じ問いで同じ列を別のデータで測っていれば, データの名前で見分けられる', () => {
    const on = (source: string, measure: string) =>
      startLayerOf({ measure: measure.repeat(32), data: { source, loader: null, options: null } })
    expect(labels(blank, [on('/data/朝の声', 'a'), on('/data/夜の声', 'b')]).slice(0, 2)).toEqual([
      'someone/speech の層 8 から組む (1 つ目の問いで「高さ」を測った層。測ったデータ: 朝の声)',
      'someone/speech の層 8 から組む (1 つ目の問いで「高さ」を測った層。測ったデータ: 夜の声)',
    ])
    // 名前まで同じなら, 場所を全て出す
    expect(labels(blank, [on('/朝/声', 'a'), on('/夜/声', 'b')]).slice(0, 2)).toEqual([
      'someone/speech の層 8 から組む (1 つ目の問いで「高さ」を測った層。測ったデータ: /朝/声)',
      'someone/speech の層 8 から組む (1 つ目の問いで「高さ」を測った層。測ったデータ: /夜/声)',
    ])
  })

  it('選んでいないか, 選んだものがもう無ければ, 先頭のものにする', () => {
    const options = beginOptions(theme, blank, [startLayerOf()])
    expect(startBody(chosenBegin(options, null))).toEqual(SENT)
    expect(startBody(chosenBegin(options, 'gone'))).toEqual(SENT)
    expect(startBody(chosenBegin(options, WITHOUT_LAYER))).toBeNull()
    const after = beginOptions(theme, carried, [startLayerOf()])
    expect(startBody(chosenBegin(after, null))).toBeNull()
    expect(startBody(chosenBegin(after, KEY))).toEqual(SENT)
  })
})

describe('選んだ層から始めた問いのカードに出す文', () => {
  const { target: _, ...layer } = startLayerOf()
  const problem = { id: 'p', name: 'その層', missing: false }
  const use = { used: true, drafted: true, unused: null }
  const begun = { ...layer, conclusion: 1, placed: true, left: null, unset: null, ...use }

  it('どの層から始め, その層を何のデータで選んだかと, 入れられなかった理由を出す', () => {
    const from =
      'someone/speech の層 8 から始めた問題です。この層は、データ (voices) で測って選びました。'
    expect(begunNotes(theme, { begun, problem })).toEqual([from])
    const left = 'データを入れられませんでした。'
    const unset = '層を書けませんでした。'
    expect(begunNotes(theme, { begun: { ...begun, left, unset }, problem })).toEqual([
      from,
      left,
      unset,
    ])
  })

  it('今の問題の設定で層を使わなければ, 理由も出す. 層を書けていなければ, そちらだけを出す', () => {
    const unused = '今の作り方「一から学習」では使いません。'
    const scratch = { ...begun, used: false, unused }
    expect(begunNotes(theme, { begun: scratch, problem }).slice(1)).toEqual([
      `モデルの名前と層の番号は、問題の設定に入れてありますが、${unused}`,
    ])
    const unset = '層を書けませんでした。'
    expect(begunNotes(theme, { begun: { ...scratch, unset }, problem }).slice(1)).toEqual([unset])
  })

  it('同じ名前の別のデータで始めた問いがほかにあれば, 場所を全て出す', () => {
    const data = { source: '/別/voices', loader: null, options: null }
    const other = openOf({ id: SECOND, begun: { ...begun, data } })
    const found = themeOf({ questions: [firstOf(), other] })
    expect(begunNotes(found, { begun, problem })[0]).toContain('データ (/data/voices) で')
  })

  it('層から始めていないか, 問題が消えていれば, 何も出さない', () => {
    expect(begunNotes(theme, { begun: null, problem })).toEqual([])
    expect(begunNotes(theme, { begun, problem: { ...problem, missing: true } })).toEqual([])
    expect(begunNotes(theme, { begun, problem: null })).toEqual([])
  })
})

describe('次の問いの問題を始められる層', () => {
  it('答えの欄の表で選んだ公開のモデルの層を, 前提の層より先に並べる', () => {
    const before = startLayerOf({ question: 'z', measure: 'd'.repeat(32) })
    const bundle = { ...layerSourceOf().model, name: null, bundle: 'b1' }
    const layer = { name: '層 12', node: null, layer: 12 }
    const tables = [
      answerTableOf(tableOf()),
      // 推論パッケージの層からは組めない. 比べる相手の表には, 選んだ層が無い
      layersOf({ id: 'e'.repeat(32), model: bundle }),
      layersOf({ layer }),
      baselineOf(),
    ]
    expect(nextLayers(openOf({ layers: [before] }), tables)).toEqual([
      startLayerOf({ layer }),
      before,
    ])
    expect(nextLayers(openOf(), [])).toEqual([])
  })

  it('同じ測定の層は 1 つにし, 答えの欄で選んでいるほうを使う', () => {
    const layer = { name: '層 12', node: null, layer: 12 }
    const question = openOf({ layers: [startLayerOf()] })
    expect(nextLayers(question, [layersOf({ layer }), layersOf()])).toEqual([
      startLayerOf({ layer }),
    ])
  })
})
