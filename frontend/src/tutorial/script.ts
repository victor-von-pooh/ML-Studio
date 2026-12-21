import { UMBRELLA_NAME, umbrellaAnswer } from './answers.ts'
import {
  GuideMismatch,
  findByRole,
  isTextField,
  isVisible,
  nearestByRole,
  nextQuestionId,
  openDialog,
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

/**
 * 問い id に付録の答えを入れる. 答えの形は画面の欄の形で決める (文と数は 1 字ずつ入れて「確定」,
 * 選択肢は選ぶ, 列は選ぶ). 付録に答えが無い流れの任意の問いは「答えない」を押す
 */
export async function answerQuestion(ctx: GuideContext, id: string): Promise<void> {
  const { doc } = ctx
  const field = questionField(id, doc)
  if (field === null)
    throw new GuideMismatch(`「${questionTitle(doc, id)}」が画面に出ませんでした。`)
  const value = umbrellaAnswer(id)
  if (value === undefined) {
    const skip = nearestByRole(field, 'button', '答えない')
    if (skip === null)
      throw new GuideMismatch(`「${questionTitle(doc, id)}」の答えが付録にありません。`)
    await ctx.press(skip)
    return
  }
  if (Array.isArray(value) && field instanceof HTMLTextAreaElement && id === 'decomposition') {
    await answerRows(ctx, id, value as LeverRow[])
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
  const value = String(umbrellaAnswer(id) ?? '')
  if (!isTextField(field))
    throw new GuideMismatch(`「${questionTitle(doc, id)}」は文の欄ではありません。`)
  // 保存した答えと同じなら入れ直さない (欄は確定すると読むだけの形になる)
  if (field.readOnly && field.value === value) return
  await answerText(ctx, field, value)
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

/** 3 章 (問題の設定) の前半の台本. 新しい問題を作る所から, 手元のデータのファイルを選ぶダイアログまで */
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
    text: '5 の節「機械学習の役割」で、「機械学習を使いますか」に「はい」と答え、その理由を入れます。',
    panelStep: 5,
    target: (doc) => findByRole(doc, 'button', '先へ進む'),
    run: onlyOwnProblem((ctx) => answerSection(ctx, 5, 'ml.parts.0.role')),
  },
  {
    text: '1 段目の型は「時系列予測」を押します。役割から問題の種類までの答えがまとめて入ります。',
    panelStep: 6,
    target: (doc) => findByRole(doc, 'button', /^時系列予測/),
    run: onlyOwnProblem(async (ctx) => {
      const { doc, signal } = ctx
      if (nextQuestionId(doc) !== 'ml.parts.0.role') return
      const card = findByRole(doc, 'button', /^時系列予測/)
      if (card === null) throw new GuideMismatch('型の「時系列予測」が画面に出ませんでした。')
      await ctx.press(card)
      await waitFor(() => nextQuestionId(doc) !== 'ml.parts.0.role', signal, '型を入れた後の問い')
    }),
  },
  {
    text: '「何を出させますか」に、1 段目で予測する値を入れます。',
    panelStep: 7,
    target: (doc) => questionField('ml.parts.0.what', doc),
    run: onlyOwnProblem((ctx) => answerSection(ctx, 5, 'data.source')),
  },
  {
    text: '「手元のデータはどこにありますか」の「データを入れる」を押して、ファイルを選ぶダイアログを開きます。',
    panelStep: 7,
    target: (doc) => buttonNear(doc, 'data.source', 'データを入れる'),
    run: onlyOwnProblem(async (ctx) => {
      const { doc, signal } = ctx
      if (openDialog(doc) !== null) return
      const open = buttonNear(doc, 'data.source', 'データを入れる')
      if (open === null) throw new GuideMismatch('「データを入れる」が画面に出ませんでした。')
      await ctx.press(open)
      await waitFor(() => openDialog(doc), signal, 'ファイルを選ぶダイアログ')
    }),
  },
  {
    text: 'このダイアログで、2 章でダウンロードした 10 年分の CSV を選びます。アプリはファイルの場所を知らないので、ダイアログの「パス」に書くか、一覧から選んでください。案内はここまでです。ここから先は欄の手順で進めてください。',
    panelStep: 7,
    target: (doc) => {
      const dialog = openDialog(doc)
      return dialog === null ? null : findByRole(dialog, 'textbox', 'パス')
    },
    run: async () => {},
    handOff: true,
  },
]

/** 章の番号ごとの台本 (台本の無い章は欄の手順だけで進める) */
const GUIDES: Readonly<Record<number, readonly GuideStep[]>> = { 3: CHAPTER3_GUIDE }

/** 章の番号の台本 (無ければ null) */
export function guideFor(chapterNumber: number | null): readonly GuideStep[] | null {
  return chapterNumber === null ? null : (GUIDES[chapterNumber] ?? null)
}
