import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'

import { expect, type Page, test } from '@playwright/test'

import { PROBLEM_STORE, STAGE_SHOWN, openStudio } from './problems.ts'

// ホームの問題の一覧から問題を消す (docs/DESIGN.md 12 の節の「問題を消す」). 消すのはこのテストで作った
// 問題だけにする (ほかのテストの問題は ML-Studio の保存場所を共有しているため)

/** 学習のプロジェクトのフォルダを置く場所 (e2e/serve.sh が作業用にしたホームの下) */
const PROJECTS = path.resolve(import.meta.dirname, '.work', 'home', 'ml-projects')

/**
 * 問題の設定の段階の API で問題を作る
 *
 * @returns 作った問題の識別子と名前
 */
async function createProblem(page: Page, name: string): Promise<{ id: string; name: string }> {
  const response = await page.request.post('/api/problem/problems', { data: { name } })
  expect(response.status()).toBe(201)
  const body = (await response.json()) as { id: string; name: string }
  return { id: body.id, name: body.name }
}

/**
 * 学習のプロジェクトを書き出した記録を問題に足す (目印のファイルのあるフォルダを作り, problem.yaml の
 * `project.path` に書く. 書き出しの画面を通すと長くなるので, 書き出した後と同じ形だけを作る)
 *
 * @returns 作ったフォルダの場所
 */
function addProject(id: string, folder: string): string {
  const dir = path.join(PROJECTS, folder)
  mkdirSync(path.join(dir, 'configs', 'default'), { recursive: true })
  writeFileSync(path.join(dir, 'configs', 'default', 'train.yaml'), 'epochs: 1\n')
  const file = path.join(PROBLEM_STORE, id, 'problem.yaml')
  expect(readFileSync(file, 'utf8')).not.toMatch(/^project:/m)
  appendFileSync(file, `project:\n  path: ${JSON.stringify(dir)}\n`)
  return dir
}

/** ホームを開き直して, 名前の行を返す */
async function homeRow(page: Page, name: string) {
  return page.getByTestId('home-problem').filter({ hasText: name })
}

test('一覧の行の「⋯」から問題を消し, フォルダは欄に印を付けたときだけ消える', async ({
  page,
}, testInfo) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await openStudio(page)
  const tag = `${testInfo.repeatEachIndex}-${testInfo.retry}`
  const kept = await createProblem(page, `消すテスト 残す ${tag}`)
  const gone = await createProblem(page, `消すテスト 消す ${tag}`)
  const keptDir = addProject(kept.id, `delete-kept-${tag}`)
  const goneDir = addProject(gone.id, `delete-gone-${tag}`)
  await page.reload()
  await expect(page.getByRole('heading', { level: 1, name: '問題の一覧' })).toBeVisible(STAGE_SHOWN)

  // 印を付けずに消すと, 問題は一覧から消えてフォルダは残る
  await (
    await homeRow(page, kept.name)
  )
    .getByRole('button', { name: `「${kept.name}」の操作` })
    .click()
  await page.getByRole('menuitem', { name: '消す' }).click()
  const dialog = page.getByRole('dialog', { name: `「${kept.name}」を消しますか` })
  const removing = dialog.getByRole('region', { name: '一緒に消える物' })
  await expect(removing.getByRole('row').filter({ hasText: '問題の設定' })).toContainText('問題1')
  const folder = dialog.getByRole('checkbox', { name: '学習のプロジェクトのフォルダも消す' })
  await expect(folder).not.toBeChecked()
  await expect(dialog).toContainText(`~/ml-projects/${path.basename(keptDir)}`)
  await dialog.getByRole('button', { name: '消す', exact: true }).click()
  await expect(dialog).toHaveCount(0)
  await expect(await homeRow(page, kept.name)).toHaveCount(0)
  expect(existsSync(keptDir)).toBe(true)
  // 上部のバーの問題の欄からも消える
  await expect(
    page.getByLabel('問題', { exact: true }).getByRole('option', { name: kept.name }),
  ).toHaveCount(0)

  // 印を付けて消すと, フォルダも消える
  await (
    await homeRow(page, gone.name)
  )
    .getByRole('button', { name: `「${gone.name}」の操作` })
    .click()
  await page.getByRole('menuitem', { name: '消す' }).click()
  const second = page.getByRole('dialog', { name: `「${gone.name}」を消しますか` })
  await second.getByRole('checkbox', { name: '学習のプロジェクトのフォルダも消す' }).check()
  await second.getByRole('button', { name: '消す', exact: true }).click()
  await expect(second).toHaveCount(0)
  await expect(await homeRow(page, gone.name)).toHaveCount(0)
  expect(existsSync(goneDir)).toBe(false)
  expect(errors).toEqual([])
})

test('一覧で問題を選んで, まとめて消す', async ({ page }, testInfo) => {
  await openStudio(page)
  const tag = `${testInfo.repeatEachIndex}-${testInfo.retry}`
  const first = await createProblem(page, `まとめて消す 1 ${tag}`)
  const second = await createProblem(page, `まとめて消す 2 ${tag}`)
  await page.reload()
  await expect(page.getByRole('heading', { level: 1, name: '問題の一覧' })).toBeVisible(STAGE_SHOWN)

  await page.getByRole('button', { name: '選んで消す', exact: true }).click()
  await expect(page.getByRole('button', { name: '選んだ 0 個を消す' })).toBeDisabled()
  // 行を押すと選べる
  await (await homeRow(page, first.name)).click()
  await page.getByRole('checkbox', { name: second.name }).check()
  await page.getByRole('button', { name: '選んだ 2 個を消す' }).click()
  const dialog = page.getByRole('dialog', { name: '選んだ 2 個の問題を消しますか' })
  await expect(
    dialog
      .getByRole('region', { name: '一緒に消える物' })
      .getByRole('row')
      .filter({ hasText: '問題の設定' }),
  ).toContainText('問題2')
  await dialog.getByRole('button', { name: '消す', exact: true }).click()
  await expect(dialog).toHaveCount(0)
  await expect(await homeRow(page, first.name)).toHaveCount(0)
  await expect(await homeRow(page, second.name)).toHaveCount(0)
  // 消し終えたら選ぶのも終える (ほかの問題が無ければ, 一覧の代わりに入口が出る)
  await expect(page.getByTestId('home-select')).toHaveCount(0)
})
