import {
  LATER_ADJUSTED,
  REDO_DERIVE_VALUE,
  REDO_EXPERIMENT_NAME,
  SECOND_PART_NAME,
  SHAPE_DERIVE,
  SHAPE_NAMES,
  SHAPE_UNUSED,
  TRIAL_MISS_COST,
  TRIAL_MISS_COST_ELSE,
  UMBRELLA_NAME,
  umbrellaAnswer,
} from './answers.ts'
import {
  GuideMismatch,
  accessibleName,
  checkAbort,
  findByRole,
  findRegion,
  findText,
  isTextField,
  isVisible,
  namedDialog,
  nearestByRole,
  nextQuestionId,
  questionField,
  sleep,
  waitFor,
} from './driver.ts'
import {
  APPENDIX_GUIDE,
  CHAPTER0_GUIDE,
  CHAPTER1_GUIDE,
  CHAPTER2_GUIDE,
  CHAPTER7_GUIDE,
} from './reading.ts'

/**
 * 画面の案内の台本. 1 回の「次へ」で 1 つの手順が流れる.
 * 手順の文は短い文の配列 (lines) にし, 手順の中から ctx.say で, 画面で起きる順に 1 つずつ出す.
 * 問題の設定の問いは答えで後の問いが変わるので, 並びを決め打ちにせず, 画面の「次に答える問い」の識別子を
 * 見て, 付録の答え (answers.ts) を入れる. 手順は「この状態にする」の形で書き, 既に済んでいる所は飛ばす
 * (使う人が途中で触っても, 続きを任されたときに同じ手順からやり直せるようにするため)
 */

/** 手順の中から案内の部品に頼む操作 */
export interface GuideContext {
  /** 止める合図 (使う人が触った, 案内をやめた) */
  signal: AbortSignal
  /** 案内が見ている document */
  doc: Document
  /**
   * 手順の文 (lines) の line 番目までを, 1 つずつ出す (前の文を出しておく時間を待ってから替える). 出し終えて
   * から戻る. near を渡すと, line 番目の文に替えるときに一緒にその要素を光らせ, 画面の外にあればスクロール
   * する (前の文を出している間に光らせる所を移さないため. 光らせる所が替わるときは, 吹き出しは, スクロールで
   * 動く要素が止まってから出る). 既に出した文の番号なら, 文は替えずに near を光らせる
   */
  say: (line: number, near?: Element | null) => Promise<void>
  /**
   * 手順の文の line 番目までを, 手順を進めながら 1 つずつ出すよう頼む (待たずに戻る). 問いに順に答える所の
   * ように, 文と操作を 1 つずつ合わせにくい所で使う
   */
  cue: (line: number) => void
  /**
   * line より前のまだ出していない文を出さずに, 次に出す文を line にする (出すのは次の say か cue). 手順の中の
   * 区切りのうち, 済んでいて何もしなかった区切りの文を流さないため (起きていない操作を語らないため)
   */
  jump: (line: number) => void
  /** 要素を光らせ, カーソルを動かして当て, 見て分かる間だけ待つ */
  point: (element: Element) => Promise<void>
  /** 要素を光らせ, カーソルを当てて, 値を 1 字ずつ入れる */
  type: (element: HTMLInputElement | HTMLTextAreaElement, text: string) => Promise<void>
  /** 要素を光らせ, カーソルを当て, 押せるようになるのを待ってから押す */
  press: (element: HTMLElement) => Promise<void>
  /** 選択の欄を光らせ, カーソルを当ててから value を選ぶ */
  choose: (element: HTMLSelectElement, value: string) => Promise<void>
  /**
   * 使う人がする所 (ファイルを選ぶ, 使う人が決める確認) か, 時間のかかる処理 (学習) の様子を光らせ, 吹き出しに
   * text を出して, done が true を返すまで待つ. text が文の配列なら, 手順の文と同じく 1 つずつ替え, 最後の文を
   * 出したまま待つ. 待つ文は今の文を出し終えてから出し, それまでに done が true になれば出さない. 待ち終えた
   * 後は, 待つ前の文に戻さず, 次の文を出すまで最後の待つ文を出しておく. 時間の上限は置かない. 待つ間は, 使う人が
   * 画面を触っても止めない. 光らせる所は target で探し直す
   */
  waitUser: (
    target: (doc: Document) => Element | null,
    text: string | readonly string[],
    done: () => boolean,
  ) => Promise<void>
  /** 案内を始めてから覚えておく値 (案内を始め直すと空に戻る) */
  memo: GuideMemo
}

/** 案内を始めてから覚えておく値 */
export interface GuideMemo {
  /** 案内が作った問題の識別子 (まだ作っていなければ null) */
  problem: string | null
  /**
   * 6 章の作り直しの進み. 'redo' は作り直しを始めた (問題の設定の段階へ戻った), 'inferred' は作り直した問題で
   * 推論した (無ければまだ). 結果の画面と段をつなぐ画面が, 作り直す前の物か後の物かを見分けるため
   */
  redo?: 'redo' | 'inferred'
  /**
   * 区切りをつないだ手順 (joinParts) が止まったときに流していた区切り. step はその手順の panelStep, part は
   * 区切りの位置. 続きを任されたときと, もう一度試すときに, その区切りから流すため
   */
  resume?: { step: number; part: number }
}

/** 台本の手順の 1 つ */
export interface GuideStep {
  /**
   * 吹き出しに 1 つずつ出す, この手順でアプリがすること (画面の文). 1 つの文は 30 字ほどまでにし,
   * 画面で起きる順に並べる. 手順の後に残った文は, 順に出してから止まる
   */
  lines: readonly string[]
  /** チュートリアルの欄の手順の並びで, この手順に当たる行の位置 (0 から. 当たる行が無ければ null) */
  panelStep: number | null
  /**
   * この手順で光らせる所 (アプリがまだ何も指していないときと, 指した所が画面から消えたときに使う. 無ければ null).
   * 前の手順を終えて「次へ」を待つ間も, firstTarget が無ければ, この手順で最初に押す所として光らせ, 吹き出しを
   * その近くへ移す
   */
  target: (doc: Document) => Element | null
  /**
   * この手順で最初に押すか入れる所 (カーソルが最初に向かう所). 前の手順を終えて「次へ」を待つ間と, この手順が
   * 流れ始めてまだ何も指していない間に光らせる. target が, この手順で最初に押すか入れる所と違う手順に置く
   * (target が手順の最後に押すボタンを指す手順や, 手順を流している間に光らせる所を替える手順). 無ければ
   * target を使う
   */
  firstTarget?: (doc: Document) => Element | null
  /**
   * 文ごとに光らせる所 (lines と同じ並び. 画面を操作しない章). あれば, 手順を流している間も「次へ」を待つ間も,
   * 吹き出しに出している文の物を光らせ, 文を替えるときに一緒に替える (target と firstTarget より先に使う).
   * 文を出す前に光らせる所を替えると, 前の文を出している間に次の文の所が光り, 文と光らせる所が合わないため.
   * 手順の中で say の near と point を使わない手順に置く
   */
  lineTargets?: readonly ((doc: Document) => Element | null)[]
  /** 「次へ」を押したときにアプリがすること */
  run: (ctx: GuideContext) => Promise<void>
  /**
   * 止まった手順を続けるとき (続きを任せる, もう一度試す) に, 初めに出す文の位置 (無ければ 0). 途中の区切りから
   * 流し直す手順で, 済んだ区切りの文を出さないため. doc は今の画面 (止めた後に替わった画面に合わせて, どこから
   * 流すかを決めるため)
   */
  firstLine?: (memo: GuideMemo, doc: Document) => number
  /**
   * 最後に光らせて止まる手順 (アプリは何もせず, 使う人に任せる所) か. 流れ終えたら吹き出しには「次へ」を
   * 出さず, 文と「案内を閉じる」だけを出す
   */
  handOff?: boolean
  /**
   * 光らせる所が無いときに, 吹き出しを画面の中ほどに出すか (読むだけの章. 指定しなければ画面の下の中ほど.
   * 画面を操作する章では, 吹き出しが段階の画面の真ん中を覆わないようにするため)
   */
  centered?: boolean
}

/**
 * 手順の中の区切り (3 章で, 欄の手順の見出し 1 つに当たる手順を, 前の手順の区切りのまま幾つかに分けた物).
 * lines, target, firstTarget, run は GuideStep と同じで, run の中の文の番号は, この区切りの lines の中の番号
 */
export type GuidePart = Pick<GuideStep, 'lines' | 'target' | 'firstTarget' | 'run'> & {
  /**
   * 止まった手順を続けるときに, この区切りから流せる画面か (resumable が無ければ, いつも流せるとみなす). 流せ
   * なければ, 前の区切りから流す.
   * 区切りに要る画面 (前の区切りが開いたダイアログ) が, 止めた後に無くなったときに, 前の区切りで作り直すため
   * (使う人がダイアログの外を押すか Escape で止めると, ダイアログも閉じる)
   */
  resumable?: (doc: Document) => boolean
  /**
   * 止まった手順をこの区切りから続けるときに, 初めに出す文 (区切りの中の番号. 無ければ 0). 区切りの途中の操作から
   * やり直すときに, 済んだ操作を語る文を出さないため
   */
  resumeLine?: (doc: Document) => number
}

/**
 * 区切り parts を順に流す 1 つの手順を作る. 区切りの文をつないで手順の文にし, 区切りの中の文の番号を手順の
 * 中の番号へ直す. 2 つ目からの区切りは, 画面を操作し始めるときに, その区切りの最初の文を区切りの光らせる所と
 * 一緒に出す. 済んでいて何もしなかった区切りは, 文を出さずに飛ばす (起きていない操作を語らないため). 区切りを
 * 終えたら, その区切りの残りの文を順に出してから次へ移る (前の区切りの文を出しきってから次の操作へ進むため).
 * 途中で止まった手順を続けるとき (続きを任せる, もう一度試す) は, 止まったときに流していた区切りから流す
 * (前の区切りの文は出さず, 前の区切りの操作もしない). その区切りに要る画面が止めた後に無くなっていれば
 * (resumable), その画面を作る区切り (前の区切り) まで戻って流す
 */
export function joinParts(parts: readonly GuidePart[], panelStep: number): GuideStep {
  const starts: number[] = []
  let count = 0
  for (const part of parts) {
    starts.push(count)
    count += part.lines.length
  }
  // 今流している区切り (光らせる所を, 今流している区切りが指す要素にするため)
  let active = 0
  // 手順を流しているか (流していない間の firstTarget は, 「次へ」を待つ間に光らせる最初の区切りの物にするため)
  let running = false
  // 止まった手順を続けるときに, 始める区切りの位置 (止まったときに流していた区切り. 無ければ 0)
  const resumeAt = (memo: GuideMemo) => (memo.resume?.step === panelStep ? memo.resume.part : 0)
  // 止まった手順を続けるときに, 初めに出す文の位置. 止まった区切りに要る画面が無くなっていれば, 流せる区切りまで
  // 戻り, 戻った区切りを覚え直す (run が同じ区切りから流すため. 続ける前に 1 回だけ呼ぶ)
  const firstLine = (memo: GuideMemo, doc: Document) => {
    let part = resumeAt(memo)
    while (part > 0 && parts[part]?.resumable?.(doc) === false) part -= 1
    if (memo.resume?.step === panelStep) memo.resume = { step: panelStep, part }
    return (starts[part] ?? 0) + (parts[part]?.resumeLine?.(doc) ?? 0)
  }
  // 区切り part で最初に押すか入れる所
  const firstOf = (part: GuidePart | undefined, doc: Document) =>
    part?.firstTarget?.(doc) ?? part?.target(doc) ?? null
  /** 区切り first から最後の区切りまでを流す */
  const runParts = async (ctx: GuideContext, first: number): Promise<void> => {
    let touchedLast = false
    for (const [index, part] of parts.entries()) {
      // 止まった手順を続けるときは, 止まったときに流していた区切りからやり直す. 前の区切りは済んでいて,
      // 後の区切りまで進んだ画面で流し直すと, 起きていない操作を語るか, 前の区切りの前提と画面が合わずに
      // 止まるため
      if (index < first) continue
      const start = starts[index] ?? 0
      const end = start + part.lines.length - 1
      // この区切りで, 文を出すか画面を操作し始めたか
      let touched = false
      // 始める前に流すよう頼まれた文と, 飛ぶよう頼まれた文 (区切りの中の番号)
      let cued = -1
      let jumped = -1
      const local = (line: number) => start + Math.min(line, part.lines.length - 1)
      const begin = async () => {
        if (touched) return
        touched = true
        // 最初に流す区切りの最初の文は, 手順を始めたときに出ている
        if (index > first) {
          active = index
          ctx.jump(start)
          await ctx.say(start, firstOf(part, ctx.doc))
        }
        if (cued >= 0) ctx.cue(local(cued))
        // 区切りの最初の文を出す前に飛ぶと, 最初の文が出ないため, 飛ぶのは最初の文の後にする
        if (jumped >= 0) ctx.jump(local(jumped))
      }
      const inner: GuideContext = {
        ...ctx,
        say: async (line, near) => {
          await begin()
          await ctx.say(local(line), near)
        },
        cue: (line) => {
          if (touched) ctx.cue(local(line))
          else cued = Math.max(cued, line)
        },
        jump: (line) => {
          if (touched) ctx.jump(local(line))
          else jumped = Math.max(jumped, line)
        },
        point: async (element) => {
          await begin()
          await ctx.point(element)
        },
        type: async (element, text) => {
          await begin()
          await ctx.type(element, text)
        },
        press: async (element) => {
          await begin()
          await ctx.press(element)
        },
        choose: async (element, value) => {
          await begin()
          await ctx.choose(element, value)
        },
        waitUser: async (target, text, done) => {
          await begin()
          await ctx.waitUser(target, text, done)
        },
      }
      try {
        await part.run(inner)
      } catch (error) {
        // 止まった (触られた, 画面が合わなかった) 区切りを覚え, 続けるときはここから流す
        ctx.memo.resume = { step: panelStep, part: index }
        throw error
      }
      if (touched) await ctx.say(end)
      touchedLast = touched
    }
    if (ctx.memo.resume?.step === panelStep) delete ctx.memo.resume
    // 最後の区切りが済んでいて何もしなかったときは, 手順の最後の文だけを出す
    if (!touchedLast) {
      active = parts.length - 1
      ctx.jump(count - 1)
    }
  }
  return {
    lines: parts.flatMap((part) => part.lines),
    panelStep,
    target: (doc) => parts[active]?.target(doc) ?? null,
    // 「次へ」を待つ間は, 最初の区切りで最初に押す所. 流し始めてまだ何も指していない間は, 流し始めた区切り
    // (続けるときは止まった区切り) で最初に押す所
    firstTarget: (doc) => firstOf(parts[running ? active : 0], doc),
    firstLine,
    run: async (ctx) => {
      const first = resumeAt(ctx.memo)
      active = first
      running = true
      try {
        await runParts(ctx, first)
      } finally {
        running = false
      }
    },
  }
}

/** 手順の文を全てつないだ文 (台本の文を一覧にして調べるため) */
export function guideText(step: Pick<GuideStep, 'lines'>): string {
  return step.lines.join('')
}

/** 問題の設定の, 問題の名前の欄 */
function nameField(doc: Document): HTMLElement | null {
  return findByRole(doc, 'textbox', /^問題の名前/)
}

/** 開いている問題の画面 (`/problem/problems/<識別子>`) の識別子 (問題の画面でなければ null) */
export function openedProblem(doc: Document): string | null {
  const match = /^\/problem\/problems\/([^/]+)/.exec(doc.location?.pathname ?? '')
  return match === null ? null : decodeURIComponent(match[1] ?? '')
}

/** 案内が作った問題の画面を開いているか */
function onOwnProblem(ctx: GuideContext): boolean {
  return ctx.memo.problem !== null && openedProblem(ctx.doc) === ctx.memo.problem
}

/**
 * 問題に答えを入れる手順を, 案内が作った問題の画面を開いているときだけ動かす (使う人が自分の問題の画面へ
 * 移っていたら, 傘の答えをその問題に入れないため)
 */
function onlyOwnProblem(run: (ctx: GuideContext) => Promise<void>) {
  return async (ctx: GuideContext): Promise<void> => {
    if (!onOwnProblem(ctx))
      throw new GuideMismatch(
        '案内で作った問題が開いていません。「案内をやめる」を押して、もう一度「画面で案内する」から始めてください。',
      )
    await run(ctx)
  }
}

/**
 * 今開いている問いの節の番号 (無ければ null). 節の見出し (「1. 課題」) から読む. 「調整する」の欄の中の
 * 見出し (「2. 解けたと言える指標の任意の問い」) は節の見出しではないので除く
 */
export function currentSection(doc: Document): number | null {
  for (const heading of Array.from(doc.querySelectorAll('h2'))) {
    const text = (heading.textContent ?? '').trim()
    const match = /^(\d+)\. /.exec(text)
    if (match === null || text.endsWith('任意の問い') || !isVisible(heading)) continue
    return Number(match[1])
  }
  return null
}

/** 問いの題 (エラーの文に入れる. 読めなければ識別子) */
function questionTitle(doc: Document, id: string): string {
  const title = doc.getElementById(`t-${id}`)?.textContent?.trim()
  return title || id
}

/**
 * 問いの節 section を開くときに押すボタン (開いていれば null). 前の節を終えたところなら節の終わりの「先へ進む」,
 * それ以外は節の一覧の節
 */
function sectionEntry(doc: Document, section: number): HTMLElement | null {
  const now = currentSection(doc)
  if (now === section) return null
  const forward = now === section - 1 ? findByRole(doc, 'button', '先へ進む') : null
  const nav = doc.querySelector('nav[aria-label="問いの節"]')
  const listed = nav ? findByRole(nav, 'button', new RegExp(`^${section}(?!\\d)`)) : null
  return forward ?? listed
}

/** 問いの節 section を開く. line を渡すと, 開くボタンを押す前に手順の文の line 番目を出す */
async function openSection(ctx: GuideContext, section: number, line?: number): Promise<void> {
  const { doc, signal } = ctx
  if (currentSection(doc) === section) return
  const button = sectionEntry(doc, section)
  if (button === null)
    throw new GuideMismatch(`${section} の節へ進むボタンが画面に出ませんでした。`)
  if (line !== undefined) await ctx.say(line, button)
  await ctx.press(button)
  await waitFor(() => currentSection(doc) === section, signal, `${section} の節`)
}

/** 3 の節の要因と施策の行 */
interface LeverRow {
  cause: string
  lever: string
  ml: boolean
}

/** 3 の節の「課題を生んでいる要因と、施策は何ですか」に行ごとに入れて「保存」を押す */
async function answerRows(ctx: GuideContext, id: string, rows: LeverRow[]): Promise<void> {
  const { doc, signal } = ctx
  const field = questionField(id, doc)
  if (field === null)
    throw new GuideMismatch(`「${questionTitle(doc, id)}」が画面に出ませんでした。`)
  for (const [index, row] of rows.entries()) {
    const number = index + 1
    if (findByRole(doc, 'textbox', `要因 ${number}`) === null) {
      const add = nearestByRole(field, 'button', '行を足す')
      if (add === null) throw new GuideMismatch('「行を足す」が画面に出ませんでした。')
      await ctx.press(add)
    }
    const cause = await waitFor(
      () => findByRole(doc, 'textbox', `要因 ${number}`),
      signal,
      `「要因 ${number}」の欄`,
    )
    if (isTextField(cause)) await ctx.type(cause, row.cause)
    const lever = findByRole(doc, 'textbox', `施策 ${number}`)
    if (isTextField(lever)) await ctx.type(lever, row.lever)
    const ml = findByRole(doc, 'checkbox', `${number} 行目を機械学習で手伝う`)
    if (ml instanceof HTMLInputElement && ml.checked !== row.ml) await ctx.press(ml)
  }
  const save = nearestByRole(field, 'button', '保存')
  if (save === null) throw new GuideMismatch('「保存」が画面に出ませんでした。')
  await ctx.press(save)
}

/** 列を選ぶ問い id の, 列 name のチェックボックス (無ければ null) */
function columnBox(doc: Document, id: string, name: string): HTMLInputElement | null {
  const group = questionField(id, doc)?.closest('fieldset')
  if (!group || group.getAttribute('aria-busy') === 'true') return null
  return (
    Array.from(group.querySelectorAll<HTMLInputElement>('input[type="checkbox"]')).find(
      (box) => (box.closest('label')?.textContent ?? '').trim() === name,
    ) ?? null
  )
}

/**
 * 列を選ぶ問い id で, 列 names に 1 つずつチェックを入れ, 「選び終えた」を押す (チェックを入れるたびに保存される
 * ので, 保存が済んで欄が作り直されるのを待ってから次のチェックを入れる)
 */
async function answerColumns(ctx: GuideContext, id: string, names: string[]): Promise<void> {
  const { doc, signal } = ctx
  for (const name of names) {
    const box = await waitFor(
      () => columnBox(doc, id, name),
      signal,
      `列 ${name} のチェックボックス`,
    )
    if (box.checked) continue
    await ctx.press(box)
    await waitFor(
      () => columnBox(doc, id, name)?.checked,
      signal,
      `列 ${name} のチェック`,
      20_000,
      `列 ${name} のチェックが保存されませんでした。`,
    )
  }
  const done = await waitFor(
    () => {
      const field = questionField(id, doc)
      return field === null ? null : nearestByRole(field, 'button', '選び終えた')
    },
    signal,
    '「選び終えた」',
  )
  await ctx.press(done)
}

/** 段のつなぎの 1 つ (前の段の出力の列と, この段で入れる列) */
interface Link {
  output: string
  column: string
}

/**
 * 段のつなぎの問い id で, 前の段の出力の列ごとに入れる列を選ぶか書き, 「保存」を押す. 欄は
 * `q-<問いの識別子>-<前の段>-<出力の列>` で, 前の段の名前は使う人が付けるので出力の列で探す
 */
async function answerLinks(ctx: GuideContext, id: string, links: Link[]): Promise<void> {
  const { doc } = ctx
  const fields = Array.from(doc.querySelectorAll<HTMLElement>(`[id^="q-${CSS.escape(id)}-"]`))
  let last: HTMLElement | null = null
  for (const link of links) {
    const field = fields.find((item) => item.id.endsWith(`-${link.output}`) && isVisible(item))
    if (field === undefined)
      throw new GuideMismatch(`前の段の出力 ${link.output} の欄がありません。`)
    last = field
    if (field instanceof HTMLSelectElement) {
      if (field.value === link.column) continue
      await ctx.choose(field, link.column)
    } else if (isTextField(field)) await ctx.type(field, link.column)
  }
  const save = last === null ? null : nearestByRole(last, 'button', '保存')
  if (save === null) throw new GuideMismatch('「保存」が画面に出ませんでした。')
  await ctx.press(save)
}

/**
 * 型を選んで欄を書く問い (比べる相手, 損得と制約) に答える. field は型の select. 欄は, 損得と制約では
 * `d-<問いの識別子>-<キー>`, 比べる相手では型の後に出る数の欄 (期の数). 入れたら「保存」を押す
 */
async function answerFields(
  ctx: GuideContext,
  id: string,
  field: HTMLSelectElement,
  value: Record<string, unknown>,
): Promise<void> {
  const { doc, signal } = ctx
  const type = String(value.type ?? '')
  if (field.value !== type) await ctx.choose(field, type)
  const box = field.parentElement ?? field
  for (const [key, item] of Object.entries(value)) {
    if (key === 'type') continue
    const input = await waitFor(
      () =>
        doc.getElementById(`d-${id}-${key}`) ??
        (key === 'periods' ? box.querySelector('input[type="number"]') : null),
      signal,
      `「${questionTitle(doc, id)}」の欄`,
    )
    if (input instanceof HTMLSelectElement) await ctx.choose(input, String(item))
    else if (isTextField(input)) await ctx.type(input, String(item))
  }
  const save = nearestByRole(field, 'button', '保存')
  if (save === null) throw new GuideMismatch('「保存」が画面に出ませんでした。')
  await ctx.press(save)
}

/**
 * 問い id に付録の答えを入れる. 答えの形は画面の欄の形で決める (文と数は 1 字ずつ入れて「確定」,
 * 選択肢は選ぶ, 列は選ぶかチェックを入れて「選び終えた」, 型と欄の問いは型を選んで欄を書き「保存」).
 * 付録に答えが無い流れの任意の問いは「答えない」を押す
 */
export async function answerQuestion(ctx: GuideContext, id: string): Promise<void> {
  const { doc } = ctx
  const value = umbrellaAnswer(id)
  const field = questionField(id, doc)
  if (field === null) {
    // 段のつなぎの問いは, 前の段の出力の列ごとに欄があり, 問いの識別子だけの欄は無い
    if (Array.isArray(value) && doc.querySelector(`[id^="q-${CSS.escape(id)}-"]`) !== null) {
      await answerLinks(ctx, id, value as Link[])
      return
    }
    throw new GuideMismatch(`「${questionTitle(doc, id)}」が画面に出ませんでした。`)
  }
  if (value === undefined) {
    const skip = nearestByRole(field, 'button', '答えない')
    // 付録に答えの無い列を選ぶ問いで, アプリが既に答えを入れたもの (段に分けた問題で, 前の段の出力を
    // つないだ列) は, そのまま「選び終えた」を押す
    const finish = nearestByRole(field, 'button', '選び終えた')
    if (
      skip === null &&
      finish !== null &&
      field.closest('fieldset')?.querySelector('input:checked')
    ) {
      await ctx.press(finish)
      return
    }
    if (skip === null)
      throw new GuideMismatch(`「${questionTitle(doc, id)}」の答えが付録にありません (${id})。`)
    await ctx.press(skip)
    return
  }
  if (Array.isArray(value) && field instanceof HTMLTextAreaElement && id === 'decomposition') {
    await answerRows(ctx, id, value as LeverRow[])
    return
  }
  if (Array.isArray(value) && field instanceof HTMLInputElement && field.type === 'checkbox') {
    await answerColumns(ctx, id, value.map(String))
    return
  }
  if (field instanceof HTMLInputElement && field.type === 'radio') {
    const choice = Array.from(doc.querySelectorAll<HTMLInputElement>('input[type="radio"]')).find(
      (radio) => radio.name === id && radio.value === String(value),
    )
    if (choice === undefined)
      throw new GuideMismatch(`「${questionTitle(doc, id)}」に付録の答えの選択肢がありません。`)
    if (!choice.checked) await ctx.press(choice)
    return
  }
  if (field instanceof HTMLSelectElement && value !== null && typeof value === 'object') {
    await answerFields(ctx, id, field, value as Record<string, unknown>)
    return
  }
  if (field instanceof HTMLSelectElement) {
    await ctx.choose(field, String(value))
    return
  }
  if (isTextField(field)) {
    await ctx.type(field, String(value))
    const confirm = nearestByRole(field, 'button', '確定')
    if (confirm === null) throw new GuideMismatch('「確定」が画面に出ませんでした。')
    await ctx.press(confirm)
    return
  }
  throw new GuideMismatch(`「${questionTitle(doc, id)}」は案内が入れられない形の問いです。`)
}

/**
 * 問いの節 section を開き, 次に答える問いに順に答える. 節の問いが尽きるか, 次に答える問いが until に
 * なったら止める (1 回の「次へ」で, 節の問いを 1 つずつ光らせながら入れていく)
 */
export async function answerSection(
  ctx: GuideContext,
  section: number,
  until?: string,
): Promise<void> {
  const { doc, signal } = ctx
  await openSection(ctx, section)
  // 問いの数より十分に多い上限 (画面が同じ問いを出し続けても, 止まらずに回り続けないため)
  for (let count = 0; count < 30; count++) {
    const id = nextQuestionId(doc)
    if (id === null || id === until) return
    await answerQuestion(ctx, id)
    // 保存されて, 次に答える問いが替わるのを待つ
    await waitFor(
      () => nextQuestionId(doc) !== id,
      signal,
      `「${questionTitle(doc, id)}」の次の問い`,
    )
  }
  throw new GuideMismatch(`${section} の節の問いが終わりませんでした。`)
}

/**
 * 「調整する」の欄の問い ids のうち, 付録の答えがまだ入っていない問い. 欄が開いていれば, 欄に確定した値で見る.
 * 欄が閉じていれば, 問題の API が返す保存した答えで見る (閉じた欄を開かずに, 済んだかを知るため). API を
 * 読めなければ, 入っていないとみなす
 */
async function adjustedLeft(ctx: GuideContext, ids: readonly string[]): Promise<string[]> {
  let saved: Map<string, unknown> | null = null
  const left: string[] = []
  for (const id of ids) {
    const answer = String(umbrellaAnswer(id) ?? '')
    const field = questionField(id, ctx.doc)
    if (field !== null) {
      if (!(isTextField(field) && field.readOnly && field.value === answer)) left.push(id)
      continue
    }
    saved ??= await savedAnswers(ctx.memo.problem ?? '', ctx.signal)
    const value = saved.get(id)
    if (value === undefined || value === null || String(value) !== answer) left.push(id)
  }
  return left
}

/** 問題 problem の保存した答え (問いの識別子から答え). 問題の API を読めなければ空 */
async function savedAnswers(problem: string, signal: AbortSignal): Promise<Map<string, unknown>> {
  try {
    const response = await fetch(`/api/problem/problems/${encodeURIComponent(problem)}`, { signal })
    if (!response.ok) return new Map()
    const body = (await response.json()) as { questions?: { id?: string; value?: unknown }[] }
    return new Map((body.questions ?? []).map((question) => [question.id ?? '', question.value]))
  } catch {
    checkAbort(signal)
    return new Map()
  }
}

/** 「調整する」の欄の問い id に付録の答えを入れる (欄が閉じていれば開く) */
async function answerAdjusted(ctx: GuideContext, id: string): Promise<void> {
  const { doc, signal } = ctx
  if (questionField(id, doc) === null) {
    const fold = findByRole(doc, 'button', /^調整する/)
    if (fold === null) throw new GuideMismatch('「調整する」の欄が画面に出ませんでした。')
    if (fold.getAttribute('aria-expanded') !== 'true') await ctx.press(fold)
  }
  const field = await waitFor(
    () => questionField(id, doc),
    signal,
    `「${questionTitle(doc, id)}」の欄`,
  )
  const text = String(umbrellaAnswer(id) ?? '')
  if (!isTextField(field))
    throw new GuideMismatch(`「${questionTitle(doc, id)}」は文の欄ではありません。`)
  // 保存した答えと同じなら入れ直さない (欄は確定すると読むだけの形になる)
  if (field.readOnly && field.value === text) return
  await answerText(ctx, field, text)
}

/** 文の欄に入れて, 一番近い「確定」を押し, 保存されて読むだけの形になるのを待つ */
async function answerText(
  ctx: GuideContext,
  field: HTMLInputElement | HTMLTextAreaElement,
  value: string,
): Promise<void> {
  await ctx.type(field, value)
  const confirm = nearestByRole(field, 'button', '確定')
  if (confirm === null) throw new GuideMismatch('「確定」が画面に出ませんでした。')
  await ctx.press(confirm)
  await waitFor(() => field.readOnly || !field.isConnected, ctx.signal, '保存')
}

/** 問いの欄の近くの, 名前の合うボタン (問いが出ていなければ null) */
function buttonNear(doc: Document, id: string, name: string | RegExp): HTMLElement | null {
  const field = questionField(id, doc)
  return field === null ? null : nearestByRole(field, 'button', name)
}

/** 手元のデータの問いの識別子 (1 段目は `data.source`, 2 段目からは `ml.parts.<n>.data.source`) */
function sourceId(part: number): string {
  return part === 0 ? 'data.source' : `ml.parts.${part}.data.source`
}

/** ファイルを選ぶダイアログ (手元のデータを選ぶ) */
const PICKER = /^手元のデータを選ぶ/
/** 読み方を決めるダイアログ */
const SHAPE = /^読み方を決める/
/** 学習のプロジェクトを書き出すダイアログ */
const EXPORT = '学習のプロジェクトを書き出す'

/**
 * 手元のデータの問い id に答えが入ったか. 次に答える問いが見えていて, それが id でないときだけ入ったとする
 * (別の節を開いていると「次に答える問い」の表示は隠れるので, 見えないことを答えが入ったと取らない)
 */
function sourceAnswered(doc: Document, id: string): boolean {
  const next = nextQuestionId(doc)
  return next !== null && next !== id
}

/** ファイルを選ぶ所で, 手順の文を出す位置 (押す前, ダイアログが開いた後, 使う人を待つ前) */
interface PickLines {
  open: number
  opened: number
  own: number
}

/**
 * element を押し, 押している間 (押した後に置く間も含む) に found が一度でも真になったかを返す関数を返す.
 * 押した後の間に使う人がダイアログを閉じたときを, ダイアログが開かなかったときと見分けるため
 */
async function pressWatching(
  ctx: GuideContext,
  element: HTMLElement,
  found: () => boolean,
): Promise<() => boolean> {
  let seen = false
  const timer = window.setInterval(() => {
    seen ||= found()
  }, 100)
  try {
    await ctx.press(element)
  } finally {
    window.clearInterval(timer)
  }
  return () => (seen ||= found())
}

/**
 * 段 part の「データを入れる」を押してファイルを選ぶダイアログを開き, 使う人がファイルを選ぶのを待つ.
 * 選ぶと読み方を決めるダイアログが開くか, 手元のデータの問いに答えが入るので, そこで手順を終える
 * (ファイルの場所はアプリが知らないので, 選ぶのは使う人). 読み方を決めるダイアログを使う人が閉じたときも,
 * ここからやり直す
 */
async function pickData(
  ctx: GuideContext,
  part: number,
  text: readonly string[],
  lines?: PickLines,
): Promise<void> {
  const { doc, signal } = ctx
  const id = sourceId(part)
  const picked = () => namedDialog(doc, SHAPE) !== null || sourceAnswered(doc, id)
  if (namedDialog(doc, SHAPE) !== null) return
  // 使う人が別の節を開いていても, 光らせる「データを入れる」が見えるように 5 の節を開く
  if (namedDialog(doc, PICKER) === null) await openSection(ctx, 5)
  if (picked()) return
  if (namedDialog(doc, PICKER) === null) {
    const open = buttonNear(doc, id, 'データを入れる')
    if (open === null) throw new GuideMismatch('「データを入れる」が画面に出ませんでした。')
    if (lines) await ctx.say(lines.open, open)
    // 押した後の間に, 使う人がファイルを選び終えるか, ファイルを選ぶダイアログを閉じることがある. そのときも
    // 止まらずに進む. 選び終えたかは picked で見る (読み方を決めるダイアログが開いたか, 手元のデータの問いに
    // 答えが入ったか)
    const opened = await pressWatching(ctx, open, () => namedDialog(doc, PICKER) !== null)
    await waitFor(() => opened() || picked(), signal, 'ファイルを選ぶダイアログ')
  }
  if (lines) {
    // ファイルを選ぶダイアログがもう閉じていれば, 開くと伝える文は飛ばす (済んだ操作を後から語らないため)
    if (namedDialog(doc, PICKER) === null) ctx.jump(lines.own)
    else await ctx.say(lines.opened)
    await ctx.say(lines.own)
  }
  // ダイアログを閉じてしまったときは「データを入れる」を光らせ, もう一度開いてもらう
  await ctx.waitUser(
    (now) => {
      const picker = namedDialog(now, PICKER)
      return picker !== null
        ? findByRole(picker, 'textbox', 'パス')
        : buttonNear(now, id, 'データを入れる')
    },
    text,
    picked,
  )
}

/** ファイルを選ぶのを待つ間の吹き出しの文 (段の順ごと. 1 つずつ出し, 最後の文で止まる) */
export const PICK_TEXTS = [
  [
    '2 章でダウンロードした 10 年分の CSV を選んでください。',
    'アプリはファイルの場所を知りません。',
    '「パス」に場所を書いて、「移動」を押します。',
    '一覧から選んでもかまいません。',
    '「選ぶ」を押すと、案内が続きます。',
  ],
  [
    '1 段目と同じ 10 年分の CSV を選んでください。',
    '「パス」と一覧のどちらで選んでもかまいません。',
    '「選ぶ」を押すと、案内が続きます。',
  ],
] as const satisfies readonly (readonly string[])[]

/** 読み方を決める所で, 手順の文を出す位置 (列の名前, 作る列を足す, 作る列の中身, 「この読み方で読む」) */
interface ShapeLines {
  names: number
  derive?: number
  rule?: number
  read: number
}

/** 読み方を決めるダイアログの, 最初の列の名前の欄 (無ければ null) */
function shapeNameField(dialog: Element): HTMLInputElement | null {
  for (const field of Array.from(dialog.querySelectorAll<HTMLInputElement>('input')))
    if (/^\d+ 列目（.*）の名前$/.test(accessibleName(field)) && isVisible(field)) return field
  return null
}

/**
 * 読み方を決めるダイアログで, fillShape が最初に押すか入れる所 (ダイアログが開いていなければ null). 列ごとの
 * 欄を fillShape と同じ順に見て, 最初に「使う」を外す列のチェックか, 名前を入れる欄を返す. どちらも無ければ
 * 作る列の欄 (無ければ「作る列を足す」), 最後に「この読み方で読む」を返す. 「次へ」を待つ間に, 手順の最後に
 * 押す「この読み方で読む」を光らせないため (使う人が押すと, 列の名前と作る列の無い読み方で読まれる)
 */
export function shapeFirst(doc: Document): HTMLElement | null {
  const dialog = namedDialog(doc, SHAPE)
  if (dialog === null) return null
  const names = new Map(SHAPE_NAMES)
  for (const field of Array.from(dialog.querySelectorAll<HTMLInputElement>('input'))) {
    const match = /^(\d+) 列目（(.*)）の名前$/.exec(accessibleName(field))
    if (match === null || !isVisible(field)) continue
    const header = match[2] ?? ''
    const use = findByRole(dialog, 'checkbox', `${match[1]} 列目（${header}）を使う`)
    if (SHAPE_UNUSED.test(header)) {
      if (use instanceof HTMLInputElement && use.checked) return use
      continue
    }
    if (use instanceof HTMLInputElement && !use.checked) continue
    if (names.has(header) && isTextField(field) && !field.disabled) return field
  }
  const rule = dialog.querySelector<HTMLElement>('[aria-label="1 番目の作る列"]')
  if (rule === null) return findByRole(dialog, 'button', '作る列を足す')
  const name = Array.from(rule.querySelectorAll('input')).find(
    (item) => isTextField(item) && isVisible(item),
  )
  return name ?? findByRole(dialog, 'button', 'この読み方で読む')
}

/**
 * 読み方を決めるダイアログで, 列の名前を 2 章の名前にし, 天気概況の列の「使う」を外し, 傘が要るかの作る列を
 * 足して「この読み方で読む」を押す. 既にその形なら入れ直さない (2 段目は 1 段目の読み方が入って開くため)
 */
async function fillShape(ctx: GuideContext, part: number, lines?: ShapeLines): Promise<void> {
  const { doc, signal } = ctx
  const id = sourceId(part)
  let dialog = namedDialog(doc, SHAPE)
  if (dialog === null) {
    await openSection(ctx, 5)
    if (sourceAnswered(doc, id)) return
    // 使う人が読み方を決めるダイアログを閉じたときは, ファイルを選ぶ所からやり直す
    await pickData(ctx, part, PICK_TEXTS[part === 0 ? 0 : 1])
    if (sourceAnswered(doc, id) && namedDialog(doc, SHAPE) === null) return
    dialog = await waitFor(() => namedDialog(doc, SHAPE), signal, '「読み方を決める」のダイアログ')
  }
  const names = new Map(SHAPE_NAMES)
  if (lines) await ctx.say(lines.names)
  for (const field of Array.from(dialog.querySelectorAll<HTMLInputElement>('input'))) {
    const match = /^(\d+) 列目（(.*)）の名前$/.exec(accessibleName(field))
    if (match === null || !isVisible(field)) continue
    const header = match[2] ?? ''
    const use = findByRole(dialog, 'checkbox', `${match[1]} 列目（${header}）を使う`)
    if (SHAPE_UNUSED.test(header)) {
      if (use instanceof HTMLInputElement && use.checked) await ctx.press(use)
      continue
    }
    // 最初から使わない列 (品質情報など) は名前を付けない
    if (use instanceof HTMLInputElement && !use.checked) continue
    const short = names.get(header)
    if (short !== undefined && isTextField(field) && !field.disabled) await ctx.type(field, short)
  }
  let rule = dialog.querySelector<HTMLElement>('[aria-label="1 番目の作る列"]')
  if (rule === null) {
    const add = findByRole(dialog, 'button', '作る列を足す')
    if (add === null) throw new GuideMismatch('「作る列を足す」が画面に出ませんでした。')
    if (lines?.derive !== undefined) await ctx.say(lines.derive, add)
    await ctx.press(add)
    rule = await waitFor(
      () => dialog.querySelector<HTMLElement>('[aria-label="1 番目の作る列"]'),
      signal,
      '作る列の欄',
    )
  }
  // 作る列の欄の名前 (作る列の名前, 比べる値) は ML-EDA の表が持つので, 写さずに欄の並びで探す
  // (文の欄は, 作る列の名前, 比べる値の順)
  const texts = Array.from(rule.querySelectorAll('input')).filter(
    (item) => isTextField(item) && isVisible(item),
  )
  const name = texts[0] ?? null
  if (lines?.derive !== undefined) await ctx.say(lines.derive, rule)
  if (lines?.rule !== undefined) ctx.cue(lines.rule)
  if (isTextField(name)) await ctx.type(name, SHAPE_DERIVE.name)
  const from = findByRole(rule, 'combobox', '元の列')
  if (from instanceof HTMLSelectElement) {
    const option = Array.from(from.options).find((item) => item.text === SHAPE_DERIVE.from)
    if (option === undefined)
      throw new GuideMismatch(`「元の列」に ${SHAPE_DERIVE.from} がありません。`)
    if (from.value !== option.value) await ctx.choose(from, option.value)
  }
  const value = texts.length > 1 ? (texts.at(-1) ?? null) : null
  if (isTextField(value)) await ctx.type(value, SHAPE_DERIVE.value)
  const read = findByRole(dialog, 'button', 'この読み方で読む')
  if (read === null) throw new GuideMismatch('「この読み方で読む」が画面に出ませんでした。')
  if (lines) await ctx.say(lines.read, read)
  await ctx.press(read)
  // 保存先にコピーして読むので, 問いの待ちより長く待つ
  await waitFor(
    () => namedDialog(doc, SHAPE) === null && sourceAnswered(doc, id),
    signal,
    '読み込んだデータ',
    60_000,
  )
}

/** 5 の節の頭の「段」の欄の, 名前に row を含む段の行の「書き出す」 (無ければ null) */
function exportButton(doc: Document, row: string): HTMLElement | null {
  const region = findRegion(doc, '段')
  if (region === null) return null
  // 欄の説明の例の行 (「1 段目で…」) にも段の名前が出るので, 「書き出す」のある行だけを見る
  for (const item of Array.from(region.querySelectorAll('li'))) {
    if (!(item.textContent ?? '').includes(row)) continue
    const button = findByRole(item, 'button', '書き出す')
    if (button !== null) return button
  }
  return null
}

/**
 * 段の行の「書き出す」を押し, 学習のプロジェクトを書き出すダイアログを開く. lines を渡すと, 5 の節を開いた
 * 後に「段」の欄を指す文を, 「書き出す」を押す前に押す所の文を出す. lines.open を渡すと, 5 の節を開くときだけ,
 * 開くボタンを押す前にその文を出す (開いていれば飛ばす)
 */
async function openExport(
  ctx: GuideContext,
  row: string,
  lines?: { open?: number; region: number; press: number },
): Promise<void> {
  const { doc, signal } = ctx
  if (namedDialog(doc, EXPORT) !== null) return
  await openSection(ctx, 5, lines?.open)
  const button = await waitFor(() => exportButton(doc, row), signal, `${row}の行の「書き出す」`)
  if (lines) {
    if (lines.open !== undefined) ctx.jump(lines.region)
    await ctx.say(lines.region, findRegion(doc, '段'))
    await ctx.say(lines.press, button)
  }
  await ctx.press(button)
  await waitFor(() => namedDialog(doc, EXPORT), signal, '書き出すダイアログ')
}

/** 書き出すダイアログで, 直すところが残っていても書き出すと決めるチェック (直すところが残っているときだけ出る) */
const ACCEPT = /^それでも書き出す/

/** 「それでも書き出す」のチェックを使う人が入れるのを待つ間の吹き出しの文 */
export const ACCEPT_TEXTS = [
  '答えていない問いや直すところが残っています。',
  '一覧を読んでください。',
  'このまま書き出すかは、あなたが決めます。',
  '「それでも書き出す」にチェックを入れてください。',
  'チェックを入れると、案内が続きます。',
] as const

/** 前に書き出したファイルを上書きするかを使う人が決めるのを待つ間の吹き出しの文 */
export const OVERWRITE_TEXTS = [
  '書き出す場所に、前に書き出したファイルがあります。',
  '上書きしてよいかは、あなたが決めます。',
  'よければ「上書きする」にチェックを入れてください。',
  '入れると、案内がもう一度書き出します。',
] as const

/**
 * 書き出すダイアログで, exportAndGo が最初に押す「書き出して次の段階へ」(ダイアログが開いていなければ null).
 * 直すところが残っていて「それでも書き出す」にチェックが無ければ null (前の置き方のまま). 書き出すかは使う人が
 * 決める所なので, 一覧を読むよう出す文 (「次へ」の後に出る) より前に光らせないため
 */
export function exportFirst(doc: Document): HTMLElement | null {
  const dialog = namedDialog(doc, EXPORT)
  if (dialog === null) return null
  const accept = findByRole(dialog, 'checkbox', ACCEPT)
  if (accept instanceof HTMLInputElement && !accept.checked) return null
  return findByRole(dialog, 'button', /書き出して次の段階へ$/)
}

/**
 * 書き出すダイアログで「書き出して次の段階へ」を押し, データの分析の段階へ移るのを待つ. 直すところが
 * 残っていれば, 書き出すかは使う人が決めるので, チェックを光らせて使う人が入れるのを待つ
 */
async function exportAndGo(
  ctx: GuideContext,
  lines?: { press: number; after: number },
): Promise<void> {
  const { doc, signal } = ctx
  const dialog = namedDialog(doc, EXPORT)
  // 書き出してデータの分析の段階へ移った後なら済み. 問題の画面の URL ではないので, 案内が作った問題かより先に見る
  if (dialog === null && /^\/data(\/|$)/.test(doc.location?.pathname ?? '')) return
  await onlyOwnProblem(async () => {})(ctx)
  if (dialog === null) throw new GuideMismatch('書き出すダイアログが開いていません。')
  const accept = findByRole(dialog, 'checkbox', ACCEPT)
  if (accept instanceof HTMLInputElement && !accept.checked)
    await ctx.waitUser(
      (now) => {
        const open = namedDialog(now, EXPORT)
        return open === null ? null : findByRole(open, 'checkbox', ACCEPT)
      },
      ACCEPT_TEXTS,
      () => accept.checked || !accept.isConnected,
    )
  const moved = () => /^\/data(\/|$)/.test(doc.location?.pathname ?? '')
  // 「次へ」を待つ間に光らせた「書き出して次の段階へ」を使う人が押していれば, 押し直さずに続きを待つ.
  // 書き出している間はボタンが押せないので, データの分析の段階へ移るか, 上書きを断られるまで待つ
  const go = await waitFor(
    () => {
      if (moved()) return 'moved'
      const box = overwriteRefused(doc)
      if (box !== null) return box
      const open = namedDialog(doc, EXPORT)
      const button = open === null ? null : findByRole(open, 'button', /書き出して次の段階へ$/)
      return button instanceof HTMLButtonElement && !button.disabled ? button : null
    },
    signal,
    '「書き出して次の段階へ」',
    60_000,
  )
  if (go === 'moved') return
  // 使う人が押して上書きを断られていれば, go は「上書きする」のチェック
  let refused: HTMLInputElement | 'moved'
  if (go instanceof HTMLButtonElement) {
    if (lines) await ctx.say(lines.press, go)
    await ctx.press(go)
    if (lines) ctx.cue(lines.after)
    refused = await waitFor(
      () => (moved() ? 'moved' : overwriteRefused(doc)),
      signal,
      'データの分析の段階',
      60_000,
    )
  } else refused = go
  if (refused === 'moved') return
  // 書き出す場所に前に書き出したファイルがあった. 上書きするかは使う人が決めるので, チェックを光らせて待つ
  await ctx.waitUser(
    (now) => overwriteBox(now),
    OVERWRITE_TEXTS,
    () => refused.checked || !refused.isConnected,
  )
  const again = await waitFor(
    () => {
      const open = namedDialog(doc, EXPORT)
      const button = open === null ? null : findByRole(open, 'button', /書き出して次の段階へ$/)
      return button instanceof HTMLButtonElement && !button.disabled ? button : null
    },
    signal,
    '「書き出して次の段階へ」',
  )
  // 使う人が押して断られたときは, 押す文と押した後の文をまだ出していない. 押し直す前に出す (出さずに押すと, 手順の
  // 後に残った文として, 移った後の画面で出るため). 案内が押して断られたときは出し終えているので, 何も出さない
  if (lines) await ctx.say(lines.press, again)
  await ctx.press(again)
  if (lines) ctx.cue(lines.after)
  await waitFor(moved, signal, 'データの分析の段階', 60_000)
}

/** 書き出すダイアログの, 既にあるファイルを上書きするチェック (無ければ null) */
function overwriteBox(doc: Document): HTMLInputElement | null {
  const dialog = namedDialog(doc, EXPORT)
  const box = dialog === null ? null : findByRole(dialog, 'checkbox', /を上書きする$/)
  return box instanceof HTMLInputElement ? box : null
}

/**
 * 同じ名前のファイルがあって書き出せなかったときの, 上書きするチェック (チェックが入っていないときだけ.
 * 書き出せていれば null)
 */
function overwriteRefused(doc: Document): HTMLInputElement | null {
  const box = overwriteBox(doc)
  if (box === null || box.checked) return null
  const text = namedDialog(doc, EXPORT)?.textContent ?? ''
  return text.includes('書き出せませんでした') ? box : null
}

/** 段 part の型のカードが並ぶ問い (成果物) の識別子. 型を選ぶと, この問いにも答えが入る */
function typeId(part: number): string {
  return `ml.parts.${part}.keeps`
}

/** 段の型のカード name を, 段 part の成果物の問いの近くから押す */
async function pressPartType(ctx: GuideContext, part: number, name: RegExp): Promise<void> {
  const { doc, signal } = ctx
  const id = typeId(part)
  if (nextQuestionId(doc) !== id) return
  const card = buttonNear(doc, id, name)
  if (card === null) throw new GuideMismatch('型のカードが画面に出ませんでした。')
  await ctx.say(1, card)
  await ctx.press(card)
  await waitFor(() => nextQuestionId(doc) !== id, signal, '型を入れた後の問い')
}

// 3 章 (問題の設定) の台本. 新しい問題を作る所から, 2 つの段の学習のプロジェクトを書き出す所まで.
// 欄の手順の見出しごとに, 手順の中の区切り (GuidePart) を並べ, joinParts で 1 つの手順にする

/** 問題を作る */
const CREATE: readonly GuidePart[] = [
  {
    lines: ['ホームの「新しい問題を作る」を押します。', '問題を作る画面が開きます。'],
    target: (doc) => findByRole(doc, 'link', '新しい問題を作る'),
    run: async (ctx) => {
      const { doc, signal } = ctx
      // 案内が作った問題を開いているか, 問題を作る画面 (問題を選んでいない問題の設定) を開いていれば済み.
      // 他の問題の画面では, その問題に触らずにホームから新しく作る
      if (onOwnProblem(ctx) || (nameField(doc) !== null && openedProblem(doc) === null)) return
      let link = findByRole(doc, 'link', '新しい問題を作る')
      if (link === null) {
        // ホームでなければ, 上部のバーのアプリの名前 (ホームへのリンク) で先にホームへ戻る
        const home = doc.querySelector<HTMLElement>('header a[href="/"]')
        if (home === null) throw new GuideMismatch('ホームへのリンクが画面に出ませんでした。')
        await ctx.press(home)
        link = await waitFor(
          () => findByRole(doc, 'link', '新しい問題を作る'),
          signal,
          '「新しい問題を作る」',
        )
      }
      await ctx.press(link)
      await waitFor(() => nameField(doc), signal, '「問題の名前」の欄')
      await ctx.say(1)
    },
  },
  {
    lines: [
      '「問題の名前」に名前を入れます。',
      `名前は「${UMBRELLA_NAME}」です。`,
      '「作る」を押します。',
      '問題ができました。',
    ],
    target: nameField,
    run: async (ctx) => {
      const { doc, signal } = ctx
      if (onOwnProblem(ctx)) return
      const field = await waitFor(() => nameField(doc), signal, '「問題の名前」の欄')
      if (!isTextField(field)) throw new GuideMismatch('「問題の名前」が文の欄ではありません。')
      await ctx.say(1, field)
      await ctx.type(field, UMBRELLA_NAME)
      const create = findByRole(doc, 'button', '作る')
      if (create === null) throw new GuideMismatch('「作る」が画面に出ませんでした。')
      await ctx.say(2, create)
      await ctx.press(create)
      await waitFor(
        () => openedProblem(doc) !== null && nextQuestionId(doc),
        signal,
        '作った問題の画面',
      )
      // 後の手順は, この問題の画面を開いているときだけ答えを入れる
      ctx.memo.problem = openedProblem(doc)
    },
  },
]

/** 1〜4 の節に答える. 答えの保存と直し方も, この中の文で出す */
const FIRST_SECTIONS: readonly GuidePart[] = [
  {
    lines: [
      '1 の節「課題」に答えます。',
      '最初の問いで、課題の種類を選びます。',
      '付録の答えを、問いの順に入れます。',
      '文と数の答えは、入れた後に「確定」を押します。',
      '「確定」を押すと、答えが保存されます。',
      '選択肢は、選んだときに保存されます。',
      '答えた問いは、題と答えを並べた 1 行に畳まれます。',
    ],
    target: (doc) => {
      const id = nextQuestionId(doc)
      return id === null ? null : questionField(id, doc)
    },
    run: onlyOwnProblem(async (ctx) => {
      ctx.cue(6)
      await answerSection(ctx, 1)
    }),
  },
  {
    lines: [
      '2 の節「解けたと言える指標」に答えます。',
      '指標の単位は「調整する」の欄にあります。',
      '欄を開いて、単位を入れます。',
    ],
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem(async (ctx) => {
      ctx.cue(1)
      await answerSection(ctx, 2)
      // 単位が入っていれば, 入れる文を出さず, 欄も開かない (区切りの途中から続けたときに, 起きていない操作を
      // 語らないため)
      if ((await adjustedLeft(ctx, ['issue.kpi.unit'])).length === 0) return
      await ctx.say(2, findByRole(ctx.doc, 'button', /^調整する/))
      await answerAdjusted(ctx, 'issue.kpi.unit')
    }),
  },
  {
    lines: [
      '3 の節「課題の分解」に答えます。',
      '要因と施策を 1 行書きます。',
      '「機械学習で手伝う」にチェックを入れます。',
      '最後に「保存」を押します。',
    ],
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem(async (ctx) => {
      ctx.cue(3)
      await answerSection(ctx, 3)
    }),
  },
  {
    lines: [
      '4 の節「決めること」に答えます。',
      '何を、誰が、いつ決めるかを入れます。',
      'いつ決めるかは、結論を左右します。',
      '答えを直すときは、畳んだ行を押して開きます。',
      '選択肢の問いは、そのまま選び直します。',
      '文と数の問いは「修正」で書き直し、「確定」を押します。',
      '答えたばかりの問いは、次に答えるまで開いています。',
      '全て答えた節を開くと、畳まずに全部出ます。',
    ],
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem(async (ctx) => {
      ctx.cue(2)
      await answerSection(ctx, 4)
    }),
  },
]

/** 機械学習を使うと答える */
const USE_ML: readonly GuidePart[] = [
  {
    lines: [
      '5 の節「作るもの」を開きます。',
      '「機械学習を使いますか」に答えます。',
      '「はい」を選びます。',
      '機械学習を使うと答えました。',
    ],
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem(async (ctx) => {
      await openSection(ctx, 5)
      // 「機械学習を使いますか」が次に答える問いのときだけ, 答える文を出す. 答えてあれば最後の文へ飛ぶ
      // (起きていない操作を語らないため)
      if (nextQuestionId(ctx.doc) === 'ml.use') {
        await ctx.say(1, questionField('ml.use', ctx.doc))
        ctx.cue(2)
      } else ctx.jump(3)
      await answerSection(ctx, 5, typeId(0))
    }),
  },
]

/** 1 段目の型を選ぶ */
const FIRST_TYPE: readonly GuidePart[] = [
  {
    lines: [
      '1 段目の型を選びます。',
      '「時系列予測」を押します。',
      '役割から問題の種類までが、まとめて入りました。',
    ],
    target: (doc) => buttonNear(doc, typeId(0), /^時系列予測/),
    run: onlyOwnProblem((ctx) => pressPartType(ctx, 0, /^時系列予測/)),
  },
]

/** 10 年分のデータを入れる. 2 段目の境目は 1 段目の出力から選ぶので, 1 段目の残りの問いもここで答える */
const FIRST_DATA: readonly GuidePart[] = [
  {
    lines: ['「何を出させますか」に答えます。', '1 段目で予測する値を入れます。'],
    target: (doc) => questionField('ml.parts.0.what', doc),
    run: onlyOwnProblem(async (ctx) => {
      // 次に答える問いが「何を出させますか」のときだけ文を出す (使う人が先に進めていたら語らないため)
      if (nextQuestionId(ctx.doc) === 'ml.parts.0.what')
        await ctx.say(1, questionField('ml.parts.0.what', ctx.doc))
      await answerSection(ctx, 5, 'data.source')
    }),
  },
  {
    lines: [
      '次は「手元のデータはどこにありますか」です。',
      '「データを入れる」を押します。',
      'ファイルを選ぶダイアログが開きます。',
      'ファイルはあなたが選びます。',
    ],
    target: (doc) => buttonNear(doc, 'data.source', 'データを入れる'),
    run: onlyOwnProblem((ctx) => pickData(ctx, 0, PICK_TEXTS[0], { open: 1, opened: 2, own: 3 })),
  },
  {
    lines: [
      '「読み方を決める」のダイアログで入れます。',
      '列の名前を 2 章の名前に替えます。',
      '降水量から、作る列 umbrella を足します。',
      '降水量が 1 mm 以上の日を 1 にする列です。',
      '「この読み方で読む」を押します。',
    ],
    // 最初に入れるのは列の名前なので, 最初の列の名前の欄を光らせる (ダイアログを一度下までスクロールしないため)
    target: (doc) => {
      const dialog = namedDialog(doc, SHAPE)
      if (dialog === null) return null
      return shapeNameField(dialog) ?? findByRole(dialog, 'button', 'この読み方で読む')
    },
    firstTarget: shapeFirst,
    run: onlyOwnProblem((ctx) => fillShape(ctx, 0, { names: 1, derive: 2, rule: 3, read: 4 })),
  },
  {
    lines: [
      '1 段目の残りの問いに答えます。',
      '問いは、目的変数、時刻の列、何期先などです。',
      '比べる相手なども、ここで入れます。',
      '目的変数、何期先、比べる相手は、結論を左右します。',
      '列を選ぶ問いは、選んでから「選び終えた」を押します。',
      '1 段目の残りの問いに答えました。',
    ],
    target: (doc) => {
      const id = nextQuestionId(doc)
      return id === null ? null : questionField(id, doc)
    },
    run: onlyOwnProblem(async (ctx) => {
      ctx.cue(4)
      await answerSection(ctx, 5)
    }),
  },
]

/** 2 段目「傘」を足す */
const SECOND_PART: readonly GuidePart[] = [
  {
    lines: [
      '「調整する」の欄を開きます。',
      `「足す段の名前」に「${SECOND_PART_NAME}」と入れます。`,
      '「段を足す」を押します。',
    ],
    target: (doc) => findByRole(doc, 'button', /^調整する/),
    // 「調整する」の欄が開いていれば, 最初に入れるのは「足す段の名前」
    firstTarget: (doc) =>
      findByRole(doc, 'textbox', '足す段の名前') ?? findByRole(doc, 'button', /^調整する/),
    run: onlyOwnProblem(async (ctx) => {
      const { doc, signal } = ctx
      const added = () => (nextQuestionId(doc) ?? '').startsWith('ml.parts.1.')
      if (added()) return
      if (findByRole(doc, 'textbox', '足す段の名前') === null) {
        const fold = findByRole(doc, 'button', /^調整する/)
        if (fold === null) throw new GuideMismatch('「調整する」の欄が画面に出ませんでした。')
        if (fold.getAttribute('aria-expanded') !== 'true') await ctx.press(fold)
      }
      const field = await waitFor(
        () => findByRole(doc, 'textbox', '足す段の名前'),
        signal,
        '「足す段の名前」の欄',
      )
      if (!isTextField(field)) throw new GuideMismatch('「足す段の名前」が文の欄ではありません。')
      await ctx.say(1, field)
      await ctx.type(field, SECOND_PART_NAME)
      const add = nearestByRole(field, 'button', '段を足す')
      if (add === null) throw new GuideMismatch('「段を足す」が画面に出ませんでした。')
      await ctx.say(2, add)
      await ctx.press(add)
      await waitFor(added, signal, '2 段目の問い')
    }),
  },
  {
    lines: [
      '2 段目の最初の問いに答えます。',
      '「前の段の出力のどれを、この段の入力に使いますか」です。',
      '1 段目の出力を 3 つ使います。',
      'temp_mean、humidity、pressure です。',
      'それぞれ同じ名前の列に入れて、保存します。',
      'どの出力を使うかも、結論を左右します。',
    ],
    target: (doc) => {
      const id = nextQuestionId(doc)
      return id === null ? null : (questionField(id, doc) ?? doc.getElementById(`t-${id}`))
    },
    run: onlyOwnProblem(async (ctx) => {
      ctx.cue(4)
      await answerSection(ctx, 5, typeId(1))
    }),
  },
  {
    lines: [
      '2 段目の型を選びます。',
      '「クラス分類」を押します。',
      '1 段目と同じく、問題の種類までがまとめて入りました。',
    ],
    target: (doc) => buttonNear(doc, typeId(1), /^クラス分類/),
    run: onlyOwnProblem((ctx) => pressPartType(ctx, 1, /^クラス分類/)),
  },
  {
    lines: ['2 段目の「何を出させますか」に答えます。'],
    target: (doc) => questionField('ml.parts.1.what', doc),
    run: onlyOwnProblem((ctx) => answerSection(ctx, 5, sourceId(1))),
  },
  {
    lines: [
      '2 段目の「データを入れる」を押します。',
      'ファイルを選ぶダイアログが開きます。',
      'ファイルはあなたが選びます。',
    ],
    target: (doc) => buttonNear(doc, sourceId(1), 'データを入れる'),
    run: onlyOwnProblem((ctx) => pickData(ctx, 1, PICK_TEXTS[1], { open: 0, opened: 1, own: 2 })),
  },
  {
    lines: [
      '「読み方を決める」には 1 段目の読み方が入っています。',
      '同じ形かを確認します。',
      '「この読み方で読む」を押します。',
    ],
    target: (doc) => {
      const dialog = namedDialog(doc, SHAPE)
      return dialog === null ? null : findByRole(dialog, 'button', 'この読み方で読む')
    },
    firstTarget: shapeFirst,
    run: onlyOwnProblem((ctx) => fillShape(ctx, 1, { names: 1, read: 2 })),
  },
  {
    lines: [
      '2 段目の残りの問いに答えます。',
      '目的変数と陽性クラスを入れます。',
      '時刻の列と比べる相手も入れます。',
      '2 段目の残りの問いに答えました。',
    ],
    target: (doc) => {
      const id = nextQuestionId(doc)
      return id === null ? null : questionField(id, doc)
    },
    run: onlyOwnProblem(async (ctx) => {
      ctx.cue(2)
      await answerSection(ctx, 5)
    }),
  },
]

/** 6〜9 の節に答える. 結論を左右する問いの注意も, この中の文で出す */
const LATER_SECTIONS: readonly GuidePart[] = [
  {
    lines: [
      '6〜9 の節には、結論を左右する問いがあります。',
      '自分の課題では、よく考えて答えます。',
      '6 の節に進みます。',
      '予測の時点で分かっている列を選びます。',
      '分からない列も選びます。',
      '何を使えるかも、結論を左右します。',
      '段ごとに選び、「選び終えた」を押します。',
    ],
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem(async (ctx) => {
      ctx.cue(6)
      await answerSection(ctx, 6)
    }),
  },
  {
    lines: [
      '7 の節に進みます。',
      '1 段目の比べる相手を入れます。',
      '最終の答えを決める段を選びます。',
      '損得を入れます。',
      '損得は、結論を左右します。',
      '行動の言い表し方は「調整する」の欄で入れます。',
      '損得の根拠は「調整する」の欄で入れます。',
    ],
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem(async (ctx) => {
      ctx.cue(4)
      await answerSection(ctx, 7)
      // 入っている欄の文は出さない (区切りの途中から続けたときに, 起きていない操作を語らないため). 根拠だけが
      // 残っていれば, 言い表し方の文を飛ばす
      const left = await adjustedLeft(
        ctx,
        LATER_ADJUSTED.map(([id]) => id),
      )
      const fold = () => findByRole(ctx.doc, 'button', /^調整する/)
      if (left.some((id) => id.startsWith('action.terms.'))) await ctx.say(5, fold())
      else if (left.length > 0) ctx.jump(6)
      for (const id of left) {
        if (id === 'action.basis') await ctx.say(6, questionField(id, ctx.doc) ?? fold())
        await answerAdjusted(ctx, id)
      }
    }),
  },
  {
    lines: [
      '8 の節に進みます。',
      '段ごとに、最も良いモデルを選ぶ指標を選びます。',
      '何で選ぶかも、結論を左右します。',
    ],
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem(async (ctx) => {
      ctx.cue(2)
      await answerSection(ctx, 8)
    }),
  },
  {
    lines: ['9 の節に進みます。', 'どうなれば成功かを入れます。', '6〜9 の節に答えました。'],
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem(async (ctx) => {
      ctx.cue(1)
      await answerSection(ctx, 9)
    }),
  },
]

/** 1 段目を書き出す */
const FIRST_EXPORT: readonly GuidePart[] = [
  {
    lines: [
      '5 の節を開きます。',
      '節の頭の「段」の欄を見ます。',
      '1 段目の行の「書き出す」を押します。',
    ],
    target: (doc) => exportButton(doc, '1 段目'),
    // 9 の節を終えた所から始まるので, 最初に押すのは 5 の節を開くボタン (target の行は 5 の節を開くまで出ない)
    firstTarget: (doc) => exportButton(doc, '1 段目') ?? sectionEntry(doc, 5),
    run: onlyOwnProblem((ctx) => openExport(ctx, '1 段目', { region: 1, press: 2 })),
  },
  {
    lines: [
      '1 段目の学習のプロジェクトを書き出します。',
      '「書き出して次の段階へ」を押します。',
      '書き出すと、データの分析の段階へ移ります。',
    ],
    target: (doc) => {
      const dialog = namedDialog(doc, EXPORT)
      return dialog === null ? null : findByRole(dialog, 'button', /書き出して次の段階へ$/)
    },
    firstTarget: exportFirst,
    run: (ctx) => exportAndGo(ctx, { press: 1, after: 2 }),
  },
]

/** 2 段目も書き出す */
const SECOND_EXPORT: readonly GuidePart[] = [
  {
    lines: [
      '次は 2 段目を書き出します。',
      '問題の設定の段階へ戻ります。',
      '上部のバーの段階の並びを使います。',
      '「問題の設定」を押します。',
    ],
    target: stageLink,
    run: async (ctx) => {
      const { doc, signal } = ctx
      if (onOwnProblem(ctx)) return
      const link = stageLink(doc)
      if (link === null)
        throw new GuideMismatch('段階の並びの「問題の設定」が画面に出ませんでした。')
      await ctx.say(3, link)
      await ctx.press(link)
      await waitFor(
        () => onOwnProblem(ctx) && doc.querySelector('nav[aria-label="問いの節"]'),
        signal,
        '問題の設定の段階',
      )
    },
  },
  {
    lines: [
      '5 の節を開きます。',
      '節の頭の「段」の欄を見ます。',
      `2 段目「${SECOND_PART_NAME}」の行の「書き出す」を押します。`,
    ],
    target: (doc) => exportButton(doc, '2 段目'),
    // 問題の設定の段階へ戻った所から始まるので, 最初に押すのは 5 の節を開くボタン (1 段目と同じ)
    firstTarget: (doc) => exportButton(doc, '2 段目') ?? sectionEntry(doc, 5),
    run: onlyOwnProblem((ctx) => openExport(ctx, '2 段目', { region: 1, press: 2 })),
  },
  {
    // 1 段目と同じく, 押した後も合う文で終える (「次へ」を待つ間に, 移った後の画面で押す文がもう一度出ないため)
    lines: [
      '2 段目の学習のプロジェクトを書き出します。',
      '「書き出して次の段階へ」を押します。',
      '書き出すと、データの分析の段階へ移ります。',
    ],
    target: (doc) => {
      const dialog = namedDialog(doc, EXPORT)
      return dialog === null ? null : findByRole(dialog, 'button', /書き出して次の段階へ$/)
    },
    firstTarget: exportFirst,
    run: (ctx) => exportAndGo(ctx, { press: 1, after: 2 }),
  },
]

/**
 * 3 章の手順の中の区切り. 欄の手順の見出し 1 つが, 区切りの 1 つの組に当たる (単体テストで区切りごとに
 * 確かめるため)
 */
export const CHAPTER3_PARTS: readonly (readonly GuidePart[])[] = [
  CREATE,
  FIRST_SECTIONS,
  USE_ML,
  FIRST_TYPE,
  FIRST_DATA,
  SECOND_PART,
  LATER_SECTIONS,
  FIRST_EXPORT,
  SECOND_EXPORT,
]

/**
 * 3 章の台本. 欄の手順の見出し 1 つに 1 つの手順を当て (1 回の「次へ」で見出し 1 つが流れる), 最後に止まる
 * 手順を置く. 見出しと「次へ」の区切りを合わせ, 案内が見出しを行ったり来たりしないようにするため
 */
export const CHAPTER3_GUIDE: readonly GuideStep[] = [
  ...CHAPTER3_PARTS.map((parts, panelStep) => joinParts(parts, panelStep)),
  {
    panelStep: 8,
    lines: [
      '3 章の案内はここまでです。',
      '2 つの段の学習のプロジェクトを書き出しました。',
      'データの分析の段階へ移りました。',
      '欄の「次の章」で 4 章へ進んでください。',
      '「画面で案内する」を押すと、続きも案内します。',
    ],
    target: () => null,
    // 画面を操作しない手順なので, 文を全て順に出す (何も操作しなかった手順は最後の文だけを出すため)
    run: (ctx) => ctx.say(4),
    handOff: true,
  },
]

/** 開いている画面の URL で選んでいる問題 (検索の引数 `project`. 無ければ null) */
export function openedProject(doc: Document): string | null {
  return new URLSearchParams(doc.location?.search ?? '').get('project')
}

/** 開いている画面の経路が re に合うか */
function onPath(doc: Document, re: RegExp): boolean {
  return re.test(doc.location?.pathname ?? '')
}

/** データの分析の段階のデータの画面 (`/data/sources/<識別子>`) */
const DATA_SOURCE = /^\/data\/sources\/[^/]+/
/** モデルの作成・選定の段階 */
const MODEL_STAGE = /^\/model(\/|$)/
/** 学習・評価の段階 */
const TRAIN_STAGE = /^\/train(\/|$)/
/** 学習・評価の段階の学習を起動する画面 */
const LAUNCH = /^\/train\/projects\/[^/]+\/launch/
/** 学習・評価の段階の学習のプロジェクトの画面 (実験の一覧) */
const PROJECT_PAGE = /^\/train\/projects\/[^/]+\/?$/

/** 学習のプロジェクトの画面にある「学習を起動」のリンク (その画面でなければ null) */
export function launchLink(doc: Document): HTMLElement | null {
  return onPath(doc, PROJECT_PAGE) ? findByRole(doc, 'link', '学習を起動') : null
}

/** 学習・評価の段階のジョブの画面 */
const JOB = /^\/train\/jobs\/[^/]+/
/** 学習・評価の段階の実験の画面 */
const RUN = /^\/train\/projects\/[^/]+\/runs\/[^/]+/

/** モデルの作成・選定の段階で開くダイアログ */
const MODEL_DIALOG = 'データセットと学習のプロジェクト'
/** データの分析の段階の, 学習のプロジェクトへ書き出す欄 */
const DATASET_EXPORT = '学習のプロジェクトへ書き出す'
/**
 * 書き出している間の「学習のプロジェクトへ書き出す」の名前 (ML-Fathom が画面に出す名前の写し. e2e の通しでは確かめ
 * られない所で使うので, scripts/check_names.py の SCREEN_OWNERS が, 持ち主の画面のファイルに同じ名前があることを
 * 確かめる)
 */
const EXPORTING_DATASET = '書き出し中…'

/** 上部のバーの「段」の欄で選んでいる段の順 (0 から. 段の欄が無ければ 0) */
function currentPart(doc: Document): number {
  const select = findByRole(doc, 'combobox', '段')
  return select instanceof HTMLSelectElement ? Math.max(select.selectedIndex, 0) : 0
}

/**
 * 次にすることのバーの, 段 part (0 から) のデータの分析の段階への行き先のボタン (無ければ null). 書き出した直後は
 * バーが書き出す前の進みのまま (問題の設定の段階へ「書き出し直す」を勧める) のことがあるので, 行き先が
 * データの分析の段階のものだけを使う (前の進みのボタンを押して問題の設定の段階へ戻らないため)
 */
function barLink(doc: Document, part: number): HTMLElement | null {
  const bar = findRegion(doc, '次にすること')
  const link = bar === null ? null : findByRole(bar, 'link', new RegExp(`^${part + 1} 段目`))
  return link !== null && /^\/data(\/|\?|$)/.test(link.getAttribute('href') ?? '') ? link : null
}

/** 欄の中の状態の文 (role="status") が text を含むか */
function statusSays(root: ParentNode | null, text: string): boolean {
  if (root === null) return false
  return Array.from(root.querySelectorAll('[role="status"]')).some((item) =>
    (item.textContent ?? '').includes(text),
  )
}

/** モデルの作成・選定の段階のダイアログの中の, 名前の合う枠 (無ければ null) */
function modelRegion(doc: Document, name: string): HTMLElement | null {
  const dialog = namedDialog(doc, MODEL_DIALOG)
  return dialog === null ? null : findRegion(dialog, name)
}

/** 学習のジョブの状態の表示 (「状態: 完了」など. ジョブの画面でなければ null) */
function jobStatus(doc: Document): HTMLElement | null {
  if (!onPath(doc, JOB)) return null
  const main = doc.querySelector('#stage main') ?? doc
  return findByRole(main, 'img', /^状態: /)
}

/**
 * 学習を待つ間に光らせる, ジョブの欄の枠 (状態の表示を含む section. 無ければ状態の表示). 状態の表示だけを
 * 光らせると, 吹き出しが右に出て, 止めるボタンと進み具合の行を覆うため
 */
function jobCard(doc: Document): HTMLElement | null {
  const status = jobStatus(doc)
  return status?.closest<HTMLElement>('section') ?? status
}

/** 学習が終わった (完了, 失敗, 中断) ときの状態の表示の名前 */
const SETTLED = /^状態: (完了|失敗|中断)$/

/** 実験の画面で, 学習の結果を待たずに出る欄の見出し. 判定のカードより下にある */
const RUN_SUMMARY = '要点'

/**
 * 実験の画面の判定のカード (まだ出ていなければ null). 判定の見出しの文は ML-Quest が持ち, 結果で変わるので,
 * 文では探さない. 実験の画面で, 見出し (h2) を名前にした一番上の枠を判定のカードとする. 判定は学習の結果が届いて
 * から「要点」の上に出るので, 一番上が「要点」の間は, まだ出ていない
 */
export function verdictCard(doc: Document): HTMLElement | null {
  if (!onPath(doc, RUN)) return null
  const stage = doc.getElementById('stage') ?? doc.body
  for (const section of Array.from(
    stage.querySelectorAll<HTMLElement>('section[aria-labelledby]'),
  )) {
    const heading = doc.getElementById(section.getAttribute('aria-labelledby') ?? '')
    if (heading?.tagName !== 'H2' || !isVisible(section)) continue
    return heading.textContent?.trim() === RUN_SUMMARY ? null : section
  }
  return null
}

/** 上部のバーの問題の欄で選んでいる問題の名前 (読み込み中や問題が無ければ null) */
function problemName(doc: Document): string | null {
  const select = findByRole(doc, 'combobox', '問題')
  if (!(select instanceof HTMLSelectElement)) return null
  const option = select.selectedOptions[0]
  if (option === undefined || option.value !== openedProject(doc)) return null
  const name = (option.textContent ?? '').trim()
  return name === '' || name === '読み込み中' ? null : name
}

/** 段の欄が, 傘の課題の 2 つの段 (2 段目が SECOND_PART_NAME) か */
function umbrellaParts(select: HTMLSelectElement): boolean {
  return select.options.length === 2 && select.options[1]?.value === SECOND_PART_NAME
}

/** 上部のバーの段の欄 (無ければ null) */
function partSelect(doc: Document): HTMLSelectElement | null {
  const select = findByRole(doc, 'combobox', '段')
  return select instanceof HTMLSelectElement ? select : null
}

/** 傘の課題でない問題で 4 章から 6 章の案内を始めたときの文 */
const NOT_UMBRELLA =
  'この章の案内は、3 章で作った傘の課題の問題で使えます。自分の課題では、欄の手順で進めてください。'

/**
 * 開いている問題が傘の課題の問題かを見る. 名前が UMBRELLA_NAME で始まり, 段が 2 つ (2 段目が
 * SECOND_PART_NAME) のときだけ傘の問題とする. 違えば理由を出して止める
 */
async function requireUmbrella(ctx: GuideContext): Promise<void> {
  const { doc, signal } = ctx
  const name = await waitFor(() => problemName(doc), signal, '問題の名前', 20_000)
  if (!name.startsWith(UMBRELLA_NAME)) throw new GuideMismatch(NOT_UMBRELLA)
  // 段の欄は問題を読んだ後に出る. 出なければ段の無い問題なので, 傘の問題ではない
  const parts = await waitFor(() => partSelect(doc), signal, '段の欄', 20_000, NOT_UMBRELLA)
  if (!umbrellaParts(parts)) throw new GuideMismatch(NOT_UMBRELLA)
}

/**
 * 4 章から 6 章の手順を, 案内を始めたときに開いていた傘の課題の問題でだけ動かす. 4 章はモデルの定義を保存して
 * 学習を始め, 5 章は推論し, 6 章は読み方を変えて学習し直すので, 使う人の自分の課題の問題には触らない. 再読み込み
 * した後も傘の問題を開けば続けられるよう, 問題は URL で開いている物を使う. 途中で別の問題へ移っていたら止める
 */
function onlyStartedProblem(run: (ctx: GuideContext) => Promise<void>) {
  return async (ctx: GuideContext): Promise<void> => {
    // 問題の設定の段階の画面は, 問題を URL の経路で開く (6 章は問題の設定の段階へ戻るため)
    const opened = openedProject(ctx.doc) ?? openedProblem(ctx.doc)
    if (ctx.memo.problem === null) {
      if (opened === null)
        throw new GuideMismatch(
          '問題が開いていません。3 章で書き出した問題を開いてから、もう一度「画面で案内する」を押してください。',
        )
      await requireUmbrella(ctx)
      ctx.memo.problem = opened
    }
    if (opened !== ctx.memo.problem)
      throw new GuideMismatch(
        '案内を始めた問題が開いていません。「案内をやめる」を押して、その問題を開いてから始めてください。',
      )
    await run(ctx)
  }
}

/**
 * 段 part のデータの分析の画面を開く所で, 手順の文を出す位置 (バーのボタンを押す前, 押した後, 開いた後.
 * 既に開いていれば, 開いた後の文だけを出す)
 */
interface PartDataLines {
  press: number
  after?: number
  opened: number
}

/** 段 part のデータの分析の画面を, 次にすることのバーのボタンで開く */
async function openPartData(ctx: GuideContext, part: number, lines?: PartDataLines): Promise<void> {
  const { doc, signal } = ctx
  const onData = () => onPath(doc, DATA_SOURCE) && currentPart(doc) === part
  const opened = () => onData() && findRegion(doc, DATASET_EXPORT)
  // データの分析の段階は, 開いた直後に問題から始めたデータの画面へ自分で移ることがある. その段のデータの
  // 画面になるか, バーにその段のボタンが出るのを待つ
  const link = await waitFor(
    () => (onData() ? 'here' : barLink(doc, part)),
    signal,
    `${part + 1} 段目のボタン`,
    60_000,
    `次にすることのバーに、${part + 1} 段目のボタンが出ていません。`,
  )
  if (link !== 'here') {
    if (lines) await ctx.say(lines.press, link)
    await ctx.press(link)
    if (lines?.after !== undefined) ctx.cue(lines.after)
  }
  // 書き出す欄は下書きを読んだ後に出る
  const region = await waitFor(
    opened,
    signal,
    `${part + 1} 段目のデータの画面`,
    60_000,
    `${part + 1} 段目のデータの画面が開きませんでした。`,
  )
  // 既に開いていたときは, バーを押す文を出さずに, 開いた画面の文だけを出す (起きていない操作を語らないため).
  // 文は次の手順で最初に押す「学習のプロジェクトへ書き出す」の近くに出す (バーを押したときと同じく, 「次へ」を
  // 待つ間にそこを光らせるため)
  if (lines && link === 'here') {
    ctx.jump(lines.opened)
    await ctx.say(lines.opened, findByRole(region, 'button', DATASET_EXPORT) ?? region)
  }
}

/** 書き出す所で, 手順の文を出す位置 (食い違いを見る, 食い違いが無いと出た, 欄, 押す, 押した後) */
interface ExportLines {
  check: number
  clean: number
  region: number
  press: number
  after: number
}

/**
 * 下書きが問題と食い違っていないことを見てから, 「学習のプロジェクトへ書き出す」を押す. 食い違っていたら,
 * 直すかは使う人が決めるので止める. lines を渡すと, 食い違いを見る所, 書き出す欄, 押す所の文を出す
 */
async function exportDataset(ctx: GuideContext, lines?: ExportLines): Promise<void> {
  const { doc, signal } = ctx
  // 書き出して先の段階へ移った後なら済み
  if (onPath(doc, MODEL_STAGE) || onPath(doc, /^\/train(\/|$)/)) return
  const region = await waitFor(() => findRegion(doc, DATASET_EXPORT), signal, '書き出す欄')
  if (statusSays(region, '書き出しました')) return
  const written = () => statusSays(findRegion(doc, DATASET_EXPORT), '書き出しました')
  const overwrite = () => {
    const dialog = namedDialog(doc, DATASET_EXPORT)
    return dialog === null ? null : findByRole(dialog, 'button', OVERWRITE_DATASET)
  }
  // 「次へ」を待つ間に光らせたボタンを使う人が押していれば (書き出している途中か, 上書きを聞かれている),
  // 押し直さずに続きを待つ
  const exporting = () => {
    const now = findRegion(doc, DATASET_EXPORT)
    return now !== null && findByRole(now, 'button', EXPORTING_DATASET) !== null
  }
  if (!exporting() && overwrite() === null) {
    if (lines) ctx.cue(lines.check)
    const clean = await waitFor(
      () => findText(doc, '問題との食い違いはありません。'),
      signal,
      '食い違いの確認',
      30_000,
      '下書きが問題の設定の答えと食い違っています。画面の注意を読み、直すか、案内をやめて欄の手順で進めてください。',
    )
    if (lines) await ctx.say(lines.clean, clean)
    // 食い違いの確認を待つ間に書き出す欄が描き直されることがあるので, 欄から探し直す
    const button = await waitFor(
      () => {
        const now = findRegion(doc, DATASET_EXPORT)
        return now === null ? null : findByRole(now, 'button', DATASET_EXPORT)
      },
      signal,
      `「${DATASET_EXPORT}」`,
    )
    if (lines) {
      await ctx.say(lines.region, findRegion(doc, SAVE_AND_EXPORT) ?? button)
      await ctx.say(lines.press, button)
    }
    await ctx.press(button)
    if (lines) ctx.cue(lines.after)
  } else if (lines) {
    // 使う人が押していたので, 案内が押す所までの文は飛ばす (上書きを待つときも, 待った後に起きていない操作を
    // 語らないため)
    ctx.jump(lines.after)
  }
  const failed = '学習のプロジェクトへの書き出しが終わりませんでした。画面の文を読んでください。'
  const first = await waitFor(
    () => (written() ? 'written' : overwrite()),
    signal,
    '書き出し',
    60_000,
    failed,
  )
  if (first === 'written') return
  // 前に書き出したデータセットがある. 上書きするかは使う人が決めるので, ボタンを光らせて待つ
  await ctx.waitUser(
    overwrite,
    OVERWRITE_DATASET_TEXTS,
    () => written() || namedDialog(doc, DATASET_EXPORT) === null,
  )
  await waitFor(written, signal, '書き出し', 60_000, failed)
}

/** データの分析の段階で, 前に書き出したデータセットを上書きするボタン */
const OVERWRITE_DATASET = '上書きして書き出す'

/** データの分析の段階の, 学習のプロジェクトへ書き出す欄を含む欄 */
const SAVE_AND_EXPORT = '保存と書き出し'

/**
 * 前に書き出したデータセットを上書きするかを使う人が決めるのを待つ間の吹き出しの文. 最後の文は待つ間ずっと
 * 出しておくので, 押すボタンの名前を入れる
 */
export const OVERWRITE_DATASET_TEXTS = [
  '前に書き出したデータセットがあります。',
  '上書きしてよいかは、あなたが決めます。',
  `「${OVERWRITE_DATASET}」を押すと、案内が続きます。`,
] as const

/** データの分析の段階からモデルの作成・選定の段階へ移るボタン */
const TO_MODEL = 'モデルの作成・選定の段階へ'
/** モデルの作成・選定の段階で学習のプロジェクトのダイアログを開くボタン */
const OPEN_MODEL_DIALOG = MODEL_DIALOG

/**
 * モデルの作成・選定の段階へ移る所. 書き出した後は「モデルの作成・選定の段階へ」が出る. 前にモデルを
 * 保存した問題では次の段階が先へ進み, このボタンが出ないので, 段階の並びの「モデルの作成・選定」を使う
 * (書き出し直したデータセットから入力と出力を作り直すため)
 */
export function modelEntry(doc: Document): HTMLElement | null {
  const button = findByRole(doc, 'button', TO_MODEL)
  if (button !== null) return button
  // 書き出した後なら, 次にすることのバーが何を勧めていても (前に学習を登録した問題では推論などを勧める)
  // 段階の並びから移る. 段階の並びのリンクは段階の状態に関わらず出る
  if (!statusSays(findRegion(doc, DATASET_EXPORT), '書き出しました')) return null
  const nav = doc.querySelector('nav[aria-label="段階"]')
  return nav === null ? null : findByRole(nav, 'link', /^モデルの作成・選定/)
}

/** 要素が上部のバーの段階の並びの中にあるか (次の段階のボタンでなく, 段階の並びから移るときの文を出すため) */
function inStageNav(element: Element): boolean {
  return element.closest('nav[aria-label="段階"]') !== null
}

/**
 * モデルの作成・選定の段階へ移る所で, 手順の文を出す位置 (次の段階のボタンを押す, そのボタンが無い, 段階の並びを
 * 押す, ダイアログを開くボタンを押す, ダイアログが開いた). 起きる所の文だけを出す
 */
interface ModelLines {
  press: number
  missing: number
  nav: number
  open: number
  opened: number
}

/** モデルの作成・選定の段階へ移り, 学習のプロジェクトのダイアログが開くのを待つ */
async function goModel(ctx: GuideContext, lines?: ModelLines): Promise<void> {
  const { doc, signal } = ctx
  if (namedDialog(doc, MODEL_DIALOG) !== null || onPath(doc, /^\/train(\/|$)/)) return
  // 段階の並びから移るときの文 (次の段階のボタンを押す文を飛ばし, ボタンが無いことから出す)
  const sayNav = async (link: Element) => {
    if (!lines) return
    ctx.jump(lines.missing)
    await ctx.say(lines.nav, link)
  }
  if (!onPath(doc, MODEL_STAGE)) {
    const entry = await waitFor(
      () => modelEntry(doc),
      signal,
      `「${TO_MODEL}」`,
      30_000,
      `「${TO_MODEL}」が画面に出ませんでした。`,
    )
    if (inStageNav(entry)) await sayNav(entry)
    else if (lines) await ctx.say(lines.press, entry)
    await ctx.press(entry)
    // 次の段階のボタンの行き先は ML-Studio が進みを読み直すたびに替わる. 見つけてから押すまでに行き先が
    // 学習・評価の段階になって (前にモデルを保存した問題) そちらへ移ったときは, 段階の並びから移り直す
    const landed = await waitFor(
      () => (onPath(doc, MODEL_STAGE) ? 'model' : onPath(doc, TRAIN_STAGE) ? 'train' : null),
      signal,
      'モデルの作成・選定の段階',
      30_000,
    )
    if (landed === 'train') {
      const nav = doc.querySelector('nav[aria-label="段階"]')
      const link = nav === null ? null : findByRole(nav, 'link', /^モデルの作成・選定/)
      if (link === null)
        throw new GuideMismatch('段階の並びの「モデルの作成・選定」が画面に出ませんでした。')
      await sayNav(link)
      await ctx.press(link)
      await waitFor(() => onPath(doc, MODEL_STAGE), signal, 'モデルの作成・選定の段階', 30_000)
    }
  }
  // 段階の並びから移ったときはダイアログが自動では開かないので, 開くボタンを押す
  const opened = await waitFor(
    () =>
      namedDialog(doc, MODEL_DIALOG) ??
      (onPath(doc, MODEL_STAGE) ? findByRole(doc, 'button', OPEN_MODEL_DIALOG) : null),
    signal,
    `「${MODEL_DIALOG}」のダイアログ`,
    60_000,
  )
  if (opened instanceof HTMLDialogElement) {
    // 次の段階のボタンで移ると, ダイアログは自分で開く. 開くボタンを押す文を飛ばす
    if (lines) ctx.jump(lines.opened)
    return
  }
  if (lines) {
    ctx.jump(lines.open)
    await ctx.say(lines.open, opened)
  }
  await ctx.press(opened)
  await waitFor(
    () => namedDialog(doc, MODEL_DIALOG),
    signal,
    `「${MODEL_DIALOG}」のダイアログ`,
    30_000,
  )
}

/** ダイアログの中の名前の合うボタン (押せる物. 無ければ null) */
function dialogButton(doc: Document, name: string): HTMLButtonElement | null {
  const dialog = namedDialog(doc, MODEL_DIALOG)
  const button = dialog === null ? null : findByRole(dialog, 'button', name)
  return button instanceof HTMLButtonElement && !button.disabled ? button : null
}

/**
 * 学習のプロジェクトのダイアログで「入力と出力を作る」を押し, 入るのを待つ. madeLine を渡すと, 押した後に
 * 何を作っているかの文を出す. そのときは, 前の文を出し終えてもダイアログの準備 (保存先の確認とテンプレートの
 * 読み込み) が済んでいなければ, 待つ文 (SETTLE_TEXT) も出す
 */
async function makeInputs(ctx: GuideContext, madeLine?: number): Promise<void> {
  const { doc, signal } = ctx
  // 「入れました」が出ていても押し直す (押し直しても入力と出力を作り直すだけ). 段を替えても
  // ML-CreateArchitecture は編集中の定義と前の段の結果の文を残すので, 文だけを見ると 1 段目の入力と出力の
  // まま 2 段目を保存してしまうため
  if (onPath(doc, /^\/train(\/|$)/)) return
  await waitSettled(ctx, madeLine !== undefined)
  const button = await waitFor(
    () => dialogButton(doc, '入力と出力を作る'),
    signal,
    '「入力と出力を作る」',
  )
  // 定義を読み込んでいる間に押すと, ML-CreateArchitecture は何も入れずに押し直すよう返す. そのときは
  // 少し置いて押し直す (読み込みの終わりの合図は, 問題に記録した定義が無いときには出ないので待てない)
  let current = button
  for (let attempt = 0; ; attempt++) {
    // 押す前の文を覚え, 押した後に文が替わってから「入れました」が出たときだけ済みとみなす
    const made = statusChanged(
      () => modelRegion(doc, 'データセットから入力と出力を作る'),
      '入れました',
      () => dialogBusy(doc, '読んでいます…'),
    )
    await ctx.press(current)
    if (madeLine !== undefined) ctx.cue(madeLine)
    const pressed = Date.now()
    const result = await waitFor(
      () => (made() ? 'made' : Date.now() - pressed > 1_500 && pressAgain(doc) ? 'again' : null),
      signal,
      '入力と出力',
      30_000,
      '入力と出力を作れませんでした。',
    )
    if (result === 'made') return
    if (attempt >= INPUTS_RETRIES) throw new GuideMismatch('入力と出力を作れませんでした。')
    await sleep(1_000, signal)
    current = await waitFor(
      () => dialogButton(doc, '入力と出力を作る'),
      signal,
      '「入力と出力を作る」',
    )
  }
}

/** 「入力と出力を作る」を押し直す回数の上限 */
const INPUTS_RETRIES = 3

/**
 * 学習のプロジェクトのダイアログが, 開いた後の保存先の確認とテンプレートの読み込みを終えたか. 「この場所に保存」は
 * 保存先を確認した後にだけ出る. 保存の枠が無ければ待たない
 */
function dialogSettled(doc: Document): boolean {
  const place = modelRegion(doc, '学習のプロジェクトに保存')
  if (place === null) return true
  if (dialogBusy(doc, '確認しています…') || dialogBusy(doc, '開いています…')) return false
  return findByRole(place, 'button', 'この場所に保存') !== null
}

/** dialogSettled が続けて成り立てば済んだとみなす時間 (確認した結果とテンプレートの読み始めは別の描画で出るため) */
const SETTLE_HOLD = 300

/** 保存先の確認とテンプレートの読み込みを待つ上限 */
const SETTLE_LIMIT = 20_000

/**
 * 学習のプロジェクトのダイアログで, 準備 (保存先の確認とテンプレートの読み込み) を待つ間に出す吹き出しの文. 待ち終えた後も,
 * 「入力と出力を作る」を押して次の文を出すまで出しておくので, 押すことも書く
 */
export const SETTLE_TEXT = 'ダイアログの準備が済んだら、「入力と出力を作る」を押します。'

/**
 * 学習のプロジェクトのダイアログが, 開いた後の保存先の確認とテンプレートの読み込みを終えるまで待つ.
 * ML-CreateArchitecture は保存先を確認した後に役割に合うテンプレートを開いて定義を置き換えるので, その前に作った
 * 入力と出力は消える. 上限を過ぎたら待たずに進む (消えたときは saveModel が作り直す). asking を true にすると,
 * 前の文を出し終えても済んでいなければ, SETTLE_TEXT を保存の枠の近くに出して待つ (ctx.waitUser. 吹き出しの
 * 文を替えずに待つと, 止まったように見えるため). 前の文を出し終えるまでに済んでいれば出さない
 */
async function waitSettled(ctx: GuideContext, asking = false): Promise<void> {
  const { doc, signal } = ctx
  const end = Date.now() + SETTLE_LIMIT
  // 済んだ形が SETTLE_HOLD 続いたか (since は済んだ形を最初に見た時刻. 済んでいない形を見たら戻す)
  let since: number | null = null
  const settled = () => {
    if (!dialogSettled(doc)) {
      since = null
      return false
    }
    since ??= Date.now()
    return Date.now() - since >= SETTLE_HOLD
  }
  if (asking) {
    // waitUser が今の文を出し終えるのを待つ間も, 済んだ形が続いているかを見ておく (出し終えたときに済んで
    // いれば, 待つ文を出さないため)
    const timer = setInterval(settled, 100)
    try {
      await ctx.waitUser(
        (current) => modelRegion(current, '学習のプロジェクトに保存'),
        SETTLE_TEXT,
        () => Date.now() >= end || settled(),
      )
    } finally {
      clearInterval(timer)
    }
  }
  // 待つ文を出さないときと, 待ち終えた後に, 済んだ形が続くかを細かく見る (waitUser が済んだかを見る間は空く)
  while (Date.now() < end) {
    if (settled()) return
    await sleep(100, signal)
  }
}

/** 入力と出力を作る間に定義が変わり, 押し直すよう返されたか */
function pressAgain(doc: Document): boolean {
  return statusSays(
    modelRegion(doc, 'データセットから入力と出力を作る'),
    'もう一度「入力と出力を作る」を押してください',
  )
}

/** 学習のプロジェクトのダイアログに, 処理中の名前 name に替わったボタンがあるか */
function dialogBusy(doc: Document, name: string): boolean {
  const dialog = namedDialog(doc, MODEL_DIALOG)
  return dialog !== null && findByRole(dialog, 'button', name) !== null
}

/**
 * region の中の状態の文 (role="status") が, 今から替わった後に text を含んだか (作った時点の文を覚えておく).
 * 段を替えても前の段の「入れました」「に保存しました」が残るので, 文があるだけでは済みとみなさない. 押すと
 * 文はすぐに空に戻るので, 同じ文がもう一度出たときも, 空になったのを見ていれば替わったとみなす. 応答が速いと
 * 空になったのを見逃すので, busy (押したボタンが「読んでいます…」などに替わった) を見たときも替わったとみなす.
 * busy の間は前の文が残っていることがあるので, 済みとはみなさない (読み終わる前に次へ進まないため)
 */
export function statusChanged(
  region: () => ParentNode | null,
  text: string,
  busy?: () => boolean,
): () => boolean {
  const read = () =>
    Array.from(region()?.querySelectorAll('[role="status"]') ?? [])
      .map((item) => item.textContent ?? '')
      .join('\n')
  const before = read()
  let changed = false
  return () => {
    const now = read()
    const working = busy?.() === true
    if (now !== before || working) changed = true
    return changed && !working && now.includes(text)
  }
}

/** 保存を断った ML-CreateArchitecture の文 (データセットと形が合わないので, 入力と出力を作り直すよう返す) */
const REMAKE_BEFORE_SAVE = '「入力と出力を作る」で作り直してから保存してください'

/** データセットと形が合わないので「この場所に保存」を押せないときの文 */
const SAVE_BLOCKED = 'このまま保存すると学習が失敗します'

/** 定義がデータセットと形が合わず, 「この場所に保存」が押せない形になっているか */
function saveBlocked(doc: Document): boolean {
  return (modelRegion(doc, '学習のプロジェクトに保存')?.textContent ?? '').includes(SAVE_BLOCKED)
}

/**
 * 「この場所に保存」が, データセットと形が合わないので作り直すよう断られたか (作った時点で出ていた断りは,
 * 一度消えるまで数えない)
 */
function saveRefused(doc: Document): () => boolean {
  const asked = () =>
    (modelRegion(doc, '学習のプロジェクトに保存')?.textContent ?? '').includes(REMAKE_BEFORE_SAVE)
  let gone = !asked()
  return () => {
    const now = asked()
    if (!now) gone = true
    return gone && now
  }
}

/** モデルの定義を保存する所で, 手順の文を出す位置 (入力と出力を作り直す, 保存した) */
interface SaveLines {
  remake: number
  saved: number
}

/**
 * 学習のプロジェクトのダイアログで「この場所に保存」を押し, 保存されるのを待つ. データセットと形が合わないと
 * 断られたか, 形が合わないので押せない形になったら (押す前でも押した後でも), 入力と出力を作り直してから
 * 保存し直す (2 回まで). ML-CreateArchitecture は, 問題の定義や役割に合うテンプレートの読み込みが「入力と出力を作る」
 * の後に終わると, 編集中の定義と状態の文を前の物に戻すことがあり, 押した後の文だけでは見分けられないため.
 * lines を渡すと, 作り直す前に作り直す文を出す (作り直さなければ, その文は飛ばす)
 */
async function saveModel(ctx: GuideContext, lines?: SaveLines): Promise<void> {
  const { doc, signal } = ctx
  // 入力と出力を作り直す. 吹き出しの文と押す所を食い違わせないよう, 先に作り直す文を出す
  const makeAgain = async () => {
    if (lines)
      await ctx.say(
        lines.remake,
        dialogButton(doc, '入力と出力を作る') ??
          modelRegion(doc, 'データセットから入力と出力を作る'),
      )
    await makeInputs(ctx)
  }
  // 「に保存しました」が出ていても保存し直す (前の段の文が残るため. makeInputs と同じ)
  if (onPath(doc, /^\/train(\/|$)/)) return
  // 前に保存したモデルの定義を上書きするかを, 使う人が決めたか (押せない形になって作り直したときは, まだ
  // 決めていないので, 次も使う人に任せる)
  let decided = false
  for (let attempt = 0; ; attempt++) {
    // 定義が形の合わない物に戻ると, 「この場所に保存」は押せない形になる. 入力と出力を作った直後は形を比べ直す
    // 間だけ押せないことがあるので, 少し置いても押せないときだけ作り直す
    const asked = Date.now()
    const button = await waitFor(
      () => {
        const found = dialogButton(doc, 'この場所に保存')
        if (found !== null) return found
        return Date.now() - asked > 1_500 && saveBlocked(doc) ? 'blocked' : null
      },
      signal,
      '「この場所に保存」',
    )
    if (button === 'blocked') {
      if (attempt >= 2)
        throw new GuideMismatch(
          '入力と出力を作り直しても、モデルの定義を保存できませんでした。画面の文を読んでください。',
        )
      await makeAgain()
      continue
    }
    const saved = statusChanged(
      () => modelRegion(doc, '学習のプロジェクトに保存'),
      'に保存しました',
      () => dialogBusy(doc, '保存しています…'),
    )
    const refused = saveRefused(doc)
    // 押す前か押した後に定義が形の合わない物に戻ると, 押しても保存されない (保存している間は結果を待つ)
    const blocked = () => saveBlocked(doc) && !dialogBusy(doc, '保存しています…')
    let done = false
    let remake = false
    const settled = () => {
      if (saved()) done = true
      else if (refused()) {
        // 断られるのは押した後 (上書きを決めた後) なので, 作り直した後は案内が押す
        remake = true
        decided = true
      } else if (blocked()) remake = true
      return done || remake
    }
    // 前に保存したモデルの定義がある. 上書きするかは使う人が決めるので, ボタンを光らせて待つ. 作り直して
    // 保存し直すときは, 使う人が上書きを決めた後なので, 案内が押す
    const place = modelRegion(doc, '学習のプロジェクトに保存')
    if (!decided && (place?.textContent ?? '').includes('既にファイルがあります。')) {
      await ctx.waitUser(() => dialogButton(doc, 'この場所に保存'), OVERWRITE_MODEL_TEXTS, settled)
    } else {
      await ctx.press(button)
      await waitFor(settled, signal, '保存', 30_000, '保存が終わりませんでした。')
    }
    if (done) {
      if (lines) ctx.jump(lines.saved)
      return
    }
    if (attempt >= 2)
      throw new GuideMismatch(
        '入力と出力を作り直しても、モデルの定義を保存できませんでした。画面の文を読んでください。',
      )
    await makeAgain()
  }
}

/**
 * 前に保存したモデルの定義を上書きするかを使う人が決めるのを待つ間の吹き出しの文. 最後の文は待つ間ずっと出して
 * おくので, 押すボタンの名前を入れる
 */
export const OVERWRITE_MODEL_TEXTS = [
  'この場所には、前に保存したモデルの定義があります。',
  '上書きしてよいかは、あなたが決めます。',
  '「この場所に保存」を押すと、案内が続きます。',
] as const

/**
 * 学習・評価の段階へ移る所で, 手順の文を出す位置 (ダイアログの「学習・評価の段階へ」を押す, そのボタンが無い,
 * 段階の並びを押す, 登録される, 前に登録したプロジェクトの画面が開いた, 「学習を起動」を押す, 学習を起動する画面が
 * 開いた). 起きる所の文だけを出す
 */
interface TrainLines {
  press: number
  missing: number
  nav: number
  closedNav: number
  registered: number
  project: number
  launch: number
  opened: number
}

/** 「学習・評価の段階へ」を押し, 学習を起動する画面が開くのを待つ */
async function goTrain(ctx: GuideContext, lines?: TrainLines): Promise<void> {
  const { doc, signal } = ctx
  if (onPath(doc, LAUNCH) || onPath(doc, JOB) || onPath(doc, RUN)) return
  if (!onPath(doc, PROJECT_PAGE)) {
    // 「次へ」を待つ間に光らせた「学習・評価の段階へ」を使う人が押していれば, 学習・評価の段階へ移るので,
    // 押し直さずに続きを待つ
    const entry = await waitFor(
      () => (onPath(doc, TRAIN_STAGE) ? 'moved' : trainEntry(doc)),
      signal,
      '「学習・評価の段階へ」',
    )
    if (entry !== 'moved') {
      // 段階の並びのリンクはダイアログの外にあるので, ダイアログを閉じてから押す
      const dialog = namedDialog(doc, MODEL_DIALOG)
      const close =
        dialog !== null && !dialog.contains(entry) ? findByRole(dialog, 'button', '閉じる') : null
      if (lines) {
        if (inStageNav(entry) && dialog === null) {
          // ダイアログが閉じていれば (止めた後に閉じたなど), 閉じる文を出さずに段階の並びの「学習・評価」を押す
          ctx.jump(lines.closedNav)
          await ctx.say(lines.closedNav, entry)
        } else if (inStageNav(entry)) {
          ctx.jump(lines.missing)
          await ctx.say(lines.nav, close ?? entry)
        } else await ctx.say(lines.press, entry)
      }
      if (dialog !== null && !dialog.contains(entry)) {
        if (close !== null) await ctx.press(close)
        await waitFor(() => namedDialog(doc, MODEL_DIALOG) === null, signal, 'ダイアログを閉じる所')
      }
      await ctx.press(entry)
      if (lines) {
        ctx.jump(lines.registered)
        await ctx.say(lines.registered)
      }
    }
  }
  // 前に登録した学習のプロジェクトでは, 学習を起動する画面でなくプロジェクトの画面が開く
  const reached = await waitFor(
    () => (onPath(doc, LAUNCH) ? 'launch' : launchLink(doc)),
    signal,
    '学習を起動する画面',
    60_000,
    '学習を起動する画面が開きませんでした。',
  )
  if (reached === 'launch') {
    // プロジェクトの画面の文を飛ばす
    if (lines) ctx.jump(lines.opened)
    return
  }
  if (lines) {
    ctx.jump(lines.project)
    await ctx.say(lines.launch, reached)
  }
  await ctx.press(reached)
  await waitFor(
    () => onPath(doc, LAUNCH),
    signal,
    '学習を起動する画面',
    60_000,
    '学習を起動する画面が開きませんでした。',
  )
}

/**
 * 学習・評価の段階へ移る所. 保存した後はダイアログに「学習・評価の段階へ」が出る. 前に学習をした問題では
 * 次にすることが先へ進み (2 段目の分析など), このボタンが出ないので, 保存した後なら段階の並びの
 * 「学習・評価」を使う (学習・評価の段階は, 問題の学習のプロジェクトを登録していれば, その画面を開く).
 * モデルの作成・選定の段階でダイアログが閉じているとき (保存した後に止めて, 使う人がダイアログの外を押すか
 * Escape で閉じたなど) も, 段階の並びの「学習・評価」を使う. この所を探すのは保存の区切りを終えた後なので,
 * 開き直して保存し直さない (保存し直すと, 保存したばかりの定義を上書きするかを, 使う人に聞くことになるため)
 */
export function trainEntry(doc: Document): HTMLElement | null {
  const button = dialogButton(doc, '学習・評価の段階へ')
  if (button !== null) return button
  const closed = onPath(doc, MODEL_STAGE) && namedDialog(doc, MODEL_DIALOG) === null
  if (!closed && !statusSays(modelRegion(doc, '学習のプロジェクトに保存'), 'に保存しました'))
    return null
  const nav = doc.querySelector('nav[aria-label="段階"]')
  return nav === null ? null : findByRole(nav, 'link', /^学習・評価/)
}

/** 学習を待つ間の吹き出しの文 (1 つずつ出し, 最後の文を出したまま待つ) */
export const TRAINING_TEXTS = [
  '学習が終わるのを待っています。',
  '学習の環境を初めて作るときは、数分かかります。',
  '終わったら「次へ」で判定を見ます。',
] as const

/**
 * 6 章で学習を待つ間の吹き出しの文. 6 章は学習の後に「次へ」を待たずに実験の画面を開くので, 最後の文だけ替える
 */
export const REDO_TRAINING_TEXTS = [
  '学習が終わるのを待っています。',
  '学習の環境を初めて作るときは、数分かかります。',
  '学習が終わると、案内が実験の画面を開きます。',
] as const

/**
 * 「学習を開始」を押す所で, 手順の文を出す位置 (ボタンが押せるようになるまで待つ, 学習の設定を既定のままにする).
 * 待たずに押せるときは, 待つ文を飛ばす
 */
interface StartLines {
  wait: number
  defaults: number
  done: number
}

/**
 * 「学習を開始」を押し, 学習が終わるのを待つ. 待つ時間は打ち切らない. 失敗したら理由を見るのは使う人なので,
 * 失敗したことを出して止める. lines を渡すと, 押せるようになるまで待つ文と, 押す前に学習の設定を既定のままに
 * する文を出す. texts は学習を待つ間の吹き出しの文
 */
async function train(
  ctx: GuideContext,
  lines?: StartLines,
  texts: readonly string[] = TRAINING_TEXTS,
): Promise<void> {
  const { doc, signal } = ctx
  if (onPath(doc, RUN)) return
  // 案内が「学習を開始」を押したか
  let pressed = false
  if (!onPath(doc, JOB)) {
    const startButton = () => {
      const found = findByRole(doc, 'button', '学習を開始')
      return found instanceof HTMLButtonElement ? found : null
    }
    // 「次へ」を待つ間に光らせた「学習を開始」を使う人が押していれば, ジョブの画面へ移るのを待つだけにする
    const shown = await waitFor(
      () => (onPath(doc, JOB) ? 'started' : startButton()),
      signal,
      '「学習を開始」',
    )
    let button: HTMLButtonElement | 'started' = shown
    if (shown !== 'started' && shown.disabled) {
      // 学習を起動する画面は, 学習に使う環境の確認と学習の設定の読み込みが済むまでボタンを押せない (初めての
      // 確認は数十秒かかる). 4 章は画面が開いてすぐにここへ来るので, 待つことを出して長めに待つ
      if (lines) await ctx.say(lines.wait, shown)
      button = await waitFor(
        () => {
          if (onPath(doc, JOB)) return 'started'
          const found = startButton()
          return found !== null && !found.disabled ? found : null
        },
        signal,
        '「学習を開始」',
        180_000,
        '「学習を開始」が押せるようになりませんでした。ボタンの下の文を読んでください。',
      )
    }
    if (button !== 'started') {
      if (lines) {
        ctx.jump(lines.defaults)
        await ctx.say(lines.defaults, button)
      }
      await ctx.press(button)
      pressed = true
    }
    await waitFor(
      () => jobStatus(doc),
      signal,
      '学習のジョブの画面',
      60_000,
      '学習のジョブの画面が開きませんでした。',
    )
  }
  // 使う人が押していたか, ジョブの画面から続けるときは, 押す所までの文を飛ばす (学習を待った後に, 起きていない
  // 操作を語らないため)
  if (lines && !pressed) ctx.jump(lines.done)
  await ctx.waitUser(jobCard, texts, () =>
    SETTLED.test(jobStatus(doc)?.getAttribute('aria-label') ?? ''),
  )
  if (jobStatus(doc)?.getAttribute('aria-label') !== '状態: 完了')
    throw new GuideMismatch(
      '学習が最後まで進みませんでした。ジョブの画面で理由を読み、直してから学習を起動し直してください。',
    )
}

/**
 * 「実験を開く」を押し, 実験の画面の判定のカードが出るのを待つ. pressLine を渡すと, 押す前に押す所の文を出す
 */
async function openRun(ctx: GuideContext, pressLine?: number): Promise<void> {
  const { doc, signal } = ctx
  if (!onPath(doc, RUN)) {
    const link = findByRole(doc, 'link', '実験を開く')
    if (link === null) throw new GuideMismatch('「実験を開く」が画面に出ませんでした。')
    if (pressLine !== undefined) await ctx.say(pressLine, link)
    await ctx.press(link)
  }
  await waitFor(() => verdictCard(doc), signal, '判定のカード', 60_000)
}

/** 判定のカードが出ているかを見る (読むのは使う人. 案内は判定で何も決めない) */
async function readVerdict(ctx: GuideContext): Promise<void> {
  if (verdictCard(ctx.doc) === null)
    throw new GuideMismatch(
      '判定のカードが画面に出ていません。実験の画面を開いてから試してください。',
    )
}

/** 学習のプロジェクトへ書き出す欄の, 書き出すボタン (無ければ null) */
function datasetExportButton(doc: Document): HTMLElement | null {
  const region = findRegion(doc, DATASET_EXPORT)
  return region === null ? null : findByRole(region, 'button', DATASET_EXPORT)
}

// 4 章 (分析から学習まで) の台本. 3 章と同じく, 欄の手順の見出しごとに区切り (GuidePart) を並べ, joinParts で
// 1 つの手順にする. 1 段目は見出し 1 つに 1 つの操作のまとまり (書き出す, 入力と出力を作る, 学習を始める, 判定を
// 見る) を当て, 2 段目は同じ区切りを「2 段目も学習まで進める」にまとめる

/** 段 part (0 から) の, 文に出す名前 */
function partLabel(part: number): string {
  return part === 0 ? '1 段目' : '2 段目'
}

/** 1 段目のデータの画面を開く. 案内の途中で画面が操作を求めたときの注意も, ここで出す */
const FIRST_DATA_PAGE: readonly GuidePart[] = [
  {
    lines: [
      '案内の途中で画面が操作を求めたら、その指示に従ってください。',
      '次にすることのバーの、1 段目のボタンを押します。',
      '1 段目のボタンは「学習のプロジェクトへ書き出す」です。',
      'ここが 1 段目のデータの画面です。',
    ],
    target: (doc) => barLink(doc, 0) ?? findRegion(doc, DATASET_EXPORT),
    run: onlyStartedProblem((ctx) => openPartData(ctx, 0, { press: 2, opened: 3 })),
  },
]

/**
 * 段 part の下書きを学習のプロジェクトへ書き出す区切り. 2 段目は「2 段目も学習まで進める」の最初の区切りなので,
 * 1 段目と同じ手順で進めることを頭に出す. head を渡すと, 頭にはその文を出す (6 章で 2 段目を学習し直すため)
 */
function exportPart(
  part: number,
  head: readonly string[] = part === 0 ? [] : ['2 段目も、1 段目と同じ手順で学習まで進めます。'],
): GuidePart {
  const at = head.length
  return {
    lines: [
      ...head,
      `${partLabel(part)}の下書きを、学習のプロジェクトへ書き出します。`,
      '下書きが問題と食い違っていないかを見ます。',
      '「問題との食い違いはありません」と出ています。',
      '「保存と書き出し」の欄で書き出します。',
      '「学習のプロジェクトへ書き出す」を押します。',
      '編集中のレシピも、一緒に保存されます。',
      '学習のプロジェクトへ書き出しました。',
    ],
    target: datasetExportButton,
    run: onlyStartedProblem((ctx) =>
      exportDataset(ctx, {
        check: at + 1,
        clean: at + 2,
        region: at + 3,
        press: at + 4,
        after: at + 5,
      }),
    ),
  }
}

/** モデルの作成・選定の段階へ移る区切りの, 文を出す位置 */
const MODEL_LINES: ModelLines = { press: 1, missing: 2, nav: 4, open: 5, opened: 6 }

/**
 * 学習のプロジェクトのダイアログが開いているか, 学習・評価の段階へ移った後か (ダイアログの中で押す区切りを,
 * 止めた後に続けられるか)
 */
function modelDialogOpen(doc: Document): boolean {
  return namedDialog(doc, MODEL_DIALOG) !== null || onPath(doc, TRAIN_STAGE)
}

/** モデルの作成・選定の段階へ移り, 学習のプロジェクトのダイアログを開く区切り */
const MODEL_PART: GuidePart = {
  lines: [
    'モデルの作成・選定の段階へ移ります。',
    '「モデルの作成・選定の段階へ」を押します。',
    '「モデルの作成・選定の段階へ」が出ないことがあります。',
    '前にモデルを保存した問題のときです。',
    'そのときは、段階の並びの「モデルの作成・選定」を押します。',
    '「データセットと学習のプロジェクト」でダイアログを開きます。',
    '学習のプロジェクトのダイアログが開きます。',
    '段の役割に合うテンプレートが入ります。',
  ],
  target: modelEntry,
  // モデルの作成・選定の段階でダイアログが閉じていれば, 続けるときはダイアログを開く文から出す (段階へ移る文を
  // 出さないため. 後の区切りで止めた後に使う人がダイアログを閉じたときも, ここからダイアログを開き直す)
  resumeLine: (doc) =>
    onPath(doc, MODEL_STAGE) && namedDialog(doc, MODEL_DIALOG) === null ? MODEL_LINES.open : 0,
  run: onlyStartedProblem((ctx) => goModel(ctx, MODEL_LINES)),
}

/** 入力と出力を作る区切り */
const INPUTS_PART: GuidePart = {
  lines: [
    '「入力と出力を作る」を押します。',
    'データセットの列から、モデルの入力と出力を作ります。',
  ],
  target: (doc) => dialogButton(doc, '入力と出力を作る'),
  // ダイアログが閉じていれば, 続けるときは前の区切りでダイアログを開き直す
  resumable: modelDialogOpen,
  run: onlyStartedProblem((ctx) => makeInputs(ctx, 1)),
}

/** モデルの定義を学習のプロジェクトに保存する区切り */
const SAVE_PART: GuidePart = {
  lines: [
    '「この場所に保存」を押します。',
    '入力と出力を、データセットに合わせて作り直します。',
    'モデルの定義を、学習のプロジェクトに保存しました。',
  ],
  target: (doc) => dialogButton(doc, 'この場所に保存'),
  // ダイアログが閉じていれば, 続けるときは前の区切りまで戻ってダイアログを開き直し, 入力と出力も作り直す
  // (開き直すと役割に合うテンプレートが定義を置き換え, 作った入力と出力が消えるため)
  resumable: modelDialogOpen,
  run: onlyStartedProblem((ctx) => saveModel(ctx, { remake: 1, saved: 2 })),
}

/** 学習・評価の段階へ移り, 学習を起動する画面を開く区切り */
const TRAIN_STAGE_PART: GuidePart = {
  lines: [
    '学習・評価の段階へ移ります。',
    '「学習・評価の段階へ」を押します。',
    '「学習・評価の段階へ」が出ないときは、段階の並びを使います。',
    'ダイアログを閉じて、段階の並びの「学習・評価」を押します。',
    '段階の並びの「学習・評価」を押します。',
    '学習のプロジェクトが登録されます。',
    '前に登録したプロジェクトでは、プロジェクトの画面が開きます。',
    'そのときは「学習を起動」を押します。',
    '学習を起動する画面が開きます。',
  ],
  target: (doc) => trainEntry(doc) ?? launchLink(doc),
  run: onlyStartedProblem((ctx) =>
    goTrain(ctx, {
      press: 1,
      missing: 2,
      nav: 3,
      closedNav: 4,
      registered: 5,
      project: 6,
      launch: 7,
      opened: 8,
    }),
  ),
}

/** 「学習を開始」を押し, 学習が終わるのを待つ区切り. texts は学習を待つ間の吹き出しの文 */
function startPart(texts: readonly string[] = TRAINING_TEXTS): GuidePart {
  return {
    lines: [
      '「学習を開始」を押します。',
      '「学習を開始」が押せるようになるまで待ちます。',
      'エポック数などは、既定のままにします。',
      '学習が終わりました。',
    ],
    target: (doc) => findByRole(doc, 'button', '学習を開始'),
    run: onlyStartedProblem((ctx) => train(ctx, { wait: 1, defaults: 2, done: 3 }, texts)),
  }
}

const START_PART = startPart()

/**
 * 「実験を開く」を押し, 実験の画面を開く区切り. 最初の文は, 使う人が先に「実験を開く」を押していて案内が
 * 押さないときも合う文にする (手順の最初の文は流し始めたときに出るため)
 */
const RUN_PART: GuidePart = {
  lines: ['実験の画面で判定を見ます。', '「実験を開く」を押します。', '実験の画面が開きます。'],
  target: (doc) => findByRole(doc, 'link', '実験を開く'),
  run: onlyStartedProblem((ctx) => openRun(ctx, 1)),
}

/**
 * 判定のカードを光らせて読む区切り. 文は欄の 4 章の傘の課題での答え (chapters.ts) に合わせ, 学習するたびに
 * 変わる数は書かない
 */
function verdictPart(lines: readonly string[]): GuidePart {
  return {
    lines,
    target: verdictCard,
    run: onlyStartedProblem(async (ctx) => {
      await readVerdict(ctx)
      await ctx.say(0, verdictCard(ctx.doc))
    }),
  }
}

/** 2 段目のデータの画面を開く */
const SECOND_DATA_PAGE: readonly GuidePart[] = [
  {
    lines: [
      '2 段目に移ります。',
      '次にすることのバーの「この問題から始める」を押します。',
      `段が 2 段目「${SECOND_PART_NAME}」に替わります。`,
      'ここが 2 段目のデータの画面です。',
    ],
    target: (doc) => barLink(doc, 1),
    run: onlyStartedProblem((ctx) => openPartData(ctx, 1, { press: 1, after: 2, opened: 3 })),
  },
]

/**
 * 4 章の手順の中の区切り. 欄の手順の見出し 1 つが, 区切りの 1 つの組に当たる (単体テストで区切りごとに
 * 確かめるため)
 */
export const CHAPTER4_PARTS: readonly (readonly GuidePart[])[] = [
  FIRST_DATA_PAGE,
  [exportPart(0)],
  [MODEL_PART, INPUTS_PART, SAVE_PART],
  [TRAIN_STAGE_PART, START_PART],
  [
    RUN_PART,
    verdictPart([
      '判定のカードを読みます。',
      '1 段目では、7 の節で決めた比べる相手を使います。',
      '比べる相手は「k 期前と同じ」です。',
      'この相手に MAE で勝てたかで判定します。',
      '列ごとの表が出ていれば、その表で列ごとに見ます。',
      '列は temp_mean、humidity、pressure です。',
      'どの列も、比べる相手を上回ったかを見ます。',
      '傘の課題の例では、黄の判定です。',
      '黄でも、先へ進めます。',
      'この段を使うか直すかは、あなたが決めます。',
    ]),
  ],
  SECOND_DATA_PAGE,
  [exportPart(1), MODEL_PART, INPUTS_PART, SAVE_PART, TRAIN_STAGE_PART, START_PART],
  [
    RUN_PART,
    verdictPart([
      '判定のカードを読みます。',
      '2 段目は、8 の節で選んだ指標で判定します。',
      '指標は cross-entropy loss です。',
      '比べる相手は、学習用データの割合をそのまま答える場合です。',
      'この相手に勝てたかで判定します。',
      '傘の課題の例では、緑の判定です。',
      '判定のカードは、ある問いに答えるよう勧めることがあります。',
      'その問いは「今のやり方をデータでどう書きますか」です。',
      '傘の課題では、答えずに進みます。',
      'この段を使うか直すかは、あなたが決めます。',
    ]),
  ],
]

/**
 * 4 章の台本. 2 つの段で, データの分析から学習・評価の判定を読むまで. 欄の手順の見出し 1 つに 1 つの手順を当て
 * (1 回の「次へ」で見出し 1 つが流れる), 最後に止まる手順を置く. 見出しと「次へ」の区切りを合わせ, 案内が見出しを
 * 行ったり来たりしないようにするため
 */
export const CHAPTER4_GUIDE: readonly GuideStep[] = [
  ...CHAPTER4_PARTS.map((parts, panelStep) => joinParts(parts, panelStep)),
  {
    panelStep: 7,
    lines: [
      '4 章の案内はここまでです。',
      '2 つの段の学習が終わり、判定を読みました。',
      '欄の「次の章」で 5 章へ進んでください。',
      '「画面で案内する」を押すと、続きも案内します。',
    ],
    target: () => null,
    // 画面を操作しない手順なので, 文を全て順に出す (何も操作しなかった手順は最後の文だけを出すため)
    run: (ctx) => ctx.say(3),
    handOff: true,
  },
]

/** 推論の段階の段をつなぐ画面 (`/infer/chains/<問題>`) */
const CHAIN = /^\/infer\/chains\/[^/]+/
/** 推論の段階の結果の画面 (`/infer/results/<結果>`) */
const RESULT = /^\/infer\/results\/[^/]+/
/** 推論の段階 (推論パッケージの一覧など) */
const INFER_STAGE = /^\/infer(\/|$)/
/** 推論の段階の推論パッケージの一覧 (`/infer`) */
const INFER_LIST = /^\/infer\/?$/

/** 段をつなぐ画面の, 推論するデータの欄の名前 (後ろに補足の括弧が付く) */
const SOURCE = /^推論するデータ/
/** 段をつなぐ画面で推論するボタン */
const RUN_CHAIN = '段をつないで推論する'
/** 段をつなぐ画面で, 推論している間のボタンの名前 */
const RUNNING_CHAIN = '推論しています…'
/** 推論するデータを学習のときの読み方で読めたときの文の頭 (列の名前が分からないときも同じ頭で始まる) */
const READABLE = '学習のときと同じ読み方で'
/** 元の実験の判定が赤の結果で, 結論の代わりに出る枠と, 結論を出すボタン */
const HELD = '結論はまだ出していません'
const SHOW_HELD = '承知の上で結論を見る'
/** 判定が赤の実験の画面で, 次の段階への案内を出すボタン */
const PROCEED = '承知の上で進む'
/** 段をつなぐ画面へ移るまで, 推論の段階が推論パッケージを自動で登録するのを待つ時間 (ms) */
const AUTO_REGISTER_WAIT = 15_000

/** 段階の並びの, 名前が name で始まる段階のリンク (無ければ null) */
function stageNav(doc: Document, name: string): HTMLElement | null {
  const nav = doc.querySelector('nav[aria-label="段階"]')
  return nav === null ? null : findByRole(nav, 'link', new RegExp(`^${name}`))
}

/**
 * 実験の画面から推論の段階へ移る所. 「推論の段階へ」が出ていればそれを使う. 出ないとき (2 段目の実験の画面を
 * 開いていない, 次の段階が先へ進んでいる) は, 少し待ってから段階の並びの「推論」を使う
 */
export function inferEntry(doc: Document, waited: boolean): HTMLElement | null {
  const button = findByRole(doc, 'button', '推論の段階へ')
  if (button !== null) return button
  return waited ? stageNav(doc, '推論') : null
}

/** 推論の段階の一覧の「段に分けた問題」の欄の, 問題のリンク (無ければ null) */
function chainLink(doc: Document): HTMLElement | null {
  const region = findRegion(doc, '段に分けた問題')
  return region === null ? null : findByRole(region, 'link', /./)
}

/**
 * 段をつなぐ画面を開く. 推論の段階は, 開いたときに推論パッケージを自動で登録して段をつなぐ画面へ移る. 移らない
 * とき (前に推論した問題など) は, 一覧の「段に分けた問題」の欄から開く. lines を渡すと, 一覧から開くときだけ,
 * 押す前に手順の文の lines.list 番目を出す
 */
async function openChain(ctx: GuideContext, lines?: { list: number }): Promise<void> {
  const { doc, signal } = ctx
  if (onPath(doc, CHAIN)) return
  if (!onPath(doc, INFER_STAGE))
    throw new GuideMismatch(
      '推論の段階が開いていません。2 段目の実験の画面を開いてから、もう一度試してください。',
    )
  const reached = Date.now()
  const link = await waitFor(
    () =>
      onPath(doc, CHAIN)
        ? 'here'
        : Date.now() - reached > AUTO_REGISTER_WAIT
          ? chainLink(doc)
          : null,
    signal,
    '段をつなぐ画面',
    60_000,
    '段をつなぐ画面が開きませんでした。推論の段階の画面の文を読んでください。',
  )
  if (link !== 'here') {
    if (lines) await ctx.say(lines.list, link)
    await ctx.press(link)
  }
  await waitFor(
    () => onPath(doc, CHAIN),
    signal,
    '段をつなぐ画面',
    30_000,
    '段をつなぐ画面が開きませんでした。',
  )
}

/** 判定が赤の実験で, 推論へ進むかを使う人が決めるのを待つ間の吹き出しの文 (1 つずつ出し, 最後の文で止まる) */
export const PROCEED_TEXTS = [
  '実験の判定が赤で、比べる相手を下回りました。',
  '判定が赤でも推論へ進むかは、あなたが決めます。',
  `「${PROCEED}」を押すと、案内が続きます。`,
] as const

/**
 * 推論の段階へ移る所で, 手順の文を出す位置. press は「推論の段階へ」を押す前, nav は「推論の段階へ」が出ずに
 * 段階の並びの「推論」を押す前, registered は押した後, list は一覧の「段に分けた問題」から開く前, opened は
 * 段をつなぐ画面が開いた後. nav と list は, その操作をしたときだけ出す (起きていない操作を語らないため)
 */
interface InferLines {
  press: number
  nav: number
  registered: number
  list: number
  opened: number
}

/**
 * 2 段目の実験の画面で「推論の段階へ」を押し, 段をつなぐ画面が開くのを待つ. 判定が赤の実験では, 進むかは
 * 使う人が決めるので, 「承知の上で進む」を光らせて待つ. lines を渡すと, 操作に合わせて手順の文を出す
 */
async function goInfer(ctx: GuideContext, lines?: InferLines): Promise<void> {
  const { doc, signal } = ctx
  if (onPath(doc, CHAIN) || onPath(doc, RESULT)) return
  // 判定が赤の実験か (赤の実験は推論パッケージとして自動では登録されない)
  let red = false
  // 推論パッケージの画面 (赤の実験を登録した後など) からは, 段階の並びの「推論」で一覧へ戻る
  if (!onPath(doc, INFER_LIST)) {
    // 赤の判定のカードには「直し方を見る」が出る (「承知の上で進む」は押した後に消える)
    red =
      onPath(doc, RUN) &&
      (findByRole(doc, 'button', '直し方を見る') !== null ||
        findByRole(doc, 'link', '直し方を見る') !== null ||
        findByRole(doc, 'button', PROCEED) !== null)
    if (red && findByRole(doc, 'button', PROCEED) !== null)
      await ctx.waitUser(
        (now) => findByRole(now, 'button', PROCEED),
        PROCEED_TEXTS,
        () => findByRole(doc, 'button', PROCEED) === null,
      )
    const started = Date.now()
    const entry = await waitFor(
      () => inferEntry(doc, Date.now() - started > 3_000),
      signal,
      '「推論の段階へ」',
      30_000,
      '「推論の段階へ」が画面に出ませんでした。',
    )
    if (lines) {
      if (entry === findByRole(doc, 'button', '推論の段階へ')) {
        await ctx.say(lines.press, entry)
        ctx.jump(lines.registered)
      } else {
        ctx.jump(lines.nav)
        await ctx.say(lines.nav, entry)
      }
    }
    await ctx.press(entry)
    // 押した後の文は, 段をつなぐ画面を待つ前に出しきる (待つ間に段をつなぐ画面が開いて, 文を飛ばさないため).
    // 赤の実験は自動で登録されないので, 登録される文を出さない
    if (lines) {
      if (red) ctx.jump(lines.list)
      else await ctx.say(lines.registered)
    }
    await waitFor(
      () => onPath(doc, INFER_LIST) || onPath(doc, CHAIN),
      signal,
      '推論の段階',
      30_000,
      '推論の段階が開きませんでした。',
    )
  } else if (lines) ctx.jump(lines.list)
  await openChain(ctx, lines)
  // 赤の実験は自動で登録されないので, 段の欄に選ばれているのは前に登録した推論パッケージか空. 今の実験で
  // 推論するかは使う人が決めるので, 登録の仕方を出して止まる
  if (red) throw new GuideMismatch(RED_NOT_REGISTERED)
  if (lines) {
    ctx.jump(lines.opened)
    await ctx.say(lines.opened)
  }
}

/** 判定が赤の実験から推論の段階へ進んだときの文 */
const RED_NOT_REGISTERED =
  '判定が赤の実験は、推論パッケージとして自動では登録されません。その実験の段の欄に選ばれているのは、前に登録した推論パッケージです (無ければ空です)。今の実験を使うなら、推論パッケージの一覧の「推論パッケージを足す」から「実験の一覧から登録」で登録してください。登録してから「もう一度試す」を押すと、案内が段をつなぐ画面を開き直します。'

/** 段をつなぐ画面の推論するデータの欄 (無ければ null) */
function sourceField(doc: Document): HTMLInputElement | null {
  const field = onPath(doc, CHAIN) ? findByRole(doc, 'textbox', SOURCE) : null
  return field instanceof HTMLInputElement ? field : null
}

/** 推論するデータを選ぶダイアログ (無ければ null) */
function sourcePicker(doc: Document): HTMLDialogElement | null {
  return namedDialog(doc, SOURCE)
}

/** 推論するデータの欄の「選ぶ」 (無ければ null) */
export function sourceButton(doc: Document): HTMLElement | null {
  const field = sourceField(doc)
  return field === null ? null : nearestByRole(field, 'button', '選ぶ')
}

/** 段をつなぐ画面の「段をつないで推論する」 (押せるときだけ. 無ければ null) */
function runChainButton(doc: Document): HTMLButtonElement | null {
  const button = onPath(doc, CHAIN) ? findByRole(doc, 'button', RUN_CHAIN) : null
  return button instanceof HTMLButtonElement && !button.disabled ? button : null
}

/** 推論するデータの読み方の欄 (見出し「読み方を決める」の枠. 無ければ null) */
function readingBox(doc: Document): HTMLElement | null {
  for (const heading of Array.from(doc.querySelectorAll('h3'))) {
    if ((heading.textContent ?? '').trim() === '読み方を決める' && isVisible(heading))
      return heading.parentElement
  }
  return null
}

/**
 * 推論するデータの読み方の欄の状態. 確認している間は null, 学習のときの読み方で読めたら 'readable', 読めなければ
 * (読み方を決める欄が開いた, エラーが出た) 'unreadable'
 */
export function readingState(doc: Document): 'readable' | 'unreadable' | null {
  const box = readingBox(doc)
  if (box === null) return null
  const text = box.textContent ?? ''
  if (text.includes('ファイルを確認しています') || text.includes('読み方の案を作り直しています'))
    return null
  return readableLine(doc) !== null ? 'readable' : 'unreadable'
}

/** 推論するデータの読み方の欄の, 学習のときの読み方で読めたことを言う 1 行 (無ければ null) */
export function readableLine(doc: Document): HTMLElement | null {
  const box = readingBox(doc)
  if (box === null) return null
  return (
    Array.from(box.querySelectorAll<HTMLElement>('p')).find((item) =>
      (item.textContent ?? '').trim().startsWith(READABLE),
    ) ?? null
  )
}

/**
 * 段をつなぐ画面の, 1 段目の推論パッケージの欄 (無ければ null). 段ごとの推論パッケージが選ばれていることを
 * 読む所として光らせる
 */
export function bundleField(doc: Document): HTMLElement | null {
  return onPath(doc, CHAIN) ? findByRole(doc, 'combobox', '推論パッケージ') : null
}

/**
 * 段をつなぐ画面に, 推論パッケージを選べない段があるか (登録した推論パッケージが無い段の文が出ているか, 段の
 * 推論パッケージの欄が空か)
 */
export function missingBundle(doc: Document): boolean {
  const stage = doc.getElementById('stage') ?? doc.body
  if (
    Array.from(stage.querySelectorAll('p')).some((item) =>
      (item.textContent ?? '').trim().startsWith('登録した推論パッケージがありません。'),
    )
  )
    return true
  return Array.from(stage.querySelectorAll<HTMLSelectElement>('select')).some(
    (select) => accessibleName(select) === '推論パッケージ' && select.value === '',
  )
}

/** 推論パッケージの無い段を見たときの文 */
const NO_BUNDLE =
  '推論パッケージの無い段があります。比べる相手を明らかに下回った実験は、自動では登録されません。使うかは自分で決め、その段の欄の「実験の一覧を開く」から登録し、段をつなぐ画面へ戻ってから「もう一度試す」を押してください。'

/** 推論するデータのファイルを選ぶのを待つ間の吹き出しの文 (1 つずつ出し, 最後の文で止まる) */
export const PICK_SOURCE_TEXTS = [
  '推論に使う直近の CSV を選んでください。',
  '直近の CSV は、2 章でダウンロードしたファイルです。',
  '「パス」に場所を書いて、「移動」を押します。',
  'フォルダの一覧から選んでもかまいません。',
  '「選ぶ」の後、ファイルが読めるかを案内が確認します。',
] as const

/** 推論するデータを学習のときの読み方で読めなかったときの吹き出しの文 (1 つずつ出し, 最後の文で止まる) */
export const UNREADABLE_TEXTS = [
  '選んだファイルは、学習のときと同じ読み方で読めませんでした。',
  '画面の文を読んでください。',
  '「選ぶ」で、直近の CSV を選び直してください。',
  '直近の CSV は、2 章でダウンロードしたファイルです。',
  '「読み方を決める」の欄で、読み方を直してもかまいません。',
  `「${RUN_CHAIN}」が押せると、案内が続きます。`,
] as const

/**
 * 推論するデータを選ぶ所で, 手順の文を出す位置. bundles から open の前までは段ごとの推論パッケージを読む文,
 * open は「選ぶ」を押す前, opened はダイアログが開いた後, own は使う人を待つ前, readable は学習のときの読み方で
 * 読めたとき (読めたときだけ出す), ready は推論できるようになったとき
 */
interface SourceLines {
  bundles: number
  open: number
  opened: number
  own: number
  readable: number
  ready: number
}

/**
 * 段をつなぐ画面で, 推論するデータの「選ぶ」を押してファイルを選ぶダイアログを開き, 使う人がファイルを選ぶのを
 * 待つ (ファイルの場所はアプリが知らないので, 選ぶのは使う人). 選んだら, 学習のときの読み方で読めるかを見る.
 * 読めなければ, 何をすればよいかを出して, 推論できる形になるまで待つ. lines を渡すと, 押す前に段ごとの推論
 * パッケージの欄を光らせて読む文を出し, 操作に合わせて手順の文を出す. 最後は「段をつないで推論する」を指して
 * 終える (次の手順で最初に押す所のため)
 */
async function pickSource(ctx: GuideContext, lines?: SourceLines): Promise<void> {
  const { doc, signal } = ctx
  if (onPath(doc, RESULT)) return
  await openChain(ctx)
  const field = await waitFor(() => sourceField(doc), signal, '「推論するデータ」の欄', 30_000)
  // ファイルを選び終えたか (ダイアログが閉じて, 欄にファイルが入っている). 前に推論したファイルが欄に入って
  // いれば, ダイアログを閉じただけでもそのファイルを使う
  const chosen = () =>
    sourcePicker(doc) === null && (sourceField(doc)?.value ?? field.value).trim() !== ''
  // 推論パッケージの無い段があれば, 登録するかは使う人が決めるので止める
  if (missingBundle(doc)) throw new GuideMismatch(NO_BUNDLE)
  if (sourcePicker(doc) === null) {
    const open = sourceButton(doc)
    if (open === null)
      throw new GuideMismatch('「推論するデータ」の「選ぶ」が画面に出ませんでした。')
    if (lines) {
      // 段ごとの推論パッケージの欄を光らせたまま, 選ばれている物の文を出してから「選ぶ」へ移る
      const bundle = bundleField(doc)
      for (let line = lines.bundles; line < lines.open; line++)
        await ctx.say(line, line === lines.bundles ? bundle : undefined)
      await ctx.say(lines.open, open)
    }
    // 押した後の間に, 使う人がファイルを選び終えるか, ファイルを選ぶダイアログを閉じることがある. そのときも
    // 止まらずに進む. 欄に前のファイルが入っているときは, 欄が替わったときだけ選び終えたとみなす (押しても
    // ダイアログが開かなかったときに, 前のファイルで進まないため)
    const before = (sourceField(doc) ?? field).value
    const opened = await pressWatching(ctx, open, () => sourcePicker(doc) !== null)
    await waitFor(
      () => opened() || (chosen() && (sourceField(doc) ?? field).value !== before),
      signal,
      'ファイルを選ぶダイアログ',
    )
  } else if (lines) ctx.jump(lines.opened)
  if (lines) {
    // ファイルを選ぶダイアログがもう閉じていれば, 開くと伝える文は飛ばす (済んだ操作を後から語らないため)
    if (sourcePicker(doc) === null) ctx.jump(lines.own)
    else await ctx.say(lines.opened)
    await ctx.say(lines.own)
  }
  // ダイアログを閉じてしまったときは「選ぶ」を光らせ, もう一度開いてもらう
  await ctx.waitUser(
    (now) => {
      const picker = sourcePicker(now)
      return picker !== null ? findByRole(picker, 'textbox', 'パス') : sourceButton(now)
    },
    PICK_SOURCE_TEXTS,
    chosen,
  )
  const state = await waitFor(
    () => readingState(doc),
    signal,
    '推論するデータの確認',
    60_000,
    '推論するデータを確認できませんでした。画面の文を読んでください。',
  )
  if (state === 'unreadable')
    await ctx.waitUser(
      (now) => readingBox(now),
      UNREADABLE_TEXTS,
      () => readingState(doc) === 'readable' || runChainButton(doc) !== null,
    )
  if (!lines) return
  // 読めたことの文は, 読めたときだけ出す (使う人が読み方を直して推論できる形にしたときは飛ばす)
  const readable = readableLine(doc)
  if (readable !== null) await ctx.say(lines.readable, readable)
  else ctx.jump(lines.ready)
  // 推論のボタンは, 読めた後に押せる形になる. 少し待っても押せなければ, 光らせずに文だけを出す (押せない
  // 理由は次の手順で出す)
  const asked = Date.now()
  const run = await waitFor(
    () => runChainButton(doc) ?? (Date.now() - asked > 5_000 ? 'late' : null),
    signal,
    `「${RUN_CHAIN}」`,
  )
  await ctx.say(lines.ready, run === 'late' ? null : run)
}

/** 段をつなぐ画面の「推論する」の欄にエラーが出ているか */
function chainError(doc: Document): boolean {
  const region = onPath(doc, CHAIN) ? findRegion(doc, '推論する') : null
  return region?.querySelector('[role="alert"]') != null
}

/** 推論している間の吹き出しの文 (1 つずつ出し, 最後の文で止まる) */
export const INFERRING_TEXTS = [
  '段ごとに順に推論しています。',
  '推論が終わると、結果の画面が開きます。',
] as const

/** 元の実験の判定が赤の結果で, 結論を見るかを使う人が決めるのを待つ間の吹き出しの文 */
export const HELD_TEXTS = [
  '元の実験の判定が、比べる相手を下回りました。',
  '判定が赤なので、結論はまだ出ていません。',
  '判定を読み、結論を見るかはあなたが決めます。',
  `「${SHOW_HELD}」を押すと、案内が続きます。`,
] as const

/** 結果の画面の結論 (元の実験の判定が赤なら, 結論の代わりの枠) が出たか */
function resultShown(doc: Document): boolean {
  return onPath(doc, RESULT) && (findRegion(doc, '結論') !== null || findRegion(doc, HELD) !== null)
}

/**
 * 「段をつないで推論する」を押し, 結果の画面が開くのを待つ. 推論の長さはデータで変わるので打ち切らない.
 * 元の実験の判定が赤なら, 結論を見るかは使う人が決めるので, 「承知の上で結論を見る」を光らせて待つ.
 * lines を渡すと, 押す前に手順の文の lines.press 番目と lines.chained 番目を出す. 結果の画面が開いたら (判定が赤なら
 * 使う人が結論を出した後で), lines.opened 番目を「最終の答え」の近くに出す
 */
async function runChain(
  ctx: GuideContext,
  lines?: { press: number; chained: number; opened: number },
): Promise<void> {
  const { doc, signal } = ctx
  // この手順で推論したか (結果の画面から始めたときは推論しない)
  let inferred = false
  if (!onPath(doc, RESULT)) {
    await openChain(ctx)
    // 「次へ」を待つ間に光らせたボタンを使う人が押していれば (推論している途中か, 結果の画面が開いた),
    // 押し直さずに結果の画面を待つ
    const button = await waitFor(
      () =>
        onPath(doc, RESULT) || findByRole(doc, 'button', RUNNING_CHAIN) !== null
          ? 'pressed'
          : runChainButton(doc),
      signal,
      `「${RUN_CHAIN}」`,
      30_000,
      `「${RUN_CHAIN}」が押せません。段ごとの推論パッケージと推論するデータを確認してください。`,
    )
    if (button !== 'pressed') {
      if (lines) {
        await ctx.say(lines.press, button)
        // 押す文に続けて, 押した後に推論が何をするか (前の段の予測を次の段の入力に渡す) を出しておく
        await ctx.say(lines.chained, button)
      }
      await ctx.press(button)
    } else if (lines) ctx.jump(lines.opened)
    // 押した直後はまだボタンが「推論しています…」に替わっていないので, 替わったのを見た後で押せる形に
    // 戻ったときだけ, 結果の画面が開かずに終わったとみなす
    let running = false
    await ctx.waitUser(
      (now) => findByRole(now, 'button', new RegExp(`^(${RUN_CHAIN}|${RUNNING_CHAIN})$`)),
      INFERRING_TEXTS,
      () => {
        if (onPath(doc, RESULT) || chainError(doc)) return true
        if (findByRole(doc, 'button', RUNNING_CHAIN) !== null) running = true
        return running && runChainButton(doc) !== null
      },
    )
    if (!onPath(doc, RESULT))
      throw new GuideMismatch(
        '推論が終わりませんでした。段をつなぐ画面のエラーの文を読んでください。',
      )
    inferred = true
  }
  await waitFor(
    () => resultShown(doc),
    signal,
    '結果の画面',
    60_000,
    '結果の画面が出ませんでした。',
  )
  // 元の実験の判定が赤の結果は, 結論の代わりに「結論はまだ出していません」の枠だけを出す (「最終の答え」も
  // 出さない). 結論を見るかは使う人が決めるので, 「承知の上で結論を見る」を光らせて待ち, 開いたことの文は
  // その後で出す
  if (findRegion(doc, HELD) !== null)
    await ctx.waitUser(
      (now) => {
        const held = findRegion(now, HELD)
        return held === null ? null : findByRole(held, 'button', SHOW_HELD)
      },
      HELD_TEXTS,
      () => findRegion(doc, HELD) === null && findRegion(doc, '結論') !== null,
    )
  // 開いた結果の画面の頭 (次の手順で最初に読む「最終の答え」の大きく出る答え) の近くに出す. 結果の画面から
  // 始めたときは, 推論していないので出さない
  if (lines && inferred) {
    // 「最終の答え」の中身は結果の画面が開いた後に読み込むので, 大きく出る答えが出るのを少し待つ. 出なければ
    // (予測できた行が無いなど) 枠の近くに出す
    const asked = Date.now()
    const latest = await waitFor(
      () => latestAnswer(doc) ?? (Date.now() - asked > 5_000 ? 'late' : null),
      signal,
      '「最終の答え」',
    )
    await ctx.say(
      lines.opened,
      latest !== 'late' ? latest : (finalAnswer(doc) ?? conclusionCard(doc)),
    )
  }
}

/** 結果の画面の「最終の答え」の枠 (無ければ null) */
export function finalAnswer(doc: Document): HTMLElement | null {
  return onPath(doc, RESULT) ? findRegion(doc, '最終の答え') : null
}

/**
 * 「最終の答え」の枠の頭の, 大きく出る答えの塊 (「最も新しい答え」と答え. 読み込み中か, 予測できた行が無ければ
 * null). 枠は答え合わせの数と日ごとの表を含んで画面より高くなる. 枠ごと光らせると, 中ほどへのスクロールで
 * 枠の頭の見出しが隠れるので, 読む文ではこの塊を光らせる
 */
export function latestAnswer(doc: Document): HTMLElement | null {
  const area = finalAnswer(doc)
  if (area === null) return null
  for (const line of Array.from(area.querySelectorAll<HTMLElement>('p'))) {
    if ((line.textContent ?? '').trim() === '最も新しい答え' && isVisible(line))
      return line.parentElement
  }
  return null
}

/** 結果の画面の「結論」の枠 (無ければ null) */
export function conclusionCard(doc: Document): HTMLElement | null {
  return onPath(doc, RESULT) ? findRegion(doc, '結論') : null
}

/**
 * 結果の画面の, 理由の欄の頭の損の 1 行 (「損 (答え合わせできた…): …」). 答え合わせできた日が無く損の行が
 * 無ければ, 結論の後の一番上の枠 (理由の欄) を返す. 理由の欄の見出しは判定の色で替わり ML-Provide が持つので,
 * 見出しの文では探さない
 */
export function lossLine(doc: Document): HTMLElement | null {
  const conclusion = conclusionCard(doc)
  if (conclusion === null) return null
  const stage = doc.getElementById('stage') ?? doc.body
  for (const line of Array.from(stage.querySelectorAll<HTMLElement>('p'))) {
    if (/^損 \(/.test((line.textContent ?? '').trim()) && isVisible(line)) return line
  }
  for (const section of Array.from(
    stage.querySelectorAll<HTMLElement>('section[aria-labelledby]'),
  )) {
    const after = conclusion.compareDocumentPosition(section) & Node.DOCUMENT_POSITION_FOLLOWING
    if (after && isVisible(section)) return section
  }
  return null
}

/**
 * 「最終の答え」の枠の, 日ごとの答えの表 (無ければ null). 表は高さを決めた枠の中でスクロールするので, 表を囲む
 * 枠を返す (表だけを光らせると, 枠の外まで光るため)
 */
export function answerTable(doc: Document): HTMLElement | null {
  const table = finalAnswer(doc)?.querySelector('table') ?? null
  if (table === null || !isVisible(table)) return null
  return table.parentElement ?? table
}

/**
 * 「結論」の欄の, 判定の色のラベル (無ければ null). ラベルの文は判定の色で替わり ML-Provide が持つので, 文では
 * 探さず, ラベルの枠の目印 (`data-verdict`) で探す
 */
export function verdictLabel(doc: Document): HTMLElement | null {
  const label = conclusionCard(doc)?.querySelector<HTMLElement>('[data-verdict]') ?? null
  return label !== null && isVisible(label) ? label : null
}

/** 結果の画面の, 読む所 find を返す. 無ければ理由を出して止める (読むのは使う人. 案内は結論で何も決めない) */
function readArea(doc: Document, find: (doc: Document) => Element | null, what: string): Element {
  const area = find(doc)
  if (area === null)
    throw new GuideMismatch(`${what}が画面に出ていません。結果の画面を開いてから試してください。`)
  return area
}

// 5 章 (推論と結論) の台本. 2 段目の実験の画面から, 結果の画面で結論と理由を読む所まで. 3 章と同じく,
// 欄の手順の見出しごとに, 手順の中の区切り (GuidePart) を並べ, joinParts で 1 つの手順にする

/** 推論の段階へ移る */
const TO_INFER: readonly GuidePart[] = [
  {
    // 最初の文は, どの移り方でも合う文にする (手順の最初の文は流し始めたときに出るため)
    lines: [
      '推論の段階へ移り、段をつなぐ画面を開きます。',
      '2 段目の実験の画面で「推論の段階へ」を押します。',
      '「推論の段階へ」が無いので、段階の並びの「推論」を押します。',
      '段ごとの推論パッケージが登録されます。',
      '「段に分けた問題」の欄から、この問題を開きます。',
      // 段をつなぐ画面か結果の画面で始めたときは, 何もせずにこの文だけが出る. どちらの画面でも合う文にする
      '推論の段階の画面が開きました。',
    ],
    // 判定が赤の実験では, 最初に押すのは使う人が決める「承知の上で進む」. 段をつなぐ画面か結果の画面で始めた
    // (この手順で何もしない) ときは, 段階の並びの「推論」を光らせず, 段をつなぐ画面では次の手順で最初に読む
    // 推論パッケージの欄を光らせる
    target: (doc) =>
      findByRole(doc, 'button', PROCEED) ??
      (onPath(doc, CHAIN) ? bundleField(doc) : onPath(doc, RESULT) ? null : inferEntry(doc, true)),
    run: onlyStartedProblem((ctx) =>
      goInfer(ctx, { press: 1, nav: 2, registered: 3, list: 4, opened: 5 }),
    ),
  },
]

/** 推論するデータを選ぶ. 段ごとの推論パッケージが選ばれていることも, この中の文で出す */
const CHOOSE_SOURCE: readonly GuidePart[] = [
  {
    lines: [
      '段ごとの推論パッケージが、もう選ばれています。',
      '選ばれているのは、推論の段階が自動で登録した最新のものです。',
      '比べる相手を明らかに下回った実験は、自動で登録されません。',
      '「推論するデータ」の「選ぶ」を押します。',
      'ファイルを選ぶダイアログが開きます。',
      'ファイルはあなたが選びます。',
      '「学習のときと同じ読み方で読めます」と出ました。',
      // 「段をつないで推論する」がまだ押せないときにも, 結果の画面で始めて何もせずにこの文だけが出たときにも
      // 合う文にする
      '「推論するデータ」が決まりました。',
    ],
    target: sourceButton,
    // 最初に読むのは段ごとの推論パッケージの欄. ファイルを選ぶダイアログが開いていれば, その「パス」
    firstTarget: (doc) => {
      const picker = sourcePicker(doc)
      if (picker !== null) return findByRole(picker, 'textbox', 'パス')
      return bundleField(doc) ?? sourceButton(doc)
    },
    run: onlyStartedProblem((ctx) =>
      pickSource(ctx, { bundles: 0, open: 3, opened: 4, own: 5, readable: 6, ready: 7 }),
    ),
  },
]

/** 段をつないで推論する */
const INFER_CHAIN: readonly GuidePart[] = [
  {
    // 最初の文は, 「次へ」を待つ間に光らせた「段をつないで推論する」を使う人が先に押していても合う文にする
    // (手順の最初の文は流し始めたときに出るため. 押す文は案内が押すときだけ出す)
    lines: [
      '段をつないで推論し、結果を出します。',
      `「${RUN_CHAIN}」を押します。`,
      '前の段の予測を、次の段の入力に渡します。',
      '推論が終わり、結果の画面が開きました。',
    ],
    // 結果の画面では, 次の手順で最初に読む「最終の答え」の頭 (指した所が消えたときと, 手順を飛ばしたときに,
    // 「次へ」を待つ間に光らせるため)
    target: (doc) => runChainButton(doc) ?? latestAnswer(doc) ?? finalAnswer(doc),
    run: onlyStartedProblem((ctx) => runChain(ctx, { press: 1, chained: 2, opened: 3 })),
  },
]

/**
 * 結論と理由を読む. 「最終の答え」, 「結論」, 理由の欄の頭の損の 1 行を, 文に合わせて光らせる所を移しながら
 * 読む (読むのは使う人. 案内は結論を見て進み方を変えない)
 */
const READ_RESULT: readonly GuidePart[] = [
  {
    lines: [
      '結果の「最終の答え」を読みます。',
      '大きく出るのは、一番先の日の答えです。',
      '一番先の日は、推論したデータから答えを出せる最後の日です。',
      '傘の課題では、傘を持っていくかを答えます。',
      '下の表には、日ごとの答えと確率が並びます。',
      '答え合わせできた日は、表に実際の値も並びます。',
    ],
    // 枠の頭の大きく出る答えを指す (枠ごとでは画面より高く, 枠の頭が隠れるため). 無ければ枠
    target: (doc) => latestAnswer(doc) ?? finalAnswer(doc),
    run: onlyStartedProblem(async (ctx) => {
      const area = readArea(ctx.doc, finalAnswer, '「最終の答え」')
      await ctx.say(0, latestAnswer(ctx.doc) ?? area)
      await ctx.say(3)
      await ctx.say(4, answerTable(ctx.doc) ?? area)
      await ctx.say(5)
    }),
  },
  {
    lines: [
      '「結論」の欄を読みます。',
      '結論も、「最終の答え」と同じ日の答えです。',
      '結論の下に、どの日までの値から出した答えかが出ます。',
      '結論の上にあるラベルは、判定の色です。',
      '緑は、当てにできることを表します。',
      '黄は、比べる相手との差がはっきりしないことを表します。',
      '灰は、判定に使う数が無いことを表します。',
      '灰になるのは、答え合わせできた日が無いときなどです。',
      '赤は、当てにできないことを表します。',
    ],
    target: conclusionCard,
    run: onlyStartedProblem(async (ctx) => {
      const card = readArea(ctx.doc, conclusionCard, '「結論」')
      await ctx.say(0, card)
      await ctx.say(2)
      await ctx.say(3, verdictLabel(ctx.doc) ?? card)
      await ctx.say(8)
    }),
  },
  {
    lines: [
      '理由の欄では、「損」で始まる 1 行を読みます。',
      '「この結論どおりにした場合」が、モデルの損です。',
      'モデルの損は、モデルの答えどおりに動いたときの損です。',
      '同じ行に、いつも傘を持っていく場合の損が並びます。',
      'いつも傘を持っていかない場合の損も並びます。',
      'モデルの損が、比べる相手の損より小さいかを見ます。',
      '受け入れるか、前提を直すか、作り直すかは、あなたが決めます。',
    ],
    target: lossLine,
    run: onlyStartedProblem(async (ctx) => {
      await ctx.say(0, readArea(ctx.doc, lossLine, '理由の欄'))
      await ctx.say(6)
    }),
  },
]

/**
 * 5 章の手順の中の区切り. 欄の手順の見出し 1 つが, 区切りの 1 つの組に当たる (単体テストで区切りごとに
 * 確かめるため)
 */
export const CHAPTER5_PARTS: readonly (readonly GuidePart[])[] = [
  TO_INFER,
  CHOOSE_SOURCE,
  INFER_CHAIN,
  READ_RESULT,
]

/**
 * 5 章の台本. 欄の手順の見出し 1 つに 1 つの手順を当て (1 回の「次へ」で見出し 1 つが流れる), 最後に止まる
 * 手順を置く. 見出しと「次へ」の区切りを合わせ, 案内が見出しを行ったり来たりしないようにするため
 */
export const CHAPTER5_GUIDE: readonly GuideStep[] = [
  ...CHAPTER5_PARTS.map((parts, panelStep) => joinParts(parts, panelStep)),
  {
    panelStep: 3,
    lines: [
      '5 章の案内はここまでです。',
      '段をつないで推論し、結論と理由を読みました。',
      '傘の課題での読み方の例は、チュートリアルの欄にあります。',
      '「この章の説明を読む」で、「傘の課題での答え」を読めます。',
      'どうするかを決めたら、6 章へ進んでください。',
      '結果の画面のまま、欄の「次の章」を押してください。',
      '6 章では、案内が前提と条件を変えて比べます。',
    ],
    target: () => null,
    // 画面を操作しない手順なので, 文を全て順に出す (何も操作しなかった手順は最後の文だけを出すため)
    run: (ctx) => ctx.say(6),
    handOff: true,
  },
]

/** 推論の段階の結果どうしの比べの画面 (`/infer/results/compare`) */
const COMPARE = /^\/infer\/results\/compare\/?$/

/** 結果の画面か (比べの画面は除く. 比べの画面の URL も `/infer/results/` で始まるため) */
function onResult(doc: Document): boolean {
  return onPath(doc, RESULT) && !onPath(doc, COMPARE)
}

/**
 * 6 章で今の画面が手順のどこに当たるか. 0 は作り直す前の結果の画面, 1 は問題の設定, 2 はデータの分析,
 * 3 はモデルの作成・選定, 4 は学習・評価, 5 は推論の段階 (作り直した問題で推論する前), 7 は作り直した後の
 * 結果の画面, 8 は推論した後の段をつなぐ画面, 9 は比べの画面. 結果の画面と段をつなぐ画面は, 作り直す前と後で
 * URL が同じなので, 案内が覚えている進み (memo.redo) で見分ける
 */
export function chapter6Place(doc: Document, memo: GuideMemo): number {
  if (onPath(doc, COMPARE)) return 9
  if (onResult(doc)) return memo.redo === undefined ? 0 : 7
  if (openedProblem(doc) !== null) return 1
  if (onPath(doc, /^\/data(\/|$)/)) return 2
  if (onPath(doc, MODEL_STAGE)) return 3
  if (onPath(doc, /^\/train(\/|$)/)) return 4
  if (onPath(doc, CHAIN)) return memo.redo === 'inferred' ? 8 : 5
  if (onPath(doc, INFER_STAGE)) return 5
  return 0
}

/**
 * 問題の 2 段目の作る列 umbrella の比べる値を, 問題の API から読む (読めなければ null). 案内が覚えている進みが
 * 無いまま実験の画面で始めたときに, 作り直しが済んでいるかを見るため
 */
export async function secondPartDerive(
  problem: string,
  signal: AbortSignal,
): Promise<string | null> {
  try {
    const response = await fetch(`/api/problem/problems/${encodeURIComponent(problem)}`, { signal })
    if (!response.ok) return null
    const body = (await response.json()) as {
      parts?: {
        name?: string
        handoff?: {
          data?: { source?: { options?: { derive?: { name?: string; value?: unknown }[] } } }
        }
      }[]
    }
    const part = body.parts?.find((item) => item.name === SECOND_PART_NAME)
    const rule = part?.handoff?.data?.source?.options?.derive?.find(
      (item) => item.name === 'umbrella',
    )
    return rule === undefined ? null : String(rule.value)
  } catch {
    checkAbort(signal)
    return null
  }
}

/**
 * 6 章の手順を, 今の画面が手順の place より先なら飛ばす形にする (案内を始め直したときに, 済んだ所から
 * 続けるため). 問題の設定の画面にいれば, 作り直しを始めたとみなす. 覚えている進みが無いままデータの分析から
 * 推論の段階までの画面にいれば, 2 段目の比べる値を問題から読み, REDO_DERIVE_VALUE なら作り直しを始めたと
 * みなす. 違えば問題の設定の画面にいるとみなし, 問題の設定へ戻る所から始める. 問題は 4 章と 5 章と同じく,
 * 案内を始めたときに開いていた傘の課題の問題でだけ動かす
 */
function chapter6(place: number, run: (ctx: GuideContext) => Promise<void>) {
  return onlyStartedProblem(async (ctx) => {
    let now = chapter6Place(ctx.doc, ctx.memo)
    if (now === 1 && ctx.memo.redo === undefined) ctx.memo.redo = 'redo'
    if (now >= 2 && now <= 5 && ctx.memo.redo === undefined) {
      const value = await secondPartDerive(ctx.memo.problem ?? '', ctx.signal)
      if (value === REDO_DERIVE_VALUE) ctx.memo.redo = 'redo'
      else now = 1
    }
    if (now > place) return
    await run(ctx)
  })
}

/** 結果の画面の「調整する」の欄の開閉のボタン (結果の画面でなければ null) */
function resultFold(doc: Document): HTMLElement | null {
  return onResult(doc) ? findByRole(doc, 'button', /^調整する/) : null
}

/**
 * 結果の画面の「調整する」の欄を開く (開いていれば何もしない). line を渡すと, 開くときだけ, 押す前に手順の文の
 * line 番目を出す. 欄を開いたら true を返す
 */
async function openResultFold(ctx: GuideContext, line?: number): Promise<boolean> {
  const fold = await waitFor(
    () => resultFold(ctx.doc),
    ctx.signal,
    '「調整する」の欄',
    30_000,
    '結果の画面の「調整する」の欄が出ていません。5 章で推論した結果の画面を開いてから試してください。',
  )
  if (fold.getAttribute('aria-expanded') === 'true') return false
  if (line !== undefined) await ctx.say(line, fold)
  await ctx.press(fold)
  return true
}

/** 結果の画面の「前提を変えて試す」の枠 (無ければ null) */
export function trialCard(doc: Document): HTMLElement | null {
  return onResult(doc) ? findRegion(doc, '前提を変えて試す') : null
}

/** 「前提を変えて試す」の見逃しの損の数の欄 (名前は問題の数え方で「見逃し 1 日の損 (数)」など. 無ければ null) */
export function missField(doc: Document): HTMLInputElement | null {
  const card = trialCard(doc)
  const field = card === null ? null : findByRole(card, 'textbox', /^見逃し.* \(数\)$/)
  return field instanceof HTMLInputElement ? field : null
}

/** 「前提を変えて試す」の頭のボタン (名前の合う押せる物. 無ければ null) */
function trialButton(doc: Document, name: string): HTMLButtonElement | null {
  const card = trialCard(doc)
  const button = card === null ? null : findByRole(card, 'button', name)
  return button instanceof HTMLButtonElement && !button.disabled ? button : null
}

/** 試した前提で答え合わせを数え直した表 (答え合わせの無い結果では出ない. 無ければ null) */
export function trialCheck(doc: Document): HTMLElement | null {
  const card = trialCard(doc)
  if (card === null) return null
  for (const heading of Array.from(card.querySelectorAll('h3'))) {
    if (
      (heading.textContent ?? '').trim() === '試した前提で答え合わせを数え直す' &&
      isVisible(heading)
    )
      return heading.parentElement
  }
  return null
}

/**
 * 「調整する」の欄を開き, 「前提を変えて試す」が出るのを待つ. lines を渡すと, 欄を開くときだけ, 押す前に
 * lines.press 番目の文を, 開いた後に lines.opened 番目の文を「前提を変えて試す」の近くに出す
 */
async function openTrial(
  ctx: GuideContext,
  lines?: { press: number; opened: number },
): Promise<void> {
  const opened = await openResultFold(ctx, lines?.press)
  const card = await waitFor(
    () => trialCard(ctx.doc),
    ctx.signal,
    '「前提を変えて試す」',
    20_000,
    '「前提を変えて試す」が出ていません。損得を入れた問題で推論した結果の画面で試してください。',
  )
  if (lines && opened) await ctx.say(lines.opened, card)
}

/**
 * 見逃しの損を入れる所で, 手順の文を出す位置. cost は TRIAL_MISS_COST を入れる前, other は欄が
 * TRIAL_MISS_COST 以下なので TRIAL_MISS_COST_ELSE を入れる前 (どちらか一方だけを出す), after は入れた後
 */
interface MissCostLines {
  cost: number
  other: number
  after: number
}

/**
 * 見逃しの損に TRIAL_MISS_COST (欄がその値以下なら TRIAL_MISS_COST_ELSE) を 1 字ずつ入れ, 結論が試した前提で
 * 決め直されるのを待つ (決め直しは少し待ってから送られる. 答え合わせの無い結果では数え直しの表が出ないので,
 * 結論の文が替わるか表が出るかで見る). lines を渡すと, 入れる値に合う文を出してから入れる
 */
async function tryMissCost(ctx: GuideContext, lines?: MissCostLines): Promise<void> {
  const { doc, signal } = ctx
  await openTrial(ctx)
  const field = await waitFor(() => missField(doc), signal, '見逃しの損の欄')
  const before = conclusionCard(doc)?.textContent ?? ''
  const value = field.value.trim()
  const tried =
    (value === TRIAL_MISS_COST || value === TRIAL_MISS_COST_ELSE) &&
    trialButton(doc, '元に戻す') !== null
  if (tried) {
    // この区切りで TRIAL_MISS_COST か TRIAL_MISS_COST_ELSE を入れた後に止めて続けたときは, 試した値が欄に残って
    // いる (「元に戻す」が押せる). 入れ直さず, 入れる文も飛ばして, 試した前提で決め直されるのを待つ
    if (lines) {
      ctx.jump(lines.after)
      await ctx.say(lines.after, field)
    }
    await waitFor(
      () => trialCheck(doc) !== null || conclusionCard(doc)?.querySelector('[data-tried]') != null,
      signal,
      '試した前提の結論',
      20_000,
      '試した前提で結論を決め直せませんでした。画面の文を読んでください。',
    )
    return
  }
  // 問題の値が TRIAL_MISS_COST 以下なら, TRIAL_MISS_COST_ELSE を入れて上げる. 前に試した値を問題に反映して
  // いると欄は既に TRIAL_MISS_COST で, 同じ値を入れても結論が決め直されない. 上げたか下げたかは, 後で欄の
  // 値から見分ける (missRaised). 空の欄には TRIAL_MISS_COST を入れる
  const again = value !== '' && Number(value) <= Number(TRIAL_MISS_COST)
  if (lines) {
    if (again) ctx.jump(lines.other)
    await ctx.say(again ? lines.other : lines.cost, field)
    ctx.jump(lines.after)
  }
  await ctx.type(field, again ? TRIAL_MISS_COST_ELSE : TRIAL_MISS_COST)
  if (lines) ctx.cue(lines.after)
  await waitFor(
    () => trialCheck(doc) !== null || (conclusionCard(doc)?.textContent ?? before) !== before,
    signal,
    '試した前提の結論',
    20_000,
    '試した前提で結論を決め直せませんでした。画面の文を読んでください。',
  )
}

/**
 * 「前提を変えて試す」で案内が見逃しの損を上げたか. 案内は, 問題の値が TRIAL_MISS_COST 以下のときだけ
 * TRIAL_MISS_COST_ELSE を入れて上げ, 他は TRIAL_MISS_COST を入れて下げる (tryMissCost) ので, 欄の値で見分ける
 */
function missRaised(doc: Document): boolean {
  return missField(doc)?.value.trim() === TRIAL_MISS_COST_ELSE
}

/**
 * 試した結論を読む所 find を光らせて, 手順の最初の文を出す (読むのは使う人. 案内は何も決めない). 読む所が
 * 無ければ理由を出して止める
 */
function readTrial(find: (doc: Document) => Element | null, what: string) {
  return async (ctx: GuideContext): Promise<void> => {
    const area = find(ctx.doc)
    if (area === null)
      throw new GuideMismatch(
        `${what}が画面に出ていません。結果の画面の「前提を変えて試す」で値を動かしてから試してください。`,
      )
    await ctx.say(0, area)
  }
}

/** 「元に戻す」を押し, 問題の値に戻ったのを待つ (動かしていなければ何もしない) */
async function resetTrial(ctx: GuideContext): Promise<void> {
  const { doc, signal } = ctx
  const reset = trialButton(doc, '元に戻す')
  if (reset === null) return
  await ctx.press(reset)
  await waitFor(
    () => trialButton(doc, '元に戻す') === null,
    signal,
    '問題の値',
    20_000,
    '「元に戻す」で問題の値に戻せませんでした。画面の文を読んでください。',
  )
}

/**
 * 問題の設定の段階へ戻る (問題の設定の段階を開いていれば何もしない). line を渡すと, 段階の並びの
 * 「問題の設定」を押す前に手順の文の line 番目を出す
 */
async function goProblem(ctx: GuideContext, line?: number): Promise<void> {
  const { doc, signal } = ctx
  ctx.memo.redo = ctx.memo.redo ?? 'redo'
  if (openedProblem(doc) !== null && doc.querySelector('nav[aria-label="問いの節"]') !== null)
    return
  const link = stageLink(doc)
  if (link === null) throw new GuideMismatch('段階の並びの「問題の設定」が画面に出ませんでした。')
  if (line !== undefined) await ctx.say(line, link)
  await ctx.press(link)
  await waitFor(
    () => openedProblem(doc) !== null && doc.querySelector('nav[aria-label="問いの節"]'),
    signal,
    '問題の設定の段階',
    30_000,
  )
}

/** 5 の節の頭の「段」の欄の, 段 row (「2 段目」など) を選ぶボタン (無ければ null) */
export function partButton(doc: Document, row: string): HTMLElement | null {
  const list = findRegion(doc, '段')?.querySelector('ol[aria-label="段の並び"]')
  if (!list) return null
  for (const item of Array.from(list.querySelectorAll('li'))) {
    if (!(item.textContent ?? '').includes(row)) continue
    const button = item.querySelector<HTMLElement>('button[aria-pressed]')
    if (button !== null && isVisible(button)) return button
  }
  return null
}

/**
 * 2 段目を選ぶ所で, 手順の文を出す位置. open は 5 の節を開く前, press は 2 段目を押す前 (どちらも, その操作を
 * したときだけ出す), done は 2 段目が選ばれていることを言う文 (2 段目を指して出す)
 */
interface SecondPartLines {
  open: number
  press: number
  done: number
}

/**
 * 5 の節を開き, 「段」の欄で 2 段目を選ぶ. lines を渡すと, 操作に合わせて手順の文を出し, 最後に選ばれた
 * 2 段目を指して lines.done 番目の文を出す (既に選ばれていたときも, どこが選ばれているかを見せるため)
 */
async function selectSecondPart(ctx: GuideContext, lines?: SecondPartLines): Promise<void> {
  const { doc, signal } = ctx
  await openSection(ctx, 5, lines?.open)
  const button = await waitFor(() => partButton(doc, '2 段目'), signal, '「段」の欄の 2 段目')
  if (button.getAttribute('aria-pressed') !== 'true') {
    if (lines) {
      ctx.jump(lines.press)
      await ctx.say(lines.press, button)
    }
    await ctx.press(button)
    await waitFor(
      () => partButton(doc, '2 段目')?.getAttribute('aria-pressed') === 'true',
      signal,
      '2 段目',
      20_000,
      '2 段目を選べませんでした。「段」の欄を見てください。',
    )
  }
  if (lines) {
    ctx.jump(lines.done)
    await ctx.say(lines.done, partButton(doc, '2 段目'))
  }
}

/** 問題の設定の「調整する」の欄の, 2 段目の段のデータの「読み方を変える」 (無ければ null) */
export function reshapeButton(doc: Document): HTMLElement | null {
  const region = findRegion(doc, 'データの読み方')
  if (region === null) return null
  for (const item of Array.from(region.querySelectorAll('li'))) {
    if (!(item.textContent ?? '').includes(`「${SECOND_PART_NAME}」の段`)) continue
    const button = findByRole(item, 'button', '読み方を変える')
    if (button !== null) return button
  }
  return null
}

/**
 * 「調整する」の欄を開き, 2 段目の「読み方を変える」を押して, 読み方を決めるダイアログを開く. lines を渡すと,
 * 欄を開くときだけ lines.fold 番目の文を, 「読み方を変える」を押す前に lines.press 番目の文を出す
 */
async function openReshape(
  ctx: GuideContext,
  lines?: { fold: number; press: number },
): Promise<void> {
  const { doc, signal } = ctx
  if (namedDialog(doc, SHAPE) !== null) return
  await selectSecondPart(ctx)
  if (reshapeButton(doc) === null) {
    const fold = findByRole(doc, 'button', /^調整する/)
    if (fold === null) throw new GuideMismatch('「調整する」の欄が画面に出ませんでした。')
    if (fold.getAttribute('aria-expanded') !== 'true') {
      if (lines) await ctx.say(lines.fold, fold)
      await ctx.press(fold)
    }
  }
  const button = await waitFor(
    () => reshapeButton(doc),
    signal,
    `「${SECOND_PART_NAME}」の段の「読み方を変える」`,
  )
  if (lines) {
    ctx.jump(lines.press)
    await ctx.say(lines.press, button)
  }
  await ctx.press(button)
  await waitFor(() => namedDialog(doc, SHAPE), signal, '「読み方を決める」のダイアログ', 30_000)
}

/**
 * 読み方を決めるダイアログの, 1 番目の作る列の「比べる値」の欄 (無ければ null). 作る列の欄の名前は ML-EDA の表が
 * 持つので, 写さずに欄の並びで探す (文の欄は, 作る列の名前, 比べる値の順)
 */
export function deriveValueField(doc: Document): HTMLInputElement | HTMLTextAreaElement | null {
  const rule = namedDialog(doc, SHAPE)?.querySelector<HTMLElement>('[aria-label="1 番目の作る列"]')
  if (!rule) return null
  const texts = Array.from(rule.querySelectorAll('input')).filter(
    (item) => isTextField(item) && isVisible(item),
  )
  const value = texts.length > 1 ? (texts.at(-1) ?? null) : null
  return isTextField(value) ? value : null
}

/** 読み方を決めるダイアログの「この読み方で読む」 (無ければ null) */
function readButton(doc: Document): HTMLElement | null {
  const dialog = namedDialog(doc, SHAPE)
  return dialog === null ? null : findByRole(dialog, 'button', 'この読み方で読む')
}

/**
 * 読み方を決めるダイアログで, 作る列 umbrella の比べる値を REDO_DERIVE_VALUE にして「この読み方で読む」を押し,
 * ダイアログが閉じるのを待つ (ダイアログが閉じていれば, 「読み方を変える」から開き直す). lines を渡すと,
 * 比べる値を入れる前に lines.value 番目の文を, 「この読み方で読む」を押す前に lines.read 番目の文を出す
 */
async function redoDerive(
  ctx: GuideContext,
  lines?: { value: number; read: number },
): Promise<void> {
  const { doc, signal } = ctx
  await openReshape(ctx)
  const dialog = await waitFor(
    () => namedDialog(doc, SHAPE),
    signal,
    '「読み方を決める」のダイアログ',
  )
  if (dialog.querySelector('[aria-label="1 番目の作る列"]') === null)
    throw new GuideMismatch('作る列の欄が画面に出ませんでした。')
  const value = deriveValueField(doc)
  if (value === null) throw new GuideMismatch('作る列の「比べる値」が画面に出ませんでした。')
  if (lines) await ctx.say(lines.value, value)
  await ctx.type(value, REDO_DERIVE_VALUE)
  const read = readButton(doc)
  if (read === null) throw new GuideMismatch('「この読み方で読む」が画面に出ませんでした。')
  if (lines) await ctx.say(lines.read, read)
  await ctx.press(read)
  // 保存先にコピーして読み直すので, 問いの待ちより長く待つ
  await waitFor(
    () => namedDialog(doc, SHAPE) === null,
    signal,
    '読み直したデータ',
    60_000,
    'データを読み直せませんでした。ダイアログの文を読んでください。',
  )
}

/** 書き出すダイアログの「実験の名前」の欄 (無ければ null) */
export function experimentName(doc: Document): HTMLInputElement | null {
  const dialog = namedDialog(doc, EXPORT)
  const field = dialog === null ? null : findByRole(dialog, 'textbox', /^実験の名前/)
  return field instanceof HTMLInputElement ? field : null
}

/**
 * 「実験の名前」に REDO_EXPERIMENT_NAME を入れ, 「書き出して次の段階へ」で書き出す. lines を渡すと, 入れる前に
 * lines.name 番目の文を欄の近くに出す. press と after は exportAndGo に渡す文の位置
 */
async function exportRedo(
  ctx: GuideContext,
  lines?: { name: number; press: number; after: number },
): Promise<void> {
  const { doc, signal } = ctx
  // 書き出してデータの分析の段階へ移った後なら済み
  if (namedDialog(doc, EXPORT) === null && onPath(doc, /^\/data(\/|$)/)) return
  const field = await waitFor(() => experimentName(doc), signal, '「実験の名前」の欄')
  if (lines) await ctx.say(lines.name, field)
  await ctx.type(field, REDO_EXPERIMENT_NAME)
  await exportAndGo(ctx, lines && { press: lines.press, after: lines.after })
}

/**
 * 4 章と 5 章の部品 (openPartData, pickSource, runChain) に渡す ctx. 部品が要素を押す前に before を呼ぶ. 部品は
 * 4 章と 5 章と同じ物を使い, 6 章では, 案内が押した所の文を押す要素に合わせて出すため (5 章の部品が渡す文の
 * 位置は 5 章の文の並びに合わせてあり, 6 章の文の並びと違うため)
 */
function aroundPress(
  ctx: GuideContext,
  before: (element: HTMLElement) => Promise<void>,
): GuideContext {
  return {
    ...ctx,
    press: async (element) => {
      await before(element)
      await ctx.press(element)
    },
  }
}

/**
 * 作り直した 2 段目のデータの画面を, 4 章と同じ openPartData で開く. 次にすることのバーの 2 段目のボタンを押す
 * ときは, ボタンの名前が「学習のプロジェクトへ書き出す」なら lines.named 番目の文を, 他の名前なら lines.other
 * 番目の文を出す. 開いたら, 次の区切りで最初に押す「学習のプロジェクトへ書き出す」の近くに lines.opened 番目の
 * 文を出す
 */
async function openRedoData(
  ctx: GuideContext,
  lines: { named: number; other: number; opened: number },
): Promise<void> {
  const { doc } = ctx
  await openPartData(
    aroundPress(ctx, async (element) => {
      if (element !== barLink(doc, 1)) return
      const named = (element.textContent ?? '').trim() === DATASET_EXPORT
      if (!named) ctx.jump(lines.other)
      await ctx.say(named ? lines.named : lines.other, element)
    }),
    1,
  )
  const region = findRegion(doc, DATASET_EXPORT)
  ctx.jump(lines.opened)
  await ctx.say(
    lines.opened,
    region === null ? null : (findByRole(region, 'button', DATASET_EXPORT) ?? region),
  )
}

/**
 * 推論するデータを確認する所で, 手順の文を出す位置. kept は前に推論したファイルが選ばれているとき, readable は
 * そのファイルを学習のときの読み方で読めたとき, empty はファイルが選ばれていないとき, unreadable は読めない
 * とき, open と own は「選ぶ」を押す前 (own はファイルを選ぶのが使う人だと伝える文), ready は推論するデータが
 * 決まった後
 */
interface KeepSourceLines {
  kept: number
  readable: number
  empty: number
  unreadable: number
  open: number
  own: number
  ready: number
}

/**
 * 段をつなぐ画面の推論するデータ. 前に推論したファイルが選ばれ, 学習のときの読み方で読めていれば, そのまま
 * 進む. 選ばれていないか読めなければ, 5 章と同じく使う人が選ぶのを待つ. lines を渡すと, 起きたことに合う
 * 手順の文だけを出す
 */
async function keepSource(ctx: GuideContext, lines?: KeepSourceLines): Promise<void> {
  const { doc, signal } = ctx
  if (onPath(doc, RESULT)) return
  await openChain(ctx)
  const field = await waitFor(() => sourceField(doc), signal, '「推論するデータ」の欄', 30_000)
  if (missingBundle(doc)) throw new GuideMismatch(NO_BUNDLE)
  // 「次へ」を待つ間に, 使う人がファイルを選ぶダイアログを開いていれば, 選ぶのを待つ
  if (sourcePicker(doc) === null) {
    if (field.value.trim() !== '') {
      if (lines) await ctx.say(lines.kept, field)
      const state = await waitFor(
        () => readingState(doc),
        signal,
        '推論するデータの確認',
        60_000,
        '推論するデータを確認できませんでした。画面の文を読んでください。',
      )
      if (state === 'readable') {
        if (lines) {
          await ctx.say(lines.readable, readingBox(doc) ?? field)
          ctx.jump(lines.ready)
        }
        return
      }
      if (lines) {
        ctx.jump(lines.unreadable)
        await ctx.say(lines.unreadable, readingBox(doc) ?? field)
      }
    } else if (lines) {
      ctx.jump(lines.empty)
      await ctx.say(lines.empty, field)
    }
  }
  await pickSource(
    lines
      ? aroundPress(ctx, async (element) => {
          if (element !== sourceButton(doc)) return
          ctx.jump(lines.open)
          await ctx.say(lines.open, element)
          // 押す文に続けて, ファイルを選ぶのが使う人だと出しておく (5 章と同じ)
          await ctx.say(lines.own, element)
        })
      : ctx,
  )
  if (lines) ctx.jump(lines.ready)
}

/**
 * 作り直した問題で, 5 章と同じ runChain で段をつないで推論し, 推論したことを記録する. lines を渡すと,
 * 「段をつないで推論する」を案内が押すときだけ lines.press 番目と lines.chained 番目の文を出し, 結果の画面が
 * 開いたら lines.opened 番目の文を, 次の手順で最初に押す「調整する」の近くに出す (「次へ」を待つ間にそこを
 * 光らせるため)
 */
async function runRedo(
  ctx: GuideContext,
  lines?: { press: number; chained: number; opened: number },
): Promise<void> {
  const { doc } = ctx
  const inferred = !onPath(doc, RESULT)
  let pressed = false
  await runChain(
    lines
      ? aroundPress(ctx, async (element) => {
          if (element !== runChainButton(doc)) return
          pressed = true
          await ctx.say(lines.press, element)
          // 押す文に続けて, 押した後に推論が何をするかを出しておく (5 章と同じ)
          await ctx.say(lines.chained, element)
        })
      : ctx,
  )
  ctx.memo.redo = 'inferred'
  if (!lines || !inferred) return
  if (!pressed) ctx.jump(lines.opened)
  // 「調整する」は結論の後に出るので, 少し待つ. 出なければ光らせずに文だけを出す
  const asked = Date.now()
  const fold = await waitFor(
    () => nameButton(doc) ?? resultFold(doc) ?? (Date.now() - asked > 5_000 ? 'late' : null),
    ctx.signal,
    '「調整する」の欄',
  )
  await ctx.say(lines.opened, fold === 'late' ? null : fold)
}

/** 結果の画面の「調整する」の欄の, 名前の案を名前にするボタン (無ければ null) */
export function nameButton(doc: Document): HTMLElement | null {
  return onResult(doc) ? findByRole(doc, 'button', 'この名前にする') : null
}

/**
 * 結果の画面の「調整する」の欄を開き, 名前の案があれば「この名前にする」を押す. lines を渡すと, 欄を開くとき
 * だけ lines.fold 番目の文を, 「この名前にする」を押す前に lines.press 番目の文を出す
 */
async function nameResult(
  ctx: GuideContext,
  lines?: { fold: number; press: number; named: number },
): Promise<void> {
  const { doc, signal } = ctx
  await openResultFold(ctx, lines?.fold)
  // 名前の欄は「調整する」の欄の頭にある. 案が無い (名前を付けた後, 前の結果と違いが無い) ときは押さない
  await waitFor(() => nameButton(doc) ?? findText(doc, '名前:'), signal, '名前の欄')
  const button = nameButton(doc)
  if (lines) ctx.jump(button === null ? lines.named : lines.press)
  if (button === null) return
  if (lines) await ctx.say(lines.press, button)
  await ctx.press(button)
  await waitFor(
    () => nameButton(doc) === null,
    signal,
    '結果の名前',
    20_000,
    '結果に名前を付けられませんでした。画面の文を読んでください。',
  )
}

/** 結果の画面の見出しの上のパンくずの, 問題の名前 (段をつなぐ画面へのリンク. 無ければ null) */
export function chainCrumb(doc: Document): HTMLElement | null {
  if (!onResult(doc)) return null
  const nav = doc.querySelector('nav[aria-label="パンくず"]')
  if (nav === null) return null
  const name = problemName(doc)
  if (name !== null) {
    const link = findByRole(nav, 'link', name)
    if (link !== null) return link
  }
  // 問題の名前が読めないときは, 段階の名前の次のリンク (最後のリンク) を使う
  const links = Array.from(nav.querySelectorAll<HTMLElement>('a[href]')).filter(isVisible)
  return links.length > 1 ? (links.at(-1) ?? null) : null
}

/**
 * 段をつなぐ画面が描かれたか. URL が替わった直後は, 前の結果の画面がまだ残る. 結果の画面にも「詳しく見る」の
 * 欄があるので, URL だけで見ると, 消える前の画面の欄を押してしまう
 */
function chainDrawn(doc: Document): boolean {
  return (
    onPath(doc, CHAIN) &&
    (findByRole(doc, 'button', RUN_CHAIN) ?? findByRole(doc, 'button', RUNNING_CHAIN)) !== null
  )
}

/** パンくずの問題の名前で, 段をつなぐ画面へ移る. line を渡すと, 押す前に手順の文の line 番目を出す */
async function goChain(ctx: GuideContext, line?: number): Promise<void> {
  const { doc, signal } = ctx
  if (onPath(doc, CHAIN)) return
  const link = await waitFor(() => chainCrumb(doc), signal, 'パンくずの問題の名前')
  if (line !== undefined) await ctx.say(line, link)
  await ctx.press(link)
  await waitFor(
    () => chainDrawn(doc),
    signal,
    '段をつなぐ画面',
    30_000,
    '段をつなぐ画面が開きませんでした。',
  )
}

/** 段をつなぐ画面の「この問題の結果」の枠 (無ければ null) */
export function chainResults(doc: Document): HTMLElement | null {
  return onPath(doc, CHAIN) ? findRegion(doc, 'この問題の結果') : null
}

/** 結果を比べるチェックの名前 (「<名前> (<時刻>) の結果を比べる」) */
const COMPARE_BOX = /の結果を比べる$/
/** 選んだ結果の比べの画面へ移るボタン (後ろに選んだ数が付く) */
const COMPARE_BUTTON = /^選んだ結果を比べる/

/** 「この問題の結果」の上の 2 つの, 結果を比べるチェック (2 つ並んでいなければ null) */
function newestBoxes(doc: Document): HTMLInputElement[] | null {
  const region = chainResults(doc)
  if (region === null) return null
  const found = Array.from(region.querySelectorAll<HTMLInputElement>('input[type="checkbox"]'))
    .filter((box) => isVisible(box) && COMPARE_BOX.test(accessibleName(box)))
    .slice(0, 2)
  return found.length === 2 ? found : null
}

/**
 * 結果を比べる所で, 手順の文を出す位置. fold は「詳しく見る」を開く前, check はチェックを入れる前, press は
 * 「選んだ結果を比べる」を押す前. fold と check は, その操作をしたときだけ出す
 */
interface CompareLines {
  fold: number
  check: number
  press: number
}

/**
 * 段をつなぐ画面の「詳しく見る」を開き, 「この問題の結果」で新しい 2 つ (作り直した結果と, その前の結果) に
 * チェックを入れて, 「選んだ結果を比べる」を押す. 一覧は新しい順なので, 上の 2 つを選ぶ. lines を渡すと,
 * 操作に合わせて手順の文を出す
 */
async function compareResults(ctx: GuideContext, lines?: CompareLines): Promise<void> {
  const { doc, signal } = ctx
  if (onPath(doc, COMPARE)) return
  if (!onPath(doc, CHAIN)) throw new GuideMismatch('段をつなぐ画面が開いていません。')
  await waitFor(
    () => chainDrawn(doc),
    signal,
    '段をつなぐ画面',
    30_000,
    '段をつなぐ画面が開きませんでした。',
  )
  if (chainResults(doc) === null) {
    const fold = findByRole(doc, 'button', /^詳しく見る/)
    if (fold === null) throw new GuideMismatch('「詳しく見る」の欄が画面に出ませんでした。')
    if (fold.getAttribute('aria-expanded') !== 'true') {
      if (lines) await ctx.say(lines.fold, fold)
      await ctx.press(fold)
    }
  }
  const boxes = await waitFor(
    () => newestBoxes(doc),
    signal,
    '「この問題の結果」の 2 つの結果',
    30_000,
    '「この問題の結果」に結果が 2 つ並んでいません。作り直した問題で推論してから試してください。',
  )
  const unchecked = boxes.filter((box) => !box.checked)
  if (lines && unchecked.length > 0) {
    ctx.jump(lines.check)
    await ctx.say(lines.check, unchecked[0])
  }
  for (const box of unchecked) await ctx.press(box)
  const go = await waitFor(
    () => {
      const region = chainResults(doc)
      const button = region === null ? null : findByRole(region, 'button', COMPARE_BUTTON)
      return button instanceof HTMLButtonElement && !button.disabled ? button : null
    },
    signal,
    '「選んだ結果を比べる」',
  )
  if (lines) {
    if (unchecked.length === 0) ctx.jump(lines.press)
    await ctx.say(lines.press, go)
  }
  await ctx.press(go)
  await waitFor(() => changesCard(doc), signal, '「何が違うか」', 30_000)
}

/** 比べの画面の「何が違うか」の枠 (無ければ null) */
export function changesCard(doc: Document): HTMLElement | null {
  return onPath(doc, COMPARE) ? findRegion(doc, '何が違うか') : null
}

/** 比べの画面の表の「比べる相手との損の差」の行 (無ければ null) */
export function gapRow(doc: Document): HTMLElement | null {
  if (!onPath(doc, COMPARE)) return null
  for (const header of Array.from(doc.querySelectorAll<HTMLElement>('th[scope="row"]'))) {
    if ((header.textContent ?? '').trim().startsWith('比べる相手との損の差') && isVisible(header))
      return header.closest('tr')
  }
  return null
}

/**
 * 比べの画面の読む所 find を光らせて, 手順の最初の文を出す (どちらを採るかは使う人が決める). 読む所が無ければ
 * 理由を出して止める
 */
function readCompare(find: (doc: Document) => Element | null, what: string) {
  return async (ctx: GuideContext): Promise<void> => {
    const area = find(ctx.doc)
    if (area === null)
      throw new GuideMismatch(
        `${what}が画面に出ていません。結果どうしの比べの画面を開いてから試してください。`,
      )
    await ctx.say(0, area)
  }
}

// 6 章 (前提と条件を変える) の台本. 5 章の結果の画面で損の比を動かして戻し, 傘の決め方を 5 mm にして 2 段目を
// 作り直し, 推論した 2 つの結果を比べの画面で並べるまで. 3 章と 4 章と同じく, 欄の手順の見出しごとに区切り
// (GuidePart) を並べ, joinParts で 1 つの手順にする. 区切りは, 今の画面が手順の place より先なら飛ばす (chapter6)

/** 損の比を動かして, 元に戻す */
const TRY_COST: readonly GuidePart[] = [
  {
    lines: [
      '結果の画面で、損の比を動かしてみます。',
      'たたんだ「調整する」の欄を開きます。',
      '「決めた前提」と「前提を変えて試す」が出ます。',
    ],
    target: resultFold,
    // 欄が開いていれば, 最初に入れるのは見逃しの損の欄
    firstTarget: (doc) => {
      const fold = resultFold(doc)
      return fold?.getAttribute('aria-expanded') === 'true' ? (missField(doc) ?? fold) : fold
    },
    run: chapter6(0, (ctx) => openTrial(ctx, { press: 1, opened: 2 })),
  },
  {
    lines: [
      '「前提を変えて試す」で、見逃しの損を動かします。',
      `見逃しの損を ${TRIAL_MISS_COST} にします。`,
      `問題の値が ${TRIAL_MISS_COST} 以下なので、${TRIAL_MISS_COST_ELSE} を入れます。`,
      '数の欄に値を入れると、結論が決め直されます。',
      '結果と問題は変わりません。',
    ],
    target: (doc) => missField(doc) ?? trialCard(doc),
    run: chapter6(0, (ctx) => tryMissCost(ctx, { cost: 1, other: 2, after: 3 })),
  },
  {
    lines: [
      '「結論」の欄を読みます。',
      '試した結論には、試しただけだという文が添えて出ます。',
      '結論の答えが替わったかを見ます。',
    ],
    target: conclusionCard,
    run: chapter6(0, readTrial(conclusionCard, '「結論」')),
  },
  {
    lines: [
      '「試した前提で答え合わせを数え直す」の表を読みます。',
      '見逃しの損を上げると、境目の確率が下がります。',
      '境目の確率が下がると、持っていく日は同じか多くなります。',
      '見逃しの損を下げると、境目の確率が上がります。',
      '境目の確率が上がると、持っていく日は同じか少なくなります。',
      '傘を持っていくと答えた日の数を見ます。',
      '日の数が試す前とどう変わったかを見ます。',
    ],
    target: (doc) => trialCheck(doc) ?? trialCard(doc),
    run: chapter6(0, async (ctx) => {
      await readTrial((doc) => trialCheck(doc) ?? trialCard(doc), '数え直した表')(ctx)
      // 見逃しの損を上げたか下げたかに合う文だけを出す (問題の値が TRIAL_MISS_COST 以下で, 案内が
      // TRIAL_MISS_COST_ELSE に上げたときに, 下げたときの文を出さないようにするため)
      if (missRaised(ctx.doc)) {
        await ctx.say(2)
        ctx.jump(5)
      } else ctx.jump(3)
    }),
  },
  {
    lines: [
      '試した値を採るかは、あなたが決めます。',
      '採るなら、「この値を問題に反映する」を押してください。',
      '問題の設定の損得が、試した値に書き換わります。',
      '次の推論から、試した値が使われます。',
      '案内は「この値を問題に反映する」を押しません。',
    ],
    target: (doc) => trialButton(doc, 'この値を問題に反映する') ?? trialCard(doc),
    run: chapter6(
      0,
      readTrial(
        (doc) => trialButton(doc, 'この値を問題に反映する') ?? trialCard(doc),
        '「前提を変えて試す」',
      ),
    ),
  },
  {
    lines: ['「元に戻す」を押します。', '見逃しの損は、問題の値に戻っています。'],
    target: (doc) => trialButton(doc, '元に戻す'),
    run: chapter6(0, resetTrial),
  },
]

/** 問題の設定の段階へ戻り, 2 段目の読み方の比べる値を変える */
const CHANGE_RULE: readonly GuidePart[] = [
  {
    lines: [
      `次は、傘の決め方を ${SHAPE_DERIVE.value} mm から ${REDO_DERIVE_VALUE} mm にします。`,
      '問題の設定の段階へ戻ります。',
      '上のバーの段階の並びで、「問題の設定」を押します。',
    ],
    target: stageLink,
    run: chapter6(1, (ctx) => goProblem(ctx, 2)),
  },
  {
    lines: [
      `5 の節で、2 段目「${SECOND_PART_NAME}」を選びます。`,
      '5 の節を開きます。',
      `「段」の欄で、2 段目「${SECOND_PART_NAME}」を押します。`,
      `「段」の欄で、2 段目「${SECOND_PART_NAME}」が選ばれています。`,
    ],
    target: (doc) => partButton(doc, '2 段目'),
    firstTarget: (doc) => partButton(doc, '2 段目') ?? sectionEntry(doc, 5),
    run: chapter6(1, (ctx) => selectSecondPart(ctx, { open: 1, press: 2, done: 3 })),
  },
  {
    lines: [
      '「調整する」の欄で、2 段目のデータの読み方を変えます。',
      '「調整する」の欄を開きます。',
      `データの読み方の「${SECOND_PART_NAME}」の段で、「読み方を変える」を押します。`,
      '「読み方を決める」のダイアログが開きました。',
    ],
    target: (doc) => reshapeButton(doc) ?? findByRole(doc, 'button', /^調整する/),
    run: chapter6(1, (ctx) => openReshape(ctx, { fold: 1, press: 2 })),
  },
  {
    lines: [
      `作る列 ${SHAPE_DERIVE.name} の「比べる値」を変えます。`,
      `「比べる値」を ${REDO_DERIVE_VALUE} にします。`,
      `降水量が ${REDO_DERIVE_VALUE} mm 以上の日を、傘が要る日にします。`,
      '「この読み方で読む」を押します。',
      '2 段目のデータを、新しい読み方で読み直しました。',
    ],
    target: readButton,
    firstTarget: deriveValueField,
    run: chapter6(1, (ctx) => redoDerive(ctx, { value: 1, read: 3 })),
  },
]

/** 4 章の区切り part を, 6 章で 2 段目を作り直す所として, 今の画面が手順の place より先なら飛ばす形にする */
function redoPart(place: number, part: GuidePart): GuidePart {
  return { ...part, run: chapter6(place, part.run) }
}

/** 2 段目を書き出し直し, 4 章と同じ区切りで学習して判定を読む */
const RETRAIN: readonly GuidePart[] = [
  {
    lines: [
      '2 段目を書き出して、学習までやり直します。',
      '5 の節を開きます。',
      '「段」の欄は、節の頭にあります。',
      `2 段目「${SECOND_PART_NAME}」の行の「書き出す」を押します。`,
    ],
    target: (doc) => exportButton(doc, '2 段目'),
    firstTarget: (doc) => exportButton(doc, '2 段目') ?? sectionEntry(doc, 5),
    run: chapter6(1, (ctx) => openExport(ctx, '2 段目', { open: 1, region: 2, press: 3 })),
  },
  {
    // 最初の文は, 止めて続けたときに使う人が先に書き出していて案内が何もしないときも合う文にする (手順の
    // 最初の文は流し始めたときに出るため)
    lines: [
      '作り直した 2 段目に、実験の名前を付けます。',
      `「実験の名前」に「${REDO_EXPERIMENT_NAME}」と入れます。`,
      '「書き出して次の段階へ」を押します。',
      '前に書き出した場所に、書き出し直します。',
      'データの分析の段階へ移りました。',
    ],
    target: experimentName,
    run: chapter6(1, (ctx) => exportRedo(ctx, { name: 1, press: 2, after: 3 })),
  },
  {
    lines: [
      '2 段目のデータの画面を開きます。',
      `次にすることの「${DATASET_EXPORT}」を押します。`,
      '次にすることのバーの、2 段目のボタンを押します。',
      'ここが 2 段目のデータの画面です。',
    ],
    target: (doc) => barLink(doc, 1) ?? findRegion(doc, DATASET_EXPORT),
    run: chapter6(2, (ctx) => openRedoData(ctx, { named: 1, other: 2, opened: 3 })),
  },
  ...[
    exportPart(1, ['ここからは、4 章と同じ手順で学習まで進めます。']),
    MODEL_PART,
    INPUTS_PART,
    SAVE_PART,
    TRAIN_STAGE_PART,
    startPart(REDO_TRAINING_TEXTS),
    RUN_PART,
    verdictPart([
      '作り直した 2 段目の、判定のカードを読みます。',
      '傘の決め方を変えると、比べる相手の当たり方も変わります。',
      '指標だけでなく、比べる相手との差を見ます。',
    ]),
  ].map((part) => redoPart(4, part)),
]

/** 作り直した問題で, 前に推論したファイルを使ってもう一度推論する */
const INFER_AGAIN: readonly GuidePart[] = [
  {
    lines: [
      '作り直した問題で、もう一度推論します。',
      '「推論の段階へ」を押します。',
      '「推論の段階へ」が無いので、段階の並びの「推論」を押します。',
      '作り直した実験の推論パッケージが登録されます。',
      '一覧の「段に分けた問題」から、作り直した問題を開きます。',
      '段をつなぐ画面が開きました。',
    ],
    // 判定が赤の実験では, 最初に押すのは使う人が決める「承知の上で進む」. 段をつなぐ画面か結果の画面で始めた
    // (この区切りで何もしない) ときは, 段階の並びの「推論」を光らせない
    target: (doc) =>
      findByRole(doc, 'button', PROCEED) ??
      (onPath(doc, CHAIN) || onPath(doc, RESULT) ? null : inferEntry(doc, true)),
    // 推論の段階の操作と, 押した所に合わせて出す文は 5 章と同じ goInfer に任せる (文の位置も 5 章と同じ並び)
    run: chapter6(5, (ctx) =>
      goInfer(ctx, { press: 1, nav: 2, registered: 3, list: 4, opened: 5 }),
    ),
  },
  {
    lines: [
      '「推論するデータ」を確認します。',
      '前に推論したファイルが選ばれています。',
      '学習のときと同じ読み方で読めます。',
      'ファイルが選ばれていません。',
      '選ばれたファイルは、学習のときと同じ読み方で読めません。',
      '「推論するデータ」の「選ぶ」を押します。',
      'ファイルはあなたが選びます。',
      '「推論するデータ」が決まりました。',
    ],
    target: (doc) => sourceField(doc) ?? sourceButton(doc),
    run: chapter6(5, (ctx) =>
      keepSource(ctx, {
        kept: 1,
        readable: 2,
        empty: 3,
        unreadable: 4,
        open: 5,
        own: 6,
        ready: 7,
      }),
    ),
  },
  {
    lines: [
      '段をつないで推論し、結果を出します。',
      `「${RUN_CHAIN}」を押します。`,
      '前の段の予測を、次の段の入力に渡します。',
      '推論が終わり、結果の画面が開きました。',
    ],
    target: runChainButton,
    run: chapter6(5, (ctx) => runRedo(ctx, { press: 1, chained: 2, opened: 3 })),
  },
]

/** 作り直した結果に名前を付け, 前の結果と比べの画面で並べて読む */
const COMPARE_TWO: readonly GuidePart[] = [
  {
    lines: [
      '作り直した結果に、名前を付けます。',
      '結果の画面の「調整する」の欄を開きます。',
      '名前の案の「この名前にする」を押します。',
      '後で結果を並べたときに、見分けやすくなります。',
    ],
    target: (doc) => nameButton(doc) ?? resultFold(doc),
    run: chapter6(7, (ctx) => nameResult(ctx, { fold: 1, press: 2, named: 3 })),
  },
  {
    lines: [
      '段をつなぐ画面へ移ります。',
      '見出しの上のパンくずで、問題の名前を押します。',
      '段をつなぐ画面が開きました。',
    ],
    target: chainCrumb,
    run: chapter6(7, (ctx) => goChain(ctx, 1)),
  },
  {
    lines: [
      '2 つの結果を、比べの画面で並べます。',
      '「詳しく見る」の欄を開きます。',
      '「この問題の結果」で、新しい 2 つにチェックを入れます。',
      '新しい 2 つは、作り直した結果と 5 章の結果です。',
      '「選んだ結果を比べる」を押します。',
      '結果どうしの比べの画面が開きました。',
    ],
    target: (doc) => chainResults(doc) ?? findByRole(doc, 'button', /^詳しく見る/),
    run: chapter6(8, (ctx) => compareResults(ctx, { fold: 1, check: 2, press: 4 })),
  },
  {
    lines: [
      '「何が違うか」を読みます。',
      '2 つの結果で、変えた所が出ます。',
      '変えた所は、この章のとおりなら傘の決め方です。',
    ],
    target: changesCard,
    run: chapter6(9, readCompare(changesCard, '「何が違うか」')),
  },
  {
    lines: [
      '「比べる相手との損の差」の行を読みます。',
      '傘の決め方を変えると、何を当てるかが変わります。',
      'そのため、損は別の物差しになります。',
      '損の数は、そのまま並べて比べられません。',
      '結果ごとに、比べる相手にどれだけ勝ったかで比べます。',
      `${SHAPE_DERIVE.value} mm と ${REDO_DERIVE_VALUE} mm のどちらを採るかは、あなたが決めます。`,
    ],
    target: (doc) => gapRow(doc) ?? changesCard(doc),
    run: chapter6(
      9,
      readCompare((doc) => gapRow(doc) ?? changesCard(doc), '比べの表'),
    ),
  },
]

/**
 * 6 章の手順の中の区切り. 欄の手順の見出し 1 つが, 区切りの 1 つの組に当たる (単体テストで区切りごとに
 * 確かめるため)
 */
export const CHAPTER6_PARTS: readonly (readonly GuidePart[])[] = [
  TRY_COST,
  CHANGE_RULE,
  RETRAIN,
  INFER_AGAIN,
  COMPARE_TWO,
]

/**
 * 6 章の台本. 欄の手順の見出し 1 つに 1 つの手順を当て (1 回の「次へ」で見出し 1 つが流れる), 最後に止まる
 * 手順を置く. 見出しと「次へ」の区切りを合わせ, 案内が見出しを行ったり来たりしないようにするため
 */
export const CHAPTER6_GUIDE: readonly GuideStep[] = [
  ...CHAPTER6_PARTS.map((parts, panelStep) => joinParts(parts, panelStep)),
  {
    panelStep: 4,
    lines: [
      '6 章の案内はここまでです。',
      '損の比を動かして、元に戻しました。',
      '傘の決め方を変えて、2 段目を作り直しました。',
      '作り直した結果を、前の結果と並べました。',
      'どちらを採るかを決めてください。',
      '7 章へは、欄の「次の章」を押して進んでください。',
    ],
    target: () => null,
    // 画面を操作しない手順なので, 文を全て順に出す (何も操作しなかった手順は最後の文だけを出すため)
    run: (ctx) => ctx.say(5),
    handOff: true,
  },
]

/** 上部のバーの段階の並びの「問題の設定」 (無ければ null) */
function stageLink(doc: Document): HTMLElement | null {
  const nav = doc.querySelector('nav[aria-label="段階"]')
  return nav === null ? null : findByRole(nav, 'link', /問題の設定/)
}

/** 章の番号ごとの台本 (台本の無い章は欄の手順だけで進める) */
const GUIDES: Readonly<Record<number, readonly GuideStep[]>> = {
  0: CHAPTER0_GUIDE,
  1: CHAPTER1_GUIDE,
  2: CHAPTER2_GUIDE,
  3: CHAPTER3_GUIDE,
  4: CHAPTER4_GUIDE,
  5: CHAPTER5_GUIDE,
  6: CHAPTER6_GUIDE,
  7: CHAPTER7_GUIDE,
}

/** 章の番号の台本 (null は付録. 無ければ null) */
export function guideFor(chapterNumber: number | null): readonly GuideStep[] | null {
  return chapterNumber === null ? APPENDIX_GUIDE : (GUIDES[chapterNumber] ?? null)
}
