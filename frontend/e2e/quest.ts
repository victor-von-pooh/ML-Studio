import { execFileSync } from 'node:child_process'

/**
 * ML-Quest の問いの題と選択肢の名前を, 問いの識別子から引く
 * (問いの文は ML-Quest が決めるので, 文を写さず, 取り込みのたびにテストが落ちないため)
 */
const IDS = [
  'information.columns',
  'ml.parts.0.target.column',
  'ml.parts.0.positive',
  'issue.pain',
  'ml.parts.0.ready.model',
  'ml.parts.0.ready.weights',
]

const PICK = `
import json
import sys

import ml_quest

CHOICES = {"action.decision", "ml.parts.0.method", "ml.parts.0.ready.library"}
wanted = set(sys.argv[1:])
found = {}
for name in ml_quest.EXAMPLES:
    problem = ml_quest.example_problem(name)
    for item in ml_quest.questions(problem):
        if item["id"] in wanted:
            found[item["id"]] = item["title"]
        # 選択肢の名前は, 問いの識別子と値をつないだ鍵で持つ
        if item["id"] in CHOICES:
            for choice in item["choices"]:
                found[item["id"] + ":" + choice["value"]] = choice["label"]
    # 決まりで自動に決めるのに意思決定が無いときの注意
    if "decision_none" not in found:
        none = ml_quest.answer(problem, "action.decision", {"type": "none"})
        for finding in ml_quest.check(none):
            if finding["id"] == "action.decision":
                found["decision_none"] = finding["message"]
print(json.dumps(found, ensure_ascii=False))
`

const found = JSON.parse(
  execFileSync('uv', ['run', 'python', '-c', PICK, ...IDS], {
    cwd: `${process.cwd()}/../backend`,
    encoding: 'utf-8',
  }),
) as Record<string, string>

/** 問いの識別子から題を返す */
export function questionTitle(id: string): string {
  const title = found[id]
  if (title === undefined) throw new Error(`ML-Quest に問いがありません: ${id}`)
  return title
}

/** 選択肢の問いの選択肢の名前を, 問いの識別子と値から返す */
export function choiceLabel(id: string, value: string): string {
  return questionTitle(`${id}:${value}`)
}

/** 意思決定の問いの選択肢 (値は quantity, select, triage, none) の名前を返す */
export function decisionLabel(value: string): string {
  return choiceLabel('action.decision', value)
}

/** 決まりで自動に決めるのに意思決定を「しない」にしたときの注意の文を返す */
export function noDecisionWarning(): string {
  return questionTitle('decision_none')
}
