import { Plus, Trash2 } from 'lucide-react'
import { useLayoutEffect, useRef } from 'react'

import { missingFrom } from './lib/answer'
import { LINK, SECONDARY, TextArea } from './ThemeParts'

// 答えの限界を書く欄 (答えと次の問いを決める画面と, テーマの画面で使う)

/** 限界の欄に入っていない文と, それを足すボタン */
function MissingLimits({
  lead,
  texts,
  label,
  onAdd,
}: {
  lead: string
  texts: string[]
  label: string
  onAdd: () => void
}) {
  if (texts.length === 0) return null
  return (
    <div className="flex flex-col items-start gap-2 text-[15px] text-ink-2">
      <p>{lead}</p>
      <ul className="list-disc pl-5">
        {texts.map((text) => (
          <li key={text}>{text}</li>
        ))}
      </ul>
      <button type="button" onClick={onAdd} className={SECONDARY}>
        {label}
      </button>
    </div>
  )
}

/** 限界の欄 (1 つずつ足す, 直す, 消す) */
export function LimitsField({
  fixed,
  limits,
  lead = '',
  notes = [],
  past = [],
  onChange,
}: {
  /** 答えに必ず残る限界 (直すことも消すこともできない) */
  fixed: string[]
  limits: string[]
  /** `notes` のうち, 入っていないものがあるときの文 */
  lead?: string
  /** 測った結果と線の注意 (測り終える前に限界を書くと, 自動では入らない) */
  notes?: string[]
  /** 下書きを作り直す前の, 前の答えの限界 (作り直していなければ空) */
  past?: string[]
  onChange: (limits: string[]) => void
}) {
  const missing = missingFrom(notes, limits)
  const dropped = missingFrom(past, [...limits, ...notes])
  const add = (texts: string[]) =>
    onChange([...limits.filter((item) => item.trim() !== ''), ...texts])
  // 足した欄に focus を移すための, 欄の並び
  const list = useRef<HTMLUListElement>(null)
  const added = useRef(false)
  // useEffect にすると, 画面が出た直後に押したとき, まだ走っていない初回の effect が印を先に消し, focus が移らない
  useLayoutEffect(() => {
    if (!added.current) return
    added.current = false
    list.current?.querySelector<HTMLTextAreaElement>('li:last-child textarea')?.focus()
  }, [limits.length])
  const empty = fixed.length === 0 && limits.every((item) => item.trim() === '')
  return (
    <div className="flex flex-col items-start gap-3">
      {fixed.length > 0 && (
        <div className="text-[15px]">
          <p className="text-ink-2">次の限界は、答えに必ず残ります。</p>
          <ul aria-label="必ず残る限界" className="mt-1 list-disc pl-5 text-ink">
            {fixed.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </div>
      )}
      {limits.length > 0 && (
        <ul ref={list} aria-label="限界" className="flex w-full flex-col gap-2">
          {limits.map((item, index) => (
            // 並びの中の位置のほかに見分けるものが無い (同じ文を 2 つ書けるため)
            <li key={index} className="flex items-start gap-2">
              <TextArea
                rows={1}
                aria-label={`限界 ${index + 1}`}
                value={item}
                onChange={(event) =>
                  onChange(limits.map((old, at) => (at === index ? event.target.value : old)))
                }
              />
              <button
                type="button"
                aria-label={`限界 ${index + 1} を消す`}
                title="消す"
                onClick={() => onChange(limits.filter((_, at) => at !== index))}
                className={`mt-0.5 shrink-0 p-2 text-ink-2 hover:text-ink ${LINK}`}
              >
                <Trash2 size={17} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      <button
        type="button"
        onClick={() => {
          added.current = true
          onChange([...limits, ''])
        }}
        className={SECONDARY}
      >
        <Plus size={16} aria-hidden />
        限界を足す
      </button>
      <MissingLimits
        lead={lead}
        texts={missing}
        label="この注意を限界に足す"
        onAdd={() => add(missing)}
      />
      <MissingLimits
        lead="前の答えの限界のうち、入っていないものがあります。"
        texts={dropped}
        label="前の答えの限界も足す"
        onAdd={() => add(dropped)}
      />
      {empty && (
        <p data-testid="no-limits" className="text-[13px] text-ink-2">
          限界を書いていません。このままでも確定できます。
        </p>
      )}
    </div>
  )
}
