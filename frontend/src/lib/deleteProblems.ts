import { failureText } from './auth'

// ホームから問題を消すときの値. 消す前に
// `GET /api/studio/problems/{識別子}/owned` で一緒に消える物を数え, `DELETE /api/studio/problems/{識別子}`
// で消す

/** 一緒に消える物の 1 行 (段階が決めた物の名前と数) */
export interface OwnedRow {
  label: string
  count: number
}

/** 残る物の 1 行 (理由の文が付く) */
export interface KeptRow extends OwnedRow {
  reason: string | null
}

/** 1 つの段階の, 一緒に消える物と残る物 */
export interface StageOwned {
  /** 段階の鍵 */
  stage: string
  /** 段階の名前 */
  name: string
  remove: OwnedRow[]
  keep: KeptRow[]
  /** 途中の処理があって消せない理由の文 (無ければ null) */
  busy: string | null
}

/** 学習のプロジェクトのフォルダ (今あるものだけ) */
export interface ProjectFolder {
  path: string
  /** 画面に出す場所 (ホームの下はホームを ~ にした形) */
  shown: string
  /** 段の名前 (段に分けていない問題は null) */
  part: string | null
  /** 欄に印を付けても消さない理由の文 (null なら印を付けたときに消える) */
  reason: string | null
}

/** この問題で作ったモデルを, 作り直さずに使っている問い */
export interface Borrower {
  text: string
  /** 答えを確定しているか */
  answered: boolean
}

/** 1 つの問題の, 一緒に消える物 */
export interface ProblemOwned {
  stages: StageOwned[]
  projects: ProjectFolder[]
  /** 消すとモデルを使えなくなる問い */
  borrowers: Borrower[]
}

/** 数えられなかったときの文 */
const UNCOUNTED = '一緒に消える物を数えられませんでした。再読み込みしてください。'

/** 消せなかったときの既定の文 */
const UNDELETED = '問題を消せませんでした。再読み込みしてから、もう一度試してください。'

/** 値が文字ならそれを, 違えば null を返す */
function textOf(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null
}

/** 物の名前と数の並びを読む (形の合わない行と 0 の行は除く) */
function rowsOf(value: unknown): KeptRow[] {
  if (!Array.isArray(value)) return []
  return value.flatMap((row: unknown) => {
    if (typeof row !== 'object' || row === null) return []
    const { label, count, reason } = row as Record<string, unknown>
    const name = textOf(label)
    if (name === null || typeof count !== 'number' || !Number.isInteger(count) || count < 1)
      return []
    return [{ label: name, count, reason: textOf(reason) }]
  })
}

/**
 * 数える API の応答を読む
 *
 * @param body - 応答の本文
 * @returns 段階ごとの物とフォルダ (形が合わなければ null)
 */
export function toProblemOwned(body: unknown): ProblemOwned | null {
  if (typeof body !== 'object' || body === null) return null
  const { stages, projects, borrowers } = body as Record<string, unknown>
  if (!Array.isArray(stages) || !Array.isArray(projects)) return null
  return {
    stages: stages.flatMap((item: unknown) => {
      if (typeof item !== 'object' || item === null) return []
      const value = item as Record<string, unknown>
      const stage = textOf(value.stage)
      if (stage === null) return []
      return [
        {
          stage,
          name: textOf(value.name) ?? stage,
          remove: rowsOf(value.remove).map(({ label, count }) => ({ label, count })),
          keep: rowsOf(value.keep),
          busy: textOf(value.busy),
        },
      ]
    }),
    projects: projects.flatMap((item: unknown) => {
      if (typeof item !== 'object' || item === null) return []
      const value = item as Record<string, unknown>
      const path = textOf(value.path)
      if (path === null) return []
      return [
        {
          path,
          shown: textOf(value.shown) ?? path,
          part: textOf(value.part),
          reason: textOf(value.reason),
        },
      ]
    }),
    borrowers: (Array.isArray(borrowers) ? borrowers : []).flatMap((item: unknown) => {
      const { text, answered } = (item ?? {}) as Record<string, unknown>
      const asked = textOf(text)
      return asked === null ? [] : [{ text: asked, answered: answered === true }]
    }),
  }
}

/** 応答の `detail` が文ならそれを返す (無ければ null) */
async function detailOf(response: Response): Promise<string | null> {
  try {
    const body: unknown = await response.json()
    return textOf((body as { detail?: unknown } | null)?.detail)
  } catch {
    return null
  }
}

/** 問題の識別子を URL に入れる形にする */
function problemUrl(id: string): string {
  return `/api/studio/problems/${encodeURIComponent(id)}`
}

/**
 * 1 つの問題の一緒に消える物を数える (何も変えない)
 *
 * @param id - 問題の識別子
 * @param signal - 読むのをやめる合図
 * @returns 数えた物か, 数えられなかったときの文
 */
export async function readOwned(
  id: string,
  signal?: AbortSignal,
): Promise<{ owned: ProblemOwned } | { error: string }> {
  try {
    const response = await fetch(`${problemUrl(id)}/owned`, { signal })
    if (!response.ok) {
      const detail = response.status === 401 ? null : await detailOf(response)
      return { error: detail ?? failureText(response, UNCOUNTED) }
    }
    const owned = toProblemOwned(await response.json())
    return owned === null ? { error: UNCOUNTED } : { owned }
  } catch {
    return { error: UNCOUNTED }
  }
}

/**
 * 1 つの問題を, 問題につながる各段階の物と一緒に消す
 *
 * @param id - 問題の識別子
 * @param projects - 学習のプロジェクトのフォルダも消すか
 * @returns 消せたら null, 消せなかったら理由の文 (どの段階まで消したかを含む)
 */
export async function deleteProblem(id: string, projects: boolean): Promise<string | null> {
  try {
    const response = await fetch(`${problemUrl(id)}?projects=${projects ? 'true' : 'false'}`, {
      method: 'DELETE',
    })
    if (response.ok) return null
    if (response.status === 401) return failureText(response, UNDELETED)
    return (await detailOf(response)) ?? UNDELETED
  } catch {
    return UNDELETED
  }
}

/** 問題を消すと, モデルを作り直さずに使っている問いがどうなるかの文 */
export const borrowerText = ({ text, answered }: Borrower): string =>
  answered
    ? `問い「${text}」の答えは残りますが、答えの元にしたモデルを測り直せなくなります。`
    : `問い「${text}」は、その問いの問題でモデルを作り直すまで答えられなくなります。`

/** いくつかの問題の物を合わせた, 1 つの段階の物 */
export interface StageTotal {
  stage: string
  name: string
  remove: OwnedRow[]
  keep: KeptRow[]
}

/**
 * いくつかの問題の段階ごとの物を, 段階と物の名前 (残る物は理由も) ごとに足し合わせる
 *
 * @param owned - 問題ごとの数えた物
 * @returns 最初に出た順の段階ごとの合計 (消える物も残る物も無い段階は除く)
 */
export function totalOf(owned: ProblemOwned[]): StageTotal[] {
  const totals: StageTotal[] = []
  for (const problem of owned) {
    for (const stage of problem.stages) {
      let total = totals.find((item) => item.stage === stage.stage)
      if (total === undefined) {
        total = { stage: stage.stage, name: stage.name, remove: [], keep: [] }
        totals.push(total)
      }
      for (const row of stage.remove) {
        const found = total.remove.find((item) => item.label === row.label)
        if (found) found.count += row.count
        else total.remove.push({ ...row })
      }
      for (const row of stage.keep) {
        const found = total.keep.find(
          (item) => item.label === row.label && item.reason === row.reason,
        )
        if (found) found.count += row.count
        else total.keep.push({ ...row })
      }
    }
  }
  return totals.filter((item) => item.remove.length > 0 || item.keep.length > 0)
}

/**
 * 一覧から外すだけでファイルを残す物の名前 (「…の登録」. 推論パッケージの登録など) を集める
 *
 * @param totals - 段階ごとの合計
 * @returns 重ならない名前の並び
 */
export function registrationsOf(totals: StageTotal[]): string[] {
  const labels = totals.flatMap((stage) => stage.remove.map((row) => row.label))
  return [...new Set(labels.filter((label) => label.endsWith('の登録')))]
}
