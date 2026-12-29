import { useCallback, useId, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'

import { LimitsField } from './LimitsField'
import { nameOf, useScreenNames } from './lib/names'
import { premiseTables, tableLimits } from './lib/numbers'
import {
  isSameAnswer,
  makingText,
  openBody,
  openDraftAfter,
  openErrors,
  openForm,
  readOpenDraft,
  wayOf,
  writeOpenDraft,
  writtenTexts,
  type OpenBody,
  type OpenForm,
  type OpenSent,
} from './lib/openAnswer'
import { latestOf, nextChoiceOf, themeChanges, type Question, type Theme } from './lib/themes'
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

/** 送った後に出す知らせ */
type Notice = { kind: 'changed'; texts: string[] } | { kind: 'failed'; message: string }

/**
 * 問題を付けずに答える欄. 書きかけはこのブラウザに残し, 確定できたら消す
 *
 * @param theme - テーマ
 * @param question - 問題の付いていない問い
 * @param asking - 次の問いへ進むために開いたか (答えを直していなければ, 次の問いの欄だけを出す)
 * @param focuses - 開いたときに, 初めの欄へ focus を移すか
 * @param main - 画面の中で次に押すものか (塗りのボタンにする)
 * @param onSend - 送る (`makes` が真なら, 次の問いの問題も作る. `read` は, 名前の表を読めた上で書いたか)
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
  onSend: (body: OpenBody, makes: boolean, read: boolean) => Promise<OpenSent>
  onClose: (next: string | null) => void
}) {
  const names = useScreenNames()
  const texts = names?.number_limits ?? {}
  const id = useId()
  const root = useRef<HTMLFormElement>(null)
  const alert = useRef<HTMLDivElement>(null)
  // 触った欄だけを持ち, 触っていない欄は今の答えに合わせる
  const [touched, setTouched] = useState(() => readOpenDraft(theme, question))
  const [checked, setChecked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<Notice | null>(null)
  const form: OpenForm = { ...openForm(question, texts), ...touched }
  const errors = checked ? openErrors(question, form, texts) : {}
  const same = isSameAnswer(question, form, texts)
  const short = asking && same
  const asks = form.nextText.trim() !== ''
  const measure = nextChoiceOf(question, form.nextMeasure)
  const making = makingText(theme, measure ?? question, '次の問い')
  // 引き継ぐ元の問題が全て消えていると, 問題は作れない
  const way = making === null ? 'question' : wayOf(form)
  const makes = asks && way === 'problem'
  const premises = premiseTables(theme, question)
  // 押したボタンは欄に替わるので, 初めの欄へ focus を移す (書きかけがあって初めから開いているときは, 移さない)
  useLayoutEffect(() => {
    if (focuses) root.current?.querySelector<HTMLElement>('textarea')?.focus()
  }, [focuses])
  // 出した知らせか, 足りない欄まで画面を戻す
  const bring = useCallback((find: () => Element | null | undefined) => {
    requestAnimationFrame(() => find()?.scrollIntoView?.({ block: 'center' }))
  }, [])
  const keep = (next: Partial<OpenForm>) => {
    setTouched(next)
    writeOpenDraft(theme, question, next)
  }
  const change = (value: Partial<OpenForm>) => keep({ ...touched, ...value })
  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (busy) return
    setChecked(true)
    if (Object.keys(openErrors(question, form, texts)).length > 0) {
      bring(() => root.current?.querySelector('[data-testid="field-error"]'))
      return
    }
    setBusy(true)
    setNotice(null)
    const body = openBody(question, form, texts)
    const sent = await onSend(body, makes, names?.number_limits !== undefined)
    setBusy(false)
    if (sent.status === 'saved') {
      writeOpenDraft(theme, question, {})
      onClose(sent.next)
      return
    }
    if (sent.status === 'changed') {
      keep(openDraftAfter(question, body, form, touched, sent.now))
      setChecked(false)
      setNotice({ kind: 'changed', texts: themeChanges(theme, sent.now, question.id, names) })
    } else setNotice({ kind: 'failed', message: sent.message })
    bring(() => alert.current)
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
        <div ref={alert}>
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
            forms={form.tables}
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
            value={measure?.choice ?? null}
            left={form.nextKind === 'usable' && question.line !== null ? '線' : null}
            disabled={busy}
            onChange={(nextMeasure) => change({ nextMeasure })}
          />
          {making === null ? (
            <UnmakableNote />
          ) : (
            <NextWayField value={way} making={making} onChange={(next) => change({ way: next })} />
          )}
        </>
      )}
      <div className="flex flex-col items-start gap-2">
        {notice?.kind === 'failed' && (
          <div ref={alert} className="w-full">
            <Alert tone="bad" title="確定できませんでした。">
              <p>{notice.message}</p>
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
                writeOpenDraft(theme, question, {})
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
          writeOpenDraft(theme, question, {})
          setDraft({})
        }}
        className={LINK}
      >
        書きかけを消す
      </button>
    </div>
  )
}
