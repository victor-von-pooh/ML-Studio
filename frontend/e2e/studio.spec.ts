import { existsSync, readFileSync, writeFileSync } from 'node:fs'

import { expect, type Page, test } from '@playwright/test'

import { STAGES, stageBase } from '../src/stages.ts'
import { expectMarks } from './stage-marks.ts'
import { expectNotDone } from './stage-states.ts'
import {
  HOME_URL,
  SAMPLE_DATA,
  STAGE_SHOWN,
  exportAndGo,
  openProblemStage,
  openSample,
  openStudio,
  PROBLEM_STORE,
  problemName,
  escapeRegExp,
  modelDecide,
  openFold,
  openModelEditor,
  sampleWithModel,
} from './problems.ts'

/** URL の検索の引数の段 (段の名前は符号化して入れる. docs/DESIGN.md の「問題と段」) */
const partParam = (name: string) => `part=${encodeURIComponent(name)}`

// 段階の並びの名前 (各段階の画面の頭の見出し h1 は, このどれか 1 つ)
const STAGE_NAMES = STAGES.map((stage) => stage.label)

/** 段階の名前から段階を引く (名前が段階の並びに無ければ落とす) */
function stageOf(name: string) {
  const stage = STAGES.find((item) => item.label === name)
  expect(stage, `段階の名前 ${name}`).toBeDefined()
  return stage!
}

/** 段階の頭の画面の h1 が 1 つで, 開いた段階の名前 (段階の名前の 1 つ) であることを確かめる */
async function expectStageHeading(page: Page, name: string) {
  expect(STAGE_NAMES).toContain(stageOf(name).label)
  const heading = page.getByRole('heading', { level: 1 })
  await expect(heading).toHaveCount(1)
  await expect(heading).toHaveText(name)
}

/**
 * 段階の下の画面の h1 が 1 つで, パンくずの頭が段階の名前で段階の頭の経路を指すリンクで
 * あることを確かめる (下の画面の h1 は開いた物の名前)
 */
async function expectSubHeading(page: Page, name: string) {
  const stage = stageOf(name)
  await expect(page.getByRole('heading', { level: 1 })).toHaveCount(1)
  const head = page.getByRole('navigation', { name: 'パンくず' }).getByRole('link').first()
  await expect(head).toHaveText(stage.label)
  await expect(head).toHaveAttribute('href', stageBase(stage.key))
}

/**
 * データの分析の段階の一覧で, 畳んだ「ほかの始め方」を開いて「見本のデータを入れる」を押す
 * 関数
 */
async function addSamples(page: Page) {
  const others = page.locator('details', { hasText: 'ほかの始め方' })
  await others.locator('summary').click()
  await others.getByRole('button', { name: '見本のデータを入れる' }).click()
}

/**
 * 見本を入れた結果の文 (role=status). 同じ画面の別の欄も読み込みの間は「読み込み中」の status を出すので,
 * 見本の文に絞る (絞らないと, 読み込みが残っている間は 2 つに当たって止まる)
 */
function samplesStatus(page: Page) {
  return page.getByRole('status').filter({ hasText: /^見本/ })
}

// ML-Studio を開き, 問題の設定の段階で問題を作り, 問題の欄で選んで開く
test('問題を作り, 問題の欄で選んで開く', async ({ page }, testInfo) => {
  // 画面の例外と console のエラー (React を 2 つ読んだときなど) を集める
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })

  // トークンを Cookie に置いてホームを開き, 「新しい問題を作る」で問題の設定の段階に移る
  await openProblemStage(page)
  const stages = page.getByRole('navigation', { name: '段階' })
  await expect(stages.getByRole('link', { name: '問題の設定' })).toHaveAttribute(
    'aria-current',
    'step',
  )
  const select = page.getByLabel('問題', { exact: true })
  await expect(select).toHaveValue('')

  // 問題の設定の段階の画面で新しく作ると開き, ML-Studio の欄にも出て選ばれる. 名前はやり直し
  // (CI の retries) と繰り返しごとに分ける (ML-Studio の保存場所は起動のときに 1 度だけ消すので,
  // 前の回に作った同じ名前の問題が欄に残るため)
  const name = `総菜の需要 ${testInfo.repeatEachIndex}-${testInfo.retry}`
  await page.getByLabel(/^問題の名前/).fill(name)
  await page.getByRole('button', { name: '作る', exact: true }).click()
  await expect(page).toHaveURL(/\/problem\/problems\/[^/]+(\?.*)?$/)
  await expect(page.getByRole('heading', { name })).toBeVisible()
  await expectSubHeading(page, '問題の設定')
  const opened = new URL(page.url()).pathname.split('/').pop()!
  await expect(select.getByRole('option', { name, exact: true })).toHaveCount(1)
  await expect(select).toHaveValue(opened)

  // 選びを外すと一覧に戻り, 欄で選ぶと開く
  await select.selectOption('')
  await expect(page).toHaveURL(/\/problem(\?.*)?$/)
  await expect(page.getByRole('heading', { name: '問題の設定', exact: true })).toBeVisible()
  await expectStageHeading(page, '問題の設定')
  await select.selectOption({ label: name })
  await expect(page).toHaveURL(new RegExp(`/problem/problems/${opened}(\\?.*)?$`))
  await expect(page.getByRole('heading', { name })).toBeVisible()

  // 再読み込みでも選びを保つ
  await page.reload()
  await expect(select).toHaveValue(opened)
  await expect(page.getByRole('heading', { name })).toBeVisible()

  // 知らない頭はホームに移り, 作った問題が一覧に出る. 行には次にすることを出す
  await page.goto('/unknown')
  await expect(page).toHaveURL(HOME_URL)
  await expect(page.getByRole('heading', { level: 1, name: '問題の一覧' })).toBeVisible(STAGE_SHOWN)
  await expect(page.getByRole('navigation', { name: '段階' })).toHaveCount(0)
  await expect(select).toHaveValue('')
  const row = page
    .getByRole('listitem')
    .filter({ has: page.getByRole('link', { name, exact: true }) })
  await expect(row.getByTestId('home-next')).toContainText('次にすること')

  // 行を押すと問題のページが開く
  await row.getByRole('link', { name, exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/overview\\?project=${opened}$`))
  await expect(page.getByRole('heading', { level: 1, name })).toBeVisible()
  await expect(select).toHaveValue(opened)

  // アプリの名前でホームに戻る
  await page.getByRole('link', { name: 'ML-Studio', exact: true }).click()
  await expect(page).toHaveURL(HOME_URL)
  await expect(page.getByRole('heading', { level: 1, name: '問題の一覧' })).toBeVisible()

  // 戻るで段階に合わない経路に来ても, ML-Studio がホームに置き換える
  // (e2e は DOM の型を持たないので, ページの中で動かす式を文字列で渡す)
  await page.evaluate(
    "history.pushState(null, '', '/unknown'); dispatchEvent(new PopStateEvent('popstate'))",
  )
  await expect(page).toHaveURL(HOME_URL)
  await expect(page.getByRole('heading', { level: 1, name: '問題の一覧' })).toBeVisible()

  // 問題の無い古い URL は, ホームを開いた後も前に開いた問題で開く
  await page.goto('/problem')
  await expect(page).toHaveURL(new RegExp(`/problem/problems/${opened}(\\?.*)?$`))
  await expect(page.getByRole('heading', { name })).toBeVisible()

  expect(errors).toEqual([])
})

// ML-Studio で選んだ問題を引き継いでデータの分析の段階に移り, 段階の中の移動, API の呼び出し,
// ML-Studio のライトモードとダークモードの切り替えが ML-Fathom の画面に効くことを確かめる
test('選んだ問題を引き継いでデータの分析の段階を開く', async ({ page }, testInfo) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })

  // 問題を作って ML-Studio の欄で選ぶ
  await openProblemStage(page)
  await page.getByLabel(/^問題の名前/).fill('店の売上')
  await page.getByRole('button', { name: '作る', exact: true }).click()
  await expect(page).toHaveURL(/\/problem\/problems\/[^/]+(\?.*)?$/)
  const opened = new URL(page.url()).pathname.split('/').pop()!
  const select = page.getByLabel('問題', { exact: true })
  await expect(select).toHaveValue(opened)

  // 段階の並びでデータの分析に移ると, 選んだ問題の欄を ML-Fathom の API から出す
  const problems = page.waitForResponse(
    (response) => new URL(response.url()).pathname === '/api/data/problems',
  )
  const stages = page.getByRole('navigation', { name: '段階' })
  await stages.getByRole('link', { name: 'データの分析' }).click()
  await expect(page).toHaveURL(/\/data(\?.*)?$/)
  expect((await problems).status()).toBe(200)
  await expect(stages.getByRole('link', { name: 'データの分析' })).toHaveAttribute(
    'aria-current',
    'step',
  )
  await expect(page.getByRole('heading', { name: 'データの分析', exact: true })).toBeVisible()
  await expectStageHeading(page, 'データの分析')
  const card = page.getByRole('region', { name: '選んだ問題', exact: true })
  await expect(card.getByText('店の売上')).toBeVisible()
  await expect(card.getByText(new RegExp(`/${opened}/problem\\.yaml$`))).toBeVisible()
  await expect(select).toHaveValue(opened)
  // ML-Studio に載せたときはアプリの名前とライトモードとダークモードの切り替えを出さない (ML-Studio の上部のバーが持つ)
  await expect(page.getByRole('button', { name: /モードにする$/ })).toHaveCount(1)

  // 段階の中の移動は /data の下に留まり, 再読み込みしても同じ画面を開く
  const side = page.getByRole('navigation', { name: '移動' })
  const datasets = page.waitForResponse(
    (response) => new URL(response.url()).pathname === '/api/data/datasets',
  )
  await side.getByRole('link', { name: 'データセット' }).click()
  await expect(page).toHaveURL(/\/data\/datasets(\?.*)?$/)
  expect((await datasets).status()).toBe(200)
  await expect(page.getByRole('heading', { name: '書き出したデータセット' })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: '書き出したデータセット' })).toBeVisible()
  await side.getByRole('link', { name: 'データ', exact: true }).click()
  await expect(page).toHaveURL(/\/data(\?.*)?$/)

  // 書き込みの API も ML-Studio の確認 (トークンと Origin) を通る
  const samples = page.waitForResponse(
    (response) => new URL(response.url()).pathname === '/api/data/samples',
  )
  // (見本は登録済みの場所を登録し直さないので, やり直しと繰り返しの 2 回目からは「登録済み」と
  // 出る. 最初の回は保存場所が新しく, studio で見本を入れるのはこのテストだけで workers も 1 なので,
  // 5 件の登録を求める (登録できたのに API が空を返すエラーを拾うため). どの回でも, 全てのデータを
  // 出すと 5 つの見本が 1 つずつ並ぶ)
  await addSamples(page)
  expect((await samples).status()).toBe(200)
  const first = testInfo.retry === 0 && testInfo.repeatEachIndex === 0
  await expect(samplesStatus(page)).toHaveText(
    first ? /^見本を 5 件登録しました/ : /^(見本を \d+ 件登録しました|見本は登録済みです)/,
    { timeout: 30_000 },
  )
  await page.getByLabel(/^全てのデータを出す/).check()
  // 見本の名前は ML-Fathom の backend/src/ml_fathom/samples.py の SAMPLES の鍵
  for (const sample of [
    '顧客の解約 (表)',
    '電力の使用量 (時系列)',
    '図形 (画像)',
    'レビュー (文)',
    '物体 (点群)',
  ]) {
    await expect(page.getByRole('link', { name: sample, exact: true })).toHaveCount(1)
  }

  // ML-Studio のライトモードとダークモードの切り替えが段階の画面の色に効く
  // (e2e は DOM の型を持たないので, ページの中で動かす関数を文字列で渡す)
  const color = () =>
    page.evaluate<string>(
      `getComputedStyle(document.querySelector('nav[aria-label="移動"]')).backgroundColor`,
    )
  const light = await color()
  await page.getByRole('button', { name: 'ダークモードにする' }).click()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await expect.poll(color).not.toBe(light)
  await page.getByRole('button', { name: 'ライトモードにする' }).click()
  await expect.poll(color).toBe(light)

  // 問題の設定の段階に戻ると, 同じ問題を開く
  await stages.getByRole('link', { name: '問題の設定' }).click()
  await expect(page).toHaveURL(new RegExp(`/problem/problems/${opened}(\\?.*)?$`))
  await expect(page.getByRole('heading', { name: '店の売上' })).toBeVisible()

  expect(errors).toEqual([])
})

// ML-Studio で選んだ問題を引き継いでモデルの作成・選定の段階に移り, ML-CreateArchitecture の
// 画面が ML-Studio で選んだ問題を受け取り, 前提が不足の間は ① に戻るボタンだけを出すことを確かめる
test('選んだ問題を引き継いでモデルの作成・選定の段階を開く', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })

  // 問題を作って ML-Studio の欄で選ぶ
  await openProblemStage(page)
  await page.getByLabel(/^問題の名前/).fill('部品の需要')
  await page.getByRole('button', { name: '作る', exact: true }).click()
  await expect(page).toHaveURL(/\/problem\/problems\/[^/]+(\?.*)?$/)
  const opened = new URL(page.url()).pathname.split('/').pop()!
  // (段階の画面の「問題の名前」などの欄と分けるため, 名前を全て合わせる)
  const select = page.getByLabel('問題', { exact: true })
  await expect(select).toHaveValue(opened)

  // 段階の並びでモデルの作成・選定に移ると, ML-CreateArchitecture の画面が API を /api/model の
  // 下に呼んで開く
  const checked = page.waitForResponse(
    (response) => new URL(response.url()).pathname === '/api/model/check',
  )
  const stages = page.getByRole('navigation', { name: '段階' })
  await stages.getByRole('link', { name: 'モデルの作成・選定' }).click()
  await expect(page).toHaveURL(/\/model(\?.*)?$/)
  expect((await checked).status()).toBe(200)
  await expect(stages.getByRole('link', { name: 'モデルの作成・選定' })).toHaveAttribute(
    'aria-current',
    'step',
  )
  // (① 決める欄は ML-CreateArchitecture の画面を読み込んでから出るので, 負荷が高いと 5 秒を超える)
  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  await expectStageHeading(page, 'モデルの作成・選定')
  await expect(select).toHaveValue(opened)
  // ML-Studio に載せたときはアプリの名前とライトモードとダークモードの切り替えを出さない (ML-Studio の上部のバーが持つ)
  await expect(page.getByRole('heading', { name: 'ML-CreateArchitecture' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: /モードにする$/ })).toHaveCount(1)

  // まだ学習のプロジェクトを書き出していないので, ① に前提が不足の文と戻るボタンだけが出て,
  // ② 調整する欄と ③ 詳しく見る欄は出ない (docs/DESIGN.md の「進捗と次にすること」と「画面の部品」)
  const blocked = modelDecide(page).getByRole('region', { name: '前提が不足', exact: true })
  await expect(blocked).toContainText('問題の設定が完了していません')
  await expect(
    blocked.getByRole('button', { name: '問題の設定の段階へ戻る', exact: true }),
  ).toBeVisible()
  await expect(page.getByRole('button', { name: /^調整する/ })).toHaveCount(0)
  await expect(page.getByRole('button', { name: /^詳しく見る/ })).toHaveCount(0)

  // 問題の設定の段階に戻ると, 同じ問題を開く
  await stages.getByRole('link', { name: '問題の設定' }).click()
  await expect(page).toHaveURL(new RegExp(`/problem/problems/${opened}(\\?.*)?$`))
  await expect(page.getByRole('heading', { name: '部品の需要' })).toBeVisible()

  expect(errors).toEqual([])
})

// ML-Studio で選んだ問題を引き継いで学習・評価の段階に移り, ML-Dashboard の画面が ML-Studio で選んだ
// 問題の欄を出し, ML-Studio のライトモードとダークモードの切り替えが段階の画面に効くことを確かめる
test('選んだ問題を引き継いで学習・評価の段階を開く', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })

  // 問題を作って ML-Studio の欄で選ぶ
  await openProblemStage(page)
  await page.getByLabel(/^問題の名前/).fill('機械の故障')
  await page.getByRole('button', { name: '作る', exact: true }).click()
  await expect(page).toHaveURL(/\/problem\/problems\/[^/]+(\?.*)?$/)
  const opened = new URL(page.url()).pathname.split('/').pop()!
  const select = page.getByLabel('問題', { exact: true })
  await expect(select).toHaveValue(opened)

  // 段階の並びで学習・評価に移ると, ML-Dashboard の画面が API を /api/train の下に呼んで開き,
  // ML-Studio で選んだ問題を読む
  const problem = page.waitForResponse(
    (response) => new URL(response.url()).pathname === `/api/train/problems/${opened}/project`,
  )
  const stages = page.getByRole('navigation', { name: '段階' })
  await stages.getByRole('link', { name: '学習・評価' }).click()
  await expect(page).toHaveURL(/\/train(\?.*)?$/)
  expect((await problem).status()).toBe(200)
  await expect(stages.getByRole('link', { name: '学習・評価' })).toHaveAttribute(
    'aria-current',
    'step',
  )
  await expect(page.getByRole('heading', { name: 'プロジェクト', exact: true })).toBeVisible()
  await expectStageHeading(page, '学習・評価')
  await expect(select).toHaveValue(opened)
  // ML-Studio に載せたときはアプリの名前とライトモードとダークモードの切り替えを出さない (ML-Studio の上部のバーが持つ)
  await expect(page.getByText('ML-Dashboard', { exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: /モードにする$/ })).toHaveCount(1)

  // ML-Studio で選んだ問題の欄 (まだ学習のプロジェクトを記録していないので, 開けない理由も出す)
  const note = page.getByRole('region', { name: '選んだ問題', exact: true })
  await expect(note.getByText('機械の故障', { exact: true })).toBeVisible()
  await expect(note.getByText(opened, { exact: true })).toBeVisible()
  await expect(note.getByText(/プロジェクトの記録がありません/)).toBeVisible()

  // ML-Studio のライトモードとダークモードの切り替えが段階の画面の色 (色の変数) に効く
  // (e2e は DOM の型を持たないので, ページの中で動かす関数を文字列で渡す)
  const color = () =>
    page.evaluate<string>(
      `getComputedStyle([...document.querySelectorAll('section')].find((section) => section.querySelector('h2')?.textContent === '選んだ問題')).backgroundColor`,
    )
  const light = await color()
  await page.getByRole('button', { name: 'ダークモードにする' }).click()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await expect.poll(color).not.toBe(light)
  await page.getByRole('button', { name: 'ライトモードにする' }).click()
  await expect.poll(color).toBe(light)

  // 段階の中の移動 (左の欄のジョブ) は /train の下に留まる
  await page.getByRole('link', { name: 'ジョブ', exact: true }).click()
  await expect(page).toHaveURL(/\/train\/jobs(\?.*)?$/)
  await expect(page.getByRole('heading', { name: 'ジョブ', exact: true })).toBeVisible()

  // 問題の設定の段階に戻ると, 同じ問題を開く
  await stages.getByRole('link', { name: '問題の設定' }).click()
  await expect(page).toHaveURL(new RegExp(`/problem/problems/${opened}(\\?.*)?$`))
  await expect(page.getByRole('heading', { name: '機械の故障' })).toBeVisible()

  expect(errors).toEqual([])
})

// 学習・評価の段階で, ブラウザの戻ると進むが段階の中の移動と段階をまたぐ移動の両方で効き,
// 作り直した段階の画面が今の経路を読むことを確かめる
test('学習・評価の段階でブラウザの戻ると進むが段階の中と段階をまたいで効く', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })

  await openProblemStage(page)
  const stages = page.getByRole('navigation', { name: '段階' })
  const train = stages.getByRole('link', { name: '学習・評価' })
  const projects = page.getByRole('heading', { name: 'プロジェクト', exact: true })
  const jobs = page.getByRole('heading', { name: 'ジョブ', exact: true })

  // 段階の並びで学習・評価に移り, 段階の中のリンクでジョブに移る
  await train.click()
  await expect(page).toHaveURL(/\/train(\?.*)?$/)
  await expect(projects).toBeVisible()
  await page.getByRole('link', { name: 'ジョブ', exact: true }).click()
  await expect(page).toHaveURL(/\/train\/jobs(\?.*)?$/)
  await expect(jobs).toBeVisible()

  // 段階の中で戻ると /train の画面に, 進むとジョブの画面に戻る
  await page.goBack()
  await expect(page).toHaveURL(/\/train(\?.*)?$/)
  await expect(projects).toBeVisible()
  await expect(jobs).toHaveCount(0)
  await page.goForward()
  await expect(page).toHaveURL(/\/train\/jobs(\?.*)?$/)
  await expect(jobs).toBeVisible()
  await expect(projects).toHaveCount(0)

  // 段階の並びで問題の設定に移って戻ると, 作り直した学習・評価の段階の画面が今の経路
  // (/train/jobs) を読んで出す
  await stages.getByRole('link', { name: '問題の設定' }).click()
  await expect(page).toHaveURL(/\/problem(\?.*)?$/)
  await expect(page.getByLabel(/^問題の名前/)).toBeVisible()
  await page.goBack()
  await expect(page).toHaveURL(/\/train\/jobs(\?.*)?$/)
  await expect(jobs).toBeVisible()
  await expect(train).toHaveAttribute('aria-current', 'step')

  // 作り直した後の段階の画面でも, 段階の中の戻ると進むが効く
  await page.goBack()
  await expect(page).toHaveURL(/\/train(\?.*)?$/)
  await expect(projects).toBeVisible()
  await page.goForward()
  await expect(page).toHaveURL(/\/train\/jobs(\?.*)?$/)
  await expect(jobs).toBeVisible()

  // 段階をまたいで進むと, 問題の設定の段階の画面に戻る
  await page.goForward()
  await expect(page).toHaveURL(/\/problem(\?.*)?$/)
  await expect(page.getByLabel(/^問題の名前/)).toBeVisible()

  expect(errors).toEqual([])
})

// ML-Studio の欄で問題を選んだ状態でも, 段階をまたいで戻ると作り直した学習・評価の段階の画面が
// 今の経路を保つ (ML-Studio の選びに合わせる見張りが一覧に移さない) ことを確かめる
test('問題を選んだまま学習・評価の段階に戻っても今の経路を保つ', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })

  // 問題を作って ML-Studio の欄で選ぶ
  await openProblemStage(page)
  await page.getByLabel(/^問題の名前/).fill('窯の温度')
  await page.getByRole('button', { name: '作る', exact: true }).click()
  await expect(page).toHaveURL(/\/problem\/problems\/[^/]+(\?.*)?$/)
  const opened = new URL(page.url()).pathname.split('/').pop()!
  const select = page.getByLabel('問題', { exact: true })
  await expect(select).toHaveValue(opened)

  const stages = page.getByRole('navigation', { name: '段階' })
  const train = stages.getByRole('link', { name: '学習・評価' })
  const jobs = page.getByRole('heading', { name: 'ジョブ', exact: true })

  // 段階の並びで学習・評価に移り, 段階の中のリンクでジョブに移る
  await train.click()
  await expect(page).toHaveURL(/\/train(\?.*)?$/)
  await expect(page.getByRole('heading', { name: 'プロジェクト', exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'ジョブ', exact: true }).click()
  await expect(page).toHaveURL(/\/train\/jobs(\?.*)?$/)
  await expect(jobs).toBeVisible()

  // 問題の設定の段階に移ると, 選んだ問題を開く
  await stages.getByRole('link', { name: '問題の設定' }).click()
  await expect(page).toHaveURL(new RegExp(`/problem/problems/${opened}(\\?.*)?$`))
  await expect(page.getByRole('heading', { name: '窯の温度' })).toBeVisible()

  // 戻ると, 作り直した学習・評価の段階の画面が選びを受け取っても /train/jobs に留まる
  await page.goBack()
  await expect(page).toHaveURL(/\/train\/jobs(\?.*)?$/)
  await expect(jobs).toBeVisible()
  await expect(train).toHaveAttribute('aria-current', 'step')
  await expect(select).toHaveValue(opened)

  // 段階の中で戻ると /train に移り, 進むと /train/jobs に戻る
  await page.goBack()
  await expect(page).toHaveURL(/\/train(\?.*)?$/)
  await page.goForward()
  await expect(page).toHaveURL(/\/train\/jobs(\?.*)?$/)
  await expect(jobs).toBeVisible()

  // 段階をまたいで進むと, 選んだ問題の画面に戻る (一覧に移していれば, 進む先の履歴が消える)
  await page.goForward()
  await expect(page).toHaveURL(new RegExp(`/problem/problems/${opened}(\\?.*)?$`))
  await expect(page.getByRole('heading', { name: '窯の温度' })).toBeVisible()

  expect(errors).toEqual([])
})

// 段階を往復しても, 外した学習・評価の段階の画面のルーターが戻ると進むの見張りを残さず,
// 作り直した画面が見張りを付け直すことを確かめる (残っても欠けても画面の見え方はすぐには
// 変わらないので, 生きている見張りの数で見る. ML-Studio とルーターの見張りは決まった数なので等しさで比べる)
test('学習・評価の段階を往復しても戻ると進むの見張りの数が変わらない', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
  // window の popstate の見張りを, 関数と capture の組で数えて window.__popstate に出す
  // (同じ組の付け直しと, 付けていない組の外しは数を変えないので, 組の集まりで数える.
  // e2e は DOM の型を持たないので, ページの中で動かす式を文字列で渡す)
  await page.addInitScript(`(() => {
    const alive = new Set()
    const key = (listener, options) => {
      const capture = typeof options === 'boolean' ? options : Boolean(options?.capture)
      return { listener, capture }
    }
    const find = (listener, capture) =>
      [...alive].find((item) => item.listener === listener && item.capture === capture)
    const add = window.addEventListener
    const remove = window.removeEventListener
    window.addEventListener = function (type, listener, options) {
      if (type === 'popstate' && listener) {
        const { capture } = key(listener, options)
        if (!find(listener, capture)) alive.add({ listener, capture })
      }
      return add.call(this, type, listener, options)
    }
    window.removeEventListener = function (type, listener, options) {
      if (type === 'popstate' && listener) {
        const item = find(listener, key(listener, options).capture)
        if (item) alive.delete(item)
      }
      return remove.call(this, type, listener, options)
    }
    Object.defineProperty(window, '__popstate', { get: () => alive.size })
  })()`)
  const watchers = () => page.evaluate<number>('window.__popstate')

  await openProblemStage(page)
  const stages = page.getByRole('navigation', { name: '段階' })
  const projects = page.getByRole('heading', { name: 'プロジェクト', exact: true })

  // 最初に学習・評価の段階を開いたときの見張りの数
  await stages.getByRole('link', { name: '学習・評価' }).click()
  await expect(page).toHaveURL(/\/train(\?.*)?$/)
  await expect(projects).toBeVisible()
  const first = await watchers()
  // 数える仕掛けが効いている (ML-Studio とルーターの見張りが見える)
  expect(first).toBeGreaterThan(0)

  // 問題の設定と学習・評価を 3 度往復しても, 見張りの数が最初と同じ
  for (let round = 0; round < 3; round += 1) {
    await stages.getByRole('link', { name: '問題の設定' }).click()
    await expect(page).toHaveURL(/\/problem(\?.*)?$/)
    await expect(page.getByLabel(/^問題の名前/)).toBeVisible()
    await stages.getByRole('link', { name: '学習・評価' }).click()
    await expect(page).toHaveURL(/\/train(\?.*)?$/)
    await expect(projects).toBeVisible()
  }
  expect(await watchers()).toBe(first)

  expect(errors).toEqual([])
})

// ML-Studio で選んだ問題を引き継いで推論の段階に移り, ML-Provide の画面が実験の一覧を ML-Studio の
// 問題で絞り, ML-Studio のライトモードとダークモードの切り替えが段階の画面に効くことを確かめる
test('選んだ問題を引き継いで推論の段階を開く', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })

  // 問題を作って ML-Studio の欄で選ぶ
  await openProblemStage(page)
  await page.getByLabel(/^問題の名前/).fill('解約の見込み')
  await page.getByRole('button', { name: '作る', exact: true }).click()
  await expect(page).toHaveURL(/\/problem\/problems\/[^/]+(\?.*)?$/)
  const opened = new URL(page.url()).pathname.split('/').pop()!
  const select = page.getByLabel('問題', { exact: true })
  await expect(select).toHaveValue(opened)

  // 段階の並びで推論に移ると, ML-Provide の画面が API を /api/infer の下に呼んで開く
  const bundles = page.waitForResponse(
    (response) => new URL(response.url()).pathname === '/api/infer/bundles',
  )
  const stages = page.getByRole('navigation', { name: '段階' })
  await stages.getByRole('link', { name: '推論' }).click()
  await expect(page).toHaveURL(/\/infer(\?.*)?$/)
  expect((await bundles).status()).toBe(200)
  await expect(stages.getByRole('link', { name: '推論' })).toHaveAttribute('aria-current', 'step')
  await expect(page.getByRole('heading', { name: '推論パッケージ', exact: true })).toBeVisible()
  await expectStageHeading(page, '推論')
  await expect(select).toHaveValue(opened)
  // ML-Studio に載せたときはアプリの名前とライトモードとダークモードの切り替えを出さない (ML-Studio の上部のバーが持つ)
  await expect(page.getByText('ML-Provide', { exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: /モードにする$/ })).toHaveCount(1)

  // 実験の一覧は ML-Studio で選んだ問題で絞る (まだ実験が無いので, 無いと出す)
  const experiments = page.waitForResponse((response) => {
    const url = new URL(response.url())
    return url.pathname === '/api/infer/experiments' && url.searchParams.get('project') === opened
  })
  await page.getByRole('button', { name: '実験の一覧から登録' }).click()
  expect((await experiments).status()).toBe(200)
  const dialog = page.getByRole('dialog', { name: '実験の一覧から登録' })
  await expect(
    dialog.getByText(
      '選んだ問題の実験から登録した推論パッケージは登録と同時にその問題につなぎます',
      {
        exact: false,
      },
    ),
  ).toBeVisible()
  await expect(dialog.getByText(/推論パッケージがある実験がありません/)).toBeVisible()
  await dialog.getByRole('button', { name: '閉じる' }).click()
  await expect(dialog).toHaveCount(0)

  // ML-Studio のライトモードとダークモードの切り替えが段階の画面の色 (色の変数) に効く
  // (e2e は DOM の型を持たないので, ページの中で動かす関数を文字列で渡す)
  const color = () =>
    page.evaluate<string>(
      `getComputedStyle(document.querySelector('nav[aria-label="移動"]')).backgroundColor`,
    )
  const light = await color()
  await page.getByRole('button', { name: 'ダークモードにする' }).click()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await expect.poll(color).not.toBe(light)
  await page.getByRole('button', { name: 'ライトモードにする' }).click()
  await expect.poll(color).toBe(light)

  // 段階の中の移動 (左の欄の結果) は /infer の下に留まる
  await page.getByRole('link', { name: '結果', exact: true }).click()
  await expect(page).toHaveURL(/\/infer\/results(\?.*)?$/)
  await expect(page.getByRole('heading', { name: '結果', exact: true })).toBeVisible()

  // 問題の設定の段階に戻ると, 同じ問題を開く
  await stages.getByRole('link', { name: '問題の設定' }).click()
  await expect(page).toHaveURL(new RegExp(`/problem/problems/${opened}(\\?.*)?$`))
  await expect(page.getByRole('heading', { name: '解約の見込み' })).toBeVisible()

  expect(errors).toEqual([])
})

// 段階のルートの部品は段階ごとに分けて読む. 最初は開いた段階の分だけを読み, 各段階の頭を直に
// 開いても再読み込みしても段階の画面を出す
test('段階の画面を段階ごとに読み, 直に開いても再読み込みしても出す', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
  // 読んだ段階のチャンク (ビルドの名前はルートの部品のファイルの名前から付く. 各アプリの
  // 画面のパッケージの exports の `.` が src/StageApp.tsx である前提)
  const chunks = new Set<string>()
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname
    if (/\/assets\/StageApp-[^/]+\.js$/.test(path)) chunks.add(path)
  })

  await openProblemStage(page)
  await expect(page.getByLabel(/^問題の名前/)).toBeVisible()
  expect(chunks.size).toBe(1)

  // モデルの作成・選定の頭を直に開き, 再読み込みしても ① 決める欄を出す
  await page.goto('/model')
  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  await page.reload()
  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  await expectStageHeading(page, 'モデルの作成・選定')
  await expect(
    page
      .getByRole('navigation', { name: '段階' })
      .getByRole('link', { name: 'モデルの作成・選定' }),
  ).toHaveAttribute('aria-current', 'step')

  // データの分析の段階の中の経路を直に開き, 再読み込みしても同じ画面を出す
  await page.goto('/data/datasets')
  await expect(page.getByRole('heading', { name: '書き出したデータセット' })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: '書き出したデータセット' })).toBeVisible()
  await expectSubHeading(page, 'データの分析')
  expect(chunks.size).toBe(3)

  // 学習・評価の段階の中の経路を直に開き, 再読み込みしても同じ画面を出す
  await page.goto('/train/jobs')
  await expect(page.getByRole('heading', { name: 'ジョブ', exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'ジョブ', exact: true })).toBeVisible()
  await expectSubHeading(page, '学習・評価')
  await expect(
    page.getByRole('navigation', { name: '段階' }).getByRole('link', { name: '学習・評価' }),
  ).toHaveAttribute('aria-current', 'step')
  expect(chunks.size).toBe(4)

  // 推論の段階の中の経路を直に開き, 再読み込みしても同じ画面を出す
  await page.goto('/infer/results')
  await expect(page.getByRole('heading', { name: '結果', exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: '結果', exact: true })).toBeVisible()
  await expectSubHeading(page, '推論')
  await expect(
    page.getByRole('navigation', { name: '段階' }).getByRole('link', { name: '推論' }),
  ).toHaveAttribute('aria-current', 'step')
  expect(chunks.size).toBe(5)

  expect(errors).toEqual([])
})

// 段階の画面を読めないときは, ML-Studio のバーを残して段階の場所に理由と再読み込みのボタンを出し,
// 再読み込みで読み直す
test('段階の画面を読めないときは理由を出し, 再読み込みで読み直す', async ({ page }) => {
  await openProblemStage(page)
  await expect(page.getByLabel(/^問題の名前/)).toBeVisible()

  // 問題の設定の段階を開いた後は, 段階のチャンクを読めなくする
  await page.route(/\/assets\/StageApp-[^/]+\.js$/, (route) => route.abort())
  const stages = page.getByRole('navigation', { name: '段階' })
  await stages.getByRole('link', { name: 'データの分析' }).click()
  await expect(page).toHaveURL(/\/data(\?.*)?$/)
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('段階の画面を出せません')
  await expect(page.getByLabel('問題', { exact: true })).toBeVisible()

  // 読めるように戻して再読み込みすると, データの分析の段階を出す
  await page.unroute(/\/assets\/StageApp-[^/]+\.js$/)
  await alert.getByRole('button', { name: '再読み込み' }).click()
  await expect(page.getByRole('heading', { name: 'データの分析', exact: true })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

// モデルの作成・選定の段階で, ML-Studio の上部のバーに focus があるときのキーが段階の中身を変えないこと
// と, 書きかけのまま段階を移って戻るか ML-Studio の欄で問題を替えて戻ると下書きから
// 戻せることを確かめる (docs/DESIGN.md の「画面の部品」). ML-Studio のライトモードとダークモードの切り替えがキャンバスに効くことも,
// キャンバスを出せるこの問題で確かめる
test('ML-Studio の上部のバーのキーで段階の中身を変えず, 書きかけを下書きから戻せる', async ({
  page,
}) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  // 確認ダイアログは, 書きかけのまま読み込み直すときの離れる前の確認だけが出る (下書きを
  // 開くときは今の変更が無い). 他が出たらエラーとして断る
  let leaving = false
  page.on('dialog', (dialog) => {
    if (leaving && dialog.type() === 'beforeunload') {
      void dialog.accept()
      return
    }
    errors.push(`想定しない確かめ: ${dialog.message()}`)
    void dialog.dismiss()
  })

  // ML-Studio の欄で替える 2 つの問題を作り, 後で替える先から作って, 書きかけの元を選ぶ.
  // モデルの作成・選定の段階は前提 (学習のプロジェクトとデータセット) が無いとキャンバスを出さないので,
  // どちらも書き出し, 定義を保存しておく (保存した定義は全結合の 2 層の例 mlp で, 入力は x)
  test.setTimeout(300_000)
  await openProblemStage(page)
  const select = page.getByLabel('問題', { exact: true })
  const other = await sampleWithModel(page)
  const own = await sampleWithModel(page)
  await expect(select).toHaveValue(own)
  const stages = page.getByRole('navigation', { name: '段階' })
  // ノードと部品の一覧は ② 調整する欄の中にある. 雛形を開いたときに畳んだ部品の一覧も開く
  await openModelEditor(page)
  const openParts = page.getByRole('button', { name: '部品の一覧を開く', exact: true })
  if (await openParts.isVisible()) await openParts.click()
  const edges = page.locator('.react-flow__edge')
  await expect(edges).not.toHaveCount(0)
  const saved = await edges.count()

  // ML-Studio のライトモードとダークモードの切り替えがキャンバスのライトモードとダークモード (React Flow の colorMode) に効く
  const canvas = page.locator('.react-flow')
  await expect(canvas).not.toHaveClass(/\bdark\b/)
  await page.getByRole('button', { name: 'ダークモードにする' }).click()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await expect(canvas).toHaveClass(/\bdark\b/)
  await page.getByRole('button', { name: 'ライトモードにする' }).click()
  await expect(canvas).not.toHaveClass(/\bdark\b/)

  // x → relu1 を置いて選ぶ (書きかけになる)
  await page.locator('[data-id="x"]').click()
  await page.getByPlaceholder('部品を探す').fill('nn.ReLU')
  await page.getByPlaceholder('部品を探す').press('Enter')
  const relu = page.locator('[data-id="relu1"]')
  await expect(relu).toBeVisible()
  await expect(page.getByRole('button', { name: '保存 *' })).toBeVisible()
  await relu.click()

  // ML-Studio のバーのボタンに focus を置いて押したキーは, 1 つずつ中身を変えない
  const theme = page.getByRole('button', { name: /モードにする$/ })
  await expect(edges).toHaveCount(saved + 1)
  await theme.focus()
  for (const key of ['Delete', 'Backspace']) {
    // 選んだ relu1 を消さない
    await page.keyboard.press(key)
    await expect(theme).toBeFocused()
    await expect(relu).toHaveCount(1)
    await expect(edges).toHaveCount(saved + 1)
  }
  // 何も消していない状態の元に戻すで, 置いた relu1 を消さない
  await page.keyboard.press('ControlOrMeta+z')
  await expect(theme).toBeFocused()
  await expect(relu).toHaveCount(1)
  await expect(edges).toHaveCount(saved + 1)

  // 対照: 段階の中に focus を戻すと, 同じキーで消え, 元に戻すで戻る
  await relu.click()
  await page.keyboard.press('Delete')
  await expect(relu).toHaveCount(0)
  await page.keyboard.press('ControlOrMeta+z')
  await expect(relu).toBeVisible()

  // 待たずに段階を移って戻ると, 書きかけを下書きから戻せる
  await stages.getByRole('link', { name: '問題の設定' }).click()
  await expect(page).toHaveURL(new RegExp(`/problem/problems/${own}(\\?.*)?$`))
  await stages.getByRole('link', { name: 'モデルの作成・選定' }).click()
  await expect(page).toHaveURL(/\/model(\?.*)?$/)
  await openModelEditor(page)
  await expect(page.locator('[data-id="x"]')).toBeVisible()
  await expect(relu).toHaveCount(0)
  const draft = page.getByRole('region', { name: '保存していない定義の下書き' })
  await expect(draft).toBeVisible()
  await draft.getByRole('button', { name: '下書きを開く' }).click()
  await expect(relu).toBeVisible()
  await expect(page.getByRole('button', { name: '保存 *' })).toBeVisible()

  // 書きかけのまま ML-Studio の欄で問題を替えると, 待たずに元の問題の下書きに書き,
  // 替えた先の問題に記録した定義 (保存した mlp) を開く. 保存する名前を打った直後に替えて戻し,
  // 少し待って書く分を待たずに読み込み直しても (待っている書き込みは読み込み直しで消える),
  // 打った名前ごと下書きから戻せる
  const saveName = page.getByLabel('保存する名前')
  await saveName.fill('r10_project')
  await select.selectOption(other)
  await expect(select).toHaveValue(other)
  await expect(page).toHaveURL(/\/model(\?.*)?$/)
  // relu1 が消えてから開く (替える前の画面の欄を開かないため)
  await expect(relu).toHaveCount(0)
  await openModelEditor(page)
  await expect(page.locator('[data-id="x"]')).toBeVisible()
  await expect(relu).toHaveCount(0)
  await select.selectOption(own)
  await expect(select).toHaveValue(own)
  leaving = true
  await page.reload()
  leaving = false
  await expect(select).toHaveValue(own)
  await openModelEditor(page)
  await expect(page.locator('[data-id="x"]')).toBeVisible()
  await expect(relu).toHaveCount(0)
  await expect(draft).toContainText('r10_project')
  await draft.getByRole('button', { name: '下書きを開く' }).click()
  await expect(relu).toBeVisible()
  await expect(saveName).toHaveValue('r10_project')
  await expect(page.getByRole('button', { name: '保存 *' })).toBeVisible()

  expect(errors).toEqual([])
})

// 問題を選ぶと, 段階の並びに段階の進みの目印と状態の短い文が出て, バーの下に次にすることが出る (docs/DESIGN.md の「進捗と次にすること」)
test('問題を選ぶと, 段階の並びに状態の表示と次にする段階と次の 1 手が出る', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  await openProblemStage(page)
  const stages = page.getByRole('navigation', { name: '段階' })

  // 問題を選んでいないときは目印を出さず (名前に状態の文字が付かず), 選ぶと進みが出ると書く
  await expect(stages.getByText('問題を選ぶと進捗が出ます')).toBeVisible()
  for (const name of STAGE_NAMES)
    await expect(stages.getByRole('link', { name, exact: true })).toBeVisible()
  // 問題を選んでいないときは次にすることも出さない
  await expect(page.getByRole('region', { name: '次にすること' })).toHaveCount(0)

  // 問題を開く (ML-Studio の欄で選ばれる) と, 5 つの段階に目印が付く. 目印は名前の文字で読め (色だけにしない),
  // 次にする段階は 1 つだけ
  await openSample(page, '解約の引き止め', 'churn.csv')
  await expect(page).toHaveURL(/\/problem\/problems\/[^/]+(\?.*)?$/)
  await expect(stages.getByText('問題を選ぶと進捗が出ます')).toHaveCount(0)
  await expectMarks(page, ['none', 'waiting', 'waiting', 'waiting', 'waiting'], '問題の設定')

  // 各段階の状態の短い文は常には出さず, ホバーで見える title とリンクの説明 (読み上げ) で伝える
  const summary = stages.getByTestId('stage-summary-problem')
  await expect(summary).toBeHidden()
  await expect(summary).not.toHaveText('')
  const problemLink = stages.getByRole('link', { name: /^問題の設定 / })
  await expect(problemLink).toHaveAttribute('title', (await summary.textContent())!)
  await expect(problemLink).toHaveAccessibleDescription((await summary.textContent())!)
  const id = new URL(page.url()).pathname.split('/').pop()!

  // 段階を移っても目印は読み直されて残る
  await stages.getByRole('link', { name: /^データの分析 / }).click()
  await expect(page).toHaveURL(/\/data(\?.*)?$/)
  await expectMarks(page, ['none', 'waiting', 'waiting', 'waiting', 'waiting'], '問題の設定')

  // バーの下の次にすることは, 次にする段階 (問題の設定) で何をするかの文と, そこへ行くボタンを出す
  // (段階が next を返さないときは「問題の設定を開く」). 押すと選んだ問題のまま問題の設定の段階へ移る
  const bar = page.getByRole('region', { name: '次にすること' })
  await expect(bar).toBeVisible()
  await expect(bar.getByTestId('next-step-detail')).not.toHaveText('')
  const go = bar.getByRole('link')
  await expect(go).toHaveCount(1)
  await expect(go).toHaveAttribute('href', new RegExp(`^/problem(/[^?]*)?\\?(.*&)?project=${id}`))
  await go.click()
  await expect(page).toHaveURL(new RegExp(`/problem(/[^?]*)?\\?(.*&)?project=${id}`))
  await expect(page.getByLabel('問題', { exact: true })).toHaveValue(id)
  expect(errors).toEqual([])
})

// データの入った問題を開くと, バーの次にすることが問題の設定の
// 段階の next (書き出して次の段階へ) を出す. 行き先 (問題の画面) にいる間はボタンでなく
// 「この画面で、」の文で, 別の段階からはボタンで問題の画面へ選んだ問題のまま戻る (docs/DESIGN.md の「進捗と次にすること」)
test('データの入った問題を開くと, 次の 1 手が段階の next を出す', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  await openProblemStage(page)
  await openSample(page, '解約の引き止め', 'churn.csv')
  await expect(page).toHaveURL(/\/problem\/problems\/[^/?]+(\?.*)?$/)
  const id = new URL(page.url()).pathname.split('/').pop()!

  // データが入っている (5 の節の手元のデータに行と列の数が出る)
  await page
    .getByRole('navigation', { name: '問いの節' })
    .getByRole('button', { name: /^5\b/ })
    .click()
  await expect(page.getByText('80 行、6 列')).toBeVisible({ timeout: 20_000 })

  // 次にすることは問題の設定の段階の next. 行き先は書き出すダイアログを開く問題の画面 (検索の
  // 引数 export) なので, 問題の画面にいてもボタンで出る
  const bar = page.getByRole('region', { name: '次にすること' })
  const go = bar.getByRole('link', { name: '書き出す', exact: true })
  await expect(go).toHaveAttribute('href', `/problem/problems/${id}?export=0&project=${id}`)

  // 別の段階からもボタンで問題の画面へ戻り, 書き出すダイアログが開く
  await page
    .getByRole('navigation', { name: '段階' })
    .getByRole('link', { name: /^データの分析/ })
    .click()
  await expect(page).toHaveURL(/\/data(\?.*)?$/)
  await go.click()
  const exporting = page.getByRole('dialog', { name: '学習のプロジェクトを書き出す' })
  await expect(exporting).toBeVisible()
  // 開いたら引数 export は外れる (読み込み直しで開き直さないため)
  await expect(page).toHaveURL(new RegExp(`/problem/problems/${id}\\?project=${id}$`))
  await page.keyboard.press('Escape')
  await expect(exporting).toBeHidden()
  expect(errors).toEqual([])
})

// 書き出す場所を変える道: 「場所を選んで書き出す」のダイアログで場所を入れて書き出し, ダイアログの中の
// 「<次の段階の名前>の段階へ」で選んだ問題のまま次の段階へ移る (docs/DESIGN.md の「進捗と次にすること」)
test('場所を選んで書き出すと, ダイアログの中のボタンで次の段階へ移る', async ({
  page,
}, testInfo) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const projectDir = `${process.cwd()}/e2e/.work/home/chosen-${testInfo.repeatEachIndex}-${testInfo.retry}`

  await openStudio(page)
  await openSample(page, '解約の引き止め', 'churn.csv')
  await expect(page).toHaveURL(/\/problem\/problems\/[^/?]+(\?.*)?$/)
  const id = new URL(page.url()).pathname.split('/').pop()!
  await expect(page.getByRole('button', { name: '書き出して次の段階へ' })).toBeEnabled({
    timeout: 20_000,
  })
  await page.getByRole('button', { name: '場所を選んで書き出す' }).click()
  const exporting = page.getByRole('dialog', { name: '学習のプロジェクトを書き出す' })
  await exporting.getByLabel('書き出すフォルダ (無ければ作る)').fill(projectDir)
  // ML-Studio の下では, 書き出すとそのままデータの分析の段階へ移る
  await exporting.getByRole('button', { name: '書き出して次の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/data[/?].*project=${id}`), { timeout: 20_000 })
  expect(existsSync(`${projectDir}/problem.yaml`)).toBe(true)
  expect(errors).toEqual([])
})

// 次にすることのバーのエミル (docs/DESIGN.md の「画面」): 中身が替わった時とバーを出した時だけ首を 3 回伸ばし,
// ボタンのまわりを光らせる. 同じ行き先のまま段階を移っても動かさない. 動きを減らす設定では止まった絵だけにする
test('次にすることが替わるとエミルが首を伸ばしてボタンを光らせ, 動きを減らす設定では止まる', async ({
  page,
}, testInfo) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const projectDir = `${process.cwd()}/e2e/.work/home/emil-${testInfo.repeatEachIndex}-${testInfo.retry}`

  await openStudio(page)
  await openSample(page, '解約の引き止め', 'churn.csv')
  await expect(page).toHaveURL(/\/problem\/problems\/[^/?]+(\?.*)?$/)
  await expect(page.getByRole('button', { name: '書き出して次の段階へ' })).toBeEnabled({
    timeout: 20_000,
  })
  const bar = page.getByRole('region', { name: '次にすること' })
  const emil = bar.getByTestId('emil')
  const go = bar.getByRole('link')
  /** ボタンに掛かっている動き (光らせる動き) の数 */
  const glowing = () => go.evaluate((element) => element.getAnimations().length)
  await expect(bar.getByRole('link', { name: '書き出す', exact: true })).toBeVisible()
  await expect(emil).toHaveAttribute('data-pose', 'point')
  // 絵は飾りなので読み上げから外す
  await expect(emil).toHaveAttribute('alt', '')
  const play = (await emil.getAttribute('data-play'))!

  // 同じ行き先のまま段階を移っても, 絵を置き直さない
  await page
    .getByRole('navigation', { name: '段階' })
    .getByRole('link', { name: /^データの分析/ })
    .click()
  await expect(page).toHaveURL(/\/data(\?.*)?$/)
  await expect(emil).toHaveAttribute('data-play', play)
  await bar.getByRole('link', { name: '書き出す', exact: true }).click()

  // 書き出すと次にすることがデータの分析の段階に替わり, 首を伸ばし直してボタンを光らせる
  const exporting = page.getByRole('dialog', { name: '学習のプロジェクトを書き出す' })
  await expect(exporting).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: '場所を選んで書き出す' }).click()
  await exporting.getByLabel('書き出すフォルダ (無ければ作る)').fill(projectDir)
  await exporting.getByRole('button', { name: '書き出して次の段階へ', exact: true }).click()
  // 書き出すとデータの分析の段階へ移る. 次にすることもデータの分析の段階に替わり, 絵は置き直すが,
  // 行き先の画面にいるので首は伸ばさず, ボタンも光らせない (この画面の場面)
  await expect(page).toHaveURL(/\/data[/?]/, STAGE_SHOWN)
  await expect(emil).not.toHaveAttribute('data-play', play, STAGE_SHOWN)
  await expect(emil).toHaveAttribute('data-pose', 'point-still')
  expect(await glowing()).toBe(0)
  // 行き先の外へ移っても, 一度出した中身では動かさない
  await page
    .getByRole('navigation', { name: '段階' })
    .getByRole('link', { name: /^問題の設定/ })
    .click()
  await expect(page).toHaveURL(/\/problem[/?]/, STAGE_SHOWN)
  await expect(emil).toHaveAttribute('data-pose', 'point-still')
  // バーを出し直すと, 行き先の外にいるので首を伸ばしてボタンを光らせる
  await page.reload()
  await expect(emil).toHaveAttribute('data-pose', 'point', STAGE_SHOWN)
  await expect.poll(glowing).toBeGreaterThan(0)

  // 動きを減らす設定では, 止まった絵にしてボタンを光らせない (開き直しても同じ)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await expect(emil).toHaveAttribute('data-pose', 'point-still')
  await expect.poll(glowing).toBe(0)
  await page.reload()
  await expect(emil).toHaveAttribute('data-pose', 'point-still', STAGE_SHOWN)
  expect(await glowing()).toBe(0)
  expect(errors).toEqual([])
})

// 選んだ問題を URL に持つ (docs/DESIGN.md の「問題と段」): 段階の中を移った URL の再読み込みと別のタブ, 2 つのタブの
// 別の問題, 戻ると進む, 一覧に無い問題の URL, 古い URL からの移り
test('選んだ問題を URL に持ち, 別のタブと再読み込みと戻ると進むで同じ問題になる', async ({
  page,
  context,
}, testInfo) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  // 2 つの問題を作る (欄で選ばれるのを待ってから外す)
  await openProblemStage(page)
  const select = page.getByLabel('問題', { exact: true })
  const names = ['URL の需要 A', 'URL の需要 B'].map(
    (name) => `${name} ${testInfo.repeatEachIndex}-${testInfo.retry}`,
  )
  const ids: string[] = []
  for (const name of names) {
    await page.getByLabel(/^問題の名前/).fill(name)
    await page.getByRole('button', { name: '作る', exact: true }).click()
    await expect(page.getByRole('heading', { name })).toBeVisible()
    const id = new URL(page.url()).pathname.split('/').pop()!
    await expect(select).toHaveValue(id)
    expect(new URL(page.url()).searchParams.get('project')).toBe(id)
    ids.push(id)
    await select.selectOption('')
    await expect(page).toHaveURL(/\/problem(\?.*)?$/)
    expect(new URL(page.url()).searchParams.get('project')).toBeNull()
  }
  const [a, b] = ids

  // 問題 A で学習・評価の段階の中 (/train/jobs) へ移った URL を別のタブで開くと, 同じ問題と画面
  await select.selectOption(a)
  await page
    .getByRole('navigation', { name: '段階' })
    .getByRole('link', { name: '学習・評価' })
    .click()
  await expect(page).toHaveURL(/\/train(\?.*)?$/)
  await page.getByRole('link', { name: 'ジョブ', exact: true }).first().click()
  await expect(page).toHaveURL(/\/train\/jobs\?project=/)
  const jobsUrl = page.url()
  expect(new URL(jobsUrl).searchParams.get('project')).toBe(a)

  const other = await context.newPage()
  other.on('pageerror', (error) => errors.push(error.message))
  await other.goto(jobsUrl)
  const otherSelect = other.getByLabel('問題', { exact: true })
  await expect(otherSelect).toHaveValue(a)
  await expect(other).toHaveURL(jobsUrl)
  await expect(
    other.getByRole('navigation', { name: '段階' }).getByRole('link', { name: '学習・評価' }),
  ).toHaveAttribute('aria-current', 'step')
  // 学習・評価の段階の画面が出るまで待つ. 出る前に問題を替えると, 段階の部品は替えた後の問題を開いた
  // ときの問題として受け取り, 一覧へ移らない (開いた URL に留まる)
  await expect(other.getByRole('link', { name: 'ジョブ', exact: true }).first()).toBeVisible(
    STAGE_SHOWN,
  )

  // 別のタブだけ問題 B に替える. 学習・評価の段階は問題が替わると一覧へ置き換えて移る.
  // 移ったのを見てから再読み込みする (移る前に再読み込みすると, 前の画面の URL を開き直すため)
  await otherSelect.selectOption(b)
  await expect(otherSelect).toHaveValue(b)
  expect(new URL(other.url()).searchParams.get('project')).toBe(b)
  await expect(other).toHaveURL(/\/train\?project=/)
  await page.reload()
  await other.reload()
  await expect(select).toHaveValue(a)
  await expect(otherSelect).toHaveValue(b)
  await expect(page).toHaveURL(jobsUrl)

  // 戻ると, 問題が履歴の URL の通りに戻る (一覧へは置き換えて移ったので, 1 つ戻れば問題 A の画面)
  await expect(other).toHaveURL(/\/train\?project=/)
  await other.goBack()
  await expect(otherSelect).toHaveValue(a)
  expect(new URL(other.url()).searchParams.get('project')).toBe(a)

  // 段階を移っても問題を保ち, 戻ると進むでも同じ問題の同じ段階になる
  await other.getByRole('navigation', { name: '段階' }).getByRole('link', { name: '推論' }).click()
  await expect(other).toHaveURL(new RegExp(`/infer\\?project=${a}$`))
  await other.goBack()
  await expect(other).toHaveURL(new RegExp(`/train/jobs\\?project=${a}$`))
  await expect(otherSelect).toHaveValue(a)
  await other.goForward()
  await expect(other).toHaveURL(new RegExp(`/infer\\?project=${a}$`))
  await expect(otherSelect).toHaveValue(a)
  await other.close()

  // URL に問題が無い古い URL は, 前に選んだ問題 (localStorage) で開く. 直に開いた URL の問題が優先
  await page.goto('/data')
  await expect(page).toHaveURL(new RegExp(`/data\\?project=${a}$`))
  await page.goto(`/data?project=${b}`)
  await expect(select).toHaveValue(b)

  // 一覧に無い問題の URL は欄に「一覧に無い」と出し, 段階の画面は出る
  await page.goto('/data?project=ffffffffffff')
  await expect(select).toHaveValue('ffffffffffff')
  await expect(select.getByRole('option', { name: /一覧に無い/ })).toHaveCount(1)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('データの分析')

  expect(errors).toEqual([])
})

// 不要の段階 (skip) は次にする段階に選ばれない (docs/DESIGN.md の「進捗と次にすること」). 機械学習を使わないと決めた問題は, 後ろの 4 つの
// 段階が全て不要になる. このときバーは「全ての段階が済みました。」と出さず, 問題の設定の段階の短い文
// (使わない判断をデータで確かめていないこと) を出し, 戻るボタンも出さない.
// 短い文は ML-Pathfinder が決めるので, 進捗の API から読んで比べる. 問題は ML-Quest のテスト用の
// 問題で作る (手元のデータは要らない)
test('機械学習を使わない問題では, 後ろの段階を選ばず, バーは問題の設定の段階の短い文を出す', async ({
  page,
}) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('dialog', (dialog) => {
    errors.push(`想定しない確かめ: ${dialog.message()}`)
    void dialog.dismiss()
  })

  await openProblemStage(page)
  const id = await openSample(page, '問い合わせの振り分け (機械学習なし)', null)
  const progress = await page.request.get(`/api/problem/progress?problem=${id}`)
  expect(progress.ok(), '問題の設定の段階の進捗を読めませんでした').toBe(true)
  const { state, summary } = (await progress.json()) as { state: string; summary: string }
  expect(state, '問題の設定の段階が済みではありません').toBe('done')

  // 後ろの 4 つの段階は薄く出て (skip), 次にする段階は無い
  await expectMarks(page, ['done', 'skip', 'skip', 'skip', 'skip'], null)
  // バーは短い文を題にし, 理由の行とボタンを出さない
  const bar = page.getByRole('region', { name: '次にすること' })
  await expect(bar.getByTestId('next-step-title')).toHaveText(summary, STAGE_SHOWN)
  await expect(bar).not.toContainText('全ての段階が済みました')
  await expect(bar.getByTestId('next-step-detail')).toHaveCount(0)
  await expect(bar.getByRole('link')).toHaveCount(0)

  // 不要の段階も押せば開ける (中を見たいときのため). 選んだ問題とバーの文はそのまま
  const stages = page.getByRole('navigation', { name: '段階' })
  await stages.getByRole('link', { name: /^データの分析 / }).click()
  await expect(page).toHaveURL(new RegExp(`/data\\?project=${id}$`))
  await expectMarks(page, ['done', 'skip', 'skip', 'skip', 'skip'], null)
  await expect(bar.getByTestId('next-step-title')).toHaveText(summary)

  expect(errors).toEqual([])
})

// 機械学習を使う問題でも, 不要の段階 (skip) は次にする段階に選ばれず, 「書き出して次の段階へ」が飛ばして次に
// 要る段階を開く (docs/DESIGN.md の「進捗と次にすること」). 方策の問題 (効果の見積もりの役割で, 方策として動かすと答えた問題) は,
// 環境の中で試して学ぶのでデータの分析の段階が要らない (ML-Quest の stage_needs). テスト用の問題
// 「クーポンを配る相手 (効果の見積もり)」の答えを API で方策に替えて作る. データは入れない. データの分析が
// 要らない問題では, 手元のデータの問いが空でも, 問題の設定の段階の次にすることとバーはデータを選ぶことを
// 指さず, 書き出しを指す
test('方策の問題では, 「書き出して次の段階へ」がデータの分析を飛ばしてモデルの作成・選定を開く', async ({
  page,
}) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('dialog', (dialog) => {
    errors.push(`想定しない確かめ: ${dialog.message()}`)
    void dialog.dismiss()
  })

  await openProblemStage(page)
  const part = 'ml.parts.0'
  const id = await openSample(page, 'クーポンを配る相手 (効果の見積もり)', null, [
    [`${part}.autonomous`, true],
    [`${part}.collect`, 'simulator'],
    [`${part}.simulator`, 'mujoco'],
    [`${part}.policy.action_limits`, '行動の下限: -0.5, -0.5\n行動の上限: 0.5, 0.5'],
    [`${part}.policy.stop`, '観測の下限: , 0\n観測の上限: , 0.3'],
    [`${part}.policy.fallback`, 'handover'],
    [`${part}.policy.approver`, '設備の責任者'],
    // 方策の雛形は最良を選ぶ指標が報酬か loss のときだけ組めるので, 指標とつながりも方策に合わせる
    [`${part}.evaluation.metric`, 'reward'],
  ])

  // データの分析の段階は薄く出て (skip), 後ろの 3 つの段階は問題の設定を待ち, 次にする段階は問題の設定の段階
  await expectMarks(page, ['none', 'skip', 'waiting', 'waiting', 'waiting'], '問題の設定')
  // データを入れていなくても, 問題の設定の段階の次にすることは書き出しで, バーも, 書き出すダイアログを
  // 開いた問題の画面を指す
  const progress = await page.request.get(`/api/problem/progress?problem=${id}`)
  expect(progress.ok(), '問題の設定の段階の進捗を読めませんでした').toBe(true)
  const { next } = (await progress.json()) as { next: { label: string } | null }
  expect(next?.label, '次にすることが書き出しではありません').toBe('書き出す')
  const bar = page.getByRole('region', { name: '次にすること' })
  await expect(bar.getByRole('link', { name: '書き出す', exact: true })).toHaveAttribute(
    'href',
    `/problem/problems/${id}?export=0&project=${id}`,
    STAGE_SHOWN,
  )

  // 「書き出して次の段階へ」の 1 回で既定の場所に書き出し, データの分析を飛ばしてモデルの作成・選定の段階へ
  // 移る (押す前に出る文も, 移る先をモデルの作成・選定の段階と書く)
  await exportAndGo(page, await problemName(page, id), 'モデルの作成・選定')
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${id}$`), STAGE_SHOWN)
  await expect(page.getByLabel('問題', { exact: true })).toHaveValue(id)
  // 書き出すと問題の設定の目印が「済み」になり, 次にする段階はデータの分析を飛ばしてモデルの作成・選定の段階
  await expectMarks(page, ['done', 'skip', 'none', 'none', 'waiting'], 'モデルの作成・選定')

  expect(errors).toEqual([])
})

// 作り方の選択肢から外した「既製のモデルをそのまま」で答えた古い問題を開いても止まらず, 問題の設定の段階が
// 作り方を選び直すよう案内する. 推論の段階は学習しない推論パッケージを作らないので, 前提が不足で問題の設定へ
// 戻る (docs/DESIGN.md の「進捗と次にすること」). 今の問題の設定の段階では外した作り方を答えられないので, テスト用の問題の
// problem.yaml を書き換えて古い問題を作る. 案内の文は ML-Pathfinder が決めるので, 進捗の API から読んで比べる
test('外した作り方の古い問題では, どの段階からも問題の設定で作り方を選び直すよう案内する', async ({
  page,
}) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  await openProblemStage(page)
  const id = await openSample(page, '解約の引き止め', 'churn.csv')
  const refused = await page.request.put(`/api/problem/problems/${id}/answers`, {
    data: { id: 'ml.parts.0.method', value: 'pretrained' },
  })
  expect(refused.ok(), '外した作り方を答えられました').toBe(false)
  const file = `${PROBLEM_STORE}/${id}/problem.yaml`
  const before = readFileSync(file, 'utf-8')
  const after = before.replace(/^(\s+method: )scratch$/m, '$1pretrained')
  expect(after, 'problem.yaml に作り方の答えがありません').not.toBe(before)
  writeFileSync(file, after)
  const progress = await page.request.get(`/api/problem/progress?problem=${id}`)
  expect(progress.ok(), '問題の設定の段階の進捗を読めませんでした').toBe(true)
  const { next } = (await progress.json()) as { next: { label: string } | null }
  expect(next, '問題の設定の段階が次にすることを返しません').not.toBeNull()
  const label = next!.label

  // 推論の段階を開くと, 後ろの 4 つの段階は問題の設定を待ち, 次にする段階は問題の設定の段階
  await page.goto(`/infer?project=${id}`)
  await expectMarks(page, ['none', 'waiting', 'waiting', 'waiting', 'waiting'], '問題の設定')
  const bar = page.getByRole('region', { name: '次にすること' })
  await expect(bar.getByTestId('next-step-title')).toHaveText(
    `問題の設定の段階で、${label}`,
    STAGE_SHOWN,
  )

  // ボタンを押すと, 問題の設定の段階の作り方を答える節が開く
  await bar.getByRole('link', { name: label, exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/problem/problems/${id}\\?(.*&)?section=5(&|$)`))
  await expect(bar.getByTestId('next-step-title')).toHaveText(`この画面で、${label}`)

  expect(errors).toEqual([])
})

// 段階の中の見えない要素 (sr-only の欄の名前) がスクロールの枠を抜けて, ページ全体のスクロールと
// 下の空白を作らない
test('データの分析の調整する欄を開いてもページ全体がスクロールしない', async ({ page }) => {
  await openProblemStage(page)
  await page.getByLabel(/^問題の名前/).fill('余白の確かめ')
  await page.getByRole('button', { name: '作る', exact: true }).click()
  await expect(page).toHaveURL(/\/problem\/problems\/[^/]+(\?.*)?$/)
  // ML-Studio の問題の欄が作った問題になるのを待つ (選択が確定する前に段階を開くと, 「全てのデータを出す」が描かれない)
  const opened = new URL(page.url()).pathname.split('/').pop()!
  await expect(page.getByLabel('問題', { exact: true })).toHaveValue(opened)
  await page
    .getByRole('navigation', { name: '段階' })
    .getByRole('link', { name: 'データの分析' })
    .click()
  await addSamples(page)
  await expect(samplesStatus(page)).toHaveText(/^(見本を \d+ 件登録しました|見本は登録済みです)/, {
    timeout: 30_000,
  })
  await page.getByLabel(/^全てのデータを出す/).check()
  await page.getByRole('link', { name: '顧客の解約 (表)', exact: true }).click()
  // 前処理の手順 (足す手順の欄) は「調整する」の欄にたたんであるので, 開く. 移る前のデータの一覧には
  // たたむ欄が無いので, 前の画面の欄を見ることは無い
  await openFold(page, /^調整する/)
  const main = page.locator('main#main')
  // 中身が画面より長い (スクロールする) ことを先に確かめる
  await expect(page.getByText('足す手順').first()).toBeAttached()
  await expect
    .poll(() => main.evaluate((el) => el.scrollHeight - el.clientHeight))
    .toBeGreaterThan(100)
  // 原因の見えない要素 (足す手順の欄の名前) は段階の枠の下にはみ出す位置にある (原因が今もあることを先に確かめる)
  await expect
    .poll(() =>
      page.evaluate<boolean>(
        `(() => {
          const label = [...document.querySelectorAll('label.sr-only')].find((el) => el.textContent?.includes('足す手順'))
          const stage = document.querySelector('#stage')
          return !!label && !!stage && label.getBoundingClientRect().bottom > stage.getBoundingClientRect().bottom
        })()`,
      ),
    )
    .toBe(true)
  // ページ全体は画面の高さに収まり, 段階の枠の下に空白を作らない
  await expect
    .poll(() =>
      page.evaluate<number>(
        `document.documentElement.scrollHeight - document.documentElement.clientHeight`,
      ),
    )
    .toBeLessThanOrEqual(0)
})

// チュートリアルの欄は, 段階を移っても再読み込みしても同じ章で開いたまま残る
test('チュートリアルの欄を開くと, 段階を移っても同じ章で残る', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await openProblemStage(page)

  const button = page.getByRole('button', { name: 'チュートリアル', exact: true })
  await button.click()
  await expect(button).toHaveAttribute('aria-expanded', 'true')
  const panel = page.getByRole('complementary', { name: /^(\d+\.|付録) / })
  await expect(panel.getByRole('heading', { name: '0. はじめに' })).toBeFocused()
  for (let i = 0; i < 3; i += 1) await panel.getByRole('button', { name: '次の章' }).click()
  const chapter = panel.getByRole('heading', { name: '3. 問題の設定で結論を左右する答え' })
  await expect(chapter).toBeVisible()
  await expect(panel.getByText('3 / 7')).toBeVisible()

  // 段階を移っても, 再読み込みしても, 同じ章で開いたまま
  const stages = page.getByRole('navigation', { name: '段階' })
  for (const name of ['データの分析', '推論']) {
    await stages.getByRole('link', { name: new RegExp(`^${name}`) }).click()
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(name, { timeout: 20_000 })
    await expect(chapter).toBeVisible()
  }
  await page.reload()
  await expect(chapter).toBeVisible()

  // 問題の設定の章で, 別の段階にいれば, 問題を選んでいない間は「問題の設定を開く」で問題の設定の段階へ戻る
  await panel.getByRole('button', { name: '問題の設定を開く' }).click()
  await expect(page).toHaveURL(/\/problem(\/.*)?(\?.*)?$/)
  await expect(panel.getByRole('button', { name: '問題の設定を開く' })).toHaveCount(0)

  // 閉じるとバーのボタンに戻り, 開き直すと同じ章から読める
  await panel.getByRole('button', { name: '閉じる' }).click()
  await expect(panel).toHaveCount(0)
  await expect(button).toBeFocused()
  await button.click()
  await expect(chapter).toBeVisible()
  await panel.getByRole('button', { name: '閉じる' }).click()

  expect(errors).toEqual([])
})

// 1100px の幅でも, 欄は段階の画面の横に並び, 段階の画面に 600px 以上が残る (960px より狭いときだけ重ねる)
test('1100px の幅でチュートリアルの欄を開くと, 段階の画面の横に並ぶ', async ({ page }) => {
  await page.setViewportSize({ width: 1100, height: 800 })
  await openProblemStage(page)
  await page.getByRole('button', { name: 'チュートリアル', exact: true }).click()
  const panel = page.getByRole('complementary', { name: /^(\d+\.|付録) / })
  await expect(panel).toBeVisible()
  // 横に並べるときは畳めない
  await expect(panel.getByRole('button', { name: '畳む' })).toHaveCount(0)
  const box = await panel.boundingBox()
  const stage = await page.locator('#stage').boundingBox()
  expect(box && stage).toBeTruthy()
  // 欄と段階の画面は重ならず, 段階の画面の幅は 600px 以上
  expect(stage!.x + stage!.width).toBeLessThanOrEqual(box!.x + 1)
  expect(stage!.width).toBeGreaterThanOrEqual(600)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('問題の設定')
  // 段階の画面は操作できる (inert でない)
  await expect(page.locator('#stage').locator('xpath=ancestor-or-self::*[@inert]')).toHaveCount(0)
})

// 問題のページ (docs/DESIGN.md の「画面」). 段に分けた問題を, 段ごとのカードと次にすることで 1 ページに出し,
// リンクは段の欄を替えてから段階を開く
test('問題のページに段ごとのカードと次にすることを出し, 段を替えて段階を開く', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  await openProblemStage(page)
  const id = await openSample(page, '解約の引き止め', 'churn.csv')
  // 2 つ目の段を足す (1 つ目の段は「1 段目」になる)
  const added = await page.request.post(`/api/problem/problems/${id}/parts`, {
    data: { name: '引き止め方' },
  })
  expect(added.ok(), '段を足せませんでした').toBe(true)
  const name = await problemName(page, id)
  await page.goto(`/problem?project=${id}`)

  // 上部のバーの「問題のページ」で開く
  await page.getByRole('link', { name: '問題のページ', exact: true }).click()
  // URL に段が無いので次にすることの段 (1 段目の問題の設定) で開き, 問題のページへも段を引き継ぐ
  await expect(page).toHaveURL(new RegExp(`/overview\\?project=${id}&${partParam('1 段目')}$`))
  await expect(page.getByRole('heading', { level: 1, name })).toBeVisible(STAGE_SHOWN)

  // 段ごとのカード. 頭に今の様子の 1 文と, 4 つの段階の行を出す
  const first = page.getByRole('region', { name: '1 段目' })
  const second = page.getByRole('region', { name: '2 段目「引き止め方」' })
  // 見出しの下の文も, 段のカードの題と同じ形で段を並べる
  await expect(
    page.getByText('1 段目と 2 段目「引き止め方」の 2 つの段に分けた問題です。'),
  ).toBeVisible()
  // 始めたばかりの段は, 頭の文と最初にすること (問題の設定を開く) だけを出し, 4 つの段階の行は畳む
  await expect(first.getByTestId('overview-part-headline')).toContainText('まだ始めていません。')
  await expect(first.getByRole('link', { name: '1 段目の問題の設定を開く' })).toBeVisible()
  await expect(second.getByTestId('overview-row-data')).toBeHidden()
  await second.getByText('4 つの段階を見る').click()
  await expect(second.getByTestId('overview-row-data')).toContainText('データの分析')
  // 推論は前の段が済んでいないので, 赤の「前提が不足」でなく「未着手」
  await expect(page.getByTestId('overview-infer')).toContainText('未着手')

  // 次にすることは問題の設定の段階 (まだ書き出していない). 押すとその段階を開く
  const next = page.getByRole('region', { name: '次にすること' })
  await expect(next).toContainText('問題の設定')
  await next.getByRole('link').click()
  await expect(page).toHaveURL(new RegExp(`^[^?]*/problem[/?]`))
  // 行き先は書き出すダイアログを開く問題の画面 (検索の引数 export). 開くのを待って閉じる (問題の読み込みが
  // 速いと, 閉じずに次のリンクを押したときにダイアログが覆うため)
  const exporting = page.getByRole('dialog', { name: '学習のプロジェクトを書き出す' })
  await expect(exporting).toBeVisible(STAGE_SHOWN)
  await page.keyboard.press('Escape')
  await expect(exporting).toBeHidden()
  // 問題の設定の段階の画面にも「段」の欄があるので, 上部のバーの段の欄を役割で選ぶ
  const part = page.getByRole('combobox', { name: '段', exact: true })
  await expect(part).toHaveValue('1 段目')

  // 2 段目の行のリンクは, 2 段目を URL に入れてデータの分析の段階を開く
  await page.getByRole('link', { name: '問題のページ', exact: true }).click()
  await second.getByText('4 つの段階を見る').click()
  const secondData = second.getByRole('link', { name: '2 段目「引き止め方」のデータの分析を開く' })
  // 新しいタブで開いても, 段の欄を替えずに 2 段目で開く (段をタブの外に持たないため)
  const href = await secondData.getAttribute('href')
  expect(href).toBe(`/data?project=${id}&${partParam('引き止め方')}`)
  const tab = await page.context().newPage()
  tab.on('pageerror', (error) => errors.push(error.message))
  await tab.goto(href!)
  await expect(tab.getByRole('combobox', { name: '段', exact: true })).toHaveValue(
    '引き止め方',
    STAGE_SHOWN,
  )
  await expect(tab.getByRole('heading', { level: 1 })).toHaveText('データの分析', STAGE_SHOWN)
  await tab.close()
  await secondData.click()
  await expect(page).toHaveURL(new RegExp(`/data\\?project=${id}&${partParam('引き止め方')}$`))
  await expect(part).toHaveValue('引き止め方')
  // 戻ると, 1 段目の問題のページに戻る
  await page.goBack()
  await expect(page).toHaveURL(new RegExp(`/overview\\?project=${id}&${partParam('1 段目')}$`))
  await expect(part).toHaveValue('1 段目')

  expect(errors).toEqual([])
})

// 問題のページの最新の結果. 推論の結果が失敗のときは, 次にすることのすぐ下に
// 赤の枠の欄を出し, 幅 1280 と 390 のどちらでも 1 画面目で読める. 上部のバーの推論の丸にも赤の点を重ねる. 推論まで通すと時間がかかるので, 傘の課題の
// 問題を作り, 問題のページの応答だけを, 5 つの段階が済んで推論の結果が失敗した値に替える
test('推論の結果が失敗のとき, 問題のページの 1 画面目に最新の結果を赤の枠で出す', async ({
  page,
}) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  await openStudio(page)
  const created = await page.request.post('/api/problem/problems', {
    data: { name: '3 日後に折り畳み傘を持っていくか' },
  })
  expect(created.status(), '問題を作れませんでした').toBe(201)
  const { id } = (await created.json()) as { id: string }

  await page.route(new RegExp(`/api/studio/problems/${id}$`), async (route) => {
    const response = await route.fetch()
    const body = (await response.json()) as Record<string, unknown>
    const done = { state: 'done', summary: '済みました。', back: null, next: null }
    await route.fulfill({
      response,
      json: {
        ...body,
        progress: { problem: done, data: done, model: done, train: done, infer: done },
        experiments: [
          {
            part: null,
            items: [
              {
                job: 'aaaaaaaaaaaa',
                state: 'completed',
                started_at: '2026-12-13T08:00:00',
                name: '傘は1mm以上',
                model: 'mlp',
                verdict: { level: 'unclear', reason: '比べる相手と差があるとは言えません' },
                path: '/jobs/aaaaaaaaaaaa',
              },
            ],
            more: false,
            path: null,
          },
        ],
        results: {
          items: [
            {
              id: 'bbbbbbbbbbbb',
              created_at: '2026-12-13T09:00:00',
              part: null,
              chain: null,
              brief: {
                decided: '12 件のうち 12 件を選ぶ。',
                verdict: 'unreliable',
                reason: '',
                next: '',
              },
              experiment_verdict: {
                level: 'unclear',
                reason: '比べる相手と差があるとは言えません',
              },
              path: '/results/bbbbbbbbbbbb',
            },
          ],
          more: false,
        },
      },
    })
  })

  for (const viewport of [
    { width: 1280, height: 800 },
    { width: 390, height: 844 },
  ]) {
    await page.setViewportSize(viewport)
    await page.goto(`/overview?project=${id}`)
    const latest = page.getByRole('region', { name: '最新の結果' })
    await expect(latest).toBeVisible(STAGE_SHOWN)
    await expect(latest).toHaveAttribute('data-failed', 'true')
    await expect(latest).toContainText('この結論は当てにできません。')
    await expect(latest.getByText('この結果: 失敗')).toBeVisible()
    // 赤の枠 (太い枠線の色が, 赤の変数 --critical の色)
    const critical = await page.evaluate<string>(
      `(() => { const probe = document.createElement('span'); probe.style.color = 'var(--critical)'; document.body.append(probe); const color = getComputedStyle(probe).color; probe.remove(); return color })()`,
    )
    await expect(latest).toHaveCSS('border-top-color', critical)
    await expect(latest).toHaveCSS('border-top-width', '2px')
    // 欄の頭と, 失敗の文と印が 1 画面目に収まる
    const box = await latest.boundingBox()
    const label = await latest.getByText('この結果: 失敗').boundingBox()
    expect(box && label).toBeTruthy()
    expect(box!.y).toBeGreaterThanOrEqual(0)
    expect(label!.y + label!.height).toBeLessThanOrEqual(viewport.height)
    // 失敗した結果の「決めたこと」は灰の文字にする
    await expect(latest.getByText('12 件のうち 12 件を選ぶ。')).toHaveAttribute(
      'data-failed-decided',
    )
    // 5 つの段階が全て済んだので, 進み具合は 1 行に畳む
    await expect(page.getByText('推論まで済みました (5 つの段階が全て済み)')).toBeVisible()
    await expect(page.getByTestId('overview-row-problem')).toBeHidden()
    // 上部のバーの推論の丸に赤の点を重ね, 読み上げでも失敗と分かる (問題のページと同じ判定)
    const infer = page
      .getByRole('navigation', { name: '段階' })
      .getByRole('link', { name: /^推論 \(.*最新の結果: 失敗\)$/ })
    await expect(infer).toHaveAttribute('data-result', 'failed')
    await expect(infer.getByTestId('stage-result-infer')).toBeVisible()
    await expect(infer.getByTestId('stage-result-infer')).toHaveText('×')
  }

  expect(errors).toEqual([])
})

// スマホの幅 (390) では, 上部のバーと「次にすること」のバーを低く保ち, 問題と段の名前を読める幅を残す.
// 段の無い問題は合わせて 200px 以内. 段のある問題は 2 つの欄を 2 行目に置くので
// 1 行高くなり, 220px 以内にする. 段階と問題のページのリンクは, 短い名前や絵だけでも役割の名前で届く
test('スマホの幅では上の 2 本のバーを低く保ち, 問題と段の名前を読める', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  await openProblemStage(page)
  const id = await openSample(page, '解約の引き止め', 'churn.csv')
  await page.setViewportSize({ width: 390, height: 844 })
  const next = page.getByRole('region', { name: '次にすること' })
  const bottom = async () => {
    const box = await next.boundingBox()
    expect(box).toBeTruthy()
    return box!.y + box!.height
  }
  const project = page.getByRole('combobox', { name: '問題', exact: true })

  await page.goto(`/data?project=${id}`)
  await expect(next).toBeVisible(STAGE_SHOWN)
  expect(await bottom()).toBeLessThanOrEqual(200)
  expect((await project.boundingBox())!.width).toBeGreaterThanOrEqual(90)
  const nav = page.getByRole('navigation', { name: '段階' })
  await expect(nav.getByRole('link', { name: /^データの分析/ })).toHaveAttribute(
    'aria-current',
    'step',
  )
  await expect(nav.getByRole('link', { name: /^モデルの作成・選定/ })).toBeVisible()
  await expect(page.getByRole('link', { name: '問題のページ', exact: true })).toBeVisible()

  // 段を足すと, 問題の欄と段の欄を 2 行目に並べ, どちらも名前を読める幅にする. 段の欄は選んでいる段の名前
  // (「1 段目」) の幅にし, 残りを問題の欄に回す
  const added = await page.request.post(`/api/problem/problems/${id}/parts`, {
    data: { name: '引き止め方' },
  })
  expect(added.ok(), '段を足せませんでした').toBe(true)
  await page.goto(`/data?project=${id}`)
  const part = page.getByRole('combobox', { name: '段', exact: true })
  await expect(part).toBeVisible(STAGE_SHOWN)
  await expect(next).toBeVisible()
  expect(await bottom()).toBeLessThanOrEqual(220)
  expect((await project.boundingBox())!.width).toBeGreaterThanOrEqual(140)
  expect((await part.boundingBox())!.width).toBeGreaterThanOrEqual(60)
  await expect(nav.getByRole('link', { name: /^推論/ })).toBeVisible()
  await expect(page.getByRole('link', { name: '問題のページ', exact: true })).toBeVisible()
  expect(errors).toEqual([])
})

// 上部のバーのアプリの名前は家の絵とロゴ (docs/DESIGN.md の「画面」). 幅 1280 ではロゴを出して 1 行に
// 収め, 幅 390 では家の絵だけにする. 段の無い問題と段に分けた問題, ライトモードとダークモードで, バーが
// 崩れず問題の欄に名前の頭が読める幅が残ることを確かめ, バーの写真を残す. タブのアイコンも docs/brand の絵
test('上部のバーのアプリの名前はロゴで, 幅 1280 と 390 でバーが崩れない', async ({
  page,
}, testInfo) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  await openProblemStage(page)
  const id = await openSample(page, '解約の引き止め', 'churn.csv')
  const home = page.getByRole('link', { name: 'ML-Studio', exact: true })
  const logo = home.locator('img')
  const project = page.getByRole('combobox', { name: '問題', exact: true })
  const header = page.locator('header').filter({ has: home })
  const next = page.getByRole('region', { name: '次にすること' })

  // タブのアイコンは docs/brand のアイコン (正方形の青い地) を写したもの
  await expect(page.locator('link[rel="icon"]')).toHaveAttribute('href', '/favicon.svg')
  const favicon = await page.request.get('/favicon.svg')
  expect(await favicon.text()).toContain('mls-icon-clip')

  const check = async (parted: boolean) => {
    for (const theme of ['light', 'dark'] as const) {
      const toggle = page.getByRole('button', {
        name: theme === 'dark' ? 'ダークモードにする' : 'ライトモードにする',
      })
      if (await toggle.isVisible()) await toggle.click()
      for (const width of [1280, 390]) {
        await page.setViewportSize({ width, height: 844 })
        await page.goto(`/data?project=${id}`)
        await expect(next).toBeVisible(STAGE_SHOWN)
        await expect(home).toHaveAttribute('title', 'ホーム (問題の一覧)')
        // 写真は確かめる前に撮る (崩れたときも見られるように)
        const name = `bar-${width}-${theme}${parted ? '-parted' : ''}.png`
        await page.screenshot({
          path: testInfo.outputPath(name),
          clip: { x: 0, y: 0, width, height: 260 },
        })
        if (width === 1280) {
          // ロゴは読み込めて, 縦横の比を保った高さ 40px で出る. バーは 1 行のまま (高さ 57px 以内)
          await expect(logo).toBeVisible()
          expect(
            await logo.evaluate((img) => 'naturalWidth' in img && img.naturalWidth),
          ).toBeTruthy()
          const box = (await logo.boundingBox())!
          expect(box.height).toBe(40)
          expect(Math.round(box.width)).toBe(107)
          expect((await header.boundingBox())!.height).toBeLessThanOrEqual(57)
          expect((await project.boundingBox())!.width).toBeGreaterThanOrEqual(128)
        } else {
          // 幅 390 では家の絵だけにし, 上の 2 本のバーの高さの決まりを守る
          await expect(logo).toBeHidden()
          const box = (await next.boundingBox())!
          expect(box.y + box.height).toBeLessThanOrEqual(parted ? 220 : 200)
          expect((await project.boundingBox())!.width).toBeGreaterThanOrEqual(parted ? 140 : 90)
        }
      }
    }
  }

  await check(false)
  // 段を足すと, 段の欄の分だけ問題の欄が詰まる
  const added = await page.request.post(`/api/problem/problems/${id}/parts`, {
    data: { name: '引き止め方' },
  })
  expect(added.ok(), '段を足せませんでした').toBe(true)
  await check(true)
  expect(errors).toEqual([])
})

// 段に分けた問題では, 問題の欄に名前の頭が読める幅を残す. 幅 1280 では段の欄を
// 選んでいる段の名前の幅にして上限を付け, 問題の欄に全角 10 文字ほどの幅を残す. 幅 390 では問題の欄と段の欄を
// 2 行目に並べ, 1 行目にはアプリの名前と右のボタンだけを置く. 長い名前の問題で, どちらの段を選んでも確かめる
test('段に分けた問題では幅 1280 と 390 で問題の欄に名前の頭が読める', async ({
  page,
}, testInfo) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  await openProblemStage(page)
  const id = await openSample(page, '解約の引き止め', 'churn.csv')
  const long = '解約しそうな顧客を早めに見つけて引き止める施策を選ぶ'
  const renamed = await page.request.put(`/api/problem/problems/${id}/name`, {
    data: { name: long },
  })
  expect(renamed.ok(), '問題の名前を替えられませんでした').toBe(true)
  const added = await page.request.post(`/api/problem/problems/${id}/parts`, {
    data: { name: '引き止め方' },
  })
  expect(added.ok(), '段を足せませんでした').toBe(true)

  const home = page.getByRole('link', { name: 'ML-Studio', exact: true })
  const header = page.locator('header').filter({ has: home })
  const project = page.getByRole('combobox', { name: '問題', exact: true })
  const part = page.getByRole('combobox', { name: '段', exact: true })
  const next = page.getByRole('region', { name: '次にすること' })
  const boxOf = async (locator: typeof project) => {
    const box = await locator.boundingBox()
    expect(box).toBeTruthy()
    return box!
  }

  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 844 })
    for (const name of [null, '引き止め方']) {
      const query = name === null ? '' : `&part=${encodeURIComponent(name)}`
      await page.goto(`/data?project=${id}${query}`)
      await expect(next).toBeVisible(STAGE_SHOWN)
      await expect(part).toBeVisible()
      await expect(project).toHaveAttribute('title', long)
      // 写真は確かめる前に撮る (崩れたときも見られるように)
      await page.screenshot({
        path: testInfo.outputPath(`fields-${width}-part${name === null ? 1 : 2}.png`),
        clip: { x: 0, y: 0, width, height: 260 },
      })
      const projectBox = await boxOf(project)
      const partBox = await boxOf(part)
      if (width === 1280) {
        // バーは 1 行のまま. 問題の欄は全角 10 文字ほどが読める幅, 段の欄は上限の幅まで
        expect((await boxOf(header)).height).toBeLessThanOrEqual(57)
        expect(projectBox.width).toBeGreaterThanOrEqual(176)
        expect(partBox.width).toBeLessThanOrEqual(144)
        expect(partBox.x).toBeGreaterThan(projectBox.x + projectBox.width)
      } else {
        // 2 つの欄は同じ行 (2 行目) に並び, 1 行目 (アプリの名前の行) より下にある
        const homeBox = await boxOf(home)
        expect(projectBox.y).toBeGreaterThanOrEqual(homeBox.y + homeBox.height)
        expect(Math.abs(projectBox.y - partBox.y)).toBeLessThanOrEqual(2)
        expect(projectBox.width).toBeGreaterThanOrEqual(140)
        expect(projectBox.width).toBeGreaterThan(partBox.width)
        const nextBox = await boxOf(next)
        expect(nextBox.y + nextBox.height).toBeLessThanOrEqual(220)
      }
    }
  }
  expect(errors).toEqual([])
})

// 問題の設定の段階の画面で段を足すと, ページを開き直さなくても上部のバーに段の欄が出る. 問題の設定の段階の
// 画面は作り直さない. 段の欄で選んだ段で, データの分析の段階を開ける
test('段を足した直後に上部のバーに段の欄が出て, その段でデータの分析を開ける', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  await openProblemStage(page)
  const id = await openSample(page, '解約の引き止め', 'churn.csv')
  const name = await problemName(page, id)
  // 段が 1 つのうちは段の欄を出さない
  const part = page.getByRole('combobox', { name: '段', exact: true })
  await expect(part).toHaveCount(0)

  // 5 の節の頭の段の欄で段を足す
  await page
    .getByRole('navigation', { name: '問いの節' })
    .getByRole('button', { name: /^5\b/ })
    .click()
  // 段が 1 つのうちは, 段の欄は ② 調整する欄にある
  await openFold(page, /^調整する/)
  await page.getByLabel('足す段の名前').fill('引き止め方')
  await page.getByRole('button', { name: '段を足す' }).click()
  const order = page.getByRole('list', { name: '段の並び' })
  await expect(order).toContainText('引き止め方')
  const saved = page.getByText('「段」を保存しました。')
  await expect(saved).toBeVisible()

  // 再読み込みをせずに, 上部のバーに段の欄が出る
  await expect(part).toHaveValue('1 段目', STAGE_SHOWN)
  // 問題の設定の段階の画面は作り直さないので, 保存の文が残る
  await expect(saved).toBeVisible()

  // 段の欄で 2 段目を選び, 段階の並びからデータの分析を開く. 段を選ぶよう求められずに, 選んだ問題の名前が出る
  await part.selectOption('引き止め方')
  await expect(page).toHaveURL(new RegExp(`[?&]${partParam('引き止め方')}(&|$)`))
  await page
    .getByRole('navigation', { name: '段階' })
    .getByRole('link', { name: /^データの分析/ })
    .click()
  await expect(page).toHaveURL(new RegExp(`/data\\?project=${id}&${partParam('引き止め方')}$`))
  await expect(part).toHaveValue('引き止め方')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('データの分析', STAGE_SHOWN)
  await expect(page.locator('#stage').getByText(name, { exact: true })).toBeVisible(STAGE_SHOWN)
  await expect(page.getByText('段に分けた問題です。')).toHaveCount(0)

  expect(errors).toEqual([])
})

// 次にすることのバーは, 問題のページと同じ規則で段をまたいで次にすることを選ぶ (docs/DESIGN.md の「画面」).
// 2 段目の段階にいても, 1 段目に手付かずの段階が残っていれば 1 段目の段階を出し, ボタンで段も替えてその段階を
// 開く. 問題は API で作り, 1 段目だけ学習のプロジェクトを書き出す (1 段目の次にすることはデータの分析の
// 「この問題から始める」になる). 1 段目が済んで 2 段目へ進む向きは, journey-parts.spec.ts が学習まで通して
// 確かめる
test('次にすることのバーが段をまたいで 1 段目の段階を出し, 押すと段も替わる', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  await openProblemStage(page)
  const id = await openSample(page, '解約の引き止め', 'churn.csv')
  const base = `/api/problem/problems/${id}`
  const added = await page.request.post(`${base}/parts`, { data: { name: '引き止め方' } })
  expect(added.ok(), '段を足せませんでした').toBe(true)
  // 1 段目だけ学習のプロジェクトを書き出す
  const exported = await page.request.post(`${base}/project`, {
    data: { path: `${SAMPLE_DATA}/../ml-projects/across-${id}`, part: 0 },
  })
  expect(exported.ok(), '1 段目を書き出せませんでした').toBe(true)
  const first = await page.request.get(
    `/api/problem/progress?problem=${id}&part=${encodeURIComponent('1 段目')}`,
  )
  expect(first.ok(), '1 段目の進捗を読めませんでした').toBe(true)
  expect(((await first.json()) as { state: string }).state, '1 段目が済みではありません').toBe(
    'done',
  )

  // 2 段目の学習・評価の段階を開く (URL の段は 2 段目)
  const secondTrain = `/train?project=${id}&${partParam('引き止め方')}`
  await page.goto(secondTrain)
  // 問題の設定の段階の画面にも「段」の欄があるので, 上部のバーの段の欄を役割で選ぶ
  const part = page.getByRole('combobox', { name: '段', exact: true })
  await expect(part).toHaveValue('引き止め方', STAGE_SHOWN)

  // バーは 1 段目のデータの分析を出す. 段の欄 (2 段目) と違う段なので, 題の頭で段を替えると書く
  const bar = page.getByRole('region', { name: '次にすること' })
  await expect(bar.getByTestId('next-step-part')).toHaveText('1 段目', STAGE_SHOWN)
  await expect(bar.getByTestId('next-step-title')).toHaveText(
    '1 段目に切り替えて、データの分析の段階で、この問題から始める',
  )
  const detail = await bar.getByTestId('next-step-detail').innerText()

  // 問題のページの次にすることも同じ段と段階を指す
  await page.getByRole('link', { name: '問題のページ', exact: true }).click()
  const overview = page.getByRole('region', { name: '次にすること' })
  await expect(overview.getByTestId('overview-next-part')).toHaveText('1 段目')
  await expect(overview).toContainText(detail)
  await page.goBack()
  await expect(page).toHaveURL(new RegExp(`${escapeRegExp(secondTrain)}$`))

  // ボタンを押すと, 段の欄を触らずに 1 段目に替わり, データの分析の段階が開く
  await bar
    .getByRole('link', { name: '1 段目で、データの分析の段階を開いて、この問題から始める' })
    .click()
  await expect(page).toHaveURL(new RegExp(`/data\\?project=${id}&${partParam('1 段目')}$`))
  await expect(part).toHaveValue('1 段目')
  // 行き先に着いたので, 題を「この画面で、」にし, ボタンの代わりに「この画面です ↓」と出す
  await expect(bar.getByTestId('next-step-title')).toHaveText('この画面で、この問題から始める')
  await expect(bar.getByTestId('next-step-here')).toBeVisible()
  await expect(bar.getByRole('link')).toHaveCount(0)

  // 戻ると, 学習・評価の段階に戻り, 段も 2 段目に戻る (違う段の画面を開かない)
  await page.goBack()
  await expect(page).toHaveURL(new RegExp(`${escapeRegExp(secondTrain)}$`))
  await expect(part).toHaveValue('引き止め方')

  expect(errors).toEqual([])
})

// 何もしていない段階を「済み」と出さない. クラスタリングの問題では, 問題の設定の段階の書き出しが元の表を
// 学習のプロジェクトに写す. 写した表があっても, データの分析の段階で書き出すまでは, データの分析の段階を
// 「済み」と出さない
test('問題の設定を書き出した直後は, データの分析の段階を済みと出さない', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  await openProblemStage(page)
  const id = await openSample(page, '解約の引き止め', 'churn.csv')
  // 解約の引き止めの表を, 会員をグループに分けるクラスタリングの問題に答え直す
  const part = 'ml.parts.0'
  const answers: [string, unknown][] = [
    [`${part}.role`, 'group'],
    [`${part}.unit`, 'row'],
    [`${part}.output`, 'cluster'],
    [`${part}.target.source`, 'none'],
    [`${part}.method`, 'scratch'],
    [`${part}.what`, '会員のグループ'],
    [`${part}.baseline`, '今の区分 (プラン)'],
    [`${part}.evaluation.metric`, 'silhouette'],
    [`${part}.group.columns`, ['months', 'inquiries', 'monthly_fee']],
    [`${part}.group.id`, 'member_id'],
    [`${part}.group.k`, 3],
    [`${part}.group.stability`, 'seed'],
    ['action.decision', null],
    ['action.basis', null],
    ['action.current', null],
  ]
  for (const [question, value] of answers) {
    const saved = await page.request.put(`/api/problem/problems/${id}/answers`, {
      data: { id: question, value },
    })
    expect(saved.ok(), `${question} を答えられませんでした`).toBe(true)
  }
  await page.reload()
  const name = await problemName(page, id)
  const projectDir = await exportAndGo(page, name, 'データの分析')
  // 問題の設定の段階が元の表を写している (このテストが見たい場面であること)
  await expect
    .poll(() => existsSync(`${projectDir}/data/churn.csv`), {
      message: '前提が成り立ちません: 問題の設定の段階が元の表を学習のプロジェクトに写していません',
    })
    .toBe(true)

  // 問題の設定の段階は済み, データの分析の段階はまだ何もしていないので済みでない
  await expect(
    page
      .getByRole('navigation', { name: '段階' })
      .getByRole('link', { name: /^問題の設定 \(済み/ }),
  ).toBeVisible(STAGE_SHOWN)
  await expectNotDone(page, 'データの分析')
  expect(errors).toEqual([])
})
