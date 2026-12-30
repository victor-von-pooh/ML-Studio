import type {
  AskedLayers,
  GapSide,
  LayerGap,
  LayersItem,
  LayersResult,
  MeasuredLayer,
} from '../lib/layers'
import type { LayerSource, MeasuredTable } from '../lib/themes'
import { layersOf } from './themes'

// 層ごとの測定の, テストで使う値. 層 8 が一番良く, 層 12 とは差を言い切れず, 層 0 ははっきり悪い

export const MEASURED = 'a'.repeat(32)
export const OTHER_MEASURED = 'b'.repeat(32)

/** 測った側の知らせ */
export const NOTES = ['公開のモデルが何で学習したかは分かりません。', '3 個の層から選びました。']

const UNTRAINED = [
  { title: '層 0', value: 41, low: 37, high: 45 },
  { title: '層 8', value: 30, low: 26, high: 34 },
  { title: '層 12', value: 29, low: 25, high: 33 },
] as const

export const askedLayersOf = (changed: Partial<AskedLayers> = {}): AskedLayers => ({
  model: { name: 'someone/speech', revision: null, bundle: null },
  data: { source: '/data/voices', loader: null, options: null },
  metric: { name: 'mae', better: 'lower' },
  target: '高さ',
  positive: null,
  id_column: null,
  group_column: null,
  untrained: true,
  limit: null,
  ...changed,
})

/** ほかと比べた差 */
export const gapOf = (side: GapSide): LayerGap => ({
  value: { better: 5, worse: -5, unsure: 0.5 }[side],
  side,
})

/** 値を求められず, 比べられなかった差 (ML-Provide は, 差を null, 向きを unsure にして返す) */
export const NO_GAP: LayerGap = { value: null, side: 'unsure' }

/** 手がかりがあるかを言える項目 */
export const CLUES = ['accuracy', 'loss', 'mae', 'rmse']

const layerOf = (
  title: string,
  value: [value: number, low: number, high: number],
  sides: Partial<Pick<MeasuredLayer, 'from_best' | 'from_untrained' | 'from_blind'>> = {},
): MeasuredLayer => ({
  title,
  metrics: [{ value: value[0], low: value[1], high: value[2] }],
  from_best: null,
  from_untrained: gapOf('better'),
  from_blind: gapOf('better'),
  ...sides,
})

export const layersResultOf = (changed: Partial<LayersResult> = {}): LayersResult => ({
  subject: { title: 'someone/speech' },
  count: 200,
  unit: '件',
  left_out: { failed: 0, unlabeled: 0, learned: 0 },
  layers: [
    layerOf('層 0', [40, 36, 44], {
      from_best: gapOf('worse'),
      from_untrained: gapOf('unsure'),
    }),
    layerOf('層 8', [12, 10, 14]),
    layerOf('層 12', [13, 11, 15], { from_best: gapOf('unsure') }),
  ],
  untrained: UNTRAINED.map(({ title, ...value }) => ({ title, metrics: [value] })),
  blind: [{ value: 52, low: 48, high: 56 }],
  notes: NOTES,
  ...changed,
})

/** 1 回の測定の 2 つの表 (層の値の表と, 比べる相手の表) */
export const layerTablesOf = (source: Partial<LayerSource> = {}): MeasuredTable[] => [
  layersOf({ id: MEASURED, notes: NOTES, ...source }),
  layersOf(
    { id: MEASURED, ...source, best: null, even: [], layer: null, notes: [] },
    {
      what: '比べる相手の値',
      rows: [
        { name: '中身を見ない答え', value: 52, low: 48, high: 56, count: 200 },
        ...UNTRAINED.map(({ title, ...value }) => ({
          name: `${title}（重みが乱数）`,
          ...value,
          count: 200,
        })),
      ],
    },
  ),
]

/** 測り終えた測定 */
export const layersItemOf = (changed: Partial<LayersItem> = {}): LayersItem => ({
  id: MEASURED,
  asked_at: '2026-12-26T09:00:00+09:00',
  asked: askedLayersOf(),
  state: 'done',
  reason: null,
  share: 1,
  left: null,
  result: layersResultOf(),
  tables: layerTablesOf({ id: changed.id ?? MEASURED }),
  choices: [
    { name: '層 0', node: null, layer: 0 },
    { name: '層 8', node: null, layer: 8 },
    { name: '層 12', node: null, layer: 12 },
  ],
  ...changed,
})

/** まだ終わっていないか, 結果の無い測定 */
export const unfinishedOf = (changed: Partial<LayersItem>): LayersItem =>
  layersItemOf({ share: null, result: null, tables: [], choices: [], ...changed })
