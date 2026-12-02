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

wanted = set(sys.argv[1:])
found = {}
for name in ml_quest.EXAMPLES:
    for item in ml_quest.questions(ml_quest.example_problem(name)):
        if item["id"] in wanted:
            found[item["id"]] = item["title"]
        if item["id"] == "action.decision":
            for choice in item["choices"]:
                found["action.decision:" + choice["value"]] = choice["label"]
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

/** 意思決定の問いの選択肢 (値は quantity, select, triage, none) の名前を返す */
export function decisionLabel(value: string): string {
  return questionTitle(`action.decision:${value}`)
}
