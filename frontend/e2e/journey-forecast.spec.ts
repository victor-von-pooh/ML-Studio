import { mkdirSync, writeFileSync } from 'node:fs'

import { expect, test, type Page } from '@playwright/test'

import {
  exportAndGo,
  expectResultBar,
  openLaunchDetails,
  openProblemStage,
  openResultDetails,
  placeTrainingPython,
  proceedToStage,
  reachBundle,
  showConclusion,
  STAGE_SHOWN,
  verdictCard,
} from './problems.ts'
import { expectMarks } from './stage-marks.ts'

// 時系列の予測 (日ごとの観測から 3 日後の気温を当てる) を 5 つの段階で画面から通す. journey.spec.ts と
// 同じ決まりで, 段階の間で値やファイルを手で写さない. ML-Quest に時系列の見本の問題が無いので, 問題は
// 問題の設定の段階の API で作って答える (問いに答える画面の操作は ML-Pathfinder の e2e で確かめる).
// 推論は学習に使ったデータセットのテスト用の分割を選ぶ道で通る

/** 観測の日数 (学習用, 検証用, テスト用に時刻の順で分けても, どれも数十日は残る長さ) */
const DAYS = 200

/**
 * 日ごとの観測の CSV (日付, 平均気温, 湿度, 気圧) を作る. 気温は季節のように緩やかに上下する
 *
 * @returns 作ったファイルの場所
 */
function writeWeather(): string {
  const rows = ['date,temp,humidity,pressure']
  for (let day = 0; day < DAYS; day++) {
    const date = new Date(Date.UTC(2024, 0, 1 + day)).toISOString().slice(0, 10)
    const temp = 10 + 8 * Math.sin((day / 58) * Math.PI) + ((day * 7) % 5) * 0.3
    rows.push(`${date},${temp.toFixed(1)},${60 + ((day * 3) % 20)},${1010 + ((day * 5) % 9)}`)
  }
  const dir = `${process.cwd()}/e2e/.work/home/data/forecast`
  mkdirSync(dir, { recursive: true })
  const file = `${dir}/weather.csv`
  writeFileSync(file, rows.join('\n') + '\n')
  return file
}

/** 3 日後の気温を当てる問題の答え (問いの識別子と答え. 問いは答えた順に出るので, この順に答える) */
const ANSWERS: [string, unknown][] = [
  ['issue.owner', '自分'],
  ['issue.pain', '3 日後の服装を決められない'],
  ['issue.current', '前の日の天気予報を見て決める'],
  ['issue.kpi.name', '服装が気温に合わなかった日の数'],
  ['issue.kpi.unit', '日'],
  ['issue.kpi.better', 'lower'],
  [
    'decomposition',
    [{ cause: '3 日後の気温が分からない', lever: '3 日後の気温を予測する', ml: true }],
  ],
  ['action.what', '3 日後の服装'],
  ['action.who', '自分'],
  ['action.when', 'その日の朝'],
  ['ml.use', true],
  ['ml.reason', '3 日後の気温は観測の並びから予測できるため'],
  ['ml.parts.0.role', 'predict'],
  ['ml.parts.0.unit', 'window'],
  ['ml.parts.0.output', 'value'],
  ['ml.parts.0.target.source', 'column'],
  ['ml.parts.0.method', 'scratch'],
  ['ml.parts.0.target.kind', 'column'],
  ['ml.parts.0.what', '3 日後の平均気温'],
  ['information.columns', ['date', 'temp', 'humidity', 'pressure']],
  ['ml.parts.0.task', 'forecasting'],
  ['ml.parts.0.target.column', 'temp'],
  ['ml.parts.0.time_column', 'date'],
  ['ml.parts.0.available_lag', 1],
  ['ml.parts.0.horizon', 3],
  ['ml.parts.0.horizon_mode', 'point'],
  ['ml.parts.0.baseline', '3 日後も前の日と同じと答える'],
  ['information.known', ['date']],
  ['information.unknown', ['humidity', 'pressure']],
  ['action.decision', { type: 'none' }],
  ['ml.parts.0.evaluation.metric', 'mae'],
  ['ml.parts.0.evaluation.link', '気温の誤差が小さいほど服装が合う'],
  ['verification.method', 'backtest'],
  ['verification.backtest', 'テスト用と同じ期間'],
  ['verification.success', '前の日と同じと答えるより誤差が小さい'],
  ['operation.review', '月に 1 回'],
]

/**
 * 問題の設定の段階の API で, 時系列の予測の問題を作ってデータを入れ, 問いに答えて問題の画面を開く.
 * 流れで問う任意の問いで答えていないものは「答えない」を記録する (openSample と同じ)
 *
 * @returns 作った問題の識別子と名前
 */
async function openForecast(page: Page, data: string): Promise<{ id: string; name: string }> {
  // やり直し (CI の retries) と繰り返しでは, 前の回の問題と学習のプロジェクトが同じ ML-Studio に残るので,
  // 名前に回の番号を付けて別の問題と別のフォルダにする
  const { repeatEachIndex, retry } = test.info()
  const label =
    repeatEachIndex === 0 && retry === 0
      ? '3 日後の平均気温'
      : `3 日後の平均気温 ${repeatEachIndex + 1}-${retry + 1}`
  const created = await page.request.post('/api/problem/problems', { data: { name: label } })
  expect(created.status(), '時系列の予測の問題を作れませんでした').toBe(201)
  const { id, name } = (await created.json()) as { id: string; name: string }
  const base = `/api/problem/problems/${encodeURIComponent(id)}`
  const attached = await page.request.post(`${base}/data`, { data: { path: data } })
  expect(attached.ok(), `データを入れられませんでした: ${await attached.text()}`).toBe(true)
  for (const [key, value] of ANSWERS) {
    const answered = await page.request.put(`${base}/answers`, { data: { id: key, value } })
    expect(answered.ok(), `問い ${key} に答えられませんでした: ${await answered.text()}`).toBe(true)
  }
  const view = await page.request.get(base)
  const { questions } = (await view.json()) as {
    questions: { id: string; ask: boolean; applies: boolean; answered: boolean }[]
  }
  for (const question of questions.filter((q) => q.ask && q.applies && !q.answered)) {
    const declined = await page.request.post(`${base}/declined`, { data: { id: question.id } })
    expect(declined.ok(), `問い ${question.id} に「答えない」を記録できませんでした`).toBe(true)
  }
  await page.goto(`/problem/problems/${encodeURIComponent(id)}?project=${encodeURIComponent(id)}`)
  await expect(page.getByRole('heading', { name })).toBeVisible(STAGE_SHOWN)
  return { id, name }
}

test('時系列の予測を 5 つの段階で通す', async ({ page }) => {
  // 学習を含むので長めに待つ
  test.setTimeout(300_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  // 手順を置き換える確認ダイアログだけ受け, 他はエラーとして落とす
  const recipeReplace = /^今の手順を[,、] ?列の型から作った手順に置き換えて保存しますか。?$/
  page.on('dialog', (dialog) => {
    if (recipeReplace.test(dialog.message())) {
      void dialog.accept()
      return
    }
    errors.push(`想定しない確かめ: ${dialog.message()}`)
    void dialog.dismiss()
  })

  // 1. 問題の設定: 問題を作って答え, 主なボタンの 1 回で既定の場所に書き出してデータの分析の段階へ移る
  await openProblemStage(page)
  const { id: opened, name } = await openForecast(page, writeWeather())
  const select = page.getByRole('combobox', { name: '問題', exact: true })
  await expect(select).toHaveValue(opened)
  const projectDir = await exportAndGo(page, name, 'データの分析')
  await expectMarks(page, ['done', 'none', 'waiting', 'waiting', 'waiting'], 'データの分析')

  // 2. データの分析: 問題のデータがまだ無いので, 段階を開くと押さずに問題から始まり,
  // 前処理と書き出しのタブが開く
  await expect(page).toHaveURL(/\/data\/sources\/[^/?]+\?(.*&)?tab=recipe(&.*)?$/, {
    timeout: 30_000,
  })
  await expect(page.getByRole('tab', { name: '前処理と書き出し' })).toHaveAttribute(
    'aria-selected',
    'true',
    { timeout: 20_000 },
  )
  const exportDataset = page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })
  await expect(exportDataset).toBeVisible()
  // 問題の答え (時刻の列 date, 目的変数 temp, 3 期先, 前の日の分まで分かる) から, 前の値の列を作る手順と
  // 目的変数を 3 期先へずらす手順が入り, 問題と食い違わない
  await expect(page.getByText('問題との食い違いはありません。', { exact: true })).toBeVisible(
    STAGE_SHOWN,
  )
  // テスト用の分割は時刻の順 (無作為に分けると, 先の日の行で学習して前の日を当てることになるため)
  await expect(page.getByRole('combobox', { name: '分割', exact: true })).toHaveValue('time')
  const steps = page.getByRole('list', { name: 'レシピの手順' })
  // 予測の時点では分からない列 (humidity, pressure) は削除する (先の値が入力に漏れないため)
  await expect(
    steps
      .getByRole('listitem')
      .filter({ hasText: '列の削除' })
      .filter({ hasText: 'humidity, pressure' }),
  ).toHaveCount(1)
  await expect(steps.getByText('ラグと移動平均', { exact: true })).toBeVisible()
  await expect(steps.getByText('目的変数を先へずらす', { exact: true })).toBeVisible()
  await expect(steps.getByText(/^何期先 3,/)).toBeVisible()
  await exportDataset
    .getByRole('button', { name: '学習のプロジェクトへ書き出す', exact: true })
    .click()
  await expect(exportDataset.getByRole('status')).toContainText(
    '学習のプロジェクトへ書き出しました',
    { timeout: 30_000 },
  )
  await expectMarks(page, ['done', 'done', 'none', 'waiting', 'waiting'], 'モデルの作成・選定')
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${opened}$`), { timeout: 30_000 })

  // 3. モデルの作成・選定: 「データセットと学習のプロジェクト」で入力と出力を作って保存する
  await expect(page.locator('.react-flow')).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(project.getByLabel('データセットのフォルダ')).toHaveValue(
    `${projectDir}/outputs/dataset`,
    { timeout: 20_000 },
  )
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  await expect(
    project.getByRole('region', { name: 'データセットから入力と出力を作る' }).getByRole('status'),
  ).toContainText('データセットから入れました', { timeout: 20_000 })
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  await expect(
    saving
      .getByRole('group', { name: '保存先' })
      .getByText(`${projectDir}/models/model.yaml`, { exact: true }),
  ).toBeVisible()
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  await expect(page.locator('header').getByText('エラー 0 件')).toBeVisible({ timeout: 20_000 })
  await expectMarks(page, ['done', 'done', 'done', 'none', 'waiting'], '学習・評価')
  placeTrainingPython(projectDir)
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/train\\?project=${opened}$`), { timeout: 30_000 })

  // 4. 学習・評価: 段階を開くと, 選んだ問題が記録した学習のプロジェクトを押さずに登録し, そのプロジェクトの
  // 画面へ移る. 学習を起動する画面へは, 次にすることのバーのボタンで移る
  await expect(page).toHaveURL(/\/train\/projects\/[^/?]+(\?.*)?$/, { timeout: 30_000 })
  await page
    .getByRole('region', { name: '次にすること', exact: true })
    .getByRole('link', { name: '学習を開始', exact: true })
    .click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/launch(\?.*)?$/, { timeout: 30_000 })
  await openLaunchDetails(page)
  const epochs = page.getByLabel('エポック数')
  await epochs.fill('3')
  await epochs.press('Enter')
  await page.getByRole('button', { name: '学習を開始' }).click()
  await expect(page).toHaveURL(/\/train\/jobs\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  const main = page.getByRole('main')
  const settled = main.getByRole('img', { name: /^状態: (完了|失敗|中断)$/ })
  await expect(settled).toBeVisible({ timeout: 180_000 })
  expect(await settled.getAttribute('aria-label'), await main.innerText()).toBe('状態: 完了')
  await expectMarks(page, ['done', 'done', 'done', 'done', 'none'], '推論')
  await main.getByRole('link', { name: '実験を開く', exact: true }).click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/runs\//, { timeout: 30_000 })
  // 完了した実験の画面に判定のカードが出る (色は小さなデータで変わるので, 出ることだけを見る)
  await expect(verdictCard(page)).toBeVisible(STAGE_SHOWN)
  await proceedToStage(page, '推論')
  await expect(page).toHaveURL(new RegExp(`/infer\\?project=${opened}$`), { timeout: 30_000 })

  // 5. 推論: 学習した実験の推論パッケージに着き, 推論するデータに学習に使ったデータセットのテスト用の
  // 分割を選んで推論する
  const { automatic } = await reachBundle(page, name)
  await expect(page.getByText(`選んだ問題 ${name} につないだ。`, { exact: false })).toBeVisible({
    timeout: 20_000,
  })
  const splitChoice = page.getByRole('radio', { name: '元のデータセットのテスト用の分割' })
  if (automatic) await expect(splitChoice).toBeChecked(STAGE_SHOWN)
  else await splitChoice.check()
  const split = page.getByRole('region', { name: 'テスト用の分割' })
  // 場所はホームの下を ~ にした短い形で出るので, 全体のパスを持つ title で確かめる
  await expect(split.getByTitle(`${projectDir}/outputs/dataset`, { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '推論する', exact: true }).click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 60_000 })
  await expect(
    page.getByTitle(`元のデータセットのテスト用の分割 (${projectDir}/outputs/dataset の test)`, {
      exact: true,
    }),
  ).toBeVisible()
  // 小さなデータの学習の結果が赤なら結論が止まるので, 判定の見出しを確かめてから承知の上で出す
  await showConclusion(page)
  // 時系列の予測の結果は, 各行の予測が何日後の値かを添え, 答えの分かる行で答え合わせをする (答え合わせの
  // 文は答え合わせの欄と理由の欄の両方に出るので, 出ていることだけを見る).
  // テスト用の分割の行は全て予測する (件数は分割の割合で決まるので, 予測した件数と合うかで見る)
  await expect(
    page.getByText('各行の予測は、その行の時点から 3 日後の値。', { exact: false }),
  ).toBeVisible(STAGE_SHOWN)
  await expect(
    page.getByText(/^temp を 3 日後の実際の値と比べた \d+ 件で、MAE は /),
  ).not.toHaveCount(0)
  await openResultDetails(page)
  await expect(page.getByText(/^(\d+) 件のうち \1 件を予測。$/)).toBeVisible()
  await expect(select).toHaveValue(opened)
  await expectMarks(page, ['done', 'done', 'done', 'done', 'done'], null)
  await expectResultBar(page)

  expect(errors).toEqual([])
})
