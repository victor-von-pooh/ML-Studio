import { chmodSync, mkdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'

import { expect, type Locator, type Page } from '@playwright/test'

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

/** 学習・評価の段階の判定が赤のときの見出し (判定のカードと推論の段階の一覧の行で同じ文) */
export const RED_VERDICT = '比べる相手を明らかに下回りました'

/** 判定が灰 (判定に使う数が無い) のときの見出し */
export const UNKNOWN_VERDICT = '判定できません'

/** 判定のカードの見出し (赤, 黄, 緑, 灰. ML-Dashboard の判定の見出しと同じ文) */
export const VERDICT_TITLES = [
  RED_VERDICT,
  '比べる相手と差があるとは言えません',
  '比べる相手を上回りました',
  UNKNOWN_VERDICT,
]

/** 判定のカードの region を, 4 つの見出しのどれかの名前で選ぶ */
export function verdictCard(scope: Page | Locator): Locator {
  return scope.getByRole('region', {
    name: new RegExp(`^(${VERDICT_TITLES.map(escapeRegExp).join('|')})$`),
  })
}

/**
 * 学習・評価の段階の実験から「<段階>の段階へ」を押す. 見本の学習の結果は小さなデータで赤に
 * なることがあり, 赤では判定のカードが段階のボタンの代わりに「承知の上で進む」を出す. 判定の
 * 中身に頼らないよう, ボタンか「承知の上で進む」のどちらかが出るのを待ち, 後者ならカードの
 * 見出しを確かめてから押す
 */
export async function proceedToStage(scope: Page | Locator, stage: string) {
  const next = scope.getByRole('button', { name: `${stage}の段階へ`, exact: true })
  const proceed = scope.getByRole('button', { name: '承知の上で進む', exact: true })
  await expect(next.or(proceed)).toBeVisible(STAGE_SHOWN)
  if (await proceed.isVisible()) {
    await expect(
      scope.getByRole('region', { name: RED_VERDICT }).getByRole('heading', { name: RED_VERDICT }),
    ).toBeVisible()
    await proceed.click()
  }
  await next.click()
}

/**
 * 推論の段階の「実験の一覧から登録」の対話で, 問題の名前の実験の登録のボタンを返す. 判定が赤の
 * 実験は「登録」の代わりに「承知の上で登録する」が出るので, どちらでも選ぶ (判定の中身に頼らない
 * ため). 名前は「<問題の名前> (<実験>) を登録」か「… を承知の上で登録する」
 */
export function registerButton(dialog: Locator, problem: string): Locator {
  return dialog.getByRole('button', {
    name: new RegExp(`^${escapeRegExp(problem)} \\(.+\\) を(登録|承知の上で登録する)$`),
  })
}

/**
 * 登録のボタンを押す. 「承知の上で登録する」なら, 先にその行に赤の判定の見出しが出ていることを
 * 確かめる. 返すのは登録する一式の名前 (ボタンの名前から「を登録」などを除いた物)
 */
export async function register(dialog: Locator, button: Locator): Promise<string> {
  await expect(button).toBeVisible(STAGE_SHOWN)
  const label = (await button.getAttribute('aria-label'))!
  if (label.endsWith(' を承知の上で登録する'))
    await expect(
      dialog.getByRole('row').filter({ has: button }).getByText(RED_VERDICT, { exact: true }),
    ).toBeVisible()
  await button.click()
  return label.replace(/ を(登録|承知の上で登録する)$/, '')
}

/**
 * 推論の段階を開いた後に, 推論パッケージの画面に着くまで進める. 推論パッケージがまだ無い問題を
 * 開くと, 推論の段階は学習した最も新しい実験 (判定が赤の実験を除く) の推論パッケージを押さずに
 * 登録し, その画面へ移る. 見本の学習の結果は小さなデータで赤になることがあり, 赤の実験しか
 * 無ければ登録せずに理由を出すので, そのときは「実験の一覧から登録」で承知の上で登録する.
 * 返すのは, 着いた推論パッケージの名前と, 押さずに登録したか
 */
export async function reachBundle(
  page: Page,
  problem: string,
): Promise<{ bundleName: string; automatic: boolean }> {
  const landed = page.getByText('学習した最も新しい実験 (比べる相手を明らかに下回った実験を除く)', {
    exact: false,
  })
  const allBad = page
    .getByRole('status')
    .filter({ hasText: '学習した実験はどれも比べる相手を明らかに下回りました' })
  await expect(landed.or(allBad).first()).toBeVisible({ timeout: 30_000 })
  if (await landed.isVisible()) {
    await expect(page).toHaveURL(/\/infer\/bundles\/[^/]+(\?.*)?$/)
    const heading = page.getByRole('heading', {
      level: 1,
      name: new RegExp(`^${escapeRegExp(problem)} \\(.+\\)$`),
    })
    await expect(heading).toBeVisible(STAGE_SHOWN)
    return { bundleName: await heading.innerText(), automatic: true }
  }
  await page.getByRole('button', { name: '実験の一覧から登録' }).click()
  const dialog = page.getByRole('dialog', { name: '実験の一覧から登録' })
  const bundleName = await register(dialog, registerButton(dialog, problem))
  await expect(page).toHaveURL(/\/infer\/bundles\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  return { bundleName, automatic: false }
}

/**
 * 推論の結果の画面で結論を出す. 判定が赤の実験から作った一式の結果は, 結論の代わりに「結論は
 * まだ出していません」の札に判定と「承知の上で結論を見る」を出す. 判定の中身に頼らないよう,
 * 結果の画面 (見出しの CSV) が出た後にその札があれば, 札の赤の判定の見出しを確かめてから押す
 */
export async function showConclusion(page: Page) {
  // 見出しと札は同じ結果の応答から一緒に描くので, 見出しが出た後なら札の有無が決まっている
  await expect(page.getByRole('link', { name: 'CSV', exact: true })).toBeVisible(STAGE_SHOWN)
  const held = page.getByRole('region', { name: '結論はまだ出していません', exact: true })
  if (await held.isVisible()) {
    await expect(held.getByText(RED_VERDICT, { exact: true })).toBeVisible()
    await held.getByRole('button', { name: '承知の上で結論を見る', exact: true }).click()
    await expect(held).toHaveCount(0)
  }
}

/**
 * 学習のプロジェクトに, ML-Studio の Python を呼ぶだけの環境 (`.venv/bin/python`) を置く.
 * 学習・評価の段階の「学習を開始」は, プロジェクトの `.venv` が無ければ作ってから始める.
 * 作ると依存をネットワークから取得して重くなるので, 通しの確認では作らずに ML-Studio の
 * Python で学習する. 環境を作る流れは ML-Dashboard の単体テストで確かめる (ML-Dashboard の
 * e2e は知らせの文だけ)
 */
export function placeTrainingPython(projectDir: string): void {
  const python = path.resolve(import.meta.dirname, '..', '..', 'backend', '.venv', 'bin', 'python')
  const bin = path.join(projectDir, '.venv', 'bin')
  mkdirSync(bin, { recursive: true })
  const wrapper = path.join(bin, 'python')
  writeFileSync(wrapper, `#!/bin/sh\nexec "${python}" "$@"\n`)
  chmodSync(wrapper, 0o755)
}
