import { useRef, useState } from 'react'
import type { FormEvent } from 'react'

import { plainClick } from './lib/click'
import { useHere } from './lib/here'
import {
  isUnsure,
  readStart,
  sendStart,
  settleStart,
  startErrors,
  writeStart,
  type StartForm,
} from './lib/start'
import { HOME_PATH } from './stages'
import { Alert, Card, Field, LINK, PRIMARY, TextArea } from './ThemeParts'

/**
 * 問いから始める画面. 目指すことと, 使う範囲と, 最初の問いを書いて始める. 問題はまだ作らない.
 * 初めて使う人が開くので, 「テーマ」の語は使わない
 *
 * @param onStarted - 始められた (始めたテーマの識別子を渡す)
 * @param onLeave - 始めずにホームへ戻る
 */
export function StartPage({
  onStarted,
  onLeave,
}: {
  onStarted: (theme: string) => void
  onLeave: () => void
}) {
  const [form, setForm] = useState(readStart)
  const [checked, setChecked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  // 送ったが返事が届かず, 始められたかが分からないか
  const unsure = useRef(isUnsure())
  const here = useHere()
  const root = useRef<HTMLFormElement>(null)
  const errors = checked ? startErrors(form) : {}
  const change = (value: Partial<StartForm>) => {
    const next = { ...form, ...value }
    setForm(next)
    writeStart(next, unsure.current)
  }
  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (busy) return
    setChecked(true)
    if (Object.keys(startErrors(form)).length > 0) {
      requestAnimationFrame(() =>
        root.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus(),
      )
      return
    }
    setBusy(true)
    setFailure(null)
    // 返事を待っている間に離れても, 開き直したときに 2 つ目を作らないようにする
    writeStart(form, true)
    const reply = await sendStart(form, unsure.current)
    setBusy(false)
    if (!reply.ok) {
      unsure.current ||= reply.status === null
      settleStart(form, form, unsure.current)
      setFailure(reply.message)
      return
    }
    settleStart(form, null)
    if (here.current) onStarted(reply.body.id)
  }
  return (
    <div className="h-full overflow-auto bg-bg">
      <main className="mx-auto max-w-[800px] px-6 py-6 max-sm:px-4">
        <form
          ref={root}
          noValidate
          onSubmit={(event) => void submit(event)}
          className="flex min-w-0 flex-col gap-5"
        >
          <header>
            <h1 className="text-[28px] leading-tight font-bold max-sm:text-[24px]">
              問いから始める
            </h1>
            <p className="mt-1 text-[15px] text-ink-2">
              何を予測するかが決まっていなくても始められます。まず、今どうなっているかを確かめる問いを
              1 つ書いてください。答えが分かったら、次の問いへ進みます。
            </p>
          </header>
          {/* 送っている間に書いた文は送られずに消えるので, 書けないようにする */}
          <fieldset disabled={busy} className="contents">
            <Card title="目指すこと" lead="この問いの答えを、何のために使うかです。">
              <Field
                label="目指すこと"
                titled
                hint="例えば「店の売り切れを減らす」のように書きます。"
                error={errors.goal}
              >
                {(props) => (
                  <TextArea
                    {...props}
                    rows={1}
                    value={form.goal}
                    onChange={(event) => change({ goal: event.target.value })}
                  />
                )}
              </Field>
              <Field
                label="使う範囲"
                hint="答えを、どこで、誰が使うかです。書かなくても進められます。"
              >
                {(props) => (
                  <TextArea
                    {...props}
                    rows={1}
                    value={form.scope}
                    onChange={(event) => change({ scope: event.target.value })}
                  />
                )}
              </Field>
            </Card>
            <Card
              title="最初の問い"
              lead="目指すことのために、今どうなっているかを確かめる問いです。"
            >
              <Field
                label="最初の問い"
                titled
                hint="例えば「先月、売り切れはどの店で何回あったか」のように書きます。"
                error={errors.text}
              >
                {(props) => (
                  <TextArea
                    {...props}
                    rows={1}
                    value={form.text}
                    onChange={(event) => change({ text: event.target.value })}
                  />
                )}
              </Field>
            </Card>
          </fieldset>
          <div className="flex flex-col items-start gap-3">
            {failure !== null && (
              <Alert tone="bad" title="始められませんでした。">
                <p>{failure}</p>
                <p className="text-[13px] text-ink-2">書いた文は、このブラウザに残っています。</p>
              </Alert>
            )}
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <button type="submit" disabled={busy} className={PRIMARY}>
                {busy ? '始めています。' : 'この問いで始める'}
              </button>
              <a
                href={HOME_PATH}
                onClick={(event) => plainClick(event, onLeave)}
                className={`text-[15px] ${LINK}`}
              >
                やめて戻る
              </a>
            </div>
            <p className="text-[13px] text-ink-2">書きかけは、このブラウザに残ります。</p>
          </div>
        </form>
      </main>
    </div>
  )
}
