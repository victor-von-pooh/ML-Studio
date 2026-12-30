import {
  EMPTY_LAYERS_DRAFT,
  EMPTY_LAYERS_FORM,
  askedBody,
  clueLabels,
  concludedTables,
  countedText,
  dataLabel,
  guessedForm,
  isConcluded,
  isLayersDraft,
  isNumericColumn,
  layerRows,
  layersBody,
  layersErrors,
  layersFormOf,
  layerIn,
  leftText,
  metricNamed,
  metricOf,
  notesOf,
  pickOfLayers,
  pickedTables,
  spacedName,
  unfitOf,
  usedData,
  valuelessLayers,
  withLayers,
  withTarget,
  withoutItem,
  type LayersForm,
} from './layers'
import { EMPTY_NUMBERS } from './numbers'
import {
  CLUES,
  MEASURED,
  NOTES,
  NO_GAP,
  OTHER_MEASURED,
  askedLayersOf,
  layerTablesOf,
  layersItemOf,
  layersResultOf,
  unfinishedOf,
} from '../test/layers'
import {
  evaluationOf,
  evidenceWith,
  openConclusionOf,
  openOf,
  openThemeOf,
  takenOf,
  themeOf,
} from '../test/themes'

// 層ごとの測定の, 頼む欄の値と送る内容, 選んだ層の表, 確定できない表の見分け方

const COLUMNS = [
  { name: '高さ', values: ['320.2', '329.7', '150.7'] },
  { name: '高低', values: ['高い', '高い', '低い'] },
  { name: '当たり', values: ['0', '1', '1'] },
  { name: '空', values: ['', ' '] },
  // 「, 」で区切った表では, 列の名前と値の前に空白が付く
  { name: ' 有無', values: [' 有', ' 無', ' 有'] },
]

const TABLE = { columns: COLUMNS, options: null }

const formOf = (changed: Partial<LayersForm> = {}): LayersForm => ({
  ...EMPTY_LAYERS_FORM,
  name: ' someone/speech ',
  data: { source: ' /data/voices ', loader: null, options: null },
  target: '高さ',
  ...changed,
})

describe('頼む内容', () => {
  it('列の中身から, 当てたい答えが種類か数かを決める', () => {
    expect(guessedForm(COLUMNS, '高さ')).toBe('values')
    expect(guessedForm(COLUMNS, '高低')).toBe('classes')
    // 0 と 1 だけの列は, 数でなく 2 つの種類と見る
    expect(guessedForm(COLUMNS, '当たり')).toBe('classes')
    expect(guessedForm(COLUMNS, '空')).toBeNull()
    expect(guessedForm(COLUMNS, '無い列')).toBeNull()
    expect(guessedForm(COLUMNS, ' 有無')).toBe('classes')
    expect(guessedForm(COLUMNS, '有無')).toBeNull()
  })

  it('初めの値がどれも数の列を見分ける', () => {
    expect(
      ['高さ', '当たり', '高低', '空', '無い列'].map((name) => isNumericColumn(COLUMNS, name)),
    ).toEqual([true, true, false, false, false])
  })

  it('列を替えたら, 種類か数か, 測り方の項目, 見つけたい種類を決め直す', () => {
    const before = formOf({
      target: '高低',
      form: 'classes',
      metric: 'recall',
      positive: '高い',
      group_column: '話者',
      limit: '500',
    })
    const after = { ...before, ...withTarget('高さ') }
    expect(after).toEqual({ ...before, target: '高さ', form: null, metric: '', positive: '' })
    expect(metricOf(after, COLUMNS)?.name).toBe('mae')
  })

  it('前後の空白だけが違う名前を見分ける', () => {
    const names = COLUMNS.map((column) => column.name)
    expect(spacedName(names, '有無')).toBe(' 有無')
    expect(spacedName(names, '有無 ')).toBe(' 有無')
    for (const written of [' 有無', '高さ', '有', '', ' '])
      expect(spacedName([...names, ''], written)).toBeNull()
  })

  it('モデル, データ, 列だけを書けば, 残りは初めの値で送れる', () => {
    expect(layersErrors(formOf(), COLUMNS)).toEqual({})
    expect(layersBody(formOf(), TABLE)).toEqual({
      model: { name: 'someone/speech', revision: null },
      data: { source: '/data/voices', loader: null, options: null },
      metric: { name: 'mae', better: 'lower' },
      target: '高さ',
      positive: null,
      id_column: null,
      group_column: null,
      untrained: true,
      limit: null,
    })
  })

  it('項目ごとに良い向きを決め, 見つけたい種類は, 要る項目でだけ送る', () => {
    const classes = formOf({ target: '高低', positive: '高い' })
    expect(layersBody(classes, TABLE)).toMatchObject({
      metric: { name: 'accuracy', better: 'higher' },
      positive: null,
    })
    expect(layersBody({ ...classes, metric: 'recall' }, TABLE)).toMatchObject({
      metric: { name: 'recall', better: 'higher' },
      positive: '高い',
    })
    expect(metricOf({ ...classes, metric: 'loss' }, COLUMNS)?.better).toBe('lower')
    // 種類の項目を選んだ後に数へ替えたら, 数の初めの項目にする
    expect(metricOf({ ...classes, metric: 'recall', form: 'values' }, COLUMNS)?.name).toBe('mae')
  })

  it('列と種類の名前は, 前後の空白を除かずに送り, 空白だけなら書いていないことにする', () => {
    const spaced = {
      target: ' 有無',
      positive: ' 有',
      id_column: ' 番号 ',
      group_column: '\t話者',
    }
    const recall = formOf({ ...spaced, metric: 'recall' })
    expect(layersErrors(recall, COLUMNS)).toEqual({})
    expect(layersBody(recall, TABLE)).toMatchObject(spaced)
    const blank = formOf({ target: ' ', id_column: ' ', group_column: '\t' })
    expect(layersErrors(blank, COLUMNS)).toHaveProperty('target')
    expect(layersErrors({ ...recall, positive: ' ' }, COLUMNS)).toHaveProperty('positive')
    expect(layersBody({ ...blank, target: '高さ' }, TABLE)).toMatchObject({
      id_column: null,
      group_column: null,
    })
  })

  it('手がかりがあるかを言える項目を, 当てたい答えの種類ごとに並べる', () => {
    expect(clueLabels('classes', CLUES)).toBe(
      '当たった割合（accuracy）か、答えの自信の外れ具合（loss）',
    )
    expect(clueLabels('values', CLUES)).toBe(
      '外れた大きさの平均（MAE）か、大きな外れを重く見た、外れの平均（RMSE）',
    )
    expect(clueLabels('classes', [])).toBe('')
    expect(metricNamed('precision')).toMatchObject({ form: 'classes', metric: { picks: true } })
    expect(metricNamed('f1')).toBeNull()
  })

  it('読み方の要る表では, 読んで分かった読み方を送り, 前に使ったデータの読み方があればそれを使う', () => {
    const options = { header_row: 2, data_start: 3 }
    expect(layersBody(formOf(), { ...TABLE, options }).data).toEqual({
      source: '/data/voices',
      loader: null,
      options,
    })
    const given = { source: '/data/voices', loader: 'csv', options: { sep: ';' } }
    expect(layersBody(formOf({ data: given }), { ...TABLE, options }).data).toEqual(given)
  })

  it('足りない欄と, 送れない値を見つける', () => {
    expect(Object.keys(layersErrors(EMPTY_LAYERS_FORM, []))).toEqual(['name', 'data', 'target'])
    expect(layersErrors({ ...formOf(), model: 'bundle' }, COLUMNS)).toHaveProperty('bundle')
    // 列を読めなければ, 種類か数かは人が選ぶ
    expect(layersErrors(formOf(), [])).toHaveProperty('form')
    expect(layersErrors(formOf({ form: 'values' }), [])).toEqual({})
    const recall = formOf({ target: '高低', metric: 'recall' })
    expect(layersErrors(recall, COLUMNS)).toHaveProperty('positive')
    for (const limit of ['9', '1.5', '-20', '十'])
      expect(layersErrors(formOf({ limit }), COLUMNS)).toHaveProperty('limit')
    expect(layersErrors(formOf({ limit: '10' }), COLUMNS)).toEqual({})
  })

  it('前に頼んだ内容を欄に戻して送ると, 同じ内容になる', () => {
    const asked = askedLayersOf({
      model: { name: null, revision: null, bundle: 'bbbbbbbbbbbb' },
      data: { source: '/data/voices.csv', loader: 'csv', options: { sep: ';' } },
      metric: { name: 'recall', better: 'higher' },
      positive: '高い',
      id_column: '番号',
      group_column: '話者',
      untrained: false,
      limit: 500,
    })
    const body = layersBody(layersFormOf(asked), { columns: [], options: null })
    expect(body).toEqual(askedBody(asked))
    expect(body.model).toEqual({ bundle: 'bbbbbbbbbbbb' })
    expect(askedBody(askedLayersOf()).model).toEqual({ name: 'someone/speech', revision: null })
  })
})

describe('前に使ったデータ', () => {
  it('この問いの測定, 評価のデータ, 答えの根拠の順に, 同じ場所を 1 つにして並べる', () => {
    const policy = evaluationOf({
      id: 'cccccccccccc',
      method: 'environment',
      data: { source: '/envs/walk', loader: null, options: { episodes: 100 } },
    })
    const theme = themeOf({
      evaluations: [takenOf(), policy],
      questions: [
        openOf({
          conclusions: [
            openConclusionOf({
              evidence: layerTablesOf({
                data: { source: '/data/past', loader: null, options: null },
              }).map(evidenceWith),
            }),
          ],
        }),
      ],
    })
    const items = [
      layersItemOf(),
      layersItemOf({
        id: OTHER_MEASURED,
        asked: askedLayersOf({ data: { source: '/data/new', loader: null, options: null } }),
      }),
    ]
    // 評価用の行を取り分けた後の表でなく, 取り分ける前のデータを出す
    expect(usedData(theme, items).map((data) => data.source)).toEqual([
      '/data/new',
      '/data/voices',
      takenOf().set_aside!.original.source,
      '/data/past',
    ])
  })

  it('同じ名前のデータが 2 つあれば, 場所を全て出す', () => {
    const data = (source: string) => ({ source, loader: null, options: null })
    const all = [data('/a/voices'), data('/b/voices'), data('/a/songs')]
    expect(all.map((item) => dataLabel(openThemeOf(), all, item))).toEqual([
      '/a/voices',
      '/b/voices',
      'songs',
    ])
  })
})

describe('選んだ層の表', () => {
  const manual = { ...EMPTY_NUMBERS, what: '手で数えた数' }

  it('一番良い層, 差を言い切れない層, 比べた向きを, 層ごとの行にする', () => {
    const rows = layerRows(layersItemOf())
    expect(rows.map(({ name, best, even }) => [name, best, even])).toEqual([
      ['層 0', false, false],
      ['層 8', true, false],
      ['層 12', false, true],
    ])
    expect(rows[0]).toMatchObject({
      value: { value: 40, low: 36, high: 44 },
      untrained: { value: 41 },
      blind: 'better',
      learned: 'unsure',
    })
    const alone = layersItemOf({ result: layersResultOf({ untrained: null }) })
    expect(layerRows(alone)[0]!.untrained).toBeNull()
    expect(layerRows(unfinishedOf({ state: 'waiting' }))).toEqual([])
  })

  it('差を求められなかった層は, 差を言い切れない層と分ける', () => {
    const { layers } = layersResultOf()
    const changed = layers.map((layer) => ({
      ...layer,
      from_blind: NO_GAP,
      from_untrained: NO_GAP,
    }))
    const [row] = layerRows(layersItemOf({ result: layersResultOf({ layers: changed }) }))
    expect(row).toMatchObject({ blind: null, learned: null })
  })

  it('値を求められなかった層を見つける', () => {
    const { layers } = layersResultOf()
    expect(valuelessLayers(layersResultOf())).toEqual([])
    const changed = layers.map((layer) =>
      layer.title === '層 8'
        ? layer
        : { ...layer, metrics: [{ value: null, low: null, high: null }] },
    )
    expect(valuelessLayers(layersResultOf({ layers: changed }))).toEqual(['層 0', '層 12'])
  })

  it('注意は, 測った後に足した知らせも入った, 表のものを使う', () => {
    expect(notesOf(layersItemOf())).toEqual(NOTES)
    const added = [...NOTES, '作り直されました。']
    expect(notesOf(layersItemOf({ tables: layerTablesOf({ notes: added }) }))).toEqual(added)
    // 根拠にできる表が無くても, 測った結果の知らせは出す
    expect(notesOf(layersItemOf({ tables: [] }))).toEqual(NOTES)
    expect(notesOf(unfinishedOf({ state: 'failed' }))).toEqual([])
  })

  it('層の値の表だけに選んだ層を入れ, 数と, 比べる相手の表は変えない', () => {
    const item = layersItemOf()
    const [layers, baseline] = pickedTables(item, '層 12')
    expect(layers).toEqual({
      ...item.tables[0],
      source: { ...item.tables[0]!.source, layer: { name: '層 12', node: null, layer: 12 } },
    })
    expect(baseline).toEqual(item.tables[1])
    // 今の結果に無い層は入れない
    expect(pickedTables(item, '層 99')).toEqual(item.tables)
  })

  it('答えに入れる測定は 1 つにし, 手で書いた表は残す', () => {
    const [first, second] = [layerTablesOf(), layerTablesOf({ id: OTHER_MEASURED })]
    expect(withLayers([manual], first)).toEqual([...first, manual])
    expect(withLayers([manual, ...first, EMPTY_NUMBERS], second)).toEqual([
      manual,
      ...second,
      EMPTY_NUMBERS,
    ])
    expect(withLayers([...first, manual], [])).toEqual([manual])
  })

  it('答えに入れた層, 書きかけで選んだ層, 一番良い層の順に使う', () => {
    const item = layersItemOf()
    const draft = { ...EMPTY_LAYERS_DRAFT, picks: { [MEASURED]: '層 0' } }
    expect(pickOfLayers(item, pickedTables(item, '層 12'), draft)).toBe('層 12')
    expect(pickOfLayers(item, [], draft)).toBe('層 0')
    expect(pickOfLayers(item, [], EMPTY_LAYERS_DRAFT)).toBe('層 8')
    const gone = { ...EMPTY_LAYERS_DRAFT, picks: { [MEASURED]: '層 99' } }
    expect(pickOfLayers(item, [], gone)).toBe('層 8')
  })
})

describe('確定できない表', () => {
  const question = openOf()
  const item = layersItemOf()
  const tables = pickedTables(item, '層 12')

  it('今の結果と同じ表は, 選んだ層が違っても確定できる', () => {
    expect(unfitOf(question, tables, [item])).toBeNull()
    expect(unfitOf(question, [], [item])).toBeNull()
    expect(unfitOf(question, [EMPTY_NUMBERS], [])).toBeNull()
  })

  it('数か知らせが替わった, 結果が無い, 測定が無いことを見分ける', () => {
    const renewed = layersItemOf({ tables: layerTablesOf({ notes: ['作り直されました。'] }) })
    expect(unfitOf(question, tables, [renewed])).toEqual({ id: MEASURED, why: 'changed' })
    // 選んだ層が今の結果に無くても, 測り直されている
    const fewer = layersItemOf({ choices: item.choices.slice(0, 2) })
    expect(unfitOf(question, tables, [fewer])?.why).toBe('changed')
    for (const state of ['lost', 'stopped', 'failed', 'reading'] as const)
      expect(unfitOf(question, tables, [unfinishedOf({ state })])?.why).toBe('unfinished')
    expect(unfitOf(question, tables, [])?.why).toBe('missing')
    // 今は読めないだけの結果は, 変わったとは言わない
    expect(unfitOf(question, tables, [unfinishedOf({ state: 'unread' })])).toBeNull()
  })

  it('前に確定した表は, 測定が消えていても確定できる', () => {
    const settled = openOf({
      conclusions: [openConclusionOf({ evidence: tables.map(evidenceWith) })],
    })
    expect(unfitOf(settled, tables, [])).toBeNull()
    // 確定した後に層を選び直した表は, 前の表とは違う
    expect(unfitOf(settled, pickedTables(item, '層 0'), [])?.why).toBe('missing')
  })
})

describe('測定を消した後の表', () => {
  const item = layersItemOf()
  const manual = { ...EMPTY_NUMBERS, what: '手で数えた数' }
  const settled = (...names: string[]) =>
    openOf({
      conclusions: names.map((name) =>
        openConclusionOf({ evidence: pickedTables(item, name).map(evidenceWith) }),
      ),
    })

  it('確定していない表は外し, 手で書いた表と, ほかの測定の表は残す', () => {
    const tables = [manual, ...pickedTables(item, '層 12')]
    expect(withoutItem(openOf(), tables, MEASURED)).toEqual([manual])
    expect(withoutItem(openOf(), tables, OTHER_MEASURED)).toBe(tables)
  })

  it('前に確定した表は残し, 確定した後に選び直した表は, 一番新しい確定した答えの表に戻す', () => {
    const question = settled('層 0', '層 8')
    const past = concludedTables(question, MEASURED)
    expect(past.map(layerIn)).toEqual(['層 8', '層 0'])
    expect(concludedTables(question, OTHER_MEASURED)).toEqual([])
    for (const name of ['層 0', '層 8']) {
      const tables = pickedTables(item, name)
      expect(isConcluded(question, MEASURED, tables)).toBe(true)
      expect(withoutItem(question, tables, MEASURED)).toBe(tables)
    }
    const changed = [manual, ...pickedTables(item, '層 12')]
    expect(isConcluded(question, MEASURED, changed.slice(1) as typeof item.tables)).toBe(false)
    expect(withoutItem(question, changed, MEASURED)).toEqual([
      manual,
      ...pickedTables(item, '層 8'),
    ])
  })

  it('一番新しい確定した答えにこの測定の表が無ければ, 前の答えの表には戻さずに外す', () => {
    const other = layersItemOf({ id: OTHER_MEASURED })
    const changed = [manual, ...pickedTables(item, '層 12')]
    for (const evidence of [[], pickedTables(other, '層 0').map(evidenceWith)]) {
      const question = settled('層 8')
      question.conclusions.push(openConclusionOf({ evidence }))
      expect(withoutItem(question, changed, MEASURED)).toEqual([manual])
      // 前に確定した表と同じなら, 確定できるので残す
      const past = pickedTables(item, '層 8')
      expect(withoutItem(question, past, MEASURED)).toBe(past)
    }
  })
})

describe('書きかけと文', () => {
  it('形の違う書きかけは読まない', () => {
    expect(isLayersDraft(JSON.parse(JSON.stringify(EMPTY_LAYERS_DRAFT)))).toBe(true)
    const { limit: _, ...short } = EMPTY_LAYERS_FORM
    for (const broken of [
      null,
      {},
      { ...EMPTY_LAYERS_DRAFT, opened: 'はい' },
      { ...EMPTY_LAYERS_DRAFT, picks: { a: 1 } },
      { ...EMPTY_LAYERS_DRAFT, form: short },
      { ...EMPTY_LAYERS_DRAFT, form: { ...EMPTY_LAYERS_FORM, data: { source: 1 } } },
      { ...EMPTY_LAYERS_DRAFT, form: { ...EMPTY_LAYERS_FORM, model: 'ほか' } },
    ])
      expect(isLayersDraft(broken)).toBe(false)
  })

  it('残りの時間は分までにする', () => {
    expect([3, 59, 60, 480, 3600, 3900].map(leftText)).toEqual([
      '残り 1 分ほど',
      '残り 1 分ほど',
      '残り約 1 分',
      '残り約 8 分',
      '残り約 1 時間',
      '残り約 1 時間 5 分',
    ])
  })

  it('除いた件があれば, 訳ごとの数を書く', () => {
    expect(countedText(layersResultOf())).toBe('200 件で測りました。')
    const left_out = { failed: 2, unlabeled: 0, learned: 1200 }
    expect(countedText(layersResultOf({ left_out }))).toBe(
      '200 件で測りました。読めなかった 2 件と、モデルが学習に使った 1,200 件は、除きました。',
    )
  })
})
