import { useId } from 'react'

import type { AnswerSource, Lineup, LineupRow } from './lib/answer'
import type { Measuring } from './lib/measuring'
import { nameOf, useScreenNames } from './lib/names'
import { nounOf } from './lib/units'
import { Alert, Card, SECONDARY } from './ThemeParts'

// 答えを決める画面の, 同じ問題で作ったモデルを並べて比べ, 答えの元にする 1 つを選ぶ所

/** 差の向きの言い方と色 */
const SIDES = {
  reached: { text: 'はっきり良い', className: 'text-good-text' },
  missed: { text: 'はっきり悪い', className: 'text-critical-text' },
  unsure: { text: 'はっきりしない', className: 'text-ink-2' },
} as const

/** 値か差の欄 (幅は下に小さく添える) */
function NumberCell({ value, width }: { value: string; width: string | null }) {
  return (
    <>
      <span>{value}</span>
      {width !== null && <span className="block text-[13px] text-ink-2">{width}</span>}
    </>
  )
}

/** 差と幅と, その向き */
function GapCell({ row }: { row: LineupRow }) {
  const side = row.side === null ? null : SIDES[row.side]
  return (
    <>
      {row.gap !== null && <NumberCell value={row.gap} width={row.gap_width} />}
      {side !== null && <span className={`block text-[13px] ${side.className}`}>{side.text}</span>}
    </>
  )
}

/** モデルを選ぶボタンと, その名前 */
function ModelChoice({
  group,
  name,
  checked,
  disabled,
  describedBy,
  onChoose,
}: {
  /** 同じ表の選択肢をまとめる名前 */
  group: string
  name: string
  checked: boolean
  disabled: boolean
  describedBy: string
  onChoose: () => void
}) {
  return (
    <label
      className={`inline-flex items-baseline gap-2 ${disabled ? 'cursor-progress' : 'cursor-pointer'} ${checked ? 'font-bold' : ''}`}
    >
      <input
        type="radio"
        name={group}
        checked={checked}
        disabled={disabled}
        aria-describedby={describedBy}
        onChange={onChoose}
        className="size-4 shrink-0 translate-y-0.5 accent-accent"
      />
      <span className="min-w-0 wrap-anywhere">{name}</span>
    </label>
  )
}

/** 並べた表の 1 行 (前のモデルは選べないので, 名前だけを出す) */
function ModelRow({
  row,
  group,
  checked,
  disabled,
  onChoose,
}: {
  row: LineupRow
  group: string
  checked: boolean
  disabled: boolean
  onChoose: (result: string) => void
}) {
  const id = useId()
  const { result } = row
  return (
    <tr className={`border-t border-line align-baseline ${checked ? 'bg-accent-soft' : ''}`}>
      <th scope="row" className="py-2 pr-4 pl-2 text-left font-normal text-ink">
        {result === null ? (
          <span className="pl-6">{row.name}</span>
        ) : (
          <ModelChoice
            group={group}
            name={row.name}
            checked={checked}
            disabled={disabled}
            describedBy={id}
            onChoose={() => onChoose(result)}
          />
        )}
        <span id={id} className="block pl-6 text-[13px] text-ink-2">
          {row.settings}
          {row.note !== null && <span className="block">{row.note}</span>}
        </span>
      </th>
      <td className="py-2 pr-4 text-ink tabular-nums">
        {row.value === null ? (
          <span className="text-[13px] text-ink-3">値なし</span>
        ) : (
          <NumberCell value={row.value} width={row.width} />
        )}
        {/* 狭い画面では 3 列が入らないので, 差は値の下に出す */}
        {row.gap !== null && (
          <span className="mt-1 block sm:hidden">
            <span className="block text-[13px] text-ink-2">差</span>
            <GapCell row={row} />
          </span>
        )}
      </td>
      <td className="py-2 pr-2 text-ink tabular-nums max-sm:hidden">
        <GapCell row={row} />
      </td>
    </tr>
  )
}

/** 並べたモデルの表 (選んだモデルが, 下の結果と答えの下書きの元になる) */
function ModelTable({
  lineup,
  group,
  picked,
  disabled,
  onChoose,
}: {
  lineup: Lineup
  group: string
  picked: string | null
  disabled: boolean
  onChoose: (result: string) => void
}) {
  const names = useScreenNames()
  const gap = lineup.compares ? '前のモデルとの差' : '選んでいるモデルとの差'
  return (
    <table className="w-full text-[15px]">
      <thead>
        <tr className="align-baseline text-[13px] text-ink-2">
          <th scope="col" className="pb-1.5 pl-2 text-left font-normal">
            モデル
          </th>
          <th scope="col" className="pr-4 pb-1.5 text-left font-normal">
            {`${lineup.metric}（${nameOf(names?.betters, lineup.better)}）`}
            <span className="block sm:hidden">{gap}</span>
          </th>
          <th scope="col" className="pr-2 pb-1.5 text-left font-normal max-sm:hidden">
            {gap}
          </th>
        </tr>
      </thead>
      <tbody>
        {lineup.rows.map((row) => (
          <ModelRow
            key={row.result ?? ''}
            row={row}
            group={group}
            checked={row.result !== null && row.result === picked}
            disabled={disabled}
            onChoose={onChoose}
          />
        ))}
      </tbody>
    </table>
  )
}

/**
 * 同じ問題で作ったモデルを並べて, 答えの元にする 1 つを選ぶ所. モデルが 1 つだけの問題では出さない
 */
export function LineupCard({
  source,
  measuring,
  picking,
  failure,
  onChoose,
}: {
  source: AnswerSource
  measuring: Measuring
  /** 選んだばかりで, まだ画面の値を読み直していないモデル (無ければ null) */
  picking: string | null
  /** 選んだモデルの値を読めなかった理由 (無ければ null) */
  failure: string | null
  onChoose: (result: string) => void
}) {
  const group = useId()
  const { lineup, starting, retry } = measuring
  if (lineup === null) return null
  const picked = picking ?? source.result?.id ?? null
  const lined = lineup.rows.filter((row) => row.result !== null).length
  // 選び直している途中に別のモデルを選ぶと, どちらの結果を見ているのかが分からなくなる
  const disabled = picking !== null || starting
  return (
    <Card
      title="作ったモデルの比較"
      lead={`同じ${nounOf(source.unit)}で測った値です。選んだモデルで、下の結果と答えの下書きを作ります。`}
    >
      {lineup.headline !== '' && (
        <p data-testid="lineup-headline" className="text-[17px] font-bold text-ink">
          {lineup.headline}
        </p>
      )}
      <ModelTable
        lineup={lineup}
        group={group}
        picked={picked}
        disabled={disabled}
        onChoose={onChoose}
      />
      {failure !== null && (
        <Alert title="選んだモデルに替えられませんでした。">
          <p>{failure}</p>
        </Alert>
      )}
      {lineup.left.length > 0 && (
        <div className="text-[15px] text-ink">
          <p className="text-ink-2">並べられなかったモデル</p>
          <ul className="mt-1 flex flex-col gap-2">
            {lineup.left.map((item) => (
              <li key={item.result}>
                <ModelChoice
                  group={group}
                  name={item.name}
                  checked={item.result === picked}
                  disabled={disabled}
                  describedBy={`${group}-${item.result}`}
                  onChoose={() => onChoose(item.result)}
                />
                <p id={`${group}-${item.result}`} className="pl-6 text-[13px] text-ink-2">
                  {item.reason}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}
      {lineup.more > 0 && (
        <p className="text-[15px] text-ink-2">
          {`新しい ${lined + lineup.left.length} 個だけを出しています。ほかに ${lineup.more} 個のモデルがあります。`}
        </p>
      )}
      {lineup.waiting && (
        <div>
          <button type="button" onClick={retry} disabled={disabled} className={SECONDARY}>
            {starting ? '測っています。' : 'もう一度測る'}
          </button>
        </div>
      )}
      <p className="text-[13px] text-ink-3">{lineup.width}</p>
    </Card>
  )
}
