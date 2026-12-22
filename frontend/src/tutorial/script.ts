import {
  LATER_ADJUSTED,
  SECOND_PART_NAME,
  SHAPE_DERIVE,
  SHAPE_NAMES,
  SHAPE_UNUSED,
  UMBRELLA_NAME,
  umbrellaAnswer,
} from './answers.ts'
import {
  GuideMismatch,
  accessibleName,
  findByRole,
  findRegion,
  isTextField,
  isVisible,
  namedDialog,
  nearestByRole,
  nextQuestionId,
  questionField,
  selectValue,
  waitFor,
} from './driver.ts'

/**
 * 画面の案内の台本 (docs/DESIGN.md の 12 の節の「画面の案内」). 1 回の「次へ」で 1 つの手順を進める.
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
  /** 要素を光らせて, 見て分かる間だけ待つ */
  point: (element: Element) => Promise<void>
  /** 要素を光らせて, 値を 1 字ずつ入れる */
  type: (element: HTMLInputElement | HTMLTextAreaElement, text: string) => Promise<void>
  /** 要素を光らせてから押す */
  press: (element: HTMLElement) => Promise<void>
  /**
   * 使う人がする所 (ファイルを選ぶ, 使う人が決める確認) を光らせ, 吹き出しに text を出して, done が true を
   * 返すまで待つ. 待つ間は, 使う人が画面を触っても止めない. 光らせる所は target で探し直す
   */
  waitUser: (
    target: (doc: Document) => Element | null,
    text: string,
    done: () => boolean,
  ) => Promise<void>
  /** 案内を始めてから覚えておく値 (案内を始め直すと空に戻る) */
  memo: GuideMemo
}

/** 案内を始めてから覚えておく値 */
export interface GuideMemo {
  /** 案内が作った問題の識別子 (まだ作っていなければ null) */
  problem: string | null
}

/** 台本の手順の 1 つ */
export interface GuideStep {
  /** 吹き出しに出す, この手順でアプリがすること (画面の文) */
  text: string
  /** チュートリアルの欄の手順の並びで, この手順に当たる行の位置 (0 から) */
  panelStep: number
  /** 「次へ」を待つ間に光らせる所 (無ければ null) */
  target: (doc: Document) => Element | null
  /** 「次へ」を押したときにアプリがすること */
  run: (ctx: GuideContext) => Promise<void>
  /**
   * 最後に光らせて止まる手順 (アプリは何もせず, 使う人に任せる所) か. 吹き出しには「次へ」を出さず,
   * 文と「案内を閉じる」だけを出す
   */
  handOff?: boolean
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

/** 問いの節 section を開く */
async function openSection(ctx: GuideContext, section: number): Promise<void> {
  const { doc, signal } = ctx
  const now = currentSection(doc)
  if (now === section) return
  // 前の節を終えたところなら節の終わりの「先へ進む」を, それ以外は節の一覧の節を押す
  const forward = now === section - 1 ? findByRole(doc, 'button', '先へ進む') : null
  const nav = doc.querySelector('nav[aria-label="問いの節"]')
  const listed = nav ? findByRole(nav, 'button', new RegExp(`^${section}(?!\\d)`)) : null
  const button = forward ?? listed
  if (button === null)
    throw new GuideMismatch(`${section} の節へ進むボタンが画面に出ませんでした。`)
  await ctx.press(button)
  await waitFor(() => currentSection(doc) === section, signal, `${section} の節`)
}

/** 3 の節の要因と打ち手の行 */
interface LeverRow {
  cause: string
  lever: string
  ml: boolean
}

/** 3 の節の「課題を生んでいる要因と、打ち手は何ですか」に行ごとに入れて「保存」を押す */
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
    const lever = findByRole(doc, 'textbox', `打ち手 ${number}`)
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
      await ctx.point(field)
      selectValue(field, link.column)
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
  if (field.value !== type) {
    await ctx.point(field)
    selectValue(field, type)
  }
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
    if (input instanceof HTMLSelectElement) {
      await ctx.point(input)
      selectValue(input, String(item))
    } else if (isTextField(input)) await ctx.type(input, String(item))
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
    await ctx.point(field)
    selectValue(field, String(value))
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

/**
 * 段 part の「データを入れる」を押してファイルを選ぶダイアログを開き, 使う人がファイルを選ぶのを待つ.
 * 選ぶと読み方を決めるダイアログが開くか, 手元のデータの問いに答えが入るので, そこで手順を終える
 * (ファイルの場所はアプリが知らないので, 選ぶのは使う人)
 */
async function pickData(ctx: GuideContext, part: number, text: string): Promise<void> {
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
    await ctx.press(open)
    await waitFor(() => namedDialog(doc, PICKER), signal, 'ファイルを選ぶダイアログ')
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

/**
 * 読み方を決めるダイアログで, 列の名前を 2 章の名前にし, 天気概況の列の「使う」を外し, 傘が要るかの作る列を
 * 足して「この読み方で読む」を押す. 既にその形なら入れ直さない (2 段目は 1 段目の読み方が入って開くため)
 */
async function fillShape(ctx: GuideContext, part: number): Promise<void> {
  const { doc, signal } = ctx
  const id = sourceId(part)
  const dialog = namedDialog(doc, SHAPE)
  if (dialog === null) {
    await openSection(ctx, 5)
    if (sourceAnswered(doc, id)) return
    throw new GuideMismatch('「読み方を決める」のダイアログが開いていません。')
  }
  const names = new Map(SHAPE_NAMES)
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
  if (isTextField(name)) await ctx.type(name, SHAPE_DERIVE.name)
  const from = findByRole(rule, 'combobox', '元の列')
  if (from instanceof HTMLSelectElement) {
    const option = Array.from(from.options).find((item) => item.text === SHAPE_DERIVE.from)
    if (option === undefined)
      throw new GuideMismatch(`「元の列」に ${SHAPE_DERIVE.from} がありません。`)
    if (from.value !== option.value) {
      await ctx.point(from)
      selectValue(from, option.value)
    }
  }
  const value = texts.length > 1 ? (texts.at(-1) ?? null) : null
  if (isTextField(value)) await ctx.type(value, SHAPE_DERIVE.value)
  const read = findByRole(dialog, 'button', 'この読み方で読む')
  if (read === null) throw new GuideMismatch('「この読み方で読む」が画面に出ませんでした。')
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

/** 段の行の「書き出す」を押し, 学習のプロジェクトを書き出すダイアログを開く */
async function openExport(ctx: GuideContext, row: string): Promise<void> {
  const { doc, signal } = ctx
  if (namedDialog(doc, EXPORT) !== null) return
  await openSection(ctx, 5)
  const button = await waitFor(() => exportButton(doc, row), signal, `${row}の行の「書き出す」`)
  await ctx.press(button)
  await waitFor(() => namedDialog(doc, EXPORT), signal, '書き出すダイアログ')
}

/** 書き出すダイアログで, 直すところが残っていても書き出すと決めるチェック (直すところが残っているときだけ出る) */
const ACCEPT = /^それでも書き出す/

/**
 * 書き出すダイアログで「書き出して次の段階へ」を押し, データの分析の段階へ移るのを待つ. 直すところが
 * 残っていれば, 書き出すかは使う人が決めるので, チェックを光らせて使う人が入れるのを待つ
 */
async function exportAndGo(ctx: GuideContext): Promise<void> {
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
      '答えていない問いや直すところが残っています。一覧を読み、このまま書き出すなら「それでも書き出す」にチェックを入れてください。チェックを入れると、案内が続きを進めます。',
      () => accept.checked || !accept.isConnected,
    )
  const go = await waitFor(
    () => {
      const open = namedDialog(doc, EXPORT)
      const button = open === null ? null : findByRole(open, 'button', /書き出して次の段階へ$/)
      return button instanceof HTMLButtonElement && !button.disabled ? button : null
    },
    signal,
    '「書き出して次の段階へ」',
  )
  await ctx.press(go)
  await waitFor(
    () => /^\/data(\/|$)/.test(doc.location?.pathname ?? ''),
    signal,
    'データの分析の段階',
    60_000,
  )
}

/** 段の型のカード name を, 段 part の役割の問いの近くから押す */
async function pressPartType(ctx: GuideContext, part: number, name: RegExp): Promise<void> {
  const { doc, signal } = ctx
  const role = `ml.parts.${part}.role`
  if (nextQuestionId(doc) !== role) return
  const card = buttonNear(doc, role, name)
  if (card === null) throw new GuideMismatch('型のカードが画面に出ませんでした。')
  await ctx.press(card)
  await waitFor(() => nextQuestionId(doc) !== role, signal, '型を入れた後の問い')
}

/** 3 章 (問題の設定) の台本. 新しい問題を作る所から, 2 つの段の学習のプロジェクトを書き出す所まで */
export const CHAPTER3_GUIDE: readonly GuideStep[] = [
  {
    text: 'ホームの「新しい問題を作る」を押して、問題を作る画面を開きます。',
    panelStep: 0,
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
    },
  },
  {
    text: `「問題の名前」に「${UMBRELLA_NAME}」と入れて、「作る」を押します。`,
    panelStep: 0,
    target: nameField,
    run: async (ctx) => {
      const { doc, signal } = ctx
      if (onOwnProblem(ctx)) return
      const field = await waitFor(() => nameField(doc), signal, '「問題の名前」の欄')
      if (!isTextField(field)) throw new GuideMismatch('「問題の名前」が文の欄ではありません。')
      await ctx.type(field, UMBRELLA_NAME)
      const create = findByRole(doc, 'button', '作る')
      if (create === null) throw new GuideMismatch('「作る」が画面に出ませんでした。')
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
  {
    text: '1 の節「課題」の問いに、付録の答えを順に入れます。文の答えは入れた後に「確定」を押します。',
    panelStep: 1,
    target: (doc) => {
      const id = nextQuestionId(doc)
      return id === null ? null : questionField(id, doc)
    },
    run: onlyOwnProblem((ctx) => answerSection(ctx, 1)),
  },
  {
    text: '2 の節「解けたと言える指標」に答えます。指標の単位は「調整する」の欄にあるので、欄を開いて入れます。',
    panelStep: 1,
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem(async (ctx) => {
      await answerSection(ctx, 2)
      await answerAdjusted(ctx, 'issue.kpi.unit')
    }),
  },
  {
    text: '3 の節「課題の分解」で、要因と打ち手を 1 行書き、「機械学習で手伝う」にチェックを入れて保存します。',
    panelStep: 1,
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem((ctx) => answerSection(ctx, 3)),
  },
  {
    text: '4 の節「決めること」で、何を、誰が、いつ決めるかを入れます。',
    panelStep: 1,
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem((ctx) => answerSection(ctx, 4)),
  },
  {
    text: '5 の節「機械学習の役割」で、「機械学習を使いますか」に「はい」と答えます。',
    panelStep: 5,
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem((ctx) => answerSection(ctx, 5, 'ml.parts.0.role')),
  },
  {
    text: '1 段目の型は「時系列予測」を押します。役割から問題の種類までの答えがまとめて入ります。',
    panelStep: 6,
    target: (doc) => buttonNear(doc, 'ml.parts.0.role', /^時系列予測/),
    run: onlyOwnProblem((ctx) => pressPartType(ctx, 0, /^時系列予測/)),
  },
  {
    text: '「何を出させますか」に、1 段目で予測する値を入れます。',
    panelStep: 7,
    target: (doc) => questionField('ml.parts.0.what', doc),
    run: onlyOwnProblem((ctx) => answerSection(ctx, 5, 'data.source')),
  },
  {
    text: '「手元のデータはどこにありますか」の「データを入れる」を押して、ファイルを選ぶダイアログを開きます。ファイルは自分で選びます。',
    panelStep: 7,
    target: (doc) => buttonNear(doc, 'data.source', 'データを入れる'),
    run: onlyOwnProblem((ctx) =>
      pickData(
        ctx,
        0,
        '2 章でダウンロードした 10 年分の CSV を選んでください。アプリはファイルの場所を知りません。「パス」に場所を書いて「移動」を押すか、一覧から選び、「選ぶ」を押します。選ぶと、案内が続きを進めます。',
      ),
    ),
  },
  {
    text: '「読み方を決める」で、列の名前を 2 章の名前に替え、降水量が 1 mm 以上の日を 1 にする列 umbrella を作って、「この読み方で読む」を押します。',
    panelStep: 7,
    target: (doc) => {
      const dialog = namedDialog(doc, SHAPE)
      return dialog === null ? null : findByRole(dialog, 'button', 'この読み方で読む')
    },
    run: onlyOwnProblem((ctx) => fillShape(ctx, 0)),
  },
  {
    text: '1 段目の残りの問い (目的変数、時刻の列、何期先、比べる相手など) に答えます。列を選ぶ問いは、選んだ後に「選び終えた」を押します。',
    panelStep: 4,
    target: (doc) => {
      const id = nextQuestionId(doc)
      return id === null ? null : questionField(id, doc)
    },
    run: onlyOwnProblem((ctx) => answerSection(ctx, 5)),
  },
  {
    text: `「調整する」の欄を開き、「足す段の名前」に「${SECOND_PART_NAME}」と入れて「段を足す」を押します。`,
    panelStep: 8,
    target: (doc) => findByRole(doc, 'button', /^調整する/),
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
      await ctx.type(field, SECOND_PART_NAME)
      const add = nearestByRole(field, 'button', '段を足す')
      if (add === null) throw new GuideMismatch('「段を足す」が画面に出ませんでした。')
      await ctx.press(add)
      await waitFor(added, signal, '2 段目の問い')
    }),
  },
  {
    text: '2 段目の「前の段の出力のどれを、この段の入力に使いますか」で、1 段目の temp_mean、humidity、pressure を同じ名前の列に入れて保存します。',
    panelStep: 8,
    target: (doc) => {
      const id = nextQuestionId(doc)
      return id === null ? null : (questionField(id, doc) ?? doc.getElementById(`t-${id}`))
    },
    run: onlyOwnProblem((ctx) => answerSection(ctx, 5, 'ml.parts.1.role')),
  },
  {
    text: '2 段目の型は「クラス分類」を押します。1 段目と同じく、問題の種類までの答えがまとめて入ります。',
    panelStep: 8,
    target: (doc) => buttonNear(doc, 'ml.parts.1.role', /^クラス分類/),
    run: onlyOwnProblem((ctx) => pressPartType(ctx, 1, /^クラス分類/)),
  },
  {
    text: '2 段目の「何を出させますか」に答えます。',
    panelStep: 8,
    target: (doc) => questionField('ml.parts.1.what', doc),
    run: onlyOwnProblem((ctx) => answerSection(ctx, 5, sourceId(1))),
  },
  {
    text: '2 段目の「データを入れる」を押して、ファイルを選ぶダイアログを開きます。ファイルは自分で選びます。',
    panelStep: 8,
    target: (doc) => buttonNear(doc, sourceId(1), 'データを入れる'),
    run: onlyOwnProblem((ctx) =>
      pickData(
        ctx,
        1,
        '1 段目と同じ CSV を選んでください。「パス」に場所を書いて「移動」を押すか、一覧から選び、「選ぶ」を押します。選ぶと、案内が続きを進めます。',
      ),
    ),
  },
  {
    text: '「読み方を決める」には 1 段目の読み方が入っています。同じ形かを確認して、「この読み方で読む」を押します。',
    panelStep: 8,
    target: (doc) => {
      const dialog = namedDialog(doc, SHAPE)
      return dialog === null ? null : findByRole(dialog, 'button', 'この読み方で読む')
    },
    run: onlyOwnProblem((ctx) => fillShape(ctx, 1)),
  },
  {
    text: '2 段目の残りの問い (目的変数、当たりのクラス、時刻の列、比べる相手) に答えます。',
    panelStep: 8,
    target: (doc) => {
      const id = nextQuestionId(doc)
      return id === null ? null : questionField(id, doc)
    },
    run: onlyOwnProblem((ctx) => answerSection(ctx, 5)),
  },
  {
    text: '6 の節で、予測の時点で分かっている列と分からない列を段ごとに選び、「選び終えた」を押します。',
    panelStep: 4,
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem((ctx) => answerSection(ctx, 6)),
  },
  {
    text: '7 の節で、1 段目の比べる相手、最終の答えを決める段、損得を入れます。行動の言い表し方と損得の根拠は「調整する」の欄で入れます。',
    panelStep: 4,
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem(async (ctx) => {
      await answerSection(ctx, 7)
      for (const [id] of LATER_ADJUSTED) await answerAdjusted(ctx, id)
    }),
  },
  {
    text: '8 の節で、段ごとに最も良いモデルを選ぶ指標を選びます。',
    panelStep: 4,
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem((ctx) => answerSection(ctx, 8)),
  },
  {
    text: '9 の節で、どうなれば成功かを入れます。',
    panelStep: 1,
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem((ctx) => answerSection(ctx, 9)),
  },
  {
    text: '5 の節の頭の「段」の欄で、1 段目の行の「書き出す」を押します。',
    panelStep: 9,
    target: (doc) => exportButton(doc, '1 段目'),
    run: onlyOwnProblem((ctx) => openExport(ctx, '1 段目')),
  },
  {
    text: '「書き出して次の段階へ」を押して、1 段目の学習のプロジェクトを書き出します。書き出すと、データの分析の段階へ移ります。',
    panelStep: 9,
    target: (doc) => {
      const dialog = namedDialog(doc, EXPORT)
      return dialog === null ? null : findByRole(dialog, 'button', /書き出して次の段階へ$/)
    },
    run: exportAndGo,
  },
  {
    text: '2 段目も書き出すので、上部のバーの段階の並びで「問題の設定」を押して戻ります。',
    panelStep: 10,
    target: stageLink,
    run: async (ctx) => {
      const { doc, signal } = ctx
      if (onOwnProblem(ctx)) return
      const link = stageLink(doc)
      if (link === null)
        throw new GuideMismatch('段階の並びの「問題の設定」が画面に出ませんでした。')
      await ctx.press(link)
      await waitFor(
        () => onOwnProblem(ctx) && doc.querySelector('nav[aria-label="問いの節"]'),
        signal,
        '問題の設定の段階',
      )
    },
  },
  {
    text: `5 の節の頭の「段」の欄で、2 段目「${SECOND_PART_NAME}」の行の「書き出す」を押します。`,
    panelStep: 10,
    target: (doc) => exportButton(doc, '2 段目'),
    run: onlyOwnProblem((ctx) => openExport(ctx, '2 段目')),
  },
  {
    text: '「書き出して次の段階へ」を押して、2 段目の学習のプロジェクトを書き出します。',
    panelStep: 10,
    target: (doc) => {
      const dialog = namedDialog(doc, EXPORT)
      return dialog === null ? null : findByRole(dialog, 'button', /書き出して次の段階へ$/)
    },
    run: exportAndGo,
  },
  {
    text: '3 章の案内はここまでです。2 つの段の学習のプロジェクトを書き出し、データの分析の段階へ移りました。欄の「次の章」で 4 章へ進んでください。',
    panelStep: 10,
    target: () => null,
    run: async () => {},
    handOff: true,
  },
]

/** 上部のバーの段階の並びの「問題の設定」 (無ければ null) */
function stageLink(doc: Document): HTMLElement | null {
  const nav = doc.querySelector('nav[aria-label="段階"]')
  return nav === null ? null : findByRole(nav, 'link', /問題の設定/)
}

/** 章の番号ごとの台本 (台本の無い章は欄の手順だけで進める) */
const GUIDES: Readonly<Record<number, readonly GuideStep[]>> = { 3: CHAPTER3_GUIDE }

/** 章の番号の台本 (無ければ null) */
export function guideFor(chapterNumber: number | null): readonly GuideStep[] | null {
  return chapterNumber === null ? null : (GUIDES[chapterNumber] ?? null)
}
