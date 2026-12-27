import { useState } from 'react'

import { revertedOf, type AnswerSource } from './lib/answer'
import type { Measuring } from './lib/measuring'
import type { QuestionKind, Reply } from './lib/themes'
import { startTrials, stopTrials, type Trials } from './lib/trials'
import { Alert, Card, PRIMARY, SECONDARY } from './ThemeParts'

// 前の方策と新しい方策を同じ環境で動かして, 答えを決めるための部品

/** 動かした結果 (言えること, 方策ごとの数, 差の読み方) */
function ResultView({ trials }: { trials: Trials }) {
  return (
    <>
      <div>
        <p data-testid="trials-headline" className="text-[17px] leading-relaxed font-bold text-ink">
          {trials.headline}
        </p>
        <p className="mt-1 text-[15px] text-ink-2">
          {`同じ環境で ${trials.episodes} 回ずつ動かした結果です。始まりの状態は、どちらの方策でも同じです。`}
        </p>
      </div>
      <table className="w-full text-[15px]">
        <thead>
          <tr className="align-baseline text-[13px] text-ink-2">
            {['方策', trials.count, trials.value].map((name) => (
              <th key={name} scope="col" className="pb-1.5 text-left font-normal">
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {trials.rows.map((row) => (
            <tr key={row.name} className="border-t border-line align-baseline">
              <th scope="row" className="py-2 pr-4 text-left font-normal text-ink">
                {row.name}
              </th>
              <td className="py-2 pr-4 whitespace-nowrap text-ink tabular-nums">{row.count}</td>
              <td className="py-2 whitespace-nowrap text-ink tabular-nums">{row.value}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {trials.notes.length > 0 && (
        <div className="text-[13px] text-ink-2">
          {trials.notes.map((note) => (
            <p key={note}>{note}</p>
          ))}
        </div>
      )}
    </>
  )
}

/** 方策ごとの, 動かし終えた回数の文 (「前の方策は 64 回、新しい方策は 58 回終わりました。」) */
const doneText = (trials: Trials): string =>
  trials.progress.length === 0
    ? ''
    : `${trials.progress.map((item) => `${item.name}は ${item.done} 回`).join('、')}終わりました。`

/** 前の方策と新しい方策を動かして比べる欄 (環境を確かめる前, 動いている間, 止まったとき, 比べ終えたとき) */
export function TrialsCard({
  source,
  kind,
  margin,
  measuring,
  onStarted,
}: {
  source: AnswerSource
  /** 書きかけの問い方 */
  kind: QuestionKind
  /** 書きかけの気にしない差の範囲 (数になっていなければ null) */
  margin: number | null
  measuring: Measuring
  /** 動かし始めた後に, 画面の元の値を読み直す (環境を確かめたことが, テーマに残るため) */
  onStarted: () => Promise<void>
}) {
  const { measured, starting, failure, retry } = measuring
  const [busy, setBusy] = useState<'start' | 'stop' | null>(null)
  const [refused, setRefused] = useState<string | null>(null)
  const trials = measured?.trials ?? null
  const reason = failure ?? measured?.reason ?? null
  // 「どれにするか」のほかは, 比べなくても確定できる
  const needed = kind === 'choose'
  const skipped = needed ? null : (
    <p className="text-[15px] text-ink-2">比べずに確定すると、そのことが限界に残ります。</p>
  )
  const press = async (action: 'start' | 'stop', send: () => Promise<Reply<unknown>>) => {
    setBusy(action)
    setRefused(null)
    const reply = await send()
    if (!reply.ok) setRefused(reply.message)
    // 断られたときも, 環境を確かめたことはテーマに残っている
    if (action === 'start') await onStarted()
    else retry()
    setBusy(null)
  }
  // カードの幅いっぱいに広がらないように, div で包む
  const start = (label: string, more = false) => (
    <div>
      <button
        type="button"
        onClick={() => void press('start', () => startTrials(source.problem.id, more, margin))}
        disabled={busy !== null}
        className={needed ? PRIMARY : SECONDARY}
      >
        {busy === 'start' ? '動かす準備をしています。' : label}
      </button>
    </div>
  )
  const body = () => {
    if (reason !== null)
      return (
        <Alert
          title={
            failure !== null || trials?.state === 'unread'
              ? '前の方策と比べた結果を読めませんでした。'
              : '前の方策とは比べられません。'
          }
        >
          <p>{reason}</p>
          {skipped}
          <button type="button" onClick={retry} disabled={starting} className={SECONDARY}>
            もう一度読む
          </button>
        </Alert>
      )
    if (trials === null)
      return (
        <p role="status" className="text-[15px] text-ink-2">
          前の方策と比べた結果を読んでいます。
        </p>
      )
    const { state, episodes, more } = trials
    const both = `前の方策と新しい方策を、同じ環境で ${episodes} 回ずつ動かして`
    if (state === 'done')
      return (
        <>
          <ResultView trials={trials} />
          {/* 「どれにするか」では, 答えを確定できない理由と一緒に伝える */}
          {more !== null && !needed && (
            <p className="text-[15px] text-ink-2">
              {`どちらが良いかをはっきりさせたいときは、1 度だけ ${more} 回に増やせます。`}
            </p>
          )}
          {more !== null && start(`${more} 回に増やして測り直す`, true)}
        </>
      )
    if (state === 'waiting' || state === 'running')
      return (
        <>
          <div role="status" className="text-[15px]">
            <p className="text-ink">
              {state === 'waiting'
                ? 'ほかの問題の方策を動かし終えるのを待っています。'
                : `${both}います。${doneText(trials)}`}
            </p>
            <p className="mt-1 text-ink-2">
              画面を離れても続きます。終わると、答えの下書きが入ります。
            </p>
          </div>
          {skipped}
          <div>
            <button
              type="button"
              onClick={() => void press('stop', () => stopTrials(source.problem.id))}
              disabled={busy !== null}
              className={SECONDARY}
            >
              {busy === 'stop' ? '止めています。' : '比べるのを止める'}
            </button>
          </div>
        </>
      )
    if (state === 'confirm')
      return (
        <>
          <div className="flex flex-col gap-1 text-[15px] text-ink">
            <p>{`${both}比べます。始まりの状態は、どちらの方策でも同じです。`}</p>
            {!trials.copied && (
              <p>
                前の方策を学習したときの環境が残っていないので、今の環境をコピーして使います。学習した後に環境を書き換えていれば、学習したときとは違う環境で比べることになります。
              </p>
            )}
            <p>
              動かす前に、この環境がシミュレータだけで動き、実機や本番のシステムにつながらないことを確かめてください。
            </p>
          </div>
          {skipped}
          {start('確かめたので、動かして比べる')}
        </>
      )
    const failed = state === 'failed'
    return (
      <Alert title={failed ? '方策を動かせませんでした。' : '途中で止まっています。'}>
        {trials.error !== null && <p>{trials.error}</p>}
        {!failed && <p>{doneText(trials)}</p>}
        {skipped}
        {start(failed ? 'もう一度動かす' : '続きから動かす')}
      </Alert>
    )
  }
  return (
    <Card title="前の方策との比較">
      {source.reverted && <p className="text-[15px] text-ink-2">{revertedOf(source)}</p>}
      {/* 断られた理由は, 読み直した様子にも出ていれば繰り返さない */}
      {refused !== null && refused !== reason && (
        <p role="alert" className="text-[15px] font-medium text-critical-text">
          {refused}
        </p>
      )}
      {body()}
    </Card>
  )
}
