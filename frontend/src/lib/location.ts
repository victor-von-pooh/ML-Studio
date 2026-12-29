import { useCallback, useEffect, useState } from 'react'

import {
  FIRST_STAGE,
  HOME_PATH,
  PROJECT_ID_PATTERN,
  PART_PARAM,
  PROJECT_PARAM,
  START_PATH,
  answerUrl,
  isAnswerPath,
  isHomePath,
  isOverviewPath,
  isStartPath,
  overviewUrl,
  partFromSearch,
  projectFromSearch,
  rawProjectFromSearch,
  searchWithPart,
  searchWithProject,
  stageFromPath,
  stageBase,
  stageUrl,
  themeFromPath,
  themeUrl,
  type StageKey,
} from '../stages'
import { PROJECT_KEY, readStorage, writeStorage } from './storage'

/** 選んだ段階と問題, 段階のルートの部品を作り直すための回数 */
export interface StageLocation {
  /** パスの最初の区切りで選んだ段階 (ホームと問題のページでは最初の段階) */
  stage: StageKey
  /** ホーム (`/`) を開いているか */
  home: boolean
  /** 問題のページ (`/overview`) を開いているか */
  overview: boolean
  /** 答えと次の問いを決める画面 (`/themes/next`) を開いているか */
  answer: boolean
  /** 問いから始める画面 (`/themes/new`) を開いているか */
  start: boolean
  /** 開いているテーマの画面 (`/themes/<識別子>`) のテーマの識別子 (開いていなければ null) */
  theme: string | null
  /** 検索の引数 `project` で選んだ問題の識別子 (入っていなければ null) */
  project: string | null
  /** ルートの部品の key (段階を移るか, 同じ段階を押し直すたびに替わる) */
  key: string
  /** 今の経路と検索の文字列 (段階の中の移動でも替わる. 次にすることのボタンを出すかに使う) */
  href: string
  /** 検索の引数 `part` の段の名前 (入っていなければ null. 問題の段かは確かめない) */
  part: string | null
  /** URL を替えた回数 (同じ URL へ移っても増える. 移る前に決めたことを, 移った後に使わないため) */
  moves: number
}

/**
 * 段階を移る関数 (`path` は段階の頭からの相対の行き先. 省くか null なら段階の頭. `mode` を
 * `replace` にすると, 履歴を増やさずに今の履歴を置き換える. `part` を渡すと, 行き先の URL の段を
 * その段にする. 段を替える移動は, 同じ段階の頭でも履歴を増やす. 省けば今の URL の段を引き継ぐ)
 */
export type StageGo = (
  stage: StageKey,
  path?: string | null,
  mode?: 'push' | 'replace',
  part?: string,
) => void

/** 問題のページを開く関数 (`project` を省けば今の問題で開く. 履歴を増やす) */
export type OverviewGo = (project?: string) => void

/** ホームを開く関数 (`replace` は今の履歴を置き換える. 既定は履歴を増やす) */
export type HomeGo = (mode?: 'push' | 'replace') => void

/** 問題の答えと次の問いを決める画面を開く関数 (履歴を増やす) */
export type AnswerGo = (project: string) => void

/** 問いから始める画面を開く関数 (履歴を増やす) */
export type StartGo = () => void

/** テーマの画面を開く関数 (`replace` は今の履歴を置き換える. 既定は履歴を増やす) */
export type ThemeGo = (id: string, mode?: 'push' | 'replace') => void

/**
 * 問題を決めて段階を開く関数 (問題を持たないホームとテーマの画面から開くときに使う. `path` は段階の
 * 頭からの相対の行き先で, 省けば段階の頭. 履歴を増やす)
 */
export type StageOpen = (stage: StageKey, project: string | null, path?: string | null) => void

/** 問題を替える関数 (`push` は履歴を増やす. `replace` は今の履歴を置き換える) */
export type ProjectChange = (project: string | null, mode: 'push' | 'replace') => void

/**
 * 今の URL の段を替える関数 (経路と他の引数は残す. null は外す. `push` は履歴を増やす.
 * `replace` は今の履歴を置き換える)
 */
export type PartChange = (part: string | null, mode: 'push' | 'replace') => void

/** 履歴を書き換える元の関数 (ML-Studio が自分で経路を替えるときは, 引数を足さずにこちらを使う) */
const original = {
  pushState: window.history.pushState.bind(window.history),
  replaceState: window.history.replaceState.bind(window.history),
}

/** 履歴の state を, 中身を足せる形で読む (object でなければ空) */
const stateObject = (data: unknown): Record<string, unknown> =>
  typeof data === 'object' && data !== null && !Array.isArray(data)
    ? (data as Record<string, unknown>)
    : {}

/**
 * 今の履歴を置き換えるときの state (今の state を引き継ぐ. 部品のルーターの中身 (React Router の
 * `usr`, `key`, `idx`) を消さないため)
 */
const replacedState = (): Record<string, unknown> => ({ ...stateObject(window.history.state) })

/** ML-Studio が自分で `popstate` を送っている間か (ブラウザの戻ると進むと見分けるため) */
let ownPopState = false

/** 今の `popstate` を ML-Studio が送ったか (段階の中の行き先へ移るときに送る) */
export const isOwnPopState = () => ownPopState

/** 部品のルーターに今の URL を知らせる `popstate` を送る (見張りは同じ流れの中で呼ばれる) */
function notifyPopState(): void {
  ownPopState = true
  try {
    window.dispatchEvent(new PopStateEvent('popstate'))
  } finally {
    ownPopState = false
  }
}

/**
 * 今の経路 (段階の中の経路と # はそのまま) の検索の引数の問題と段を替えた URL (段は問題ごとなので,
 * 問題を替えるときは段も外す)
 */
function currentWith(project: string | null, part: string | null): string {
  const { pathname, search, hash } = window.location
  return `${pathname}${searchWithPart(searchWithProject(search, project), part)}${hash}`
}

/** 今の URL の段 */
const currentPart = () => partFromSearch(window.location.search)

/**
 * データの分析の段階を開いていれば, URL を段階の頭に戻す (問題と段は残し, 履歴は増やさない. 部品は
 * 作り直さないので, 呼ぶ側で作り直す)
 *
 * データの分析の画面の URL は, 開いたデータを指す. 問題のデータを替えた後に同じ URL で作り直すと,
 * 消えた前のデータを読もうとする. 段階の頭から開けば, 替えたデータが開く
 */
export function rewindData(): void {
  const { pathname, search } = window.location
  if (stageFromPath(pathname) !== 'data') return
  const url = stageUrl('data', projectFromSearch(search), currentPart())
  window.history.replaceState(replacedState(), '', url)
}

/** 開いている画面 (段階の画面なら, 後ろの 5 つはどれも立たない) */
interface Page {
  stage: StageKey
  project: string | null
  overview: boolean
  home: boolean
  answer: boolean
  start: boolean
  theme: string | null
}

/** 今の URL で開く画面 (`replaced` は URL を置き換えたか) */
interface Resolved extends Page {
  replaced: boolean
}

/** 問題を選んでいない最初の段階 (画面を替えるときは, ここに替わる所だけを重ねる) */
const FIRST_PAGE: Page = {
  stage: FIRST_STAGE,
  project: null,
  overview: false,
  home: false,
  answer: false,
  start: false,
  theme: null,
}

/**
 * 今の URL から画面と問題を選ぶ
 *
 * `/` はホームにし, 段階に合わない経路 (知らない頭) はホームに置き換える (履歴を増やさない).
 * ホームは問題を持たないので, `localStorage` の `studio-project` があっても段階の画面へ移さず,
 * URL の `project` も外す. 段階の画面と問題のページは URL の問題を先にし, 開いたとき (`initial`) に
 * URL に問題が無ければ `studio-project` を既定にして URL に入れる (古いブックマークの補い).
 * 問題のページと, 答えと次の問いを決める画面で問題が決まらなければホームへ移す
 */
export function resolveLocation(initial: boolean): Resolved {
  const { pathname, search, hash } = window.location
  const known = stageFromPath(pathname)
  const raw = rawProjectFromSearch(search)
  const fromUrl = projectFromSearch(search)
  const saved = initial ? readStorage(PROJECT_KEY) : null
  const stored = saved !== null && PROJECT_ID_PATTERN.test(saved) ? saved : null
  const home = (replaced: boolean): Resolved => ({ ...FIRST_PAGE, home: true, replaced })
  if (isOverviewPath(pathname)) {
    const project = fromUrl ?? stored
    if (project === null) {
      original.replaceState(replacedState(), '', `${HOME_PATH}${hash}`)
      return home(true)
    }
    // 段は URL の問題と同じ問題のときだけ残す (段は問題ごとのため)
    const part = project === fromUrl ? partFromSearch(search) : null
    const replaced = project !== raw || `${pathname}${search}` !== overviewUrl(project, part)
    if (replaced) original.replaceState(replacedState(), '', `${overviewUrl(project, part)}${hash}`)
    return { ...FIRST_PAGE, project, overview: true, replaced }
  }
  if (isAnswerPath(pathname)) {
    // 答えは問題に 1 つなので, 段は外す
    const project = fromUrl ?? stored
    if (project === null) {
      original.replaceState(replacedState(), '', `${HOME_PATH}${hash}`)
      return home(true)
    }
    const replaced = `${pathname}${search}` !== answerUrl(project)
    if (replaced) original.replaceState(replacedState(), '', `${answerUrl(project)}${hash}`)
    return { ...FIRST_PAGE, project, answer: true, replaced }
  }
  if (isStartPath(pathname)) {
    // これから始めるので, 問題を持たない
    const replaced = `${pathname}${search}` !== START_PATH
    if (replaced) original.replaceState(replacedState(), '', `${START_PATH}${hash}`)
    return { ...FIRST_PAGE, start: true, replaced }
  }
  const theme = themeFromPath(pathname)
  if (theme !== null) {
    // テーマはいくつもの問題をまとめるので, 問題を持たない
    const replaced = `${pathname}${search}` !== themeUrl(theme)
    if (replaced) original.replaceState(replacedState(), '', `${themeUrl(theme)}${hash}`)
    return { ...FIRST_PAGE, theme, replaced }
  }
  if (known === null) {
    // 知らない経路と, 問題か段の入った `/` は `/` に置き換える (# は残す)
    if (!isHomePath(pathname) || raw !== null || partFromSearch(search) !== null) {
      original.replaceState(replacedState(), '', `${HOME_PATH}${hash}`)
      return home(true)
    }
    return home(false)
  }
  // 識別子の形でない値は URL から外す (部品には渡さない)
  const project = fromUrl ?? stored
  if (project !== raw) {
    original.replaceState(
      replacedState(),
      '',
      currentWith(project, project === fromUrl ? partFromSearch(search) : null),
    )
    return { ...FIRST_PAGE, stage: known, project, replaced: true }
  }
  return { ...FIRST_PAGE, stage: known, project, replaced: false }
}

/** 今の経路と検索の文字列 */
export const currentHref = () => `${window.location.pathname}${window.location.search}`

/** 今の場所を読み直し, URL を替えた回数を 1 つ増やす */
const moved = (prev: { moves: number }) => ({ href: currentHref(), moves: prev.moves + 1 })

/** 経路と検索の文字列から段の名前を読む (無ければ null) */
function partOfHref(href: string): string | null {
  const at = href.indexOf('?')
  return at === -1 ? null : partFromSearch(href.slice(at))
}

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
 * 段階の頭と段階の中の行き先から, 今の問題と段を入れた URL を作る
 *
 * 行き先の検索の引数は書き方のまま残し, `project` と `part` の組だけを今の値にする (null は外す.
 * 行き先の `path` に `part` があっても二重にしない). 組んだ経路が段階の頭の下に無いとき
 * (`/../infer`, `/%2e%2e/train` など) は段階の頭にする (段階の外へ移るリンクを作らないため)
 *
 * @param stage - 段階
 * @param path - 段階の頭からの相対の行き先 (`/` から始まる. null は段階の頭)
 * @param project - 入れる問題 (null は入れない)
 * @param part - 入れる段の名前 (null は入れない. 問題が null なら入れない)
 * @returns 経路と検索の文字列と #
 */
export function stagePathUrl(
  stage: StageKey,
  path: string | null,
  project: string | null,
  part: string | null = null,
) {
  const inside = safeStagePath(stage, path)
  if (inside === null) return stageUrl(stage, project, part)
  const target = new URL(`${stageBase(stage)}${inside}`, window.location.origin)
  const search = searchWithPart(
    searchWithProject(target.search, project),
    project === null ? null : part,
  )
  return `${target.pathname}${search}${target.hash}`
}

/**
 * `part` を外した経路と検索の文字列 (段の欄で段を替えても同じ画面として比べるため)
 *
 * @param href - 経路と検索の文字列
 */
export function hrefWithoutPart(href: string): string {
  const url = new URL(href, window.location.origin)
  return `${url.pathname}${searchWithPart(url.search, null)}`
}

/**
 * 同じ場所かを比べるときに見ない検索の引数 (選んだ問題, 開いている段, 問題の画面で開いている節.
 * どれも同じ画面の中の選びで, 行き先が指さなくても同じ画面とみなすため. 段の違いは, 次にすることの
 * バーが段を別に比べる)
 */
export const IGNORED_PARAMS = [PROJECT_PARAM, PART_PARAM, 'section']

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
 * 今の URL の問題と段を引き継ぐように履歴を包む. 段は, 行き先が今と同じ問題か問題を持たないときだけ
 * 足す (段は問題ごとのため). 移った後に `onChange` を呼ぶ. 戻した後の関数を返す
 */
function keepProject(onChange: () => void): () => void {
  const wrap = (name: 'pushState' | 'replaceState') => {
    // 包む前の値を覚え, 外すときにその値へ戻す (二重に包まない)
    const before = window.history[name]
    const write = (data: unknown, unused: string, url?: string | URL | null) => {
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
      const part = currentPart()
      if (
        project !== null &&
        target.origin === window.location.origin &&
        stageFromPath(target.pathname) !== null
      ) {
        const own = projectFromSearch(target.search)
        let search = target.search
        if (own === null) search = searchWithProject(search, project)
        if (part !== null && (own === null || own === project) && partFromSearch(search) === null)
          search = searchWithPart(search, part)
        if (search !== target.search) {
          before.call(window.history, data, unused, target.pathname + search + target.hash)
          return
        }
      }
      // 足さない移動 (別の origin, 段階の頭以外, 問題と段を持つ移動) は渡された URL のまま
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
 * 替えて下書きを守る形と合わないため. 部品のルーターが移動で検索の引数を落としても,
 * 履歴を包んで今の問題を足し戻す. ML-Studio は react-router を使わず, 段階を移るときは
 * `history.pushState` で URL を段階の頭に替え, 戻ると進むは `popstate` で知る. 同じ段階の
 * 間の戻ると進みでは, 問題が同じなら部品を作り直さず, 問題が替われば作り直す. 選んだ問題は
 * `localStorage` にも残す (URL に問題が無いときの既定). 段に分けた問題で開いている段は URL の
 * `part` に入れ, 問題と同じく足し戻す
 */
export function useStageLocation(): {
  location: StageLocation
  go: StageGo
  changeProject: ProjectChange
  openOverview: OverviewGo
  goHome: HomeGo
  openAnswer: AnswerGo
  openStart: StartGo
  openTheme: ThemeGo
  openStage: StageOpen
  changePart: PartChange
} {
  const [state, setState] = useState<Page & { visit: number }>(() => {
    const { replaced: _, ...page } = resolveLocation(true)
    return { ...page, visit: 0 }
  })
  // 段階の中の移動でも替わる今の場所と, URL を替えた回数 (同じ URL へ移っても数える)
  const [place, setPlace] = useState(() => ({ href: currentHref(), moves: 0 }))

  useEffect(() => {
    const restore = keepProject(() => setPlace(moved))
    const onPopState = () => {
      const { replaced, ...page } = resolveLocation(false)
      setPlace(moved)
      setState((prev) => {
        const next = { ...page, visit: prev.visit + 1 }
        if (
          prev.stage !== page.stage ||
          prev.overview !== page.overview ||
          prev.home !== page.home ||
          prev.answer !== page.answer ||
          prev.start !== page.start ||
          prev.theme !== page.theme
        )
          return next
        // 段階の頭を置き換えたときは, 部品のルーターが置き換えの前の経路を読んでいるので作り直す
        if (replaced) return next
        // 問題が替わったときも作り直す (部品の見張りが欄での選び直しと取り違えて段階の最初の画面へ移り,
        // 戻った先の履歴を置き換えないため. 作り直した部品は, 戻った先の URL の画面をそのまま開く)
        if (prev.project !== page.project) return next
        return prev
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

  const go = useCallback<StageGo>((next, path = null, mode = 'push', part) => {
    // 問題は今の URL から引き継ぐ. 同じ段階の頭を押し直したときは履歴を増やさず, 段階の頭から
    // 作り直す. 段階の中の行き先へは履歴を増やして移る. `replace` は履歴を増やさずに移る.
    // 段を替える移動は, 同じ段階の頭でも履歴を増やす (戻るで前の段に戻すため)
    const project = projectFromSearch(window.location.search)
    const before = currentPart()
    const url = stagePathUrl(next, path, project, part ?? before)
    const partChanged = part !== undefined && part !== before
    const same = stageFromPath(window.location.pathname) === next
    if (same && safeStagePath(next, path) !== null) {
      // 同じ段階の中の行き先へは部品を作り直さず (書きかけを消さないため), 履歴を進めて
      // popstate で部品のルーターに通知する. ML-Studio の見張りも同じ段階なので今の場所だけを読み直す
      original.pushState(null, '', url)
      notifyPopState()
      return
    }
    // 置き換えは今の state を引き継ぐ
    if (mode === 'replace' || (path === null && same && !partChanged))
      original.replaceState(replacedState(), '', url)
    else original.pushState(null, '', url)
    setPlace(moved)
    setState((prev) => ({ ...FIRST_PAGE, stage: next, project, visit: prev.visit + 1 }))
  }, [])

  const openOverview = useCallback<OverviewGo>((chosen) => {
    // 渡した問題か今の問題で開く. 開くたびに読み直すよう, 開いていても作り直す.
    // 別の問題を開くときは段を引き継がない (段は問題ごとのため)
    const current = projectFromSearch(window.location.search)
    const project = chosen ?? current
    if (project === null) return
    const url = overviewUrl(project, project === current ? currentPart() : null)
    if (isOverviewPath(window.location.pathname) && project === current)
      original.replaceState(replacedState(), '', url)
    else original.pushState(null, '', url)
    setPlace(moved)
    // 段階は替えない (次にすることの値を, 段階が替わったと見て 2 度読まないため)
    setState((prev) => ({
      ...FIRST_PAGE,
      stage: prev.stage,
      project,
      overview: true,
      visit: prev.visit + 1,
    }))
  }, [])

  const goHome = useCallback<HomeGo>((mode = 'push') => {
    // 開いていても作り直す (開くたびに一覧を読み直すため). 開いているときは履歴を増やさない
    if (mode === 'replace' || isHomePath(window.location.pathname))
      original.replaceState(null, '', HOME_PATH)
    else original.pushState(null, '', HOME_PATH)
    setPlace(moved)
    setState((prev) => ({ ...FIRST_PAGE, home: true, visit: prev.visit + 1 }))
  }, [])

  const openAnswer = useCallback<AnswerGo>((project) => {
    original.pushState(null, '', answerUrl(project))
    setPlace(moved)
    setState((prev) => ({ ...FIRST_PAGE, project, answer: true, visit: prev.visit + 1 }))
  }, [])

  const openStart = useCallback<StartGo>(() => {
    original.pushState(null, '', START_PATH)
    setPlace(moved)
    setState((prev) => ({ ...FIRST_PAGE, start: true, visit: prev.visit + 1 }))
  }, [])

  const openTheme = useCallback<ThemeGo>((theme, mode = 'push') => {
    if (mode === 'replace') original.replaceState(null, '', themeUrl(theme))
    else original.pushState(null, '', themeUrl(theme))
    setPlace(moved)
    setState((prev) => ({ ...FIRST_PAGE, theme, visit: prev.visit + 1 }))
  }, [])

  const openStage = useCallback<StageOpen>((next, project, path = null) => {
    original.pushState(null, '', stagePathUrl(next, path, project))
    setPlace(moved)
    setState((prev) => ({ ...FIRST_PAGE, stage: next, project, visit: prev.visit + 1 }))
  }, [])

  const changeProject = useCallback<ProjectChange>((next, mode) => {
    // 問題を外したときは, URL に問題が無くても消す (消した問題で古い URL を開かないため)
    if (next === null) writeStorage(PROJECT_KEY, null)
    if (projectFromSearch(window.location.search) === next) return
    // 段階の中の経路は残し, 部品は作り直さない (部品が `project` の props の変化で追う)
    // 置き換えは今の state を引き継ぐ. 別の問題へは段を引き継がない (段は問題ごとのため)
    if (mode === 'push') original.pushState(null, '', currentWith(next, null))
    else original.replaceState(replacedState(), '', currentWith(next, null))
    setPlace(moved)
    setState((prev) => ({ ...prev, project: next }))
  }, [])

  const changePart = useCallback<PartChange>((next, mode) => {
    // 経路と他の引数は残し, 部品は作り直さない (段が替われば, ML-Studio が部品の key で作り直す)
    if (currentPart() === next) return
    const url = currentWith(projectFromSearch(window.location.search), next)
    if (mode === 'push') original.pushState(null, '', url)
    else original.replaceState(replacedState(), '', url)
    setPlace(moved)
  }, [])

  const page = state.home
    ? 'home'
    : state.overview
      ? 'overview'
      : state.answer
        ? 'answer'
        : state.start
          ? 'start'
          : state.theme !== null
            ? 'theme'
            : state.stage
  return {
    location: {
      stage: state.stage,
      home: state.home,
      overview: state.overview,
      answer: state.answer,
      start: state.start,
      theme: state.theme,
      project: state.project,
      key: `${page}:${state.visit}`,
      href: place.href,
      moves: place.moves,
      part: partOfHref(place.href),
    },
    go,
    changeProject,
    openOverview,
    goHome,
    openAnswer,
    openStart,
    openTheme,
    openStage,
    changePart,
  }
}
