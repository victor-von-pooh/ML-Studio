import { useId } from 'react'

import type { BeginChoice, BeginOption } from './lib/begin'
import { Choice } from './ThemeParts'

/**
 * 問いの問題を, 前提の答えで選んだ層から始めるか, 前の問題から続けるかを選ぶ欄
 *
 * @param options - 選択肢 (無ければ欄を出さない)
 * @param chosen - 選んでいるもの
 * @param disabled - 送っている間か (選び直しても送られないので, 選べないようにする)
 */
export function BeginField({
  options,
  chosen,
  disabled = false,
  onChange,
}: {
  options: BeginOption[]
  chosen: BeginOption | null
  disabled?: boolean
  onChange: (choice: BeginChoice) => void
}) {
  const id = useId()
  if (options.length === 0) return null
  return (
    <fieldset disabled={disabled} className="flex min-w-0 flex-col gap-1.5">
      <legend className="mb-1.5 text-[15px] font-bold text-ink">何からモデルを組むか</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((item) => (
          <Choice
            key={item.key}
            name={id}
            label={item.label}
            checked={item.key === chosen?.key}
            disabled={disabled}
            onChoose={() => onChange(item.key)}
          />
        ))}
      </div>
    </fieldset>
  )
}
