import { Fragment, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'

import {
  EMPTY_DRAFT,
  REPICKED,
  answerBody,
  askedOf,
  classesOf,
  draftAfter,
  draftPicked,
  editDraft,
  evaluationOf,
  evidenceOf,
  followingOf,
  formErrors,
  formOf,
  groundOf,
  hasUnsentTables,
  isAdding,
  isHeld,
  isPending,
  isReasked,
  isSaved,
  isStuck,
  isUnsettled,
  kindsOf,
  keptAnswer,
  measureBody,
  missingFrom,
  outdatedOf,
  ownLimits,
  pickOf,
  positiveOf,
  previousOf,
  readDraft,
  replacedAnswer,
  settleNext,
  sharedOf,
  asksMargin,
  sourceChanges,
  backStartOf,
  canBorrow,
  carryText,
  farStartOf,
  nextChoicesOf,
  nextMeasureOf,
  nextWayOf,
  startOf,
  unsentOf,
  verdictOf,
  withLineNotes,
  withMeasured,
  withPicked,
  withSeen,
  withTableLimits,
  withoutAnswer,
  withoutNext,
  withoutScale,
  wordsFor,
  writeDraft,
  type AnswerBody,
  type AnswerDraft,
  type AnswerForm,
  type AnswerSource,
  type Answered,
  type FormErrors,
  type Lent,
  type Outdated,
} from './lib/answer'
import { AddItemsCard } from './AddItemsCard'
import { CarryCard } from './CarryCard'
import { addItemsTitle, isOpen, useAdding, type Growth } from './lib/adding'
import { plainClick } from './lib/click'
import { comparedOf, type ComparedTexts, type OutdatedTexts } from './lib/compared'
import { BackToLayers, LayersCard } from './LayersCard'
import { LimitsField } from './LimitsField'
import { LineupCard } from './Lineup'
import { stagePathUrl } from './lib/location'
import { remeasuredText, useMeasured } from './lib/measuring'
import { loadScreenNames, nameOf, useScreenNames } from './lib/names'
import { isMeasured, premiseTables } from './lib/numbers'
import { makingText } from './lib/openAnswer'
import { formatTime } from './lib/overview'
import { labelOf } from './lib/progress'
import {
  ANSWER_VERDICTS,
  carriedParts,
  takingText,
  callStudio,
  classNameOf,
  dayOf,
  isMeasuredAnswer,
  metricText,
  numberOf,
  orderOf,
  reviewTexts,
  sideOf,
  switchedText,
  takesRows,
  unitOf,
  wordsOf,
  type AnswerVerdict,
  type Better,
  type Conclusion,
  type Metric,
  type Positive,
  type Reply,
} from './lib/themes'
import { nounOf, type Unit } from './lib/units'
import { MeasuredCard } from './Measurement'
import { NumbersFields, PremiseTablesView } from './Numbers'
import { SidesCard, WayField } from './SidesCard'
import {
  Alert,
  Card,
  Choice,
  CompareField,
  Field,
  FieldError,
  KindField,
  LINK,
  Loading,
  NextMeasureField,
  NextWayField,
  PRIMARY,
  ReviewBox,
  SECONDARY,
  Select,
  TextArea,
  TextInput,
  UnmakableNote,
} from './ThemeParts'
import { TrialsCard } from './TrialsCard'
import { HOME_PATH, overviewUrl, themeUrl, type StageKey } from './stages'

/** 答えと次の問いを決める画面から開く先 */
export interface AnswerActions {
  /** 今の問題の段階の中を開く */
  onOpenStage: (stage: StageKey, path: string | null) => void
  /** 今の問題か, 渡した問題の問題のページを開く */
  onOpenProblem: (project?: string) => void
  /** テーマの画面を開く */
  onOpenTheme: (theme: string) => void
  /** 渡した問題の答えと次の問いを決める画面を開く */
  onOpenAnswer: (project: string) => void
  /** 答えを確定し, 次の問いの問題ができた */
  onNext: (project: string) => void
  /** 問題を外してホームへ移る (一覧に無い問題のとき) */
  onLeave: () => void
}

/** 欄の値を替える関数 */
type Change = <Key extends keyof AnswerForm>(key: Key, value: AnswerForm[Key]) => void

/** 画面の元の値を読む (名前の表も一緒に読み, 欄に名前でない値が一瞬出ないようにする) */
async function readSource(
  project: string,
  chosen: string | undefined,
  signal?: AbortSignal,
): Promise<Reply<AnswerSource>> {
  const query = chosen === undefined ? '' : `?chosen=${encodeURIComponent(chosen)}`
  const [reply] = await Promise.all([
    callStudio<AnswerSource>(
      'GET',
      `/problems/${encodeURIComponent(project)}/answer${query}`,
      undefined,
      signal,
    ),
    loadScreenNames(),
  ])
  return reply.ok ? { ...reply, body: withPicked(reply.body, chosen) } : reply
}

/** 根拠の 1 つ (名前と日時と見た数を出し, 中身を開くリンクを付ける. 測った結果は開く画面が無いので文だけ) */
function EvidenceRow({
  item,
  project,
  onOpenStage,
}: {
  item: ReturnType<typeof evidenceOf>[number]
  project: string
  onOpenStage: AnswerActions['onOpenStage']
}) {
  const names = useScreenNames()
  const stage = item.kind === 'result' ? 'infer' : 'train'
  const path = item.path ?? (item.kind === 'result' ? `/results/${item.id}` : `/jobs/${item.id}`)
  const kind = nameOf(names?.evidence_kinds, item.kind)
  // 名前と日時があれば別に出し, 無ければ (前の答えの根拠) 残した文をそのまま出す
  const opens = item.kind !== 'measurement'
  const head = item.name ? `${item.name}、` : null
  const at = item.created_at ? formatTime(item.created_at) : ''
  const text = item.text ?? ''
  const rest = head !== null && text.startsWith(head) ? text.slice(text.indexOf(': ') + 2) : null
  return (
    <li className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 border-t border-line py-2.5 text-[15px] first:border-t-0">
      <span className="w-24 shrink-0 text-[13px] text-ink-3">{kind}</span>
      <span className="min-w-0 flex-[1_1_260px] break-words">
        {item.name && opens ? (
          <>
            <span className="font-medium text-ink">{item.name}</span>
            {at && <span className="ml-2 text-[13px] text-ink-3">{at}</span>}
            {rest && <span className="line-clamp-2 text-ink-2">{rest}</span>}
          </>
        ) : (
          <span className="text-ink">{text || item.id}</span>
        )}
      </span>
      {opens && (
        <a
          href={stagePathUrl(stage, path, item.problem)}
          onClick={(event) => {
            // 別の問題の根拠は, ブラウザの移動に任せる (この画面が開いているのは今の問題のため)
            if (item.problem === project) plainClick(event, () => onOpenStage(stage, path))
          }}
          className={`shrink-0 ${LINK}`}
        >
          {`${kind}を開く`}
        </a>
      )}
    </li>
  )
}

/** 測る項目の選択肢のうち, 自分で項目を書くもの (空の名前の項目は無いので, 書いた項目とは重ならない) */
const WRITTEN = ''

/** 測る項目の欄 (測れる項目が決まっていれば選び, ほかの項目は書く) */
function MetricField({
  choices,
  name,
  invalid,
  onChange,
}: {
  choices: AnswerSource['metrics']
  name: string
  invalid: boolean
  /** 項目を替える (選んだ項目では, 良い向きも決まる) */
  onChange: (name: string, better?: Better) => void
}) {
  const known = choices.some((item) => item.name === name)
  return (
    <>
      {choices.length > 0 && (
        <Select
          aria-label="測る項目"
          value={known ? name : WRITTEN}
          options={[
            ...choices.map((item) => [item.name, item.label] as const),
            [WRITTEN, 'ほかの項目を書く'],
          ]}
          onChange={(value) => onChange(value, choices.find((item) => item.name === value)?.better)}
        />
      )}
      {!known && (
        <TextInput
          aria-label={choices.length > 0 ? '測る項目の名前' : '測る項目'}
          aria-invalid={invalid ? true : undefined}
          value={name}
          onChange={(event) => onChange(event.target.value)}
          className="field-sizing-content max-w-full min-w-24"
        />
      )}
    </>
  )
}

/** 「使ってよいか」の答えと, 使ってよいと言うための線 */
function VerdictFields({
  source,
  form,
  errors,
  change,
  onMetric,
}: {
  source: AnswerSource
  form: AnswerForm
  errors: FormErrors
  change: Change
  /** 測る項目を替える */
  onMetric: (name: string, better?: Better) => void
}) {
  const names = useScreenNames()
  const id = useId()
  const { result, verdicts, needs_line: needsLine } = source
  const verdict = verdictOf(source, form)
  const hasLine = typeof numberOf(form.line) === 'number'
  const metric = evaluationOf(source).metric
  const nameVerdict = (value: AnswerVerdict) => nameOf(names?.answer_verdicts, value)
  const limited = verdicts.length < ANSWER_VERDICTS.length
  // 選べる項目から選んだか. 選んだ項目は, 良い向きも決まっている
  const chosen = source.metrics.find((item) => item.name === form.metric)
  const positive = positiveOf(source, form)
  // 次の問いも, この問いと同じ測り方か
  const same = nextMeasureOf(form) === null
  const metricNote =
    chosen === undefined
      ? `書いた項目は自動では測れないので、線に届いたかを確かめられません。${same ? `次の問いで、前のモデルと同じ${sharedOf(source)}で比べることもできません。` : ''}`
      : chosen.note
  // 選べない答えの, 理由の文 (選べる答えを決めたものに合わないか, 線が無い)
  const reasonOf = (value: AnswerVerdict): string | undefined => {
    if (!verdicts.includes(value)) return `${id}-limited`
    return value === 'good' && needsLine && !hasLine ? `${id}-line` : undefined
  }
  const lineHint = hasLine
    ? same
      ? '次の問いにも、この線を引き継ぎます。'
      : null
    : needsLine && verdicts.includes('good')
      ? `「${nameVerdict('good')}」は、線を決めると選べます。`
      : !needsLine && limited && verdicts.includes('unclear')
        ? `線を決めると、「${nameVerdict('good')}」と言えるかを確かめます。`
        : null
  return (
    <>
      {/* 言い切れない間は, 選べる答えが無い */}
      {verdicts.length > 0 && (
        <fieldset aria-describedby={errors.verdict ? `${id}-error` : undefined}>
          <legend className="mb-1.5 text-[15px] font-bold text-ink">使ってよいか</legend>
          <div className="flex flex-wrap gap-2">
            {ANSWER_VERDICTS.map((value) => (
              <Choice
                key={value}
                name={`${id}-verdict`}
                label={nameVerdict(value)}
                verdict={value}
                checked={verdict === value}
                disabled={reasonOf(value) !== undefined}
                describedBy={reasonOf(value)}
                onChoose={() => change('verdict', value)}
              />
            ))}
          </div>
          {limited && result !== null && (
            <p id={`${id}-limited`} className="mt-1.5 text-[13px] text-ink-2">
              {`${source.ground}なので、${verdicts.map((value) => `「${nameVerdict(value)}」`).join('')}だけを選べます。`}
            </p>
          )}
          {verdict === 'good' && needsLine && result?.level === 'good' && (
            <p role="status" className="mt-1.5 text-[13px] text-ink-2">
              線に届いているかは、まだ自動では確かめていません。推論の結果の数と見比べて決めてください。
            </p>
          )}
          {errors.verdict && (
            <div className="mt-1.5">
              <FieldError id={`${id}-error`}>{errors.verdict}</FieldError>
            </div>
          )}
        </fieldset>
      )}
      <fieldset>
        <legend className="mb-1.5 text-[15px] font-bold text-ink">使ってよいと言える線</legend>
        {/* 1 つの文として読めるように, 欄を文の中に並べる */}
        <div className="flex flex-wrap items-center gap-x-2 gap-y-2 text-[15px]">
          {positive !== undefined && (
            <span className="font-medium break-words">{`「${classNameOf(positive)}」の`}</span>
          )}
          {isUnsettled(source) && !source.policy ? (
            <MetricField
              choices={source.metrics}
              name={form.metric}
              invalid={errors.metric !== undefined}
              onChange={onMetric}
            />
          ) : (
            <span className="font-medium break-words">{metricText(metric, names)}</span>
          )}
          <span>が</span>
          <TextInput
            aria-label="線"
            aria-describedby={lineHint === null ? undefined : `${id}-line`}
            aria-invalid={errors.line ? true : undefined}
            inputMode="decimal"
            value={form.line}
            onChange={(event) => change('line', event.target.value)}
            className="w-28"
          />
          {isUnsettled(source) && !source.policy && chosen === undefined ? (
            <Select
              aria-label="線の向き"
              value={form.better}
              options={[
                ['higher', sideOf('higher')],
                ['lower', sideOf('lower')],
              ]}
              onChange={(value) => change('better', value === 'higher' ? 'higher' : 'lower')}
            />
          ) : (
            <span>{sideOf(chosen?.better ?? metric.better)}</span>
          )}
          <span>なら使ってよい</span>
        </div>
        {lineHint !== null && (
          <p id={`${id}-line`} className="mt-1.5 text-[13px] text-ink-2">
            {lineHint}
          </p>
        )}
        {source.metrics.length > 0 && metricNote !== null && (
          <p className="mt-1.5 text-[13px] text-ink-2">{metricNote}</p>
        )}
        {(errors.metric ?? errors.line) && (
          <div className="mt-1.5">
            <FieldError>{errors.metric ?? errors.line}</FieldError>
          </div>
        )}
      </fieldset>
    </>
  )
}

/** 画像を塗り分ける課題で, 正解との重なりを測るクラスの欄 (選べるクラスが 2 つ以上のときだけ出す) */
function ClassField({
  classes,
  chosen,
  carries,
  onChange,
}: {
  classes: Positive[]
  chosen: Positive | undefined
  /** 次の問いも, 同じクラスで測るか */
  carries: boolean
  onChange: (value: string) => void
}) {
  if (classes.length < 2 || chosen === undefined) return null
  return (
    <Field
      label="測るクラス"
      hint={`モデルが塗り分けた所と正解の領域との重なりを、選んだクラスだけで測ります。${carries ? '次の問いでも、同じクラスで比べます。' : ''}`}
    >
      {(props) => (
        <Select
          {...props}
          value={chosen.value}
          options={classes.map((item) => [item.value, classNameOf(item)] as const)}
          onChange={onChange}
        />
      )}
    </Field>
  )
}

/** 差が無いとみなす範囲の, 測る項目ごとの例 */
const MARGIN_EXAMPLES: Record<string, string> = {
  accuracy: '例えば 0.01 は、100 件あたり 1 件の差です。',
  success: '例えば 0.03 は、3 ポイントの差です。',
}

/** 「どれにするか」で, 差が無いとみなす範囲の欄 */
function MarginField({
  metric,
  value,
  error,
  onChange,
}: {
  /** 測る項目 */
  metric: Metric
  value: string
  error: string | undefined
  onChange: (value: string) => void
}) {
  const names = useScreenNames()
  const example = MARGIN_EXAMPLES[metric.name] ?? ''
  const name = metricText(metric, names)
  return (
    <Field
      label="気にしない差の範囲"
      hint={`差の幅がこの範囲に収まれば、どちらを選んでも変わらないと答えます。${name}${/\w$/.test(name) ? ' ' : ''}の差で書いてください。${example}空のままでも確定できます。`}
      error={error}
    >
      {(props) => (
        <TextInput
          {...props}
          inputMode="decimal"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          className="w-28"
        />
      )}
    </Field>
  )
}

/** 前の問いで選んだモデルを作り直さずに測っているときの, どのモデルかと, 作り直すときの進み方 */
function LentCard({
  lent,
  project,
  onOpenProblem,
}: {
  lent: Lent
  project: string
  onOpenProblem: AnswerActions['onOpenProblem']
}) {
  const { bundle, problem, question } = lent
  return (
    <Card title="答えの元にするモデル">
      <p className="text-[15px] break-words text-ink">
        {`前の問い「${question.text}」で選んだモデル${bundle.name === null ? '' : `「${bundle.name}」`}を、作り直さずに使います。`}
        <a
          href={overviewUrl(problem.id)}
          onClick={(event) => plainClick(event, () => onOpenProblem(problem.id))}
          className={LINK}
        >
          {`問題「${problem.name}」`}
        </a>
        で作ったモデルです。
      </p>
      <p className="text-[15px] text-ink-2">
        モデルを作り直して答えるときは、この問いの問題で学習し、推論まで進めてください。推論の結果が出ると、作り直したモデルの結果に替わります。
        <a
          href={overviewUrl(project)}
          onClick={(event) => plainClick(event, () => onOpenProblem())}
          className={`whitespace-nowrap ${LINK}`}
        >
          モデルを作り直す
        </a>
      </p>
    </Card>
  )
}

/** 答えを言い切れないときの, 足りないものと, ここから先へ進む方法 */
function Undecided({
  undecided,
  growth,
  open,
  unit,
  held,
  onDescribe,
}: {
  undecided: NonNullable<AnswerSource['undecided']>
  /** 行を足せる問いなら, 足す前に出すもの (行を増やすかは, 上の囲みの目安に任せて, ここでは勧めない) */
  growth: Growth | null
  /** 足せたか分からない頼みがあり, 上の囲みが目安を隠しているか */
  open: boolean
  unit: Unit
  /** 前に確定した答えのまま, 次の問いだけを足せるか */
  held: boolean
  /** 問い方を「どうなっているか」に替える */
  onDescribe: () => void
}) {
  const names = useScreenNames()
  const describe = nameOf(names?.question_kinds, 'describe')
  return (
    <Alert title="まだ答えを確定できません。">
      <p>{`${undecided.reason}${growth === null ? undecided.next : growth.next}`}</p>
      {growth !== null && !open && (
        <p>{`${nounOf(unit)}を足せば言い切れそうかは、上の「${addItemsTitle(unit)}」に出ています。`}</p>
      )}
      <p>
        {held
          ? `問い方を「${describe}」に替えると、今分かったことだけを新しい答えにして確定できます。前に確定した答えも残ります。`
          : `問い方を「${describe}」に替えると、今分かったことだけを残して次の問いへ進めます。`}
      </p>
      <button type="button" onClick={onDescribe} className={SECONDARY}>
        {`「${describe}」に替える`}
      </button>
      {held && <p>替えずに次の問いを書けば、前に確定した答えのまま先へ進めます。</p>}
      <p className="text-[13px] text-ink-2">
        ここに書いた文は、このブラウザに残ります。戻ってきたら続きから書けます。
      </p>
    </Alert>
  )
}

/** 測って答える問いでの言い方 (`ground` は何で測るか. 1 つ目の問いでは, 比べたとは書かない) */
const outdatedTexts = (source: AnswerSource, ground: string): OutdatedTexts => ({
  result:
    source.models > 1
      ? [REPICKED, '替わる前の結果を見て']
      : [wordsFor(source).changed, '前の結果を見て'],
  measured: [
    source.compares ? '前のモデルとの比較を測り終えました。' : `${ground}で測り終えました。`,
    '測り終える前に',
  ],
  lost: [`${ground}で測れなくなりました。`, '測れていたときの下書きを見て'],
  found: [`${ground}で測れるようになりました。`, '測れる前の下書きを見て'],
  draft: ['測った結果から言えることが変わりました。', '変わる前の下書きを見て'],
})

/** 前の結果か下書きを見て書いた答えが残っていることの知らせ */
function OutdatedNotice({
  source,
  outdated,
  limited,
  draft,
  onKeep,
  onReplace,
}: {
  source: AnswerSource
  outdated: Outdated
  /** 使う人が書いた限界があるか (替えても残すことを伝える) */
  limited: boolean
  /** 今の結果からの, 答えの下書き */
  draft: string
  onKeep: () => void
  onReplace: () => void
}) {
  const texts = comparedOf(source)?.outdated ?? outdatedTexts(source, groundOf(source))
  const [title, when] = texts[outdated.cause]
  return (
    <Alert title={title}>
      <p>
        {outdated.written
          ? `${when}書いた文が残っています。今の結果に合うかを確かめて、どちらを使うかを選んでください。`
          : `${when}選んだ答えは外しました。今の結果を見て選び直してください。`}
      </p>
      {draft !== '' && <p>{`今の結果からの下書きは「${draft}」です。`}</p>}
      {limited && <p>自分で書いた限界は、新しい下書きに替えても残ります。</p>}
      <div className="flex flex-wrap gap-2">
        {outdated.written && (
          <button type="button" onClick={onKeep} className={SECONDARY}>
            書いた文を使う
          </button>
        )}
        <button type="button" onClick={onReplace} className={SECONDARY}>
          新しい下書きに替える
        </button>
      </div>
    </Alert>
  )
}

/**
 * 答えと次の問いを決める画面. 上から, 目指すこと (最初の 1 回だけ), この問い, 答え, 根拠, 限界, 次の問いを
 * 並べ, 1 つのボタンで確定して次へ進む. 書きかけはこのブラウザに残し, 確定できたら消す
 */
export function AnswerPage({ project, ...actions }: { project: string } & AnswerActions) {
  const [load, setLoad] = useState<{ version: number; reply: Reply<AnswerSource> } | null>(null)
  const [version, setVersion] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    void readSource(project, readDraft(project).chosen, controller.signal).then((reply) => {
      if (!controller.signal.aborted) setLoad({ version, reply })
    })
    return () => controller.abort()
  }, [project, version])
  const reply = load?.version === version ? load.reply : null
  return (
    <div className="h-full overflow-auto bg-bg">
      <main className="mx-auto flex max-w-[800px] flex-col gap-5 px-6 py-6 max-sm:px-4">
        {reply === null && <Loading>答えの下書きを作っています。</Loading>}
        {reply?.ok === false && (
          <Alert title={reply.message}>
            {reply.status === 404 ? (
              <a
                href={HOME_PATH}
                onClick={(event) => plainClick(event, actions.onLeave)}
                className={LINK}
              >
                問題の一覧を開く
              </a>
            ) : (
              <button
                type="button"
                onClick={() => setVersion((count) => count + 1)}
                className={SECONDARY}
              >
                再読み込み
              </button>
            )}
          </Alert>
        )}
        {reply?.ok && <Ready first={reply.body} project={project} {...actions} />}
      </main>
    </div>
  )
}

/** 送った後の様子 */
type Sending =
  | { status: 'idle' }
  | { status: 'busy' }
  /** 断られたか, 届かなかった (`conflict` は, 今の記録と合わずに断られたか) */
  | { status: 'failed'; message: string; conflict: boolean }
  /** 答えは確定したが, 次の問いの問題を作れなかった */
  | { status: 'half'; theme: string; message: string }

/** 答えの下書きを何から作ったかの文 */
function draftOrigin(source: AnswerSource): string {
  if (source.measured_name) return `${source.measured_name}から下書きを入れました。`
  if (isPending(source)) {
    const compared = comparedOf(source)
    if (compared !== null) return compared.drafted
    const ground = source.compares ? `前のモデルと同じ${sharedOf(source)}` : groundOf(source)
    return `${ground}で測り終えたら、下書きを入れます。`
  }
  const { result } = wordsOf(source.policy)
  return `${evidenceOf(source).length > 0 ? result : '問題の設定'}から下書きを入れました。`
}

/** 下書きを作り直したことの文 */
const REMADE = '下書きを作り直しました。'

/** 2 つを比べた結果から答える問いで, 前に確定した答えをそのまま使えない理由の文 */
function comparedReason(texts: ComparedTexts, source: AnswerSource, before: Conclusion): string {
  if (!source.measured_name) return texts.lost
  return isMeasuredAnswer(before) ? texts.changed : texts.later
}

/**
 * 前に確定した答えを, 欄に入れずに横へ出す理由の文
 *
 * @param source - 画面の元の値
 * @param before - 前に確定した答え
 * @param written - 使う人が書いた文が欄に入っているか (下書きを作り直したとは言わない)
 */
function replacedReason(source: AnswerSource, before: Conclusion, written: boolean): string {
  if (isPending(source)) return ''
  if (source.chosen !== undefined)
    return written ? '' : '選んだモデルの結果から、下書きを作り直しました。'
  if (source.renewed)
    return written
      ? `前に確定した後に、${wordsFor(source).renewed}。`
      : source.lent !== null
        ? '選び直したモデルを測った結果から、下書きを作り直しました。'
        : `新しい${source.policy ? '方策' : '推論の結果'}から、下書きを作り直しました。`
  const compared = comparedOf(source)
  if (compared !== null)
    return `${comparedReason(compared, source, before)}${written ? '' : REMADE}`
  if (source.measured_name && !isMeasuredAnswer(before))
    return written
      ? `前に確定したときは測れていなかった${groundOf(source)}で、今は測れています。`
      : `前に確定したときは測れていなかった${groundOf(source)}で測れたので、下書きを作り直しました。`
  if (source.measured_name)
    return written
      ? '測った結果から言えることが、前に確定したときから変わりました。'
      : '測った結果から言えることが、前に確定したときから変わったので、下書きを作り直しました。'
  return written
    ? '前に測った結果が今も正しいかを確かめられません。'
    : '前に測った結果が今も正しいかを確かめられないので、下書きを作り直しました。'
}

/** 読めた画面の中身 */
function Ready({
  first,
  project,
  onOpenStage,
  onOpenProblem,
  onOpenTheme,
  onOpenAnswer,
  onNext,
}: { first: AnswerSource; project: string } & AnswerActions) {
  const names = useScreenNames()
  // 元の値 (ほかの画面で変わっていたら読み直す) と, 触った欄の値. 触っていない欄は元の値に合わせて替わる
  const [loaded, setLoaded] = useState(first)
  const [draft, setDraft] = useState(() =>
    draftPicked(first, settleNext(first, readDraft(project))),
  )
  // 測り終えた結果は, 欄の値を作る前に元の値へ重ねる. 測る内容に使う問い方と線は, 測った結果では替わらない
  const measuring = useMeasured(project, loaded, formOf(loaded, draft))
  const source = withTableLimits(
    withLineNotes(withMeasured(loaded, measuring.measured), draft),
    draft,
    names,
  )
  const form = formOf(source, draft)
  const outdated = outdatedOf(source, draft)
  const stale = outdated?.written === true
  const edit = (next: AnswerDraft) => {
    setDraft(next)
    writeDraft(project, next)
  }
  const change: Change = (key, value) => edit(editDraft(source, draft, key, value))
  const changeMetric = (name: string, better?: Better) => {
    const named = editDraft(source, draft, 'metric', name)
    edit(better === undefined ? named : editDraft(source, named, 'better', better))
  }
  const [sending, setSending] = useState<Sending>({ status: 'idle' })
  // ほかの画面で変わった所 (変わっていなければ空)
  const [changes, setChanges] = useState<string[]>([])
  // 一度押した後は, 足りない欄を書きながら確かめられるようにする
  const [checked, setChecked] = useState(false)
  const errors = checked ? formErrors(source, form, stale) : {}
  const layersId = useId()
  const root = useRef<HTMLFormElement>(null)
  const notice = useRef<HTMLDivElement>(null)
  // 知らせが出たら, そこまで画面を戻す (長い画面の下のボタンを押した後に, 上の知らせに気付けるように). 返事を
  // 待った後の描き直しで出るので, 出た後に戻す
  const noticed = changes.length > 0 || sending.status === 'half'
  useLayoutEffect(() => {
    if (noticed) notice.current?.scrollIntoView?.({ block: 'center' })
  }, [noticed, changes])

  /**
   * 方策を動かし始めた後と, 比べる方法を選んだ後と, 評価に行を足した後に, 直したテーマを読み直す (欄に書いた文は残る).
   * 読めなければ, 理由の文を返す
   */
  const reload = async (): Promise<string | null> => {
    const reply = await readSource(project, loaded.chosen)
    if (reply.ok) setLoaded(reply.body)
    return reply.ok ? null : reply.message
  }
  const adding = useAdding(project, reload)
  // 行を足す囲みが消えたときに, focus を移す先
  const answerCard = useRef<HTMLElement>(null)

  const [pickFailure, setPickFailure] = useState<string | null>(null)
  // 並べた表で選んだばかりで, 画面の値を読み直しているモデル (読み直し終えたら null)
  const [picking, setPicking] = useState<string | null>(null)
  /** 答えの元にするモデルを, 並べた表で選んだものに替える (欄に書いた文は残る) */
  const pickModel = async (result: string) => {
    setPicking(result)
    setPickFailure(null)
    const reply = await readSource(project, result)
    if (reply.ok) {
      setLoaded(reply.body)
      setDraft((before) => {
        const next = draftPicked(reply.body, before)
        writeDraft(project, next)
        return next
      })
    } else setPickFailure(reply.message)
    setPicking(null)
  }

  const post = (body: AnswerBody) =>
    callStudio<Answered>('POST', `/problems/${encodeURIComponent(project)}/answer`, body)
  const send = async () => {
    setChecked(true)
    if (Object.keys(formErrors(source, form, stale)).length > 0) {
      requestAnimationFrame(() => {
        const field = root.current?.querySelector('[data-testid="field-error"]')
        field?.scrollIntoView?.({ block: 'center' })
      })
      return
    }
    setSending({ status: 'busy' })
    setChanges([])
    // 前の答えのまま次の問いだけを足したときは, 書きかけの答えを残す
    const left = isHeld(source, form) ? withoutNext(draft) : EMPTY_DRAFT
    const sent = answerBody(source, form)
    let reply = await post(sent)
    if (!reply.ok && reply.status === 409) {
      // ほかの画面で直されたか, 推論の結果が新しくなったか, 前に送った返事が届いていなかった
      const again = await readSource(project, source.chosen)
      const now = again.ok ? again.body : null
      if (now?.theme && isSaved(source, sent, now)) {
        // 送った内容はもう残っている. 続きの, 次の問いへ進むことだけを行う
        const { question, next_question } = sent
        if (next_question === null) {
          writeDraft(project, left)
          onOpenTheme(now.theme.id)
          return
        }
        const { conclusion, previous } = sent
        reply = await post({
          revision: now.theme.revision,
          result: now.result?.id ?? null,
          ...(now.chosen === undefined ? {} : { chosen: now.chosen }),
          measurement: null,
          // 送ったときに画面に出していた問題から始める (その後に替わっていれば断ってもらう)
          previous: conclusion === null || conclusion.carries === 'previous' ? previous : null,
          question,
          conclusion: null,
          next_question,
          ...('with_problem' in sent ? { with_problem: false } : {}),
          ...('borrows' in sent ? { borrows: true } : {}),
        })
      } else if (now !== null) {
        const changed = sourceChanges(source, sent, now, names)
        const remeasured = changed.length === 0 ? await remeasuredText(project, source, form) : null
        if (remeasured !== null) changed.push(remeasured)
        if (changed.length > 0) {
          setChanges(changed)
          setLoaded(now)
          edit(draftPicked(now, draftAfter(source, draft, now)))
          setChecked(false)
          setSending({ status: 'idle' })
          return
        }
      }
    }
    if (!reply.ok) {
      setSending({ status: 'failed', message: reply.message, conflict: reply.status === 409 })
      return
    }
    writeDraft(project, left)
    const { theme, next, failure } = reply.body
    // 選んだモデルを作り直さずに使う問題は, もう答えられる
    if (next?.problem) (next.borrows ? onOpenAnswer : onNext)(next.problem)
    else if (failure !== null) setSending({ status: 'half', theme: theme.id, message: failure })
    else onOpenTheme(theme.id)
  }

  if (sending.status === 'half')
    return (
      <div ref={notice}>
        <Alert title="答えと次の問いは残しました。">
          <p>{sending.message}</p>
          <p>テーマの画面から、問題だけをもう一度作れます。</p>
          <a
            href={themeUrl(sending.theme)}
            onClick={(event) => plainClick(event, () => onOpenTheme(sending.theme))}
            className={PRIMARY}
          >
            テーマの画面を開く
          </a>
        </Alert>
      </div>
    )

  const { theme, undecided } = source
  const words = wordsFor(source)
  const compared = comparedOf(source)
  const pending = isPending(source)
  const question = askedOf(source)
  const order = theme === null ? 1 : theme.questions.findIndex((item) => item === question) + 1
  const previous = previousOf(source)
  const replaced = replacedAnswer(source)
  const reviews = theme === null || question === null ? [] : reviewTexts(theme, question, names)
  const switched = theme === null || question === null ? null : switchedText(theme, question)
  const following = followingOf(source)
  const evidence = evidenceOf(source)
  // 前提の問いの数の表 (この問いに答える前に見られるようにする)
  const premises = theme === null || question === null ? [] : premiseTables(theme, question)
  const unsent = unsentOf(source, draft)
  const stuck = isStuck(source, form)
  const held = isHeld(source, form)
  // 書いた文か選んだ答えが今の結果に合うかを, 確かめてもらう知らせを出すか
  const notified = outdated !== null && !held
  // 前の答えのまま, 次の問いだけを足すか
  const unchanged = isAdding(source, form)
  // 次の問いが始まる問題
  const start = startOf(source, form)
  const far = start === null ? farStartOf(source, form) : null
  const from = start ?? far
  const origin =
    source.previous !== null && pending
      ? `引き継ぐ${words.thing}を${words.made}問題`
      : from === null
        ? '今の問題'
        : `${source.lent === null ? '前の' : '選んだ'}${words.thing}を${words.made}問題${from.name === null ? '' : `「${from.name}」`}`
  const away = '今の問題で変えたデータや設定は引き継ぎません。'
  const back = backStartOf(source, form)
  const backText = theme === null || back === null ? null : makingText(theme, back, '次の問い')
  // 作れなければ null
  const making =
    back === null
      ? `${origin}${carriedParts(source.policy)}${far === null ? '' : away}`
      : back.source?.problem.id === source.problem.id
        ? `今の問題${carriedParts(source.policy)}`
        : backText && `${backText}${away}`
  const hasNext = form.nextText.trim() !== ''
  // 次の問いの問題も作るか (作らなければ, 次の問いはテーマの画面で答える)
  const makes = hasNext && nextWayOf(source, form) !== 'question'
  // 次の問いの問題を作るときに, 行を取り分ける評価のデータの数え方 (取り分けなければ null)
  const taking =
    theme === null || back === null
      ? source.sets_aside
        ? source.unit
        : null
      : takesRows(theme, back)
        ? unitOf(theme, back.choice)
        : null
  const nextAction = hasNext && !makes ? '次の問いを足す' : '次の問いへ進む'
  const busy = sending.status === 'busy'
  // 測り終えるまでは, 選べる答えが決まらないので確定できない
  const waiting = (measuring.waiting || picking !== null) && !busy
  const waitingText =
    !waiting || measuring.measured !== null
      ? null
      : measuring.starting
        ? (compared?.waiting ??
          `${source.compares ? '前のモデルとの比較を' : ''}測り終えると、確定できます。`)
        : (compared?.failed ??
          `${source.compares ? '前のモデルとの比較' : '測った結果'}を受け取れていないので、まだ確定できません。上の「もう一度測る」を押してください。`)
  const action = unchanged ? nextAction : hasNext ? `確定して${nextAction}` : '確定する'
  return (
    <form
      ref={root}
      noValidate
      onSubmit={(event) => {
        event.preventDefault()
        if (!busy && !waiting) void send()
      }}
      className="flex min-w-0 flex-col gap-5"
    >
      <header>
        <p className="text-[13px] text-ink-3">
          <a
            href={overviewUrl(project)}
            onClick={(event) => plainClick(event, () => onOpenProblem())}
            className={LINK}
          >
            {`問題「${source.problem.name}」`}
          </a>
        </p>
        <h1 className="text-[28px] leading-tight font-bold break-words max-sm:text-[24px]">
          {previous === null
            ? '答えを決めて、次の問いへ進む'
            : held
              ? '次の問いへ進む'
              : '答えを見直して、次の問いへ進む'}
        </h1>
        <p className="mt-1 text-[15px] text-ink-2">
          {previous === null
            ? `${draftOrigin(source)}直してから確定してください。確定した答えは、後から見返せます。`
            : source.renewed
              ? `答えを確定した後に、${words.renewed}。${held ? '' : '答えを見直して確定しても、前の答えは残ります。'}`
              : `この問いの答えは、もう確定しています。${held ? '' : '直して確定すると、前の答えも残ります。'}`}
        </p>
      </header>

      {changes.length > 0 && (
        <div ref={notice}>
          <Alert title="この画面を開いた後に、変わった所があります。">
            <ul className="list-disc pl-5">
              {changes.map((text) => (
                <li key={text}>{text}</li>
              ))}
            </ul>
            <p>
              {`書いた文はそのまま残しています。変わった所を確かめてから、${unchanged ? '続けてください' : 'もう一度確定してください'}。`}
            </p>
            {previous !== null && !unchanged && (
              <p>確定すると、この画面に出ている答えが新しい答えになります。前の答えも残ります。</p>
            )}
          </Alert>
        </div>
      )}

      {theme === null ? (
        <Card
          title="目指すこと"
          lead="この問いの答えを、何のために使うかです。次の問いも、同じ目指すことのために続けていきます。"
        >
          <Field label="目指すこと" titled error={errors.goal}>
            {(props) => (
              <TextArea
                {...props}
                rows={1}
                value={form.goal}
                onChange={(event) => change('goal', event.target.value)}
              />
            )}
          </Field>
        </Card>
      ) : (
        <p className="text-[15px] text-ink-2">
          テーマ
          <a
            href={themeUrl(theme.id)}
            onClick={(event) => plainClick(event, () => onOpenTheme(theme.id))}
            className={LINK}
          >
            {`「${theme.goal}」`}
          </a>
          {`の ${orderOf(order)}の問い`}
        </p>
      )}
      {source.lent !== null && (
        <LentCard lent={source.lent} project={project} onOpenProblem={onOpenProblem} />
      )}
      {switched !== null && <p className="text-[15px] text-ink-2">{switched}</p>}
      {unsent.length > 0 && (
        <p className="text-[15px] text-ink-2">
          {`${unsent.join('と、')}は、保存されていません。使うときは、上のテーマの画面で直してください。`}
        </p>
      )}

      {reviews.length > 0 && changes.length === 0 && (
        <ReviewBox answered={previous !== null} texts={reviews} />
      )}

      {premises.length > 0 && (
        <Card title="前提の問いの数">
          <PremiseTablesView items={premises} />
        </Card>
      )}

      <Card title="この問い">
        <Field label="問い" titled error={errors.text}>
          {(props) => (
            <TextArea
              {...props}
              rows={1}
              value={form.text}
              onChange={(event) => change('text', event.target.value)}
            />
          )}
        </Field>
        {/* 答えを確定した問いでは, 下のボタンで替えた後だけ, 前の問い方に戻せるように出す */}
        {(previous === null || isReasked(source, draft)) && (
          <KindField
            legend="問い方"
            value={form.kind}
            kinds={kindsOf(source)}
            onChange={(value) => change('kind', value)}
          />
        )}
        <ClassField
          classes={classesOf(source, form)}
          chosen={positiveOf(source, form)}
          carries={nextMeasureOf(form) === null}
          onChange={(value) => change('positive', value)}
        />
        {form.kind === 'choose' && (
          <CompareField
            value={form.compare}
            error={errors.compare}
            onChange={(value) => change('compare', value)}
          />
        )}
        {asksMargin(source, form) && (
          <MarginField
            metric={evaluationOf(source).metric}
            value={form.margin}
            error={errors.margin}
            onChange={(value) => change('margin', value)}
          />
        )}
        {source.way !== null && theme !== null && (
          <WayField
            project={project}
            ways={source.way}
            revision={theme.revision}
            onChosen={async () => {
              // 線と気にしない差の範囲は測る項目の値なので, 比べる方法を替えたら当てはまらない
              edit(withoutScale(draft))
              await reload()
            }}
          />
        )}
      </Card>

      <LineupCard
        source={source}
        measuring={measuring}
        picking={picking}
        failure={pickFailure}
        onChoose={(result) => void pickModel(result)}
      />

      {source.trial ? (
        <TrialsCard
          source={source}
          asked={measureBody(source, form)}
          measuring={measuring}
          onStarted={async () => void (await reload())}
        />
      ) : source.sided ? (
        <SidesCard
          source={source}
          kind={form.kind}
          measuring={measuring}
          onOpenStage={onOpenStage}
        />
      ) : (
        <MeasuredCard
          source={source}
          kind={form.kind}
          measuring={measuring}
          onOpenAnswer={onOpenAnswer}
          onOpenProblem={onOpenProblem}
        />
      )}

      {form.kind === 'describe' && theme !== null && question !== null && (
        <LayersCard
          id={layersId}
          theme={theme}
          question={question}
          draft={form.layers}
          tables={form.tables}
          sending={busy}
          nested={false}
          onChange={({ layers, tables }) => {
            const kept = layers === undefined ? draft : editDraft(source, draft, 'layers', layers)
            edit(tables === undefined ? kept : editDraft(source, kept, 'tables', tables))
          }}
        />
      )}
      <AddItemsCard
        project={project}
        source={source}
        form={form}
        measuring={measuring}
        adding={adding}
        onClosed={() => answerCard.current?.focus()}
      />

      <Card title="答え" focusRef={answerCard}>
        {stuck && undecided !== null && (
          <Undecided
            undecided={undecided}
            growth={measuring.measured?.growth ?? null}
            open={isOpen(adding.failure)}
            unit={source.unit}
            held={held}
            onDescribe={() => {
              change('kind', 'describe')
              // 押したボタンは消えるので, 替わった問い方の欄へ focus を移す
              requestAnimationFrame(() =>
                root.current
                  ?.querySelector<HTMLInputElement>('input[type="radio"]:checked')
                  ?.focus(),
              )
            }}
          />
        )}
        {notified && (
          <OutdatedNotice
            source={source}
            outdated={outdated}
            limited={ownLimits(draft).length > 0}
            draft={source.draft.answer}
            onKeep={() => edit(withSeen(source, draft))}
            onReplace={() => edit(withoutAnswer(source, draft))}
          />
        )}
        {replaced !== null && (
          <p className="text-[15px] text-ink-2">
            {/* 知らせが同じことを伝えている間は, 前の答えだけを出す */}
            {`${notified ? '' : replacedReason(source, replaced, draft.touched.answer !== undefined)}前の答え（${dayOf(replaced.confirmed_at)} に確定）は「${replaced.answer}」です。`}
          </p>
        )}
        {form.kind === 'usable' && (
          <VerdictFields
            source={source}
            form={form}
            errors={errors}
            change={change}
            onMetric={changeMetric}
          />
        )}
        <Field
          label="分かったこと"
          hint={
            pending && measuring.starting
              ? `${compared === null ? '測り' : '読み'}終えると下書きが入ります。先に書いた文は替えません。`
              : undefined
          }
          error={errors.answer}
        >
          {(props) => (
            <TextArea
              {...props}
              rows={2}
              value={form.answer}
              onChange={(event) => change('answer', event.target.value)}
            />
          )}
        </Field>
        {form.kind === 'describe' && (
          <NumbersFields
            tables={form.tables}
            checked={checked}
            onChange={(value) => change('tables', value)}
          />
        )}
        {hasUnsentTables(form) && (
          <Alert title="数の表は、このままでは残りません。">
            <p>{`数の表を残せるのは、問い方が「${nameOf(names?.question_kinds, 'describe')}」の答えだけです。残したいときは、確定する前に問い方を戻してください。`}</p>
          </Alert>
        )}
      </Card>

      <Card title="根拠">
        {evidence.length === 0 ? (
          <p className="text-[15px] text-ink-2">
            {source.measures ? (compared?.evidence ?? '測り終えると入ります。') : words.none}
          </p>
        ) : (
          <ul className="-my-2 flex flex-col">
            {evidence.map((item) => (
              <EvidenceRow
                key={`${item.kind}:${item.id}`}
                item={item}
                project={project}
                onOpenStage={onOpenStage}
              />
            ))}
          </ul>
        )}
        {source.left_runs > 0 && (
          <p className="text-[15px] text-ink-2">
            {`推論していない学習が、ほかに ${source.left_runs} 回あります。推論すると、この画面で並べて選べます。`}
            <a
              href={stagePathUrl('infer', null, project)}
              onClick={(event) => plainClick(event, () => onOpenStage('infer', null))}
              className={`whitespace-nowrap ${LINK}`}
            >
              推論の段階を開く
            </a>
          </p>
        )}
        {source.environment !== null && source.result !== null && (
          <p className="text-[15px] text-ink-2">{source.environment}</p>
        )}
      </Card>

      <Card title="限界" lead="この答えが当てはまらない場合や、まだ確かめていないことです。">
        <LimitsField
          fixed={stuck ? [] : source.fixed}
          limits={form.limits}
          lead={
            source.measures && source.compares
              ? `前の${words.thing}との比較の注意のうち、限界に入っていないものがあります。`
              : '測った結果と線の注意のうち、限界に入っていないものがあります。'
          }
          // 測らずに確定した答えをそのまま使うときは, 後から注意を足すようには勧めない
          notes={!source.measures && keptAnswer(source) !== null ? [] : source.cautions}
          past={
            pending ? [] : missingFrom(replaced?.limits ?? [], [...source.fixed, ...source.unfit])
          }
          onChange={(value) => change('limits', value)}
        />
      </Card>

      {source.previous !== null && !stuck && (
        <CarryCard
          source={source}
          lead={carryText(source, form)}
          previous={source.previous}
          value={pickOf(source, form)}
          onChange={(value) => change('pick', value)}
        />
      )}

      <Card
        title="次の問い"
        lead={`答えが出て、次に確かめたくなったことを書いてください。${hasNext ? '' : (making ?? '')}`}
      >
        {following.length > 0 && (
          <p className="text-[15px] text-ink-2">
            この答えからは、もう次の問い
            {following.map((item, index) => {
              const made = item.problem?.missing === false ? item.problem.id : null
              return (
                <Fragment key={item.id}>
                  {index > 0 && '、'}
                  {made === null ? (
                    `「${item.text}」`
                  ) : (
                    <a
                      href={overviewUrl(made)}
                      onClick={(event) => plainClick(event, () => onNext(made))}
                      className={LINK}
                    >
                      {`「${item.text}」`}
                    </a>
                  )}
                </Fragment>
              )
            })}
            へ進んでいます。別の問いも足せます。
          </p>
        )}
        <Field
          label="次の問い"
          titled
          hint={unchanged || stuck ? undefined : '空のままなら、答えだけを確定します。'}
          error={errors.nextText}
        >
          {(props) => (
            <TextArea
              {...props}
              rows={1}
              placeholder={words.example}
              value={form.nextText}
              onChange={(event) => change('nextText', event.target.value)}
            />
          )}
        </Field>
        {hasNext && (
          <KindField
            legend="次の問い方"
            value={form.nextKind}
            onChange={(value) => change('nextKind', value)}
          />
        )}
        {hasNext && form.nextKind === 'choose' && (
          <CompareField
            value={form.nextCompare}
            error={errors.nextCompare}
            onChange={(value) => change('nextCompare', value)}
          />
        )}
        {hasNext && (
          <NextMeasureField
            theme={theme}
            question={question}
            choices={nextChoicesOf(source)}
            chosen={draft.touched.nextMeasure ?? null}
            left={
              form.nextKind === 'usable' && form.line.trim() !== ''
                ? '線'
                : form.nextKind === 'choose' && form.margin.trim() !== ''
                  ? '気にしない差の範囲'
                  : null
            }
            disabled={busy}
            onChange={(value) => change('nextMeasure', value)}
          />
        )}
        {hasNext &&
          (making === null ? (
            <UnmakableNote />
          ) : (
            <NextWayField
              value={nextWayOf(source, form)}
              making={making}
              borrowing={
                canBorrow(source, form)
                  ? `選んだモデルを作り直さずに、同じ${groundOf(source)}で測って答えます。確定すると、続けて答えの画面を開きます。モデルを作り直したくなったら、その画面から進めます。`
                  : null
              }
              onChange={(value) => change('nextWay', value)}
            />
          ))}
      </Card>

      <div className="flex flex-col items-start gap-3">
        {sending.status === 'failed' && (
          <Alert tone="bad" title="確定できませんでした。">
            <p>{sending.message}</p>
            {sending.conflict && form.tables.some(isMeasured) && <BackToLayers id={layersId} />}
            <p className="text-[13px] text-ink-2">書いた文は、このブラウザに残っています。</p>
          </Alert>
        )}
        <Submit
          stuck={stuck ? undecided : null}
          held={held}
          project={project}
          busy={busy}
          waiting={waiting}
          decided={source.result !== null}
          policy={source.policy}
          label={action}
          onOpenStage={onOpenStage}
        >
          {waitingText !== null && <p className="text-[13px] text-ink-2">{waitingText}</p>}
          {busy && makes && (
            <p role="status" className="text-[13px] text-ink-2">
              {taking !== null
                ? takingText(taking)
                : '次の問いの問題を作っています。データが大きいと、しばらくかかります。'}
            </p>
          )}
        </Submit>
      </div>
      {/* 名前の表が読めないときも, 欄は値のまま出して書けるようにする */}
      {names === null && (
        <p className="text-[13px] text-ink-3">
          名前の一部を読めませんでした。再読み込みしてください。
        </p>
      )}
    </form>
  )
}

/** 画面の一番下のボタン (答えを言い切れない間は, 足りないものを見に戻るボタンを出す) */
function Submit({
  stuck,
  held,
  project,
  busy,
  waiting,
  decided,
  policy,
  label,
  onOpenStage,
  children,
}: {
  /** 言い切れない理由と戻る先 (言い切れるなら null) */
  stuck: AnswerSource['undecided']
  /** 言い切れなくても, 前の答えのまま次の問いだけを足せるか */
  held: boolean
  project: string
  busy: boolean
  /** 評価用の行で測り終えるのを待っているか */
  waiting: boolean
  /** 推論の結果か学習した方策があるか (あれば, 戻る先が無いときに段階を勧めない) */
  decided: boolean
  /** 強化学習で学習した方策の問題か (戻る先は, 推論の段階でなく学習・評価の段階になる) */
  policy: boolean
  label: string
  onOpenStage: AnswerActions['onOpenStage']
  children: ReactNode
}) {
  const leaves = stuck !== null && (stuck.path !== null || !decided)
  const stage = policy ? 'train' : 'infer'
  return (
    <>
      <div className="flex flex-wrap gap-3">
        {(stuck === null || held) && (
          <button type="submit" disabled={busy || waiting} className={PRIMARY}>
            {busy ? '確定しています。' : label}
          </button>
        )}
        {leaves && (
          <a
            href={stagePathUrl(stage, stuck.path, project)}
            onClick={(event) => plainClick(event, () => onOpenStage(stage, stuck.path))}
            className={held ? SECONDARY : PRIMARY}
          >
            {stuck.path === null ? `${labelOf(stage)}の段階を開く` : '推論の結果を開く'}
          </a>
        )}
      </div>
      {stuck !== null && !leaves && !held && (
        <p className="text-[15px] text-ink-2">
          まだ答えを確定できません。足りないものは、上の「答え」に書いています。
        </p>
      )}
      {children}
    </>
  )
}
