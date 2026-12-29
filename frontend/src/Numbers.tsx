import { Plus, Trash2 } from 'lucide-react'
import { Fragment, useId, useLayoutEffect, useRef, useState } from 'react'
import type { ClipboardEvent } from 'react'

import { nameOf, useScreenNames } from './lib/names'
import {
  EMPTY_LINE,
  EMPTY_NUMBERS,
  LINE_KEYS,
  LINE_LABELS,
  isBlankLine,
  isMeasured,
  isTableText,
  joinPasted,
  numbersErrors,
  readPasted,
  type AnswerTable,
  type NumberLine,
  type NumbersForm,
  type Pasted,
  type PremiseTables,
} from './lib/numbers'
import type { LayerModel, LayerSource, MeasuredTable, Numbers } from './lib/themes'
import { Field, FieldError, LINK, SECONDARY, TextArea, TextInput } from './ThemeParts'

// 答えの根拠にする数の表. 見せる表と書く欄を, 答えと次の問いを決める画面と, テーマの画面で使う. ML-Studio が
// 測った表は, 答えを書く画面でも見せるだけにする

/** 数を, 書いたとおりの桁まで 3 桁ごとに区切って出す (とても小さい数は, 0 に見えないように 1e-25 の形で出す) */
const shown = (value: number) =>
  value !== 0 && Math.abs(value) < 1e-6
    ? String(value)
    : (value || 0).toLocaleString('ja-JP', { maximumFractionDigits: 20 })

/** 書いていない欄 */
const NONE = <span className="text-[13px] text-ink-3">なし</span>

/** 測ったモデルの呼び方 (公開のモデルは, 後で同じ重みを読めるように, 版と変更の番号も出す) */
function modelText({ name, revision, commit, bundle, title }: LayerModel): string {
  if (name === null) return `推論パッケージ「${title ?? bundle}」`
  const parts = [
    ...(revision === null ? [] : [revision]),
    ...(commit === null ? [] : [`配布元の変更の番号 ${commit.slice(0, 7)}`]),
  ]
  return parts.length === 0 ? name : `${name}（${parts.join('、')}）`
}

/** 層ごとに測った表の, 何を測って, どの層を選んだか (選ぶ層の無い, 比べる相手の表では何も出さない) */
function LayerDetails({ source }: { source: LayerSource }) {
  const { model, data, target, best, even, layer } = source
  if (layer === null) return null
  return (
    <>
      <li>{`測ったモデル: ${modelText(model)}`}</li>
      <li>{`測ったデータ: ${data.source}`}</li>
      <li>{`読み取った答えの列: ${target}`}</li>
      {best !== null && <li>{`一番良い層: ${best}`}</li>}
      {even.length > 0 && <li>{`一番良い層と、差があると言い切れない層: ${even.join('、')}`}</li>}
      <li className="font-medium text-ink">{`選んだ層: ${layer.name}`}</li>
    </>
  )
}

/** 数の表 (幅と件数の列は, 書いた行があるときだけ出す) */
export function NumbersTable({ numbers }: { numbers: Numbers }) {
  const names = useScreenNames()
  const { what, how, origin, unit, counted, measured_on: measuredOn, rows, source } = numbers
  const ranged = rows.some((row) => row.low !== null)
  const sized = rows.some((row) => row.count !== null)
  const head = 'pb-1.5 pr-4 font-normal'
  const cell = 'py-1.5 pr-4 text-right tabular-nums'
  return (
    <div data-testid="numbers-table" className="min-w-0 text-[15px]">
      <table className="max-w-full">
        <caption className="pb-1.5 text-left font-bold break-words text-ink">{what}</caption>
        <thead>
          <tr className="align-baseline text-[13px] text-ink-2">
            <th scope="col" className={`${head} text-left`}>
              名前
            </th>
            <th scope="col" className={`${head} text-right`}>
              {unit === null ? '値' : `値（${unit}）`}
            </th>
            {ranged && (
              <th scope="col" className={`${head} text-right`}>
                幅（下〜上）
              </th>
            )}
            {sized && (
              <th scope="col" className={`${head} text-right`}>
                件数
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            // 前に残した記録には, 同じ名前の行があるかもしれない
            <tr key={index} className="border-t border-line align-baseline text-ink">
              <th scope="row" className="py-1.5 pr-4 text-left font-normal break-words">
                {row.name}
              </th>
              <td className={cell}>{shown(row.value)}</td>
              {ranged && (
                <td className={cell}>
                  {row.low === null || row.high === null
                    ? NONE
                    : `${shown(row.low)}〜${shown(row.high)}`}
                </td>
              )}
              {sized && <td className={cell}>{row.count === null ? NONE : shown(row.count)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
      <ul className="mt-1.5 text-[13px] break-words text-ink-2">
        <li className="whitespace-pre-line">{`測り方: ${how}`}</li>
        {counted !== null && <li>{`件数の数え方: ${counted}`}</li>}
        {measuredOn !== null && <li>{`測った日: ${measuredOn}`}</li>}
        {source !== null && <LayerDetails source={source} />}
        <li>{nameOf(names?.number_origins, origin)}</li>
      </ul>
    </div>
  )
}

/** 前提の問いの答えと数の表 (次の問いに答えるときに, 元にした数を見ながら書けるようにする) */
export function PremiseTablesView({ items }: { items: PremiseTables[] }) {
  return items.map((item) => (
    <div key={item.id} data-testid="premise-tables" className="flex min-w-0 flex-col gap-3">
      <p className="text-[15px] break-words whitespace-pre-line text-ink">
        {`${item.name}の答え: ${item.answer}`}
      </p>
      {item.tables.map((numbers, index) => (
        <NumbersTable key={index} numbers={numbers} />
      ))}
    </div>
  ))
}

/** 行の欄の幅 */
const WIDTHS: Readonly<Record<keyof NumberLine, string>> = {
  name: 'w-48',
  value: 'w-28',
  low: 'w-24',
  high: 'w-24',
  count: 'w-24',
}

/** 貼り付けた行を読んだ後の知らせ (読めなかった行は, 欄に残した上で理由を出す) */
function PastedNotice({ pasted }: { pasted: Pasted }) {
  const { rows, headings, assumed, refused, unread } = pasted
  if (refused !== null)
    return (
      <p className="font-medium break-words text-critical-text">
        {`1 行も足していません。${refused}直してからもう一度足してください。`}
      </p>
    )
  return (
    <>
      <p>
        {rows.length === 0
          ? '表に足せる行がありませんでした。'
          : `${rows.length} 行を表に足しました。`}
      </p>
      {headings.length > 0 && (
        <p className="break-words">
          {`${headings.map((heading) => `「${heading}」`).join('と')}は、見出しと見て飛ばしました。`}
        </p>
      )}
      {assumed.length > 0 && (
        <p className="font-medium text-ink">
          {`見出しが無いので、${assumed.map((key) => `${LINE_KEYS.indexOf(key) + 1} 列目を${LINE_LABELS[key]}`).join('、')}として読みました。違っていたら、表の行を直してください。`}
        </p>
      )}
      {unread.length > 0 && (
        <>
          <p className="font-medium text-critical-text">
            {`読めなかった行が ${unread.length} 行あります。上の欄に残したので、直してからもう一度足してください。`}
          </p>
          <ul className="list-disc pl-5">
            {unread.map((item, index) => (
              <li key={index} className="break-words">{`「${item.raw}」: ${item.reason}`}</li>
            ))}
          </ul>
        </>
      )}
    </>
  )
}

/** 行の欄に書くことの説明 */
const LINES_HINT =
  '1 行に、名前と値を 1 つずつ書いてください。下と上は、値が動きうる範囲です（信頼区間や、最小と最大など）。件数は、その値を出すのに使った数です。下、上、件数は、分からなければ空のままにできます。'

/** 数の表の行の欄 (1 行ずつ足す, 直す, 消す) */
function LinesField({
  form,
  errors,
  onChange,
  onPasteTable,
}: {
  form: NumbersForm
  errors: ReturnType<typeof numbersErrors>
  onChange: (rows: NumberLine[]) => void
  /** 名前の欄に, 何行かの表を貼り付けた */
  onPasteTable: (text: string) => void
}) {
  const id = useId()
  const { rows } = form
  const table = useRef<HTMLTableElement>(null)
  // 行を足すか消した後に focus を移す先 (消したボタンと一緒に focus が失われ, キーボードで続けられなくなるため)
  const focus = useRef<{ row: number; on: 'input' | 'button' } | null>(null)
  useLayoutEffect(() => {
    const next = focus.current
    if (next === null) return
    focus.current = null
    const row = table.current?.querySelectorAll('tbody tr[data-line]')[next.row]
    row?.querySelector<HTMLElement>(next.on)?.focus()
  }, [rows.length])
  const paste = (event: ClipboardEvent<HTMLInputElement>) => {
    const text = event.clipboardData.getData('text')
    // 1 つの欄の中身は, そのまま欄に入れる
    if (!isTableText(text)) return
    event.preventDefault()
    onPasteTable(text)
  }
  const remove = (at: number) => {
    // 最後の 1 行は, 欄を残して中身だけを消す
    if (rows.length === 1) {
      onChange([EMPTY_LINE])
      return
    }
    focus.current = { row: Math.min(at, rows.length - 2), on: 'button' }
    onChange(rows.filter((_, index) => index !== at))
  }
  return (
    <fieldset
      className="flex min-w-0 flex-col items-start gap-2"
      aria-describedby={errors?.rows ? `${id}-hint ${id}-rows` : `${id}-hint`}
    >
      <legend className="mb-1.5 text-[15px] font-bold text-ink">数</legend>
      <p id={`${id}-hint`} className="text-[13px] text-ink-2">
        {LINES_HINT}
      </p>
      <div className="max-w-full overflow-x-auto pb-1">
        <table ref={table} className="border-separate border-spacing-x-1.5 border-spacing-y-1">
          <thead>
            <tr className="text-left text-[13px] text-ink-2">
              {LINE_KEYS.map((key) => (
                <th key={key} scope="col" className="font-normal">
                  {LINE_LABELS[key]}
                </th>
              ))}
              <td />
            </tr>
          </thead>
          <tbody>
            {rows.map((line, at) => {
              const error = errors?.lines[at]
              return (
                <Fragment key={at}>
                  <tr data-line>
                    {LINE_KEYS.map((key) => (
                      <td key={key}>
                        <TextInput
                          aria-label={`${at + 1} 行目の${LINE_LABELS[key]}`}
                          aria-invalid={error?.key === key ? true : undefined}
                          aria-describedby={error?.key === key ? `${id}-${at}` : undefined}
                          inputMode={key === 'name' ? undefined : 'decimal'}
                          value={line[key]}
                          onPaste={key === 'name' ? paste : undefined}
                          onChange={(event) =>
                            onChange(
                              rows.map((old, index) =>
                                index === at ? { ...old, [key]: event.target.value } : old,
                              ),
                            )
                          }
                          className={WIDTHS[key]}
                        />
                      </td>
                    ))}
                    <td>
                      <button
                        type="button"
                        aria-label={`${at + 1} 行目を消す`}
                        title="消す"
                        onClick={() => remove(at)}
                        className={`p-2 text-ink-2 hover:text-ink ${LINK}`}
                      >
                        <Trash2 size={17} aria-hidden />
                      </button>
                    </td>
                  </tr>
                  {error !== undefined && (
                    <tr>
                      <td colSpan={LINE_KEYS.length + 1}>
                        <FieldError id={`${id}-${at}`}>{error.text}</FieldError>
                      </td>
                    </tr>
                  )}
                </Fragment>
              )
            })}
          </tbody>
        </table>
      </div>
      {errors?.rows && <FieldError id={`${id}-rows`}>{errors.rows}</FieldError>}
      <button
        type="button"
        onClick={() => {
          focus.current = { row: rows.length, on: 'input' }
          onChange([...rows, EMPTY_LINE])
        }}
        className={SECONDARY}
      >
        <Plus size={16} aria-hidden />
        行を足す
      </button>
    </fieldset>
  )
}

/** 数の表の 1 つの欄 */
function NumbersField({
  legend,
  form,
  checked,
  onChange,
  onRemove,
}: {
  legend: string
  form: NumbersForm
  /** 足りない所を出すか (一度確定しようとした後) */
  checked: boolean
  onChange: (form: NumbersForm) => void
  onRemove: () => void
}) {
  const errors = checked ? numbersErrors(form) : null
  const [pasted, setPasted] = useState<Pasted | null>(null)
  const change = (value: Partial<NumbersForm>) => onChange({ ...form, ...value })
  /** 貼り付けた文を行に足す (読めなかった行は, 貼り付ける欄に残す) */
  const read = (text: string, kept: string) => {
    const found = readPasted(text)
    setPasted(found)
    change({
      rows:
        found.rows.length === 0
          ? form.rows
          : [...form.rows.filter((line) => !isBlankLine(line)), ...found.rows],
      pasted: joinPasted(kept, found.left),
    })
  }
  return (
    <fieldset
      data-testid="numbers-field"
      // 表計算ソフトのつもりで Enter を押したときに, 途中の表で答えを確定しないようにする
      onKeyDown={(event) => {
        if (event.key === 'Enter' && event.target instanceof HTMLInputElement)
          event.preventDefault()
      }}
      className="flex w-full min-w-0 flex-col gap-4 rounded-lg border border-line bg-bg px-4 py-3"
    >
      <legend className="px-1 text-[15px] font-bold text-ink">{legend}</legend>
      <Field
        label="何の数か"
        hint="表の題になります。例: 8 月の店ごとの売り切れの回数"
        error={errors?.what}
      >
        {(props) => (
          <TextInput
            {...props}
            value={form.what}
            onChange={(event) => change({ what: event.target.value })}
            className="w-full"
          />
        )}
      </Field>
      <Field
        label="どうやって測ったか"
        hint="どのデータを、どう数えたか計算したかです。後で同じ数を出し直せるように書いてください。例: 販売の記録から、閉店の前に在庫が 0 になった日を数えた"
        error={errors?.how}
      >
        {(props) => (
          <TextArea
            {...props}
            rows={1}
            value={form.how}
            onChange={(event) => change({ how: event.target.value })}
          />
        )}
      </Field>
      <LinesField
        form={form}
        errors={errors}
        onChange={(rows) => change({ rows })}
        onPasteTable={(text) => read(text, form.pasted)}
      />
      <div className="flex min-w-0 flex-col items-start gap-2">
        <div className="w-full">
          <Field
            label="表計算ソフトから貼り付ける"
            hint="名前、値の順に並べた列をコピーして、ここに貼り付けてください。後ろに下、上、件数の列があれば、見出しからどの列かを決めます。見出しが無ければ、下、上、件数の順に読みます。「,」で区切った文も読めます。"
            error={errors?.pasted}
          >
            {(props) => (
              <TextArea
                {...props}
                rows={2}
                value={form.pasted}
                onChange={(event) => change({ pasted: event.target.value })}
              />
            )}
          </Field>
        </div>
        <button
          type="button"
          // 押せない間も focus は受け, 何をすると押せるかを読めるようにする
          aria-disabled={form.pasted.trim() === ''}
          onClick={() => form.pasted.trim() !== '' && read(form.pasted, '')}
          className={`${SECONDARY} aria-disabled:cursor-not-allowed aria-disabled:opacity-70`}
        >
          貼り付けた行を足す
        </button>
        {/* 中身が替わったときに読み上げるように, 枠はいつも置く */}
        <div role="status" className="flex min-w-0 flex-col gap-1 text-[13px] text-ink-2">
          {pasted !== null && <PastedNotice pasted={pasted} />}
        </div>
      </div>
      <div className="flex flex-wrap gap-4">
        <Field label="単位" hint="例: 回、円、%。無ければ空のままにします。">
          {(props) => (
            <TextInput
              {...props}
              value={form.unit}
              onChange={(event) => change({ unit: event.target.value })}
              className="w-32"
            />
          )}
        </Field>
        <Field label="件数の数え方" hint="件数を書いたら、何を 1 件としたかを書きます。例: 営業日">
          {(props) => (
            <TextInput
              {...props}
              value={form.counted}
              onChange={(event) => change({ counted: event.target.value })}
              className="w-64 max-w-full"
            />
          )}
        </Field>
        <Field label="測った日" hint="分からなければ空のままにします。">
          {(props) => (
            <TextInput
              {...props}
              type="date"
              value={form.measured_on}
              onChange={(event) => change({ measured_on: event.target.value })}
              className="w-44"
            />
          )}
        </Field>
      </div>
      <button type="button" onClick={onRemove} className={`self-start text-[15px] ${LINK}`}>
        {`${legend}を消す`}
      </button>
    </fieldset>
  )
}

/** 答えに添えた, 1 回の測定の表 (直せないので見せるだけ. 比べる相手の表だけを残さないように, まとめて外す) */
function MeasuredTables({ tables, onRemove }: { tables: MeasuredTable[]; onRemove: () => void }) {
  return (
    <div
      data-testid="measured-tables"
      className="flex w-full min-w-0 flex-col gap-4 rounded-lg border border-line bg-bg px-4 py-3"
    >
      {tables.map((table, index) => (
        <NumbersTable key={index} numbers={table} />
      ))}
      <button type="button" onClick={onRemove} className={`self-start text-[15px] ${LINK}`}>
        {`「${tables[0]!.what}」を答えから外す`}
      </button>
    </div>
  )
}

/** 答えに添える数の表の欄 (書く表はいくつでも足せる. 測った表は, 見て外すことだけができる) */
export function NumbersFields({
  tables,
  checked,
  onChange,
}: {
  tables: AnswerTable[]
  /** 足りない所を出すか (一度確定しようとした後) */
  checked: boolean
  onChange: (tables: AnswerTable[]) => void
}) {
  const root = useRef<HTMLDivElement>(null)
  const add = useRef<HTMLButtonElement>(null)
  // 足した後は足した表の初めの欄へ, 消した後は足すボタンへ focus を移す (押したボタンごと focus が失われないため)
  // useEffect にすると, 画面が出た直後に押したとき, まだ走っていない初回の effect が印を先に消し, focus が移らない
  const moved = useRef<'added' | 'removed' | null>(null)
  useLayoutEffect(() => {
    const now = moved.current
    moved.current = null
    if (now === 'removed') add.current?.focus()
    if (now !== 'added') return
    const fields = root.current?.querySelectorAll('[data-testid="numbers-field"]')
    fields?.[fields.length - 1]?.querySelector<HTMLElement>('input')?.focus()
  }, [tables.length])
  const leave = (left: AnswerTable[]) => {
    moved.current = 'removed'
    onChange(left)
  }
  // 測った表には番号を付けないので, 書く表だけで数える
  const written = tables.filter((table) => !isMeasured(table)).length
  return (
    <div ref={root} className="flex min-w-0 flex-col items-start gap-3">
      {tables.map((table, index) => {
        // 表を消したら作り直し, 消した表の知らせをほかの表に残さない
        const key = `${tables.length}:${index}`
        if (isMeasured(table)) {
          const { id } = table.source
          const isTogether = (other: AnswerTable) => isMeasured(other) && other.source.id === id
          // 同じ測定の表は, 初めの表の所にまとめて出す
          return tables.findIndex(isTogether) === index ? (
            <MeasuredTables
              key={key}
              tables={tables.filter(isMeasured).filter(isTogether)}
              onRemove={() => leave(tables.filter((other) => !isTogether(other)))}
            />
          ) : null
        }
        const number = tables.slice(0, index + 1).filter((other) => !isMeasured(other)).length
        return (
          <NumbersField
            key={key}
            legend={written === 1 ? '数の表' : `数の表 ${number}`}
            form={table}
            checked={checked}
            onChange={(next) => onChange(tables.map((old, at) => (at === index ? next : old)))}
            onRemove={() => leave(tables.filter((_, at) => at !== index))}
          />
        )
      })}
      <p className="text-[13px] text-ink-2">
        店ごとの回数のように、答えの元にした数があれば、表にして残せます。次の問いに答えるときにも見られます。手で入れた数を
        ML-Studio で確かめていないことは、限界に必ず残ります。
      </p>
      <button
        ref={add}
        type="button"
        onClick={() => {
          moved.current = 'added'
          onChange([...tables, EMPTY_NUMBERS])
        }}
        className={SECONDARY}
      >
        <Plus size={16} aria-hidden />
        {written === 0 ? '数の表を足す' : '数の表をもう 1 つ足す'}
      </button>
    </div>
  )
}
