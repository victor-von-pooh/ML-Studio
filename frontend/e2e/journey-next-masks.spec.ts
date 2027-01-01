import { readdirSync, readFileSync } from 'node:fs'

import { expect, test, type Page } from '@playwright/test'

import {
  declineRest,
  exportAndGo,
  modelDecide,
  openLaunchDetails,
  openProblemStage,
  openSample,
  placeTrainingPython,
  pressEnabled,
  PROBLEM_STORE,
  problemName,
  proceedToStage,
  reachBundle,
  SAMPLE_DATA,
  showConclusion,
  STAGE_SHOWN,
} from './problems.ts'

/** 画像の分類の例を, 画像を塗り分ける課題に替える答え */
const MASK_ANSWERS: [string, unknown][] = [
  ['what', '図形の領域'],
  ['unit', 'pair'],
  ['output', 'region'],
  ['target.source', 'process'],
  ['target.process.name', '図形を描く処理'],
  ['target.process.settings', '細かさ 1 画素'],
  ['method', 'scratch'],
  ['target.kind', 'mask'],
  ['evaluation.metric', 'iou'],
].map(([key, value]) => [`ml.parts.0.${key}`, value])

/** 次の問題に渡った画像の中身. 画像と領域が, 同じ名前の組になっていることも確かめる */
function givenTo(id: string): string[] {
  const store = `${PROBLEM_STORE}/${id}/data`
  const [place] = readdirSync(store)
  const [name] = readdirSync(`${store}/${place}`)
  const folder = `${store}/${place}/${name}`
  const images = readdirSync(`${folder}/images`).sort()
  expect(readdirSync(`${folder}/masks`).sort()).toEqual(images)
  return images.map((image) => readFileSync(`${folder}/images/${image}`, 'base64')).sort()
}

/** 学習用に書き出したデータセットの画像の中身 (書き出すと名前は番号に替わるので, 中身で見分ける) */
const learnedFrom = (projectDir: string) =>
  readdirSync(`${projectDir}/outputs/dataset/items`)
    .map((item) => readFileSync(`${projectDir}/outputs/dataset/items/${item}/image.png`, 'base64'))
    .sort()

/**
 * 書き出した問題を, データの分析の段階を開いた所から, 学習したモデルの結論の画面まで進める. again は, 前の
 * 問題からクラスの名前とモデルの定義を引き継いだ問題か
 */
async function solve(page: Page, id: string, name: string, projectDir: string, again: boolean) {
  await page.getByRole('button', { name: 'この問題から始める', exact: true }).click()
  const classes = page.getByLabel('値の名前 (任意)', { exact: true })
  if (again) await expect(classes).toHaveValue(/1: 丸\n2: 四角/, { timeout: 30_000 })
  else await classes.fill('0: 背景\n1: 丸\n2: 四角')
  // 「次にすること」にも同じ名前のボタンがあるので, 書き出しの画面の中で押す
  await pressEnabled(
    page
      .getByRole('main')
      .last()
      .getByRole('button', { name: '学習のプロジェクトへ書き出す', exact: true }),
  )
  await expect(page.getByText('問題の設定に反映しました。')).toBeVisible({ timeout: 30_000 })
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${id}$`), { timeout: 30_000 })

  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(
    project.getByText(
      again
        ? /^前の問題「.+」で選んだモデルの定義を開きました。/
        : /役割に合うテンプレート unet_segmentation を開きました/,
    ),
  ).toBeVisible(STAGE_SHOWN)
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  await expect(
    project.getByRole('region', { name: 'データセットから入力と出力を作る' }).getByRole('status'),
  ).toContainText('データセットから入れました', { timeout: 20_000 })
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  placeTrainingPython(projectDir)
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()

  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/launch(\?.*)?$/, { timeout: 30_000 })
  await openLaunchDetails(page)
  const epochs = page.getByLabel('エポック数')
  // 図形を塗り分け始める回数. 少ないと IoU がどちらも 0 になり, 値を取り違えても気付けない
  await epochs.fill(again ? '20' : '15')
  await epochs.press('Enter')
  await page.getByRole('button', { name: '学習を開始' }).click()
  await expect(page).toHaveURL(/\/train\/jobs\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  const main = page.getByRole('main')
  const settled = main.getByRole('img', { name: /^状態: (完了|失敗|中断)$/ })
  await expect(settled).toBeVisible({ timeout: 180_000 })
  expect(await settled.getAttribute('aria-label'), await main.innerText()).toBe('状態: 完了')
  await main.getByRole('link', { name: '実験を開く', exact: true }).click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/runs\//)
  await proceedToStage(page, '推論')

  await reachBundle(page, name)
  await page.getByLabel(/^推論するデータ/).fill(`${SAMPLE_DATA}/regions/images`)
  await page.getByRole('button', { name: '推論する', exact: true }).click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 60_000 })
  await showConclusion(page)
}

// 画像を塗り分ける課題で, 1 つ目の問いの答えから次の問いへ進み, 新しいモデルを前のモデルと同じ画像, 同じ
// クラスで比べるまでの通し. フォルダの分類の通し (journey-next-folder.spec.ts) と同じ流れなので, 塗り分けで
// 変わる所 (測るクラスを選ぶことと, 画像と領域を組のまま取り分けること) を確かめる. 「どうなっているか」で
// 答えてから次の問いにも答えるので, 外で測った数を根拠に残し, 次の問いで見て, 後で直す所もここで確かめる
test('画像の塗り分けで次の問いへ進み, 前のモデルと同じ画像と同じクラスで比べる', async ({
  page,
}) => {
  // 学習を 2 回含むので長めに待つ
  test.setTimeout(600_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))

  // 1. 1 つ目の問題を, 推論まで進める
  await openProblemStage(page)
  const opened = await openSample(page, '図形の写真の仕分け (自前の学習)', 'regions', MASK_ANSWERS)
  const name = await problemName(page, opened)
  const projectDir = await exportAndGo(page, name, 'データの分析')
  await solve(page, opened, name, projectDir, false)

  // 2. モデルが学習に使っていない画像で, 選んだクラスの IoU を測る. 領域の値 (2) でなく名前で選べる
  await page
    .getByRole('region', { name: '次にすること' })
    .getByRole('link', { name: '結論を確定して、次の問いへ進む' })
    .click()
  await expect(page).toHaveURL(new RegExp(`/themes/next\\?project=${opened}$`))
  const headline = page.getByTestId('measured-headline')
  await expect(headline).toHaveText(/^「丸」の IoU は \d\.\d+（\d\.\d+〜\d\.\d+）です。$/, {
    timeout: 60_000,
  })
  const picked = page.getByRole('combobox', { name: '測るクラス', exact: true })
  await expect(picked.getByRole('option')).toHaveText(['丸', '四角'])
  await picked.selectOption('四角')
  await expect(headline).toHaveText(/^「四角」の IoU は \d\.\d+（\d\.\d+〜\d\.\d+）です。$/, {
    timeout: 60_000,
  })
  await expect(page.getByRole('region', { name: '測った結果' })).toContainText(
    /モデルが学習に使っていない \d+ 件で測りました。/,
  )
  const value = /\d\.\d+/.exec(await headline.innerText())![0]

  // 3. 使ってよい線は決めずに, 今分かったことを残して次の問いへ進む
  await page.getByRole('radio', { name: 'どうなっているか', exact: true }).check()
  await page.getByRole('textbox', { name: '分かったこと' }).fill('四角をもっと塗り分けたい。')
  // ML-Studio の外で測った数も, 表計算ソフトから貼り付けて答えの根拠に残す. 確かめた数ではないことが限界に残る
  await page.getByRole('button', { name: '数の表を足す' }).click()
  const table = page.getByRole('group', { name: '数の表', exact: true })
  await table.getByRole('textbox', { name: '何の数か' }).fill('層ごとの、四角の見分けやすさ')
  await table
    .getByRole('textbox', { name: 'どうやって測ったか' })
    .fill('層の出力から四角かどうかを当てる小さなモデルを作り、正解率を数えた')
  await table
    .getByRole('textbox', { name: '表計算ソフトから貼り付ける' })
    .fill('層\t正解率\n1 層目\t0.61\n2 層目\t0.74\n3 層目\t0.7')
  await table.getByRole('button', { name: '貼り付けた行を足す' }).click()
  await expect(table.getByRole('status')).toContainText('3 行を表に足しました。')
  const outside = '数の表の数は、使う人が手で入れたものです。ML-Studio では確かめていません。'
  await expect(page.getByRole('list', { name: '必ず残る限界' })).toContainText(outside)
  const question = `学習を長くすると良くなるか ${opened}`
  await page.getByRole('textbox', { name: '次の問い' }).fill(question)
  await page.getByRole('button', { name: '確定して次の問いへ進む' }).click()
  await page.waitForURL(
    (url) =>
      url.pathname.startsWith('/problem') &&
      ![null, opened].includes(url.searchParams.get('project')),
  )
  const next = new URL(page.url()).searchParams.get('project')!
  await page.goto(`/overview?project=${next}`)
  const passed = page.getByTestId('overview-note-data')
  await expect(passed).toContainText(
    /評価に使う \d+ 件を除いた \d+ 件を、この問題に渡しました。/,
    STAGE_SHOWN,
  )
  const [held, rest] = [...(await passed.innerText()).matchAll(/(\d+) 件/g)].map((found) =>
    Number(found[1]),
  ) as [number, number]
  const given = givenTo(next)
  expect([given.length, held + rest]).toEqual([rest, 40])

  // 4. 次の問題でもモデルを作る. 学習用に書き出したデータセットには, 評価用の画像が入っていない
  const answered = await page.request.put(`/api/problem/problems/${next}/answers`, {
    data: { id: 'verification.success', value: '前のモデルより広く重なる' },
  })
  expect(answered.ok()).toBe(true)
  await declineRest(page, next)
  await page.goto(`/problem/problems/${next}?project=${next}`)
  const nextDir = await exportAndGo(page, question, 'データの分析')
  await solve(page, next, question, nextDir, true)
  // (違うときに画像の中身を並べないように, 一致したかだけを見る)
  expect(learnedFrom(nextDir).join() === given.join()).toBe(true)

  // 5. 2 つのモデルを, 同じ画像と同じクラスで比べる. 前のモデルの値は, 1 つ目の問いに答えたときと同じ
  await page.goto(`/themes/next?project=${next}`)
  await expect(headline).toContainText('前のモデル', { timeout: 60_000 })
  await expect(headline).toContainText('「四角」の IoU')
  const card = page.getByRole('region', { name: '前のモデルとの比較' })
  await expect(card).toContainText(
    `どのモデルも学習に使っていない、評価用の同じ ${held} 件で測りました。`,
  )
  await expect(card.getByRole('row', { name: /^新しいモデル \d/ })).toHaveCount(1)
  await expect(card.getByRole('row', { name: new RegExp(`^前のモデル ${value}`) })).toHaveCount(1)

  // 6. 前提の問いに残した数を見ながら答える
  const premise = page.getByRole('region', { name: '前提の問いの数' })
  await expect(premise.getByRole('row', { name: '2 層目 0.74' })).toBeVisible()
  await page.getByRole('radio', { name: 'どうなっているか', exact: true }).first().check()
  await page.getByRole('textbox', { name: '分かったこと' }).fill('2 層目を使うと広く重なる。')
  await page.getByRole('button', { name: '確定する', exact: true }).click()
  await expect(page).toHaveURL(/\/themes\/[0-9a-f]+(\?.*)?$/, { timeout: 30_000 })
  const questions = page.getByTestId('theme-question')
  await expect(questions.nth(0).getByRole('row', { name: '2 層目 0.74' })).toBeVisible(STAGE_SHOWN)
  await expect(questions.nth(0)).toContainText(outside)
  await expect(questions.getByText('見直しが必要です')).toHaveCount(0)

  // 7. 答えの文はそのままでも, 数を直すと, その答えを前提にした問いに見直しの印が付く
  await page.goto(`/themes/next?project=${opened}`)
  const wrong = page.getByRole('textbox', { name: '2 行目の値' })
  await expect(wrong).toHaveValue('0.74', { timeout: 60_000 })
  await wrong.fill('0.47')
  await page.getByRole('button', { name: '確定する', exact: true }).click()
  await expect(page).toHaveURL(/\/themes\/[0-9a-f]+(\?.*)?$/, { timeout: 30_000 })
  await expect(questions.nth(1).getByText('見直しが必要です')).toBeVisible(STAGE_SHOWN)
  await expect(questions.nth(0).getByRole('row', { name: '2 層目 0.47' })).toBeVisible()
  expect(errors).toEqual([])
})
