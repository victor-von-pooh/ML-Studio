import { useId, useState } from 'react'

import { revertedOf, type AnswerSource, type MeasureBody } from './lib/answer'
import type { Measuring } from './lib/measuring'
import type { Reply } from './lib/themes'
import {
  isMoving,
  startTrials,
  stopTrials,
  type TrialPlace,
  type TrialRequest,
  type Trials,
} from './lib/trials'
import { Alert, Card, Choice, PRIMARY, SECONDARY } from './ThemeParts'

// 方策を環境で動かして, 答えを決めるための部品. 2 つ目からの問いでは, 前の方策も同じ環境で動かして比べる

const SIMULATOR =
  '動かす前に、この環境がシミュレータだけで動き、実機や本番のシステムにつながらないことを確かめてください。'
const RANDOM = '線が低すぎないかを見るために、でたらめに動くだけの方策も同じ回数だけ動かします。'

/** 前の方策と比べる問いと, 学習した方策だけを動かす 1 つ目の問いで違う文 */
interface CardTexts {
  title: string
  reading: string
  unread: string
  lost: string
  confirmed: string
  stop: string
  /** 学習したときの環境が残っていないときに, 今の環境を使うことの文 */
  late: string
}

const PAIRED: CardTexts = {
  title: '前の方策との比較',
  reading: '前の方策と比べた結果を読んでいます。',
  unread: '前の方策と比べた結果を読めませんでした。',
  lost: '前の方策とは比べられません。',
  confirmed: '確かめたので、動かして比べる',
  stop: '比べるのを止める',
  late: '前の方策を学習したときの環境が残っていないので、今の環境をコピーして使います。学習した後に環境を書き換えていれば、学習したときとは違う環境で比べることになります。',
}

const SINGLE: CardTexts = {
  title: '方策を環境で動かした結果',
  reading: '方策を動かした結果を読んでいます。',
  unread: '方策を動かした結果を読めませんでした。',
  lost: '方策を動かせません。',
  confirmed: '確かめたので、動かす',
  stop: '動かすのを止める',
  late: 'この方策を学習したときの環境が残っていないので、今の環境をコピーして使います。学習した後に環境を書き換えていれば、学習したときとは違う環境で動かすことになります。',
}

/** 比べる環境の選び方 (値, 名前, どんなときに選ぶか) */
const PLACES: [place: TrialPlace, label: string, note: string][] = [
  ['previous', '前と同じ環境', '報酬の付け方だけを変えたときは、前と同じ環境を選びます。'],
  [
    'own',
    'この問題で方策を学習した環境',
    '場面や難しさを変えたときは、この問題で方策を学習した環境を選びます。次の問いからも、この環境で比べます。',
  ],
]

/** 新しい方策を学習した環境が前と違うときに, どちらの環境で比べるかを選ぶ欄 */
function PlaceField({
  value,
  onChange,
}: {
  value: TrialPlace | null
  onChange: (place: TrialPlace) => void
}) {
  const id = useId()
  return (
    <fieldset aria-describedby={`${id}-note`} className="text-[15px]">
      <legend className="text-ink">
        新しい方策を学習した環境は、前の環境と中身が違います。どちらの環境で比べますか。
      </legend>
      <div className="mt-2 flex flex-wrap gap-2">
        {PLACES.map(([place, label]) => (
          <Choice
            key={place}
            name={`${id}-place`}
            label={label}
            checked={value === place}
            onChoose={() => onChange(place)}
          />
        ))}
      </div>
      <div id={`${id}-note`} className="mt-1.5 text-[13px] text-ink-2">
        {PLACES.map(([place, , note]) => (
          <p key={place}>{note}</p>
        ))}
      </div>
    </fieldset>
  )
}

/** 動かした結果 (言えること, 方策ごとの数, 差の読み方) */
function ResultView({ trials }: { trials: Trials }) {
  const { environment, episodes, rows } = trials
  const times = `${episodes} 回${rows.length > 1 ? 'ずつ' : ''}`
  const both = rows.length > 2 ? 'どの方策' : 'どちらの方策'
  return (
    <>
      <div>
        <p data-testid="trials-headline" className="text-[17px] leading-relaxed font-bold text-ink">
          {trials.headline}
        </p>
        <p className="mt-1 text-[15px] text-ink-2">
          {`${environment}で ${times}動かした結果です。`}
          {rows.length > 1 && `始まりの状態は、${both}でも同じです。`}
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
          {rows.map((row) => (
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

/** 動かさずに確定するとどうなるかの文 (動かさないと確定できなければ null) */
function skippedText(asked: MeasureBody, compares: boolean, lost: boolean): string | null {
  const { kind, line } = asked
  if (compares) {
    // 「どうなっているか」は, 比べなくても確定できる. 「使ってよいか」は, 比べられないときだけ確定できる
    const free = kind === 'describe' || (lost && kind === 'usable')
    return free ? '比べずに確定すると、そのことが限界に残ります。' : null
  }
  if (kind !== 'usable') return '動かさなくても、答えを確定できます。'
  if (line !== null)
    return '動かさずに確定すると、線に届いているかを確かめていないことが限界に残ります。'
  return lost
    ? null
    : '使ってよい線は、動かす前に書いてください。結果を見た後に書くと、そのことが限界に残ります。'
}

/** 方策を環境で動かして答える欄 (環境を確かめる前, 動いている間, 止まったとき, 動かし終えたとき) */
export function TrialsCard({
  source,
  asked,
  measuring,
  onStarted,
}: {
  source: AnswerSource
  /** 書きかけの問い方, 線, 気にしない差の範囲 */
  asked: MeasureBody
  measuring: Measuring
  /** 動かし始めた後に, 画面の元の値を読み直す (環境を確かめたことが, テーマに残るため) */
  onStarted: () => Promise<void>
}) {
  const { measured, starting, failure, retry } = measuring
  const [busy, setBusy] = useState<'start' | 'stop' | null>(null)
  const [refused, setRefused] = useState<string | null>(null)
  const [place, setPlace] = useState<TrialPlace | null>(null)
  const [picking, setPicking] = useState(false)
  const trials = measured?.trials ?? null
  const asksSimulator = place === 'own' || (place === 'previous' && trials?.confirmed === false)
  const reason = failure ?? measured?.reason ?? null
  const { compares } = source
  const texts = compares ? PAIRED : SINGLE
  const needed = compares ? asked.kind !== 'describe' : asked.kind === 'usable'
  const lost = trials?.state === 'none' && failure === null
  // 1 つ目の問いの「使ってよいか」は, 動いている間と, 様子を読めない間は確定できない
  const held = failure !== null || trials?.state === 'unread' || isMoving(trials)
  const skipping = !compares && needed && held ? null : skippedText(asked, compares, lost)
  const skipped = skipping !== null && <p className="text-[15px] text-ink-2">{skipping}</p>
  const press = async (action: 'start' | 'stop', send: () => Promise<Reply<unknown>>) => {
    setBusy(action)
    setRefused(null)
    const reply = await send()
    if (reply.ok) setPicking(false)
    else setRefused(reply.message)
    // 断られたときも, 環境を確かめたことはテーマに残っている
    if (action === 'start') await onStarted()
    else retry()
    setBusy(null)
  }
  // カードの幅いっぱいに広がらないように, div で包む
  const start = (
    label: string,
    sent: Partial<Pick<TrialRequest, 'simulator' | 'more' | 'environment'>> = {},
    ready = true,
  ) => (
    <div>
      <button
        type="button"
        onClick={() => {
          const { kind, line, margin } = asked
          const body = { simulator: false, more: false, environment: null, ...sent }
          void press('start', () => startTrials(source.problem.id, { ...body, kind, line, margin }))
        }}
        disabled={busy !== null || !ready}
        className={needed ? PRIMARY : SECONDARY}
      >
        {busy === 'start' ? '動かす準備をしています。' : label}
      </button>
    </div>
  )
  const body = () => {
    if (reason !== null)
      return (
        <Alert title={failure !== null || trials?.state === 'unread' ? texts.unread : texts.lost}>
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
          {texts.reading}
        </p>
      )
    const { state, episodes, more, environment } = trials
    const both = compares
      ? `前の方策と新しい方策を、${environment}で ${episodes} 回ずつ動かして`
      : `${environment}で ${episodes} 回動かして`
    const aim = compares
      ? '比べます。始まりの状態は、どちらの方策でも同じです。'
      : asked.line === null || !needed
        ? '、値と幅を調べます。'
        : '、使ってよい線と比べます。'
    if (state === 'choose' || picking)
      return (
        <>
          <PlaceField value={place} onChange={setPlace} />
          {trials.simple && <p className="text-[15px] text-ink">{RANDOM}</p>}
          {asksSimulator && <p className="text-[15px] text-ink">{SIMULATOR}</p>}
          {skipped}
          {start(
            asksSimulator ? texts.confirmed : 'この環境で動かして比べる',
            { simulator: asksSimulator, environment: place },
            place !== null,
          )}
          {state !== 'choose' && (
            <div>
              <button type="button" onClick={() => setPicking(false)} className={SECONDARY}>
                選び直すのをやめる
              </button>
            </div>
          )}
        </>
      )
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
          {more !== null && start(`${more} 回に増やして測り直す`, { more: true })}
          {trials.differs && (
            <div>
              <button type="button" onClick={() => setPicking(true)} className={SECONDARY}>
                比べる環境を選び直す
              </button>
            </div>
          )}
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
              {busy === 'stop' ? '止めています。' : texts.stop}
            </button>
          </div>
        </>
      )
    if (state === 'confirm')
      return (
        <>
          <div className="flex flex-col gap-1 text-[15px] text-ink">
            <p>{`${both}${aim}`}</p>
            {trials.simple && <p>{RANDOM}</p>}
            {!trials.copied && <p>{texts.late}</p>}
            <p>{SIMULATOR}</p>
          </div>
          {skipped}
          {start(texts.confirmed, { simulator: true })}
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
    <Card title={texts.title}>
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
