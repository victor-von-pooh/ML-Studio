import { useCallback, useEffect, useRef, useState } from 'react'

import {
  FIRST_STAGE,
  PROJECT_ID_PATTERN,
  projectFromSearch,
  rawProjectFromSearch,
  searchWithProject,
  stageFromPath,
  stageBase,
  stageUrl,
  type StageKey,
} from '../stages'
import { PROJECT_KEY, readStorage, writeStorage } from './storage'

/** 選んだ段階と問題, 段階の根の部品を作り直すための回数 */
export interface StageLocation {
  /** 経路の最初の区切りで選んだ段階 */
  stage: StageKey
  /** 検索の引数 `project` で選んだ問題の識別子 (入っていなければ null) */
  project: string | null
  /** 根の部品の key (段階を移るか, 同じ段階を押し直すたびに替わる) */
  key: string
}

/** 問題を替える関数 (`push` は履歴を増やす. `replace` は今の履歴を置き換える) */
export type ProjectChange = (project: string | null, mode: 'push' | 'replace') => void

/** 履歴を書き換える元の関数 (殻が自分で経路を替えるときは, 引数を足さずにこちらを使う) */
const original = {
  pushState: window.history.pushState.bind(window.history),
  replaceState: window.history.replaceState.bind(window.history),
}

/** 今の経路 (段階の中の経路と # はそのまま) の検索の引数の問題を替えた URL */
function currentWith(project: string | null): string {
  const { pathname, search, hash } = window.location
  return `${pathname}${searchWithProject(search, project)}${hash}`
}

/**
 * 今の URL から段階と問題を選ぶ. 段階に合わない経路 (`/` と知らない頭) は最初の段階の頭に
 * 置き換える (履歴を増やさない). 開いたとき (`initial`) に URL に問題が無ければ,
 * `localStorage` の `studio-project` を既定にして URL に入れる (URL を正にし,
 * URL に問題が無いときだけ既定を使う). `current` は今の選び (段階に合わない経路へ戻ったときに保つ)
 */
export function resolveLocation(
  initial: boolean,
  current: string | null = null,
): {
  stage: StageKey
  project: string | null
  replaced: boolean
} {
  const known = stageFromPath(window.location.pathname)
  const { search, hash } = window.location
  const raw = rawProjectFromSearch(search)
  const fromUrl = projectFromSearch(search)
  const saved = initial ? readStorage(PROJECT_KEY) : null
  const stored = saved !== null && PROJECT_ID_PATTERN.test(saved) ? saved : null
  if (known === null) {
    // 段階に合わない経路は問題を持たないので, 今の選びを保って最初の段階へ移す (他の引数と # は残す)
    const project = fromUrl ?? stored ?? current
    original.replaceState(
      null,
      '',
      `${stageBase(FIRST_STAGE)}${searchWithProject(search, project)}${hash}`,
    )
    return { stage: FIRST_STAGE, project, replaced: true }
  }
  // 識別子の形でない値は URL から外す (部品には渡さない)
  const project = fromUrl ?? stored
  if (project !== raw) {
    original.replaceState(null, '', currentWith(project))
    return { stage: known, project, replaced: true }
  }
  return { stage: known, project, replaced: false }
}

/** 今の URL から段階を選ぶ (合わない経路は最初の段階の頭に置き換える) */
export const readStage = (): StageKey => resolveLocation(true).stage

/**
 * 段階の中の移動 (部品のルーターの `pushState` と `replaceState`) が検索の引数を落としても,
 * 今の URL の問題を引き継ぐように履歴を包む. 戻した後の関数を返す
 */
function keepProject(): () => void {
  const wrap = (name: 'pushState' | 'replaceState') => {
    // 包む前の値を覚え, 外すときにその値へ戻す (二重に包まない)
    const before = window.history[name]
    window.history[name] = (data: unknown, unused: string, url?: string | URL | null) => {
      if (url === undefined || url === null) {
        before.call(window.history, data, unused, url)
        return
      }
      let target: URL
      try {
        target = new URL(url, window.location.href)
      } catch {
        // 読めない URL は触らず, ブラウザの誤りに任せる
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
 * 履歴を包んで今の問題を足し戻す. 殻は react-router を使わず, 段階を移るときは
 * `history.pushState` で URL を段階の頭に替え, 戻ると進むは `popstate` で知る. 同じ段階の
 * 間の戻ると進みでは部品を作り直さず, `project` の props だけを替える. 選んだ問題は
 * `localStorage` にも残す (URL に問題が無いときの既定)
 */
export function useStageLocation(): [StageLocation, (stage: StageKey) => void, ProjectChange] {
  const [state, setState] = useState(() => {
    const { stage, project } = resolveLocation(true)
    return { stage, project, visit: 0 }
  })

  // 戻ると進むで読むための今の選び
  const latest = useRef(state.project)
  useEffect(() => {
    latest.current = state.project
  }, [state.project])

  useEffect(() => {
    const restore = keepProject()
    const onPopState = () => {
      const { stage, project, replaced } = resolveLocation(false, latest.current)
      setState((prev) => {
        if (prev.stage !== stage) return { stage, project, visit: prev.visit + 1 }
        // 段階の頭を置き換えたときは, 部品のルーターが置き換えの前の経路を読んでいるので作り直す
        if (replaced) return { stage, project, visit: prev.visit + 1 }
        return prev.project === project ? prev : { ...prev, project }
      })
    }
    window.addEventListener('popstate', onPopState)
    return () => {
      window.removeEventListener('popstate', onPopState)
      restore()
    }
  }, [])

  // URL の問題を, URL に問題が無いときの既定として残す
  useEffect(() => {
    writeStorage(PROJECT_KEY, state.project)
  }, [state.project])

  const go = useCallback((next: StageKey) => {
    // 問題は今の URL から引き継ぐ. 同じ段階を押し直したときは履歴を増やさず, 段階の頭から作り直す
    const project = projectFromSearch(window.location.search)
    const url = stageUrl(next, project)
    if (stageFromPath(window.location.pathname) === next) original.replaceState(null, '', url)
    else original.pushState(null, '', url)
    setState((prev) => ({ stage: next, project, visit: prev.visit + 1 }))
  }, [])

  const changeProject = useCallback<ProjectChange>((next, mode) => {
    if (projectFromSearch(window.location.search) === next) return
    // 段階の中の経路は残し, 部品は作り直さない (部品が `project` の props の変化で追う)
    original[mode === 'push' ? 'pushState' : 'replaceState'](null, '', currentWith(next))
    setState((prev) => ({ ...prev, project: next }))
  }, [])

  return [
    { stage: state.stage, project: state.project, key: `${state.stage}:${state.visit}` },
    go,
    changeProject,
  ]
}
