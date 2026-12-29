import { Trash2 } from 'lucide-react'
import { useLayoutEffect, useRef, useState } from 'react'

import { DANGER, Dialog, SECONDARY } from './Dialog'
import { readOpenDraft } from './lib/openAnswer'
import { tablesOf, type Theme } from './lib/themes'
import { Alert, LINK } from './ThemeParts'

// 今ある問題が 1 つも付いていないテーマを消すボタンと, 消す前の確認. 間違えて始めたものが, ホームに残り続けない
// ようにする

/** テーマと一緒に消える物の文の並び */
function goneTexts(theme: Theme): string[] {
  const { questions, evaluations } = theme
  const conclusions = questions.flatMap((item) => item.conclusions)
  const tables = conclusions.flatMap((item) => tablesOf(item.evidence)).length
  const drafts = questions.filter(
    (item) => Object.keys(readOpenDraft(theme, item)).length > 0,
  ).length
  return [
    `目指すこと「${theme.goal}」`,
    ...(questions.length > 0 ? [`問い ${questions.length} 個`] : []),
    ...(conclusions.length > 0
      ? [
          `確定した答え ${conclusions.length} 個${tables > 0 ? `（数の表 ${tables} 個も消えます）` : ''}`,
        ]
      : []),
    ...(evaluations.length > 0
      ? [
          `答えの測り方 ${evaluations.length} 個${evaluations.some((item) => item.set_aside !== null) ? '（評価用に取り分けたデータも消えます）' : ''}`,
        ]
      : []),
    ...(drafts > 0 ? ['このブラウザに残っている書きかけ'] : []),
  ]
}

/**
 * テーマを消すボタン. 押すと, 何が消えるかを出して確かめる
 *
 * @param theme - 今ある問題が 1 つも付いていないテーマ
 * @param onRemove - 消す (消せなければ理由を返す. 消せたら, 画面を移って null を返す)
 */
export function DeleteTheme({
  theme,
  onRemove,
}: {
  theme: Theme
  onRemove: () => Promise<string | null>
}) {
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const cancel = useRef<HTMLButtonElement>(null)
  const close = () => {
    // 消している間は閉じない (消せたかを見せるため)
    if (busy) return
    setAsking(false)
    setError(null)
  }
  const remove = async () => {
    setBusy(true)
    setError(null)
    const reason = await onRemove()
    setBusy(false)
    setError(reason)
  }
  // 消している間はボタンを押せないので, focus が外れている. また押せるように描き直した後に戻す
  useLayoutEffect(() => {
    if (error !== null) cancel.current?.focus()
  }, [error])
  return (
    <>
      <button
        type="button"
        onClick={() => setAsking(true)}
        className={`inline-flex items-center gap-1 self-start text-[15px] ${LINK}`}
      >
        <Trash2 size={14} aria-hidden />
        このテーマを消す
      </button>
      {asking && (
        <Dialog
          title="このテーマを消しますか"
          testId="delete-theme"
          onCancel={close}
          buttons={
            <>
              <button
                ref={cancel}
                type="button"
                onClick={close}
                disabled={busy}
                className={SECONDARY}
                autoFocus
              >
                やめる
              </button>
              <button
                type="button"
                onClick={() => void remove()}
                disabled={busy}
                className={DANGER}
              >
                {busy ? '消しています。' : '消す'}
              </button>
            </>
          }
        >
          {error !== null && <Alert tone="bad" title={error} />}
          <p>次の物が消えます。元に戻せません。</p>
          <ul aria-label="消える物" className="list-disc pl-5 break-words">
            {goneTexts(theme).map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </Dialog>
      )}
    </>
  )
}
