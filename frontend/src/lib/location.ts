import { useCallback, useEffect, useState } from 'react'

import {
  FIRST_STAGE,
  HOME_PATH,
  PROJECT_ID_PATTERN,
  PROJECT_PARAM,
  isHomePath,
  isOverviewPath,
  overviewUrl,
  projectFromSearch,
  rawProjectFromSearch,
  searchWithProject,
  stageFromPath,
  stageBase,
  stageUrl,
  type StageKey,
} from '../stages'
import { PROJECT_KEY, readStorage, writeStorage, type ChosenPart } from './storage'

/** 選んだ段階と問題, 段階のルートの部品を作り直すための回数 */
export interface StageLocation {
  /** パスの最初の区切りで選んだ段階 (ホームと問題のページでは最初の段階) */
  stage: StageKey
  /** ホーム (`/`) を開いているか */
  home: boolean
  /** 問題のページ (`/overview`) を開いているか */
  overview: boolean
  /** 検索の引数 `project` で選んだ問題の識別子 (入っていなければ null) */
  project: string | null
  /** ルートの部品の key (段階を移るか, 同じ段階を押し直すたびに替わる) */
  key: string
  /** 今の経路と検索の文字列 (段階の中の移動でも替わる. 次にすることのボタンを出すかに使う) */
  href: string
}

/**
 * 段階を移る関数 (`path` は段階の頭からの相対の行き先. 省くか null なら段階の頭. `mode` を
 * `replace` にすると, 履歴を増やさずに今の履歴を置き換える. `part` を渡すと, 段を替える移動として
 * 履歴を増やし, 新しい履歴の state に段を残す)
 */
export type StageGo = (
  stage: StageKey,
  path?: string | null,
  mode?: 'push' | 'replace',
  part?: ChosenPart | null,
) => void

/** 問題のページを開く関数 (`project` を省けば今の問題で開く. 履歴を増やす) */
export type OverviewGo = (project?: string) => void

/** ホームを開く関数 (`replace` は今の履歴を置き換える. 既定は履歴を増やす) */
export type HomeGo = (mode?: 'push' | 'replace') => void

/** 問題を決めて段階の頭を開く関数 (ホームから問題の設定の段階を開くときに使う. 履歴を増やす) */
export type StageOpen = (stage: StageKey, project: string | null) => void

/** 問題を替える関数 (`push` は履歴を増やす. `replace` は今の履歴を置き換える) */
export type ProjectChange = (project: string | null, mode: 'push' | 'replace') => void

/** 履歴を書き換える元の関数 (ML-Studio が自分で経路を替えるときは, 引数を足さずにこちらを使う) */
const original = {
  pushState: window.history.pushState.bind(window.history),
  replaceState: window.history.replaceState.bind(window.history),
}

/**
 * 履歴の state に段を残す鍵. 段を URL の `part` に持つまでの間, 戻ると進むで段も戻すために使う
 * (docs/DESIGN.md 3 の節)
 */
const PART_STATE = 'studioPart'

/** 履歴の state を, 中身を足せる形で読む (object でなければ空) */
const stateObject = (data: unknown): Record<string, unknown> =>
  typeof data === 'object' && data !== null && !Array.isArray(data)
    ? (data as Record<string, unknown>)
    : {}

/** 履歴の state に残した段を読む (無いか形が違えば null) */
function partOfState(data: unknown): ChosenPart | null {
  const value = stateObject(data)[PART_STATE]
  if (typeof value !== 'object' || value === null) return null
  const { project, part } = value as Record<string, unknown>
  return typeof project === 'string' && typeof part === 'string' ? { project, part } : null
}

/** 今の履歴に残した段 (無ければ null) */
export const entryPart = (): ChosenPart | null => partOfState(window.history.state)

/**
 * 今の履歴の state に段を残す (URL と履歴の数は替えない. 部品のルーターが置いた中身は残す)
 *
 * @param part - 残す段と, その段を選んだ問題
 */
export function markEntryPart(part: ChosenPart): void {
  original.replaceState(
    { ...stateObject(window.history.state), [PART_STATE]: part },
    '',
    window.location.href,
  )
}

/**
 * 今の履歴を置き換えるときの state (今の state を引き継ぐ. 部品のルーターの中身 (React Router の
 * `usr`, `key`, `idx`) と残した段を消さないため). `part` を渡すと段をその段にする
 */
function replacedState(part: ChosenPart | null = null): Record<string, unknown> {
  const kept = stateObject(window.history.state)
  return part === null ? { ...kept } : { ...kept, [PART_STATE]: part }
}

/**
 * 履歴を増やすときの state. `part` を渡せばその段を, 無ければ今の履歴に残した段を引き継ぐ
 * (段を替えない移動で増えた履歴も, 戻るの長押しで飛んで来たときに段を戻せるようにするため)
 */
function pushedState(part: ChosenPart | null = null): Record<string, unknown> | null {
  const kept = part ?? entryPart()
  return kept === null ? null : { [PART_STATE]: kept }
}

/**
 * 部品のルーターが履歴を置き換えるか増やすときに, 今の履歴に残した段を引き継ぐ (ルーターは自分の
 * state だけを書くので, そのままでは段が消えるため). state が object か null のときだけ足す
 */
function keepEntryPart(data: unknown): unknown {
  const part = entryPart()
  if (part === null || (data !== null && stateObject(data) !== data)) return data
  if (partOfState(data) !== null) return data
  return { ...stateObject(data), [PART_STATE]: part }
}

/** 今の経路 (段階の中の経路と # はそのまま) の検索の引数の問題を替えた URL */
function currentWith(project: string | null): string {
  const { pathname, search, hash } = window.location
  return `${pathname}${searchWithProject(search, project)}${hash}`
}

/** 今の URL で開く画面 (`replaced` は URL を置き換えたか) */
interface Resolved {
  stage: StageKey
  project: string | null
  replaced: boolean
  overview: boolean
  home: boolean
}

/**
 * 今の URL から画面と問題を選ぶ (docs/DESIGN.md 3 の節と 12 の節)
 *
 * `/` はホームにし, 段階に合わない経路 (知らない頭) はホームに置き換える (履歴を増やさない).
 * ホームは問題を持たないので, `localStorage` の `studio-project` があっても段階の画面へ移さず,
 * URL の `project` も外す. 段階の画面と問題のページは URL の問題を先にし, 開いたとき (`initial`) に
 * URL に問題が無ければ `studio-project` を既定にして URL に入れる (古いブックマークの補い).
 * 問題のページで問題が決まらなければホームへ移す
 */
export function resolveLocation(initial: boolean): Resolved {
  const { pathname, search, hash } = window.location
  const known = stageFromPath(pathname)
  const raw = rawProjectFromSearch(search)
  const fromUrl = projectFromSearch(search)
  const saved = initial ? readStorage(PROJECT_KEY) : null
  const stored = saved !== null && PROJECT_ID_PATTERN.test(saved) ? saved : null
  const home = (replaced: boolean): Resolved => ({
    stage: FIRST_STAGE,
    project: null,
    replaced,
    overview: false,
    home: true,
  })
  if (isOverviewPath(pathname)) {
    const project = fromUrl ?? stored
    if (project === null) {
      original.replaceState(replacedState(), '', `${HOME_PATH}${hash}`)
      return home(true)
    }
    const replaced = project !== raw || pathname !== overviewUrl(null)
    if (replaced) original.replaceState(replacedState(), '', `${overviewUrl(project)}${hash}`)
    return { stage: FIRST_STAGE, project, replaced, overview: true, home: false }
  }
  if (known === null) {
    // 知らない経路と, 問題の入った `/` は `/` に置き換える (# は残す)
    if (!isHomePath(pathname) || raw !== null) {
      original.replaceState(replacedState(), '', `${HOME_PATH}${hash}`)
      return home(true)
    }
    return home(false)
  }
  // 識別子の形でない値は URL から外す (部品には渡さない)
  const project = fromUrl ?? stored
  if (project !== raw) {
    original.replaceState(replacedState(), '', currentWith(project))
    return { stage: known, project, replaced: true, overview: false, home: false }
  }
  return { stage: known, project, replaced: false, overview: false, home: false }
}

/** 今の URL から段階を選ぶ (合わない経路は最初の段階の頭に置き換える) */
export const readStage = (): StageKey => resolveLocation(true).stage

/** 今の経路と検索の文字列 */
const currentHref = () => `${window.location.pathname}${window.location.search}`

/**
 * 段階の中の行き先のうち, 組んだ経路が段階の頭の下にあるものだけを返す (外れたら null.
 * `..` と `%2e%2e` は URL の正規化で段階の外を指すため)
 *
 * @param stage - 段階
 * @param path - 段階の頭からの相対の行き先 (null は段階の頭)
 * @returns 段階の中の行き先か null
 */
export function safeStagePath(stage: StageKey, path: string | null): string | null {
  if (path === null) return null
  const base = stageBase(stage)
  const { pathname } = new URL(`${base}${path}`, window.location.origin)
  return pathname === base || pathname.startsWith(`${base}/`) ? path : null
}

/**
 * 段階の頭と段階の中の行き先から, 今の問題を入れた URL を作る
 *
 * 行き先の検索の引数は書き方のまま残し, `project` の組だけを今の問題にする (null は外す).
 * 組んだ経路が段階の頭の下に無いとき (`/../infer`, `/%2e%2e/train` など) は段階の頭にする
 * (段階の外へ移るリンクを作らないため)
 *
 * @param stage - 段階
 * @param path - 段階の頭からの相対の行き先 (`/` から始まる. null は段階の頭)
 * @param project - 入れる問題 (null は入れない)
 * @returns 経路と検索の文字列と #
 */
export function stagePathUrl(stage: StageKey, path: string | null, project: string | null) {
  const inside = safeStagePath(stage, path)
  if (inside === null) return stageUrl(stage, project)
  const target = new URL(`${stageBase(stage)}${inside}`, window.location.origin)
  return `${target.pathname}${searchWithProject(target.search, project)}${target.hash}`
}

/**
 * 同じ場所かを比べるときに見ない検索の引数 (選んだ問題と, 問題の画面で開いている節.
 * どちらも同じ画面の中の選びで, 行き先が指さなくても同じ画面とみなすため)
 */
export const IGNORED_PARAMS = [PROJECT_PARAM, 'section']

/** 検索の文字列の組を, 見ない引数を除いて並べ替えた形 (書き順の違いを同じに扱うため) */
function searchKey(search: string): string {
  const params = new URLSearchParams(search)
  for (const name of IGNORED_PARAMS) params.delete(name)
  params.sort()
  return params.toString()
}

/**
 * 今の場所 (`href`) が段階の中の行き先と同じか
 *
 * 経路 (末尾の `/` は見ない) と, 見ない引数 (`IGNORED_PARAMS`) を除いた検索の引数 (組の順は
 * 見ない) が同じなら同じ. 今の URL にだけある他の引数 (`?run=` など) は別の中身とみなす
 *
 * @param href - 今の経路と検索の文字列
 * @param stage - 行き先の段階
 * @param path - 段階の頭からの相対の行き先 (null は段階の頭)
 */
export function isSamePlace(href: string, stage: StageKey, path: string | null): boolean {
  const here = new URL(href, window.location.origin)
  const there = new URL(stagePathUrl(stage, path, null), window.location.origin)
  const trim = (pathname: string) => pathname.replace(/\/+$/, '')
  return (
    trim(here.pathname) === trim(there.pathname) &&
    searchKey(here.search) === searchKey(there.search)
  )
}

/**
 * 段階の中の移動 (部品のルーターの `pushState` と `replaceState`) が検索の引数を落としても,
 * 今の URL の問題を引き継ぐように履歴を包む. 移った後に `onChange` を呼ぶ. 戻した後の関数を返す
 */
function keepProject(onChange: () => void): () => void {
  const wrap = (name: 'pushState' | 'replaceState') => {
    // 包む前の値を覚え, 外すときにその値へ戻す (二重に包まない)
    const before = window.history[name]
    const write = (raw: unknown, unused: string, url?: string | URL | null) => {
      const data = keepEntryPart(raw)
      if (url === undefined || url === null) {
        before.call(window.history, data, unused, url)
        return
      }
      let target: URL
      try {
        target = new URL(url, window.location.href)
      } catch {
        // 読めない URL は触らず, ブラウザのエラーに任せる
        before.call(window.history, data, unused, url)
        return
      }
      const project = projectFromSearch(window.location.search)
      if (
        project !== null &&
        target.origin === window.location.origin &&
        stageFromPath(target.pathname) !== null &&
        projectFromSearch(target.search) === null
      ) {
        const next = target.pathname + searchWithProject(target.search, project) + target.hash
        before.call(window.history, data, unused, next)
        return
      }
      // 足さない移動 (別の origin, 段階の頭以外, 問題を持つ移動) は渡された URL のまま
      before.call(window.history, data, unused, url)
    }
    window.history[name] = (data: unknown, unused: string, url?: string | URL | null) => {
      write(data, unused, url)
      // 部品のルーターが描く途中で履歴を替えても, ML-Studio の状態は描いた後に替える
      queueMicrotask(onChange)
    }
    return () => {
      window.history[name] = before
    }
  }
  const restores = [wrap('pushState'), wrap('replaceState')]
  return () => restores.forEach((restore) => restore())
}

/**
 * 経路で選ぶ段階と URL で選ぶ問題, 段階と問題を移る関数
 *
 * 選んだ問題は URL の検索の引数 `project` に入れる (`/<段階の鍵>?project=<識別子>`). 経路の頭
 * (basename) に入れると, 問題を替えるたびに部品を作り直すことになり, 部品が外れずに問題を
 * 替えて下書きを守る形 (R10) と合わないため. 部品のルーターが移動で検索の引数を落としても,
 * 履歴を包んで今の問題を足し戻す. ML-Studio は react-router を使わず, 段階を移るときは
 * `history.pushState` で URL を段階の頭に替え, 戻ると進むは `popstate` で知る. 同じ段階の
 * 間の戻ると進みでは部品を作り直さず, `project` の props だけを替える. 選んだ問題は
 * `localStorage` にも残す (URL に問題が無いときの既定)
 */
export function useStageLocation(): {
  location: StageLocation
  go: StageGo
  changeProject: ProjectChange
  openOverview: OverviewGo
  goHome: HomeGo
  openStage: StageOpen
} {
  const [state, setState] = useState(() => {
    const { stage, project, overview, home } = resolveLocation(true)
    return { stage, project, overview, home, visit: 0 }
  })
  // 段階の中の移動でも替わる今の場所 (同じ値なら描き直さない)
  const [href, setHref] = useState(currentHref)

  useEffect(() => {
    const restore = keepProject(() => setHref(currentHref()))
    const onPopState = () => {
      const { stage, project, replaced, overview, home } = resolveLocation(false)
      setHref(currentHref())
      setState((prev) => {
        if (prev.stage !== stage || prev.overview !== overview || prev.home !== home)
          return { stage, project, overview, home, visit: prev.visit + 1 }
        // 段階の頭を置き換えたときは, 部品のルーターが置き換えの前の経路を読んでいるので作り直す
        if (replaced) return { stage, project, overview, home, visit: prev.visit + 1 }
        return prev.project === project ? prev : { ...prev, project }
      })
    }
    window.addEventListener('popstate', onPopState)
    return () => {
      window.removeEventListener('popstate', onPopState)
      restore()
    }
  }, [])

  // URL の問題を, URL に問題が無いときの既定として残す. 消すのは問題を外したとき (changeProject の null)
  // だけにする (ホームを開いたときと, ホームから問題を選ばずに段階を開いたときに, 古いブックマークの
  // 補いを消さないため)
  useEffect(() => {
    if (state.project !== null) writeStorage(PROJECT_KEY, state.project)
  }, [state.project])

  const go = useCallback<StageGo>((next, path = null, mode = 'push', part = null) => {
    // 問題は今の URL から引き継ぐ. 同じ段階の頭を押し直したときは履歴を増やさず, 段階の頭から
    // 作り直す. 段階の中の行き先へは履歴を増やして移る. `replace` は履歴を増やさずに移る.
    // 段を替える移動は, 同じ段階の頭でも履歴を増やし, 新しい履歴に段を残す (戻るで前の段に戻すため)
    const project = projectFromSearch(window.location.search)
    const url = stagePathUrl(next, path, project)
    const same = stageFromPath(window.location.pathname) === next
    if (same && safeStagePath(next, path) !== null) {
      // 同じ段階の中の行き先へは部品を作り直さず (書きかけを消さないため), 履歴を進めて
      // popstate で部品のルーターに通知する. ML-Studio の見張りも同じ段階なので今の場所だけを読み直す
      original.pushState(pushedState(part), '', url)
      window.dispatchEvent(new PopStateEvent('popstate'))
      return
    }
    // 置き換えは今の state を引き継ぎ, 増やすときは段だけを引き継ぐ
    if (mode === 'replace' || (path === null && same && part === null))
      original.replaceState(replacedState(part), '', url)
    else original.pushState(pushedState(part), '', url)
    setHref(currentHref())
    setState((prev) => ({
      stage: next,
      project,
      overview: false,
      home: false,
      visit: prev.visit + 1,
    }))
  }, [])

  const openOverview = useCallback<OverviewGo>((chosen) => {
    // 渡した問題か今の問題で開く. 開くたびに読み直すよう, 開いていても作り直す.
    // 別の問題を開くときは段を引き継がない (段は問題ごとのため)
    const current = projectFromSearch(window.location.search)
    const project = chosen ?? current
    if (project === null) return
    const url = overviewUrl(project)
    if (isOverviewPath(window.location.pathname) && project === current)
      original.replaceState(replacedState(), '', url)
    else original.pushState(project === current ? pushedState() : null, '', url)
    setHref(currentHref())
    setState((prev) => ({
      ...prev,
      project,
      overview: true,
      home: false,
      visit: prev.visit + 1,
    }))
  }, [])

  const goHome = useCallback<HomeGo>((mode = 'push') => {
    // 開いていても作り直す (開くたびに一覧を読み直すため). 開いているときは履歴を増やさない
    if (mode === 'replace' || isHomePath(window.location.pathname))
      original.replaceState(null, '', HOME_PATH)
    else original.pushState(null, '', HOME_PATH)
    setHref(currentHref())
    setState((prev) => ({
      stage: FIRST_STAGE,
      project: null,
      overview: false,
      home: true,
      visit: prev.visit + 1,
    }))
  }, [])

  const openStage = useCallback<StageOpen>((next, project) => {
    original.pushState(null, '', stageUrl(next, project))
    setHref(currentHref())
    setState((prev) => ({
      stage: next,
      project,
      overview: false,
      home: false,
      visit: prev.visit + 1,
    }))
  }, [])

  const changeProject = useCallback<ProjectChange>((next, mode) => {
    if (projectFromSearch(window.location.search) === next) return
    if (next === null) writeStorage(PROJECT_KEY, null)
    // 段階の中の経路は残し, 部品は作り直さない (部品が `project` の props の変化で追う)
    // 置き換えは今の state を引き継ぐ. 別の問題の履歴を増やすときは, 段を引き継がない (段は問題ごとのため)
    if (mode === 'push') original.pushState(null, '', currentWith(next))
    else original.replaceState(replacedState(), '', currentWith(next))
    setHref(currentHref())
    setState((prev) => ({ ...prev, project: next }))
  }, [])

  const page = state.home ? 'home' : state.overview ? 'overview' : state.stage
  return {
    location: {
      stage: state.stage,
      home: state.home,
      overview: state.overview,
      project: state.project,
      key: `${page}:${state.visit}`,
      href,
    },
    go,
    changeProject,
    openOverview,
    goHome,
    openStage,
  }
}
