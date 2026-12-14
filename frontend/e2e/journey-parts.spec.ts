import { mkdirSync, writeFileSync } from 'node:fs'

import { expect, test, type Page } from '@playwright/test'

import {
  escapeRegExp,
  openLaunchDetails,
  openStudio,
  placeTrainingPython,
  defaultProjectDir,
  STAGE_SHOWN,
  modelDecide,
} from './problems.ts'

// 段に分けた問題 (傘のチュートリアルの問題) を, 段の欄を触らずに次にすることのボタンだけで 2 段目まで
// 進める (docs/DESIGN.md 12 の節の「段の受け渡し」). ホームから問題のページを開き, 段階の間は次にすることの
// ボタンだけで移る. 段階の中の作業 (書き出し, モデルの保存, 学習) は各段階の画面で行う. 段は URL の `part`
// に持つので, 1 段目の学習が済んだ後に次にすることのボタンを押すと, 段の欄が 2 段目に替わる.
// 問題は問題の設定の段階の API で作って答える (問いに答える画面の操作は tutorial.spec.ts と ML-Pathfinder の
// e2e で確かめる)

/** 観測の日数 (学習用, 検証用, テスト用に時刻の順で分けても, どれも数十日は残る長さ) */
const DAYS = 200

/**
 * 日ごとの観測の CSV を作る. チュートリアルで気象庁の CSV を読み方で整えた後の形 (列の名前を短くし,
 * 降水量から傘の列を作った形) の一部の列にする
 *
 * @returns 作ったファイルの場所
 */
function writeWeather(): string {
  const rows = ['date,temp_mean,humidity,pressure,rain,umbrella']
  for (let day = 0; day < DAYS; day++) {
    const date = new Date(Date.UTC(2016, 0, 1 + day)).toISOString().slice(0, 10)
    const temp = 10 + 8 * Math.sin((day / 58) * Math.PI) + ((day * 7) % 5) * 0.3
    const rain = day % 3 === 0 ? 2.5 : 0
    rows.push(
      [
        date,
        temp.toFixed(1),
        60 + ((day * 3) % 20),
        1010 + ((day * 5) % 9),
        rain.toFixed(1),
        rain >= 1 ? 1 : 0,
      ].join(','),
    )
  }
  const dir = `${process.cwd()}/e2e/.work/home/data/umbrella`
  mkdirSync(dir, { recursive: true })
  const file = `${dir}/weather.csv`
  writeFileSync(file, rows.join('\n') + '\n')
  return file
}

/** 手元のデータを入れる前の答え (docs/TUTORIAL.md の付録の答え. 問いは答えた順に出るので, この順に答える) */
const BEFORE_DATA: [string, unknown][] = [
  ['issue.owner', '自分'],
  ['issue.pain', '傘を持っていくかを決められず、濡れたり無駄に持ち歩いたりする'],
  ['issue.current', '前の日の天気予報を見て決める'],
  ['issue.kpi.name', '濡れた日と、持っていったのに降らなかった日の数'],
  ['issue.kpi.unit', '日'],
  ['issue.kpi.better', 'lower'],
  [
    'decomposition',
    [
      {
        cause: '3 日後の天気が分からない',
        lever: '3 日後の天気を予測して傘が要るかを決める',
        ml: true,
      },
    ],
  ],
  ['action.what', '3 日後に折り畳み傘を持っていくか'],
  ['action.who', '自分'],
  ['action.when', 'その日の朝'],
  ['ml.use', true],
  ['ml.reason', '3 日後の天気は観測の並びから予測できるため'],
  ['ml.parts.0.role', 'predict'],
  ['ml.parts.0.unit', 'row'],
  ['ml.parts.0.output', 'value'],
  ['ml.parts.0.target.source', 'column'],
  ['ml.parts.0.method', 'scratch'],
  ['ml.parts.0.target.kind', 'column'],
  ['ml.parts.0.what', '3 日後の気温、湿度、気圧'],
]

/** 手元のデータを入れた後の答え (2 段目を足す前まで) */
const AFTER_DATA: [string, unknown][] = [
  ['information.columns', ['date', 'temp_mean', 'humidity', 'pressure', 'rain', 'umbrella']],
  ['ml.parts.0.task', 'forecasting'],
  ['ml.parts.0.target.column', 'temp_mean'],
  ['ml.parts.0.target.extra', ['humidity', 'pressure']],
  ['ml.parts.0.time_column', 'date'],
  ['ml.parts.0.available_lag', 1],
  ['ml.parts.0.horizon', 3],
  ['ml.parts.0.horizon_mode', 'point'],
  ['ml.parts.0.baseline', '3 日後も前の日と同じと答える'],
  ['information.known', ['date']],
  ['information.unknown', ['rain', 'umbrella']],
  ['action.decision', { type: 'triage', miss_cost: 5, false_alarm_cost: 1 }],
  ['action.terms.action', 'に傘を持っていく'],
  ['action.terms.unit', '日'],
  ['action.basis', '濡れるのは持ち歩く手間の 5 倍くらい嫌だから'],
  ['ml.parts.0.evaluation.metric', 'mae'],
  ['verification.method', 'backtest'],
  ['verification.success', '損がいつも持っていく場合より小さい'],
  ['operation.review', '月に 1 回'],
]

/** 2 段目「傘」の答え */
const SECOND_PART: [string, unknown][] = [
  ['ml.parts.1.role', 'predict'],
  ['ml.parts.1.unit', 'row'],
  ['ml.parts.1.output', 'class'],
  ['ml.parts.1.target.source', 'column'],
  ['ml.parts.1.method', 'scratch'],
  ['ml.parts.1.target.kind', 'column'],
  ['ml.parts.1.what', 'その日に傘が要るか'],
]

/** 2 段目に同じ CSV を入れた後の答え (1 段目の予測を入力につなぎ, 傘の列を当てる) */
const SECOND_AFTER_DATA: [string, unknown][] = [
  [
    'ml.parts.1.from',
    ['temp_mean', 'humidity', 'pressure'].map((column) => ({
      part: '1 段目',
      output: column,
      column,
    })),
  ],
  ['ml.parts.1.task', 'classification'],
  ['ml.parts.1.target.column', 'umbrella'],
  ['ml.parts.1.positive', '1'],
  ['ml.parts.1.split_time_column', 'date'],
  ['ml.parts.1.baseline', 'いつも傘を持っていかない'],
  ['ml.parts.1.information.unknown', ['rain']],
  ['ml.parts.1.evaluation.metric', 'loss'],
  ['action.part', '傘'],
  ['ml.parts.0.evaluation.link', '濡れた日と無駄に持ち歩いた日が減る'],
  ['ml.parts.1.evaluation.link', '濡れた日と無駄に持ち歩いた日が減る'],
  ['verification.backtest', 'テスト用と同じ期間'],
]

/**
 * 問題の設定の段階の API で, 傘のチュートリアルの問題 (1 段目で天気を予測し, 2 段目「傘」で傘が要るかを
 * 決める) を作る. 流れで問う任意の問いで答えていないものは「答えない」を記録する
 *
 * @returns 作った問題の識別子と名前
 */
async function createUmbrella(page: Page): Promise<{ id: string; name: string }> {
  // やり直し (CI の retries) では前の回の問題と学習のプロジェクトが残るので, 名前に回の番号を付ける
  const { repeatEachIndex, retry } = test.info()
  const label =
    repeatEachIndex === 0 && retry === 0
      ? '3 日後に折り畳み傘を持っていくか'
      : `3 日後に折り畳み傘を持っていくか ${repeatEachIndex + 1}-${retry + 1}`
  const created = await page.request.post('/api/problem/problems', { data: { name: label } })
  expect(created.status(), '傘の問題を作れませんでした').toBe(201)
  const { id, name } = (await created.json()) as { id: string; name: string }
  const base = `/api/problem/problems/${encodeURIComponent(id)}`
  const answer = async (key: string, value: unknown) => {
    const answered = await page.request.put(`${base}/answers`, { data: { id: key, value } })
    expect(answered.ok(), `問い ${key} に答えられませんでした: ${await answered.text()}`).toBe(true)
  }
  for (const [key, value] of BEFORE_DATA) await answer(key, value)
  const data = writeWeather()
  const attached = await page.request.post(`${base}/data`, { data: { path: data } })
  expect(attached.ok(), `データを入れられませんでした: ${await attached.text()}`).toBe(true)
  for (const [key, value] of AFTER_DATA) await answer(key, value)
  const added = await page.request.post(`${base}/parts`, { data: { name: '傘' } })
  expect(added.ok(), `段を足せませんでした: ${await added.text()}`).toBe(true)
  for (const [key, value] of SECOND_PART) await answer(key, value)
  const second = await page.request.post(`${base}/data`, { data: { path: data, part: 1 } })
  expect(second.ok(), `2 段目にデータを入れられませんでした: ${await second.text()}`).toBe(true)
  for (const [key, value] of SECOND_AFTER_DATA) await answer(key, value)
  const view = await page.request.get(base)
  const { questions } = (await view.json()) as {
    questions: { id: string; ask: boolean; applies: boolean; answered: boolean }[]
  }
  for (const question of questions.filter((q) => q.ask && q.applies && !q.answered)) {
    const declined = await page.request.post(`${base}/declined`, { data: { id: question.id } })
    expect(declined.ok(), `問い ${question.id} に「答えない」を記録できませんでした`).toBe(true)
  }
  return { id, name }
}

test('傘の問題で, 段の欄を触らずに次にすることのボタンだけで 2 段目まで進める', async ({
  page,
}) => {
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
    errors.push(`想定しない確認: ${dialog.message()}`)
    void dialog.dismiss()
  })
  await openStudio(page)
  const { id, name } = await createUmbrella(page)
  // 段に分けた問題は, 段ごとに「<問題の名前> <段の名前>」のフォルダへ書き出す
  const projectDir = defaultProjectDir(`${name} 1 段目`)
  // 上部のバーの段の欄 (読むだけで触らない). 問題の設定の段階の画面にも「段」の欄があるので役割で選ぶ
  const part = page.getByRole('combobox', { name: '段', exact: true })
  const bar = page.getByRole('region', { name: '次にすること', exact: true })
  /** 次にすることのバーのボタンを押す (段階の間はこのボタンだけで移る) */
  const follow = async (label: RegExp) => {
    const button = bar.getByRole('link', { name: label })
    await expect(button).toBeVisible(STAGE_SHOWN)
    await button.click()
  }
  const inPart = (partName: string) =>
    new RegExp(`[?&]part=${escapeRegExp(encodeURIComponent(partName))}(&|$)`)

  // ホームの一覧で問題を開くと問題のページが出る. 次にすることは 1 段目の書き出し
  await page.reload()
  // (同じ名前の問題が他の spec にもあるので, 問題の id で探す)
  await page.locator(`a[href="/overview?project=${id}"]`).click()
  await expect(page).toHaveURL(new RegExp(`/overview\\?project=${id}`))
  const overviewNext = page.getByRole('region', { name: '次にすること', exact: true })
  await expect(overviewNext.getByTestId('overview-next-part')).toHaveText('1 段目', STAGE_SHOWN)
  await overviewNext.getByRole('link', { name: /^1 段目で、/ }).click()

  // 1. 問題の設定 (1 段目): 書き出すダイアログで既定の場所に書き出す
  await expect(page).toHaveURL(inPart('1 段目'))
  await expect(part).toHaveValue('1 段目', STAGE_SHOWN)
  const exporting = page.getByRole('dialog', { name: '学習のプロジェクトを書き出す' })
  await expect(exporting).toBeVisible(STAGE_SHOWN)
  await exporting.getByRole('button', { name: '書き出す', exact: true }).click()
  await expect(exporting.getByRole('status')).toContainText('書き出しました', { timeout: 20_000 })
  // ダイアログの「データの分析の段階へ」は使わず, 閉じて次にすることのボタンで移る
  await exporting.getByRole('button', { name: '閉じる' }).last().click()
  await expect(exporting).toHaveCount(0)

  // 2. データの分析 (1 段目): 次にすることのボタンで開き, 学習のプロジェクトへ書き出す
  await follow(/データの分析/)
  await expect(page).toHaveURL(/\/data[/?]/, { timeout: 30_000 })
  await expect(page).toHaveURL(inPart('1 段目'))
  const exportDataset = page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })
  await expect(exportDataset).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText('問題との食い違いはありません。', { exact: true })).toBeVisible(
    STAGE_SHOWN,
  )
  await exportDataset
    .getByRole('button', { name: '学習のプロジェクトへ書き出す', exact: true })
    .click()
  await expect(exportDataset.getByRole('status')).toContainText(
    '学習のプロジェクトへ書き出しました',
    { timeout: 30_000 },
  )

  // 3. モデルの作成・選定 (1 段目): 入力と出力を作って保存する
  await follow(/モデルの作成・選定/)
  await expect(page).toHaveURL(/\/model[/?]/, { timeout: 30_000 })
  await expect(page).toHaveURL(inPart('1 段目'))
  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(project.getByLabel('データセットのフォルダ')).toHaveValue(/\/outputs\/dataset$/, {
    timeout: 20_000,
  })
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  await expect(
    project.getByRole('region', { name: 'データセットから入力と出力を作る' }).getByRole('status'),
  ).toContainText('データセットから入れました', { timeout: 20_000 })
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  await page.keyboard.press('Escape')
  placeTrainingPython(projectDir)

  // 4. 学習・評価 (1 段目): 学習を起動して終わるのを待つ
  await follow(/学習・評価/)
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/launch(\?.*)?$/, { timeout: 30_000 })
  await expect(page).toHaveURL(inPart('1 段目'))
  await openLaunchDetails(page)
  const epochs = page.getByLabel('エポック数')
  await epochs.fill('2')
  await epochs.press('Enter')
  await page.getByRole('button', { name: '学習を開始' }).click()
  await expect(page).toHaveURL(/\/train\/jobs\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  const main = page.getByRole('main')
  const settled = main.getByRole('img', { name: /^状態: (完了|失敗|中断)$/ })
  await expect(settled).toBeVisible({ timeout: 180_000 })
  expect(await settled.getAttribute('aria-label'), await main.innerText()).toBe('状態: 完了')

  // 1 段目が済むと, 次にすることは 2 段目「傘」. ボタンを押すと, 段の欄を触らずに 2 段目に替わる
  await expect(bar.getByTestId('next-step-part')).toHaveText('2 段目「傘」', STAGE_SHOWN)
  await follow(/^2 段目「傘」で、/)
  await expect(page).toHaveURL(inPart('傘'), { timeout: 30_000 })
  await expect(part).toHaveValue('傘')
  // 行き先は 2 段目の問題の設定 (書き出すダイアログを開く画面). 開いた後に検索の引数を外すことがあるので,
  // 「この画面で、」が出るかは見ない
  await expect(page).toHaveURL(new RegExp(`/problem/problems/${id}\\?`))
  await expect(page.getByRole('dialog', { name: '学習のプロジェクトを書き出す' })).toBeVisible(
    STAGE_SHOWN,
  )

  expect(errors).toEqual([])
})
