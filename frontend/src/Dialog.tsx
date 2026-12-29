import { useEffect, useId, useRef, useState } from 'react'
import type { ReactNode } from 'react'

// 確かめてから進めるダイアログの枠と, その中のボタン

export const FOCUS =
  'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

/** 消すボタン (取り消せない操作なので赤の文字) と, やめるボタン */
export const DANGER = `inline-flex items-center gap-2 rounded-md border border-line bg-surface px-4 py-2 text-[15px] font-bold text-critical-text hover:bg-critical/10 disabled:cursor-not-allowed disabled:opacity-50 ${FOCUS}`
export const SECONDARY = `inline-flex items-center gap-2 rounded-md border border-line bg-surface px-4 py-2 text-[15px] font-medium text-ink hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-50 ${FOCUS}`

/**
 * 画面の残りを操作させない (モーダルの) ダイアログ. 閉じるには, 部品を外す. 外すと, 開く前に操作していた所へ
 * focus を戻す
 *
 * @param title - 見出し
 * @param testId - テストで探す目印
 * @param onCancel - Esc を押したとき
 * @param buttons - 下に並べるボタン
 * @param children - 中身
 */
export function Dialog({
  title,
  testId,
  onCancel,
  buttons,
  children,
}: {
  title: string
  testId: string
  onCancel: () => void
  buttons: ReactNode
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  // 開く前に操作していた所 (閉じたら戻す)
  const [before] = useState(() => document.activeElement)

  // 開いたらモーダルにし, 閉じたら (部品を外したら) 開く前の所へ focus を戻す
  useEffect(() => {
    const dialog = ref.current
    if (dialog && !dialog.open) {
      if (typeof dialog.showModal === 'function') dialog.showModal()
      else dialog.setAttribute('open', '')
    }
    return () => {
      window.requestAnimationFrame(() => {
        // 開いた所が作り直されて無いときは, 同じ目印 (data-return) の要素に戻す
        const mark = before instanceof HTMLElement ? before.dataset.return : undefined
        if (before instanceof HTMLElement && before.isConnected) before.focus()
        else if (mark) document.querySelector<HTMLElement>(`[data-return="${mark}"]`)?.focus()
      })
    }
  }, [before])

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      data-testid={testId}
      onCancel={(event) => {
        // 閉じるかどうかは, 開いた側が決める
        event.preventDefault()
        onCancel()
      }}
      className="m-auto w-[min(48rem,92vw)] rounded-lg border border-line bg-surface p-0 text-ink backdrop:bg-black/40"
    >
      <div className="border-b border-line px-5 py-3">
        <h2 id={titleId} className="text-[17px] font-bold break-words">
          {title}
        </h2>
      </div>
      <div className="flex max-h-[70vh] flex-col gap-5 overflow-auto px-5 py-4 text-[15px]">
        {children}
      </div>
      <div className="flex flex-wrap justify-end gap-3 border-t border-line px-5 py-3">
        {buttons}
      </div>
    </dialog>
  )
}
