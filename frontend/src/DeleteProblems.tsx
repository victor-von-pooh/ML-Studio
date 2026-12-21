import { LoaderCircle, TriangleAlert } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import type { ReactNode } from 'react'

import {
  deleteProblem,
  readOwned,
  registrationsOf,
  totalOf,
  type ProblemOwned,
} from './lib/deleteProblems'

// ホームから問題を消す前の確認のダイアログ (docs/DESIGN.md 12 の節の「問題を消す」)

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

/** 消すボタン (取り消せない操作なので赤の文字) と, やめるボタン */
const DANGER = `inline-flex items-center gap-2 rounded-md border border-line bg-surface px-4 py-2 text-[15px] font-bold text-critical-text hover:bg-critical/10 disabled:cursor-not-allowed disabled:opacity-50 ${FOCUS}`
const SECONDARY = `inline-flex items-center gap-2 rounded-md border border-line bg-surface px-4 py-2 text-[15px] font-medium text-ink hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-50 ${FOCUS}`

/** 消す問題 */
export interface DeleteTarget {
  id: string
  name: string
}

/** 1 つの問題を数えた結果 */
type Counted = { target: DeleteTarget } & ({ owned: ProblemOwned } | { error: string })

/** ダイアログの進み */
type Phase =
  | { kind: 'counting'; done: number }
  | { kind: 'ready' }
  | { kind: 'deleting'; done: number }
  /** 消し終えた (消せなかった問題と理由の並び) */
  | { kind: 'finished'; failures: { id: string; name: string; detail: string }[] }

/** 小さな見出しと中身 */
function Part({ title, children }: { title: string; children: ReactNode }) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="flex flex-col gap-2">
      <h3 id={id} className="text-[15px] font-bold">
        {title}
      </h3>
      {children}
    </section>
  )
}

/** 表の見出しの欄と中身の欄 */
const TH = 'py-1 pr-4 text-left text-[13px] font-medium text-ink-2'
const TD = 'py-1 pr-4 align-top'

/**
 * 問題を消す前の確認のダイアログ. 開くと 1 つずつ一緒に消える物を数え, 「消す」で 1 つずつ順に消す.
 * 消し終えたら `onDeleted` に消せた問題の識別子を渡す (一覧を読み直すため). 全て消せたら閉じ,
 * 消せなかった問題があれば, その名前と理由を出したまま開いておく
 */
export function DeleteProblemsDialog({
  targets,
  onClose,
  onDeleted,
}: {
  targets: DeleteTarget[]
  onClose: () => void
  onDeleted: (ids: string[]) => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const folderId = useId()
  const [counted, setCounted] = useState<Counted[]>([])
  const [phase, setPhase] = useState<Phase>({ kind: 'counting', done: 0 })
  const [folders, setFolders] = useState(false)
  // 開く前に操作していた所 (閉じたら戻す)
  const [before] = useState(() => document.activeElement)
  const single = targets.length === 1
  // 消している間は閉じず, 欄も替えさせない (数えている間はやめられる)
  const deleting = phase.kind === 'deleting'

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

  // 1 つずつ数える (問題が多いときに, 段階を一度に呼びすぎないため)
  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      const found: Counted[] = []
      for (const target of targets) {
        const result = await readOwned(target.id, controller.signal)
        if (controller.signal.aborted) return
        found.push({ target, ...result })
        setCounted([...found])
        setPhase({ kind: 'counting', done: found.length })
      }
      setPhase({ kind: 'ready' })
    })()
    return () => controller.abort()
  }, [targets])

  const owned = counted.flatMap((item) => ('owned' in item ? [item.owned] : []))
  const totals = totalOf(owned)
  const removing = totals.filter((stage) => stage.remove.length > 0)
  const keeping = totals.filter((stage) => stage.keep.length > 0)
  const registrations = registrationsOf(totals)
  const errors = counted.flatMap((item) =>
    'error' in item ? [{ id: item.target.id, name: item.target.name, text: item.error }] : [],
  )
  const busy = counted.flatMap((item) =>
    'owned' in item
      ? item.owned.stages.flatMap((stage) =>
          stage.busy
            ? [{ id: item.target.id, name: item.target.name, stage: stage.name, text: stage.busy }]
            : [],
        )
      : [],
  )
  const busyIds = new Set(
    counted.flatMap((item) =>
      'owned' in item && item.owned.stages.some((stage) => stage.busy) ? [item.target.id] : [],
    ),
  )
  // 数えられて途中の処理が無い問題 (消してよい問題)
  const ready = counted.filter((item) => 'owned' in item && !busyIds.has(item.target.id))
  const projects = counted.flatMap((item) =>
    'owned' in item
      ? item.owned.projects.map((folder) => ({
          ...folder,
          id: item.target.id,
          problem: item.target.name,
        }))
      : [],
  )
  const removable = projects.some((folder) => folder.reason === null)
  // 1 つの問題は, 数えられないか途中の処理があれば消さない. まとめて消すときは, 消せる問題だけを消す
  const canDelete =
    phase.kind === 'ready' && ready.length > 0 && (!single || ready.length === targets.length)

  const close = () => {
    if (!deleting) onClose()
  }

  const remove = async () => {
    const failures: { id: string; name: string; detail: string }[] = []
    const deleted: string[] = []
    // 消せない問題 (数えられないか途中の処理がある) は呼ばずに理由を出す
    for (const item of counted) {
      if ('error' in item)
        failures.push({ id: item.target.id, name: item.target.name, detail: item.error })
      else if (busyIds.has(item.target.id)) {
        const reasons = item.owned.stages
          .filter((stage) => stage.busy)
          .map((stage) => `${stage.name}の段階: ${stage.busy}`)
          .join(' ')
        failures.push({
          id: item.target.id,
          name: item.target.name,
          detail: `途中の処理があります。${reasons}`,
        })
      }
    }
    setPhase({ kind: 'deleting', done: 0 })
    let done = 0
    for (const item of ready) {
      const detail = await deleteProblem(item.target.id, folders)
      if (detail === null) deleted.push(item.target.id)
      else failures.push({ id: item.target.id, name: item.target.name, detail })
      done += 1
      setPhase({ kind: 'deleting', done })
    }
    onDeleted(deleted)
    if (failures.length === 0) onClose()
    else setPhase({ kind: 'finished', failures })
  }

  const title = single
    ? `「${targets[0]?.name ?? ''}」を消しますか`
    : `選んだ ${targets.length} 個の問題を消しますか`
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      data-testid="delete-problems"
      onCancel={(event) => {
        // 消している間は Esc で閉じない (結果を見せるため)
        event.preventDefault()
        close()
      }}
      className="m-auto w-[min(48rem,92vw)] rounded-lg border border-line bg-surface p-0 text-ink backdrop:bg-black/40"
    >
      <div className="border-b border-line px-5 py-3">
        <h2 id={titleId} className="text-[17px] font-bold break-words">
          {title}
        </h2>
      </div>
      <div className="flex max-h-[70vh] flex-col gap-5 overflow-auto px-5 py-4 text-[15px]">
        {phase.kind === 'finished' ? (
          <Part title="消せなかった問題">
            <ul className="flex flex-col gap-2">
              {phase.failures.map((failure) => (
                <li
                  key={failure.id}
                  className="rounded-md border border-critical/30 bg-critical/5 px-3 py-2"
                >
                  <span className="font-bold">{`「${failure.name}」`}</span>
                  <p className="text-ink">{failure.detail}</p>
                </li>
              ))}
            </ul>
            {phase.failures.length < targets.length && (
              <p className="text-ink-2">ほかの問題は消しました。</p>
            )}
          </Part>
        ) : (
          <>
            {/* 表があるときだけ表を指す. 表が無ければ取り消せないことだけを伝える */}
            <p>
              {removing.length > 0 ? '下の表の物が消えます。元に戻せません。' : '元に戻せません。'}
            </p>
            {phase.kind === 'counting' && (
              <p role="status" className="flex items-center gap-2 text-ink-2">
                <LoaderCircle
                  size={16}
                  className="animate-spin motion-reduce:animate-none"
                  aria-hidden
                />
                {single
                  ? '一緒に消える物を数えています。'
                  : `一緒に消える物を数えています (${phase.done} / ${targets.length})。`}
              </p>
            )}
            {errors.length > 0 && (
              <div
                role="alert"
                className="flex flex-col gap-1 rounded-md border border-critical/30 bg-critical/5 px-3 py-2"
              >
                {errors.map((error) => (
                  <p key={error.id}>{single ? error.text : `「${error.name}」: ${error.text}`}</p>
                ))}
              </div>
            )}
            {busy.length > 0 && (
              <div
                role="alert"
                className="flex flex-col gap-1 rounded-md border border-label-warn-border bg-label-warn-bg px-3 py-2 text-label-warn-text"
              >
                <p className="flex items-center gap-1.5 font-bold">
                  <TriangleAlert size={16} className="shrink-0" aria-hidden />
                  {single
                    ? '途中の処理があるので、今は消せません。'
                    : '途中の処理がある問題は、消さずに残します。'}
                </p>
                {busy.map((item) => (
                  <p key={`${item.id}-${item.stage}`}>
                    {single
                      ? `${item.stage}の段階: ${item.text}`
                      : `「${item.name}」の${item.stage}の段階: ${item.text}`}
                  </p>
                ))}
              </div>
            )}
            {removing.length > 0 && (
              <Part title="一緒に消える物">
                <table className="w-full border-collapse">
                  <thead>
                    <tr>
                      <th scope="col" className={TH}>
                        段階
                      </th>
                      <th scope="col" className={TH}>
                        種類
                      </th>
                      <th scope="col" className={`${TH} text-right`}>
                        数
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {removing.flatMap((stage) =>
                      stage.remove.map((row, index) => (
                        <tr key={`${stage.stage}-${row.label}`} className="border-t border-line">
                          <td className={`${TD} text-ink-2`}>{index === 0 ? stage.name : ''}</td>
                          <td className={TD}>{row.label}</td>
                          <td className={`${TD} text-right tabular-nums`}>
                            {row.count.toLocaleString()}
                          </td>
                        </tr>
                      )),
                    )}
                  </tbody>
                </table>
                {/* 「…の登録」は一覧から外すだけで, 物のファイルは消えない. 「消える」と読み違えないよう補う */}
                {registrations.length > 0 && (
                  <p data-testid="delete-registrations" className="text-[13px] text-ink-2">
                    {`${registrations.map((label) => `「${label}」`).join('と')}は、段階の一覧から外すだけです。ファイルは消えません。`}
                    {removable &&
                      'ファイルが学習のプロジェクトのフォルダの中にあれば、下の欄に印を付けたときにフォルダと一緒に消えます。'}
                  </p>
                )}
              </Part>
            )}
            {keeping.length > 0 && (
              <Part title="残る物">
                <table className="w-full border-collapse">
                  <thead>
                    <tr>
                      <th scope="col" className={TH}>
                        段階
                      </th>
                      <th scope="col" className={TH}>
                        種類
                      </th>
                      <th scope="col" className={`${TH} text-right`}>
                        数
                      </th>
                      <th scope="col" className={TH}>
                        理由
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {keeping.flatMap((stage) =>
                      stage.keep.map((row, index) => (
                        <tr
                          key={`${stage.stage}-${row.label}-${row.reason}`}
                          className="border-t border-line"
                        >
                          <td className={`${TD} text-ink-2`}>{index === 0 ? stage.name : ''}</td>
                          <td className={TD}>{row.label}</td>
                          <td className={`${TD} text-right tabular-nums`}>
                            {row.count.toLocaleString()}
                          </td>
                          <td className={`${TD} text-ink-2`}>{row.reason ?? '-'}</td>
                        </tr>
                      )),
                    )}
                  </tbody>
                </table>
              </Part>
            )}
            {projects.length > 0 && (
              <Part title="学習のプロジェクトのフォルダ">
                {removable ? (
                  <label className="flex items-start gap-2">
                    <input
                      type="checkbox"
                      checked={folders}
                      onChange={(event) => setFolders(event.target.checked)}
                      disabled={deleting}
                      aria-describedby={folderId}
                      className={`mt-1 size-4 shrink-0 ${FOCUS}`}
                    />
                    <span className="font-medium">学習のプロジェクトのフォルダも消す</span>
                  </label>
                ) : null}
                <p id={folderId} className="text-[13px] text-ink-2">
                  {removable
                    ? `実験と重みが入っているフォルダです。印を付けたときだけ、フォルダごと消えます。${
                        projects.some((folder) => folder.reason !== null)
                          ? '理由が出ているフォルダは、印を付けても残ります。'
                          : ''
                      }`
                    : '次のフォルダは消しません。'}
                </p>
                <ul className="flex flex-col gap-1.5">
                  {projects.map((folder) => (
                    <li key={`${folder.id}-${folder.path}`} className="flex flex-col">
                      <span title={folder.path} className="font-mono text-[13px] break-all">
                        {folder.shown}
                      </span>
                      {(!single || folder.part !== null) && (
                        <span className="text-[13px] text-ink-2">
                          {[
                            !single ? `問題「${folder.problem}」` : null,
                            folder.part !== null ? `段「${folder.part}」` : null,
                          ]
                            .filter((item) => item !== null)
                            .join(' ')}
                        </span>
                      )}
                      {folder.reason !== null && (
                        <span className="text-[13px] text-label-warn-text">{folder.reason}</span>
                      )}
                    </li>
                  ))}
                </ul>
              </Part>
            )}
          </>
        )}
        {phase.kind === 'deleting' && (
          <p role="status" className="flex items-center gap-2 text-ink-2">
            <LoaderCircle
              size={16}
              className="animate-spin motion-reduce:animate-none"
              aria-hidden
            />
            {single ? '消しています。' : `消しています (${phase.done} / ${ready.length})。`}
          </p>
        )}
      </div>
      <div className="flex flex-wrap justify-end gap-3 border-t border-line px-5 py-3">
        {phase.kind === 'finished' ? (
          <button type="button" onClick={onClose} className={SECONDARY} autoFocus>
            閉じる
          </button>
        ) : (
          <>
            <button
              type="button"
              onClick={close}
              disabled={deleting}
              className={SECONDARY}
              autoFocus
            >
              やめる
            </button>
            <button
              type="button"
              onClick={() => void remove()}
              disabled={!canDelete}
              className={DANGER}
            >
              {single || ready.length === targets.length
                ? '消す'
                : `消せる ${ready.length} 個を消す`}
            </button>
          </>
        )}
      </div>
    </dialog>
  )
}
