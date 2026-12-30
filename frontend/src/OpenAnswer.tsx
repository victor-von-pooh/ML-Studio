import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'

import { BeginField } from './BeginField'
import { BackToLayers, LayersCard } from './LayersCard'
import { LimitsField } from './LimitsField'
import { beginOptions, chosenBegin, nextLayers, startBody } from './lib/begin'
import { nameOf, useScreenNames } from './lib/names'
import { isMeasured, premiseTables, tableLimits } from './lib/numbers'
import {
  dropOpenDraft,
  isOutdated,
  isSameAnswer,
  keepOpenDraft,
  makingText,
  openBody,
  openDraftAfter,
  openErrors,
  readOpenDraft,
  readSeen,
  seenOf,
  wayOf,
  writeOpenDraft,
  writtenForm,
  writtenTexts,
  type OpenBody,
  type OpenForm,
  type OpenSent,
} from './lib/openAnswer'
import {
  latestOf,
  nextChoiceOf,
  themeChanges,
  type LayerStart,
  type Question,
  type Theme,
} from './lib/themes'
import { NumbersFields, PremiseTablesView } from './Numbers'
import {
  Alert,
  CompareField,
  Field,
  KindField,
  LINK,
  NextMeasureField,
  NextWayField,
  PRIMARY,
  SECONDARY,
  TextArea,
  UnmakableNote,
} from './ThemeParts'

// 問題を付けずに, 分かったことを書いて問いに答える欄. モデルを作る前の問い (今どうなっているかなど) に答えて,
// 次の問いへ進めるようにする

/** 作る問題の始まり方 (`layer` は, モデルを組む元にする層. 使わなければ null) */
export interface Making {
  layer: LayerStart | null
}

/** 送った後に出す知らせ */
type Notice =
  { kind: 'changed'; texts: string[] } | { kind: 'failed'; message: string; conflict: boolean }

/**
 * 問題を付けずに答える欄. 書きかけはこのブラウザに残し, 確定できたら消す
 *
 * @param theme - テーマ
 * @param question - 問題の付いていない問い
 * @param asking - 次の問いへ進むために開いたか (答えを直していなければ, 次の問いの欄だけを出す)
 * @param focuses - 開いたときに, 初めの欄へ focus を移すか
 * @param main - 画面の中で次に押すものか (塗りのボタンにする)
 * @param onSend - 送る (`making` があれば, 次の問いの問題も作る. `read` は, 名前の表を読めた上で書いたか. `onSaved`
 *   は, 答えを残せて画面を移る前に呼ぶ)
 * @param onClose - 欄を閉じる (`next` は足した次の問いの識別子. 足していなければ null)
 */
export function OpenAnswerForm({
  theme,
  question,
  asking,
  focuses,
  main,
  onSend,
  onClose,
}: {
  theme: Theme
  question: Question
  asking: boolean
  focuses: boolean
  main: boolean
  onSend: (
    body: OpenBody,
    making: Making | null,
    read: boolean,
    onSaved: () => void,
  ) => Promise<OpenSent>
  onClose: (next: string | null) => void
}) {
  const names = useScreenNames()
  const texts = names?.number_limits ?? {}
  const id = useId()
  const layersId = `${id}-layers`
  const root = useRef<HTMLFormElement>(null)
  const alert = useRef<HTMLDivElement>(null)
  // 触った欄だけを持ち, 触っていない欄は今の答えに合わせる
  const [touched, setTouched] = useState(() => readOpenDraft(theme, question))
  // 答えの欄を触り始めたときの, 確定した答えの番号
  const [seen, setSeen] = useState(() => readSeen(theme, question))
  const [checked, setChecked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<Notice | null>(null)
  const form = writtenForm(question, texts, touched, seen)
  const errors = checked ? openErrors(question, form, texts) : {}
  const same = isSameAnswer(question, form, texts)
  // 返事が届かなかっただけで自分の答えが残っていたときは, 書きかけと同じなので知らせない
  const outdated = !same && isOutdated(question, touched, seen)
  // 次の問いの欄だけを出すか. 書いている間に前の答えと同じ文に戻っても, 書いている欄が消えないように, 1 度出したら
  // 出したままにする
  const [short, setShort] = useState(asking && same)
  if (short && !same) setShort(false)
  const asks = form.nextText.trim() !== ''
  const measure = nextChoiceOf(question.next_choices, form.nextMeasure)
  // 今の答えに付けた表で選んだ層も, 確定すると次の問いの前提になる
  const layers = nextLayers(question, form.tables)
  const options = beginOptions(theme, measure ?? question, layers)
  const begin = chosenBegin(options, form.begin)
  const making = makingText(theme, measure ?? question, '次の問い', begin?.layer, layers)
  // 引き継ぐ元の問題が全て消えていると, 問題は作れない
  const way = making === null ? 'question' : wayOf(form)
  const makes = asks && way === 'problem'
  const premises = premiseTables(theme, question)
  // 押したボタンは欄に替わるので, 初めの欄へ focus を移す (書きかけがあって初めから開いているときは, 移さない)
  useLayoutEffect(() => {
    if (focuses) root.current?.querySelector<HTMLElement>('textarea')?.focus()
  }, [focuses])
  useEffect(() => keepOpenDraft(theme, question, touched, seen), [theme, question, touched, seen])
  // 出した知らせか, 足りない欄まで画面を戻す
  const bring = useCallback((find: () => HTMLElement | null | undefined) => {
    requestAnimationFrame(() => {
      const found = find()
      found?.focus({ preventScroll: true })
      found?.scrollIntoView?.({ block: 'center' })
    })
  }, [])
  // 知らせは, 返事を待った後の描き直しで出るので, 出た後に戻す
  useLayoutEffect(() => {
    if (notice !== null) bring(() => alert.current)
  }, [notice, bring])
  const keep = (next: Partial<OpenForm>, from: number | null) => {
    setTouched(next)
    setSeen(from)
    writeOpenDraft(theme, question, next, from)
  }
  const change = (value: Partial<OpenForm>) =>
    keep({ ...touched, ...value }, outdated ? seen : seenOf(question))
  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (busy) return
    setChecked(true)
    if (Object.keys(openErrors(question, form, texts)).length > 0) {
      // 数の表に行が無いときのように, 直す欄が 1 つに決まらなければ, 理由の文まで戻す
      const find = (query: string) => root.current?.querySelector<HTMLElement>(query)
      bring(() => find('[aria-invalid="true"]') ?? find('[data-testid="field-error"]'))
      return
    }
    setBusy(true)
    setNotice(null)
    const body = openBody(question, form, texts)
    const sent = await onSend(
      body,
      makes ? { layer: startBody(begin) } : null,
      names?.number_limits !== undefined,
      () => dropOpenDraft(theme, question, touched),
    )
    setBusy(false)
    if (sent.status === 'saved') {
      onClose(sent.next)
      return
    }
    if (sent.status === 'changed') {
      const next = openDraftAfter(question, body, form, touched, seen, sent.now)
      keep(next.touched, next.seen)
      setChecked(false)
      setNotice({ kind: 'changed', texts: themeChanges(theme, sent.now, question.id, names) })
    } else setNotice({ kind: 'failed', message: sent.message, conflict: sent.conflict })
  }
  const nextAction = asks && !makes ? '次の問いを足す' : '次の問いへ進む'
  const describe = nameOf(names?.question_kinds, 'describe')
  return (
    <form
      ref={root}
      noValidate
      aria-label={short ? '次の問いへ進む' : 'この問いの答え'}
      onSubmit={(event) => void submit(event)}
      className="flex min-w-0 flex-col gap-5 border-t border-line pt-4"
    >
      {notice?.kind === 'changed' && (
        <div ref={alert} tabIndex={-1}>
          <Alert title="この画面を開いた後に、変わった所があります。">
            <ul className="list-disc pl-5">
              {notice.texts.map((text) => (
                <li key={text}>{text}</li>
              ))}
            </ul>
            <p>
              書いた文はそのまま残しています。変わった所を確かめてから、もう一度確定してください。
            </p>
          </Alert>
        </div>
      )}
      {outdated && (
        <Alert title="書きかけの後に、この問いの答えが確定されています。">
          <p className="break-words">{`今の答えは、「${latestOf(question)?.answer ?? ''}」です。`}</p>
          <p>
            下の欄は、書きかけたときのままです。確定すると、書きかけが新しい答えになり、今の答えも残ります。
          </p>
        </Alert>
      )}
      {/* 送っている間に書いた文は送られずに消えるので, 書けないようにする */}
      <fieldset disabled={busy} className="contents">
        {!short && (
          <>
            {question.kind !== 'describe' && (
              <p className="text-[15px] text-ink-2">
                {`問題を作らずに答えると、問い方は「${describe}」に替わります。「${nameOf(names?.question_kinds, question.kind)}」を決めるには、問題を作ってモデルを測ってください。`}
              </p>
            )}
            {premises.length > 0 && (
              <section aria-labelledby={`${id}-premises`} className="flex min-w-0 flex-col gap-2">
                <h4 id={`${id}-premises`} className="text-[15px] font-bold text-ink">
                  前提の問いの数
                </h4>
                <PremiseTablesView items={premises} />
              </section>
            )}
            {question.kind === 'describe' && (
              <LayersCard
                id={layersId}
                theme={theme}
                question={question}
                draft={form.layers}
                tables={form.tables}
                sending={busy}
                nested
                onChange={change}
              />
            )}
            <Field
              label="分かったこと"
              hint="この問いへの答えを、1 つか 2 つの文で書いてください。"
              error={errors.answer}
            >
              {(props) => (
                <TextArea
                  {...props}
                  rows={2}
                  value={form.answer}
                  onChange={(event) => change({ answer: event.target.value })}
                />
              )}
            </Field>
            <NumbersFields
              tables={form.tables}
              checked={checked}
              onChange={(tables) => change({ tables })}
            />
            <section aria-labelledby={`${id}-limits`} className="flex min-w-0 flex-col gap-2">
              <div>
                <h4 id={`${id}-limits`} className="text-[15px] font-bold text-ink">
                  限界
                </h4>
                <p className="text-[13px] text-ink-2">
                  この答えが当てはまらない場合や、まだ確かめていないことです。
                </p>
              </div>
              <LimitsField
                fixed={tableLimits(form.tables, texts)}
                limits={form.limits}
                onChange={(limits) => change({ limits })}
              />
            </section>
          </>
        )}
        <Field
          label="次の問い"
          hint={`答えが出て、次に確かめたくなったことです。${same ? '' : '空のままなら、答えだけを確定します。'}`}
          error={errors.nextText}
        >
          {(props) => (
            <TextArea
              {...props}
              rows={1}
              value={form.nextText}
              onChange={(event) => change({ nextText: event.target.value })}
            />
          )}
        </Field>
        {asks && (
          <>
            <KindField
              legend="次の問い方"
              value={form.nextKind}
              onChange={(nextKind) => change({ nextKind })}
            />
            {form.nextKind === 'choose' && (
              <CompareField
                value={form.nextCompare}
                error={errors.nextCompare}
                onChange={(nextCompare) => change({ nextCompare })}
              />
            )}
            <NextMeasureField
              theme={theme}
              question={question}
              choices={question.next_choices}
              chosen={form.nextMeasure}
              left={form.nextKind === 'usable' && question.line !== null ? '線' : null}
              disabled={busy}
              onChange={(nextMeasure) => change({ nextMeasure })}
            />
            {making === null ? (
              <UnmakableNote />
            ) : (
              <NextWayField
                value={way}
                making={making}
                onChange={(next) => change({ way: next })}
              />
            )}
            {makes && (
              <BeginField
                options={options}
                chosen={begin}
                disabled={busy}
                onChange={(next) => change({ begin: next })}
              />
            )}
          </>
        )}
      </fieldset>
      <div className="flex flex-col items-start gap-2">
        {notice?.kind === 'failed' && (
          <div ref={alert} tabIndex={-1} className="w-full">
            <Alert tone="bad" title="確定できませんでした。">
              <p>{notice.message}</p>
              {notice.conflict && form.tables.some(isMeasured) && <BackToLayers id={layersId} />}
              <p className="text-[13px] text-ink-2">書いた文は、このブラウザに残っています。</p>
            </Alert>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <button type="submit" disabled={busy} className={main ? PRIMARY : SECONDARY}>
            {busy
              ? '確定しています。'
              : same
                ? nextAction
                : asks
                  ? `確定して${nextAction}`
                  : '確定する'}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => onClose(null)}
            className={`text-[15px] ${LINK}`}
          >
            閉じる
          </button>
          {Object.keys(touched).length > 0 && (
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                // ほかの画面で書いた続きは, ここに出ていないので消さない
                dropOpenDraft(theme, question, touched)
                onClose(null)
              }}
              className={`text-[15px] ${LINK}`}
            >
              書きかけを消して閉じる
            </button>
          )}
        </div>
        <p role="status" className="text-[13px] text-ink-2">
          {busy && makes
            ? '次の問いの問題を作っています。データが大きいと、しばらくかかります。'
            : latestOf(question) !== null && !same
              ? '確定すると、前の答えも残ります。書きかけは、このブラウザに残ります。'
              : '書きかけは、このブラウザに残ります。'}
        </p>
      </div>
    </form>
  )
}

/**
 * 問題が付いて欄を出さなくなった問いに残っている書きかけ. 書いた文を失わないように, 読んで写せるようにする
 *
 * @param theme - テーマ
 * @param question - 問題の付いた問い
 */
export function LeftDraft({ theme, question }: { theme: Theme; question: Question }) {
  const [draft, setDraft] = useState(() => readOpenDraft(theme, question))
  const written = [
    draft.answer,
    ...(draft.tables ?? []).flatMap(writtenTexts),
    ...(draft.limits ?? []),
    draft.nextText,
  ].filter((text): text is string => text !== undefined && text.trim() !== '')
  if (written.length === 0) return null
  return (
    <div
      data-testid="left-draft"
      className="flex min-w-0 flex-col items-start gap-2 rounded-lg border border-line bg-bg px-4 py-3 text-[15px]"
    >
      <p className="text-ink-2">
        問題を付ける前の書きかけが残っています。使うときは、問題のページで答えを書くときに写してください。
      </p>
      <ul className="w-full list-disc pl-5 break-words text-ink">
        {written.map((text, index) => (
          <li key={index} className="whitespace-pre-line">
            {text}
          </li>
        ))}
      </ul>
      <button
        type="button"
        onClick={() => {
          dropOpenDraft(theme, question, draft)
          setDraft({})
        }}
        className={LINK}
      >
        書きかけを消す
      </button>
    </div>
  )
}
