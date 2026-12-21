import { mkdirSync, writeFileSync } from 'node:fs'

import { expect, test, type Page } from '@playwright/test'

import { openFold, openStudio, STAGE_SHOWN } from './problems.ts'
import { chapterHeading } from '../src/tutorial/chapters.ts'

import { chapterOf, namesInScreen, ScreenWords, stepNames } from './tutorial-names.ts'

// チュートリアルの欄の手順の名前を, 問題の設定の段階の画面から探す (docs/DESIGN.md の 12 の節の
// 「チュートリアルの欄」). 傘の課題を手順の順に作り, 名前の出る場面を開くたびに画面の文字を集める.
// 確かめるのは, 2 章の「読み方を決める」の手順, 3 章, 付録, 6 章の「読み方を変える」の手順の名前.
// 4 章から 6 章の他の名前は journey.spec.ts が確かめる

/** 気象庁の CSV の項目 (列の名前の行の名前と, チュートリアルで付ける名前) */
const ITEMS = [
  ['平均気温(℃)', 'temp_mean'],
  ['最高気温(℃)', 'temp_max'],
  ['最低気温(℃)', 'temp_min'],
  ['降水量の合計(mm)', 'rain'],
  ['日照時間(時間)', 'sunshine'],
  ['平均風速(m/s)', 'wind'],
  ['平均湿度(％)', 'humidity'],
  ['平均海面気圧(hPa)', 'pressure_sea'],
  ['平均現地気圧(hPa)', 'pressure'],
  ['平均雲量(10分比)', 'cloud'],
] as const

/**
 * 気象庁のページで落とす形の CSV を作る (先頭に説明の行, 地点の行, 項目の行, 補足の行. 1 つの項目が値と
 * 品質情報の列に分かれる)
 *
 * @returns 作ったファイルの場所
 */
function writeWeather(): string {
  const rows = [
    'ダウンロードした時刻：2026/12/08 21:28:31',
    '',
    ['', ...ITEMS.flatMap(() => ['東京', '東京'])].join(','),
    ['年月日', ...ITEMS.flatMap(([label]) => [label, label])].join(','),
    ['', ...ITEMS.flatMap(() => ['', '品質情報'])].join(','),
  ]
  for (let day = 0; day < 120; day++) {
    const date = new Date(Date.UTC(2016, 0, 1 + day))
    const ymd = `${date.getUTCFullYear()}/${date.getUTCMonth() + 1}/${date.getUTCDate()}`
    const values = [
      5 + (day % 7),
      10 + (day % 5),
      day % 4,
      day % 3 === 0 ? 2.5 : 0,
      (day % 9) + 0.5,
      2 + (day % 3),
      50 + (day % 20),
      1010 + (day % 8),
      1008 + (day % 8),
      day % 10,
    ]
    rows.push([ymd, ...values.flatMap((value) => [value.toFixed(1), '8'])].join(','))
  }
  const dir = `${process.cwd()}/e2e/.work/home/data/tutorial`
  mkdirSync(dir, { recursive: true })
  const file = `${dir}/data.csv`
  writeFileSync(file, rows.join('\n') + '\n')
  return file
}

/**
 * 次の取り込みで画面に出る名前と, 待っている理由. チュートリアルは各アプリの main の画面に合わせて書くので,
 * ML-Studio の submodule がまだ古い間は, ここに置いて見つからなくても落とさない
 */
const WAITING: Record<string, string> = {}

/** 1〜4 の節と, 5 の節の手元のデータの前までの付録の答え (問いの識別子と答え) */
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
  // 付録は型の「時系列予測」を選ぶので, 1 件の単位は型と同じ行にする
  ['ml.parts.0.unit', 'row'],
  ['ml.parts.0.output', 'value'],
  ['ml.parts.0.target.source', 'column'],
  ['ml.parts.0.method', 'scratch'],
  ['ml.parts.0.target.kind', 'column'],
  ['ml.parts.0.what', '3 日後の気温、湿度、気圧'],
]

/** 手元のデータを入れた後の, 5 の節の 1 段目の残りの付録の答え */
const AFTER_DATA: [string, unknown][] = [
  ['information.columns', ['date', ...ITEMS.map(([, short]) => short), 'umbrella']],
  ['ml.parts.0.task', 'forecasting'],
  ['ml.parts.0.target.column', 'temp_mean'],
  ['ml.parts.0.target.extra', ['humidity', 'pressure']],
  ['ml.parts.0.time_column', 'date'],
  ['ml.parts.0.available_lag', 1],
  ['ml.parts.0.horizon', 3],
  ['ml.parts.0.horizon_mode', 'point'],
  ['ml.parts.0.baseline', '3 日後も前の日と同じと答える'],
]

/** 6〜10 の節の付録の答え (6 の節の分かっている列は画面で選ぶ) */
const LATER_SECTIONS: [string, unknown][] = [
  [
    'information.unknown',
    ['temp_max', 'temp_min', 'rain', 'sunshine', 'wind', 'pressure_sea', 'cloud', 'umbrella'],
  ],
  ['action.decision', { type: 'triage', miss_cost: 5, false_alarm_cost: 1 }],
  ['action.terms.action', 'に傘を持っていく'],
  ['action.terms.unit', '日'],
  ['action.basis', '濡れるのは持ち歩く手間の 5 倍くらい嫌だから'],
  ['ml.parts.0.evaluation.metric', 'mae'],
  ['verification.method', 'backtest'],
  ['verification.success', '損がいつも持っていく場合より小さい'],
  ['operation.review', '月に 1 回'],
]

/** 2 段目の付録の答え */
const SECOND_PART: [string, unknown][] = [
  ['ml.parts.1.role', 'predict'],
  ['ml.parts.1.unit', 'row'],
  ['ml.parts.1.output', 'class'],
  ['ml.parts.1.target.source', 'column'],
  ['ml.parts.1.method', 'scratch'],
  ['ml.parts.1.target.kind', 'column'],
  ['ml.parts.1.what', 'その日に傘が要るか'],
]

/** 問いに API で答える (画面の操作は ML-Pathfinder の e2e で確かめるので, ここでは問いを出すためだけに答える) */
async function answer(page: Page, id: string, key: string, value: unknown): Promise<void> {
  const response = await page.request.put(
    `/api/problem/problems/${encodeURIComponent(id)}/answers`,
    {
      data: { id: key, value },
    },
  )
  expect(response.ok(), `問い ${key} に答えられませんでした: ${await response.text()}`).toBe(true)
}

/** 問いの節を開く */
async function openSection(page: Page, number: number): Promise<void> {
  await page
    .getByRole('navigation', { name: '問いの節' })
    .getByRole('button', { name: new RegExp(`^${number}\\b`) })
    .click()
  // ② 調整する欄を開いたままだと, 欄の中にも「2. 〜の任意の問い」の見出しが出るので, 節の見出し (h2) に絞る
  await expect(
    page.getByRole('heading', { name: new RegExp(`^${number}\\. `), level: 2 }),
  ).toBeVisible()
}

/** 10 の節を順に開き, 節ごとに画面の文字を集める */
async function lookSections(page: Page, words: ScreenWords): Promise<void> {
  for (let number = 1; number <= 10; number++) {
    await openSection(page, number)
    // 任意の問いは ② 調整する欄にたたんである. 節を替えたときに閉じていれば開く
    await openFold(page, /^調整する/)
    await words.look(page)
  }
}

test('チュートリアルの欄の, 問題の設定の段階でする手順の名前が画面にある', async ({ page }) => {
  test.setTimeout(180_000)
  const words = new ScreenWords()
  const file = writeWeather()

  // 3 章: ホームの「新しい問題を作る」で名前を書いて「作る」
  await openStudio(page)
  await words.look(page)
  await page.getByRole('link', { name: '新しい問題を作る', exact: true }).click()
  await expect(page).toHaveURL(/\/problem$/)
  const name = page.getByLabel(/問題の名前/)
  await expect(name).toBeVisible(STAGE_SHOWN)
  await words.look(page)
  await name.fill('3 日後に折り畳み傘を持っていくか')
  await page.getByRole('button', { name: '作る', exact: true }).click()
  await expect(page).toHaveURL(/\/problem\/problems\/[^/?]+(\?.*)?$/, STAGE_SHOWN)
  const id = new URL(page.url()).pathname.split('/').pop()!

  // 1〜4 の節と, 5 の節の 1 段目の手元のデータの問いまで (問いは答えた順に出るので, 付録の答えで順に答える)
  for (const [key, value] of BEFORE_DATA) await answer(page, id, key, value)
  await page.reload()

  // 2 章と 3 章: 5 の節の「データを入れる」で CSV を入れると「読み方を決める」が開く
  await openSection(page, 5)
  await words.look(page)
  await page.getByRole('button', { name: 'データを入れる' }).click()
  const picker = page.getByRole('dialog')
  await picker.getByLabel('パス').fill(file)
  await picker.getByRole('button', { name: '移動' }).click()
  await picker.getByRole('button', { name: '選ぶ', exact: true }).click()
  const shape = page.getByRole('dialog', { name: /^読み方を決める/ })
  await expect(shape).toBeVisible()
  await words.look(page)
  // 列の名前を短くし, 降水量から傘の列を作る
  await shape.getByRole('textbox', { name: '1 列目（年月日）の名前' }).fill('date')
  for (const [index, [label, short]] of ITEMS.entries())
    await shape
      .getByRole('textbox', { name: `${2 + index * 2} 列目（${label}）の名前` })
      .fill(short)
  await shape.getByRole('button', { name: '作る列を足す' }).click()
  const rule = shape.getByRole('group', { name: '1 番目の作る列' })
  await expect(rule).toBeVisible()
  await words.look(page)
  await rule.getByLabel('作る列の名前').fill('umbrella')
  await rule.getByLabel('元の列').selectOption({ label: 'rain' })
  await rule.getByLabel('比べる値').fill('1')
  await shape.getByRole('button', { name: 'この読み方で読む' }).click()
  await expect(shape).toHaveCount(0)
  await expect(page.getByText(/120 行、12 列/)).toBeVisible()

  // 5 の節の 1 段目の残り. 列の名前を答えると, 列を選ぶ問いと時系列の問いが出る
  for (const [key, value] of AFTER_DATA) await answer(page, id, key, value)
  await page.reload()

  // 6 の節の「予測の時点で分かっている列はどれですか」で `date` を選ぶと「選び終えた」が出る
  await openSection(page, 6)
  await page
    .getByRole('group', { name: '予測の時点で分かっている列はどれですか', exact: true })
    .getByRole('checkbox', { name: /date$/ })
    .check()
  const finish = page.getByRole('button', { name: '選び終えた', exact: true })
  await expect(finish).toBeVisible()
  await words.look(page)
  await finish.click()
  for (const [key, value] of LATER_SECTIONS) await answer(page, id, key, value)
  await page.reload()
  await lookSections(page, words)

  // 1 段目の「機械学習はどの役割を担いますか」に答えると出る「足す段の名前」に `傘` と書いて「段を足す」
  await openSection(page, 5)
  // 段が 1 つのうちは, 段の欄は ② 調整する欄にある
  await openFold(page, /^調整する/)
  await page.getByRole('textbox', { name: '足す段の名前' }).fill('傘')
  await page.getByRole('button', { name: '段を足す', exact: true }).click()
  await expect
    .poll(async () => {
      const response = await page.request.get(`/api/problem/problems/${encodeURIComponent(id)}`)
      return ((await response.json()) as { parts: unknown[] }).parts.length
    })
    .toBe(2)
  await words.look(page)

  // 2 段目の付録の答え (役割, 作り方, 何を出させるか)
  for (const [key, value] of SECOND_PART) await answer(page, id, key, value)
  await page.reload()
  await lookSections(page, words)

  // 5 の節の頭の「段」の欄で, 1 段目の行の「書き出す」を押すと, 書き出す画面が開き, 3 章の手順がその画面で
  // 押すボタンと, 6 章で付ける「実験の名前」の欄がある (書き出さずに閉じる)
  await openSection(page, 5)
  await page
    .getByRole('region', { name: '段', exact: true })
    .getByRole('listitem')
    .filter({ hasText: '1 段目' })
    .getByRole('button', { name: '書き出す', exact: true })
    .click()
  const project = page.getByRole('dialog', { name: '学習のプロジェクトを書き出す' })
  await expect(project).toBeVisible()
  await words.look(page)
  // 3 章の手順がこの画面で押すと書いたボタンは, この画面の中で探す (段の行にも「書き出す」があり, 画面の
  // 全体から探すと, ダイアログのボタンの名前とずれていても通ってしまうため)
  const inProject = new ScreenWords()
  await inProject.look(page, project)
  const projectNames = namesInScreen(chapterOf(3), '学習のプロジェクトを書き出す')
  expect(projectNames, '3 章の手順に, 書き出す画面で押すボタンがありません').not.toEqual([])
  inProject.expectAll(projectNames)
  await page.keyboard.press('Escape')
  await expect(project).toHaveCount(0)

  words.expectAll(
    [
      ...stepNames(chapterOf(2), (text) => text.includes('読み方を決める')),
      ...stepNames(chapterOf(3)),
      ...stepNames(chapterOf(null)),
      ...stepNames(chapterOf(6), (text) => text.includes('読み方を変える')),
      { name: '実験の名前', chapter: chapterHeading(chapterOf(6)) },
    ],
    { waiting: WAITING },
  )
})
