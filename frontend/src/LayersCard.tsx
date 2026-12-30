import { CircleCheck } from 'lucide-react'
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'

import { DANGER, Dialog, SECONDARY as CANCEL } from './Dialog'
import { LayersChart } from './LayersChart'
import { LayersRequest } from './LayersForm'
import {
  askedBody,
  clueLabels,
  concludedTables,
  countedText,
  isConcluded,
  isRunning,
  layerIn,
  layerRows,
  layersFormOf,
  leftText,
  metricNamed,
  notesOf,
  pickOfLayers,
  pickedTables,
  tablesFrom,
  unfitOf,
  useBundles,
  useLayers,
  valuelessLayers,
  withLayers,
  withoutItem,
  type AskedLayers,
  type Bundle,
  type GapSide,
  type LayerRow,
  type LayersBody,
  type LayersDraft,
  type LayersForm,
  type LayersItem,
  type LayersState,
  type Unfit,
} from './lib/layers'
import { isMeasured, type AnswerTable } from './lib/numbers'
import { formatTime } from './lib/overview'
import { dataNameOf, type Question, type Theme } from './lib/themes'
import { NumbersTable } from './Numbers'
import { Alert, Card, LINK, SECONDARY } from './ThemeParts'

// 「どうなっているか」の問いの答えの画面で, モデルの層ごとに測り, 使う層を選んで, 答えの根拠に入れる部品. 測るのは
// 裏で続くので, 画面を離れて戻っても続きを出す

const TITLE = 'モデルの層ごとに測る'

/** まだ何も頼んでいない間の説明 (層を測らない問いのほうが多いので, 短くする) */
const SHORT_LEAD =
  'モデルのどの層に、答えの手がかりが残っているかを測って、この答えの根拠にできます。'

/** 測る内容を決めている間と, 頼んだ後の説明 */
const LEAD =
  'モデルは、いくつもの層を順に通して、音声や文を少しずつ別の数の並びに変えていきます。ここでは、1 つの層の値だけから、簡単な計算で答えをどれだけ当てられるかを、層ごとに測ります。よく当てられる層ほど、その答えの手がかりが残っています。'

/** 書きかけと, 答えに添える数の表の, 替えるもの */
interface Changed {
  layers?: LayersDraft
  tables?: AnswerTable[]
}

/** 場所で書いたモデルは, 最後の名前だけを出す */
const shortName = (name: string): string =>
  /^[/~]/.test(name) ? (name.split('/').findLast((part) => part !== '') ?? name) : name

/** 英数字で終わる名前と, 後に続く文の間を空ける */
const spaced = (name: string): string => (/[\w)]$/.test(name) ? `${name} ` : name)

/** 測ったモデルの呼び方 */
function modelName({ asked, result }: LayersItem, bundles: Bundle[]): string {
  const { name, bundle } = asked.model
  if (name !== null) return shortName(name)
  const title = result?.subject.title ?? bundles.find((item) => item.id === bundle)?.name
  return title === undefined ? 'ML-Studio で作ったモデル' : `「${title}」`
}

/** 測定の題 */
const titleOf = (item: LayersItem, bundles: Bundle[]): string =>
  `${spaced(modelName(item, bundles))}の層から「${item.asked.target}」を当てる`

/** 何をどう測ったかの, 短い文の並び (初めの値から変えた設定も出し, 似た測定どうしを見分けられるようにする) */
function settingTexts(theme: Theme, { asked, asked_at }: LayersItem): string[] {
  const { metric, positive, model } = asked
  return [
    `データ: ${dataNameOf(theme, asked.data.source)}`,
    `測り方の項目: ${metricNamed(metric.name)?.metric.label ?? metric.name}`,
    ...(positive === null ? [] : [`見つけたい種類: ${positive}`]),
    ...(model.revision === null ? [] : [`モデルの版: ${model.revision}`]),
    ...(asked.group_column === null ? [] : [`まとまりの列: ${asked.group_column}`]),
    ...(asked.id_column === null ? [] : [`番号の列: ${asked.id_column}`]),
    ...(asked.limit === null ? [] : [`件数の上限: ${asked.limit.toLocaleString('ja-JP')}`]),
    ...(asked.untrained ? [] : ['何も学習していないモデルとは比べない']),
    `頼んだ時刻: ${formatTime(asked_at)}`,
  ]
}

/** 測っている様子の文 */
const STATES: Readonly<Record<LayersState, string>> = {
  waiting: '前に頼んだ測定が終わるのを待っています。',
  gathering: '2 段のうち 1 段目です。データをモデルに通して、層の値を計算しています。',
  reading: '2 段のうち 2 段目です。層の値から答えを当てて、どれだけ当たるかを測っています。',
  stopping: '止めています。計算の区切りまで進むと止まります。',
  done: '測り終えました。',
  stopped: '途中で止めました。もう一度測ると、初めから測ります。',
  failed: '測れませんでした。',
  lost: '結果を出せません。',
  unread: '今は、様子を読めません。',
}

const LOADING =
  '2 段のうち 1 段目です。モデルとデータを読み込んでいます。初めて使う公開のモデルは取り寄せるので、数分かかることがあります。'

/** まだ 1 件も進んでいないか (進みを出しても, 0% のまま動かない) */
const isLoading = ({ state, share }: LayersItem): boolean =>
  state === 'gathering' && (share === null || share === 0)

/** 測っている途中の進み */
function Progress({ item }: { item: LayersItem }) {
  const { state, share, left } = item
  const percent = Math.floor((share ?? 0) * 100)
  const text = `${percent}%${left === null ? '' : `、この段は${leftText(left)}`}`
  const counts = (state === 'gathering' || state === 'reading') && !isLoading(item)
  return (
    <>
      {counts && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[15px] text-ink">
          <div
            role="progressbar"
            aria-label="今の段の進み"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
            aria-valuetext={text}
            className="h-2 min-w-32 flex-1 overflow-hidden rounded-full border border-line bg-surface-2"
          >
            <div className="h-full bg-accent" style={{ width: `${percent}%` }} />
          </div>
          <span className="tabular-nums" aria-hidden>
            {text}
          </span>
        </div>
      )}
      {state !== 'stopping' && (
        <p className="text-[13px] text-ink-2">この画面を閉じても、測り続けます。</p>
      )}
    </>
  )
}

/** 層の名前を並べる (多ければ, 初めの 5 つと残りの数にする) */
const namesText = (names: string[]): string =>
  names.length <= 6
    ? spaced(names.join('、'))
    : `${spaced(names.slice(0, 5).join('、'))}と、ほかの ${names.length - 5} 個の層`

/** 測った項目が, 手がかりがあるかを言える項目か (言えなければ, 中身を見ない答えの値は基準にならない) */
const isTelling = ({ asked }: LayersItem, clues: readonly string[]): boolean =>
  clues.includes(asked.metric.name)

/** 測った結果から言えることの文 (初めの 1 つが見出し) */
function headlines(item: LayersItem, telling: boolean): string[] {
  const rows = layerRows(item)
  const { target } = item.asked
  const best = rows.find((row) => row.best)
  if (best === undefined) return []
  const even = rows.filter((row) => row.even).map((row) => row.name)
  const compared =
    rows.length === 1
      ? []
      : [
          even.length === 0
            ? 'ほかのどの層より、はっきり良い値です。'
            : `ただし、${namesText(even)}とは、差があると言い切れません。`,
        ]
  if (!telling)
    return [
      `この項目の値が一番良いのは、${spaced(best.name)}です。`,
      ...compared,
      `この項目だけでは、層に「${target}」の手がかりがあるかは分かりません。`,
    ]
  // 比べられなかった層があれば, どの層でも言えないとは書かない
  const none = rows.every((row) => row.blind === 'unsure' || row.blind === 'worse')
  return none
    ? [
        `どの層からも、「${target}」を当てられるとは言えません。`,
        `一番良い層（${best.name}）でも、中身を見ない答えより良いとは言い切れません。`,
      ]
    : [`「${target}」を一番よく当てられたのは、${spaced(best.name)}です。`, ...compared]
}

/** 選んだ層を, 中身を見ない答えと比べて言えること */
const BLIND_TEXTS: Readonly<Record<GapSide, (target: string) => string>> = {
  better: (target) =>
    `中身を見ない答えより、はっきり良い値です。この層には、「${target}」の手がかりが残っています。`,
  unsure: (target) =>
    `中身を見ない答えと、差があると言い切れません。この層に「${target}」の手がかりが残っているとは言えません。`,
  worse: (target) =>
    `中身を見ない答えより、はっきり悪い値です。この層から「${target}」は当てられていません。`,
}

/** 選んだ層を, 重みが乱数の同じ層と比べて言えること */
const LEARNED_TEXTS: Readonly<Record<GapSide, string>> = {
  better:
    '何も学習していないモデルの同じ層より、はっきり良い値です。その分は、モデルが学習で身に付けたものです。',
  unsure:
    '何も学習していないモデルの同じ層と、差があると言い切れません。モデルが学習で身に付けたものとは言えません。',
  worse:
    '何も学習していないモデルの同じ層より、はっきり悪い値です。モデルが学習で身に付けたものとは言えません。',
}

/** 手がかりがあるかを言えない項目で測ったときに, 選んだ層について書く文 */
function cluelessTexts({ metric, target }: AskedLayers, clues: readonly string[]): string[] {
  const named = metricNamed(metric.name)
  const others = named === null ? '' : clueLabels(named.form, clues)
  return [
    `この項目だけでは、この層に「${target}」の手がかりがあるかも、モデルが学習で身に付けたものかも分かりません。${others === '' ? '' : `${others}でも測って確かめてください。`}`,
    ...(named?.metric.weak === undefined
      ? []
      : [`${named.metric.weak}項目なので、この値だけで層を選ぶのは確かではありません。`]),
  ]
}

/** 選んだ層について言えることの文 */
function pickTexts(
  row: LayerRow,
  best: string,
  { asked, result }: LayersItem,
  clues: readonly string[],
): string[] {
  const place = row.best
    ? []
    : [
        row.even
          ? `一番良い層（${best}）と、差があると言い切れません。`
          : `一番良い層（${best}）より、はっきり悪い値です。`,
      ]
  if (!clues.includes(asked.metric.name)) return [...place, ...cluelessTexts(asked, clues)]
  const blind =
    row.blind === null
      ? '中身を見ない答えとは、比べられませんでした。'
      : BLIND_TEXTS[row.blind](asked.target)
  const learned =
    row.learned !== null
      ? LEARNED_TEXTS[row.learned]
      : result?.untrained
        ? '何も学習していないモデルの同じ層とは、比べられませんでした。'
        : '何も学習していないモデルとは比べていないので、学習で身に付けたものかは分かりません。'
  return [...place, blind, learned]
}

/** 測り終えた結果. 図で層を選び, 選んだ層の表を答えに入れる */
function ResultView({
  item,
  clues,
  note,
  picked,
  held,
  others,
  fits,
  onPick,
  onPut,
}: {
  item: LayersItem
  /** 手がかりがあるかを言える項目の名前 */
  clues: readonly string[]
  /** 答えに入ったことの文の識別子 (答えに入れたら focus を移す) */
  note: string
  picked: string | null
  /** この測定の表が, 答えに入っているか */
  held: boolean
  /** ほかの測定の表が, 答えに入っているか */
  others: boolean
  /** 答えに入っている表が, 今の結果と同じか */
  fits: boolean
  onPick: (name: string) => void
  onPut: () => void
}) {
  const id = useId()
  const rows = layerRows(item)
  const { result } = item
  const telling = isTelling(item, clues)
  const best = rows.find((row) => row.best)
  const chosen = rows.find((row) => row.name === picked)
  if (result === null) return null
  const [title, ...texts] = headlines(item, telling)
  const valueless = rows.length === 0 ? [] : valuelessLayers(result)
  const notes = notesOf(item)
  return (
    <>
      {title !== undefined && (
        <div data-testid="layers-headline">
          <p className="text-[17px] leading-relaxed font-bold text-ink">{title}</p>
          {texts.map((text) => (
            <p key={text} className="text-[15px] text-ink">
              {text}
            </p>
          ))}
        </div>
      )}
      <div className="text-[13px] text-ink-2">
        <p>{countedText(result)}</p>
        {valueless.length > 0 && (
          <p>
            {`値を求められなかった層が ${valueless.length} 個あります（${namesText(valueless).trimEnd()}）。図と、選べる層には入れていません。`}
          </p>
        )}
      </div>
      {rows.length > 0 && (
        <LayersChart item={item} rows={rows} telling={telling} picked={picked} onPick={onPick} />
      )}
      {best !== undefined && chosen !== undefined && (
        <div className="flex min-w-0 flex-col items-start gap-2 rounded-lg border border-line bg-surface px-4 py-3">
          <div role="status" data-testid="layers-picked" className="text-[15px]">
            <p className="font-bold text-ink">{`選んでいる層: ${chosen.name}`}</p>
            <ul className="mt-1 list-disc pl-5 text-ink">
              {pickTexts(chosen, best.name, item, clues).map((text) => (
                <li key={text}>{text}</li>
              ))}
            </ul>
            {held && fits && (
              <p
                id={note}
                tabIndex={-1}
                className="mt-2 flex items-start gap-1.5 text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
              >
                <CircleCheck size={17} className="mt-1 shrink-0 text-good-text" aria-hidden />
                {`${spaced(chosen.name)}を選んだ表が、答えに入っています。ここで選び直すと、答えの表も替わります。`}
              </p>
            )}
          </div>
          {!held && (
            <>
              <button
                type="button"
                aria-describedby={`${id}-put`}
                onClick={onPut}
                className={SECONDARY}
              >
                この層を答えに入れる
              </button>
              <p id={`${id}-put`} className="text-[13px] text-ink-2">
                {others
                  ? '今の答えに入っている、別の測定の表と入れ替わります。1 つの答えに入れられる測定は 1 つです。'
                  : '層ごとの値と、選んだ層が、答えの根拠として残ります。次の問いでモデルを作るときに、この層を使えます。'}
              </p>
            </>
          )}
        </div>
      )}
      {notes.length > 0 && (
        <div className="text-[15px]">
          <p className="font-bold text-ink">この結果を読むときの注意</p>
          <ul className="mt-1 list-disc pl-5 text-ink-2">
            {notes.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </div>
      )}
      {item.tables.length > 0 && (
        <details className="min-w-0">
          <summary className="cursor-pointer text-[15px] text-ink">数の表で見る</summary>
          <div className="mt-3 flex min-w-0 flex-col gap-4">
            {pickedTables(item, picked ?? '').map((table, index) => (
              <NumbersTable key={index} numbers={table} />
            ))}
          </div>
        </details>
      )}
    </>
  )
}

/** 頼んだ測定 1 つ (様子, 進み, 結果と, できる操作) */
function ItemView({
  item,
  theme,
  bundles,
  clues,
  anchor,
  unfolded,
  reused,
  busy,
  refused,
  onAct,
  onReload,
  children,
}: {
  item: LayersItem
  theme: Theme
  bundles: Bundle[]
  /** 手がかりがあるかを言える項目の名前 */
  clues: readonly string[]
  /** focus を移す先の識別子 */
  anchor: string
  /** 開くか閉じるかを使う人が選ぶまで, 結果を開いておくか */
  unfolded: boolean
  /** 前に測った結果を, そのまま使ったか */
  reused: boolean
  /** 操作の返事を待っているか */
  busy: boolean
  /** 操作を断られた理由 (無ければ null) */
  refused: string | null
  onAct: (action: 'stop' | 'again' | 'edit' | 'remove') => void
  onReload: () => void
  /** 結果 */
  children: ReactNode
}) {
  const id = useId()
  const { state, reason } = item
  const running = isRunning(item)
  const [chosen, setChosen] = useState<boolean | null>(null)
  const opened = chosen ?? unfolded
  const [headline] = headlines(item, isTelling(item, clues))
  const button = (label: string, act: () => void) => (
    <button
      type="button"
      aria-describedby={`${id}-title`}
      aria-disabled={busy}
      onClick={() => !busy && act()}
      className={`text-[15px] ${LINK} aria-disabled:cursor-progress aria-disabled:opacity-70`}
    >
      {label}
    </button>
  )
  return (
    <li
      data-testid="layers-item"
      data-state={state}
      className="flex min-w-0 flex-col gap-3 rounded-lg border border-line bg-bg px-4 py-3"
    >
      <div>
        <p
          id={anchor}
          tabIndex={-1}
          className="text-[17px] font-bold wrap-anywhere text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        >
          <span id={`${id}-title`}>{titleOf(item, bundles)}</span>
        </p>
        <ul className="flex flex-wrap gap-x-4 text-[13px] text-ink-2">
          {settingTexts(theme, item).map((text) => (
            <li key={text} className="min-w-0 wrap-anywhere">
              {text}
            </li>
          ))}
        </ul>
      </div>
      {/* 様子が替わったときに読み上げるように, 枠はいつも置く. 進みの割合は, 何度も読み上げないように入れない */}
      <div role="status" className="text-[15px] text-ink">
        <p className={state === 'failed' || state === 'lost' ? 'font-bold' : ''}>
          {isLoading(item) ? LOADING : STATES[state]}
          {reused && ' 前と同じ内容だったので、前に測った結果をそのまま使います。'}
        </p>
        {reason !== null && <p className="break-words whitespace-pre-line">{reason}</p>}
      </div>
      {running && <Progress item={item} />}
      {state === 'done' && item.result !== null && (
        <details
          open={opened}
          onToggle={({ target, currentTarget }) => {
            // 自動で開け閉めしたときにも届くので, 使う人が変えたときだけ覚える (中にある表の開け閉めも届く)
            if (target === currentTarget && currentTarget.open !== opened)
              setChosen(currentTarget.open)
          }}
          className="min-w-0"
        >
          <summary className="cursor-pointer text-[15px] font-bold text-ink">
            {opened || headline === undefined ? '結果' : `結果: ${headline}`}
          </summary>
          <div className="mt-3 flex min-w-0 flex-col gap-4">{children}</div>
        </details>
      )}
      {refused !== null && (
        <Alert tone="bad" title="できませんでした。">
          <p className="break-words">{refused}</p>
        </Alert>
      )}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        {running && state !== 'stopping' && button('測るのを止める', () => onAct('stop'))}
        {state === 'unread' && button('もう一度読む', onReload)}
        {!running && state !== 'unread' && (
          <>
            {button('もう一度測る', () => onAct('again'))}
            {button('設定を直して測る', () => onAct('edit'))}
            {button('この測定を消す', () => onAct('remove'))}
          </>
        )}
      </div>
    </li>
  )
}

/** 測定を消す前の確かめに書く, 答えに入れた表がどうなるかの文 */
function removalTexts(question: Question, tables: AnswerTable[], id: string): string[] {
  const mine = tablesFrom(tables, id)
  const past = concludedTables(question, id)
  const kept = layerIn(tablesFrom(withoutItem(question, tables, id), id))
  // 書きかけに残る層のほかに, 前に確定した答えで選んでいた層
  const others = [...new Set(past.map(layerIn))].filter((name) => name !== null && name !== kept)
  return [
    ...(mine.length === 0 || isConcluded(question, id, mine)
      ? []
      : [
          `${kept === null ? '書きかけの答えに入れた表が外れます。' : `書きかけの答えに入れた表が、前に確定した答えの表（${kept}）に戻ります。`}答えに書いた文は替わらないので、消した後に読み直してください。`,
        ]),
    ...(past.length === 0
      ? []
      : [
          '確定した答えに入っている表は、消えずに残ります。ただし、同じ内容で測り直すまで、層を選び直せません。',
        ]),
    ...(kept === null || others.length === 0
      ? []
      : [`前に確定した別の答えで選んだ層（${others.join('、')}）にも、測り直すまで戻せません。`]),
  ]
}

/** 答えに入れた表を, このままでは確定できないことの題と文 */
const UNFIT_TEXTS: Readonly<Record<Unfit, readonly [title: string, text: string]>> = {
  changed: [
    '答えに入れた表が、今の結果と違います。',
    '答えに入れた後に測り直されたか、測ったモデルが作り直されています。下の結果を読み直してから、付け直してください。付け直すまで、この答えは確定できません。',
  ],
  unfinished: [
    '答えに入れた表の、元の結果が今はありません。',
    'もう一度測って、測り終えてから付け直すか、表を答えから外してください。このままでは、この答えを確定できません。',
  ],
  missing: [
    '答えに入れた表の元の測定が、この問いにありません。',
    '測定が消されています。同じ内容でもう一度測るか、表を答えから外してください。このままでは、この答えを確定できません。',
  ],
}

/** 測った表が今の結果と合わずに確定できなかったときの, 測った所へ戻るボタン */
export function BackToLayers({ id }: { id: string }) {
  return (
    <button
      type="button"
      onClick={() => {
        const card = document.getElementById(id)
        card?.focus({ preventScroll: true })
        card?.scrollIntoView?.({ block: 'start' })
      }}
      className={SECONDARY}
    >
      層ごとに測った結果を見直す
    </button>
  )
}

/**
 * モデルの層ごとに測り, 使う層を選んで, 答えの根拠に入れる欄
 *
 * @param id - 測った結果を見直してもらうときに, focus を移す先の識別子
 * @param theme - テーマ
 * @param question - 答える問い (「どうなっているか」だけ)
 * @param draft - 層ごとの測定についての書きかけ
 * @param tables - 答えに添える数の表
 * @param sending - 答えを送っているか
 * @param nested - 問いのカードの中に置くか (見出しの付いた囲みにせず, 小さい見出しを付ける)
 * @param onChange - 書きかけと, 答えに添える数の表を替える
 */
export function LayersCard({
  id,
  theme,
  question,
  draft,
  tables,
  sending,
  nested,
  onChange,
}: {
  id: string
  theme: Theme
  question: Question
  draft: LayersDraft
  tables: AnswerTable[]
  sending: boolean
  nested: boolean
  onChange: (value: Changed) => void
}) {
  const { items, clues, failure, reload, start, stop, remove } = useLayers(
    theme.id,
    question.id,
    sending,
  )
  // 返事を待つ間にも答えの欄は書けるので, 返事の後に書きかけを替えるときは, 今の値に重ねる. 画面を離れた後は替えない
  const latest = useRef<{ draft: LayersDraft; tables: AnswerTable[]; onChange: typeof onChange }>(
    null,
  )
  useLayoutEffect(() => {
    latest.current = { draft, tables, onChange }
  })
  useEffect(
    () => () => {
      latest.current = null
    },
    [],
  )
  const changeDraft = useCallback((value: Partial<LayersDraft>) => {
    const now = latest.current
    now?.onChange({ layers: { ...now.draft, ...value } })
  }, [])
  const changeForm = (value: Partial<LayersForm>) => {
    const now = latest.current
    if (now !== null) changeDraft({ form: { ...now.draft.form, ...value } })
  }
  const opener = useRef<HTMLButtonElement>(null)
  const [starting, setStarting] = useState(false)
  // 測り始められなかった理由と, 測定ごとの, 操作を断られた理由
  const [unstarted, setUnstarted] = useState<string | null>(null)
  const [refused, setRefused] = useState<{ id: string; message: string } | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  // 頼んだら, 前に測った結果がすぐに返った測定
  const [reused, setReused] = useState<string | null>(null)
  const [removing, setRemoving] = useState<LayersItem | null>(null)
  const names = useBundles(
    items?.some((item) => item.asked.model.bundle !== null && item.result === null) === true,
  )
  const bundles = names?.ok === true ? names.body : []
  const anchorOf = (key: string) => `${id}-${key}`
  const noteOf = (key: string) => `${id}-${key}-held`
  // 次に focus を移す先 (押したボタンが消えて, focus が失われないように). 返事を待った後の描き直しは遅れることがある
  // ので, 描き直すたびに探し, 見つかったら移す
  const wanted = useRef<(() => HTMLElement | null) | null>(null)
  const [, redraw] = useState(0)
  useLayoutEffect(() => {
    const found = wanted.current?.() ?? null
    if (found === null) return
    wanted.current = null
    found.focus({ preventScroll: true })
    found.scrollIntoView?.({ block: 'nearest' })
  })
  const focusOn = (find: () => HTMLElement | null) => {
    wanted.current = find
    redraw((count) => count + 1)
  }
  const focusItem = (key: string) => focusOn(() => document.getElementById(anchorOf(key)))
  const open = (value: Partial<LayersDraft> = {}) => {
    setUnstarted(null)
    changeDraft({ opened: true, ...value })
    focusOn(
      () =>
        document
          .getElementById(id)
          ?.querySelector<HTMLElement>('[data-testid="layers-form"] input:checked') ?? null,
    )
  }
  const begin = async (body: LayersBody) => {
    setStarting(true)
    setUnstarted(null)
    const reply = await start(body)
    setStarting(false)
    if (!reply.ok) {
      setUnstarted(reply.message)
      return
    }
    const added = reply.body.items.at(-1)
    changeDraft({ opened: false })
    setReused(added?.state === 'done' ? added.id : null)
    if (added !== undefined) focusItem(added.id)
  }
  /** 測定への操作を送り, 断られたら理由をその測定の所に出す */
  const act = async (item: LayersItem, send: () => ReturnType<typeof stop>) => {
    setBusy(item.id)
    setRefused(null)
    const reply = await send()
    setBusy(null)
    if (reply.ok) return reply.body.items
    setRefused({ id: item.id, message: reply.message })
    // 見ている間に様子が変わっていたために断られたのかもしれない
    reload()
    return null
  }
  const again = async (item: LayersItem) => {
    const now = await act(item, () => start(askedBody(item.asked)))
    const added = now?.at(-1)
    if (added === undefined) return
    setReused(added.state === 'done' ? added.id : null)
    focusItem(added.id)
  }
  const halt = async (item: LayersItem) => {
    if ((await act(item, () => stop(item.id))) !== null) focusItem(item.id)
  }
  const isHeld = (key: string) => tablesFrom(tables, key).length > 0
  const drop = async (item: LayersItem) => {
    setRemoving(null)
    if ((await act(item, () => remove(item.id))) === null) return
    const now = latest.current
    if (now === null) return
    const { [item.id]: _, ...picks } = now.draft.picks
    const left = withoutItem(question, now.tables, item.id)
    now.onChange({
      layers: { ...now.draft, picks },
      ...(left === now.tables ? {} : { tables: left }),
    })
    focusOn(() => opener.current ?? document.getElementById(id))
  }
  const put = (item: LayersItem, name: string) =>
    onChange({
      layers: { ...draft, picks: { ...draft.picks, [item.id]: name } },
      tables: withLayers(tables, pickedTables(item, name)),
    })
  const pick = (item: LayersItem, name: string) => {
    if (isHeld(item.id)) put(item, name)
    else changeDraft({ picks: { ...draft.picks, [item.id]: name } })
  }

  const unfit = items === null ? null : unfitOf(question, tables, items)
  const unfitItem = items?.find((item) => item.id === unfit?.id)
  const shown = items?.toReversed() ?? []
  // 結果は, 答えに入れたものと, 一番新しく測り終えたものだけを開いておく
  const newest = shown.find((item) => item.state === 'done')
  const lead = draft.opened || shown.length > 0 ? LEAD : SHORT_LEAD
  const body = (
    <>
      {unfit !== null && (
        <Alert title={UNFIT_TEXTS[unfit.why][0]}>
          <p>{UNFIT_TEXTS[unfit.why][1]}</p>
          {unfit.why === 'changed' && unfitItem !== undefined ? (
            <button
              type="button"
              onClick={() => {
                const name = pickOfLayers(unfitItem, tables, draft)
                if (name !== null) put(unfitItem, name)
                focusItem(unfitItem.id)
              }}
              className={SECONDARY}
            >
              今の結果の表に付け直す
            </button>
          ) : (
            <button
              type="button"
              onClick={() => {
                onChange({ tables: withLayers(tables, []) })
                focusOn(() => document.getElementById(id))
              }}
              className={SECONDARY}
            >
              表を答えから外す
            </button>
          )}
        </Alert>
      )}
      {failure !== null && (
        <Alert title="層ごとの測定の様子を読めませんでした。">
          <p className="break-words">{failure}</p>
          <button
            type="button"
            onClick={() => {
              reload()
              focusOn(() => document.getElementById(id))
            }}
            className={SECONDARY}
          >
            もう一度読む
          </button>
        </Alert>
      )}
      {items === null && failure === null && (
        <p role="status" className="text-[15px] text-ink-2">
          前に頼んだ測定があるかを確かめています。
        </p>
      )}
      {draft.opened ? (
        <LayersRequest
          theme={theme}
          items={items ?? []}
          clues={clues}
          value={draft.form}
          starting={starting}
          failure={unstarted}
          onChange={changeForm}
          onStart={(sent) => void begin(sent)}
          onCancel={() => {
            changeDraft({ opened: false })
            focusOn(() => opener.current)
          }}
        />
      ) : (
        <div>
          <button ref={opener} type="button" onClick={() => open()} className={SECONDARY}>
            {shown.length === 0 ? '測る内容を決める' : 'ほかの内容でも測る'}
          </button>
        </div>
      )}
      {shown.length > 0 && (
        <ul aria-label="頼んだ測定" className="flex min-w-0 flex-col gap-4">
          {shown.map((item) => {
            const held = isHeld(item.id)
            const picked = pickOfLayers(item, tables, draft)
            return (
              <ItemView
                key={item.id}
                item={item}
                theme={theme}
                bundles={bundles}
                clues={clues}
                anchor={anchorOf(item.id)}
                unfolded={held || item === newest}
                reused={reused === item.id}
                busy={busy === item.id}
                refused={refused?.id === item.id ? refused.message : null}
                onAct={(action) => {
                  if (action === 'stop') void halt(item)
                  else if (action === 'again') void again(item)
                  else if (action === 'edit') open({ form: layersFormOf(item.asked) })
                  // 測り終えた結果と, 答えの表が替わるか外れるものは, 確かめてから消す
                  else if (
                    item.state === 'done' ||
                    withoutItem(question, tables, item.id) !== tables
                  )
                    setRemoving(item)
                  else void drop(item)
                }}
                onReload={() => {
                  reload()
                  focusItem(item.id)
                }}
              >
                <ResultView
                  item={item}
                  clues={clues}
                  note={noteOf(item.id)}
                  picked={picked}
                  held={held}
                  others={!held && tables.some(isMeasured)}
                  fits={unfit?.id !== item.id}
                  onPick={(name) => pick(item, name)}
                  onPut={() => {
                    if (picked === null) return
                    put(item, picked)
                    focusOn(() => document.getElementById(noteOf(item.id)))
                  }}
                />
              </ItemView>
            )
          })}
        </ul>
      )}
      {removing !== null && (
        <Dialog
          title="この測定を消しますか"
          testId="delete-layers"
          onCancel={() => setRemoving(null)}
          buttons={
            <>
              <button type="button" onClick={() => setRemoving(null)} className={CANCEL} autoFocus>
                やめる
              </button>
              <button type="button" onClick={() => void drop(removing)} className={DANGER}>
                消す
              </button>
            </>
          }
        >
          <p className="break-words">
            {removing.state === 'done'
              ? `「${titleOf(removing, bundles)}」の結果が消えます。元に戻せません。もう一度見るには、測り直します。`
              : `「${titleOf(removing, bundles)}」の測定を消します。元に戻せません。`}
          </p>
          {removalTexts(question, tables, removing.id).map((text) => (
            <p key={text}>{text}</p>
          ))}
        </Dialog>
      )}
    </>
  )
  return (
    <div
      id={id}
      tabIndex={-1}
      data-testid="layers-card"
      // 答えの欄と同じ form の中にあるので, 書いている途中の Enter で答えを確定しないようにする
      onKeyDown={(event) => {
        if (event.key === 'Enter' && event.target instanceof HTMLInputElement)
          event.preventDefault()
      }}
      className="min-w-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
    >
      {nested ? (
        <section aria-labelledby={`${id}-title`} className="flex min-w-0 flex-col gap-3">
          <div>
            <h4 id={`${id}-title`} className="text-[15px] font-bold text-ink">
              {TITLE}
            </h4>
            <p className="text-[13px] text-ink-2">{lead}</p>
          </div>
          {body}
        </section>
      ) : (
        <Card title={TITLE} lead={lead}>
          {body}
        </Card>
      )}
    </div>
  )
}
