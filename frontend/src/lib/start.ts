import { readStorage, writeStorage } from './storage'
import { callStudio, type Reply, type Theme } from './themes'

// 問いから始める画面の値. 書きかけを残し, 目指すことと最初の問いを送る

/** 欄の値 */
export interface StartForm {
  goal: string
  scope: string
  text: string
}

/** まだ何も書いていない欄の値 */
const EMPTY: StartForm = { goal: '', scope: '', text: '' }

/** 書きかけを残す localStorage の鍵 */
const DRAFT_KEY = 'studio-start'

/** 書きかけを読む (形の違う値は除く. 無ければ空の欄) */
export function readStart(): StartForm {
  try {
    const saved = (JSON.parse(readStorage(DRAFT_KEY) ?? 'null') ?? {}) as Record<string, unknown>
    const textOf = (key: keyof StartForm) => {
      const value = saved[key]
      return typeof value === 'string' ? value : ''
    }
    return { goal: textOf('goal'), scope: textOf('scope'), text: textOf('text') }
  } catch {
    return EMPTY
  }
}

/** 書きかけを前に送ったが返事が届かず, 始められたかが分からないか */
export function isUnsure(): boolean {
  try {
    const saved = JSON.parse(readStorage(DRAFT_KEY) ?? 'null') as { unsure?: unknown } | null
    return saved?.unsure === true
  } catch {
    return false
  }
}

/**
 * 書きかけを残す (null なら消す)
 *
 * @param form - 欄の値
 * @param unsure - 送ったが返事が届かず, 始められたかが分からないか. 画面を離れても 2 つ目を作らないように残す
 */
export const writeStart = (form: StartForm | null, unsure = false): void =>
  writeStorage(
    DRAFT_KEY,
    form === null ? null : JSON.stringify(unsure ? { ...form, unsure } : form),
  )

/**
 * 返事に合わせて, 送った書きかけを消すか残し直す. 送っている間に画面を開き直して別の内容を書いていれば, 触らずに残す
 *
 * @param sent - 送った欄の値
 * @param next - 残す欄の値 (null なら消す)
 * @param unsure - 送ったが返事が届かず, 始められたかが分からないか
 */
export function settleStart(sent: StartForm, next: StartForm | null, unsure = false): void {
  const kept = readStart()
  const same = kept.goal === sent.goal && kept.scope === sent.scope && kept.text === sent.text
  if (same) writeStart(next, unsure)
}

/** 足りない欄と, 何を書けばよいかの文 (足りていれば空) */
export const startErrors = (form: StartForm): Partial<StartForm> => ({
  ...(form.goal.trim() === '' ? { goal: '目指すことを書いてください。' } : {}),
  ...(form.text.trim() === '' ? { text: '最初の問いを書いてください。' } : {}),
})

/** 送る内容を組む (最初の問いは, 問題が無くても答えられる「どうなっているか」にする) */
export const startBody = ({ goal, scope, text }: StartForm) => ({
  goal: goal.trim(),
  scope: scope.trim() === '' ? null : scope.trim(),
  question: {
    text: text.trim(),
    kind: 'describe' as const,
    line: null,
    margin: null,
    compare: [],
  },
})

/** 送った内容で始めたばかりのテーマか */
function isStarted(theme: Partial<Theme>, sent: ReturnType<typeof startBody>): boolean {
  const [first, ...others] = theme.questions ?? []
  return (
    theme.goal === sent.goal &&
    theme.scope === sent.scope &&
    first?.text === sent.question.text &&
    first.conclusions.length === 0 &&
    others.length === 0
  )
}

/**
 * 目指すことと最初の問いを送って始める
 *
 * @param form - 欄の値
 * @param again - 前に送ったときに返事が届かなかったか. もう始められていれば, 2 つ目を作らずにそれを返す
 */
export async function sendStart(form: StartForm, again: boolean): Promise<Reply<Theme>> {
  const body = startBody(form)
  if (again) {
    const list = await callStudio<{ items: Theme[] }>('GET', '/themes')
    if (!list.ok) return list
    const made = list.body.items.find((item) => isStarted(item, body))
    if (made !== undefined) return { ok: true, body: made }
  }
  return callStudio<Theme>('POST', '/themes', body)
}
