import names from './stage-names.json' with { type: 'json' }

/** 段階の鍵 (経路の頭に使う語) */
export type StageKey = 'problem' | 'data' | 'model' | 'train' | 'infer'

/** 段階の並びの 1 つ */
export interface Stage {
  /** 段階の鍵 */
  key: StageKey
  /** 段階の名前 (正は parts/stage-names.json) */
  label: string
  /** スマホの幅で段階の並びに出す短い名前 */
  short: string
  /** 担うアプリ */
  app: string
}

/** 段階の並び (問題の設定 → データの分析 → モデルの作成・選定 → 学習・評価 → 推論) */
export const STAGES: readonly Stage[] = [
  { key: 'problem', label: names.stages.problem, short: '問題', app: 'ML-Pathfinder' },
  { key: 'data', label: names.stages.data, short: 'データ', app: 'ML-Fathom' },
  { key: 'model', label: names.stages.model, short: 'モデル', app: 'ML-CreateArchitecture' },
  { key: 'train', label: names.stages.train, short: '学習', app: 'ML-Dashboard' },
  { key: 'infer', label: names.stages.infer, short: '推論', app: 'ML-Provide' },
]

/** 最初の段階 (ホームと問題のページで, 段階の画面の代わりに持つ段階) */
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

/** 問題の識別子の形 (ML-Pathfinder の保存場所が付ける 12 桁の 16 進) */
export const PROJECT_ID_PATTERN = /^[0-9a-f]{12}$/

/** 検索の文字列の `project` の生の値 (無ければ null. 形は確かめない) */
export function rawProjectFromSearch(search: string): string | null {
  return new URLSearchParams(search).get(PROJECT_PARAM)
}

/** 検索の文字列から選んだ問題の識別子を読む (無いか, 識別子の形でないなら null) */
export function projectFromSearch(search: string): string | null {
  const value = rawProjectFromSearch(search)
  return value !== null && PROJECT_ID_PATTERN.test(value) ? value : null
}

/** 段に分けた問題で開いている段の名前を入れる検索の引数の名前 */
export const PART_PARAM = 'part'

/** 検索の文字列から段の名前を読む (無いか空なら null. 問題の段かは確かめない) */
export function partFromSearch(search: string): string | null {
  const value = new URLSearchParams(search).get(PART_PARAM)
  return value === null || value === '' ? null : value
}

/** 検索の組の名前 (`=` の前. 符号化した名前は読み戻す) */
function pairName(pair: string): string {
  const raw = pair.split('=')[0] ?? ''
  try {
    return decodeURIComponent(raw.replace(/\+/g, ' '))
  } catch {
    return raw
  }
}

/**
 * 検索の文字列の 1 つの引数を入れ替える (他の引数は書き方のまま残し, その名前の組だけを替える.
 * null は外す. 新しく入れる組は, 前に組があった所か末尾に置く)
 */
function searchWith(search: string, name: string, value: string | null): string {
  const pairs = search
    .replace(/^\?/, '')
    .split('&')
    .filter((pair) => pair !== '')
  const at = pairs.findIndex((pair) => pairName(pair) === name)
  const rest = pairs.filter((pair) => pairName(pair) !== name)
  if (value !== null)
    rest.splice(at === -1 ? rest.length : at, 0, `${name}=${encodeURIComponent(value)}`)
  return rest.length === 0 ? '' : `?${rest.join('&')}`
}

/**
 * 検索の文字列の問題を入れ替える (他の引数は書き方のまま残し, `project` の組だけを替える.
 * null は外す)
 *
 * @returns `?` を含む検索の文字列 (引数が無ければ空)
 */
export function searchWithProject(search: string, project: string | null): string {
  return searchWith(search, PROJECT_PARAM, project)
}

/**
 * 検索の文字列の段を入れ替える (他の引数は書き方のまま残し, `part` の組だけを替える. null は外す)
 *
 * @returns `?` を含む検索の文字列 (引数が無ければ空)
 */
export function searchWithPart(search: string, part: string | null): string {
  return searchWith(search, PART_PARAM, part)
}

/** 段階の頭の URL (問題を選んでいれば検索の引数に入れる. 段を渡せば段も入れる) */
export const stageUrl = (key: StageKey, project: string | null, part: string | null = null) =>
  `${stageBase(key)}${searchWithPart(searchWithProject('', project), project === null ? null : part)}`

/** 問題のページのパス (段階の鍵と重ならない) */
export const OVERVIEW_BASE = '/overview'

/** パスが問題のページか (末尾の `/` は見ない) */
export const isOverviewPath = (pathname: string) => pathname.replace(/\/+$/, '') === OVERVIEW_BASE

/** 問題のページの URL (問題を選んでいれば検索の引数に入れる. 段を渡せば段も入れる) */
export const overviewUrl = (project: string | null, part: string | null = null) =>
  `${OVERVIEW_BASE}${searchWithPart(searchWithProject('', project), project === null ? null : part)}`

/** ホームのパス (知らない経路もここに移す) */
export const HOME_PATH = '/'

/** パスがホームか */
export const isHomePath = (pathname: string) => pathname === HOME_PATH || pathname === ''

/** テーマの画面の経路の頭 (段階の鍵と重ならない) */
export const THEMES_BASE = '/themes'

/** 答えと次の問いを決める画面の経路 */
const ANSWER_PATH = `${THEMES_BASE}/next`

/** パスが答えと次の問いを決める画面か (末尾の `/` は見ない) */
export const isAnswerPath = (pathname: string) => pathname.replace(/\/+$/, '') === ANSWER_PATH

/** 答えと次の問いを決める画面の URL */
export const answerUrl = (project: string | null) =>
  `${ANSWER_PATH}${searchWithProject('', project)}`

/** 問いから始める画面の経路 */
export const START_PATH = `${THEMES_BASE}/new`

/** パスが問いから始める画面か (末尾の `/` は見ない) */
export const isStartPath = (pathname: string) => pathname.replace(/\/+$/, '') === START_PATH

/** テーマの画面のパスからテーマの識別子を読む (テーマの画面でないか, 識別子の形でないなら null) */
export function themeFromPath(pathname: string): string | null {
  const [, head, id = '', rest] = pathname.replace(/\/+$/, '').split('/')
  // テーマの識別子は問題と同じ 12 桁の 16 進
  return `/${head}` === THEMES_BASE && rest === undefined && PROJECT_ID_PATTERN.test(id) ? id : null
}

/** テーマの画面の URL */
export const themeUrl = (id: string) => `${THEMES_BASE}/${id}`
