import { useCallback, useEffect, useState } from 'react'

import { PART_STAGES, type Overview } from './overview'
import { callStudio } from './themes'
import { countText, type Unit } from './units'

// 問題のデータに, モデルを比べるために取り分けた評価用の行が入っていないかを確かめ, 入っていれば除く.
// 列を足した表には評価用の行も入っていることが多く, そのまま学習すると, その行では比べられなくなる.
// 問いを測る評価だけでなく, テーマのほかの評価に使う行も見るので, 何で測るかがまだ決まっていない問いでも入る

/** `/api/studio/problems/{識別子}/evaluation-rows` の応答 */
export interface HeldRows {
  /** 除ける評価用の行の数 (問いを測る評価と, テーマのほかの評価の合計. 入っていなければ 0) */
  rows: number
  /** 初めに取り分けた評価用の行の数 */
  total: number
  /** 評価用の行と同じ会員の行など, 一緒に除くほかの行の数 */
  others: number
  /** 除いた後の行の数 */
  rest_rows: number
  /** 足した列の名前 */
  columns: string[]
  /** 列を足したのに, 評価用の行に値を入れられない理由 (入れられるか, 列を足していなければ null) */
  reason: string | null
  /**
   * 新しい行か評価用の行かを見分けられず, 学習しても言い切れない理由か, データを読めず, 評価用の行が
   * 入っているかを確かめられない理由と, 次にすることか, ほかの評価に使う行を除けない理由 (どれも無ければ
   * null)
   */
  unsure: string | null
  /** データの数え方 */
  unit: Unit
  /**
   * 引き継いだデータとも, 評価用の行を除いた後のデータとも違うか. 引き継いだ後に, 枝分かれした問いで行が
   * 取り分けられると, false のままでも除く行がある
   */
  replaced: boolean
}

/** 評価用の行の様子と, 除く操作 */
export interface Held {
  /** 問題のデータに入っている評価用の行 (除く行も知らせる理由も無ければ null) */
  found: HeldRows | null
  /** 引き継いだ後に, 別のデータに替えているか (引き継いだ行の数を, 今のデータのことと読み違えないため) */
  replaced: boolean
  /** 除いている途中か */
  busy: boolean
  /** 今の画面で除いた行 (除いていなければ null) */
  taken: HeldRows | null
  /** 除けなかった理由 */
  failure: string | null
  /** 除いた回数 (段階の画面を, 替えたデータで作り直すため) */
  times: number
  take: () => void
}

/** 評価用の行の API のパス */
const pathOf = (project: string) => `/problems/${encodeURIComponent(project)}/evaluation-rows`

/** 評価用の行を除いたデータに替える */
export const takeHeldRows = (project: string) => callStudio<HeldRows>('POST', pathOf(project))

/**
 * 確かめる問題か (テーマの問いが付き, まだ答えを確定せず, 今のデータでの学習が済んでいない問題).
 * 学習した後にデータを替えると, 学習の段階は済みのままで, 前の段階が古くなる
 */
function isWatched({ theme, progress }: Overview): boolean {
  if (theme === null || theme.answered || progress?.train?.state === 'running') return false
  return PART_STAGES.some((stage) => {
    const state = progress?.[stage]?.state
    return state !== 'done' && state !== 'skip'
  })
}

/**
 * 問題のデータに入っている評価用の行を確かめる. 問題のデータが替わったときも確かめ直す
 *
 * @param view - 問題の値 (まだ読めていなければ null)
 * @param place - 今の画面を表す値 (替わったら, 除いたことの知らせを消す)
 * @param onTaken - 除いた後に, 問題の値を読み直す関数
 */
export function useHeldRows(view: Overview | null, place: string, onTaken: () => void): Held {
  const project = view?.id ?? null
  const key = view !== null && isWatched(view) ? JSON.stringify([view.id, view.updatedAt]) : null
  const [found, setFound] = useState<{ key: string; rows: HeldRows } | null>(null)
  const [taken, setTaken] = useState<{ place: string; rows: HeldRows } | null>(null)
  const [failed, setFailed] = useState<{ key: string | null; message: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [times, setTimes] = useState(0)

  useEffect(() => {
    if (project === null || key === null) return
    const controller = new AbortController()
    void callStudio<HeldRows>('GET', pathOf(project), undefined, controller.signal).then(
      (reply) => {
        // 確かめられなくても学習はできるので, 読めなかったことは出さない
        if (!controller.signal.aborted && reply.ok) setFound({ key, rows: reply.body })
      },
    )
    return () => controller.abort()
  }, [project, key])

  const take = useCallback(() => {
    if (project === null) return
    setBusy(true)
    setFailed(null)
    void takeHeldRows(project).then((reply) => {
      setBusy(false)
      if (!reply.ok) {
        setFailed({ key, message: reply.message })
        return
      }
      setFound(null)
      setTaken({ place, rows: reply.body })
      setTimes((count) => count + 1)
      onTaken()
    })
  }, [project, key, place, onTaken])

  const now = found !== null && found.key === key ? found.rows : null
  return {
    found: now !== null && (now.rows > 0 || now.reason || now.unsure) ? now : null,
    replaced: now?.replaced === true,
    busy,
    taken: taken?.place === place ? taken.rows : null,
    failure: failed !== null && failed.key === key ? failed.message : null,
    times,
    take,
  }
}

/** 評価用の行と一緒に除くものの例 (フォルダでは, 前のモデルが重複として使わなかった画像などを除く) */
export const linkedOf = (unit: Unit): string =>
  unit === '行' ? '同じ会員の行など' : '前のモデルが重複として使わなかったものなど'

/** 評価用の行を除いた後の知らせ */
export const takenText = ({ rows, others, rest_rows, unit }: HeldRows) => {
  const [held, linked, rest] = [rows, others, rest_rows].map((count) => countText(count, unit))
  const tied = others > 0 ? `と、${linkedOf(unit)}、分けて学習に使えない ${linked}` : ''
  return `評価用の ${held}${tied}を除いた ${rest}に替えました。`
}
