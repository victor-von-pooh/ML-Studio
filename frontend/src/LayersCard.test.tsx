import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

import { AnswerPage } from './Answer'
import {
  EMPTY_LAYERS_DRAFT,
  EMPTY_LAYERS_FORM,
  LAYER_METRICS,
  pickedTables,
  type LayerGap,
  type LayersItem,
} from './lib/layers'
import { resetScreenNames } from './lib/names'
import type { Question, Theme } from './lib/themes'
import { ThemePage } from './ThemePage'
import {
  CLUES,
  MEASURED,
  NOTES,
  NO_GAP,
  OTHER_MEASURED,
  askedLayersOf,
  gapOf,
  layerTablesOf,
  layersItemOf,
  layersResultOf,
  unfinishedOf,
} from './test/layers'
import { stubStudio, type Answer } from './test/themeFetch'
import {
  FIRST,
  PROBLEM,
  THEME,
  evidenceWith,
  firstOf,
  openConclusionOf,
  openOf,
  openThemeOf,
  sourceOf,
  themeOf,
} from './test/themes'

// 「どうなっているか」の答えの画面で, モデルの層ごとに測り, 選んだ層の表を答えに入れて確定するまで

const LAYERS = `/themes/${THEME}/questions/${FIRST}/layers`
const ANSWER = `/themes/${THEME}/questions/${FIRST}/answer`
const DRAFT = `studio-open-answer:${THEME}:${FIRST}`
const SHAPE = '/api/data/shape'

type Later = Answer | Promise<Answer>

const reply = (...items: LayersItem[]): Answer => [200, { items, clue_metrics: CLUES }]
/** 測り始めたときの応答 */
const begun = (...items: LayersItem[]): Answer => [201, reply(...items)[1]]
/**
 * 表の中身を読んだ応答 (列の名前は, 前後の空白を除いて返る)
 *
 * @param rows - 書いてあるままの行 (空行は, 空の並び)
 * @param top - 列の名前の行の位置
 * @param names - 読み方を渡さないと読み違える表の, 使う列の位置と名前 (そのまま読めれば省く)
 */
const shapeAt = (rows: string[][], top: number, names?: Record<number, string>): Answer => [
  200,
  {
    shape: {
      rows,
      options: {
        header_row: top,
        data_start: top + 1,
        columns: Object.keys(names ?? rows[top]!).map(Number),
        names: Object.values(names ?? rows[top]!).map((name) => name.trim()),
      },
      needed: names !== undefined,
      columns: rows[top]!.map((name, position) => ({
        position,
        header: name.trim(),
        values: rows.slice(top + 1).map((row) => row[position]),
      })),
    },
  },
]
const shapeOf = (...rows: string[][]): Answer => shapeAt(rows, 0)
/** 音声のフォルダの, 直下の表の列 */
const COLUMNS: Later[] = [
  [200, { shape: null }],
  shapeOf(
    ['file_name', '高さ', '高低', '当たり'],
    ['0.wav', '320.2', '高い', '0'],
    ['1.wav', '329.7', '高い', '1'],
    ['2.wav', '150.7', '低い', '1'],
  ),
]

/** 問いの画面を開く (`layers` は, 様子を読むたびに返す応答) */
async function open(
  layers: Later[],
  replies: Record<string, Later[]> = {},
  question: Question = openOf(),
  themes: Theme[] = [openThemeOf({ questions: [question] })],
) {
  const sent = stubStudio({
    [`GET /themes/${THEME}`]: themes.map((theme): Answer => [200, theme]),
    [`GET /problems?theme=${THEME}`]: [[200, { items: [] }]],
    [`GET ${LAYERS}`]: layers,
    [`POST ${SHAPE}`]: [...COLUMNS],
    ...replies,
  })
  const view = render(
    <ThemePage
      id={THEME}
      onOpenProblem={vi.fn()}
      onOpenAnswer={vi.fn()}
      onOpenStage={vi.fn()}
      onMade={vi.fn()}
      onLeave={vi.fn()}
    />,
  )
  await screen.findByRole('heading', { level: 1 })
  const write = screen.queryByRole('button', { name: /^(答えを書く|答えを見直す)$/ })
  if (write !== null) fireEvent.click(write)
  await screen.findByTestId('layers-card')
  await waitFor(() => expect(screen.queryByText(/^前に頼んだ測定があるかを/)).toBeNull())
  return { sent, view }
}

const card = () => within(screen.getByTestId('layers-card'))
const items = () => card().getAllByTestId('layers-item')
const item = (index = 0) => within(items()[index]!)
const press = (name: string | RegExp, root: Pick<typeof screen, 'getByRole'> = screen) =>
  fireEvent.click(root.getByRole('button', { name }))
const type = (label: string, value: string) =>
  fireEvent.change(card().getByLabelText(label), { target: { value } })
const reads = () =>
  vi
    .mocked(fetch)
    .mock.calls.filter(
      ([url, init]) => url === `/api/studio${LAYERS}` && (init?.method ?? 'GET') === 'GET',
    ).length
const asked = (sent: { method: string; path: string; body: unknown }[], path = LAYERS) =>
  sent.filter((one) => one.path === path)
const saved = () => JSON.parse(localStorage.getItem(DRAFT) ?? 'null') as Record<string, unknown>
const layer = (name: string, root = item()) =>
  root.getByRole('radio', { name: new RegExp(`^${name}(?!\\d)`) })

/** モデル, データ, 列を書く */
async function fill(target = '高さ') {
  press('測る内容を決める')
  type('モデルの名前', 'someone/speech')
  type('データの場所', '/data/voices')
  await card().findByText(/見つかった列: 高さ、高低、当たり/)
  type('当てたい答えの列', target)
}

beforeEach(() => localStorage.clear())
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  resetScreenNames()
})

describe('頼む', () => {
  it('モデル, データ, 列を書くだけで測り始め, 頼んだ測定へ focus を移す', async () => {
    const { sent } = await open([reply()], {
      [`POST ${LAYERS}`]: [begun(unfinishedOf({ state: 'waiting' }))],
    })
    expect(card().getByRole('heading')).toHaveTextContent('モデルの層ごとに測る')
    press('測る内容を決める')
    // 何を測るかを, 頼む前に伝える
    expect(card().getByText(/1 つの層の値だけから、簡単な計算で答えを/)).toBeInTheDocument()
    press('やめる')
    await waitFor(() => expect(card().getByRole('button')).toHaveFocus())
    await fill()
    // 列の中身から, 数と見て, 外れた大きさの平均で測る
    expect(card().getByRole('radio', { name: /^数/ })).toBeChecked()
    expect(card().getByLabelText('測り方の項目')).toHaveDisplayValue('外れた大きさの平均（MAE）')
    press('測り始める')
    await card().findByTestId('layers-item')
    expect(item().getByText('someone/speech の層から「高さ」を当てる')).toBeInTheDocument()
    expect(asked(sent)).toEqual([
      {
        method: 'POST',
        path: LAYERS,
        body: {
          model: { name: 'someone/speech', revision: null },
          data: { source: '/data/voices', loader: null, options: null },
          metric: { name: 'mae', better: 'lower' },
          target: '高さ',
          positive: null,
          id_column: null,
          group_column: null,
          untrained: true,
          limit: null,
        },
      },
    ])
    expect(screen.queryByTestId('layers-form')).toBeNull()
    // 測定の題に移ったことを確かめる (移らないと body になり, body の文にも題が含まれる)
    await waitFor(() =>
      expect(
        item().getByText('someone/speech の層から「高さ」を当てる').parentElement,
      ).toHaveFocus(),
    )
    // 新しく測り始めたので, 前の結果を使ったとは言わない
    expect(item().queryByText(/前に測った結果をそのまま使います。/)).toBeNull()
  })

  it('前に測った内容と同じなら, 前の結果をそのまま使ったことを伝える', async () => {
    await open([reply()], { [`POST ${LAYERS}`]: [begun(layersItemOf())] })
    await fill()
    press('測り始める')
    expect(
      await card().findByText(/前と同じ内容だったので、前に測った結果をそのまま使います。/),
    ).toBeInTheDocument()
  })

  it('足りない欄を示し, 送らずに, 初めの足りない欄へ focus を移す', async () => {
    const { sent } = await open([reply()])
    press('測る内容を決める')
    press('測り始める')
    const name = card().getByLabelText('モデルの名前')
    await waitFor(() => expect(name).toHaveFocus())
    expect(name).toHaveAccessibleDescription(/モデルの名前を書いてください。$/)
    expect(card().getByLabelText('データの場所')).toBeInvalid()
    expect(card().getByLabelText('当てたい答えの列')).toBeInvalid()
    expect(asked(sent)).toEqual([])
    // 畳んだ中の欄が違っていたら, 開いて見せる
    type('件数の上限', '3')
    expect(card().getByText('10 以上の整数で書いてください。')).toBeInTheDocument()
    press('測り始める')
    await waitFor(() => expect(card().getByLabelText('件数の上限').closest('details')).toBeTruthy())
    expect(card().getByLabelText('件数の上限').closest('details')).toHaveAttribute('open')
  })

  it('見つけたい種類の要る項目と, 細かい設定も送る', async () => {
    const { sent } = await open([reply()], { [`POST ${LAYERS}`]: [reply()] })
    await fill('高低')
    expect(card().getByRole('radio', { name: /^種類/ })).toBeChecked()
    fireEvent.change(card().getByLabelText('測り方の項目'), { target: { value: 'recall' } })
    type('見つけたい種類', '高い')
    type('モデルの版', 'v2')
    type('まとまりの列', '話者')
    type('番号の列', '番号')
    type('件数の上限', '500')
    fireEvent.click(card().getByRole('checkbox'))
    press('測り始める')
    await waitFor(() => expect(asked(sent)).toHaveLength(1))
    expect(asked(sent)[0]!.body).toMatchObject({
      model: { name: 'someone/speech', revision: 'v2' },
      metric: { name: 'recall', better: 'higher' },
      positive: '高い',
      group_column: '話者',
      id_column: '番号',
      limit: 500,
      untrained: false,
    })
  })

  it('手がかりがあるかを言えない項目を選ぶと, 測る前に伝える', async () => {
    await open([reply()])
    await fill('高低')
    const metric = card().getByLabelText('測り方の項目')
    expect(metric).toHaveAccessibleDescription(
      '層どうしを、この値で比べます。手がかりがあるかも確かめられるのは、当たった割合（accuracy）か、答えの自信の外れ具合（loss）です。',
    )
    const told = () => card().queryByText(/^この項目だけでは、/)
    for (const [name, weak] of [
      ['recall', '見つけたい種類だと多く答える層ほど、良い値になりやすい'],
      ['precision', '見つけたい種類をほとんど見つけられない層でも、良い値になることがある'],
    ] as const) {
      fireEvent.change(metric, { target: { value: name } })
      expect(told()).toHaveTextContent(
        `この項目だけでは、層に手がかりがあるかは分かりません。${weak}項目なので、層を選ぶ根拠としても弱くなります。当たった割合（accuracy）か、答えの自信の外れ具合（loss）でも測って確かめてください。`,
      )
      expect(told()).toHaveAttribute('role', 'status')
    }
    for (const name of ['accuracy', 'loss']) {
      fireEvent.change(metric, { target: { value: name } })
      expect(told()).toBeNull()
    }
    // 数の項目は, どれも手がかりがあるかを言える
    type('当てたい答えの列', '高さ')
    for (const name of ['mae', 'rmse']) {
      fireEvent.change(card().getByLabelText('測り方の項目'), { target: { value: name } })
      expect(told()).toBeNull()
    }
    expect(card().getByLabelText('測り方の項目')).toHaveAccessibleDescription(
      '層どうしを、この値で比べます。',
    )
  })

  it('測定の様子を読めず, どの項目で言えるかが分からない間は, 何も添えない', async () => {
    await open([[502, { detail: '推論の段階が応答しません。' }]])
    await fill('高低')
    const metric = card().getByLabelText('測り方の項目')
    fireEvent.change(metric, { target: { value: 'recall' } })
    expect(metric).toHaveAccessibleDescription('層どうしを、この値で比べます。')
    expect(card().queryByText(/^この項目だけでは、/)).toBeNull()
  })

  it('列の名前と見つけたい種類の, 前後の空白を除かずに送る', async () => {
    const { sent } = await open([reply()], {
      [`POST ${SHAPE}`]: [
        shapeOf(['id', ' 有無', ' 話者'], ['1', ' 有', ' 一郎'], ['2', ' 無', ' 次郎']),
      ],
      [`POST ${LAYERS}`]: [reply()],
    })
    press('測る内容を決める')
    type('モデルの名前', 'someone/speech')
    type('データの場所', '/data/spaced.csv')
    await card().findByText(/見つかった列: id、有無、話者/)
    const near = (name: string) =>
      card().queryByText(
        `「${name}」は、データに書いてある名前と、前か後ろの空白だけが違います。候補から選ぶと、同じ名前になります。`,
      )
    // 候補には, 書いてあるままの名前を出す
    const options = (label: string) =>
      Array.from((card().getByLabelText(label) as HTMLInputElement).list!.options).map(
        (one) => one.value,
      )
    expect(options('当てたい答えの列')).toEqual(['id', ' 有無', ' 話者'])
    for (const [label, name] of [
      ['当てたい答えの列', '有無'],
      ['まとまりの列', '話者'],
      ['番号の列', '話者'],
    ] as const) {
      type(label, name)
      expect(near(name)).toBeInTheDocument()
      // 似た名前があるので, 列が無いとは言わない
      expect(card().queryByText(/見つかった列の中にありません。/)).toBeNull()
      type(label, ` ${name}`)
      expect(near(name)).toBeNull()
    }
    expect(card().queryByText(/見つかった列の中にありません。/)).toBeNull()
    expect(card().getByRole('radio', { name: /^種類/ })).toBeChecked()
    fireEvent.change(card().getByLabelText('測り方の項目'), { target: { value: 'recall' } })
    expect(options('見つけたい種類')).toEqual([' 有', ' 無'])
    type('見つけたい種類', '有')
    expect(near('有')).toBeInTheDocument()
    type('見つけたい種類', ' 有')
    expect(near('有')).toBeNull()
    press('測り始める')
    await waitFor(() => expect(asked(sent)).toHaveLength(1))
    expect(asked(sent)[0]!.body).toMatchObject({
      target: ' 有無',
      positive: ' 有',
      group_column: ' 話者',
      id_column: ' 話者',
    })
  })

  it('フォルダの表では, 読み込むときと同じに, 列の名前の空白だけを除く', async () => {
    const { sent } = await open([reply()], {
      [`POST ${SHAPE}`]: [
        [200, { shape: null }],
        // フォルダの表には読み方を渡せないので, 勧められても送らない
        shapeAt(
          [
            ['file_name', ' 有無'],
            ['0.wav', ' 有'],
            ['1.wav', ' 無'],
          ],
          0,
          {
            0: 'file_name',
            1: '有無',
          },
        ),
      ],
      [`POST ${LAYERS}`]: [reply()],
    })
    press('測る内容を決める')
    type('モデルの名前', 'someone/speech')
    type('データの場所', '/data/spaced/')
    await card().findByText(/見つかった列: 有無/)
    type('当てたい答えの列', '有無')
    expect(card().queryByText(/前か後ろの空白だけが違います。/)).toBeNull()
    fireEvent.change(card().getByLabelText('測り方の項目'), { target: { value: 'recall' } })
    type('見つけたい種類', ' 有')
    press('測り始める')
    await waitFor(() => expect(asked(sent)).toHaveLength(1))
    expect(asked(sent)[0]!.body).toMatchObject({
      target: '有無',
      positive: ' 有',
      data: { options: null },
    })
    expect(asked(sent, SHAPE).map((one) => one.body)).toEqual([
      { path: '/data/spaced/' },
      { path: '/data/spaced/metadata.csv' },
    ])
  })

  /** 表のファイルを選んで, 列の候補を出す */
  async function columnsIn(shape: Answer, found: RegExp) {
    const { sent } = await open([reply()], {
      [`POST ${SHAPE}`]: [shape],
      [`POST ${LAYERS}`]: [reply()],
    })
    press('測る内容を決める')
    type('モデルの名前', 'someone/speech')
    type('データの場所', '/data/table.csv')
    await card().findByText(found)
    const field = card().getByLabelText('当てたい答えの列') as HTMLInputElement
    return { sent, names: Array.from(field.list!.options).map((one) => one.value) }
  }
  const FOUND = /見つかった列: 番号、有無/

  it('名前の無い列があっても, 後ろの列の名前と値を取り違えない', async () => {
    const shape = shapeOf(['番号', '', ' 有無'], ['1', '3.5', ' 有'], ['2', '4.5', ' 無'])
    const { names } = await columnsIn(shape, FOUND)
    expect(names).toEqual(['番号', ' 有無'])
    type('当てたい答えの列', ' 有無')
    expect(card().getByRole('radio', { name: /^種類/ })).toBeChecked()
  })

  it('空行から始まる表でも, 列の名前の行から, 書いてあるままの名前を出す', async () => {
    const shape = shapeAt([[], ['番号', ' 有無'], ['1', ' 有'], ['2', ' 無']], 1)
    const { sent, names } = await columnsIn(shape, FOUND)
    expect(names).toEqual(['番号', ' 有無'])
    type('当てたい答えの列', ' 有無')
    press('測り始める')
    await waitFor(() => expect(asked(sent)).toHaveLength(1))
    // そのまま読めるので, 読み方は送らない
    expect(asked(sent)[0]!.body).toMatchObject({
      target: ' 有無',
      data: { source: '/data/table.csv', options: null },
    })
  })

  it('見出しの上に説明の行がある表では, 候補に出した列を読める読み方も送る', async () => {
    const rows = [
      ['声の記録', '', ''],
      ['番号', '品質', ' 有無'],
      ['1', '3.5', ' 有'],
      ['2', '4.5', ' 無'],
      ['3', '5.5', ' 有'],
    ]
    // 使わない列は候補に出さず, 名前は, その読み方で読んだときのものにする. 値も, その列のものを使う
    const { sent, names } = await columnsIn(shapeAt(rows, 1, { 0: '番号', 2: '有無' }), FOUND)
    expect(names).toEqual(['番号', '有無'])
    type('当てたい答えの列', '有無')
    expect(card().getByRole('radio', { name: /^種類/ })).toBeChecked()
    press('測り始める')
    await waitFor(() => expect(asked(sent)).toHaveLength(1))
    expect(asked(sent)[0]!.body).toMatchObject({
      target: '有無',
      data: {
        source: '/data/table.csv',
        loader: null,
        options: { header_row: 1, data_start: 2, columns: [0, 2], names: ['番号', '有無'] },
      },
    })
  })

  it('列の名前の数がデータの列の数と違う表では, 名前がずれる読み方を送らない', async () => {
    // 行の番号に名前が無い表. 勧める読み方では, 番号の列を「番号」, 品質の列を「有無」と読む
    const rows = [
      ['番号', '有無'],
      ['r1', '1', '有'],
      ['r2', '2', '無'],
    ]
    const columns = [0, 1, 2].map((position) => ({
      position,
      header: rows[0]![position] ?? '',
      values: rows.slice(1).map((row) => row[position]),
    }))
    const options = { header_row: 0, data_start: 1, columns: [0, 1], names: ['番号', '有無'] }
    const { sent } = await columnsIn(
      [200, { shape: { rows, options, needed: true, columns } }],
      FOUND,
    )
    type('当てたい答えの列', '有無')
    press('測り始める')
    await waitFor(() => expect(asked(sent)).toHaveLength(1))
    expect(asked(sent)[0]!.body).toMatchObject({
      target: '有無',
      data: { source: '/data/table.csv', options: null },
    })
  })

  it('列の名前の行が無い表では, 名前を付ける読み方も送る', async () => {
    const rows = [
      ['1', '有'],
      ['2', '無'],
    ]
    const columns = [0, 1].map((position) => ({
      position,
      header: '',
      values: rows.map((row) => row[position]),
    }))
    const options = { header_row: null, data_start: 0, columns: [0, 1], names: ['番号', '有無'] }
    const { sent, names } = await columnsIn(
      [200, { shape: { rows, options, needed: true, columns } }],
      FOUND,
    )
    expect(names).toEqual(['番号', '有無'])
    type('当てたい答えの列', '有無')
    press('測り始める')
    await waitFor(() => expect(asked(sent)).toHaveLength(1))
    expect(asked(sent)[0]!.body).toMatchObject({ target: '有無', data: { options } })
  })

  it('場所を替えた直後は, 前の場所の列も読み方も使わない', async () => {
    const rows = [['声の記録'], ['番号', ' 有無'], ['1', ' 有']]
    const { sent } = await columnsIn(shapeAt(rows, 1, { 0: '番号', 1: '有無' }), FOUND)
    type('当てたい答えの列', '有無')
    fireEvent.click(card().getByRole('radio', { name: /^数/ }))
    type('データの場所', '/data/other.csv')
    expect(card().queryByText(FOUND)).toBeNull()
    press('測り始める')
    await waitFor(() => expect(asked(sent)).toHaveLength(1))
    expect(asked(sent)[0]!.body).toMatchObject({
      data: { source: '/data/other.csv', loader: null, options: null },
    })
  })

  it('前に使ったデータの列は, そのとき決めた読み方の名前で出す', async () => {
    const options = { header_row: 0, data_start: 1, columns: [2, 0], names: ['有無', '番号'] }
    const data = { source: '/data/table.csv', loader: null, options }
    const before = layersItemOf({ asked: askedLayersOf({ data }) })
    const shape = shapeOf(['番号', '品質', ' 有無'], ['1', '3.5', ' 有'], ['2', '4.5', ' 無'])
    const { sent } = await open([reply(before)], {
      [`POST ${SHAPE}`]: [shape],
      [`POST ${LAYERS}`]: [reply(before)],
    })
    await card().findByTestId('layers-item')
    press('ほかの内容でも測る')
    await card().findByText(FOUND)
    const field = card().getByLabelText('当てたい答えの列') as HTMLInputElement
    expect(Array.from(field.list!.options).map((one) => one.value)).toEqual(['番号', '有無'])
    type('モデルの名前', 'someone/speech')
    type('当てたい答えの列', '有無')
    expect(card().getByRole('radio', { name: /^種類/ })).toBeChecked()
    press('測り始める')
    await waitFor(() => expect(asked(sent)).toHaveLength(1))
    expect(asked(sent)[0]!.body).toMatchObject({ target: '有無', data })
  })

  it('題の行がある表でも, 勧める読み方より, 前に決めた読み方の名前を先に使う', async () => {
    const options = { header_row: 1, data_start: 2, columns: [2, 0], names: ['有無', '番号'] }
    const data = { source: '/data/table.csv', loader: null, options }
    const before = layersItemOf({ asked: askedLayersOf({ data }) })
    const rows = [['声の記録'], ['番号', '品質', ' 有無'], ['1', '3.5', ' 有'], ['2', '4.5', ' 無']]
    await open([reply(before)], {
      [`POST ${SHAPE}`]: [shapeAt(rows, 1, { 0: '番号', 1: '品質', 2: '勧める名前' })],
    })
    await card().findByTestId('layers-item')
    press('ほかの内容でも測る')
    await card().findByText(FOUND)
    const field = card().getByLabelText('当てたい答えの列') as HTMLInputElement
    expect(Array.from(field.list!.options).map((one) => one.value)).toEqual(['番号', '有無'])
  })

  it.each([
    [
      '名前を決めていない読み方',
      { separator: ',' },
      [shapeOf(['番号', ' 有無'], ['1', ' 有'])],
      ['番号', ' 有無'],
    ],
    [
      'フォルダの読み方',
      { columns: [1, 2], names: ['甲', '乙'] },
      [...COLUMNS],
      ['高さ', '高低', '当たり'],
    ],
  ])('前に使ったデータでも, %sでは, 書いてある名前で出す', async (_, options, shapes, expected) => {
    const data = { source: '/data/voices', loader: null, options }
    const before = layersItemOf({ asked: askedLayersOf({ data }) })
    await open([reply(before)], { [`POST ${SHAPE}`]: shapes })
    await card().findByTestId('layers-item')
    press('ほかの内容でも測る')
    await card().findByText(/見つかった列/)
    const field = card().getByLabelText('当てたい答えの列') as HTMLInputElement
    expect(Array.from(field.list!.options).map((one) => one.value)).toEqual(expected)
  })

  it('数の列を種類として測るときは, 数として測れることを添える', async () => {
    await open([reply()])
    await fill('当たり')
    const told = () => card().queryByText(/の初めの何行かは、どれも数です。/)
    // 0 と 1 だけの列は種類と見るが, 数だったときに気付けるようにする
    expect(card().getByRole('radio', { name: /^種類/ })).toBeChecked()
    expect(told()).toHaveTextContent(
      '「当たり」の初めの何行かは、どれも数です。大きさを当てたいなら、「数」を選んでください。数が種類の番号なら、このままで測れます。',
    )
    fireEvent.click(card().getByRole('radio', { name: /^数/ }))
    expect(told()).toBeNull()
    type('当てたい答えの列', '高さ')
    expect(told()).toBeNull()
    fireEvent.click(card().getByRole('radio', { name: /^種類/ }))
    expect(told()).toHaveTextContent('「高さ」の初めの')
    type('当てたい答えの列', '高低')
    expect(told()).toBeNull()
  })

  it('ML-Studio で作ったモデルと, 前に使ったデータを選べる', async () => {
    const before = layersItemOf({
      asked: askedLayersOf({ data: { source: '/data/voices', loader: 'x', options: { a: 1 } } }),
    })
    const { sent } = await open([reply(before)], {
      [`POST ${LAYERS}`]: [reply(before)],
      'GET /api/infer/bundles': [
        [
          200,
          [
            { id: 'b1', name: '声の仕分け', ok: true },
            { id: 'b2', name: '壊れたもの', ok: false },
          ],
        ],
      ],
    })
    await card().findByTestId('layers-item')
    press('ほかの内容でも測る')
    expect(card().getByLabelText('測るデータ')).toHaveDisplayValue('voices')
    expect(card().queryByLabelText('データの場所')).toBeNull()
    fireEvent.click(card().getByRole('radio', { name: 'ML-Studio で作ったモデル' }))
    const select = await card().findByLabelText('作ったモデル')
    // 使えない推論パッケージは出さない
    expect(
      within(select)
        .getAllByRole('option')
        .map((one) => one.textContent),
    ).toEqual(['選んでください', '声の仕分け'])
    fireEvent.change(select, { target: { value: 'b1' } })
    type('当てたい答えの列', '高さ')
    fireEvent.click(card().getByRole('radio', { name: /^数/ }))
    press('測り始める')
    await waitFor(() => expect(asked(sent)).toHaveLength(1))
    // 前に使ったデータは, 読み方も一緒に送る
    expect(asked(sent)[0]!.body).toMatchObject({
      model: { bundle: 'b1' },
      data: { source: '/data/voices', loader: 'x', options: { a: 1 } },
    })
  })

  it('前に使ったデータがあっても, ほかの場所を書ける', async () => {
    await open([reply(layersItemOf())])
    await card().findByTestId('layers-item')
    press('ほかの内容でも測る')
    fireEvent.change(card().getByLabelText('測るデータ'), { target: { value: '' } })
    type('データの場所', '/data/other')
    expect(card().getByLabelText('データの場所')).toHaveValue('/data/other')
    expect(card().getByLabelText('測るデータ')).toHaveDisplayValue('ほかの場所を書く')
  })

  it('測り始めるのを待っている間に書いた答えを, 返事の後も失わない', async () => {
    let answer!: (value: Answer) => void
    const { sent } = await open([reply()], {
      [`POST ${LAYERS}`]: [new Promise<Answer>((resolve) => (answer = resolve))],
    })
    await fill()
    press('測り始める')
    expect(card().getByText(/^測る前に、データの中身を確かめています。/)).toHaveAttribute(
      'role',
      'status',
    )
    // 待っている間は, 測る内容を直せず, 2 度頼めない
    expect(card().getByLabelText('モデルの名前')).toBeDisabled()
    press('測る準備をしています。')
    expect(asked(sent)).toHaveLength(1)
    const known = screen.getByRole('textbox', { name: '分かったこと' })
    fireEvent.change(known, { target: { value: '待つ間に書いた文' } })
    await act(async () => answer(begun(unfinishedOf({ state: 'waiting' }))))
    await card().findByTestId('layers-item')
    expect(known).toHaveValue('待つ間に書いた文')
    expect(saved()).toMatchObject({ answer: '待つ間に書いた文', layers: { opened: false } })
  })

  it('断られたら理由を出し, 書いた内容を残す', async () => {
    await open([reply()], {
      [`POST ${LAYERS}`]: [[400, { detail: '評価のデータ /data/voices がありません。' }]],
    })
    await fill()
    press('測り始める')
    expect(await card().findByRole('alert')).toHaveTextContent(
      '測り始められませんでした。評価のデータ /data/voices がありません。',
    )
    expect(card().getByLabelText('モデルの名前')).toHaveValue('someone/speech')
  })

  it('Finder で選んだ場所を入れ, 待っている間はやめられる', async () => {
    let answer!: (value: Answer) => void
    const { sent } = await open([reply()], {
      'GET /api/infer/finder': [[200, { available: true }]],
      'POST /api/infer/finder': [new Promise<Answer>((resolve) => (answer = resolve))],
      'DELETE /api/infer/finder': [[200, { stopped: true }]],
    })
    press('測る内容を決める')
    fireEvent.click(await card().findByRole('button', { name: 'Finder で選ぶ (フォルダ)' }))
    fireEvent.click(card().getAllByRole('button', { name: 'やめる' })[0]!)
    expect(sent.filter((one) => one.path === '/api/infer/finder')).toMatchObject([
      { method: 'POST', body: { kind: 'folder' } },
      { method: 'DELETE' },
    ])
    await act(async () => answer([200, { path: '/picked/voices' }]))
    expect(card().getByLabelText('データの場所')).toHaveValue('/picked/voices')
  })

  it('Finder のダイアログを開いたまま欄を閉じたら, ダイアログも閉じ, 選んだ場所を使わない', async () => {
    let answer!: (value: Answer) => void
    const { sent } = await open([reply()], {
      'GET /api/infer/finder': [[200, { available: true }]],
      'POST /api/infer/finder': [new Promise<Answer>((resolve) => (answer = resolve))],
      'DELETE /api/infer/finder': [[200, { stopped: true }]],
    })
    press('測る内容を決める')
    fireEvent.click(await card().findByRole('button', { name: 'Finder で選ぶ (ファイル)' }))
    // 後ろの「やめる」は, 頼む欄を閉じる
    fireEvent.click(card().getAllByRole('button', { name: 'やめる' }).at(-1)!)
    expect(screen.queryByTestId('layers-form')).toBeNull()
    expect(sent.filter((one) => one.path === '/api/infer/finder')).toMatchObject([
      { method: 'POST', body: { kind: 'file' } },
      { method: 'DELETE' },
    ])
    await act(async () => answer([200, { path: '/picked/voices.csv' }]))
    press('測る内容を決める')
    expect(card().getByLabelText('データの場所')).toHaveValue('')
  })

  it('書いた列が見つからなければ, 送る前に知らせる', async () => {
    await open([reply()])
    await fill('高ささ')
    expect(card().getByText(/^「高ささ」は、見つかった列の中にありません。/)).toBeInTheDocument()
    type('当てたい答えの列', '高さ')
    expect(card().queryByText(/見つかった列の中にありません。/)).toBeNull()
  })
})

describe('待つ', () => {
  it.each([
    ['waiting', '前に頼んだ測定が終わるのを待っています。', null],
    ['gathering', '2 段のうち 1 段目です。モデルとデータを読み込んでいます。', null],
    ['gathering', '2 段のうち 1 段目です。データをモデルに通して', '38%、この段は残り約 8 分'],
    ['reading', '2 段のうち 2 段目です。', '38%、この段は残り約 8 分'],
    ['stopping', '止めています。', null],
  ] as const)('%s の間は, 様子と進みを出す (%s)', async (state, text, progress) => {
    const share = progress === null ? null : 0.385
    await open([reply(unfinishedOf({ state, share, left: progress === null ? null : 480 }))])
    const status = await item().findByRole('status')
    expect(status).toHaveTextContent(text)
    const bar = item().queryByRole('progressbar')
    if (progress === null) expect(bar).toBeNull()
    else {
      expect(bar).toHaveAttribute('aria-valuenow', '38')
      expect(bar).toHaveAttribute('aria-valuetext', progress)
      // 進むたびに読み上げないように, 割合は様子の枠に入れない
      expect(status).not.toHaveTextContent('%')
    }
    // 止めている間は, 測り続けるとは言わない
    const kept = item().queryByText('この画面を閉じても、測り続けます。')
    if (state === 'stopping') expect(kept).toBeNull()
    else expect(kept).toBeInTheDocument()
    const stop = item().queryByRole('button', { name: '測るのを止める' })
    if (state === 'stopping') expect(stop).toBeNull()
    else expect(stop).toHaveAccessibleDescription(/の層から「高さ」を当てる$/)
  })

  it.each([
    ['stopped', '途中で止めました。もう一度測ると、初めから測ります。', null],
    ['failed', '測れませんでした。', '「高さ」の列がありません。'],
    ['lost', '結果を出せません。', '層ごとに測った結果が残っていません。もう一度測ってください。'],
    ['unread', '今は、様子を読めません。', '推論の段階が応答しないので、読めません。'],
    ['done', '測り終えました。', 'どの層でも MAE を求められなかったので、根拠にできません。'],
  ] as const)('%s では, 理由とできる操作を出す', async (state, text, reason) => {
    await open([reply(unfinishedOf({ state, reason }))])
    const status = await item().findByRole('status')
    expect(status).toHaveTextContent(`${text}${reason ?? ''}`)
    const names = item()
      .getAllByRole('button')
      .map((one) => one.textContent)
    expect(names).toEqual(
      state === 'unread'
        ? ['もう一度読む']
        : ['もう一度測る', '設定を直して測る', 'この測定を消す'],
    )
  })

  it('終わるまで様子を読み直し, 終わったら止める', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    await open([
      reply(unfinishedOf({ state: 'waiting' })),
      reply(unfinishedOf({ state: 'reading', share: 0.5 })),
      [502, { detail: '読めません。' }],
      reply(layersItemOf()),
    ])
    await item().findByText('前に頼んだ測定が終わるのを待っています。')
    expect(reads()).toBe(1)
    await act(() => vi.advanceTimersByTimeAsync(3000))
    expect(item().getByRole('progressbar')).toBeInTheDocument()
    // 1 度読めなくても, 前の様子を出したまま, 続けて読む
    await act(() => vi.advanceTimersByTimeAsync(3000))
    expect(card().getByRole('alert')).toHaveTextContent('読めません。')
    expect(item().getByRole('progressbar')).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(3000))
    expect(item().getByTestId('layers-headline')).toBeInTheDocument()
    expect(card().queryByRole('alert')).toBeNull()
    expect(reads()).toBe(4)
    await act(() => vi.advanceTimersByTimeAsync(12000))
    expect(reads()).toBe(4)
  })

  it('今は読めない測定も, 読めるまで読み直す', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    await open([reply(unfinishedOf({ state: 'unread' })), reply(layersItemOf())])
    await item().findByText('今は、様子を読めません。')
    await act(() => vi.advanceTimersByTimeAsync(3000))
    expect(item().getByTestId('layers-headline')).toBeInTheDocument()
  })

  it('画面を離れたら読み直しを止め, 戻ると, 答えの欄を開いて続きを出す', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const going = unfinishedOf({ state: 'reading', share: 0.5 })
    await open([reply()], { [`POST ${LAYERS}`]: [begun(going)] })
    await fill()
    press('測り始める')
    await card().findByTestId('layers-item')
    cleanup()
    const before = reads()
    await act(() => vi.advanceTimersByTimeAsync(9000))
    expect(reads()).toBe(before)
    // 頼んだことが書きかけに残っているので, ボタンを押さなくても開く
    stubStudio({
      [`GET /themes/${THEME}`]: [[200, openThemeOf()]],
      [`GET /problems?theme=${THEME}`]: [[200, { items: [] }]],
      [`GET ${LAYERS}`]: [reply(going)],
    })
    const nothing = vi.fn()
    render(
      <ThemePage
        id={THEME}
        onOpenProblem={nothing}
        onOpenAnswer={nothing}
        onOpenStage={nothing}
        onMade={nothing}
        onLeave={nothing}
      />,
    )
    expect(await screen.findByRole('progressbar')).toBeInTheDocument()
  })

  it('様子を読めなければ理由を出し, もう一度読める', async () => {
    await open([[502, { detail: '推論の段階が応答しません。' }], reply(layersItemOf())])
    expect(await card().findByRole('alert')).toHaveTextContent('推論の段階が応答しません。')
    press('もう一度読む', card())
    expect(screen.getByTestId('layers-card')).toHaveFocus()
    expect(await card().findByTestId('layers-headline')).toBeInTheDocument()
    expect(card().queryByRole('alert')).toBeNull()
  })

  it('止めると, 操作より前に読み始めた古い様子で上書きしない', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let late!: (value: Answer) => void
    const going = unfinishedOf({ state: 'reading', share: 0.5 })
    const { sent } = await open(
      [reply(going), new Promise<Answer>((resolve) => (late = resolve)), reply(going)],
      { [`POST ${LAYERS}/${MEASURED}/stop`]: [reply(unfinishedOf({ state: 'stopped' }))] },
    )
    await item().findByRole('progressbar')
    await act(() => vi.advanceTimersByTimeAsync(3000))
    press('測るのを止める')
    await item().findByText(/^途中で止めました。/)
    // 押したボタンは消えるので, 測定の題へ focus を移す
    expect(item().getByText('someone/speech の層から「高さ」を当てる').parentElement).toHaveFocus()
    await act(async () => late(reply(going)))
    expect(item().queryByRole('progressbar')).toBeNull()
    expect(asked(sent, `${LAYERS}/${MEASURED}/stop`)).toHaveLength(1)
  })

  it('いくつかの測定を, 新しいものから並べ, 新しく測り終えた結果だけを開いておく', async () => {
    const third = unfinishedOf({
      id: 'c'.repeat(32),
      state: 'waiting',
      asked: askedLayersOf({ target: '長さ', group_column: '話者', limit: 500 }),
    })
    await open([reply(layersItemOf(), layersItemOf({ id: OTHER_MEASURED }), third)])
    await card().findAllByTestId('layers-item')
    expect(items().map((one) => one.dataset.state)).toEqual(['waiting', 'done', 'done'])
    expect(item(0).getByText('まとまりの列: 話者')).toBeInTheDocument()
    expect(item(0).getByText('件数の上限: 500')).toBeInTheDocument()
    const result = (index: number) => items()[index]!.querySelector('details')!
    expect(result(1)).toHaveAttribute('open')
    expect(result(2)).not.toHaveAttribute('open')
    // 畳んでいても, 何が分かったかは読める
    expect(result(2).querySelector('summary')).toHaveTextContent(
      '結果: 「高さ」を一番よく当てられたのは、層 8 です。',
    )
  })
})

describe('結果の開け閉め', () => {
  const [first, second] = [layersItemOf(), layersItemOf({ id: OTHER_MEASURED })]
  const result = (index: number) => items()[index]!.querySelector('details')!
  /** ブラウザーは, 使う人が押したときにも, 画面が開け閉めしたときにも toggle を送る */
  const toggled = (details: HTMLDetailsElement, open = details.open) => {
    details.open = open
    fireEvent(details, new Event('toggle'))
  }

  it('新しい測定が終わったら, 前の結果は閉じる', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const going = unfinishedOf({ id: OTHER_MEASURED, state: 'reading', share: 0.5 })
    await open([reply(first, going), reply(first, second)])
    await card().findAllByTestId('layers-item')
    expect(result(1).open).toBe(true)
    toggled(result(1))
    await act(() => vi.advanceTimersByTimeAsync(3000))
    expect(result(0).open).toBe(true)
    expect(result(1).open).toBe(false)
  })

  it('使う人が開け閉めした結果は, そのままにする', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const third = { ...second, id: 'c'.repeat(32) }
    const going = unfinishedOf({ id: third.id, state: 'reading', share: 0.5 })
    await open([reply(first, second, going), reply(first, second, third)])
    await card().findAllByTestId('layers-item')
    // 前の結果を開き, 新しい結果を閉じる
    toggled(result(2), true)
    toggled(result(1), false)
    toggled(result(1), true)
    // 中にある数の表の開け閉めは, 結果の開け閉めと見ない
    const inner = result(2).querySelector('details')!
    inner.open = false
    fireEvent(inner, new Event('toggle', { bubbles: true }))
    await act(() => vi.advanceTimersByTimeAsync(3000))
    expect([0, 1, 2].map((index) => result(index).open)).toEqual([true, true, true])
  })

  it('答えに入れた結果は, 新しい測定が終わっても開いておく', async () => {
    localStorage.setItem(DRAFT, JSON.stringify({ tables: layerTablesOf() }))
    await open([reply(first, second)])
    await card().findAllByTestId('layers-item')
    expect([0, 1].map((index) => result(index).open)).toEqual([true, true])
  })
})

describe('読む', () => {
  it('一番良い層, 差を言い切れない層, 比べる相手を, 図と文と表で伝える', async () => {
    await open([reply(layersItemOf())])
    expect(await item().findByTestId('layers-headline')).toHaveTextContent(
      '「高さ」を一番よく当てられたのは、層 8 です。ただし、層 12 とは、差があると言い切れません。',
    )
    // 色が見えなくても, 札の文と, 読み上げる値で分かる
    const names = item()
      .getAllByRole('radio')
      .map((one) => one.closest('label')!.textContent)
    expect(names[0]).toMatch(/^層 0、40\.0、幅は 36\.0 から 44\.0/)
    expect(names[1]).toMatch(/^層 8一番良い/)
    expect(names[1]).toContain('重みが乱数の同じ層は 30.0、幅は 26.0 から 34.0')
    expect(names[2]).toMatch(/^層 12差を言い切れない/)
    expect(item().getByText('左にあるほど、答えをよく当てられた層です。')).toBeInTheDocument()
    expect(
      item().getByText(/中身を見ない答え（いつも同じ答えを返したとき）の値。52\.0/),
    ).toBeVisible()
    // 図は読み上げず, 同じ数を欄の名前と表で出す
    for (const svg of Array.from(items()[0]!.querySelectorAll('svg')))
      expect(svg.closest('[aria-hidden]')).not.toBeNull()
    const [layers, baseline] = item().getAllByTestId('numbers-table')
    expect(layers).toHaveTextContent('層 1213.011.0〜15.0200')
    expect(baseline).toHaveTextContent('層 8（重みが乱数）30.026.0〜34.0200')
    for (const note of NOTES) expect(item().getByText(note, { selector: 'li' })).toBeVisible()
    expect(item().getByText('200 件で測りました。')).toBeInTheDocument()
  })

  it('図の印は, 値の大きいほうを右に置き, 学習していないモデルを別の形にする', async () => {
    await open([reply(layersItemOf())])
    await item().findByTestId('layers-headline')
    const plot = (name: string) => layer(name).closest('label')!.querySelector('svg')!
    const at = (name: string, shape: string) =>
      Number.parseFloat(plot(name).querySelector(shape)!.closest('svg')!.getAttribute('x')!)
    const [best, worst] = [at('層 8', 'circle'), at('層 0', 'circle')]
    expect(best).toBeLessThan(at('層 12', 'circle'))
    expect(at('層 12', 'circle')).toBeLessThan(at('層 8', 'path'))
    expect(at('層 8', 'path')).toBeLessThan(worst)
    // 中身を見ない答えの線は, どの行でも同じ所の破線
    const blind = (name: string) =>
      plot(name).querySelector('line[stroke-dasharray="5 4"]')!.getAttribute('x1')!
    expect(blind('層 0')).toBe(blind('層 8'))
    expect(Number.parseFloat(blind('層 8'))).toBeGreaterThan(worst)
  })

  /** 項目と, 層 8 の比べた差を変えた測定 */
  const comparedOf = (
    metric: string,
    gaps: { from_blind?: LayerGap | null; from_untrained?: LayerGap | null } = {},
    positive: string | null = null,
  ) => {
    const better = Object.values(LAYER_METRICS)
      .flat()
      .find((one) => one.name === metric)?.better
    const layers = layersResultOf().layers.map((one) =>
      one.title === '層 8' ? { ...one, ...gaps } : one,
    )
    return layersItemOf({
      asked: askedLayersOf({ metric: { name: metric, better: better ?? 'higher' }, positive }),
      result: layersResultOf({ layers }),
    })
  }
  const pickedTexts = () =>
    within(item().getByTestId('layers-picked'))
      .getAllByRole('listitem')
      .map((one) => one.textContent)

  const BLIND = {
    better:
      '中身を見ない答えより、はっきり良い値です。この層には、「高さ」の手がかりが残っています。',
    unsure:
      '中身を見ない答えと、差があると言い切れません。この層に「高さ」の手がかりが残っているとは言えません。',
    worse: '中身を見ない答えより、はっきり悪い値です。この層から「高さ」は当てられていません。',
    none: '中身を見ない答えとは、比べられませんでした。',
  }
  const LEARNED = {
    better:
      '何も学習していないモデルの同じ層より、はっきり良い値です。その分は、モデルが学習で身に付けたものです。',
    unsure:
      '何も学習していないモデルの同じ層と、差があると言い切れません。モデルが学習で身に付けたものとは言えません。',
    worse:
      '何も学習していないモデルの同じ層より、はっきり悪い値です。モデルが学習で身に付けたものとは言えません。',
    none: '何も学習していないモデルの同じ層とは、比べられませんでした。',
  }
  const SIDES = ['better', 'unsure', 'worse', 'none'] as const
  const gap = (side: (typeof SIDES)[number]) => (side === 'none' ? NO_GAP : gapOf(side))

  it.each(CLUES.flatMap((metric) => SIDES.map((side) => [metric, side] as const)))(
    '%s では, 比べた向き (%s) で, 手がかりと, 学習で身に付けたかを言い分ける',
    async (metric, side) => {
      const gaps = { from_blind: gap(side), from_untrained: gap(side) }
      await open([reply(comparedOf(metric, gaps))])
      const picked = await item().findByTestId('layers-picked')
      expect(picked).toHaveAttribute('role', 'status')
      expect(pickedTexts()).toEqual([BLIND[side], LEARNED[side]])
      // 層 8 のほかは, 中身を見ない答えより良い
      expect(item().getByTestId('layers-headline')).toHaveTextContent(
        /^「高さ」を一番よく当てられたのは、層 8 です。/,
      )
    },
  )

  it('比べる相手ごとに, 別の向きで言う', async () => {
    const gaps = { from_blind: gap('better'), from_untrained: gap('unsure') }
    await open([reply(comparedOf('mae', gaps))])
    await item().findByTestId('layers-picked')
    expect(pickedTexts()).toEqual([BLIND.better, LEARNED.unsure])
  })

  it.each(
    (
      [
        ['recall', '見つけたい種類だと多く答える層ほど、良い値になりやすい'],
        ['precision', '見つけたい種類をほとんど見つけられない層でも、良い値になることがある'],
      ] as const
    ).flatMap(([metric, weak]) => SIDES.map((side) => [metric, side, weak] as const)),
  )(
    '%s では, 比べた向き (%s) に関わらず, 手がかりがあるかを言わない',
    async (metric, side, weak) => {
      // どの層も同じ向きにして, 見出しも, 選んだ層の文も, 向きから言わないことを確かめる
      const gaps = { from_blind: gap(side), from_untrained: gap(side) }
      const measured = comparedOf(metric, {}, '高い')
      const layers = layersResultOf().layers.map((one) => ({ ...one, ...gaps }))
      await open([reply({ ...measured, result: layersResultOf({ layers }) })])
      expect(await item().findByTestId('layers-headline')).toHaveTextContent(
        'この項目の値が一番良いのは、層 8 です。ただし、層 12 とは、差があると言い切れません。この項目だけでは、層に「高さ」の手がかりがあるかは分かりません。',
      )
      expect(pickedTexts()).toEqual([
        'この項目だけでは、この層に「高さ」の手がかりがあるかも、モデルが学習で身に付けたものかも分かりません。当たった割合（accuracy）か、答えの自信の外れ具合（loss）でも測って確かめてください。',
        `${weak}項目なので、この値だけで層を選ぶのは確かではありません。`,
      ])
      expect(items()[0]).not.toHaveTextContent(/手がかりが残って|身に付けたものです|当てられ/)
      expect(item().getByText('右にあるほど、この項目の値が良い層です。')).toBeInTheDocument()
      expect(
        item().getByText(/52\.0 です。この項目では、良し悪しを決める基準になりません。$/),
      ).toBeInTheDocument()
      // 比べる相手の値そのものは出す
      expect(item().getByText(/同じ形のモデルの同じ層。$/)).toBeInTheDocument()
    },
  )

  it('畳んだ結果の見出しでも, recall では当てられたと言わない', async () => {
    await open([reply(comparedOf('recall', {}, '高い'), layersItemOf({ id: OTHER_MEASURED }))])
    await card().findAllByTestId('layers-item')
    const summary = (index: number) => items()[index]!.querySelector('summary')!
    expect(items()[1]!.querySelector('details')).not.toHaveAttribute('open')
    expect(summary(1)).toHaveTextContent('結果: この項目の値が一番良いのは、層 8 です。')
  })

  it('様子を読み直せない間も, 前に読めた結果について言えることを変えない', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const going = unfinishedOf({ id: OTHER_MEASURED, state: 'reading', share: 0.5 })
    await open([reply(layersItemOf(), going), [502, { detail: '読めません。' }]])
    await card().findAllByTestId('layers-item')
    const before = item(1).getByTestId('layers-picked').textContent
    expect(before).toContain('手がかりが残っています')
    await act(() => vi.advanceTimersByTimeAsync(3000))
    expect(card().getByRole('alert')).toHaveTextContent('読めません。')
    expect(item(1).getByTestId('layers-picked').textContent).toBe(before)
  })

  it('画面が知らない項目でも, 手がかりがあるかを言わない', async () => {
    await open([reply(comparedOf('f1'))])
    await item().findByTestId('layers-picked')
    expect(item().getByText('測り方の項目: f1')).toBeInTheDocument()
    expect(pickedTexts()).toEqual([
      'この項目だけでは、この層に「高さ」の手がかりがあるかも、モデルが学習で身に付けたものかも分かりません。',
    ])
  })

  it('日本語で終わる層の名前の後には, 空白を入れない', async () => {
    const named = JSON.parse(
      JSON.stringify(layersItemOf()).replaceAll('層 8', '「wide」の出力'),
    ) as LayersItem
    await open([reply(named)])
    expect(await item().findByTestId('layers-headline')).toHaveTextContent(
      '「高さ」を一番よく当てられたのは、「wide」の出力です。',
    )
    press('この層を答えに入れる')
    expect(item().getByText(/^「wide」の出力を選んだ表が、答えに入っています。/)).toHaveFocus()
  })

  it('値を求められなかった層があれば, 件数と一緒に伝える', async () => {
    const extra = ['層 13', '層 14'].map((title) => ({
      ...layersResultOf().layers[0]!,
      title,
      metrics: [{ value: null, low: null, high: null }],
    }))
    const layers = [...layersResultOf().layers, ...extra]
    await open([reply(layersItemOf({ result: layersResultOf({ layers }) }))])
    await item().findByTestId('layers-headline')
    expect(
      item().getByText(
        '値を求められなかった層が 2 個あります（層 13、層 14）。図と、選べる層には入れていません。',
      ),
    ).toBeInTheDocument()
    expect(item().getAllByRole('radio')).toHaveLength(3)
    cleanup()
    await open([reply(layersItemOf())])
    await item().findByTestId('layers-headline')
    expect(item().queryByText(/値を求められなかった層が/)).toBeNull()
  })

  it('測った後にモデルが作り直されたことも, 注意に出す', async () => {
    const added = '測った後に、このモデルは作り直されました。'
    await open([reply(layersItemOf({ tables: layerTablesOf({ notes: [...NOTES, added] }) }))])
    await item().findByTestId('layers-headline')
    for (const note of [...NOTES, added])
      expect(item().getByText(note, { selector: 'li' })).toBeVisible()
  })

  it('どの層も中身を見ない答えより良くなければ, 当てられるとは言わない', async () => {
    const layers = layersResultOf().layers.map((one) => ({
      ...one,
      from_blind: gapOf(one.title === '層 0' ? 'worse' : 'unsure'),
    }))
    await open([reply(layersItemOf({ result: layersResultOf({ layers }) }))])
    expect(await item().findByTestId('layers-headline')).toHaveTextContent(
      'どの層からも、「高さ」を当てられるとは言えません。一番良い層（層 8）でも、中身を見ない答えより良いとは言い切れません。',
    )
    expect(item().getByTestId('layers-picked')).toHaveTextContent('残っているとは言えません')
  })

  it('中身を見ない答えと比べられない層があれば, どの層からも当てられないとは言わない', async () => {
    const layers = layersResultOf().layers.map((one) => ({
      ...one,
      from_blind: one.title === '層 0' ? NO_GAP : gapOf('unsure'),
    }))
    await open([reply(layersItemOf({ result: layersResultOf({ layers }) }))])
    expect(await item().findByTestId('layers-headline')).toHaveTextContent(
      '「高さ」を一番よく当てられたのは、層 8 です。',
    )
  })

  it('学習していないモデルと比べていなければ, その印を出さず, 分からないことを書く', async () => {
    const layers = layersResultOf().layers.map((one) => ({ ...one, from_untrained: null }))
    const result = layersResultOf({ untrained: null, layers })
    await open([reply(layersItemOf({ result, asked: askedLayersOf({ untrained: false }) }))])
    expect(await item().findByTestId('layers-picked')).toHaveTextContent(
      '何も学習していないモデルとは比べていないので、学習で身に付けたものかは分かりません。',
    )
    expect(item().queryByText(/同じ形のモデルの同じ層。$/)).toBeNull()
  })
})

describe('選んで答えに入れる', () => {
  const settled = (evidence: ReturnType<typeof evidenceWith>[]) =>
    openThemeOf({
      revision: 'r2',
      questions: [openOf({ conclusions: [openConclusionOf({ evidence })] })],
    })

  it('選んだ層の表を, 根拠として 2 つとも順番どおりに送る', async () => {
    const { sent } = await open([reply(layersItemOf())], {
      [`POST ${ANSWER}`]: [[201, { theme: settled([]), question: FIRST, next_question: null }]],
    })
    await item().findByTestId('layers-headline')
    // 初めは一番良い層
    expect(layer('層 8')).toBeChecked()
    fireEvent.click(layer('層 12'))
    expect(item().getByTestId('layers-picked')).toHaveTextContent(
      '選んでいる層: 層 12一番良い層（層 8）と、差があると言い切れません。',
    )
    // 入れる前に, 結果の中の数の表でも選んだ層を確かめられる
    expect(item().getByText('選んだ層: 層 12')).toBeInTheDocument()
    press('この層を答えに入れる')
    expect(screen.getByTestId('measured-tables')).toHaveTextContent('選んだ層: 層 12')
    // 押したボタンは消えるので, 入ったことの文へ focus を移す. 読み上げる枠の中に置く
    const told = item().getByText(/^層 12 を選んだ表が、答えに入っています。/)
    expect(told).toHaveFocus()
    expect(told.closest('[role="status"]')).toBe(item().getByTestId('layers-picked'))
    // 入れた後に選び直すと, 答えの表も替わる
    layer('層 0').focus()
    fireEvent.click(layer('層 0'))
    expect(screen.getByTestId('measured-tables')).toHaveTextContent('選んだ層: 層 0')
    expect(layer('層 0')).toHaveFocus()
    fireEvent.change(screen.getByRole('textbox', { name: '分かったこと' }), {
      target: { value: '層 0 に残っていた。' },
    })
    press('確定する')
    await waitFor(() => expect(asked(sent, ANSWER)).toHaveLength(1))
    const [layers, baseline] = layerTablesOf()
    expect(asked(sent, ANSWER)[0]!.body).toMatchObject({
      conclusion: {
        evidence: [
          evidenceWith({
            ...layers!,
            source: { ...layers!.source, layer: { name: '層 0', node: null, layer: 0 } },
          }),
          evidenceWith(baseline!),
        ],
      },
    })
    // 書きかけは送らず, 確定したら消す
    expect(JSON.stringify(asked(sent, ANSWER)[0]!.body)).not.toContain('picks')
    await waitFor(() => expect(localStorage.getItem(DRAFT)).toBeNull())
  })

  it('選んだ層と, 答えに入れた表と, 頼む欄の値は, 戻っても残る', async () => {
    const both = reply(layersItemOf(), layersItemOf({ id: OTHER_MEASURED }))
    await open([both])
    await card().findAllByTestId('layers-item')
    fireEvent.click(layer('層 12', item(1)))
    fireEvent.click(layer('層 0', item(0)))
    press('この層を答えに入れる', item(0))
    press('ほかの内容でも測る')
    type('当てたい答えの列', '高低')
    cleanup()
    await open([both])
    await card().findAllByTestId('layers-item')
    expect(layer('層 12', item(1))).toBeChecked()
    expect(layer('層 0', item(0))).toBeChecked()
    expect(card().getByLabelText('当てたい答えの列')).toHaveValue('高低')
    expect(screen.getByTestId('measured-tables')).toHaveTextContent('選んだ層: 層 0')
  })

  it('別の測定を入れると, 前に入れた測定の表と入れ替える', async () => {
    await open([reply(layersItemOf(), layersItemOf({ id: OTHER_MEASURED }))])
    await card().findAllByTestId('layers-item')
    press('この層を答えに入れる', item(1))
    expect(item(0).getByText(/別の測定の表と入れ替わります。/)).toBeInTheDocument()
    press('この層を答えに入れる', item(0))
    expect(screen.getAllByTestId('measured-tables')).toHaveLength(1)
    const tables = saved().tables as { source: { id: string } }[]
    expect(tables.map((table) => table.source.id)).toEqual([OTHER_MEASURED, OTHER_MEASURED])
  })

  it('測り直されていて断られたら, 読み直して, 今の結果の表に付け直せる', async () => {
    const renewed = layersItemOf({ tables: layerTablesOf({ notes: ['作り直されました。'] }) })
    const { sent } = await open([reply(layersItemOf()), reply(renewed)], {
      [`POST ${ANSWER}`]: [
        [409, { detail: '層ごとに測った数の表が、今残っている結果と違います。' }],
        [201, { theme: settled([]), question: FIRST, next_question: null }],
      ],
    })
    await item().findByTestId('layers-headline')
    fireEvent.click(layer('層 12'))
    press('この層を答えに入れる')
    expect(card().queryByRole('alert')).toBeNull()
    fireEvent.change(screen.getByRole('textbox', { name: '分かったこと' }), {
      target: { value: '残っていた。' },
    })
    press('確定する')
    expect(await screen.findByText('確定できませんでした。')).toBeInTheDocument()
    press('層ごとに測った結果を見直す')
    expect(screen.getByTestId('layers-card')).toHaveFocus()
    expect(await card().findByRole('alert')).toHaveTextContent(
      '答えに入れた表が、今の結果と違います。',
    )
    press('今の結果の表に付け直す')
    expect(card().queryByRole('alert')).toBeNull()
    // 選んだ層は変えない
    press('確定する')
    await waitFor(() => expect(asked(sent, ANSWER)).toHaveLength(2))
    expect(asked(sent, ANSWER)[1]!.body).toMatchObject({
      conclusion: {
        evidence: [
          { numbers: { source: { layer: { name: '層 12' }, notes: ['作り直されました。'] } } },
          {},
        ],
      },
    })
  })

  it('表のせいでない理由で確定できなかったときは, 測った所へ戻るように言わない', async () => {
    await open([reply(layersItemOf())], {
      [`POST ${ANSWER}`]: [[500, { detail: '保存できませんでした。' }]],
    })
    await item().findByTestId('layers-headline')
    press('この層を答えに入れる')
    fireEvent.change(screen.getByRole('textbox', { name: '分かったこと' }), {
      target: { value: '残っていた。' },
    })
    press('確定する')
    expect(await screen.findByText('保存できませんでした。')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '層ごとに測った結果を見直す' })).toBeNull()
  })

  it('測定が消えていたら, 表を答えから外せる', async () => {
    localStorage.setItem(DRAFT, JSON.stringify({ tables: layerTablesOf() }))
    await open([reply()])
    expect(await card().findByRole('alert')).toHaveTextContent(
      '答えに入れた表の元の測定が、この問いにありません。',
    )
    press('表を答えから外す')
    expect(card().queryByRole('alert')).toBeNull()
    expect(screen.queryByTestId('measured-tables')).toBeNull()
  })

  it('図の欄と書く欄で Enter を押しても, 途中の答えを確定しない', async () => {
    const { sent } = await open([reply(layersItemOf())])
    await item().findByTestId('layers-headline')
    press('ほかの内容でも測る')
    for (const field of [layer('層 8'), card().getByLabelText('モデルの名前')])
      expect(fireEvent.keyDown(field, { key: 'Enter' })).toBe(false)
    // ボタンの Enter は止めない
    const button = card().getByRole('button', { name: '測り始める' })
    expect(fireEvent.keyDown(button, { key: 'Enter' })).toBe(true)
    expect(asked(sent, ANSWER)).toEqual([])
  })
})

describe('消す, もう一度測る', () => {
  /** 消す前の確かめに書いた, 答えに入れた表がどうなるかの文 (初めの文は, 何が消えるか) */
  const removal = () =>
    Array.from(screen.getByRole('dialog').querySelectorAll('p'))
      .slice(1)
      .map((one) => one.textContent)
  const KEPT =
    '確定した答えに入っている表は、消えずに残ります。ただし、同じ内容で測り直すまで、層を選び直せません。'
  const REREAD = '答えに書いた文は替わらないので、消した後に読み直してください。'

  /** 選んだ層の順に答えを確定した問い */
  const settledWith = (...names: string[]) =>
    openOf({
      conclusions: names.map((name) =>
        openConclusionOf({ evidence: pickedTables(layersItemOf(), name).map(evidenceWith) }),
      ),
    })

  it('層を選び直して確定した後に消すと, 前の層に戻せなくなることを伝える', async () => {
    await open(
      [reply(layersItemOf())],
      { [`DELETE ${LAYERS}/${MEASURED}`]: [reply()] },
      settledWith('層 8', '層 12'),
    )
    await item().findByTestId('layers-headline')
    expect(layer('層 12')).toBeChecked()
    press('この測定を消す')
    expect(removal()).toEqual([
      KEPT,
      '前に確定した別の答えで選んだ層（層 8）にも、測り直すまで戻せません。',
    ])
  })

  it('確定した後に層を選び直して消すと, 書きかけの表を, 確定した表に戻す', async () => {
    await open(
      [reply(layersItemOf())],
      { [`DELETE ${LAYERS}/${MEASURED}`]: [reply()] },
      settledWith('層 8'),
    )
    await item().findByTestId('layers-headline')
    fireEvent.click(layer('層 0'))
    expect(screen.getByTestId('measured-tables')).toHaveTextContent('選んだ層: 層 0')
    press('この測定を消す')
    expect(removal()).toEqual([
      `書きかけの答えに入れた表が、前に確定した答えの表（層 8）に戻ります。${REREAD}`,
      KEPT,
    ])
    press('消す', within(screen.getByRole('dialog')))
    await waitFor(() => expect(screen.queryByTestId('layers-item')).toBeNull())
    expect(screen.getByTestId('measured-tables')).toHaveTextContent('選んだ層: 層 8')
    expect(card().queryByRole('alert')).toBeNull()
  })

  it('答えに入れていない測定を消すときは, 答えの表のことを書かない', async () => {
    await open([reply(layersItemOf())])
    await item().findByTestId('layers-headline')
    press('この測定を消す')
    expect(removal()).toEqual([])
  })

  it('測り終えた結果は確かめてから消し, 書きかけの答えに入れた表も外す', async () => {
    const { sent } = await open([reply(layersItemOf())], {
      [`DELETE ${LAYERS}/${MEASURED}`]: [reply()],
    })
    await item().findByTestId('layers-headline')
    press('この層を答えに入れる')
    // ブラウザーでは押したボタンに focus が移り, ダイアログは閉じた後にそこへ戻す
    const remove = item().getByRole('button', { name: 'この測定を消す' })
    remove.focus()
    press('この測定を消す')
    const dialog = within(screen.getByRole('dialog', { name: 'この測定を消しますか' }))
    expect(removal()).toEqual([`書きかけの答えに入れた表が外れます。${REREAD}`])
    expect(screen.getByRole('dialog')).toHaveTextContent(
      '「someone/speech の層から「高さ」を当てる」の結果が消えます。元に戻せません。',
    )
    press('やめる', dialog)
    expect(asked(sent, `${LAYERS}/${MEASURED}`)).toEqual([])
    await waitFor(() => expect(remove).toHaveFocus())
    press('この測定を消す')
    press('消す', within(screen.getByRole('dialog')))
    await waitFor(() => expect(screen.queryByTestId('layers-item')).toBeNull())
    expect(asked(sent, `${LAYERS}/${MEASURED}`)).toMatchObject([{ method: 'DELETE' }])
    expect(screen.queryByTestId('measured-tables')).toBeNull()
    await waitFor(() =>
      expect(card().getByRole('button', { name: '測る内容を決める' })).toHaveFocus(),
    )
  })

  it('確定した答えの表は, 測定を消しても残す', async () => {
    const question = openOf({
      conclusions: [openConclusionOf({ evidence: layerTablesOf().map(evidenceWith) })],
    })
    await open([reply(layersItemOf())], { [`DELETE ${LAYERS}/${MEASURED}`]: [reply()] }, question)
    await item().findByTestId('layers-headline')
    press('この測定を消す')
    expect(removal()).toEqual([KEPT])
    press('消す', within(screen.getByRole('dialog')))
    await waitFor(() => expect(screen.queryByTestId('layers-item')).toBeNull())
    expect(screen.getByTestId('measured-tables')).toBeInTheDocument()
    expect(card().queryByRole('alert')).toBeNull()
  })

  it.each(['lost', 'stopped', 'failed'] as const)(
    '確定した後に選び直した表の測定が %s でも, 表が替わることを確かめてから消す',
    async (state) => {
      // 画面を閉じている間に, 測った結果が無くなっていた
      const tables = pickedTables(layersItemOf(), '層 12')
      localStorage.setItem(DRAFT, JSON.stringify({ answer: '層 12 を使うのがよい。', tables }))
      const { sent } = await open(
        [reply(unfinishedOf({ state, reason: null }))],
        { [`DELETE ${LAYERS}/${MEASURED}`]: [reply()] },
        settledWith('層 0'),
      )
      await card().findByTestId('layers-item')
      expect(card().getByRole('alert')).toHaveTextContent('答えに入れた表の、元の結果が今は')
      press('この測定を消す')
      expect(screen.getByRole('dialog')).toHaveTextContent(
        '「someone/speech の層から「高さ」を当てる」の測定を消します。元に戻せません。',
      )
      expect(removal()).toEqual([
        `書きかけの答えに入れた表が、前に確定した答えの表（層 0）に戻ります。${REREAD}`,
        KEPT,
      ])
      // やめれば, 何も替わらない
      press('やめる', within(screen.getByRole('dialog')))
      expect(asked(sent, `${LAYERS}/${MEASURED}`)).toEqual([])
      expect(screen.getByTestId('measured-tables')).toHaveTextContent('選んだ層: 層 12')
      press('この測定を消す')
      press('消す', within(screen.getByRole('dialog')))
      await waitFor(() => expect(screen.queryByTestId('layers-item')).toBeNull())
      expect(screen.getByTestId('measured-tables')).toHaveTextContent('選んだ層: 層 0')
      expect(screen.getByRole('textbox', { name: '分かったこと' })).toHaveValue(
        '層 12 を使うのがよい。',
      )
    },
  )

  it.each(['lost', 'stopped', 'failed'] as const)(
    '確定していない表の測定が %s でも, 表が外れることを確かめてから消す',
    async (state) => {
      localStorage.setItem(DRAFT, JSON.stringify({ tables: layerTablesOf() }))
      await open([reply(unfinishedOf({ state, reason: null }))], {
        [`DELETE ${LAYERS}/${MEASURED}`]: [reply()],
      })
      await card().findByTestId('layers-item')
      press('この測定を消す')
      expect(removal()).toEqual([`書きかけの答えに入れた表が外れます。${REREAD}`])
      press('消す', within(screen.getByRole('dialog')))
      await waitFor(() => expect(screen.queryByTestId('layers-item')).toBeNull())
      expect(screen.queryByTestId('measured-tables')).toBeNull()
    },
  )

  it('答えの表が確定した表のままなら, 測り終えていない測定は確かめずに消す', async () => {
    await open(
      [reply(unfinishedOf({ state: 'lost' }))],
      { [`DELETE ${LAYERS}/${MEASURED}`]: [reply()] },
      settledWith('層 8'),
    )
    await card().findByTestId('layers-item')
    press('この測定を消す')
    expect(screen.queryByRole('dialog')).toBeNull()
    await waitFor(() => expect(screen.queryByTestId('layers-item')).toBeNull())
    expect(screen.getByTestId('measured-tables')).toHaveTextContent('選んだ層: 層 8')
  })

  it('止めた測定は, 確かめずに消せて, 断られたら理由をその測定に出す', async () => {
    await open([reply(unfinishedOf({ state: 'stopped' }))], {
      [`DELETE ${LAYERS}/${MEASURED}`]: [
        [409, { detail: '測っている途中です。先に止めてください。' }],
      ],
    })
    fireEvent.click(await item().findByRole('button', { name: 'この測定を消す' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(await item().findByRole('alert')).toHaveTextContent('先に止めてください。')
  })

  it('もう一度測ると, 前と同じ内容で頼み, 前の結果をそのまま使ったことを伝える', async () => {
    const { sent } = await open([reply(layersItemOf())], {
      [`POST ${LAYERS}`]: [begun(layersItemOf())],
    })
    fireEvent.click(await item().findByRole('button', { name: 'もう一度測る' }))
    expect(
      await item().findByText(/前と同じ内容だったので、前に測った結果をそのまま使います。/),
    ).toBeInTheDocument()
    expect(asked(sent)[0]!.body).toEqual({
      ...askedLayersOf(),
      model: { name: 'someone/speech', revision: null },
    })
  })

  it('設定を直して測るときは, 前の内容を欄に入れて開く', async () => {
    await open([reply(unfinishedOf({ state: 'failed', reason: '列がありません。' }))])
    fireEvent.click(await item().findByRole('button', { name: '設定を直して測る' }))
    expect(card().getByLabelText('モデルの名前')).toHaveValue('someone/speech')
    expect(card().getByLabelText('当てたい答えの列')).toHaveValue('高さ')
    await waitFor(() => expect(card().getByRole('radio', { name: '公開のモデル' })).toHaveFocus())
  })

  it('設定を直して測るときに列を替えたら, 種類か数か, 項目, 見つけたい種類を決め直す', async () => {
    const before = layersItemOf({
      asked: askedLayersOf({
        metric: { name: 'recall', better: 'higher' },
        target: '高低',
        positive: '高い',
        group_column: '話者',
      }),
    })
    const { sent } = await open([reply(before)], { [`POST ${LAYERS}`]: [reply(before)] })
    fireEvent.click(await item().findByRole('button', { name: '設定を直して測る' }))
    await card().findByText(/見つかった列: 高さ、高低、当たり/)
    expect(card().getByLabelText('測り方の項目')).toHaveValue('recall')
    expect(card().getByLabelText('見つけたい種類')).toHaveValue('高い')
    const guessed = '列の中身を見て選びました。違っていたら、選び直してください。'
    expect(card().queryByText(guessed)).toBeNull()
    type('当てたい答えの列', '高さ')
    expect(card().getByRole('radio', { name: /^数/ })).toBeChecked()
    expect(card().getByText(guessed)).toBeInTheDocument()
    expect(card().getByLabelText('測り方の項目')).toHaveValue('mae')
    expect(card().queryByLabelText('見つけたい種類')).toBeNull()
    press('測り始める')
    await waitFor(() => expect(asked(sent)).toHaveLength(1))
    // 列と関わりの無い設定は残す
    expect(asked(sent)[0]!.body).toMatchObject({
      metric: { name: 'mae', better: 'lower' },
      target: '高さ',
      positive: null,
      group_column: '話者',
    })
  })
})

describe('カードを出す画面', () => {
  it('問題の無い問いでは, 「どうなっているか」にだけ出す', async () => {
    stubStudio({
      [`GET /themes/${THEME}`]: [[200, openThemeOf({ questions: [openOf({ kind: 'usable' })] })]],
      [`GET /problems?theme=${THEME}`]: [[200, { items: [] }]],
    })
    const nothing = vi.fn()
    render(
      <ThemePage
        id={THEME}
        onOpenProblem={nothing}
        onOpenAnswer={nothing}
        onOpenStage={nothing}
        onMade={nothing}
        onLeave={nothing}
      />,
    )
    fireEvent.click(await screen.findByRole('button', { name: '問題を作らずに答える' }))
    expect(screen.getByRole('form')).toBeInTheDocument()
    expect(screen.queryByTestId('layers-card')).toBeNull()
  })

  /** 問題の付いた問いの答えの画面を開く */
  async function openAnswer(changed: Partial<Question>, themed = true) {
    const question = firstOf({ kind: 'describe', line: null, conclusions: [], ...changed })
    const source = sourceOf(
      themed ? { theme: themeOf({ questions: [question] }), question: FIRST } : {},
    )
    const sent = stubStudio({
      [`GET /problems/${PROBLEM}/answer`]: [[200, source]],
      [`GET ${LAYERS}`]: [reply(layersItemOf())],
      [`POST /problems/${PROBLEM}/answer`]: [[409, { detail: '今残っている結果と違います。' }]],
    })
    const nothing = vi.fn()
    const actions = {
      onOpenStage: nothing,
      onOpenProblem: nothing,
      onOpenTheme: nothing,
      onOpenAnswer: nothing,
      onNext: nothing,
      onLeave: nothing,
    }
    render(<AnswerPage project={PROBLEM} {...actions} />)
    await screen.findByRole('heading', { level: 1 })
    await waitFor(() => expect(screen.queryByText(/^前に頼んだ測定があるかを/)).toBeNull())
    return sent
  }

  it('問題のある問いの答えでも選んで根拠に入れ, 書きかけに残し, 断られたら測った所へ戻れる', async () => {
    const sent = await openAnswer({})
    expect(await screen.findByRole('region', { name: 'モデルの層ごとに測る' })).toBeInTheDocument()
    await item().findByTestId('layers-headline')
    fireEvent.click(layer('層 12'))
    const kept = () =>
      (JSON.parse(localStorage.getItem(`studio-answer:${PROBLEM}`)!) as { touched: object }).touched
    // 層を選んだだけでは, 答えに添える表を触ったことにしない
    expect(kept()).toEqual({
      layers: { ...EMPTY_LAYERS_DRAFT, form: EMPTY_LAYERS_FORM, picks: { [MEASURED]: '層 12' } },
    })
    press('この層を答えに入れる')
    expect(kept()).toHaveProperty('tables')
    fireEvent.change(screen.getByRole('textbox', { name: '分かったこと' }), {
      target: { value: '残っていた。' },
    })
    press('確定する')
    await waitFor(() => expect(asked(sent, `/problems/${PROBLEM}/answer`)).toHaveLength(1))
    const { conclusion } = asked(sent, `/problems/${PROBLEM}/answer`)[0]!.body as {
      conclusion: { evidence: { kind: string; numbers: { source: { layer: unknown } } }[] }
    }
    const numbers = conclusion.evidence.filter((one) => one.kind === 'numbers')
    expect(numbers.map((one) => one.numbers.source.layer)).toEqual([
      { name: '層 12', node: null, layer: 12 },
      null,
    ])
    fireEvent.click(await screen.findByRole('button', { name: '層ごとに測った結果を見直す' }))
    expect(screen.getByTestId('layers-card')).toHaveFocus()
  })

  it('テーマに付いていない問題と, 問い方がほかの問いでは出さない', async () => {
    await openAnswer({ kind: 'usable' })
    expect(screen.queryByTestId('layers-card')).toBeNull()
    cleanup()
    localStorage.clear()
    await openAnswer({}, false)
    fireEvent.click(screen.getByRole('radio', { name: 'どうなっているか' }))
    expect(screen.queryByTestId('layers-card')).toBeNull()
  })
})
