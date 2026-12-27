import { useId } from 'react'

import { REVERTED, isCompared, isPending, isReplaced, type AnswerSource } from './lib/answer'
import { nameOf, useScreenNames } from './lib/names'
import { MODEL_PICKS, type ModelPick } from './lib/themes'
import { Card, Choice } from './ThemeParts'

/** 次の問いに引き継ぐモデルの欄 (前のモデルがあるときだけ出す) */
export function CarryCard({
  source,
  previous,
  value,
  onChange,
}: {
  source: AnswerSource
  /** 前のモデルを作った問題 */
  previous: NonNullable<AnswerSource['previous']>
  value: ModelPick | null
  onChange: (pick: ModelPick) => void
}) {
  const names = useScreenNames()
  const id = useId()
  const title = '次の問いに引き継ぐモデル'
  return (
    <Card
      title={title}
      lead="次の問いは、選んだモデルを作った問題のデータと設定から始めて、選んだモデルと比べます。"
    >
      {source.reverted && !isCompared(source) && (
        <p className="text-[15px] text-ink-2">{REVERTED}</p>
      )}
      {isReplaced(source) && (
        <p className="text-[15px] text-ink-2">
          この答えを確定した後に、前のモデルが替わりました。どちらを引き継ぐかを確かめて、確定し直してください。
        </p>
      )}
      {isPending(source) ? (
        <p className="text-[15px] text-ink-2">
          {source.sided ? '見比べた結果を読み終えると選べます。' : '測り終えると選べます。'}
        </p>
      ) : (
        <fieldset aria-describedby={`${id}-note`}>
          <legend className="sr-only">{title}</legend>
          <div className="flex flex-wrap gap-2">
            {MODEL_PICKS.map((pick) => (
              <Choice
                key={pick}
                name={`${id}-pick`}
                label={nameOf(names?.model_picks, pick)}
                checked={value === pick}
                onChoose={() => onChange(pick)}
              />
            ))}
          </div>
          <p id={`${id}-note`} className="mt-1.5 text-[13px] text-ink-2">
            {`前のモデルは、問題「${previous.name}」で作ったモデルです。答えに合うほうを先に選んでいるので、違うと思うときだけ替えてください。`}
          </p>
        </fieldset>
      )}
    </Card>
  )
}
