import { useId } from 'react'

import type { LayerRow, LayerValue, LayersItem } from './lib/layers'
import { measuredNumber, writtenNumber } from './lib/numbers'

// 層ごとの値の図. 1 つの層を 1 行にして, 値と 90% 信頼区間を同じ目盛りの上に並べ, 行ごと選べるようにする. 色のほかに
// 印の形と札の文でも見分けられ, 同じ数を行の文と下の数の表でも読める

/** 図の印の大きさ (画素) */
const DOT = 5

/** 1 行の中の, 測ったモデルと, 重みが乱数のモデルの印の高さと, 行の高さ (画素) */
const TRAINED_AT = 14
const UNTRAINED_AT = 32
const TALL = 44
const SHORT = 28

/** 目盛りの範囲と, 目盛りの値 */
interface Scale {
  low: number
  high: number
  ticks: number[]
}

/** 目盛りの範囲を, 全ての値と幅が入るように決める */
function scaleOf(values: readonly number[]): Scale {
  const [least, most] = [Math.min(...values), Math.max(...values)]
  const spread = most - least || Math.abs(most) || 1
  const [low, high] = [least - spread * 0.05, most + spread * 0.05]
  // 1, 2, 5 の 10 倍ごとの刻みから, 目盛りが 3 つから 6 つになるものを選ぶ
  const rough = (high - low) / 4
  const power = 10 ** Math.floor(Math.log10(rough))
  const step = [1, 2, 5, 10].map((times) => times * power).find((item) => item >= rough)!
  const first = Math.ceil(low / step)
  const count = Math.floor(high / step) - first + 1
  // 刻みの桁で丸め, 0.30000000000000004 のような数を出さない
  const digits = Math.max(0, -Math.floor(Math.log10(step)))
  return {
    low,
    high,
    ticks: Array.from({ length: count }, (_, index) =>
      Number(((first + index) * step).toFixed(digits)),
    ),
  }
}

/** 目盛りの上の位置 (左の端からの割合) */
const placeOf = ({ low, high }: Scale, value: number) => ((value - low) / (high - low)) * 100

/** 位置に添える字の寄せ方 (端の字が切れないようにする) */
const anchorOf = (place: number) => (place < 15 ? 'start' : place > 85 ? 'end' : 'middle')

/** 値の印 (丸は測ったモデル, 中の空いたひし形は重みが乱数のモデル) */
function Dot({ hollow }: { hollow: boolean }) {
  return hollow ? (
    <path
      d={`M0 ${-DOT - 1}L${DOT + 1} 0L0 ${DOT + 1}L${-DOT - 1} 0Z`}
      strokeWidth={2}
      className="fill-surface stroke-(--series-2)"
    />
  ) : (
    <circle r={DOT} strokeWidth={2} className="fill-(--series-1) stroke-surface" />
  )
}

/** 1 つの値と, その幅 */
function Mark({
  value,
  scale,
  at,
  hollow,
}: {
  value: LayerValue
  scale: Scale
  at: number
  hollow: boolean
}) {
  if (value.value === null) return null
  const place = (item: number) => `${placeOf(scale, item)}%`
  return (
    <>
      {value.low !== null && value.high !== null && (
        <line
          x1={place(value.low)}
          x2={place(value.high)}
          y1={at}
          y2={at}
          strokeWidth={2}
          strokeLinecap="round"
          strokeDasharray={hollow ? '1 4' : undefined}
          className={hollow ? 'stroke-(--series-2)' : 'stroke-(--series-1)'}
        />
      )}
      {/* 位置は割合で決めるので, 入れ子の svg の左上を値の所に置く */}
      <svg x={place(value.value)} y={at} overflow="visible">
        <Dot hollow={hollow} />
      </svg>
    </>
  )
}

/** 凡例の 1 つ */
function Key({ text, children }: { text: string; children: React.ReactNode }) {
  return (
    <li className="flex items-start gap-2">
      <svg width={28} height={18} className="mt-0.5 shrink-0" aria-hidden>
        {children}
      </svg>
      <span className="min-w-0">{text}</span>
    </li>
  )
}

/** 行の札 (一番良い層と, 差を言い切れない層) */
function Badge({ strong, children }: { strong: boolean; children: string }) {
  return (
    <span
      className={`rounded-full border px-2 py-px text-[13px] whitespace-nowrap ${strong ? 'border-accent bg-accent font-bold text-surface' : 'border-ink-3 text-ink-2'}`}
    >
      {children}
    </span>
  )
}

/** 値と幅を読み上げる文 */
const spokenValue = (value: LayerValue, shown: (value: number) => string): string =>
  value.value === null
    ? '値はありません'
    : `${shown(value.value)}${value.low === null || value.high === null ? '' : `、幅は ${shown(value.low)} から ${shown(value.high)}`}`

/**
 * 層ごとの値の図と, 答えに使う層を選ぶ欄
 *
 * @param item - 測り終えた測定
 * @param rows - 層ごとの行 (1 つ以上)
 * @param telling - 手がかりがあるかを言える項目か (中身を見ない答えの値が, 良し悪しの基準になるか)
 * @param picked - 選んでいる層
 * @param onPick - 層を選ぶ
 */
export function LayersChart({
  item,
  rows,
  telling,
  picked,
  onPick,
}: {
  item: LayersItem
  rows: LayerRow[]
  telling: boolean
  picked: string | null
  onPick: (name: string) => void
}) {
  const id = useId()
  const { better } = item.asked.metric
  const blind = item.result?.blind[0]?.value ?? null
  const compares = rows.some((row) => row.untrained !== null)
  const shown = measuredNumber(item.tables.flatMap((table) => table.rows))
  const scale = scaleOf(
    [
      ...rows
        .flatMap(({ value, untrained }) => [value, untrained])
        .flatMap((value) => (value === null ? [] : [value.value, value.low, value.high])),
      blind,
    ].filter((value) => value !== null),
  )
  const tall = compares ? TALL : SHORT
  const across = (value: number) => `${placeOf(scale, value)}%`
  const blindLine = blind !== null && (
    <line
      x1={across(blind)}
      x2={across(blind)}
      y1={0}
      y2="100%"
      strokeWidth={2}
      strokeDasharray="5 4"
      className="stroke-ink-2"
    />
  )
  // 広い画面では, 名前, 図, 値を横に並べ, 狭い画面では, 図を名前と値の下に置く
  const line =
    'grid grid-cols-[minmax(0,12.5rem)_minmax(0,1fr)_5.5rem] items-center gap-x-3 max-sm:grid-cols-[minmax(0,1fr)_auto]'
  const wide = 'max-sm:col-span-2 max-sm:col-start-1'
  return (
    <fieldset aria-describedby={`${id}-note`} className="min-w-0 text-[15px]">
      <legend className="mb-1 font-bold text-ink">答えに使う層</legend>
      <p id={`${id}-note`} className="text-[13px] text-ink-2">
        {`${better === 'higher' ? '右' : '左'}にあるほど、${telling ? '答えをよく当てられた' : 'この項目の値が良い'}層です。`}
        <span className="sr-only">図の値は、それぞれの層の読み上げと、下の数の表で読めます。</span>
      </p>
      <ul className="mt-2 flex flex-col gap-1 text-[13px] text-ink-2">
        <Key text="測ったモデルの層。横の線は、値が動きうる範囲（90% 信頼区間）です。">
          <line
            x1={1}
            x2={27}
            y1={9}
            y2={9}
            strokeWidth={2}
            strokeLinecap="round"
            className="stroke-(--series-1)"
          />
          <svg x={14} y={9} overflow="visible">
            <Dot hollow={false} />
          </svg>
        </Key>
        {compares && (
          <Key text="まだ何も学習していない（重みが乱数の）、同じ形のモデルの同じ層。">
            <line
              x1={1}
              x2={27}
              y1={9}
              y2={9}
              strokeWidth={2}
              strokeLinecap="round"
              strokeDasharray="1 4"
              className="stroke-(--series-2)"
            />
            <svg x={14} y={9} overflow="visible">
              <Dot hollow />
            </svg>
          </Key>
        )}
        {blind !== null && (
          <Key
            text={`中身を見ない答え（いつも同じ答えを返したとき）の値。${shown(blind)} です。${telling ? '' : 'この項目では、良し悪しを決める基準になりません。'}`}
          >
            <line
              x1={14}
              x2={14}
              y1={0}
              y2={18}
              strokeWidth={2}
              strokeDasharray="5 4"
              className="stroke-ink-2"
            />
          </Key>
        )}
      </ul>
      <div className="mt-3">
        {rows.map((row) => (
          <label
            key={row.name}
            className={`${line} cursor-pointer border-t border-line px-2 has-focus-visible:outline-2 has-focus-visible:-outline-offset-2 has-focus-visible:outline-accent ${row.name === picked ? 'bg-accent-soft' : 'hover:bg-surface-2'}`}
          >
            <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 max-sm:pt-1.5">
              <input
                type="radio"
                name={id}
                checked={row.name === picked}
                onChange={() => onPick(row.name)}
                className="size-4 shrink-0 accent-accent focus-visible:outline-none"
              />
              <span
                className={`min-w-0 wrap-anywhere text-ink ${row.name === picked ? 'font-bold' : ''}`}
              >
                {row.name}
              </span>
              {row.best && <Badge strong>一番良い</Badge>}
              {row.even && <Badge strong={false}>差を言い切れない</Badge>}
            </span>
            <span className={`block ${wide} max-sm:row-start-2`} aria-hidden>
              <svg width="100%" height={tall} className="block overflow-visible">
                {scale.ticks.map((tick) => (
                  <line
                    key={tick}
                    x1={across(tick)}
                    x2={across(tick)}
                    y1={0}
                    y2="100%"
                    className="stroke-line"
                  />
                ))}
                {blindLine}
                {row.untrained !== null && (
                  <Mark value={row.untrained} scale={scale} at={UNTRAINED_AT} hollow />
                )}
                <Mark value={row.value} scale={scale} at={TRAINED_AT} hollow={false} />
              </svg>
            </span>
            <span className="text-right leading-[18px] tabular-nums max-sm:pt-1.5">
              <span className="sr-only">{`、${spokenValue(row.value, shown)}`}</span>
              <span className="block text-ink" aria-hidden>
                {shown(row.value.value!)}
              </span>
              {row.untrained !== null && (
                <>
                  <span className="sr-only">
                    {`。重みが乱数の同じ層は ${spokenValue(row.untrained, shown)}`}
                  </span>
                  <span className="block text-[13px] text-ink-2" aria-hidden>
                    {row.untrained.value === null ? '値なし' : `◇ ${shown(row.untrained.value)}`}
                  </span>
                </>
              )}
            </span>
          </label>
        ))}
        <div className={`${line} border-t border-ink-3 px-2`} aria-hidden>
          <span className="max-sm:hidden" />
          <span className={`block ${wide}`}>
            <svg width="100%" height={20} className="block overflow-visible">
              {scale.ticks.map((tick) => (
                <text
                  key={tick}
                  x={across(tick)}
                  y={15}
                  textAnchor={anchorOf(placeOf(scale, tick))}
                  className="fill-ink-2 text-[13px] tabular-nums"
                >
                  {writtenNumber(tick)}
                </text>
              ))}
            </svg>
          </span>
        </div>
      </div>
    </fieldset>
  )
}
