import { useId } from 'react'

import { isCompared, isPending, isReplaced, revertedOf, type AnswerSource } from './lib/answer'
import { comparedOf } from './lib/compared'
import { useScreenNames } from './lib/names'
import { MODEL_PICKS, pickName, wordsOf, type ModelPick } from './lib/themes'
import { Card, Choice } from './ThemeParts'

/** 次の問いに引き継ぐモデルか方策の欄 (前のものがあるときだけ出す) */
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
  const { thing, made, passed } = wordsOf(source.policy)
  const title = `次の問いに引き継ぐ${thing}`
  return (
    <Card
      title={title}
      lead={`次の問いは、選んだ${thing}を${made}問題の${passed}と設定から始めて、選んだ${thing}と比べます。`}
    >
      {source.reverted && !isCompared(source) && (
        <p className="text-[15px] text-ink-2">{revertedOf(source)}</p>
      )}
      {isReplaced(source) && (
        <p className="text-[15px] text-ink-2">
          {`この答えを確定した後に、前の${thing}が替わりました。どちらを引き継ぐかを確かめて、確定し直してください。`}
        </p>
      )}
      {isPending(source) ? (
        <p className="text-[15px] text-ink-2">
          {comparedOf(source)?.carried ?? '測り終えると選べます。'}
        </p>
      ) : (
        <fieldset aria-describedby={`${id}-note`}>
          <legend className="sr-only">{title}</legend>
          <div className="flex flex-wrap gap-2">
            {MODEL_PICKS.map((pick) => (
              <Choice
                key={pick}
                name={`${id}-pick`}
                label={pickName(pick, source.policy, names)}
                checked={value === pick}
                onChoose={() => onChange(pick)}
              />
            ))}
          </div>
          <p id={`${id}-note`} className="mt-1.5 text-[13px] text-ink-2">
            {`前の${thing}は、問題「${previous.name}」で${made}${thing}です。答えに合うほうを先に選んでいるので、違うと思うときだけ替えてください。`}
          </p>
        </fieldset>
      )}
    </Card>
  )
}
