import { useId, useState } from 'react'

import { Emil } from './Emil'
import { revertedOf, type AnswerSource } from './lib/answer'
import { plainClick } from './lib/click'
import { stagePathUrl } from './lib/location'
import type { Measuring } from './lib/measuring'
import { chooseWay, startSides, type Sides, type Way, type Ways } from './lib/sides'
import type { QuestionKind } from './lib/themes'
import { answerUrl, type StageKey } from './stages'
import { Alert, Card, Choice, PRIMARY, SECONDARY } from './ThemeParts'

// 前のモデルと新しいモデルが作ったものを見比べて, 答えを決めるための部品

/** 見比べる画面を開く (まだ記録が無ければ, 始めてから開く) */
function OpenSides({
  project,
  chosen,
  path,
  label,
  strong,
  onOpenStage,
}: {
  project: string
  /** 並べたモデルから選んだものの, 推論の結果の識別子 (選んでいなければ undefined) */
  chosen: string | undefined
  /** 見比べる画面のパス (始めてから開くなら null) */
  path: string | null
  label: string
  /** 今, 次に押してほしいボタンか */
  strong: boolean
  onOpenStage: (stage: StageKey, path: string | null) => void
}) {
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const look = strong ? PRIMARY : SECONDARY
  if (path !== null)
    return (
      <div>
        <a
          href={stagePathUrl('infer', path, project)}
          onClick={(event) => plainClick(event, () => onOpenStage('infer', path))}
          className={look}
        >
          {label}
        </a>
      </div>
    )
  const start = async () => {
    setBusy(true)
    setFailure(null)
    const reply = await startSides(project, chosen)
    if (reply.ok) {
      onOpenStage('infer', reply.body.path)
      return
    }
    setBusy(false)
    setFailure(reply.message)
  }
  return (
    <div className="flex flex-col items-start gap-2">
      {failure !== null && (
        <p role="alert" className="text-[15px] font-medium text-critical-text">
          {failure}
        </p>
      )}
      <button type="button" onClick={() => void start()} disabled={busy} className={look}>
        {busy ? '見比べる準備をしています。' : label}
      </button>
    </div>
  )
}

/** 前のモデルと比べる方法の名前 (並べる順) */
const WAYS: [Way, string][] = [
  ['numbers', '正解との近さを数字で比べる'],
  ['eye', '作った文を見比べる'],
]

/** 文を作るモデルを, 前のモデルとどう比べて答えるかを選ぶ欄 (選んだらすぐに残す) */
export function WayField({
  project,
  ways,
  revision,
  onChosen,
}: {
  project: string
  ways: Ways
  /** 見ていたテーマのバージョン */
  revision: string
  /** 選んだ方法を残し終えたときに, 画面を読み直す */
  onChosen: () => Promise<void>
}) {
  const id = useId()
  // 残している間に選ばれて見える方法 (残していなければ null)
  const [sending, setSending] = useState<Way | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const choose = async (way: Way) => {
    if (way === ways.now) return
    setSending(way)
    setFailure(null)
    const reply = await chooseWay(project, way, revision)
    if (reply.ok) await onChosen()
    else setFailure(reply.message)
    setSending(null)
  }
  return (
    <fieldset aria-describedby={`${id}-hint`} className="flex flex-col gap-1.5">
      <legend className="mb-1.5 text-[15px] font-bold text-ink">前のモデルとの比べ方</legend>
      <div className="flex flex-wrap gap-2">
        {WAYS.map(([way, label]) => (
          <Choice
            key={way}
            name={`${id}-way`}
            label={label}
            checked={(sending ?? ways.now) === way}
            disabled={sending !== null || (way === 'numbers' && !ways.numbers)}
            onChoose={() => void choose(way)}
          />
        ))}
      </div>
      <p id={`${id}-hint`} className="text-[13px] text-ink-2">
        {ways.numbers
          ? '正解の書き方がほぼ 1 つに決まる課題には数字が、良い書き方がいくつもある課題には見比べが向いています。'
          : 'このテーマには正解との近さを測る評価が無いので、数字では比べられません。'}
      </p>
      {failure !== null && (
        <p role="alert" className="text-[15px] font-medium text-critical-text">
          {failure}
        </p>
      )}
    </fieldset>
  )
}

/** 数えた結果 (言えること, 選んだ組の数, 差の順) */
function CountView({ sides }: { sides: Sides }) {
  return (
    <>
      <div>
        <p data-testid="sides-headline" className="text-[17px] leading-relaxed font-bold text-ink">
          {sides.headline}
        </p>
        <p className="mt-1 text-[15px] text-ink-2">
          {`${sides.alike}${sides.total} 組を見比べた結果です。`}
        </p>
      </div>
      <table className="w-full text-[15px]">
        <thead>
          <tr className="align-baseline text-[13px] text-ink-2">
            <th scope="col" className="pb-1.5 text-left font-normal">
              良いと選んだもの
            </th>
            <th scope="col" className="pb-1.5 text-left font-normal">
              組の数
            </th>
          </tr>
        </thead>
        <tbody>
          {sides.rows.map((row) => (
            <tr key={row.name} className="border-t border-line align-baseline">
              <th scope="row" className="py-2 pr-4 text-left font-normal text-ink">
                {row.name}
              </th>
              <td className="py-2 whitespace-nowrap text-ink tabular-nums">{`${row.count} 組`}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="text-[13px] text-ink-2">{sides.gap}</p>
    </>
  )
}

/** 前のモデルと新しいモデルが作ったものの見比べ (始める前, 途中, 数え終えたとき, 見比べられないとき) */
export function SidesCard({
  source,
  kind,
  measuring,
  onOpenStage,
}: {
  source: AnswerSource
  /** 書きかけの問い方 */
  kind: QuestionKind
  measuring: Measuring
  /** 今の問題の段階の中を開く */
  onOpenStage: (stage: StageKey, path: string | null) => void
}) {
  const { measured, starting, failure, retry } = measuring
  const sides = measured?.sides ?? null
  const reason = failure ?? measured?.reason ?? null
  const counted = sides?.state === 'counted'
  // 「どれにするか」のほかは, 見比べなくても確定できる
  const needed = kind === 'choose'
  const skipped = '見比べずに確定すると、そのことが限界に残ります。'
  const open = (label: string, path: string | null, strong = needed) => (
    <OpenSides
      project={source.problem.id}
      chosen={source.chosen}
      path={path}
      label={label}
      strong={strong}
      onOpenStage={onOpenStage}
    />
  )
  const body = () => {
    if (reason !== null)
      return (
        <Alert
          title={
            failure === null && !counted
              ? '前のモデルとは見比べられません。'
              : '見比べた結果を読めませんでした。'
          }
        >
          <p>{reason}</p>
          {failure === null && !counted ? (
            !needed && <p>{skipped}</p>
          ) : (
            <button type="button" onClick={retry} disabled={starting} className={SECONDARY}>
              もう一度読む
            </button>
          )}
        </Alert>
      )
    if (sides === null)
      return (
        <p role="status" className="text-[15px] text-ink-2">
          前のモデルとの見比べを読んでいます。
        </p>
      )
    const { state, path, made, answered, total } = sides
    if (state === 'counted')
      return (
        <>
          <CountView sides={sides} />
          {/* 「どれにするか」では, 答えを確定できない理由と一緒に伝える */}
          {sides.can_add && !needed && (
            <p className="text-[15px] text-ink-2">
              どちらが良いかをはっきりさせたいときは、見比べた結果の画面で、組を 1 度だけ足せます。
            </p>
          )}
          {sides.can_add && needed
            ? open('見比べた結果を開いて、組を足す', path)
            : open('見比べた結果を開く', path, false)}
        </>
      )
    if (state === 'stopped')
      return (
        <Alert title="見比べるものを作れずに止まりました。">
          {sides.error !== null && <p>{sides.error}</p>}
          {!needed && <p>{skipped}</p>}
          {open('もう一度作る', null)}
        </Alert>
      )
    return (
      <>
        <div className="text-[15px]">
          {sides.notice !== '' && <p className="mb-1 font-medium text-ink">{sides.notice}</p>}
          <p className="text-ink">
            {state === 'none'
              ? `2 つのモデルが作ったものを見比べると、${needed ? '答えを決められます' : 'どちらが良いかが分かります'}。`
              : state === 'making'
                ? `見比べるものを作っています。${total} 組のうち ${made} 組ができました。`
                : `${total} 組のうち ${answered} 組に答えました。全てに答えると、数えた結果と答えの下書きが入ります。`}
          </p>
          <p className="mt-1 text-ink-2">
            {state === 'none' &&
              'どちらのモデルが作ったかは伏せて並べます。途中で離れても、続きから答えられます。'}
            {!needed && skipped}
          </p>
        </div>
        {open(
          state === 'none'
            ? '見比べる'
            : state === 'making'
              ? '見比べる画面を開く'
              : answered === 0
                ? '見比べる'
                : '続きを見比べる',
          path,
        )}
      </>
    )
  }
  return (
    <Card title="前のモデルとの見比べ">
      {source.reverted && <p className="text-[15px] text-ink-2">{revertedOf(source)}</p>}
      {body()}
    </Card>
  )
}

/**
 * 見比べ終えたら, 答えを決める画面へ戻ること (見比べる画面を開いている間, 次にすることの代わりに出す)
 */
export function SidesStep({
  project,
  onOpenAnswer,
  className,
}: {
  project: string
  /** 答えと次の問いを決める画面を開く */
  onOpenAnswer: (project: string) => void
  className: string
}) {
  const id = useId()
  return (
    <section
      aria-labelledby={id}
      data-testid="sides-step"
      className={`border-next-border bg-next-bg text-ink ${className}`}
    >
      <div className="mx-auto flex max-w-[1280px] flex-wrap items-center gap-x-5 gap-y-2">
        <h2 id={id} className="shrink-0 text-[13px] font-bold text-next-label">
          次にすること
        </h2>
        <Emil pose="point-still" className="h-12 max-sm:hidden" />
        <div className="min-w-0 flex-[1_1_320px]">
          <p className="text-base font-bold">見比べ終えたら、答えを決める</p>
          <p className="text-[15px] text-ink-2">
            全ての組に答えると、数えた結果と答えの下書きが、答えを決める画面に入ります。
          </p>
        </div>
        <a
          href={answerUrl(project)}
          onClick={(event) => plainClick(event, () => onOpenAnswer(project))}
          className={SECONDARY}
        >
          答えを決める画面へ戻る
        </a>
      </div>
    </section>
  )
}
