import { FolderSearch } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import type { ReactNode } from 'react'

import {
  LAYER_METRICS,
  clueLabels,
  dataLabel,
  formOfTarget,
  isNumericColumn,
  layersBody,
  layersErrors,
  metricOf,
  spacedName,
  useBundles,
  useTable,
  usedData,
  withTarget,
  type LayersBody,
  type LayersForm,
  type LayersItem,
} from './lib/layers'
import { callApi, type EvaluationData, type Theme } from './lib/themes'
import { Alert, Choice, Field, FieldError, LINK, SECONDARY, Select, TextInput } from './ThemeParts'

// 層ごとの測定を頼む欄. モデル, データ, 当てたい答えの列, 測り方の項目を決める. ほかの設定は畳んでおき, 初めの値の
// ままで測れるようにする

/** 前に使ったデータの選択肢のうち, 場所を書くもの */
const WRITTEN = ''

/** Finder のダイアログで選ぶもの */
type FinderKind = 'folder' | 'file'

const FINDER = '/api/infer/finder'

/** データの場所を Finder のダイアログで選ぶボタン (使える環境でだけ出す) */
function FinderChoice({ onPick }: { onPick: (path: string) => void }) {
  const [available, setAvailable] = useState(false)
  const [waiting, setWaiting] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  // 欄を閉じた後は選んだものを使わず, 開いたままのダイアログも閉じる
  const alive = useRef(false)
  const asking = useRef(false)
  useEffect(() => {
    alive.current = true
    void callApi<{ available: boolean }>('GET', FINDER).then((reply) => {
      if (alive.current) setAvailable(reply.ok && reply.body.available)
    })
    return () => {
      alive.current = false
      if (asking.current) void callApi('DELETE', FINDER)
    }
  }, [])
  const choose = async (kind: FinderKind) => {
    asking.current = true
    setWaiting(true)
    setFailure(null)
    const reply = await callApi<{ path: string | null }>('POST', FINDER, { kind })
    asking.current = false
    if (!alive.current) return
    setWaiting(false)
    if (!reply.ok) setFailure(reply.message)
    else if (reply.body.path !== null) onPick(reply.body.path)
  }
  if (!available) return null
  return (
    <div className="flex flex-wrap items-center gap-2">
      {(['folder', 'file'] as const).map((kind) => (
        <button
          key={kind}
          type="button"
          // 待っている間も focus は残す
          aria-disabled={waiting}
          onClick={() => !waiting && void choose(kind)}
          className={`${SECONDARY} aria-disabled:cursor-not-allowed aria-disabled:opacity-70`}
        >
          <FolderSearch size={16} aria-hidden />
          {`Finder で選ぶ (${kind === 'file' ? 'ファイル' : 'フォルダ'})`}
        </button>
      ))}
      {waiting && (
        <button type="button" onClick={() => void callApi('DELETE', FINDER)} className={LINK}>
          やめる
        </button>
      )}
      <span role="status" className="text-[13px] text-ink-2">
        {waiting ? 'Finder のダイアログが開いています。選ぶか閉じてください。' : ''}
      </span>
      {failure !== null && <FieldError>{failure}</FieldError>}
    </div>
  )
}

/** いくつかから 1 つを選ぶ欄 */
function ChoiceField<Value extends string>({
  legend,
  value,
  options,
  hint,
  error,
  onChange,
}: {
  legend: string
  value: Value | null
  options: readonly (readonly [Value, string])[]
  hint?: string | undefined
  error?: string | undefined
  onChange: (value: Value) => void
}) {
  const id = useId()
  const described = [hint ? `${id}-hint` : null, error ? `${id}-error` : null].filter(
    (item) => item !== null,
  )
  return (
    <fieldset
      aria-describedby={described.length > 0 ? described.join(' ') : undefined}
      className="flex min-w-0 flex-col gap-1.5"
    >
      <legend className="mb-1.5 text-[15px] font-bold text-ink">{legend}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map(([key, label]) => (
          <Choice
            key={key}
            name={id}
            label={label}
            checked={value === key}
            onChoose={() => onChange(key)}
          />
        ))}
      </div>
      {hint && (
        <p id={`${id}-hint`} className="text-[13px] text-ink-2">
          {hint}
        </p>
      )}
      {error && <FieldError id={`${id}-error`}>{error}</FieldError>}
    </fieldset>
  )
}

/** ML-Studio で作ったモデルを選ぶ欄 */
function BundleField({
  value,
  error,
  onChange,
}: {
  value: string
  error: string | undefined
  onChange: (bundle: string) => void
}) {
  const reply = useBundles(true)
  if (reply === null)
    return (
      <p role="status" className="text-[15px] text-ink-2">
        作ったモデルを読んでいます。
      </p>
    )
  if (!reply.ok) return <Alert title="作ったモデルを読めませんでした。">{reply.message}</Alert>
  const usable = reply.body.filter((item) => item.ok)
  if (usable.length === 0)
    return (
      <p role="status" className="text-[15px] text-ink-2">
        ML-Studio で作ったモデルは、まだありません。
      </p>
    )
  return (
    <Field label="作ったモデル" hint="推論の段階にある推論パッケージから選びます。" error={error}>
      {(props) => (
        <Select
          {...props}
          value={usable.some((item) => item.id === value) ? value : ''}
          options={[
            ['', '選んでください'],
            ...usable.map((item): [string, string] => [item.id, item.name]),
          ]}
          onChange={onChange}
        />
      )}
    </Field>
  )
}

/** 測るデータの欄 (前に使ったデータがあれば選び, ほかの場所は書く) */
function DataField({
  theme,
  used,
  data,
  written,
  error,
  onChange,
}: {
  theme: Theme
  used: EvaluationData[]
  data: EvaluationData
  written: boolean
  error: string | undefined
  onChange: (value: Pick<LayersForm, 'data' | 'written'>) => void
}) {
  const chosen = written ? undefined : used.find((item) => item.source === data.source)
  const write = (source: string) =>
    onChange({ data: { source, loader: null, options: null }, written: used.length > 0 })
  return (
    <>
      {used.length > 0 && (
        <Field
          label="測るデータ"
          hint={
            chosen === undefined
              ? '下に場所を書いたデータで測ります。'
              : `このテーマで前に使ったデータです。場所: ${chosen.source}`
          }
        >
          {(props) => (
            <Select
              {...props}
              value={chosen?.source ?? WRITTEN}
              options={[
                ...used.map((item): [string, string] => [
                  item.source,
                  dataLabel(theme, used, item),
                ]),
                [WRITTEN, 'ほかの場所を書く'],
              ]}
              onChange={(source) => {
                const found = used.find((item) => item.source === source)
                if (found === undefined) write('')
                else onChange({ data: found, written: false })
              }}
            />
          )}
        </Field>
      )}
      {chosen === undefined && (
        <div className="flex min-w-0 flex-col items-start gap-2">
          <div className="w-full">
            <Field
              label="データの場所"
              hint="表のファイルか、音声や画像を入れたフォルダの場所です。"
              error={error}
            >
              {(props) => (
                <TextInput
                  {...props}
                  value={data.source}
                  onChange={(event) => write(event.target.value)}
                  className="w-full"
                />
              )}
            </Field>
          </div>
          <FinderChoice onPick={write} />
        </div>
      )}
    </>
  )
}

/** 列か種類の名前を書く欄 (読めた名前を, 書くときの候補にする) */
function ColumnField({
  label,
  hint,
  error,
  value,
  names,
  list,
  onChange,
}: {
  label: string
  hint: ReactNode
  error?: string | undefined
  value: string
  /** 候補の名前 */
  names: readonly string[]
  /** 候補の並びの識別子 */
  list: string
  onChange: (value: string) => void
}) {
  return (
    <>
      <Field label={label} hint={hint} error={error}>
        {(props) => (
          <TextInput
            {...props}
            list={list}
            value={value}
            onChange={(event) => onChange(event.target.value)}
            className="w-64 max-w-full"
          />
        )}
      </Field>
      {/* 名前は書いたとおりに探すので, 前後の空白だけが違うと見つからない */}
      {spacedName(names, value) !== null && (
        <p role="status" className="text-[15px] text-ink">
          {`「${value.trim()}」は、データに書いてある名前と、前か後ろの空白だけが違います。候補から選ぶと、同じ名前になります。`}
        </p>
      )}
    </>
  )
}

/**
 * 層ごとの測定を頼む欄
 *
 * @param theme - テーマ
 * @param items - この問いで頼んだ測定 (前に使ったデータを選べるようにする)
 * @param clues - 手がかりがあるかを言える項目の名前
 * @param value - 欄の値
 * @param starting - 頼んで, 測り始めるのを待っているか
 * @param failure - 測り始められなかった理由 (無ければ null)
 * @param onChange - 欄の値を替える
 * @param onStart - 測り始める
 * @param onCancel - 欄を閉じる
 */
export function LayersRequest({
  theme,
  items,
  clues,
  value,
  starting,
  failure,
  onChange,
  onStart,
  onCancel,
}: {
  theme: Theme
  items: LayersItem[]
  clues: readonly string[]
  value: LayersForm
  starting: boolean
  failure: string | null
  onChange: (value: Partial<LayersForm>) => void
  onStart: (body: LayersBody) => void
  onCancel: () => void
}) {
  const id = useId()
  const root = useRef<HTMLDivElement>(null)
  const [checked, setChecked] = useState(false)
  const [detailed, setDetailed] = useState(false)
  const used = usedData(theme, items)
  // データを何も書いていなければ, 前に使ったものを選んでおく
  const fresh = value.data.source === '' && !value.written ? used[0] : undefined
  const form = fresh === undefined ? value : { ...value, data: fresh }
  const table = useTable(form.data.source, form.data.options)
  const { columns } = table
  const kind = formOfTarget(form, columns)
  const metric = metricOf(form, columns)
  const errors = checked ? layersErrors(form, columns) : {}
  const { target } = form
  const names = columns.map((item) => item.name)
  const listed = columns.find((item) => item.name === target)
  // 手がかりがあるかを言える項目 (まだ読めていなければ空で, 何も添えない)
  const telling = kind === null ? '' : clueLabels(kind, clues)
  const clueless = telling !== '' && metric !== null && !clues.includes(metric.name)
  const submit = () => {
    if (starting) return
    setChecked(true)
    const missing = layersErrors(form, columns)
    if (Object.keys(missing).length === 0) {
      onStart(layersBody(form, table))
      return
    }
    if (missing.limit !== undefined) setDetailed(true)
    requestAnimationFrame(() => {
      const find = (query: string) => root.current?.querySelector<HTMLElement>(query)
      const found = find('[aria-invalid="true"]') ?? find('[data-testid="field-error"]')
      found?.focus({ preventScroll: true })
      found?.scrollIntoView?.({ block: 'center' })
    })
  }
  const columnTexts =
    columns.length === 0
      ? '音声や画像のフォルダでは、中の metadata.csv の列の名前を書いてください。種類ごとのフォルダに分けてあれば「label」と書いてください。'
      : `見つかった列: ${names.map((name) => name.trim()).join('、')}`
  return (
    <div
      ref={root}
      role="group"
      aria-labelledby={`${id}-title`}
      data-testid="layers-form"
      className="flex min-w-0 flex-col gap-4 rounded-lg border border-line bg-bg px-4 py-3"
    >
      <p id={`${id}-title`} className="text-[15px] font-bold text-ink">
        測る内容
      </p>
      <datalist id={`${id}-columns`}>
        {columns.map((item) => (
          <option key={item.name} value={item.name} />
        ))}
      </datalist>
      {/* 頼んだ後に直しても測る内容は替わらないので, 直せないようにする */}
      <fieldset disabled={starting} className="contents">
        <ChoiceField
          legend="測るモデル"
          value={form.model}
          options={[
            ['public', '公開のモデル'],
            ['bundle', 'ML-Studio で作ったモデル'],
          ]}
          onChange={(model) => onChange({ model })}
        />
        {form.model === 'public' ? (
          <Field
            label="モデルの名前"
            hint="Hugging Face での名前（例: facebook/wav2vec2-base）か、保存したモデルのフォルダの場所です。音声、画像、文を読む公開のモデルを測れます。"
            error={errors.name}
          >
            {(props) => (
              <TextInput
                {...props}
                value={form.name}
                onChange={(event) => onChange({ name: event.target.value })}
                className="w-full"
              />
            )}
          </Field>
        ) : (
          <BundleField
            value={form.bundle}
            error={errors.bundle}
            onChange={(bundle) => onChange({ bundle })}
          />
        )}
        <DataField
          theme={theme}
          used={used}
          data={form.data}
          written={form.written}
          error={errors.data}
          onChange={onChange}
        />
        <ColumnField
          label="当てたい答えの列"
          hint={`層の値から、この列に書いてある答えを当てます。${columnTexts}`}
          error={errors.target}
          value={form.target}
          list={`${id}-columns`}
          names={names}
          onChange={(value) => onChange(withTarget(value))}
        />
        {columns.length > 0 &&
          target.trim() !== '' &&
          listed === undefined &&
          spacedName(names, target) === null && (
            <p role="status" className="text-[15px] text-ink">
              {`「${target}」は、見つかった列の中にありません。名前が合っているかを確かめてください。`}
            </p>
          )}
        <ChoiceField
          legend="当てたい答えは、種類か、数か"
          value={kind}
          options={[
            ['classes', '種類（例: 高いか低いか、話者の名前）'],
            ['values', '数（例: 声の高さ、長さ）'],
          ]}
          hint={
            form.form === null && kind !== null
              ? '列の中身を見て選びました。違っていたら、選び直してください。'
              : undefined
          }
          error={errors.form}
          onChange={(next) => onChange({ form: next })}
        />
        {kind === 'classes' && isNumericColumn(columns, target) && (
          <p role="status" className="text-[15px] text-ink">
            {`「${target.trim()}」の初めの何行かは、どれも数です。大きさを当てたいなら、「数」を選んでください。数が種類の番号なら、このままで測れます。`}
          </p>
        )}
        {kind !== null && metric !== null && (
          <Field
            label="測り方の項目"
            hint={`層どうしを、この値で比べます。${
              LAYER_METRICS[kind].some((item) => !clues.includes(item.name)) && telling !== ''
                ? `手がかりがあるかも確かめられるのは、${telling}です。`
                : ''
            }`}
          >
            {(props) => (
              <Select
                {...props}
                value={metric.name}
                options={LAYER_METRICS[kind].map((item) => [item.name, item.label] as const)}
                onChange={(name) => onChange({ metric: name })}
              />
            )}
          </Field>
        )}
        {clueless && (
          <p role="status" className="text-[15px] text-ink">
            {`この項目だけでは、層に手がかりがあるかは分かりません。${metric.weak === undefined ? '' : `${metric.weak}項目なので、層を選ぶ根拠としても弱くなります。`}${telling}でも測って確かめてください。`}
          </p>
        )}
        {metric?.picks === true && (
          <>
            <datalist id={`${id}-values`}>
              {[...new Set(listed?.values)].map((item) => (
                <option key={item} value={item} />
              ))}
            </datalist>
            <ColumnField
              label="見つけたい種類"
              hint="答えの列に書いてあるとおりに書いてください。"
              error={errors.positive}
              value={form.positive}
              list={`${id}-values`}
              names={listed?.values ?? []}
              onChange={(positive) => onChange({ positive })}
            />
          </>
        )}
        <details
          open={detailed}
          onToggle={(event) => setDetailed(event.currentTarget.open)}
          className="min-w-0"
        >
          <summary className="cursor-pointer text-[15px] text-ink">
            細かい設定（変えなくても測れます）
          </summary>
          <div className="mt-3 flex min-w-0 flex-col gap-4 border-l-2 border-line pl-4">
            {form.model === 'public' && (
              <Field
                label="モデルの版"
                hint="Hugging Face での版の名前か番号です。空のままなら、main の版で測ります。"
              >
                {(props) => (
                  <TextInput
                    {...props}
                    value={form.revision}
                    onChange={(event) => onChange({ revision: event.target.value })}
                    className="w-64 max-w-full"
                  />
                )}
              </Field>
            )}
            <ColumnField
              label="まとまりの列"
              hint="同じ人の声のように、同じまとまりのものを見分ける列です（例: 話者）。書くと、同じまとまりのほかのものから答えを当てて、実際より良い値が出るのを防げます。"
              value={form.group_column}
              names={names}
              list={`${id}-columns`}
              onChange={(value) => onChange({ group_column: value })}
            />
            <ColumnField
              label="番号の列"
              hint="1 件ずつを見分ける番号か名前の列です。データが件数の上限より多いときに、測る件を選ぶのに使います。空のままなら、データの中の順番を使います。"
              value={form.id_column}
              names={names}
              list={`${id}-columns`}
              onChange={(value) => onChange({ id_column: value })}
            />
            <Field
              label="件数の上限"
              hint="空のままなら 10,000 件までで測ります。減らすと早く終わりますが、値の幅は広がります。"
              error={errors.limit}
            >
              {(props) => (
                <TextInput
                  {...props}
                  inputMode="numeric"
                  value={form.limit}
                  onChange={(event) => onChange({ limit: event.target.value })}
                  className="w-28"
                />
              )}
            </Field>
            <div className="flex min-w-0 flex-col gap-1.5">
              <label className="inline-flex items-center gap-2 text-[15px] text-ink">
                <input
                  type="checkbox"
                  checked={form.untrained}
                  aria-describedby={`${id}-untrained`}
                  onChange={(event) => onChange({ untrained: event.target.checked })}
                  className="size-4 shrink-0 accent-accent"
                />
                まだ何も学習していない、同じ形のモデルとも比べる
              </label>
              <p id={`${id}-untrained`} className="text-[13px] text-ink-2">
                重みを乱数にしたモデルです。比べると、手がかりが学習で身に付いたものかが分かります。測る時間は約
                2 倍になります。
              </p>
            </div>
          </div>
        </details>
      </fieldset>
      {failure !== null && (
        <Alert tone="bad" title="測り始められませんでした。">
          <p className="break-words">{failure}</p>
        </Alert>
      )}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <button type="button" aria-disabled={starting} onClick={submit} className={SECONDARY}>
          {starting ? '測る準備をしています。' : '測り始める'}
        </button>
        {!starting && (
          <button type="button" onClick={onCancel} className={`text-[15px] ${LINK}`}>
            やめる
          </button>
        )}
      </div>
      <p role="status" className="text-[13px] text-ink-2">
        {starting
          ? '測る前に、データの中身を確かめています。データが大きいと数分かかります。測り始めるまで、この画面を開いたままにしてください。'
          : ''}
      </p>
    </div>
  )
}
