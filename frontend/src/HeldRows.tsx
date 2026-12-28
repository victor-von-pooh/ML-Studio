import { useId, useState } from 'react'

import { Emil } from './Emil'
import { plainClick } from './lib/click'
import { linkedOf, takeHeldRows, takenText, type Held, type HeldRows } from './lib/heldRows'
import { countText, nounOf, restOf, type Unit } from './lib/units'
import { overviewUrl } from './stages'
import { LINK, PRIMARY, SECONDARY } from './ThemeParts'

// 評価用の行を, 学習の前に問題のデータから除く部品

/** 除くボタンの文 */
const takeOf = (unit: Unit) => `${restOf(unit)}に替える`
const TAKING = 'データを替えています。'

/**
 * 学習の前に評価用の行を除くこと (次にすることの代わりに出す). 除くまで先へ進ませないのではなく,
 * 段階の並びからはいつでも進める
 */
export function HeldRowsStep({
  held,
  rows: { rows, others, unit },
  className,
}: {
  held: Held
  /** 除ける行 */
  rows: HeldRows
  className: string
}) {
  const id = useId()
  const count = countText(rows, unit)
  const same = unit === '行' ? '評価用の行と' : ''
  const linked =
    others > 0
      ? `${same}${linkedOf(unit)}、分けて学習に使えない ${countText(others, unit)}も一緒に除きます。`
      : ''
  return (
    <section
      aria-labelledby={id}
      data-testid="held-rows"
      className={`border-next-border bg-next-bg text-ink ${className}`}
    >
      <div className="mx-auto flex max-w-[1280px] flex-wrap items-center gap-x-5 gap-y-2">
        <h2 id={id} className="shrink-0 text-[13px] font-bold text-next-label">
          次にすること
        </h2>
        <Emil pose={held.busy ? 'sleep' : 'point-still'} className="h-12 max-sm:hidden" />
        <div className="min-w-0 flex-[1_1_320px]">
          <p className="text-base font-bold">{`学習の前に、評価用の ${count}をデータから除く`}</p>
          <p className="text-[15px] text-ink-2">
            {`この問題のデータには、前のモデルと比べるために取り分けた ${count}が入っています。学習に使うと、その${nounOf(unit)}では比べられなくなります。${linked}`}
          </p>
          {held.failure !== null && (
            <p role="alert" className="mt-1 text-[15px] font-medium text-critical-text">
              {held.failure}
            </p>
          )}
        </div>
        <button type="button" onClick={held.take} disabled={held.busy} className={PRIMARY}>
          {held.busy ? TAKING : takeOf(unit)}
        </button>
      </div>
    </section>
  )
}

/** 評価用の行を除けない理由 (フォルダでは, 理由の文に何が起きるかまで書いてある) */
const untakenText = (reason: string, unit: Unit | undefined): string =>
  unit === '件' ? reason : `このまま学習しても、前のモデルと同じ行では比べられません。${reason}`

/**
 * 評価用の行を除いたことか, 足した列の値を評価用の行に入れられないことの知らせと, 新しい行を見分けられない
 * ことの知らせ (どれも無ければ出さない)
 */
export function HeldRowsNote({ held, className }: { held: Held; className: string }) {
  const reason = held.found?.rows === 0 ? held.found.reason : null
  const text =
    held.taken !== null
      ? takenText(held.taken)
      : reason !== null
        ? untakenText(reason, held.found?.unit)
        : null
  // 評価用の行を除いた後のデータでも変わらないので, 除く前から出す
  const unsure = held.found?.unsure ?? null
  if (text === null && unsure === null) return null
  return (
    <div
      role="status"
      data-testid="held-rows-note"
      className={`text-[15px] text-ink-2 ${className}`}
    >
      {text !== null && <p>{text}</p>}
      {unsure !== null && <p>{unsure}</p>}
    </div>
  )
}

/** 学習に使った行が多くて比べられないときに, 評価用の行を除いたデータに替えて, 学習し直しに行くこと */
export function TakeRowsAgain({
  project,
  unit,
  onOpenProblem,
}: {
  project: string
  /** データの数え方 */
  unit: Unit
  /** 問題のページを開く */
  onOpenProblem: () => void
}) {
  const [taken, setTaken] = useState<HeldRows | null>(null)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const take = async () => {
    setBusy(true)
    setFailure(null)
    const reply = await takeHeldRows(project)
    setBusy(false)
    if (reply.ok) setTaken(reply.body)
    else setFailure(reply.message)
  }
  if (taken !== null)
    return (
      <p role="status">
        {`${takenText(taken)}学習し直すと、前のモデルと比べられます。`}
        <a
          href={overviewUrl(project)}
          onClick={(event) => plainClick(event, onOpenProblem)}
          className={LINK}
        >
          問題のページを開く
        </a>
      </p>
    )
  return (
    <>
      {failure !== null && <p role="alert">{failure}</p>}
      <button type="button" onClick={() => void take()} disabled={busy} className={SECONDARY}>
        {busy ? TAKING : takeOf(unit)}
      </button>
    </>
  )
}
