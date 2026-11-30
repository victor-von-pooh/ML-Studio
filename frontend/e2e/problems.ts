import { expect, type Page } from '@playwright/test'

// 通しの確かめ (journey*.spec.ts) で使う, 開いた問題の読み方と待ち方

/**
 * 段階の画面に移った直後の初回の描画を待つ時間. 段階の画面は遅れて読み込むので, 既定 (5 秒) より
 * 長く待つ
 */
export const STAGE_SHOWN = { timeout: 20_000 }

/**
 * 識別子の問題の名前を問題の設定の段階の API から読む. 殻の置き場は起動のときに 1 度だけ消すので,
 * やり直しや先に流れたテストが同じ見本を開いていると, 見本の名前に「 (2)」などが付く. 名前を
 * 決め打ちにせず, 開いた問題の名前で確かめるために使う
 */
export async function problemName(page: Page, id: string): Promise<string> {
  const response = await page.request.get(`/api/problem/problems/${encodeURIComponent(id)}`)
  expect(response.ok(), `問題 ${id} を読めませんでした (${response.status()})`).toBe(true)
  const { name } = (await response.json()) as { name?: unknown }
  expect(typeof name === 'string' && name !== '', `問題 ${id} の名前がありません`).toBe(true)
  return name as string
}

/** 正規表現の特別な文字を逃がす (名前を正規表現に埋めるため) */
export function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}
