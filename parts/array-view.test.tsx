/**
 * 数値の配列の表示の正の画面のテスト. scripts/lint_parts.sh が正と一緒にアプリの src の下へ写して,
 * そのアプリの vitest で動かす. 各アプリには写さない
 */
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { ArrayCompare, ArrayPanel } from './array-view'
import {
  axisNames,
  axisTicks,
  clampSlice,
  colorAt,
  colorize,
  dataRange,
  formatArrayValue,
  rampColors,
  shapeText,
  sharedRanges,
  sliceSizes,
  symmetricRange,
  thinStride,
  type ArrayViewData,
} from './array-view-utils'

/** 2 次元の切り口 (min と max は値から求める) */
function grid(values: number[][], extra: Partial<ArrayViewData> = {}): ArrayViewData {
  const flat = values.flat()
  return {
    form: 'array',
    shape: [1, values.length, values[0]!.length],
    channels: ['y'],
    view: 'grid',
    slice: null,
    values,
    min: Math.min(...flat),
    max: Math.max(...flat),
    reduced: false,
    ...extra,
  }
}

/** 1 次元の切り口 */
function line(values: number[], extra: Partial<ArrayViewData> = {}): ArrayViewData {
  return {
    form: 'array',
    shape: [1, values.length],
    channels: ['y'],
    view: 'line',
    slice: null,
    values,
    min: Math.min(...values),
    max: Math.max(...values),
    reduced: false,
    ...extra,
  }
}

// キャンバスに描いた RGBA の並び (描いた順)
let painted: Uint8ClampedArray[] = []

beforeEach(() => {
  painted = []
  // jsdom はキャンバスを描けないので, 描いた色を記録する偽物に替える
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation((() => ({
    createImageData: (width: number, height: number) => ({
      data: new Uint8ClampedArray(width * height * 4),
    }),
    putImageData: (image: { data: Uint8ClampedArray }) => painted.push(image.data),
  })) as never)
})

afterEach(() => {
  document.documentElement.classList.remove('dark')
  vi.restoreAllMocks()
})

/** 描いた RGBA の中の, 左から n 番目の画素の [r, g, b, a] */
function pixel(data: Uint8ClampedArray, index: number): number[] {
  return Array.from(data.slice(index * 4, index * 4 + 4))
}

test('値の範囲は, バックエンドの min と max を使い, 無ければ見せている値から求める', () => {
  expect(dataRange(grid([[1, 2]], { min: -5, max: 9 }))).toEqual({ min: -5, max: 9 })
  expect(dataRange(grid([[1, 4]], { min: null, max: null }))).toEqual({ min: 1, max: 4 })
  const missing = grid([[1, 2]], { min: null, max: null, values: [[null, null]] })
  expect(dataRange(missing)).toBeNull()
  expect(symmetricRange({ min: -1, max: 3 })).toEqual({ min: -3, max: 3 })
  expect(symmetricRange(null)).toEqual({ min: -1, max: 1 })
})

test('同じ group の図は色の範囲を合わせ, group の無い図は自分の範囲, diff は 0 を中心にする', () => {
  const input = grid([[0, 1]])
  const truth = grid([[10, 20]])
  const prediction = grid([[15, 40]])
  const difference = grid([[-2, 6]])
  expect(
    sharedRanges([
      { data: input },
      { data: truth, group: 'out' },
      { data: prediction, group: 'out' },
      { data: difference, tone: 'diff' },
    ]),
  ).toEqual([
    { min: 0, max: 1 },
    { min: 10, max: 40 },
    { min: 10, max: 40 },
    { min: -6, max: 6 },
  ])
})

test('濃淡の色は, 小さい値を薄く大きい値を濃く塗る (ダークは逆). 値の無い位置は透明', () => {
  const rows = [[0, 5, 10, null]]
  const light = colorize(rows, { min: 0, max: 10 }, 'values', false)
  expect(pixel(light, 0)).toEqual([0xcc, 0xe3, 0xfd, 255])
  expect(pixel(light, 2)).toEqual([0x0e, 0x3d, 0x7e, 255])
  expect(pixel(light, 3)[3]).toBe(0)
  expect(pixel(light, 1).slice(0, 3)).toEqual(colorAt(rampColors('values', false), 0.5))
  const dark = colorize(rows, { min: 0, max: 10 }, 'values', true)
  expect(pixel(dark, 0)).toEqual([0x0e, 0x3d, 0x7e, 255])
  expect(pixel(dark, 2)).toEqual([0xcc, 0xe3, 0xfd, 255])
})

test('差の色は, 0 が灰, 負が青, 正が赤になる', () => {
  const rows = [[-3, 0, 3]]
  const data = colorize(rows, symmetricRange({ min: -3, max: 3 }), 'diff', false)
  expect(pixel(data, 1)).toEqual([0xef, 0xef, 0xef, 255])
  const [negRed, , negBlue] = pixel(data, 0)
  const [posRed, , posBlue] = pixel(data, 2)
  expect(negBlue! > negRed!).toBe(true)
  expect(posRed! > posBlue!).toBe(true)
})

test('全ての値が同じときは真ん中の色にする', () => {
  const data = colorize([[7, 7]], { min: 7, max: 7 }, 'values', false)
  expect(pixel(data, 0).slice(0, 3)).toEqual(colorAt(rampColors('values', false), 0.5))
})

test('軸の目盛りは元の番号 (表示の位置 × 間引きの幅) を付ける', () => {
  expect(axisTicks(5, 1).map((tick) => tick.label)).toEqual(['0', '1', '2', '3', '4'])
  // 1024 を 256 に間引いた軸 (幅 4). 最後に見せる値は元の 1020 番目
  const reduced = axisTicks(256, 4)
  expect(reduced[0]?.label).toBe('0')
  expect(reduced[reduced.length - 1]?.label).toBe('1020')
  // 位置が重なる目盛りは 1 つにする
  expect(axisTicks(2, 1).map((tick) => tick.label)).toEqual(['0', '1'])
  expect(axisTicks(1, 1)).toHaveLength(1)
})

test('間引きの幅は, 長い辺の表示と元の長さから求める', () => {
  expect(thinStride([128, 256], [512, 1024])).toBe(4)
  expect(thinStride([32, 32], [32, 32])).toBe(1)
  // 短い辺で求めた幅は, 長い辺の幅を超えない
  expect(thinStride([3, 250], [9, 1000])).toBe(4)
  expect(thinStride([250], [1000])).toBe(4)
})

test('値の文字は有効数字 4 桁を目安にし, 値が無ければ「-」', () => {
  expect(formatArrayValue(312.39999)).toBe('312.4')
  expect(formatArrayValue(300)).toBe('300')
  expect(formatArrayValue(0)).toBe('0')
  expect(formatArrayValue(0.010010353)).toBe('0.01001')
  expect(formatArrayValue(123456)).toBe('1.235e5')
  expect(formatArrayValue(0.00001234)).toBe('1.234e-5')
  // 末尾の 0 は書かない
  expect(formatArrayValue(0.0004080234)).toBe('4.08e-4')
  expect(formatArrayValue(null)).toBe('-')
  expect(formatArrayValue(Number.NaN)).toBe('-')
})

test('形の名前と切り口の軸', () => {
  expect(shapeText([1, 32, 32])).toBe('1×32×32 (チャンネル, 縦, 横)')
  expect(shapeText([2, 256])).toBe('2×256 (チャンネル, 長さ)')
  expect(axisNames([1, 8, 16, 16])).toEqual(['チャンネル', '軸 1', '縦', '横'])
  expect(sliceSizes([1, 8, 16, 16])).toEqual([8])
  expect(sliceSizes([1, 32, 32])).toEqual([])
  expect(sliceSizes([1, 4, 8, 16, 16])).toEqual([4, 8])
  expect(clampSlice([99, -2], [8, 4])).toEqual([7, 0])
  expect(clampSlice(null, [8])).toEqual([0])
})

test('濃淡は見出し, 形, 値の範囲, 目盛りを出し, 描いた色を渡す', () => {
  render(
    <ArrayPanel
      title="入力"
      data={grid([
        [280, 300],
        [310, 331.4],
      ])}
      channel={0}
    />,
  )
  expect(screen.getByRole('heading', { name: '入力' })).toBeInTheDocument()
  expect(screen.getByRole('group', { name: '入力の濃淡' })).toBeInTheDocument()
  expect(screen.getByText('形 1×2×2 (チャンネル, 縦, 横)')).toBeInTheDocument()
  expect(screen.getByText('値の範囲 280 から 331.4')).toBeInTheDocument()
  expect(painted).toHaveLength(1)
  expect(pixel(painted[0]!, 0)).toEqual([0xcc, 0xe3, 0xfd, 255])
  expect(pixel(painted[0]!, 3)).toEqual([0x0e, 0x3d, 0x7e, 255])
  expect(screen.getByRole('status')).toHaveTextContent('矢印キーで')
})

test('矢印キーで位置を動かすと, その位置の値を読める', () => {
  render(
    <ArrayPanel
      title="入力"
      data={grid([
        [1, 2],
        [3, 4],
      ])}
      channel={0}
    />,
  )
  const plot = screen.getByRole('group', { name: '入力の濃淡' })
  fireEvent.focus(plot)
  expect(screen.getByRole('status')).toHaveTextContent('縦 0、横 0: 1')
  fireEvent.keyDown(plot, { key: 'ArrowRight' })
  expect(screen.getByRole('status')).toHaveTextContent('縦 0、横 1: 2')
  fireEvent.keyDown(plot, { key: 'ArrowDown' })
  expect(screen.getByRole('status')).toHaveTextContent('縦 1、横 1: 4')
  // 端より先へは動かない
  fireEvent.keyDown(plot, { key: 'ArrowDown' })
  fireEvent.keyDown(plot, { key: 'ArrowRight' })
  expect(screen.getByRole('status')).toHaveTextContent('縦 1、横 1: 4')
  fireEvent.blur(plot)
  expect(screen.getByRole('status')).toHaveTextContent('矢印キーで')
})

test('ポインターを置いた位置の値を読める', () => {
  render(
    <ArrayPanel
      title="入力"
      data={grid([
        [1, 2],
        [3, 4],
      ])}
      channel={0}
    />,
  )
  const plot = screen.getByRole('group', { name: '入力の濃淡' })
  vi.spyOn(plot, 'getBoundingClientRect').mockReturnValue({
    left: 10,
    top: 20,
    width: 100,
    height: 100,
  } as DOMRect)
  fireEvent.pointerMove(plot, { clientX: 80, clientY: 30 })
  expect(screen.getByRole('status')).toHaveTextContent('縦 0、横 1: 2')
  fireEvent.pointerLeave(plot)
  expect(screen.getByRole('status')).toHaveTextContent('矢印キーで')
})

test('間引いた配列は, 間引いたことを伝え, 位置を元の番号の付近で読む', () => {
  const data = grid(
    [
      [1, 2],
      [3, 4],
    ],
    { shape: [1, 1024, 512], reduced: true },
  )
  render(<ArrayPanel title="入力" data={data} channel={0} />)
  expect(
    screen.getByText('長い辺が 256 を超えるので、間引いて表示しています。'),
  ).toBeInTheDocument()
  const plot = screen.getByRole('group', { name: '入力の濃淡' })
  fireEvent.focus(plot)
  fireEvent.keyDown(plot, { key: 'ArrowDown' })
  expect(screen.getByRole('status')).toHaveTextContent('縦 512、横 0: 3')
})

test('チャンネルが複数あれば切り替えを出し, 選ぶと選んだ番号と切り口を知らせる', () => {
  const onSelect = vi.fn()
  const data = grid([[1, 2]], { shape: [2, 1, 2], channels: ['温度', '速さ'] })
  render(<ArrayPanel title="入力" data={data} channel={0} onSelect={onSelect} />)
  expect(screen.getByRole('button', { name: '温度' })).toHaveAttribute('aria-pressed', 'true')
  fireEvent.click(screen.getByRole('button', { name: '速さ' }))
  expect(onSelect).toHaveBeenCalledWith({ channel: 1, slice: [] })
})

test('チャンネルが多いときは選ぶ欄にし, 1 つのときは名前だけを出す', () => {
  const onSelect = vi.fn()
  const names = Array.from({ length: 8 }, (_, at) => `c${at}`)
  const many = grid([[1, 2]], { shape: [8, 1, 2], channels: names })
  const { unmount } = render(
    <ArrayPanel title="入力" data={many} channel={0} onSelect={onSelect} />,
  )
  fireEvent.change(screen.getByRole('combobox', { name: 'チャンネル' }), { target: { value: '5' } })
  expect(onSelect).toHaveBeenCalledWith({ channel: 5, slice: [] })
  unmount()
  render(<ArrayPanel title="入力" data={grid([[1, 2]])} channel={0} onSelect={onSelect} />)
  expect(screen.getByText('チャンネル y')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'y' })).toBeNull()
})

test('空間が 3 次元なら切り口のスライダーを出し, 動かすと切り口を知らせる', () => {
  const onSelect = vi.fn()
  const data = grid(
    [
      [1, 2],
      [3, 4],
    ],
    { shape: [1, 8, 2, 2], slice: [3] },
  )
  render(<ArrayPanel title="入力" data={data} channel={0} onSelect={onSelect} />)
  const slider = screen.getByRole('slider', { name: /軸 1 の位置/ })
  expect(slider).toHaveAttribute('max', '7')
  expect(slider).toHaveValue('3')
  expect(screen.getByText('3 / 7')).toBeInTheDocument()
  fireEvent.change(slider, { target: { value: '5' } })
  expect(onSelect).toHaveBeenCalledWith({ channel: 0, slice: [5] })
})

test('onSelect が無ければ切り替えとスライダーを出さない', () => {
  const data = grid([[1, 2]], { shape: [2, 1, 2], channels: ['a', 'b'] })
  render(<ArrayPanel title="入力" data={data} channel={1} />)
  expect(screen.queryByRole('button', { name: 'a' })).toBeNull()
  expect(screen.getByText('チャンネル b')).toBeInTheDocument()
})

test('値が全て無いときは図を出さずに伝える', () => {
  const data = grid([[1, 2]], { values: [[null, null]], min: null, max: null })
  render(<ArrayPanel title="入力" data={data} channel={0} />)
  expect(screen.getByText('表示できる値がありません。')).toBeInTheDocument()
  expect(screen.queryByRole('group', { name: '入力の濃淡' })).toBeNull()
})

test('全ての値が同じときは伝える', () => {
  render(<ArrayPanel title="入力" data={grid([[7, 7]])} channel={0} />)
  expect(screen.getByText('全ての値が同じです。')).toBeInTheDocument()
})

test('ダークモードの切り替えに合わせて描き直す', async () => {
  render(<ArrayPanel title="入力" data={grid([[0, 10]])} channel={0} />)
  expect(pixel(painted[painted.length - 1]!, 0)).toEqual([0xcc, 0xe3, 0xfd, 255])
  // class の変化は MutationObserver が後から知らせる
  await act(async () => {
    document.documentElement.classList.add('dark')
    await Promise.resolve()
  })
  expect(pixel(painted[painted.length - 1]!, 0)).toEqual([0x0e, 0x3d, 0x7e, 255])
})

test('並べた図は, 同じ group なら同じ色の範囲で塗り, 差は 0 を中心にする', () => {
  render(
    <ArrayCompare
      label="入力と結果"
      panels={[
        { key: 'input', title: '入力', data: grid([[100, 200]]), channel: 0 },
        { key: 'truth', title: '正解', data: grid([[0, 10]]), channel: 0, group: 'out' },
        { key: 'pred', title: '予測', data: grid([[5, 10]]), channel: 0, group: 'out' },
        { key: 'diff', title: '差', data: grid([[-1, 4]]), channel: 0, tone: 'diff' },
      ]}
    />,
  )
  expect(screen.getByRole('region', { name: '入力と結果' })).toBeInTheDocument()
  // 描いた順は入力, 正解, 予測, 差
  const middle = colorAt(rampColors('values', false), 0.5)
  expect(pixel(painted[2]!, 0).slice(0, 3)).toEqual(middle)
  expect(pixel(painted[1]!, 1)).toEqual(pixel(painted[2]!, 1))
  // 入力は自分の範囲なので, 一番小さい値が一番薄い
  expect(pixel(painted[0]!, 0)).toEqual([0xcc, 0xe3, 0xfd, 255])
  // 差は -4 から 4 の範囲で, -1 は灰より青く, 4 は一番濃い赤
  expect(screen.getByText('差の範囲 -4 から 4')).toBeInTheDocument()
  expect(pixel(painted[3]!, 1).slice(0, 3)).toEqual(colorAt(rampColors('diff', false), 1))
  expect(screen.getAllByText('値の範囲 0 から 10')).toHaveLength(2)
})

test('線は線と目盛りを出し, 矢印キーで値を読める', () => {
  render(<ArrayPanel title="正解" data={line([0, 2, 1, 3])} channel={0} />)
  const plot = screen.getByRole('group', { name: '正解の線' })
  expect(plot.querySelector('path')?.getAttribute('d')).toMatch(/^M [\d.]+ [\d.]+ L /)
  expect(screen.getByText('形 1×4 (チャンネル, 長さ)')).toBeInTheDocument()
  fireEvent.focus(plot)
  expect(screen.getByRole('status')).toHaveTextContent('位置 0: 0')
  fireEvent.keyDown(plot, { key: 'ArrowRight' })
  fireEvent.keyDown(plot, { key: 'ArrowRight' })
  expect(screen.getByRole('status')).toHaveTextContent('位置 2: 1')
  fireEvent.keyDown(plot, { key: 'ArrowRight', shiftKey: true })
  expect(screen.getByRole('status')).toHaveTextContent('位置 3: 3')
})

test('線の値の無い所は線を切る', () => {
  const data = line([1, 2, 3, 4], { values: [1, null, 3, 4] })
  render(<ArrayPanel title="正解" data={data} channel={0} />)
  const d = screen.getByRole('group', { name: '正解の線' }).querySelector('path')?.getAttribute('d')
  expect(d?.match(/M /g)).toHaveLength(2)
})
