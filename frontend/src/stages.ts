/** 段階の鍵 (経路の頭に使う語) */
export type StageKey = 'problem' | 'data' | 'model' | 'train' | 'infer'

/** 段階の並びの 1 つ */
export interface Stage {
  /** 段階の鍵 */
  key: StageKey
  /** 段階の名前 */
  label: string
  /** 担うアプリ */
  app: string
}

/** 段階の並び (問題の設定 → データの分析 → モデルの作成・選定 → 学習・評価 → 推論) */
export const STAGES: readonly Stage[] = [
  { key: 'problem', label: '問題の設定', app: 'ML-Pathfinder' },
  { key: 'data', label: 'データの分析', app: 'ML-Fathom' },
  { key: 'model', label: 'モデルの作成・選定', app: 'ML-CreateArchitecture' },
  { key: 'train', label: '学習・評価', app: 'ML-Dashboard' },
  { key: 'infer', label: '推論', app: 'ML-Provide' },
]

/** 最初の段階 (`/` と知らない頭はここに移す) */
export const FIRST_STAGE: StageKey = 'problem'

/** 段階の画面の経路の頭 (例 `/problem`) */
export const stageBase = (key: StageKey) => `/${key}`

/** 段階の API の頭 (例 `/api/problem`) */
export const stageApiBase = (key: StageKey) => `/api/${key}`

/** 経路の最初の区切りに合う段階 (合わなければ null) */
export function stageFromPath(pathname: string): StageKey | null {
  const head = pathname.split('/')[1] ?? ''
  const stage = STAGES.find((item) => item.key === head)
  return stage?.key ?? null
}

/** 選んだ問題を入れる検索の引数の名前 (`/<段階の鍵>?project=<識別子>`) */
export const PROJECT_PARAM = 'project'

/** 検索の文字列から選んだ問題の識別子を読む (無いか空なら null) */
export function projectFromSearch(search: string): string | null {
  return new URLSearchParams(search).get(PROJECT_PARAM) || null
}

/**
 * 検索の文字列の問題を入れ替える (他の引数は残す. null は外す)
 *
 * @returns `?` を含む検索の文字列 (引数が無ければ空)
 */
export function searchWithProject(search: string, project: string | null): string {
  const params = new URLSearchParams(search)
  if (project === null) params.delete(PROJECT_PARAM)
  else params.set(PROJECT_PARAM, project)
  const text = params.toString()
  return text === '' ? '' : `?${text}`
}

/** 段階の頭の URL (問題を選んでいれば検索の引数に入れる) */
export const stageUrl = (key: StageKey, project: string | null) =>
  `${stageBase(key)}${searchWithProject('', project)}`
