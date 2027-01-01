import { useCallback, useEffect, useState } from 'react'

import { STAGES, type StageKey } from '../stages'
import { failureText } from './auth'
import { loadScreenNames, nameOf, type ScreenNames } from './names'
import {
  EMPTY,
  backStepOf,
  fallback,
  fromNext,
  isAfterStale,
  isWaiting,
  labelOf,
  nextStepOf,
  reasonOf,
  settledDetailOf,
  toProgress,
  type NextStep,
  type ProgressMap,
  type StageProgress,
} from './progress'
import { unusedText, type PassedRows } from './themes'

// 問題のページの値. `GET /api/studio/problems/{識別子}` の応答を読み,
// 次にすることとカードの頭の文を選ぶ

/** 段ごとに持つ段階 (推論の段階は段を選ばない) */
export const PART_STAGES = ['problem', 'data', 'model', 'train'] as const satisfies StageKey[]

/** 段ごとに持つ段階の鍵 */
export type PartStageKey = (typeof PART_STAGES)[number]

/** 1 つの段の 4 つの段階の進み (読めない段階は null) */
export type PartProgress = Record<PartStageKey, StageProgress | null>

/** 段の名前と, その段の進み */
export interface OverviewPart {
  part: string
  progress: PartProgress
}

/** 実験と推論の結果の判定 (赤は `bad`. 判定が無いか灰なら `level` は null) */
export interface Verdict {
  level: 'good' | 'unclear' | 'bad' | null
  reason: string | null
}

/** この結果の判定の色 (緑, 黄, 赤, 灰) */
export type ConclusionLevel = 'good' | 'unclear' | 'bad' | 'unknown'

/** 結論の良し悪し (推論の段階の結論の画面と同じラベル) */
export interface Conclusion {
  /** 判定の色 (`brief.level`. 要約が無ければ null) */
  level: ConclusionLevel | null
  /** バッジの語 (「この結果: 注意」など. 名前の表の level_verdicts. 表が無ければ色の値のまま) */
  label: string | null
  /** 黄のときにバッジのすぐ後に出す, 理由の文の頭 (「差がはっきりしない」. 他は null) */
  head: string | null
}

/** 実験の 1 件 */
export interface Experiment {
  job: string
  /** ジョブの状態 (学習・評価の段階の値) */
  state: string
  /** ジョブの状態の名前 (バックエンドの `state_name`. 画面は名前の写しを持たない) */
  stateName: string
  startedAt: string | null
  /** 実験の名前 (学習・評価の段階で付けた名前. 無ければ null) */
  name: string | null
  /** モデルの定義の名前 */
  model: string | null
  verdict: Verdict
  /** 学習・評価の段階の中の行き先 */
  path: string | null
}

/** 段ごとの実験 (段が 1 つの問題と, どの段にも当たらない実験は `part` が null) */
export interface ExperimentGroup {
  part: string | null
  items: Experiment[]
  /** 6 件以上あるか */
  more: boolean
  /** 学習のプロジェクトの画面 (学習・評価の段階の中の行き先. ジョブが無ければ null) */
  path: string | null
}

/** 推論の結果の 1 件 */
export interface InferResult {
  id: string
  createdAt: string | null
  /** パッケージを作った段の名前 */
  part: string | null
  /** 段をつないだ推論か */
  chained: boolean
  /**
   * 結果の画面が答えを出す段 (段の推論パッケージを単独で使った結果はその段, 段をつないだ結果は
   * 最終の答えを決める段. 分からなければ null)
   */
  answerPart: string | null
  /** 要約の「決めたこと」 (`brief.decided`. 無ければ null) */
  decided: string | null
  /** 推論パッケージの元の実験の判定 (学習の評価. `experiment_verdict`) */
  verdict: Verdict
  /** 結論の良し悪し (`brief.level` を結論の画面と同じラベルにしたもの) */
  conclusion: Conclusion
  /** 「この結果: 注意」と「この結果: 判定できない」のときの, 何に注意するかの文 (他は null) */
  caution: string | null
  /** 推論の段階の中の行き先 */
  path: string | null
}

/** 問題を始めた, 前の答えで選んだ層 */
export interface BegunLayer {
  /** 公開のモデルの名前 */
  model: string
  /** 層の名前 (「層 8」) */
  layer: string
  /** 層を測ったデータを入れられなかった理由 (無いか, その後で問題にデータが入れば null) */
  left: string | null
  /** モデルと層を, 問題の設定に書けなかったことと直し方 (書けていれば null) */
  unset: string | null
  /** モデルのテンプレートが, 今の問題の設定で, その層から組むものになるか (読めなければ null) */
  used: boolean | null
  /** データの分析の手順の下書きも, その層に合わせて作るか */
  drafted: boolean
  /** 層を使わない理由と, 使うために選ぶもの (`used` が false のときだけある) */
  unused: string | null
}

/** 問題が付いているテーマと問い */
export interface ThemeLink {
  /** テーマの識別子 */
  id: string
  /** テーマの目指すこと */
  goal: string
  /** 何番目の問いか (1 から) */
  order: number
  /** 答えを確定したか */
  answered: boolean
  /** 答えの見直しが必要か */
  review: boolean
  /** 答えを確定した後に, 新しい推論の結果が出たか (一覧では, 見直しに関わる問いだけに入る. ほかは偽) */
  renewed: boolean
  /** 今の推論の結果で, 答えを確定し直せるか (`renewed` と一緒に読む. 読んでいなければ真) */
  decidable: boolean
  /** この答えを前提にした次の問い (問題がまだ無いか消えていれば `problem` は null) */
  next: { text: string; problem: string | null } | null
  /**
   * 評価に使う行を除いて, この問題に渡した行 (問題を作ったときか, 後で入れ直したデータから除いたときのもの.
   * 除いておらず, 除けなかったものも無ければ null)
   */
  passed: PassedRows | null
  /** 問題を作ったときに, 前の問題で選んだモデルの定義を引き継げなかったか */
  uncarried: boolean
  /** 問題を作ったときに, 学習・評価の段階が答えず, そのモデルの学習の設定を渡せなかったか */
  uncarriedSettings: boolean
  /** 前の答えで選んだ層から始めた問題なら, その層と, 問題の設定に入れられなかったもの */
  begun: BegunLayer | null
  /** 強化学習で学習した方策を, 環境で動かして比べる問いか */
  policy: boolean
  /** この問題に推論の結果が無い間, 前の問いで選んだモデルを作り直さずに測って答えられるか */
  borrows: boolean
}

/** 問題のページの値 */
export interface Overview {
  id: string
  name: string
  updatedAt: string | null
  /** 読めない問題か */
  broken: boolean
  /** 段の名前の並び (段が 1 つの問題は空) */
  parts: string[]
  /** 段を選ばない進み (読めない問題は null) */
  progress: ProgressMap | null
  /** 段ごとの進み */
  partProgress: OverviewPart[]
  /** 段ごとの実験 (学習・評価の段階を読めなければ null) */
  experiments: ExperimentGroup[] | null
  /** 推論の結果 (推論の段階を読めなければ null) */
  results: { items: InferResult[]; more: boolean } | null
  /** 付いているテーマと問い (付いていなければ null) */
  theme: ThemeLink | null
}

/** 中身の型を見ずに読む値 */
type Raw = Record<string, unknown>

const isRaw = (value: unknown): value is Raw =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

const textOf = (value: unknown): string | null =>
  typeof value === 'string' && value !== '' ? value : null

const rawList = (value: unknown): Raw[] => (Array.isArray(value) ? value.filter(isRaw) : [])

/** 段階の中の行き先か (`/` から始まり, `//` と `\\` で別の場所を指さない) */
const pathOf = (value: unknown): string | null =>
  typeof value === 'string' && /^\/(?![/\\])/.test(value) && !value.includes('\\') ? value : null

const LEVELS = ['good', 'unclear', 'bad'] as const

function toVerdict(value: unknown): Verdict {
  if (!isRaw(value)) return { level: null, reason: null }
  const level = LEVELS.find((item) => item === value.level) ?? null
  return { level, reason: textOf(value.reason) }
}

/** 段階の鍵ごとの進みを読む (無いか形が違う段階は null) */
function toProgressMap(value: unknown): ProgressMap | null {
  if (!isRaw(value)) return null
  const map: ProgressMap = { ...EMPTY }
  for (const stage of STAGES) map[stage.key] = toProgress(value[stage.key])
  return map
}

const CONCLUSION_LEVELS = ['good', 'unclear', 'bad', 'unknown'] as const

/** 色を持たない前の API の要約の, ラベルのキーから色 (黄か灰かは分からないので灰にする) */
const VERDICT_COLORS: Record<string, ConclusionLevel> = {
  reliable: 'good',
  unreliable: 'bad',
  unknown: 'unknown',
}

/**
 * 要約の判定の色. 色は `brief.level` から決め, ラベルのキー `brief.verdict` からは決めない
 * (黄と灰はキーがどちらも unknown のため). 色の無い前の API だけキーから決める
 *
 * @param brief - 結果の要約 (無ければ null)
 * @returns 判定の色 (要約が無いか, 知らない値なら null)
 */
function levelOf(brief: Raw | null): ConclusionLevel | null {
  if (brief === null) return null
  const level = CONCLUSION_LEVELS.find((item) => item === brief.level)
  if (level !== undefined) return level
  const verdict = textOf(brief.verdict)
  return verdict !== null && Object.hasOwn(VERDICT_COLORS, verdict)
    ? VERDICT_COLORS[verdict]!
    : null
}

/** 判定できない理由の前に置く接続詞 (ML-Provide の結果の要約の「ただし、…ので、まだ判断できない。」) */
const BUT = 'ただし、'

/**
 * 「この結果: 注意」と「この結果: 判定できない」の印に添える, 何に注意するかの文を取る. 印だけでは
 * 何に注意すればよいか分からないので, 文を添える. 理由の文の頭の言葉 (名前の表の level_verdict_heads の
 * 色の語に「。」を付けたもの. 黄の「差がはっきりしない。」) を外す. 黄の頭の言葉は印のすぐ後に出すため.
 * 灰の理由の文は頭の言葉を持たない. ML-Provide の結論のカードと一覧も同じ扱いにしている.
 * 表が無いときは外さない. 残りに「ただし、」があれば, 最後の「ただし、」の後ろだけを取る
 * (ML-Studio の API の `brief` には `points` が無いので, ML-Provide と違って理由の文だけから取る.
 * 分類と回帰の要約では, 箇条の「…まだ判断できない。」と同じ文になる)
 *
 * @param brief - 結果の要約 (無ければ null)
 * @param names - 名前の表 (読めていなければ null)
 * @returns 何に注意するかの文 (黄か灰でないか, 理由が無ければ null)
 */
function toCaution(brief: Raw | null, names: ScreenNames | null): string | null {
  const level = levelOf(brief)
  if (brief === null || (level !== 'unclear' && level !== 'unknown')) return null
  const reason = textOf(brief.reason)
  if (reason === null) return null
  const head =
    names !== null && Object.hasOwn(names.level_verdict_heads, level)
      ? `${names.level_verdict_heads[level]}。`
      : null
  const rest = head !== null && reason.startsWith(head) ? reason.slice(head.length) : reason
  const at = rest.lastIndexOf(BUT)
  const text = (at >= 0 ? rest.slice(at + BUT.length) : rest).trim()
  return text || null
}

/**
 * 結論の良し悪しを, 色とラベルにする. ラベルは名前の表の level_verdicts (キーは色) から引き, 表が無ければ
 * 色の値のまま. 黄は, バッジのすぐ後に出す理由の文の頭 (level_verdict_heads の unclear) も返す
 *
 * @param brief - 結果の要約 (無ければ null)
 * @param names - 名前の表 (読めていなければ null)
 * @returns 結論の判定 (要約が無いか知らない値は, 色もラベルも null)
 */
function toConclusion(brief: Raw | null, names: ScreenNames | null): Conclusion {
  const level = levelOf(brief)
  if (level === null) return { level: null, label: null, head: null }
  const head =
    level === 'unclear' && names !== null && Object.hasOwn(names.level_verdict_heads, level)
      ? names.level_verdict_heads[level]!
      : null
  return { level, label: nameOf(names?.level_verdicts, level), head }
}

function toPart(row: Raw): OverviewPart | null {
  const part = textOf(row.part)
  if (part === null) return null
  const map = isRaw(row.progress) ? row.progress : {}
  const progress = Object.fromEntries(
    PART_STAGES.map((stage) => [stage, toProgress(map[stage])]),
  ) as PartProgress
  return { part, progress }
}

function toExperiment(row: Raw): Experiment | null {
  const job = textOf(row.job)
  if (job === null) return null
  const state = textOf(row.state) ?? 'unknown'
  return {
    job,
    state,
    // 名前が無いときは状態の値をそのまま出す
    stateName: textOf(row.state_name) ?? state,
    startedAt: textOf(row.started_at),
    name: textOf(row.name),
    model: textOf(row.model),
    verdict: toVerdict(row.verdict),
    path: pathOf(row.path),
  }
}

function toResult(row: Raw, names: ScreenNames | null): InferResult | null {
  const id = textOf(row.id)
  if (id === null) return null
  const brief = isRaw(row.brief) ? row.brief : null
  const chain = isRaw(row.chain) ? row.chain : null
  const part = textOf(row.part)
  return {
    id,
    createdAt: textOf(row.created_at),
    part,
    chained: chain !== null,
    answerPart: chain === null ? part : textOf(chain.final),
    decided: brief === null ? null : textOf(brief.decided),
    verdict: toVerdict(row.experiment_verdict),
    conclusion: toConclusion(brief, names),
    caution: toCaution(brief, names),
    path: pathOf(row.path),
  }
}

function toPassed(value: unknown, unit: unknown): ThemeLink['passed'] {
  if (!isRaw(value)) return null
  const countOf = (count: unknown) => (typeof count === 'number' ? count : null)
  const rows = {
    evaluation_rows: countOf(value.evaluation_rows),
    rest_rows: countOf(value.rest_rows),
    excluded_rows: countOf(value.excluded_rows),
    dropped_rows: countOf(value.dropped_rows),
    left: textOf(value.left),
  }
  // 前のモデルと同じ行で比べられない理由だけのときは, テーマの画面で伝える
  return rows.evaluation_rows === null && rows.dropped_rows === null && rows.left === null
    ? null
    : { ...rows, unit: unit === '件' ? '件' : '行' }
}

/** 選んだ層から始めた問題の, モデルの段階のそばに出す文. 層から組むとは, 使うと分かったときだけ書く */
export function begunText({ model, layer, unset, used, drafted, unused }: BegunLayer): string {
  if (unset !== null) return unset
  const name = `${model} の${layer} `
  if (used === true) {
    const draft = drafted ? 'データの分析の手順の下書きも、この層に合わせて作ります。' : ''
    return `${name}からモデルを組みます。モデルの名前と層の番号は、問題の設定に入っています。${draft}`
  }
  const rest =
    unused === null
      ? 'モデルの名前と層の番号は、問題の設定に入れました。使うかどうかは、問題の設定で確かめてください。'
      : unusedText(unused)
  return `${name}を選んで始めた問題です。${rest}`
}

/** 選んだ層から始めた記録を読む (始めていないか, 形が合わなければ null) */
function toBegun(value: unknown): BegunLayer | null {
  if (!isRaw(value) || !isRaw(value.model) || !isRaw(value.layer)) return null
  const model = textOf(value.model.name)
  const layer = textOf(value.layer.name)
  return model === null || layer === null
    ? null
    : {
        model,
        layer,
        left: textOf(value.left),
        unset: textOf(value.unset),
        used: typeof value.used === 'boolean' ? value.used : null,
        drafted: value.drafted === true,
        unused: textOf(value.unused),
      }
}

function toThemeLink(value: unknown): ThemeLink | null {
  if (!isRaw(value)) return null
  const id = textOf(value.id)
  if (id === null || typeof value.order !== 'number') return null
  const next = isRaw(value.next) ? value.next : null
  const text = next === null ? null : textOf(next.text)
  return {
    id,
    goal: textOf(value.goal) ?? id,
    order: value.order,
    answered: value.answered === true,
    review: value.review === true,
    renewed: value.renewed === true,
    decidable: value.decidable !== false,
    next: next === null || text === null ? null : { text, problem: textOf(next.problem) },
    passed: toPassed(value.passed, value.unit),
    uncarried: value.uncarried === true,
    uncarriedSettings: value.uncarried_settings === true,
    begun: toBegun(value.begun),
    policy: value.policy === true,
    borrows: value.borrows === true,
  }
}

/**
 * `GET /api/studio/problems/{識別子}` の応答を読む
 *
 * @param body - 応答の本文
 * @param names - 判定のラベルに使う名前の表 (読めていなければ null. ラベルは値のまま)
 * @returns 問題のページの値 (識別子が無いなど形が合わなければ null)
 */
export function toOverview(body: unknown, names: ScreenNames | null = null): Overview | null {
  if (!isRaw(body)) return null
  const id = textOf(body.id)
  if (id === null) return null
  const parts = Array.isArray(body.parts)
    ? body.parts.filter((part): part is string => typeof part === 'string' && part !== '')
    : []
  const experiments = Array.isArray(body.experiments)
    ? rawList(body.experiments).map((group) => ({
        part: textOf(group.part),
        items: rawList(group.items).flatMap((row) => toExperiment(row) ?? []),
        more: group.more === true,
        path: pathOf(group.path),
      }))
    : null
  const results = isRaw(body.results)
    ? {
        items: rawList(body.results.items).flatMap((row) => toResult(row, names) ?? []),
        more: body.results.more === true,
      }
    : null
  return {
    id,
    name: textOf(body.name) ?? id,
    updatedAt: textOf(body.updated_at),
    broken: body.broken === true,
    parts,
    progress: toProgressMap(body.progress),
    partProgress: rawList(body.part_progress).flatMap((row) => toPart(row) ?? []),
    experiments,
    results,
    theme: toThemeLink(body.theme),
  }
}

/** 問題のページの次にすること (段階の並びの次にすることに, 開く段を足したもの) */
export interface OverviewStep extends NextStep {
  /** 開く段 (段が 1 つの問題と, 段を替えない行き先は null) */
  part: string | null
}

/** 段と段階の組 (推論の段階は段を持たないので `part` が null) */
interface Slot {
  part: string | null
  stage: StageKey
  item: StageProgress | null
}

/** 段に分けた問題の, 段の順と段階の順の組の並び. 最後に推論の段階を置く */
function slotsOf(view: Overview): Slot[] {
  const slots: Slot[] = view.partProgress.flatMap(({ part, progress }) =>
    PART_STAGES.map((stage) => ({ part, stage, item: progress[stage] })),
  )
  slots.push({ part: null, stage: 'infer', item: view.progress?.infer ?? null })
  return slots
}

/** 組の戻る段階の進み (同じ段. 推論の段階は, 問題の設定なら 1 段目, 他は最後の段) */
function backSlot(view: Overview, slot: Slot, back: StageKey): Slot | null {
  if (back === 'infer') return { part: null, stage: back, item: view.progress?.infer ?? null }
  const parts = view.partProgress
  const owner =
    slot.part !== null
      ? parts.find((item) => item.part === slot.part)
      : back === 'problem'
        ? parts[0]
        : parts[parts.length - 1]
  if (owner === undefined) return null
  return { part: owner.part, stage: back, item: owner.progress[back] }
}

/**
 * 残っているのが方策の登録だけなら, 段階の並びは済んだことにする
 *
 * 方策の登録は, 学習した方策を実際に使うときにだけ要る. 学習を終えたら, 登録しなくても結論を確定して次の
 * 問いへ進めるので, 先にそちらを勧める
 */
function withoutPolicy(step: NextStep): NextStep {
  if (step.stage !== 'infer' || !step.path?.startsWith('/policies')) return step
  return {
    stage: null,
    label: '',
    detail: '方策の学習が済みました。実際に使うときは、推論の段階で登録してください。',
    path: null,
    marked: false,
    opens: true,
  }
}

/**
 * 問題のページの次にすること
 *
 * 段が 1 つの問題は, 段階の並びの次にすること (`nextStepOf`) と同じ. 段に分けた問題は, 段の順に
 * 見て段の中は段階の順に見る. 最初の `none`, `stale`, `partial`, `blocked` の組を採り (`blocked` で戻る
 * 段階があれば同じ段の戻る段階. 文とボタンは `backStepOf`), それより前に `running` の組が
 * あれば, その段階が動いていると出す.
 * どの段にも無ければ推論の段階を見る. 全て済みか不要なら, 後ろから `next` を探す (無ければ
 * {@link settledDetailOf} の文). 選んだ組より前に読めない組があるときは null (読めない組が
 * 本当は次にすることかもしれないため). 段階の `next`
 * が段の名前 (`part`) を添えたときは, その段を開く (前の節に残る他の段の問いを指すことがあるため)
 *
 * @param view - 問題のページの値
 * @param openPart - 今開いている段 (推論の段階は段を持たないので, この段のまま開く)
 * @returns 次にすること (決められなければ null)
 */
export function overviewStepOf(view: Overview, openPart: string | null): OverviewStep | null {
  if (view.progress === null) return null
  if (view.parts.length < 2) {
    const step = nextStepOf(view.progress)
    return step && { ...withoutPolicy(step), part: null }
  }
  const at = (part: string | null, step: NextStep): OverviewStep => ({
    ...step,
    part: part ?? openPart,
  })
  let unknown = false
  const slots = slotsOf(view)
  for (const slot of slots) {
    const { item, stage, part } = slot
    if (item === null) {
      unknown = true
      continue
    }
    if (item.state === 'done' || item.state === 'skip') continue
    if (unknown) return null
    const label = labelOf(stage)
    if (item.state === 'running')
      return at(part, {
        stage,
        label: `${label}を開く`,
        detail: `${label}が動いています。${item.summary}`,
        path: null,
        marked: false,
        opens: true,
        running: true,
      })
    if (item.state !== 'blocked' || item.back === null)
      return at(
        item.next?.part ?? part,
        item.next ? fromNext(stage, item.next, true, stage, item) : fallback(stage, stage, item),
      )
    const back = backSlot(view, slot, item.back)
    if (back === null || back.item === null) return null
    const step = backStepOf(back.stage, back.item, stage, item)
    // 戻る段階の `next` を使ったときだけ, その `next` が添えた段を開く
    return at((step.opens ? null : back.item.next?.part) ?? back.part, step)
  }
  if (unknown) return null
  for (const { part, stage, item } of [...slots].reverse()) {
    if (item?.next)
      return at(item.next.part ?? part, fromNext(stage, item.next, false, stage, item))
  }
  return {
    stage: null,
    label: '',
    detail: settledDetailOf(
      slots.find((slot) => slot.stage === 'problem')?.item,
      slots.filter((slot) => slot.stage !== 'problem').map((slot) => slot.item),
    ),
    path: null,
    marked: false,
    opens: true,
    part: null,
  }
}

/** 推論まで済んだ問題 (方策の問題では, 学習を終えた問題) で, 答えを確定してからその次の問いへ進むまでにすること */
export interface AnswerStep {
  /**
   * 行き先. `answer` は答えと次の問いを決める画面, `problem` は次の問いの問題のページ, `theme` は
   * テーマの画面
   */
  to: 'answer' | 'problem' | 'theme'
  /** 答えをもう確定しているか (確定していれば, 結論を見ることより先に出す) */
  answered: boolean
  /** 何をするか */
  title: string
  /** なぜするか */
  detail: string
  /** ボタンの文 */
  label: string
  /**
   * 前の問いで選んだモデルで答えるので, 段階が残っていてもできるか. 段階の画面では, そこですることも出す (モデルを
   * 作り直している途中のことがあるため)
   */
  borrows?: true
}

/** 問題のページの次にすることに, 段階を進めることより先に出すものか */
export const isLeading = ({ answered, borrows }: AnswerStep): boolean =>
  answered || borrows === true

/** 答えと次の問いについてすることと, その行き先 */
export interface AnswerTarget {
  step: AnswerStep
  /** 新しいタブでも開けるようにする行き先の URL */
  href: string
  open: () => void
}

/**
 * 前の問いで選んだモデルを作り直さずに使う問いで, この問題に推論の結果がまだ無いか
 *
 * 結果を読んでいなければ, 推論の段階の状態で決める. 結果が出ると, 作り直したモデルで答える
 */
export function isBorrowing({ theme, results, progress }: Overview): boolean {
  if (theme?.borrows !== true) return false
  return results === null
    ? !['done', 'stale'].includes(progress?.infer?.state ?? '')
    : results.items.length === 0
}

/**
 * 答えを確定できる所まで進んだ問題の, 答えと次の問いについてすること
 *
 * 推論まで済むと, 次にすることは推論の結果の画面 (「結論を見る」など) を指すか, 指す所が無くなる.
 * そこから先の, 答えを確定して次の問いへ進むまでを決める. 途中の段階が残っている問題と, 古い段階の
 * ある問題では null (先にそちらを進める). ただし, 前の問いで選んだモデルを作り直さずに使う問いでは, この問題に推
 * 論の結果が出るまで, 段階を進めなくても答えられる
 *
 * @param view - 問題のページの値
 * @param step - 次にすること (`overviewStepOf`)
 * @returns すること (まだ答えを確定する所まで進んでいなければ null)
 */
export function answerStepOf(view: Overview, step: OverviewStep | null): AnswerStep | null {
  if (step === null) return null
  const theme = view.theme
  if (theme !== null && isBorrowing(view)) return { ...borrowedStepOf(theme), borrows: true }
  const concluded =
    step.stage === null || (step.stage === 'infer' && step.path?.startsWith('/results/') === true)
  if (step.marked || !concluded) return null
  if (theme === null || !theme.answered)
    return {
      to: 'answer',
      answered: false,
      title: '結論を確定して、次の問いへ進む',
      detail: '',
      label: '結論を確定して、次の問いへ進む',
    }
  return answeredStepOf(theme)
}

/** 前の問いで選んだモデルを作り直さずに使う問いで, 答えについてすること */
function borrowedStepOf(theme: ThemeLink): AnswerStep {
  if (theme.answered) return answeredStepOf(theme)
  return {
    to: 'answer',
    answered: false,
    title: '前の問いで選んだモデルを使ってよいか、作り直さずに答えられます。',
    detail:
      'モデルを作り直すときは、下の段階を順に進めてください。推論の結果が出ると、作り直したモデルの結果に替わります。',
    label: '前の問いで選んだモデルで答える',
  }
}

/** 答えを確定した問いで, 答えと次の問いについてすること */
function answeredStepOf(theme: ThemeLink): AnswerStep {
  // 今の結果では答えを確定し直せないときは, 見直しを勧めずに, 前の答えのまま次の問いへ進める
  const held = !theme.decidable
  if (theme.renewed && (!held || theme.next === null))
    return {
      to: 'answer',
      answered: true,
      title: theme.policy
        ? '新しく学習した方策があります。'
        : theme.borrows
          ? '答えの元にするモデルが替わりました。'
          : '新しい推論の結果があります。',
      detail: held
        ? `この${theme.policy ? '方策' : '結果'}からは、まだ答えを決められません。前の答えのまま、次の問いへ進めます。`
        : '答えを見直してください。',
      label: held ? '次の問いへ進む' : '答えを見直す',
    }
  if (theme.review && !held)
    return {
      to: 'answer',
      answered: true,
      title: 'この問いの答えを見直す',
      detail: '答えを確定した後に、答えの元にしたものが変わりました。',
      label: '答えを見直す',
    }
  const done = 'この問いの答えは確定しています。'
  if (theme.next === null)
    return {
      to: 'answer',
      answered: true,
      title: '次の問いへ進む',
      detail: `${done}次に確かめたいことがあれば、続けて進められます。`,
      label: '次の問いへ進む',
    }
  const title = `次の問い「${theme.next.text}」へ進む`
  return theme.next.problem === null
    ? {
        to: 'theme',
        answered: true,
        title,
        // 次の問いにもう答えたかは分からないので, どちらでも合う文にする
        detail: `${done}次の問いには問題が付いていないので、続きはテーマの画面で進めます。`,
        label: 'テーマの画面で続ける',
      }
    : { to: 'problem', answered: true, title, detail: done, label: '次の問いを開く' }
}

/**
 * 段の欄の選択肢と段のカードの題 (「<段の順> 段目「<段の名前>」」. 名前が既定の「<段の順> 段目」なら
 * 名前を付けない. 「1. 1 段目」だと番号が 2 つ並び, 小数のようにも読めるため)
 *
 * @param index - 段の順 (0 から)
 * @param name - 段の名前
 */
export function partTitleOf(index: number, name: string): string {
  const order = `${index + 1} 段目`
  return name === order ? order : `${order}「${name}」`
}

/**
 * 文やラベルの中の段の呼び名 (段のカードの題と同じ「<段の順> 段目「<段の名前>」」. 同じ段が
 * カードの題と文で別の名前に見えないようにする. 段の並びに無い段は順が分からないので「「<段の名前>」の段」)
 *
 * @param parts - 問題の段の並び
 * @param part - 段の名前
 */
export function partNameOf(parts: readonly string[], part: string): string {
  const index = parts.indexOf(part)
  return index < 0 ? `「${part}」の段` : partTitleOf(index, part)
}

/**
 * 段の並びを文の中で並べる (「1 段目と 2 段目「傘」」. 3 つ以上は最後の 2 つだけを「と」で
 * つなぎ, 前は「、」で区切る: 「1 段目、2 段目「傘」と 3 段目「天気」」)
 *
 * @param parts - 問題の段の並び
 */
export function partListOf(parts: readonly string[]): string {
  const titles = parts.map((part, index) => partTitleOf(index, part))
  const last = titles.pop()
  if (last === undefined) return ''
  return titles.length === 0 ? last : `${titles.join('、')}と ${last}`
}

/**
 * 次にすることの上に小さく出す段の名前 (段に分けた問題の段の段階だけ. 推論の段階は段を持たない
 * ので null)
 */
export const stepPartOf = (step: OverviewStep | null): string | null =>
  step?.part != null && step.stage !== null && step.stage !== 'infer' ? step.part : null

/**
 * 段の段階を開くリンクの読み上げの名前 (「<段の呼び名>で、<段階>の段階を開いて、<操作>」. 段階を
 * 開くだけの文は「<段の呼び名>で、<段階>を開く」. 「の」が続かないよう「で、」で区切る)
 *
 * @param partName - 段の呼び名 (partNameOf. 例「2 段目「傘」」)
 */
export function partButtonName(
  partName: string,
  stage: StageKey,
  step: { label: string; opens: boolean },
): string {
  const action = step.opens ? step.label : `${labelOf(stage)}の段階を開いて、${step.label}`
  return `${partName}で、${action}`
}

/**
 * 次にすることのボタンの読み上げの名前. 段の名前を出さない次にすることは undefined
 * (見える文字をそのまま読む)
 */
export function stepButtonName(
  step: OverviewStep | null,
  parts: readonly string[],
): string | undefined {
  const part = stepPartOf(step)
  if (step === null || step.stage === null || part === null) return undefined
  return partButtonName(partNameOf(parts, part), step.stage, step)
}

/** 段の中の段階が全て済みか不要か (読めない段階があれば偽) */
export const isPartDone = (progress: PartProgress) =>
  PART_STAGES.every((stage) => {
    const state = progress[stage]?.state
    return state === 'done' || state === 'skip'
  })

/**
 * 段に分けた問題の推論が, 前の段階が済んでいないための前提の不足か (段階の並びと同じく
 * 未着手と出す). 推論の戻る段階が済んでいないときと, まだ済んでいない段があるときに真.
 * 全ての段が済んだのに前提が不足なら, ユーザーが直す不足として偽
 */
export function isInferWaiting(view: Overview): boolean {
  const progress = view.progress
  if (progress?.infer?.state !== 'blocked') return false
  // 段の並び (`parts`) を基準に見る. 段ごとの進みが足りない応答では, 足りない段を済んでいない段とみなす
  const allDone = view.parts.every((part) => {
    const item = view.partProgress.find((row) => row.part === part)
    return item !== undefined && isPartDone(item.progress)
  })
  return isWaiting(progress, 'infer') || !allDone
}

/**
 * 古い段階より後ろの済みの段階として薄く出すか. 段階の並びと
 * 問題のページの進み具合は, この関数だけで決める
 *
 * 5 つの段階の進捗で, 前に古い段階がある済みの段階なら真 (`isAfterStale`). 段に分けた問題の
 * 推論の段階は, どの段に古い段階があっても真 (推論はどの段の学習からも作るため)
 *
 * @param progress - 5 つの段階の進捗 (段階の並びは開いている段, 問題のページは段のカードの段.
 *   段ごとの 4 つの段階は推論の段階を null にして渡す)
 * @param key - 見る段階
 * @param view - 問題のページの値 (まだ読めていなければ null. 段に分けた問題の推論の段階だけが読む)
 * @returns 薄く出すなら真
 */
export function isDimmedDone(progress: ProgressMap, key: StageKey, view: Overview | null): boolean {
  if (isAfterStale(progress, key)) return true
  if (key !== 'infer' || progress.infer?.state !== 'done') return false
  if (view === null || view.parts.length <= 1) return false
  return view.partProgress.some((row) =>
    PART_STAGES.some((stage) => row.progress[stage]?.state === 'stale'),
  )
}

/** 前の段階が済んでいないための前提の不足を, 未着手として出すときの短い文 */
export function waitingSummary(stage: StageKey, item: StageProgress, parted: boolean): string {
  if (stage === 'infer' && parted) return '全ての段の学習が済むと、段をつないで推論できます。'
  const back = item.back === null ? '前の段階' : `${labelOf(item.back)}の段階`
  return `${back}が済むと始められます。`
}

/**
 * 段の 4 つの段階が全て未着手か (前の段階が済んでいないための前提の不足は, 段階の並びと同じく
 * 未着手とみなす. 読めない段階があれば偽)
 */
export function isPartUnstarted(progress: PartProgress): boolean {
  const map = { ...progress, infer: null }
  return PART_STAGES.every((stage) => progress[stage]?.state === 'none' || isWaiting(map, stage))
}

/**
 * 段のカードの頭の文 (その段の今の様子を 1 文で書く)
 *
 * 次にすることと同じ規則を段の中だけで使う. 4 つとも `none` (前の段階が済んでいないための
 * 前提の不足を含む) なら「まだ始めていません。」, 段階の順で
 * 一番先にある `none`, `stale`, `partial`, `blocked` の段階の短い文, その前に `running` があれば
 * 「<段階の名前>が動いています。」, 全て `done` か `skip` なら「学習まで済みました。」.
 * 選んだ段階より前に読めない段階があれば null
 *
 * @param progress - 段の進み
 * @returns 頭の文 (決められなければ null)
 */
export function partHeadline(progress: PartProgress): string | null {
  if (isPartUnstarted(progress)) return 'まだ始めていません。'
  let unknown = false
  for (const stage of PART_STAGES) {
    const item = progress[stage]
    if (item === null) {
      unknown = true
      continue
    }
    if (item.state === 'done' || item.state === 'skip') continue
    if (unknown) return null
    if (item.state === 'running') return `${labelOf(stage)}が動いています。`
    return reasonOf(stage, item)
  }
  return unknown ? null : '学習まで済みました。'
}

/**
 * 時刻を `YYYY-MM-DD HH:MM` (この PC の時刻) にする
 *
 * @param value - 段階が返した時刻の文字
 * @returns 書いた時刻 (無ければ「-」. 読めなければ元の文字)
 */
export function formatTime(value: string | null): string {
  if (value === null) return '-'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/**
 * 推論の結果が失敗か (結論の良し悪しが「この結果: 失敗」か, 学習の評価が赤). 最新の結果の欄の
 * 赤の枠と, 「決めたこと」を灰の文字にするかに使う
 */
export const isFailedResult = (item: InferResult): boolean =>
  item.conclusion.level === 'bad' || item.verdict.level === 'bad'

/**
 * 段階の並びの推論の丸に重ねる, 最新の推論の結果の印 (失敗, 注意, 判定できない. 良いときと結果が無い
 * ときは null)
 */
export type ResultMark = 'failed' | 'caution' | 'unknown'

/**
 * 最新の推論の結果 (`results` の先頭) の印. 失敗は問題のページの最新の結果の欄が赤の枠になる結果
 * (`isFailedResult`), 注意は結論の良し悪しが「この結果: 注意」の結果, 判定できないは
 * 「この結果: 判定できない」の結果
 *
 * @param view - 問題の値 (まだ読めていなければ null)
 * @returns 印 (良いとき, 結果が無いとき, 結果を読めないときは null)
 */
export function resultMarkOf(view: Overview | null): ResultMark | null {
  const item = view?.results?.items[0]
  if (item === undefined) return null
  if (isFailedResult(item)) return 'failed'
  if (item.conclusion.level === 'unclear') return 'caution'
  return item.conclusion.level === 'unknown' ? 'unknown' : null
}

/** 印の読み上げとホバーの文 */
export const RESULT_MARK_LABELS: Record<ResultMark, string> = {
  failed: '最新の結果: 失敗',
  caution: '最新の結果: 注意',
  unknown: '最新の結果: 判定できない',
}

/**
 * 最新の結果の欄に出す実験を選ぶ. 段ごとの先頭 (段ごとに最も新しいもの) のうち, 起動の時刻が
 * 最も新しいものを採る. 時刻が読めない実験は, 読める実験より古いものとして扱う
 *
 * @param groups - 段ごとの実験 (読めなければ null)
 * @returns 実験とその段の名前 (実験が無ければ null)
 */
export function latestExperimentOf(
  groups: ExperimentGroup[] | null,
): { item: Experiment; part: string | null } | null {
  let best: { item: Experiment; part: string | null; time: number } | null = null
  for (const group of groups ?? []) {
    const item = group.items[0]
    if (item === undefined) continue
    const parsed = item.startedAt === null ? Number.NaN : Date.parse(item.startedAt)
    const time = Number.isNaN(parsed) ? Number.NEGATIVE_INFINITY : parsed
    if (best === null || time > best.time) best = { item, part: group.part, time }
  }
  return best === null ? null : { item: best.item, part: best.part }
}

/** 問題のページの値を読んだ結果 */
export type OverviewLoad =
  | { status: 'loading' }
  | { status: 'ready'; view: Overview }
  /** 一覧に無い問題 (404) */
  | { status: 'missing' }
  /** 読めなかった (ネットワークのエラーと 404 以外の応答). `message` は出す文 */
  | { status: 'error'; message: string }

/** 読めなかった所に出す文 (「<何>が読めませんでした。再読み込みしてください。」) */
export const unreadable = (what: string) => `${what}が読めませんでした。再読み込みしてください。`

/**
 * 問題の値を読むのを諦めるまでの時間 (ミリ秒). 応答が無いまま待つと, 段に分けた問題を段の無い URL で
 * 開いたときに, 段を決められず読み込み中のまま止まるため
 */
export const OVERVIEW_TIMEOUT_MS = 15_000

/**
 * `GET /api/studio/problems/{識別子}` を 1 回読む (時間の制限は付けない)
 *
 * @param project - 問題の識別子
 * @param signal - 読むのをやめる合図
 * @returns 読んだ結果 (一覧に無い問題は `missing`, 読めなければ `error`)
 */
async function requestOverview(project: string, signal: AbortSignal): Promise<OverviewLoad> {
  try {
    const response = await fetch(`/api/studio/problems/${encodeURIComponent(project)}`, { signal })
    if (response.status === 404) return { status: 'missing' }
    if (!response.ok) return { status: 'error', message: failureText(response, unreadable('問題')) }
    const [body, names] = await Promise.all([response.json(), loadScreenNames()])
    const view = toOverview(body, names)
    return view === null
      ? { status: 'error', message: unreadable('問題') }
      : { status: 'ready', view }
  } catch {
    return { status: 'error', message: unreadable('問題') }
  }
}

/**
 * `GET /api/studio/problems/{識別子}` を 1 回読む. `OVERVIEW_TIMEOUT_MS` を過ぎても読み終わらなければ,
 * 読むのをやめて `error` にする
 *
 * @param project - 問題の識別子
 * @param signal - 読むのをやめる合図
 * @returns 読んだ結果 (一覧に無い問題は `missing`, 読めないか時間を過ぎたら `error`)
 */
async function fetchOverview(project: string, signal: AbortSignal): Promise<OverviewLoad> {
  const controller = new AbortController()
  const stop = () => controller.abort()
  signal.addEventListener('abort', stop)
  let timer: ReturnType<typeof setTimeout> | undefined
  const timeout = new Promise<OverviewLoad>((resolve) => {
    timer = setTimeout(() => {
      controller.abort()
      resolve({ status: 'error', message: unreadable('問題') })
    }, OVERVIEW_TIMEOUT_MS)
  })
  try {
    return await Promise.race([requestOverview(project, controller.signal), timeout])
  } finally {
    clearTimeout(timer)
    signal.removeEventListener('abort', stop)
  }
}

/**
 * 問題のページの値を読む. 問題が替わったときと, 返す `reload` を呼んだときに読み直す
 * (キャッシュしない. 段階の画面で進めた後に戻ると, すぐ新しい状態を見せるため)
 *
 * @param project - 問題の識別子
 * @returns 読んだ結果と, 読み直す関数
 */
export function useOverview(project: string): [OverviewLoad, () => void] {
  const [load, setLoad] = useState<{ project: string; version: number; value: OverviewLoad }>({
    project,
    version: 0,
    value: { status: 'loading' },
  })
  const [version, setVersion] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    void fetchOverview(project, controller.signal).then((value) => {
      if (!controller.signal.aborted) setLoad({ project, version, value })
    })
    return () => controller.abort()
  }, [project, version])

  const reload = useCallback(() => setVersion((count) => count + 1), [])
  // 別の問題の値と, 読み直しの前の値は出さない
  const value =
    load.project === project && load.version === version
      ? load.value
      : { status: 'loading' as const }
  return [value, reload]
}

/**
 * 段階の並びに出す, 開いている段の 5 つの段階の進み
 *
 * 問題の値 (`GET /api/studio/problems/{識別子}`) が持つ進みから組む. 段階の進みの API を別に読まない
 * (段階を移ったときと部品が進捗を通知したときに, 同じ進みを 2 回読まないため). 段に分けた問題は,
 * 選んだ段の 4 つの段階の進みに, 段を選ばない推論の段階の進みを足す. 段が 1 つの問題は, 段を選ばない
 * 進みをそのまま使う. まだ読めていない問題と, 読めない問題は全て null (目印を出さない)
 *
 * @param view - 問題の値 (まだ読めていなければ null)
 * @param part - 段に分けた問題で選んだ段 (段が 1 つなら null)
 * @returns 段階ごとの進み
 */
export function stageProgressOf(view: Overview | null, part: string | null): ProgressMap {
  if (view === null || view.progress === null) return EMPTY
  if (part === null || view.parts.length === 0) return view.progress
  const row = view.partProgress.find((item) => item.part === part)
  if (row === undefined) return EMPTY
  return { ...EMPTY, ...row.progress, infer: view.progress.infer }
}

/**
 * 次にすることのバーが使う問題の値を読む
 *
 * 問題のページと同じ `GET /api/studio/problems/{識別子}` を, 問題を選んだとき, `visit` が
 * 替わったとき (段階を移ったとき), 返す `reload` を呼んだとき (部品の `onProgressChange`) に
 * 読み直す. 読み直す間は前に読めた値を出し続ける (部品が進捗を通知するたびにバーを消さないため).
 * 読み直しに失敗したときも, 同じ問題の前に読めた値を残す. 別の問題の値は出さない. 一覧に無い
 * 問題 (404) と, まだ一度も読めていない問題は null (バーを出さない)
 *
 * @param project - 問題の識別子 (null は読まない)
 * @param visit - 段階を移るたびに替わる値
 * @returns 問題の値 (まだ読めていなければ null), 読み直す関数, 一度でも読み終えたか (読めなかったときも真)
 */
export function useOverviewView(
  project: string | null,
  visit: string,
): [Overview | null, () => void, boolean] {
  const [loaded, setLoaded] = useState<{ project: string; view: Overview | null } | null>(null)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    if (project === null) return
    const controller = new AbortController()
    void fetchOverview(project, controller.signal).then((value) => {
      if (controller.signal.aborted) return
      setLoaded((prev) => {
        if (value.status === 'ready') return { project, view: value.view }
        // 一覧に無い問題は消す. 読めなかったときは, 同じ問題の前に読めた値を残す
        // (1 回の読み直しの失敗で, バーと段階の並びの目印を消さないため)
        if (value.status === 'error' && prev?.project === project) return prev
        return { project, view: null }
      })
    })
    return () => controller.abort()
  }, [project, visit, version])

  const reload = useCallback(() => setVersion((count) => count + 1), [])
  const settled = project !== null && loaded?.project === project
  const view = settled ? loaded.view : null
  return [view, reload, settled]
}
