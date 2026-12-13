import { Smartphone } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { KeyboardEvent, Ref } from 'react'

import type { MobileDevice, MobileDevices } from './lib/mobileDevices'

/** つないでおける台数の上限 (backend の MAX_DEVICES) */
export const MAX_DEVICES = 32

/** 帯の 1 行目に置く, つないでいるスマホの欄を開くボタン (--mobile の起動だけ) */
export function MobileDevicesButton({
  count,
  open,
  onToggle,
  buttonRef,
}: {
  count: number
  open: boolean
  onToggle: () => void
  buttonRef: Ref<HTMLButtonElement>
}) {
  return (
    <button
      type="button"
      ref={buttonRef}
      onClick={onToggle}
      aria-expanded={open}
      aria-controls="mobile-devices"
      title={`スマホ (${count} 台)`}
      // 上部のバーの暗い帯に置くので, 帯の色に合わせる (色の変数が無い間も同じ見た目になるよう代わりの値を付ける).
      // スマホの幅では隣のチュートリアルのボタンと同じに左右の余白を詰め, 1 行目に問題の欄の幅を残す
      className="flex h-8 items-center gap-1.5 rounded-md border border-[#59636e] bg-transparent px-3 text-[13px] max-sm:gap-1 max-sm:px-1.5 text-[var(--header-text,#ffffff)] hover:bg-[var(--header-active-bg,#373e47)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#54aeff] dark:border-[#3d444d] dark:text-[var(--header-text,#f0f6fc)] dark:hover:bg-[var(--header-active-bg,#262c36)]"
    >
      <Smartphone size={16} aria-hidden />
      {/* 1536px より狭い画面では絵と台数だけにして, 段階の並びを 1 行に収める */}
      <span aria-hidden className="2xl:hidden">
        {count}
      </span>
      <span className="sr-only 2xl:not-sr-only">{`スマホ (${count} 台)`}</span>
    </button>
  )
}

/** 切り離す前の確認の文 (固定のトークンは起動し直すと戻ることを補う) */
function confirmText(device: MobileDevice) {
  const note = device.fixed
    ? '切り離しても、起動し直すと戻ります。'
    : 'このスマホは ML-Studio を使えなくなります。'
  return `${device.name} を切り離しますか。${note}`
}

/** つないでいるスマホの欄 (一覧と 1 台ずつの切り離し. 帯の下に出す) */
export function MobileDevicesPanel({
  devices,
  onClose,
}: {
  devices: MobileDevices
  onClose: () => void
}) {
  const heading = useRef<HTMLHeadingElement>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const { items, error } = devices

  // 開いたら欄の見出しに focus を置く (読み上げで欄の名前から始まり, 切り離しで行が消えても戻る先になる)
  useEffect(() => heading.current?.focus(), [])

  const detach = async (device: MobileDevice) => {
    if (!window.confirm(confirmText(device))) return
    setBusy(device.id)
    setFailure(null)
    const result = await devices.detach(device.id)
    setBusy(null)
    setFailure(result)
    heading.current?.focus()
  }
  const keyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key === 'Escape') onClose()
  }
  const message = failure ?? error
  return (
    <section
      id="mobile-devices"
      aria-labelledby="mobile-devices-name"
      onKeyDown={keyDown}
      className="relative flex max-h-[40vh] shrink-0 flex-col gap-2 overflow-y-auto border-b border-line bg-surface-2 px-4 py-2 text-sm"
    >
      <h2
        id="mobile-devices-name"
        ref={heading}
        tabIndex={-1}
        className="text-xs font-medium text-ink-2 outline-none"
      >
        つないでいるスマホ
      </h2>
      {items.length === 0 ? (
        <p className="text-ink-2">つないでいるスマホはありません。</p>
      ) : (
        <table className="w-full max-w-3xl border-collapse text-left">
          <thead>
            <tr className="text-xs text-ink-2">
              <th scope="col" className="py-1 pr-4 font-medium">
                名前
              </th>
              <th scope="col" className="py-1 pr-4 font-medium">
                つないだ時刻
              </th>
              <th scope="col" className="py-1 pr-4 font-medium">
                最後に使った時刻
              </th>
              <th scope="col" className="py-1 font-medium">
                <span className="sr-only">操作</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {items.map((device) => (
              <tr key={device.id} data-device={device.id} className="border-t border-line">
                <th scope="row" className="py-1 pr-4 font-normal break-all">
                  {device.name}
                </th>
                <td className="py-1 pr-4">{device.pairedAt ?? '-'}</td>
                <td className="py-1 pr-4">{device.lastUsedAt ?? '-'}</td>
                <td className="py-1">
                  <button
                    type="button"
                    onClick={() => void detach(device)}
                    disabled={busy !== null || devices.reloading}
                    aria-label={`${device.name} を切り離す`}
                    className="h-8 rounded-lg border border-line bg-surface px-3 text-sm font-medium text-critical-text hover:bg-critical/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    切り離す
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {items.some((device) => device.fixed) && (
        <p className="text-xs text-ink-3">
          固定のトークンのスマホは、切り離しても ML-Studio を起動し直すと戻ります。
        </p>
      )}
      {items.length >= MAX_DEVICES && (
        <p className="text-xs text-ink-3">
          つないでおけるのは {MAX_DEVICES} 台までです。別のスマホをつなぐには、
          使わないスマホを切り離してください。
        </p>
      )}
      {message && (
        <p role="alert" className="text-xs text-critical-text">
          {message}
        </p>
      )}
    </section>
  )
}
