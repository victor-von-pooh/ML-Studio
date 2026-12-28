/**
 * 画面の案内が段階の画面を探して操作する所. DOM だけを触り,
 * React に頼らない. 要素は覚えず, 手順ごとに役割と画面の名前で探し直す (段階の画面は作り直されるため).
 * 問題の設定の問いは, ML-Pathfinder が付ける `q-<問いの識別子>` で指す
 */

/** 案内を止めたときに投げる (使う人が自分で触った, 案内をやめた) */
export class GuideAborted extends Error {
  constructor() {
    super('案内を止めました')
    this.name = 'GuideAborted'
  }
}

/** 画面が台本どおりの形にならなかったときに投げる (待つ要素が出ない, 答えが台本に無い) */
export class GuideMismatch extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'GuideMismatch'
  }
}

/**
 * 画面の案内の待ちを 0 にする目印. e2e が起動のときに window に true で置く (`page.addInitScript`). 置いた
 * ときは, 案内の速さの値 (useGuide.ts の GUIDE_TIMING) を全て 0 にする. 画面の動き (吹き出しの文, 光らせる所,
 * 入れる値, 押すボタン) は変えない. e2e が案内の動きを待つ時間を縮めるため
 */
export const INSTANT_GUIDE = '__mlStudioInstantGuide'

/** 止める合図が来ていれば GuideAborted を投げる */
export function checkAbort(signal: AbortSignal): void {
  if (signal.aborted) throw new GuideAborted()
}

/** ms だけ待つ. 止める合図が来たらすぐに GuideAborted で抜ける */
export function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(new GuideAborted())
      return
    }
    const timer = window.setTimeout(() => {
      signal.removeEventListener('abort', onAbort)
      resolve()
    }, ms)
    const onAbort = () => {
      window.clearTimeout(timer)
      reject(new GuideAborted())
    }
    signal.addEventListener('abort', onAbort, { once: true })
  })
}

/**
 * find が null 以外を返すまで 100ms ごとに見る. timeout を過ぎたら GuideMismatch を投げる
 * (what は待っている物の画面の言葉で, エラーの文に入れる)
 */
export async function waitFor<T>(
  find: () => T | null | undefined | false,
  signal: AbortSignal,
  what: string,
  timeout = 20_000,
  missing = `${what}が画面に出ませんでした。`,
): Promise<T> {
  const end = Date.now() + timeout
  for (;;) {
    checkAbort(signal)
    const found = find()
    if (found !== null && found !== undefined && found !== false) return found
    if (Date.now() > end) throw new GuideMismatch(missing)
    await sleep(100, signal)
  }
}

/**
 * 要素を押せるようになるまで待つ. 画面が値を読み直している間はボタンが押せず, 押しても何も起きないため.
 * 待つ間に要素が画面から外れたら, そこで待つのをやめる
 */
export async function waitPressable(element: Element, signal: AbortSignal): Promise<void> {
  await waitFor(
    () => !element.isConnected || !element.matches(':disabled'),
    signal,
    '押すボタン',
    60_000,
    `「${accessibleName(element)}」を押せるようになりませんでした。画面の文を読んでください。`,
  )
}

/** 空白をまとめて前後を落とす (画面の名前を比べるため) */
function squash(text: string | null | undefined): string {
  return (text ?? '').replace(/\s+/g, ' ').trim()
}

/**
 * 見えているか (hidden やたたんだ枠の中, display: none の中は見えない). ブラウザの checkVisibility で見る.
 * 描画の無い環境 (jsdom) では hidden の付いた枠の中かだけで見る
 */
export function isVisible(element: Element): boolean {
  if (!element.isConnected) return false
  if (typeof element.checkVisibility === 'function') return element.checkVisibility()
  return element.closest('[hidden]') === null
}

/**
 * 要素の読み上げの名前の簡易版. aria-labelledby, aria-label, label (for と包む形), 中の文字の順に見る.
 * e2e の getByRole と同じ名前で探すため (テストを書く人と案内が同じ名前を使う)
 */
export function accessibleName(element: Element): string {
  const labelledBy = element.getAttribute('aria-labelledby')
  if (labelledBy) {
    const text = labelledBy
      .split(/\s+/)
      .map((id) => element.ownerDocument.getElementById(id)?.textContent ?? '')
      .join(' ')
    if (squash(text) !== '') return squash(text)
  }
  const label = element.getAttribute('aria-label')
  if (label) return squash(label)
  if (
    element instanceof HTMLInputElement ||
    element instanceof HTMLTextAreaElement ||
    element instanceof HTMLSelectElement
  ) {
    const labels = element.labels ? Array.from(element.labels) : []
    if (labels.length > 0) return squash(labels.map((item) => item.textContent).join(' '))
    return ''
  }
  return squash(element.textContent)
}

/** 探せる役割と, その役割に当たる要素の選び方 */
const ROLE_SELECTORS = {
  button: 'button, [role="button"]',
  link: 'a[href], [role="link"]',
  textbox:
    'textarea, input:not([type]), input[type="text"], input[type="search"], input[type="number"], input[type="email"], input[type="url"]',
  checkbox: 'input[type="checkbox"], [role="checkbox"]',
  radio: 'input[type="radio"], [role="radio"]',
  combobox: 'select',
  img: '[role="img"]',
} as const

/** 探せる役割 */
export type Role = keyof typeof ROLE_SELECTORS

/**
 * root の中から, 役割と名前の合う見えている要素を 1 つ探す (無ければ null). name が文字なら名前と同じもの,
 * 正規表現なら合うもの
 */
export function findByRole(
  root: ParentNode,
  role: Role,
  name: string | RegExp,
): HTMLElement | null {
  for (const element of Array.from(root.querySelectorAll<HTMLElement>(ROLE_SELECTORS[role]))) {
    if (!isVisible(element)) continue
    const own = accessibleName(element)
    if (typeof name === 'string' ? own === name : name.test(own)) return element
  }
  return null
}

/**
 * element から外へたどり, 役割と名前の合う要素を最初に含む枠の中のものを返す (問いの欄の横の「確定」など,
 * 同じ名前のボタンが画面に幾つもあるときに, 一番近いものを選ぶため)
 */
export function nearestByRole(
  element: Element,
  role: Role,
  name: string | RegExp,
): HTMLElement | null {
  for (let node: Element | null = element; node !== null; node = node.parentElement) {
    const found = findByRole(node, role, name)
    if (found !== null) return found
  }
  return null
}

/** 開いている一番上のダイアログ (無ければ null) */
export function openDialog(doc: Document = document): HTMLDialogElement | null {
  const dialogs = Array.from(doc.querySelectorAll<HTMLDialogElement>('dialog[open]'))
  return dialogs.at(-1) ?? null
}

/** 問題の設定の問いの入力の要素 (ML-Pathfinder が付ける `q-<問いの識別子>`) */
export function questionField(id: string, doc: Document = document): HTMLElement | null {
  const element = doc.getElementById(`q-${id}`)
  return element !== null && isVisible(element) ? element : null
}

/**
 * 問題の設定の「次に答える問い」の識別子 (無ければ null). 画面の「次に答える問い」の文に付いた
 * `n-<問いの識別子>` から読む (問いの欄が答えの説明として結ぶ id)
 */
export function nextQuestionId(doc: Document = document): string | null {
  for (const element of Array.from(doc.querySelectorAll('p[id^="n-"]'))) {
    if (squash(element.textContent) !== '次に答える問い' || !isVisible(element)) continue
    return element.id.slice(2)
  }
  return null
}

/**
 * 入力の欄の値を React の制御された欄にも届く形で替える (入力の要素の元の setter (prototype のもの) で値を替えて,
 * input のイベントを送る)
 */
function setNativeValue(element: HTMLInputElement | HTMLTextAreaElement, value: string): void {
  const proto =
    element instanceof HTMLTextAreaElement
      ? HTMLTextAreaElement.prototype
      : HTMLInputElement.prototype
  const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set
  if (setter) setter.call(element, value)
  else element.value = value
  element.dispatchEvent(new Event('input', { bubbles: true }))
}

/**
 * 欄に text を 1 字ずつ入れる (使う人が見て分かる速さで). 今の値が text と同じなら何もしない. 違う値が
 * 入っていれば先に空にする. 保存は欄の横のボタン (「確定」など) を押してする
 */
export async function typeText(
  element: HTMLInputElement | HTMLTextAreaElement,
  text: string,
  signal: AbortSignal,
  delay: number,
): Promise<void> {
  if (element.value === text) return
  element.focus()
  if (element.value !== '') setNativeValue(element, '')
  let typed = ''
  for (const char of text) {
    checkAbort(signal)
    typed += char
    setNativeValue(element, typed)
    await sleep(delay, signal)
  }
}

/** select の値を替える (React は select の onChange を change で受ける) */
export function selectValue(element: HTMLSelectElement, value: string): void {
  const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')?.set
  if (setter) setter.call(element, value)
  else element.value = value
  element.dispatchEvent(new Event('change', { bubbles: true }))
}

/** 入力の欄か (1 字ずつ入れられる要素か) */
export function isTextField(
  element: Element | null,
): element is HTMLInputElement | HTMLTextAreaElement {
  return (
    element instanceof HTMLTextAreaElement ||
    (element instanceof HTMLInputElement &&
      ['text', 'search', 'number', 'email', 'url', ''].includes(element.type))
  )
}

/**
 * root の中の, 文字が text と同じ見えている要素 (状態の文「…はありません。」を待つため. 無ければ null).
 * 中の文字が同じ入れ子の要素では, 一番内側のものを返す
 */
export function findText(root: ParentNode, text: string): HTMLElement | null {
  let found: HTMLElement | null = null
  for (const element of Array.from(root.querySelectorAll<HTMLElement>('p, span, div, li'))) {
    if (squash(element.textContent) !== text || !isVisible(element)) continue
    found = element
  }
  return found
}

/** 開いているダイアログのうち, 名前が name に合うもの (無ければ null) */
export function namedDialog(doc: Document, name: string | RegExp): HTMLDialogElement | null {
  for (const dialog of Array.from(doc.querySelectorAll<HTMLDialogElement>('dialog[open]'))) {
    const own = accessibleName(dialog)
    if (typeof name === 'string' ? own === name : name.test(own)) return dialog
  }
  return null
}

/** root の中の, 名前の合う見えている枠 (`section` か `role="region"` で名前のあるもの. 無ければ null) */
export function findRegion(root: ParentNode, name: string): HTMLElement | null {
  const regions = root.querySelectorAll<HTMLElement>(
    'section[aria-label], section[aria-labelledby], [role="region"]',
  )
  for (const region of Array.from(regions))
    if (isVisible(region) && accessibleName(region) === name) return region
  return null
}
