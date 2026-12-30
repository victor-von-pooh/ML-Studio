import { FolderSearch } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { callApi } from './lib/themes'
import { FieldError, LINK, SECONDARY } from './ThemeParts'

// データの場所を, 手で書く代わりに Finder で選ぶ部品

/** Finder のダイアログで選ぶもの */
export type FinderKind = 'folder' | 'file'

const FINDER = '/api/infer/finder'

/** データの場所を Finder のダイアログで選ぶボタン (使える環境でだけ出す) */
export function FinderChoice({
  kinds = ['folder', 'file'],
  onPick,
}: {
  /** 選べるもの */
  kinds?: readonly FinderKind[]
  onPick: (path: string) => void
}) {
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
      {kinds.map((kind) => (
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
