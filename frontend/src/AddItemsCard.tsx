import { ChevronRight } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'

import { FinderChoice } from './FinderChoice'
import {
  addItemsTitle,
  addedText,
  itemsBody,
  neededText,
  optionFields,
  useAdding,
  writtenItems,
  type AddedItems,
  type Adding,
  type AddingFailure,
  type Growth,
  type ItemsBody,
  type ItemsForm,
  type LeftItems,
  type OptionField,
} from './lib/adding'
import type { AnswerForm, AnswerSource } from './lib/answer'
import { unsaid } from './lib/heldRows'
import type { Measuring } from './lib/measuring'
import { lastName, type QuestionKind } from './lib/themes'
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
  focused,
  onAdd,
}: {
  growth: Growth
  unit: Unit
  /** 足しているか, 測り直しているか */
  busy: boolean
  /** 欄を開くボタンを押して出したか (押したボタンは消えるので, 初めの欄へ focus を移す) */
  focused: boolean
  onAdd: (form: ItemsForm) => void
}) {
  const [source, setSource] = useState('')
  // 選び直すまでは, 初めから選んでおく列のままにする
  const [chosen, setChosen] = useState<string[] | null>(null)
  const [options, setOptions] = useState<Record<string, string>>({})
  const [checked, setChecked] = useState(false)
  const place = useRef<HTMLDivElement>(null)
  const wanted = useRef(focused)
  useEffect(() => {
    if (wanted.current) place.current?.querySelector('input')?.focus()
  }, [])
  const missing = checked && source.trim() === ''
  const fields = optionFields(unit, growth.pair)
  const table = unit === '行' && !growth.pair
  const add = () => {
    if (busy) return
    setChecked(true)
    if (source.trim() === '') place.current?.querySelector('input')?.focus()
    else onAdd({ source, keyColumns: chosen ?? growth.key_columns, options })
  }
  return (
    <div className="flex min-w-0 flex-col gap-4" onKeyDown={holdEnter}>
      <div ref={place} className="flex min-w-0 flex-col items-start gap-2">
        <div className="w-full">
          <Field
            label="足すデータの場所"
            hint={
              table
                ? '後から集めた行を入れた、表のファイルの場所です。今の評価と同じ名前の列がある表にしてください。'
                : growth.pair
                  ? '後から集めた画像と領域を入れた、フォルダの場所です。今のデータと同じ分け方で入れてください。'
                  : '後から集めたデータを入れた、フォルダの場所です。今のデータと同じ分け方で入れてください。'
            }
            error={missing ? '足すデータの場所を書いてください。' : undefined}
          >
            {(props) => (
              <TextInput
                {...props}
                value={source}
                onChange={(event) => setSource(event.target.value)}
                className="w-full"
              />
            )}
          </Field>
        </div>
        <FinderChoice kinds={table ? ['file'] : ['folder']} onPick={setSource} />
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

/** 学習し直して評価から外れた行を, 前と同じデータから足し直すこと */
function LeftFields({
  left,
  told,
  unit,
  busy,
  onAdd,
}: {
  left: LeftItems[]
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
      {left.map((item) => (
        <button
          key={JSON.stringify([item.data, item.key_columns])}
          type="button"
          aria-disabled={busy}
          onClick={() => !busy && onAdd(item)}
          className={`max-w-full ${HELD_BUTTON}`}
        >
          <span className="min-w-0 break-words">
            {`外れた ${countText(item.count, unit)}（${lastName(item.data.source)}）を足し直す`}
          </span>
        </button>
      ))}
      <p className="text-[13px] text-ink-2">
        足し直しても、結果を見てから足した回数は 1 回増えます。
      </p>
    </div>
  )
}

/** 足した結果 (足した数, 足さなかった数と理由, 使わなかった列, 知らせ) */
function OutcomeView({ outcome }: { outcome: AddedItems }) {
  const { added, given, left_out, before, after, unused_columns, notes, unit, reason } = outcome
  const left = left_out.reduce((total, { count }) => total + count, 0)
  return (
    <>
      <p className="font-bold">{addedText(outcome)}</p>
      {reason !== null && <p>{reason}</p>}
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
  lost: {
    title: (noun) => `${noun}を足せたかを、確かめられませんでした。`,
    button: 'もう一度確かめる',
  },
  changed: { title: () => '見ていた結果が、変わっています。', button: '新しい結果を読む' },
  refused: { title: (noun) => `${noun}を足せませんでした。`, button: null },
  unread: { title: () => '新しい結果を読めませんでした。', button: 'もう一度読む' },
}

/** 足した後に測り直している間と, 測り直した後の文 (測れなかったときは, 上の囲みが理由を出すので空) */
function renewedText(
  { measured, starting }: Measuring,
  { reading, outcome }: Adding,
  kind: QuestionKind,
  compares: boolean,
): string {
  if (reading || starting)
    return outcome === null || outcome.added === 0
      ? '測り直しています。'
      : `足した${nounOf(outcome.unit)}も入れて、測り直しています。`
  if (measured?.measurement == null) return ''
  const place = `新しい結果は、上の「${compares ? '前のモデルとの比較' : '測った結果'}」に出ています。`
  if (outcome === null || outcome.added === 0) return place
  const done = `足した${nounOf(outcome.unit)}も入れて、測り直しました。`
  if (kind === 'describe') return `${done}${place}`
  return `${done}${measured.undecided === null ? '言い切れるようになりました。' : 'まだ言い切れません。'}${place}`
}

/**
 * 後から集めた行を足して測り直す囲み. 足せる問いで, まだ言い切れないとき, 前に足した行が外れているとき, 足している
 * 間と足した後に出す
 */
export function AddItemsCard({
  project,
  source,
  form,
  measuring,
  onReload,
}: {
  project: string
  /** 測った結果を重ねた, 画面の元の値 */
  source: AnswerSource
  /** 答えの欄の値 (書きかけの問い方と線で, 言い切れるかが決まる) */
  form: AnswerForm
  measuring: Measuring
  /** 画面の元の値を読み直して, 測り直す (読めなければ, 理由の文を返す) */
  onReload: () => Promise<string | null>
}) {
  const adding = useAdding(project, onReload)
  const { busy, reading, renewed, outcome, failure } = adding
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
  // 違いが小さすぎるときは, 欄を出さずに勧めない理由だけを出す. それでも足したければ開ける
  const [opened, setOpened] = useState(false)
  // 押した後に, 結果へ focus を移す (画面に戻って続きを出したときは移さない)
  const pressed = useRef(false)
  const result = useRef<HTMLDivElement>(null)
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
  const waiting = busy || reading || measuring.waiting
  const add = (items: Pick<ItemsBody, 'data' | 'key_columns'>) => {
    pressed.current = true
    adding.start(itemsBody(source, form, items), left.length > 0)
  }
  const recover = () => {
    pressed.current = true
    if (failure?.kind === 'lost') adding.again()
    else adding.refresh()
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
          {outcome !== null && <OutcomeView outcome={outcome} />}
          <p role="status" className="empty:hidden">
            {reading || renewed ? renewedText(measuring, adding, form.kind, source.compares) : ''}
          </p>
          {failure !== null && (
            <Alert title={FAILURES[failure.kind].title(noun)}>
              <p>{failure.message}</p>
              {FAILURES[failure.kind].button !== null && (
                <button type="button" onClick={recover} className={SECONDARY}>
                  {FAILURES[failure.kind].button}
                </button>
              )}
            </Alert>
          )}
        </div>
      )}
      {reasons.map((text) => (
        <p key={text} className="text-[15px] text-ink-2">
          {text}
        </p>
      ))}
      {growth !== null && (
        <>
          <p data-testid="add-items-needed" className="text-[15px] text-ink">
            {neededText(growth.needed, unit)}
          </p>
          {growth.needed.small && !opened ? (
            <button
              type="button"
              onClick={() => setOpened(true)}
              className={`self-start ${SECONDARY}`}
            >
              {`それでも${noun}を足す`}
            </button>
          ) : (
            <>
              <Cautions looks={growth.looks} unit={unit} />
              <ItemsFields
                growth={growth}
                unit={unit}
                busy={waiting}
                focused={opened}
                onAdd={(items) => add(writtenItems(items))}
              />
            </>
          )}
        </>
      )}
      {left.length > 0 && (
        <LeftFields
          left={left}
          told={refusal !== null}
          unit={unit}
          busy={waiting}
          onAdd={({ data, key_columns }) => add({ data, key_columns })}
        />
      )}
      {/* 足し始める前から置いておくと, 足し始めたことを読み上げられる */}
      <p role="status" className="text-[15px] text-ink-2 empty:-mt-4">
        {busy
          ? `${noun}を足しています。データが大きいと、数分かかることがあります。この画面を離れても続くので、戻れば結果を見られます。`
          : ''}
      </p>
    </Card>
  )
}
