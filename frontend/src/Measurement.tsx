import { TakeRowsAgain } from './HeldRows'
import {
  askedOf,
  groundOf,
  isCompared,
  revertedOf,
  sharedOf,
  type AnswerSource,
  type Report,
  type ReportRow,
} from './lib/answer'
import type { Measuring } from './lib/measuring'
import { nameOf, useScreenNames } from './lib/names'
import { againOf, type QuestionKind } from './lib/themes'
import { countText, nounOf } from './lib/units'
import { AddAgain, Alert, Card, SECONDARY } from './ThemeParts'

// 答えを決める画面の, 評価用の行か新しい期間で測った結果を出す所. 2 つ目からの問いでは, 前のモデルと並べて
// 出す

/** 表の 1 行 (名前と, 値と幅と, 値の読み方の注意) */
function ValueRow({ row, first }: { row: ReportRow; first: boolean }) {
  return (
    <tr className="border-t border-line align-baseline">
      <th scope="row" className="py-2 pr-4 text-left font-normal text-ink">
        <span className={first ? 'font-bold' : ''}>{row.name}</span>
        {row.note && <span className="block text-[13px] text-ink-2">{row.note}</span>}
      </th>
      <td className="py-2 whitespace-nowrap text-ink tabular-nums">
        {row.value === null ? (
          <span className="text-[13px] text-ink-3">値なし</span>
        ) : (
          <>
            <span className={first ? 'font-bold' : ''}>{row.value}</span>
            {row.width && (
              <span className="ml-2 text-[13px] text-ink-2 max-sm:ml-0 max-sm:block">
                {row.width}
              </span>
            )}
          </>
        )}
      </td>
    </tr>
  )
}

/** 測った結果 (良くなったかの文, 何行かどの期間で測ったか, 2 つのモデルの入力の列と学習の設定の違い, 同じ行での値, しきい値,
 * 注意の順) */
function ReportView({ report }: { report: Report }) {
  const names = useScreenNames()
  const texts = [...report.guards, ...report.notes]
  return (
    <>
      <div>
        <p
          data-testid="measured-headline"
          className="text-[17px] leading-relaxed font-bold text-ink"
        >
          {report.headline}
        </p>
        {report.detail !== null && <p className="mt-1 text-[15px] text-ink">{report.detail}</p>}
        <p className="mt-1 text-[15px] text-ink-2">{report.lead}</p>
        {[report.inputs, report.settings].map(
          (text) =>
            text !== null && (
              <p key={text} className="mt-1 text-[15px] text-ink-2">
                {text}
              </p>
            ),
        )}
      </div>
      <table className="w-full text-[15px]">
        <thead>
          <tr className="align-baseline text-[13px] text-ink-2">
            <th scope="col" className="pb-1.5 text-left font-normal">
              比べるもの
            </th>
            <th scope="col" className="pb-1.5 text-left font-normal sm:whitespace-nowrap">
              {`${report.metric}（${nameOf(names?.betters, report.better)}）`}
            </th>
          </tr>
        </thead>
        <tbody>
          {report.rows.map((row, index) => (
            <ValueRow key={row.name} row={row} first={index === 0} />
          ))}
        </tbody>
      </table>
      {texts.length > 0 && (
        <ul className="list-disc pl-5 text-[15px] text-ink-2">
          {texts.map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      )}
      <p className="text-[13px] text-ink-3">{report.width}</p>
    </>
  )
}

/**
 * 測っている間に出す文 (1 つ目の問いは, 開いたときに行を取り分けるので, まだ行の数が分からないことがある)
 *
 * @param source - 画面の元の値
 * @param lined - モデルを並べた表をもう出しているか (選び直した後は, 前に測った値を使うので長くは待たない)
 */
function runningText(source: AnswerSource, lined: boolean): string {
  const { compares, period, rows, unit, models } = source
  if (lined) return '答えを求め直しています。'
  const rest = '終わるまで、ほかの欄を書いて待てます。'
  if (models > 1) {
    const all = `作った ${models} 個のモデル${compares ? 'と前のモデル' : ''}`
    const held = rows === null ? nounOf(unit) : ` ${countText(rows, unit)}`
    return `${all}を、評価用に取り分けた${held}で 1 つずつ測っています。モデルが多いと、数分かかることがあります。${rest}`
  }
  if (period) {
    return compares
      ? `前のモデルと新しいモデルを、どちらも学習に使っていない新しい期間で測っています。${rest}`
      : `モデルを、学習に使っていない新しい期間で測っています。${rest}`
  }
  const count = rows === null ? nounOf(unit) : ` ${countText(rows, unit)}`
  const work = compares
    ? `前のモデルと新しいモデルを、評価用に取り分けた${count}で測っています。`
    : rows === null
      ? `モデルが学習に使っていない${nounOf(unit)}を取り分けて、測っています。データが大きいと、1 分ほどかかります。`
      : `モデルを、評価用に取り分けた${count}で測っています。`
  return `${work}${rest}`
}

/** 測った結果 (測っている間, 測り終えたとき, 測れないとき, 前のモデルと比べられないとき) */
export function MeasuredCard({
  source,
  kind,
  measuring,
  onOpenAnswer,
  onOpenProblem,
}: {
  source: AnswerSource
  /** 書きかけの問い方 */
  kind: QuestionKind
  measuring: Measuring
  /** 前の問いの答えと次の問いを決める画面を開く */
  onOpenAnswer: (project: string) => void
  /** この問題のページを開く */
  onOpenProblem: () => void
}) {
  const { measured, starting, failure, retry } = measuring
  if (!isCompared(source)) return null
  const { compares } = source
  const report = measured?.report ?? null
  const reason = failure ?? measured?.reason ?? null
  const separable = failure === null && measured?.separable === true
  const question = askedOf(source)
  const again = source.theme && question && againOf(source.theme, question)
  const retryButton = (
    <button type="button" onClick={retry} disabled={starting} className={SECONDARY}>
      {starting ? '測っています。' : 'もう一度測る'}
    </button>
  )
  return (
    <Card title={compares ? '前のモデルとの比較' : '測った結果'}>
      {source.reverted && <p className="text-[15px] text-ink-2">{revertedOf(source)}</p>}
      {!source.measures ? (
        <div className="text-[15px] text-ink-2">
          <p>{`前のモデルと同じ${nounOf(source.unit)}では比べられません。${source.unmatched}`}</p>
          {again && <AddAgain again={again} onOpenAnswer={onOpenAnswer} />}
        </div>
      ) : report !== null ? (
        <>
          <ReportView report={report} />
          {/* 値の変わった評価用の行を学習に使っていて, 言い切れないとき */}
          {separable && (
            <TakeRowsAgain
              project={source.problem.id}
              unit={source.unit}
              onOpenProblem={onOpenProblem}
            />
          )}
          {/* 前のモデルだけを測れなかったときは, 直した後にここで測り直せる */}
          {!report.compared && <div>{retryButton}</div>}
        </>
      ) : starting ? (
        <p role="status" className="text-[15px] text-ink-2">
          {runningText(source, measuring.lineup !== null)}
        </p>
      ) : reason !== null ? (
        <Alert
          title={
            compares
              ? `前のモデルと同じ${sharedOf(source)}で測れませんでした。`
              : `${groundOf(source)}では測れませんでした。`
          }
        >
          <p>{reason}</p>
          {separable && (
            <TakeRowsAgain
              project={source.problem.id}
              unit={source.unit}
              onOpenProblem={onOpenProblem}
            />
          )}
          {/* 前のモデルとの「どれにするか」は, 比べられなければ言い切れない. ただし, 直せることが無い
              問題では, 推論の結果の判定で答えられる (言い切れない理由が付かない) */}
          {failure === null &&
            !(
              compares &&
              kind === 'choose' &&
              measured !== null &&
              measured.undecided !== null
            ) && (
              <p>
                {separable
                  ? '学習し直さないなら、答えは推論の結果の判定から決めてください。'
                  : '答えは、推論の結果の判定から決めてください。'}
              </p>
            )}
          {/* 学習し直すまでは, 測り直しても同じ理由になる */}
          {!separable && retryButton}
        </Alert>
      ) : null}
    </Card>
  )
}
