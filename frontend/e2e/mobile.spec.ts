import { spawn, type ChildProcess } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { expect, test } from '@playwright/test'

import { HOME_URL, openSample, STAGE_SHOWN } from './problems.ts'

// つないでいるスマホの一覧と切り離しの確かめ. スマホ用の API 付きの ML-Studio (e2e/serve-mobile.sh) を使う
const port = Number(process.env.E2E_MOBILE_PORT ?? 8797)
test.use({ baseURL: `http://127.0.0.1:${port}` })

// スマホ用の API 付きの ML-Studio は, このテストの間だけ自分で起動する (他の project で余計に立てず,
// 画面のビルドが終わった後 (最初の ML-Studio の起動の後) に動かすため)
let server: ChildProcess | null = null

test.beforeAll(async () => {
  test.setTimeout(180_000)
  server = spawn('bash', ['e2e/serve-mobile.sh'], {
    detached: true,
    stdio: 'ignore',
    env: { ...process.env, E2E_MOBILE_PORT: String(port) },
  })
  const url = `http://127.0.0.1:${port}/problem`
  for (let tries = 0; tries < 360; tries += 1) {
    try {
      if ((await fetch(url)).ok) return
    } catch {
      // まだ起動していない
    }
    await new Promise((resolve) => setTimeout(resolve, 500))
  }
  throw new Error('スマホ用の API 付きの ML-Studio が起動しませんでした')
})

test.afterAll(() => {
  // 起動の bash とその子 (uv, python) をまとめて止める
  if (server?.pid) process.kill(-server.pid)
  server = null
})

// 切り離しは元に戻せない (やり直すと台が足りない) ので, やり直さない
test.describe.configure({ retries: 0 })

/** serve_mobile.py が書き出した, スマホごとのトークン (Pixel 8, Galaxy S24, fixed) */
function phoneTokens(): Record<string, string> {
  const file = join(process.cwd(), 'e2e', '.work-mobile', 'devices.json')
  return JSON.parse(readFileSync(file, 'utf-8')) as Record<string, string>
}

test('一覧が見え, 1 台を切り離すとそのスマホだけ 401 になり, 他のスマホは使えたまま', async ({
  page,
  playwright,
}) => {
  const tokens = phoneTokens()
  const phone = await playwright.request.newContext({ baseURL: `http://127.0.0.1:${port}` })
  const info = (name: string) =>
    phone.get('/api/mobile/v1/info', { headers: { 'x-studio-token': tokens[name] } })

  // 3 台とも使える (最後に使った時刻が付く)
  for (const name of ['Pixel 8', 'Galaxy S24', 'fixed'])
    expect((await info(name)).status()).toBe(200)

  // 開くとホーム (`/`) が出る. スマホのボタンはホームの上部のバーにも出る
  await page.goto('/api/auth?token=e2e-token')
  await expect(page).toHaveURL(HOME_URL)
  const toggle = page.getByRole('button', { name: 'スマホ (3 台)' })
  await toggle.click()
  const region = page.getByRole('region', { name: 'つないでいるスマホ' })
  await expect(region.getByRole('columnheader')).toHaveText([
    '名前',
    'つないだ時刻',
    '最後に使った時刻',
    '操作',
  ])
  await expect(region.getByRole('row', { name: /Pixel 8/ })).toBeVisible()
  await expect(region.getByRole('row', { name: /Galaxy S24/ })).toBeVisible()
  await expect(region.getByRole('row', { name: /固定のトークン/ })).toBeVisible()

  // 確認の窓で止めると切り離さない
  page.once('dialog', (dialog) => {
    expect(dialog.message()).toBe(
      'Pixel 8 を切り離しますか。このスマホは ML-Studio を使えなくなります。',
    )
    void dialog.dismiss()
  })
  await region.getByRole('button', { name: 'Pixel 8 を切り離す' }).click()
  await expect(region.getByRole('row', { name: /Pixel 8/ })).toBeVisible()
  expect((await info('Pixel 8')).status()).toBe(200)

  // 確認すると 1 台だけ切り離し, 一覧を読み直す
  page.once('dialog', (dialog) => void dialog.accept())
  await region.getByRole('button', { name: 'Pixel 8 を切り離す' }).click()
  await expect(region.getByRole('row', { name: /Pixel 8/ })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'スマホ (2 台)' })).toBeVisible()
  expect((await info('Pixel 8')).status()).toBe(401)
  expect((await info('Galaxy S24')).status()).toBe(200)
  expect((await info('fixed')).status()).toBe(200)

  // 閉じると開いたボタンに focus が戻る
  await page.keyboard.press('Escape')
  await expect(region).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'スマホ (2 台)' })).toBeFocused()
  await phone.dispose()
})

test('--mobile でない ML-Studio にはスマホのボタンが出ない', async ({ page }) => {
  await page.goto(
    `http://127.0.0.1:${Number(process.env.E2E_PORT ?? 8796)}/api/auth?token=e2e-token`,
  )
  // ホームの一覧か入口が出るまで待ってから, スマホのボタンが無いことを見る
  // (一覧は API の応答を待って出るので, 負荷が高いと 5 秒を超える)
  await expect(
    page.getByRole('heading', { level: 1, name: /^(問題の一覧|ML-Studio へようこそ)$/ }),
  ).toBeVisible(STAGE_SHOWN)
  await expect(page.getByRole('button', { name: /^スマホ/ })).toHaveCount(0)
})

// --mobile の起動では上部のバーの右端にスマホのボタンが増える. スマホの幅 (390) でも, 段の無い問題は問題の欄を
// 1 行目に残して上の 2 本のバーを合わせて 200px 以内, 段に分けた問題は 220px 以内に保つ (docs/DESIGN.md 2 の節)
test('スマホのボタンがあっても, スマホの幅では上の 2 本のバーを低く保つ', async ({ page }) => {
  await page.goto('/api/auth?token=e2e-token')
  const id = await openSample(page, '解約の引き止め', null)
  await page.setViewportSize({ width: 390, height: 844 })
  const next = page.getByRole('region', { name: '次にすること' })
  const bottom = async () => {
    const box = await next.boundingBox()
    expect(box).toBeTruthy()
    return box!.y + box!.height
  }
  const project = page.getByRole('combobox', { name: '問題', exact: true })
  const phones = page.getByRole('button', { name: /^スマホ/ })

  await page.goto(`/data?project=${id}`)
  await expect(next).toBeVisible(STAGE_SHOWN)
  await expect(phones).toBeVisible()
  expect(await bottom()).toBeLessThanOrEqual(200)
  expect((await project.boundingBox())!.width).toBeGreaterThanOrEqual(90)
  // 問題の欄はスマホのボタンと同じ 1 行目に残る
  expect((await project.boundingBox())!.y).toBe((await phones.boundingBox())!.y)

  const added = await page.request.post(`/api/problem/problems/${id}/parts`, {
    data: { name: '引き止め方' },
  })
  expect(added.ok(), '段を足せませんでした').toBe(true)
  await page.goto(`/data?project=${id}`)
  await expect(page.getByRole('combobox', { name: '段', exact: true })).toBeVisible(STAGE_SHOWN)
  await expect(next).toBeVisible()
  expect(await bottom()).toBeLessThanOrEqual(220)
  expect((await project.boundingBox())!.width).toBeGreaterThanOrEqual(140)
})
