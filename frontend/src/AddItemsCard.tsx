import { ChevronRight } from 'lucide-react'
import { Fragment, useEffect, useId, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'

import { FinderChoice, type FinderKind } from './FinderChoice'
import {
  addItemsTitle,
  addedText,
  isMoved,
  isOpen,
  itemsBody,
  marginState,
  neededText,
  optionFields,
  useEstimate,
  writtenItems,
  type AddedItems,
  type Adding,
  type AddingFailure,
  type ChosenItems,
  type Growth,
  type ItemsForm,
  type LeftItems,
  type OptionField,
  type Order,
} from './lib/adding'
import { measureBody, type AnswerForm, type AnswerSource, type MeasureBody } from './lib/answer'
import { unsaid } from './lib/heldRows'
import type { Measuring } from './lib/measuring'
import { useScreenNames } from './lib/names'
import { lastName } from './lib/themes'
import { countText, nounOf, type Unit } from './lib/units'
import { Alert, Card, Field, LINK, SECONDARY, Select, TextInput } from './ThemeParts'

// まだ言い切れない答えの評価に, 後から集めた行を足して測り直す所. 足す前に, あと何行くらい足せばよさそうかと, 足す
// たびに言い切る条件が厳しくなることを出す. 足した後は, そのまま測り直す

/** 押せない間も focus を残すボタン */
const HELD_BUTTON = `${SECONDARY} aria-disabled:cursor-progress aria-disabled:opacity-70`

/** 足す前に知っておいてほしいこと */
function Cautions({ looks, unit }: { looks: number; unit: Unit }) {
  const noun = nounOf(unit)
  return (
    <ul className="list-disc pl-5 text-[15px] text-ink-2">
      <li>
        {`足すのは、どのモデルも学習に使っていなくて、まだ評価にも入っていない${noun}だけです。それ以外は、選んだデータに入っていても足しません。`}
      </li>
      <li>
        {`結果を見てから足すので、足すたびに、言い切るための条件を厳しくします。何度も足して、たまたま良い結果が出たところでやめると、間違った答えになりやすいためです。${looks > 0 ? `これまでに ${looks} 回足したので、その分だけ厳しくしてあります。` : ''}`}
      </li>
    </ul>
  )
}

/** 同じ人や物を表す列を選ぶ欄 (前に選んだ列を初めに並べる) */
function KeyColumnsField({
  growth: { columns, key_columns },
  unit,
  chosen,
  onChange,
}: {
  growth: Growth
  unit: Unit
  chosen: string[]
  onChange: (columns: string[]) => void
}) {
  const id = useId()
  const names = [...key_columns, ...columns.filter((name) => !key_columns.includes(name))]
  return (
    <fieldset aria-describedby={id} className="flex min-w-0 flex-col gap-1.5">
      <legend className="mb-1.5 text-[15px] font-bold text-ink">同じ人や物を表す列</legend>
      <p id={id} className="text-[13px] text-ink-2">
        {`会員番号や注文番号のように、同じ人や物だと分かる列があれば選んでください。学習に使ったものと番号が同じ${nounOf(unit)}を、見つけて除けます。除かないと、実際より良い結果に見えることがあります。`}
      </p>
      <div className="flex max-h-44 flex-wrap gap-x-5 gap-y-2 overflow-y-auto py-1">
        {names.map((name) => (
          <label key={name} className="inline-flex min-w-0 items-center gap-2 text-[15px] text-ink">
            <input
              type="checkbox"
              checked={chosen.includes(name)}
              onChange={(event) =>
                onChange(
                  names.filter((item) =>
                    item === name ? event.target.checked : chosen.includes(item),
                  ),
                )
              }
              className="size-4 shrink-0 accent-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            />
            <span className="min-w-0 break-words">{name}</span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

/** 畳んでおく, 読み込みの設定 */
function OptionsField({
  fields,
  values,
  onChange,
}: {
  fields: readonly OptionField[]
  values: Record<string, string>
  onChange: (values: Record<string, string>) => void
}) {
  const id = useId()
  const [open, setOpen] = useState(false)
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen((before) => !before)}
        className={`inline-flex items-center gap-1 self-start text-[15px] ${LINK}`}
      >
        <ChevronRight
          size={16}
          className={`shrink-0 transition-transform motion-reduce:transition-none ${open ? 'rotate-90' : ''}`}
          aria-hidden
        />
        読み込みの設定（変えなくても足せます）
      </button>
      {open && (
        <div id={id} className="flex min-w-0 flex-col gap-4 border-l-2 border-line pl-4">
          {fields.map(({ name, label, hint, options }) => {
            const value = values[name] ?? ''
            const write = (text: string) => onChange({ ...values, [name]: text })
            return (
              <Field key={name} label={label} hint={hint}>
                {(props) =>
                  options === undefined ? (
                    <TextInput
                      {...props}
                      value={value}
                      onChange={(event) => write(event.target.value)}
                      className="w-full"
                    />
                  ) : (
                    <Select {...props} value={value} options={options} onChange={write} />
                  )
                }
              </Field>
            )
          })}
        </div>
      )}
    </div>
  )
}

/** データの場所を書くか, Finder で選ぶ欄 */
function PlaceField({
  label,
  hint,
  error,
  value,
  kinds,
  onChange,
}: {
  label: string
  hint?: string
  error?: string
  value: string
  kinds: FinderKind[]
  onChange: (place: string) => void
}) {
  return (
    <div className="flex w-full min-w-0 flex-col items-start gap-2">
      <div className="w-full">
        <Field label={label} hint={hint} error={error}>
          {(props) => (
            <TextInput
              {...props}
              value={value}
              onChange={(event) => onChange(event.target.value)}
              className="w-full"
            />
          )}
        </Field>
      </div>
      <FinderChoice kinds={kinds} onPick={onChange} />
    </div>
  )
}

/** 欄で Enter を押しても, 囲みの外にある答えの確定を送らない */
function holdEnter(event: KeyboardEvent<HTMLElement>) {
  const inField = event.target instanceof HTMLInputElement
  if (event.key === 'Enter' && inField && !event.nativeEvent.isComposing) event.preventDefault()
}

/** 足すデータを決める欄と, 足すボタン */
function ItemsFields({
  growth,
  unit,
  busy,
  onAdd,
}: {
  growth: Growth
  unit: Unit
  /** 足しているか, 測り直しているか */
  busy: boolean
  onAdd: (form: ItemsForm) => void
}) {
  const [source, setSource] = useState('')
  // 選び直すまでは, 初めから選んでおく列のままにする
  const [chosen, setChosen] = useState<string[] | null>(null)
  const [options, setOptions] = useState<Record<string, string>>({})
  const [checked, setChecked] = useState(false)
  const place = useRef<HTMLDivElement>(null)
  const missing = checked && source.trim() === ''
  const fields = optionFields(unit, growth.pair, useScreenNames())
  const table = unit === '行' && !growth.pair
  const add = () => {
    if (busy) return
    setChecked(true)
    if (source.trim() === '') place.current?.querySelector('input')?.focus()
    else onAdd({ source, keyColumns: chosen ?? growth.key_columns, options })
  }
  return (
    <div className="flex min-w-0 flex-col gap-4" onKeyDown={holdEnter}>
      <div ref={place}>
        <PlaceField
          label="足すデータの場所"
          hint={
            table
              ? '後から集めた行を入れた、表のファイルの場所です。今の評価と同じ名前の列がある表にしてください。'
              : growth.pair
                ? '後から集めた画像と領域を入れた、フォルダの場所です。今のデータと同じ分け方で入れてください。'
                : '後から集めたデータを入れた、フォルダの場所です。今のデータと同じ分け方で入れてください。'
          }
          error={missing ? '足すデータの場所を書いてください。' : undefined}
          value={source}
          kinds={table ? ['file'] : ['folder']}
          onChange={setSource}
        />
      </div>
      {growth.columns.length > 0 && (
        <KeyColumnsField
          growth={growth}
          unit={unit}
          chosen={chosen ?? growth.key_columns}
          onChange={setChosen}
        />
      )}
      {fields.length > 0 && <OptionsField fields={fields} values={options} onChange={setOptions} />}
      <button
        type="button"
        aria-disabled={busy}
        onClick={add}
        className={`self-start ${HELD_BUTTON}`}
      >
        {addItemsTitle(unit)}
      </button>
    </div>
  )
}

/** 外れた行を見分ける値 (今の場所を選び直しても替わらない) */
const leftKey = ({ digest, key_columns }: Pick<LeftItems, 'digest' | 'key_columns'>): string =>
  JSON.stringify([digest, key_columns])

/** 頼みが, どの外れた行を足し直すものか (新しいデータを足す頼みなら null) */
const targetOf = ({ body: { left_digest, key_columns } }: Order): string | null =>
  left_digest == null ? null : leftKey({ digest: left_digest, key_columns })

/** 前に足したデータを移したか書き直したときに, 今の場所を選んで足し直す欄 */
function MovedField({
  item,
  unit,
  busy,
  onAdd,
}: {
  item: LeftItems
  unit: Unit
  busy: boolean
  onAdd: (item: LeftItems) => void
}) {
  const { data } = item
  const [source, setSource] = useState(data.source)
  // 領域を画像と離れたフォルダに置いていれば, その場所も選び直す
  const [masks, setMasks] = useState(
    typeof data.options?.masks === 'string' ? data.options.masks : null,
  )
  const [checked, setChecked] = useState(false)
  const fields = useRef<HTMLDivElement>(null)
  const kinds: FinderKind[] = unit === '行' ? ['file'] : ['folder']
  const errorOf = (place: string) =>
    checked && place.trim() === '' ? '今の場所を書いてください。' : undefined
  const add = () => {
    if (busy) return
    setChecked(true)
    const blank = [source, ...(masks === null ? [] : [masks])].findIndex(
      (place) => place.trim() === '',
    )
    if (blank >= 0) {
      fields.current?.querySelectorAll('input')[blank]?.focus()
      return
    }
    const options = masks === null ? data.options : { ...data.options, masks: masks.trim() }
    onAdd({ ...item, data: { ...data, source: source.trim(), options } })
  }
  return (
    <div
      ref={fields}
      className="flex w-full min-w-0 flex-col items-start gap-3 border-l-2 border-line pl-4"
      onKeyDown={holdEnter}
    >
      <PlaceField
        label="前と同じデータの、今の場所"
        hint="前に足したときから中身を変えていないデータを選んでください。"
        error={errorOf(source)}
        value={source}
        kinds={kinds}
        onChange={setSource}
      />
      {masks !== null && (
        <PlaceField
          label="前と同じ領域のフォルダの、今の場所"
          error={errorOf(masks)}
          value={masks}
          kinds={kinds}
          onChange={setMasks}
        />
      )}
      <button type="button" aria-disabled={busy} onClick={add} className={HELD_BUTTON}>
        この場所から足し直す
      </button>
    </div>
  )
}

/** 学習し直して評価から外れた行を, 前と同じデータから足し直すこと */
function LeftFields({
  left,
  moved,
  told,
  unit,
  busy,
  onAdd,
}: {
  left: LeftItems[]
  /** 前の場所からは足し直せなかったもの (今の場所を選ぶ欄を出す) */
  moved: string[]
  /** 外れていることを, もう上の文で伝えたか */
  told: boolean
  unit: Unit
  busy: boolean
  onAdd: (item: LeftItems) => void
}) {
  return (
    <div className="flex min-w-0 flex-col items-start gap-2">
      {!told && (
        <p className="text-[15px] text-ink">
          {`前に足した${nounOf(unit)}のうち、モデルを学習し直したために、評価から外れたものがあります。前と同じデータから足し直せます。`}
        </p>
      )}
      {left.map((item, index) => {
        const key = leftKey(item)
        return (
          // 同じ中身のデータから 2 回足していると, 値が同じものが並ぶ
          <Fragment key={`${index}:${key}`}>
            <button
              type="button"
              aria-disabled={busy}
              onClick={() => !busy && onAdd(item)}
              className={`max-w-full ${HELD_BUTTON}`}
            >
              <span className="min-w-0 break-words">
                {`外れた ${countText(item.count, unit)}（${lastName(item.data.source)}）を足し直す`}
              </span>
            </button>
            {moved.includes(key) && (
              <MovedField item={item} unit={unit} busy={busy} onAdd={onAdd} />
            )}
          </Fragment>
        )
      })}
      <p className="text-[13px] text-ink-2">
        足し直しても、結果を見てから足した回数は 1 回増えます。
      </p>
    </div>
  )
}

/** 前に足したデータから足し直せなかった理由 (見つからないときと, 中身が違うときで, 直し方が違う) */
const MOVED_TEXTS: Partial<Record<NonNullable<AddedItems['source']>, string>> = {
  gone: '前に足したデータが、見つからないか、読めません。場所を移していれば、下で今の場所を選んでください。',
  other:
    '選んだデータは、前に足したときと中身が違います。中身を変えていないデータが残っていれば、下で場所を選んでください。',
}

/** 中身を変えたデータしか残っていないときに, できること (足せる問いのときだけ出す) */
const MOVED_NEW = '残っていなければ、「足すデータの場所」で選ぶと、新しいデータとして足せます。'

/** 足した結果 (足した数, 足さなかった数と理由, 使わなかった列, 知らせ) */
function OutcomeView({
  outcome,
  moved,
  addable,
}: {
  outcome: AddedItems
  /** 外れた行を, 前と違うデータから足し直そうとしたか */
  moved: boolean
  /** 新しいデータを足す欄があるか */
  addable: boolean
}) {
  const { added, given, left_out, before, after, unused_columns, notes, unit, source } = outcome
  const told = moved && source !== null ? MOVED_TEXTS[source] : undefined
  const reason = told ?? outcome.reason
  const left = left_out.reduce((total, { count }) => total + count, 0)
  return (
    <>
      <p className="font-bold">{addedText(outcome)}</p>
      {reason !== null && (
        <p>{`${reason}${told !== undefined && source === 'other' && addable ? MOVED_NEW : ''}`}</p>
      )}
      {added > 0 && before !== null && after !== null && (
        <p>{`評価用の${nounOf(unit)}は、${countText(before, unit)}から ${countText(after, unit)}になりました。`}</p>
      )}
      {left > 0 && (
        <div>
          <p>
            {left === given
              ? `選んだデータの ${countText(left, unit)}は、どれも足していません。`
              : `${given === null ? '' : `選んだデータの ${countText(given, unit)}のうち、`}${countText(left, unit)}は足していません。`}
          </p>
          <ul className="list-disc pl-5 text-ink-2">
            {left_out.map(({ name, text, count }) => (
              <li key={name}>{`${text}: ${countText(count, unit)}`}</li>
            ))}
          </ul>
        </div>
      )}
      {unused_columns.length > 0 && (
        <p>{`今の評価に無いので、使わなかった列があります: ${unused_columns.join('、')}`}</p>
      )}
      {notes.map((text) => (
        <p key={text}>{text}</p>
      ))}
    </>
  )
}

/** 思ったとおりに進まなかったときの, 見出しと, 押せるボタンの文 */
const FAILURES: Record<
  AddingFailure['kind'],
  { title: (noun: string) => string; button: string | null }
> = {
  held: {
    title: (noun) => `前に頼んだ${noun}を足せたかが、まだ分かりません。`,
    button: 'もう一度確かめる',
  },
  lost: {
    title: (noun) => `${noun}を足せたかを、確かめられませんでした。`,
    button: 'もう一度確かめる',
  },
  doubtful: { title: () => '見ていた結果が、変わっています。', button: '新しい結果を読む' },
  changed: { title: () => '見ていた結果が、変わっています。', button: '新しい結果を読む' },
  refused: { title: (noun) => `${noun}を足せませんでした。`, button: null },
  unread: { title: () => '新しい結果を読めませんでした。', button: 'もう一度読む' },
}

/** 問い方と, 言い切るための線と, 答えに選んだモデル (替わると, 言い切れるかが替わる) */
const askedOf = ({ kind, line, margin, chosen, evaluation }: MeasureBody): string =>
  JSON.stringify([kind, line, margin, chosen ?? null, evaluation?.metric ?? null])

/**
 * 前の頼みで足したかが分からないまま新しい結果を読んだときに, 今の評価に入っている, 後から足した行のことを書く文. 数
 * には前に足した分も入るので, 頼む前の数が分かれば, 増えた数を書く
 */
function rowsText(rows: number, before: number | null, unit: Unit): string {
  const noun = nounOf(unit)
  if (rows === 0) return `今の評価に、後から足した${noun}は入っていません。`
  // 頼んだ後に学習し直すと, 前に足した行が外れて, 頼む前より減ることがある
  if (before === null || rows < before)
    return `今の評価には、後から足した${noun}が ${countText(rows, unit)}入っています。前に足した分があれば、それも含む数です。`
  return rows > before
    ? `今の評価では、後から足した${noun}が、頼む前より ${countText(rows - before, unit)}増えています。`
    : `今の評価で、後から足した${noun}は、頼む前から増えていません。`
}

/**
 * 足した後に測り直している間と, 測り直した後の文. 言い切れるようになったかは, 足す前と同じ問い方と線で測り直したと
 * きだけ書く (線を替えて言い切れたのを, 足したからだと読まれないようにする). 測れなかったときは, 上の囲みが理由を
 * 出すので空にする
 */
function renewedText(
  { measured, starting, waiting }: Measuring,
  { reading, outcome, doubtful, order }: Adding,
  asked: MeasureBody,
  compares: boolean,
  unit: Unit,
): string {
  const noun = nounOf(unit)
  const added = outcome !== null && outcome.added > 0
  if (reading || starting)
    return added ? `足した${noun}も入れて、測り直しています。` : '測り直しています。'
  if (measured?.measurement == null) return ''
  const place = `新しい結果は、上の「${compares ? '前のモデルとの比較' : '測った結果'}」に出ています。`
  if (doubtful) return `${rowsText(measured.added_rows, order?.rows ?? null, unit)}${place}`
  if (!added) return place
  if (waiting || order === null || askedOf(order.body) !== askedOf(asked)) return ''
  const done = `足した${noun}も入れて、測り直しました。`
  if (asked.kind === 'describe') return `${done}${place}`
  return `${done}${measured.undecided === null ? '言い切れるようになりました。' : 'まだ言い切れません。'}${place}`
}

/** 足せたか分からない頼みを, 確かめるかやめるかを選ぶ前に読む文 */
const openTexts = ({ body }: Order, noun: string): string[] => [
  `足すデータ: ${body.data.source}`,
  `「もう一度確かめる」を押すと、もう足してあれば結果を出し、まだ頼みが届いていなければ今足します。「やめる」を押すと、この知らせを消します。もう足してある${noun}は、評価に残ります。`,
]

/** うまくいかなかったことの知らせと, 次にできること */
function FailureView({
  failure,
  order,
  unit,
  onRecover,
  onDrop,
}: {
  failure: AddingFailure
  order: Order | null
  unit: Unit
  onRecover: () => void
  onDrop: () => void
}) {
  const { title, button } = FAILURES[failure.kind]
  const noun = nounOf(unit)
  const open = isOpen(failure)
  const texts = [
    // 確かめ直したときの理由には「足していません」とあるが, 前の頼みで足していることがある
    ...(failure.kind === 'doubtful'
      ? [
          `前に頼んだ分は、もう足してあるかもしれません。「新しい結果を読む」を押すと、後から足した${noun}の数を確かめられます。`,
        ]
      : [failure.message]),
    ...(open && order !== null ? openTexts(order, noun) : []),
  ]
  return (
    <Alert title={title(noun)}>
      {texts
        .filter((text) => text !== '')
        .map((text) => (
          <p key={text} className="wrap-anywhere">
            {text}
          </p>
        ))}
      {button !== null && (
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={onRecover} className={SECONDARY}>
            {button}
          </button>
          {open && (
            <button type="button" onClick={onDrop} className={SECONDARY}>
              やめる
            </button>
          )}
        </div>
      )}
    </Alert>
  )
}

/**
 * 後から集めた行を足して測り直す囲み. 足せる問いで, まだ言い切れないとき, 前に足した行が外れているとき, 足している
 * 間と足した後と, 足せたか分からない頼みが残っているときに出す
 */
export function AddItemsCard({
  project,
  source,
  form,
  measuring,
  adding,
  onClosed,
}: {
  project: string
  /** 測った結果を重ねた, 画面の元の値 */
  source: AnswerSource
  /** 答えの欄の値 (書きかけの問い方と線で, 言い切れるかが決まる) */
  form: AnswerForm
  measuring: Measuring
  adding: Adding
  /** 確かめるのをやめて, この囲みに出すものが無くなった */
  onClosed: () => void
}) {
  const { busy, reading, renewed, outcome, failure, order } = adding
  const estimate = useEstimate(project, source, form, measuring)
  const { measured } = measuring
  const growth = measured?.growth ?? null
  const left = measured?.items.left ?? []
  const undecided = measured?.undecided ?? null
  // 足せない理由は, 代わりにできることがあるときだけ出す (期間で測って言い切れない問いと, 前に足した行を足し直せる
  // とき)
  const told = left.length > 0 || (source.period && undecided !== null)
  const refusal = told ? (measured?.items.reason ?? null) : null
  const reasons = unsaid(
    refusal === null ? [] : [refusal],
    undecided === null ? [] : [undecided.reason, undecided.next],
  )
  // 今の場所を選ぶ欄を出す, 外れた行
  const [movedKeys, setMovedKeys] = useState<string[]>([])
  const target = order === null ? null : targetOf(order)
  const again = left.some((item) => leftKey(item) === target)
  const moved = again && outcome !== null && isMoved(outcome)
  if (moved && target !== null && !movedKeys.includes(target)) setMovedKeys([...movedKeys, target])
  // 押した後に, 結果へ focus を移す (画面に戻って知らせを出したときは移さない)
  const pressed = useRef(false)
  const result = useRef<HTMLDivElement>(null)
  const fields = useRef<HTMLDivElement>(null)
  const answered = outcome !== null || failure !== null || reading || renewed
  useEffect(() => {
    if (!answered || !pressed.current) return
    pressed.current = false
    result.current?.focus()
  }, [answered, reading])

  // 足せる問いかは, ML-Studio のサーバーが決める (足せなければ growth が無い)
  if (!busy && !answered && growth === null && left.length === 0 && reasons.length === 0)
    return null

  const unit = outcome?.unit ?? source.unit
  const noun = nounOf(unit)
  const open = isOpen(failure)
  const waiting = busy || reading || measuring.waiting
  const add = (items: ChosenItems) => {
    pressed.current = true
    const body = itemsBody(source, form, items)
    adding.start({ body, rows: measured?.added_rows ?? null }, left.length > 0)
  }
  const recover = () => {
    pressed.current = true
    if (open) adding.again()
    else adding.refresh()
  }
  const drop = () => {
    adding.drop()
    // 押したボタンは消えるので, 隠していた欄へ focus を移す. 言い切れた答えでは, 囲みごと消えて, 欄も無い
    requestAnimationFrame(() => {
      const field = fields.current?.querySelector<HTMLElement>('input, button')
      if (field) field.focus()
      else onClosed()
    })
  }
  return (
    <Card title={addItemsTitle(unit)}>
      {answered && (
        <div
          ref={result}
          tabIndex={-1}
          data-testid="add-items-outcome"
          className="flex min-w-0 flex-col gap-2 rounded-lg border border-line bg-bg px-4 py-3 text-[15px] text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        >
          {outcome !== null && (
            <OutcomeView outcome={outcome} moved={moved} addable={growth !== null} />
          )}
          <p role="status" className="empty:hidden">
            {reading || renewed
              ? renewedText(measuring, adding, measureBody(source, form), source.compares, unit)
              : ''}
          </p>
          {failure !== null && (
            <FailureView
              failure={failure}
              order={order}
              unit={unit}
              onRecover={recover}
              onDrop={drop}
            />
          )}
        </div>
      )}
      {reasons.map((text) => (
        <p key={text} className="text-[15px] text-ink-2">
          {text}
        </p>
      ))}
      {/* 足せたか分からない頼みがある間は, ほかの行を足せないように隠す (書いた文は残す) */}
      <div ref={fields} hidden={open} className="contents">
        {growth !== null && (
          <>
            <p
              data-testid="add-items-needed"
              aria-live="polite"
              className="min-h-[4lh] text-[15px] text-ink sm:min-h-[2lh]"
            >
              {neededText(estimate, unit, marginState(source, form, growth))}
            </p>
            {/* 上の知らせに読み直すボタンがあれば, 同じことをするボタンを 2 つ並べない */}
            {estimate === 'stale' && failure === null && (
              <button
                type="button"
                aria-disabled={waiting}
                onClick={() => !waiting && recover()}
                className={`self-start ${HELD_BUTTON}`}
              >
                新しい結果を読む
              </button>
            )}
            <Cautions looks={growth.looks} unit={unit} />
          </>
        )}
        {/* 足すと比べるモデルから外れる候補があれば, 足すボタンを押す前に読めるようにする */}
        {(measured?.items.notes ?? []).map((text) => (
          <p key={text} className="text-[15px] text-ink">
            {text}
          </p>
        ))}
        {growth !== null && (
          <ItemsFields
            growth={growth}
            unit={unit}
            busy={waiting}
            onAdd={(items) => add(writtenItems(items))}
          />
        )}
        {left.length > 0 && (
          <LeftFields
            left={left}
            moved={movedKeys}
            told={refusal !== null}
            unit={unit}
            busy={waiting}
            onAdd={({ data, key_columns, digest }) =>
              add({ data, key_columns, left_digest: digest })
            }
          />
        )}
      </div>
      {/* 足し始める前から置いておくと, 足し始めたことを読み上げられる */}
      <p role="status" className="text-[15px] text-ink-2 empty:-mt-4">
        {busy
          ? `${noun}を足しています。データが大きいと、数分かかることがあります。この画面を離れても続くので、戻って「もう一度確かめる」を押すと、結果を見られます。`
          : ''}
      </p>
    </Card>
  )
}
