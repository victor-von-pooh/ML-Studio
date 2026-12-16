import { copyFileSync, mkdirSync, writeFileSync } from 'node:fs'

import { expect, test, type Page } from '@playwright/test'

import {
  openLaunchDetails,
  openProblemStage,
  placeTrainingPython,
  register,
  showConclusion,
  STAGE_SHOWN,
  verdictCard,
  modelDecide,
  openFold,
} from './problems.ts'
import { chapterOf, PARTED_NAMES, ScreenWords, stepNames } from './tutorial-names.ts'

// 段に分けた問題 (1 段目「天気」で雨の量を予測し, 2 段目「傘」でその予測から傘が要るかを決める) を, 2 つの段の
// 学習から段をつないだ推論まで画面で通す. 傘のチュートリアルの 4 章から 6 章の流れを, 小さな表で短くしたもの.
// journey.spec.ts と同じく, 段階の間で値やファイルを手で写さない. ML-Quest に段に分けた見本の問題が無いので,
// 問題は問題の設定の段階の API で作って答える (問いに答える画面の操作は ML-Pathfinder の e2e で確かめる).
// 書き出しと 2 段目への移り方は, チュートリアルの 3 章の終わりと 4 章の手順のとおりにする (2 つの段を続けて
// 書き出し, 1 段目の学習の後にバーの「この問題から始める」で 2 段目へ移る). 2 段目へ移る所, 段をつなぐ画面,
// 段をつないだ結果の画面で集めた文字から, チュートリアルの段に分けた問題の場面の手順の名前 (journey.spec.ts が
// 通らない名前) を照らす. 2 段目を書き出していないときの段の受け渡し (次にすることのボタンだけで 2 段目の
// 問題の設定へ戻る) は journey-parts.spec.ts が確かめる

/** 表の行の数 (学習用, 検証用, テスト用に分けても, どれも数行は残る長さ) */
const ROWS = 80

/**
 * 2 つの段で使う表 (a, b, c, rain, label) を作る. 雨の量 rain は a と b から決まり, 傘が要るか label は
 * rain と c から決まる (ML-Provide の段をつなぐ推論のテストと同じ形)
 *
 * @returns 作ったファイルの場所と, 同じ中身の別のファイルの場所 (2 回目の推論で推論するデータを替えるため)
 */
function writeTable(): { first: string; second: string } {
  const rows = ['a,b,c,rain,label']
  for (let row = 0; row < ROWS; row++) {
    const a = Math.sin(row * 1.7)
    const b = Math.cos(row * 0.9)
    const c = Math.sin(row * 2.3 + 1)
    const rain = a + 0.5 * b
    const label = rain + 0.1 * c > 0 ? 'yes' : 'no'
    rows.push([a, b, c, rain].map((value) => value.toFixed(3)).join(',') + `,${label}`)
  }
  const dir = `${process.cwd()}/e2e/.work/home/data/parts`
  mkdirSync(dir, { recursive: true })
  const first = `${dir}/days.csv`
  writeFileSync(first, rows.join('\n') + '\n')
  const second = `${dir}/days-again.csv`
  copyFileSync(first, second)
  return { first, second }
}

/** 課題と 1 段目 (雨の量の回帰) の答え (問いは答えた順に出るので, この順に答える) */
const FIRST_PART: [string, unknown][] = [
  ['issue.owner', '自分'],
  ['issue.pain', '傘を持っていくかを毎回迷う'],
  ['issue.current', '前の日の天気予報を見て決める'],
  ['issue.kpi.name', '傘の判断を外した日の割合'],
  ['issue.kpi.better', 'lower'],
  [
    'decomposition',
    [{ cause: '先の天気が分からない', lever: '先の状態から傘が要るかを決める', ml: true }],
  ],
  ['action.what', '折り畳み傘を持っていくか'],
  ['action.who', '自分'],
  ['action.when', '前の夜'],
  ['ml.use', true],
  ['ml.reason', '先の降水を今のやり方で追えない'],
  ['ml.parts.0.role', 'predict'],
  ['ml.parts.0.unit', 'row'],
  ['ml.parts.0.output', 'value'],
  ['ml.parts.0.target.source', 'column'],
  ['ml.parts.0.target.kind', 'column'],
  ['ml.parts.0.method', 'scratch'],
  ['ml.parts.0.task', 'regression'],
  ['ml.parts.0.target.column', 'rain'],
  ['information.known', ['a', 'b']],
  ['information.unknown', ['c', 'label']],
  ['ml.parts.0.what', '雨の量'],
  ['ml.parts.0.item', '日ごとの 1 行'],
  ['ml.parts.0.baseline', '前の日と同じ'],
  ['ml.parts.0.evaluation.metric', 'mae'],
  ['ml.parts.0.evaluation.link', '雨の量の誤差が小さいほど判断が当たる'],
  ['verification.method', 'backtest'],
  ['verification.backtest', '過去 1 年で外れの割合を比べる'],
  ['verification.success', '外れの割合が今のやり方より小さい'],
  ['operation.review', '月に 1 回'],
]

/** 2 段目 (傘が要るかの分類) の答え. 1 段目の予測 rain を, 2 段目の rain の列に入れる */
const SECOND_PART: [string, unknown][] = [
  ['ml.parts.1.role', 'predict'],
  ['ml.parts.1.unit', 'row'],
  ['ml.parts.1.output', 'class'],
  ['ml.parts.1.target.source', 'column'],
  ['ml.parts.1.target.kind', 'column'],
  ['ml.parts.1.method', 'scratch'],
  ['ml.parts.1.task', 'classification'],
  ['ml.parts.1.target.column', 'label'],
  ['ml.parts.1.positive', 'yes'],
  // 2 段目が読むのは 1 段目の予測 rain だけ (1 段目が予測しない列を読むと, 段をつなぐときに推論するファイルの
  // 値そのままが入るので, データの分析の段階が問題との食い違いとして注意を出すため)
  ['ml.parts.1.information.known', ['rain']],
  ['ml.parts.1.information.unknown', ['a', 'b', 'c']],
  ['ml.parts.1.from', [{ part: '天気', output: 'rain', column: 'rain' }]],
  ['ml.parts.1.what', '傘が要るか'],
  ['ml.parts.1.item', '日ごとの 1 行'],
  ['ml.parts.1.baseline', '予報で雨なら持っていく'],
  ['ml.parts.1.evaluation.metric', 'accuracy'],
  ['ml.parts.1.evaluation.link', '判断の外れが減る'],
  ['action.part', '傘'],
  ['action.decision', { type: 'none' }],
]

/**
 * 問題の設定の段階の API で, 2 つの段に分けた問題を作って答え, 問題の画面を開く. 流れで問う任意の問いで
 * 答えていないものは「答えない」を記録する (openSample と同じ)
 *
 * @returns 作った問題の識別子と名前
 */
async function openParted(page: Page, data: string): Promise<{ id: string; name: string }> {
  // やり直し (CI の retries) と繰り返しでは, 前の回の問題と学習のプロジェクトが同じ ML-Studio に残るので,
  // 名前に回の番号を付けて別の問題と別のフォルダにする
  const { repeatEachIndex, retry } = test.info()
  const label =
    repeatEachIndex === 0 && retry === 0
      ? '傘を持っていくか'
      : `傘を持っていくか ${repeatEachIndex + 1}-${retry + 1}`
  const created = await page.request.post('/api/problem/problems', { data: { name: label } })
  expect(created.status(), '段に分けた問題を作れませんでした').toBe(201)
  const { id, name } = (await created.json()) as { id: string; name: string }
  const base = `/api/problem/problems/${encodeURIComponent(id)}`
  const answer = async (key: string, value: unknown) => {
    const answered = await page.request.put(`${base}/answers`, { data: { id: key, value } })
    expect(answered.ok(), `問い ${key} に答えられませんでした: ${await answered.text()}`).toBe(true)
  }
  const attach = async (part: number | null) => {
    const attached = await page.request.post(`${base}/data`, {
      data: { path: data, ...(part === null ? {} : { part }) },
    })
    expect(attached.ok(), `データを入れられませんでした: ${await attached.text()}`).toBe(true)
  }
  await attach(null)
  for (const [key, value] of FIRST_PART) await answer(key, value)
  // 2 つ目の段を足し, 1 つ目の段の名前を「天気」にする. 2 段目にも同じ表を入れる
  const added = await page.request.post(`${base}/parts`, { data: { name: '傘' } })
  expect(added.ok(), `段を足せませんでした: ${await added.text()}`).toBe(true)
  await answer('ml.parts.0.id', '天気')
  await attach(1)
  for (const [key, value] of SECOND_PART) await answer(key, value)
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

/**
 * 段に分けた問題を, チュートリアルの 3 章の終わりと同じ操作で段ごとに書き出す. 問題の設定の段階の画面の
 * 5 の節の「段」の欄で, 段の行の「書き出す」を押し, 書き出すダイアログで書き出す. ML-Studio の下では,
 * 書き出すとそのままデータの分析の段階へ移る
 *
 * @param row - 段の行を選ぶ文字 (「1 段目」など)
 */
async function exportRow(page: Page, row: string) {
  await page
    .getByRole('navigation', { name: '問いの節' })
    .getByRole('button', { name: /^5\b/ })
    .click()
  await page
    .getByRole('region', { name: '段', exact: true })
    .getByRole('listitem')
    .filter({ hasText: row })
    .getByRole('button', { name: '書き出す', exact: true })
    .click()
  const dialog = page.getByRole('dialog', { name: '学習のプロジェクトを書き出す' })
  await expect(dialog).toBeVisible(STAGE_SHOWN)
  await dialog.getByRole('button', { name: '書き出して次の段階へ', exact: true }).click()
  await expect(page).toHaveURL(/\/data[/?]/, { timeout: 30_000 })
}

/**
 * 開いている段の, データの分析から学習までを進める (データの分析の段階のデータの画面が開いた所から).
 * journey-states.spec.ts と同じ操作で, 学習は 1 エポックだけにする
 *
 * @param words - 画面の文字を集めるもの
 */
async function trainPart(page: Page, opened: string, words: ScreenWords) {
  await expect(page).toHaveURL(/\/data\/sources\/[^/?]+\?(.*&)?tab=recipe(&.*)?$/, {
    timeout: 30_000,
  })
  const exportDataset = page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })
  await expect(exportDataset).toBeVisible({ timeout: 20_000 })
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
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${opened}(&|$)`), { timeout: 30_000 })

  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(project.getByText(/役割に合う雛形 \S+ を開きました/)).toBeVisible({
    timeout: 20_000,
  })
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  await expect(
    project.getByRole('region', { name: 'データセットから入力と出力を作る' }).getByRole('status'),
  ).toContainText('データセットから入れました', { timeout: 20_000 })
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  // 全体のパスはたたんだ「場所」の中にあるので, 開いてから読む
  const target = saving.getByRole('group', { name: '保存先' })
  await target.getByText('場所', { exact: true }).click()
  const place = await target.getByText(/\/models\/model\.yaml$/).innerText()
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  placeTrainingPython(place.replace(/\/models\/model\.yaml$/, ''))
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/train\\?project=${opened}(&|$)`), { timeout: 30_000 })

  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/launch(\?.*)?$/, { timeout: 30_000 })
  await openLaunchDetails(page)
  const epochs = page.getByLabel('エポック数')
  await epochs.fill('1')
  await epochs.press('Enter')
  await page.getByRole('button', { name: '学習を開始' }).click()
  await expect(page).toHaveURL(/\/train\/jobs\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  const main = page.getByRole('main')
  const settled = main.getByRole('img', { name: /^状態: (完了|失敗|中断)$/ })
  await expect(settled).toBeVisible({ timeout: 180_000 })
  expect(await settled.getAttribute('aria-label'), await main.innerText()).toBe('状態: 完了')
  await main.getByRole('link', { name: '実験を開く', exact: true }).click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/runs\//, { timeout: 30_000 })
  await expect(verdictCard(page)).toBeVisible(STAGE_SHOWN)
  await words.look(page)
}

test('段に分けた問題を, 2 つの段の学習から段をつないだ推論まで通す', async ({ page }) => {
  // 2 つの段の学習と 2 回の推論を含むので長めに待つ
  test.setTimeout(900_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const words = new ScreenWords()
  const table = writeTable()

  // 1. 問題の設定: 2 つの段に分けた問題を作って答え, 書き出す
  await openProblemStage(page)
  const { id: opened, name } = await openParted(page, table.first)
  const select = page.getByRole('combobox', { name: '問題', exact: true })
  await expect(select).toHaveValue(opened)
  const part = page.getByRole('combobox', { name: '段', exact: true })
  await expect(part).toHaveValue('天気')
  // チュートリアルの 3 章の終わりのとおり, 1 段目と 2 段目を続けて書き出す. 1 段目を書き出すとデータの分析の
  // 段階へ移り, 1 段目のデータが問題から自動で始まる. 2 段目は段階の並びで問題の設定の段階へ戻って書き出す
  await exportRow(page, '1 段目')
  await expect(page).toHaveURL(/\/data\/sources\//, { timeout: 30_000 })
  await page
    .getByRole('navigation', { name: '段階' })
    .getByRole('link', { name: '問題の設定' })
    .click()
  await expect(page).toHaveURL(new RegExp(`/problem/problems/${opened}\\?`), { timeout: 30_000 })
  await expect(page.getByRole('heading', { name })).toBeVisible(STAGE_SHOWN)
  await exportRow(page, '2 段目')

  // 2. 1 段目「天気」: データの分析から学習まで. 4 章の手順 1 のとおり, 1 段目のデータの画面が開いていなければ
  // 次にすることのバーのボタンを押す (2 段目を書き出した後は, 1 段目のデータの分析の一覧が開いている)
  await expect(part).toHaveValue('天気')
  const bar = page.getByRole('region', { name: '次にすること', exact: true })
  await bar.getByRole('link', { name: /^1 段目「天気」で、/ }).click()
  await trainPart(page, opened, words)

  // 3. 2 段目「傘」: 4 章の手順 6 のとおり, バーの「この問題から始める」を押すと段が 2 段目に替わり,
  // 2 段目のデータが問題から始まってデータの画面が開く
  const start = bar.getByRole('link', { name: /^2 段目「傘」で、.*この問題から始める$/ })
  await expect(start).toHaveText('この問題から始める', STAGE_SHOWN)
  await words.look(page)
  await start.click()
  await expect(part).toHaveValue('傘', STAGE_SHOWN)
  await trainPart(page, opened, words)

  // 4. 推論: 2 段目の実験から推論の段階へ進むと, 段ごとの推論パッケージが登録され, 段をつなぐ画面が開く.
  // 両方の段が赤なら何も登録せず, 推論パッケージの一覧に理由が出て留まるので, 段をつなぐ画面を開く.
  // 理由の文は頭に段の名前が付くことがある (「1 段目「天気」、2 段目「傘」の学習した実験は…」) ので,
  // 文の頭は固定しない
  await page.getByRole('button', { name: /^(推論の段階へ|承知の上で進む)$/ }).click()
  const chainUrl = new RegExp(`/infer/chains/${opened}(\\?.*)?$`)
  const allRed = page.getByText(/学習した実験はどれも比べる相手を明らかに下回りました。/)
  await expect(async () => {
    expect(chainUrl.test(page.url()) || (await allRed.count()) > 0).toBe(true)
  }).toPass({ timeout: 30_000 })
  if (!chainUrl.test(page.url())) await page.goto(`/infer/chains/${opened}?project=${opened}`)
  await expect(page).toHaveURL(chainUrl)
  await expect(page.getByRole('heading', { level: 1, name })).toBeVisible(STAGE_SHOWN)
  await expect(page.getByRole('region', { name: '2 段目「傘」 (最終の答え)' })).toBeVisible(
    STAGE_SHOWN,
  )
  // 自動で登録するのは赤でない実験だけ. 小さなデータの 1 エポックの学習は赤になることがあり, そのときは
  // その段の欄に推論パッケージが無いので, 推論パッケージの一覧の「実験の一覧から登録」で承知の上で登録する.
  // 赤の段は 1 つとは限らない (両方の段, 1 段目だけ, 2 段目だけ) ので, 推論パッケージの無い段の数だけ
  // 登録する. 各段の実験は 1 つで, 登録した行は「登録済み」に替わるので, 承知の上で登録するボタンの数は
  // 残る段の数と同じになる
  // 足りない段は, 推論パッケージが選ばれていない段で数える. 「登録した推論パッケージがありません。」の文では
  // 数えない (retry では前の試行が登録した推論パッケージが「ほかの推論パッケージ」として並び, 文が出ないまま
  // 選択が空になるため)
  const bundles = page.getByRole('combobox', { name: '推論パッケージ' })
  const empty = page.getByText(/^登録した推論パッケージがありません。/)
  const missing = async () => {
    let count = await empty.count()
    for (const bundle of await bundles.all()) if ((await bundle.inputValue()) === '') count += 1
    return count
  }
  for (let left = await missing(); left > 0; left--) {
    await page.goto(`/infer?project=${opened}`)
    // 足し方のボタンは「推論パッケージを足す」の中にある (推論パッケージがあると閉じている)
    const toggle = page.getByRole('button', { name: '推論パッケージを足す', exact: true })
    await expect(toggle).toBeVisible(STAGE_SHOWN)
    const fromRuns = page.getByRole('button', { name: '実験の一覧から登録', exact: true })
    if (!(await fromRuns.isVisible())) await toggle.click()
    await fromRuns.click({ timeout: 20_000 })
    const dialog = page.getByRole('dialog', { name: '実験の一覧から登録' })
    const anyway = dialog.getByRole('button', { name: / を承知の上で登録する$/ })
    await expect(anyway).toHaveCount(left, STAGE_SHOWN)
    await register(dialog, anyway.nth(0))
    await expect(page).toHaveURL(/\/infer\/bundles\/[^/]+(\?.*)?$/, { timeout: 30_000 })
    await page.goto(`/infer/chains/${opened}?project=${opened}`)
    await expect(page.getByRole('region', { name: '2 段目「傘」 (最終の答え)' })).toBeVisible(
      STAGE_SHOWN,
    )
    await expect.poll(missing, STAGE_SHOWN).toBe(left - 1)
  }
  // 段ごとの推論パッケージは, 登録した最新のものが選ばれている
  await expect(bundles).toHaveCount(2, STAGE_SHOWN)
  for (const bundle of await bundles.all()) await expect(bundle).not.toHaveValue('')
  const source = page.getByLabel(/^推論するデータ/)
  await source.fill(table.first)
  const run = page.getByRole('button', { name: '段をつないで推論する', exact: true })
  // 段をつないだ結果の段 (最終の答えを決める 2 段目「傘」) が URL の段に入った形
  const finalPart = new RegExp(`[?&]part=${encodeURIComponent('傘')}(&|$)`)
  await expect(run).toBeEnabled({ timeout: 30_000 })
  await words.look(page)
  await run.click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 120_000 })
  // 結果の画面を開くと, ML-Studio は少し後に段の欄を結果の段 (最終の答えを決める 2 段目) に合わせる.
  // 合わせ終えてから進む (合わせる前に画面を触ると, 段の替わる所と重なるため)
  await expect(page).toHaveURL(finalPart, STAGE_SHOWN)
  await showConclusion(page)
  // 結果の頭に, 最後の段の出力から決めた最終の答えのカードが出る
  await expect(page.getByRole('region', { name: '最終の答え', exact: true })).toBeVisible(
    STAGE_SHOWN,
  )
  await words.look(page)
  const firstResult = page.url()

  // 5. 問題のページの「最新の結果」に, 段をつないだ推論の結果が出る
  await page.getByRole('link', { name: '問題のページ', exact: true }).click()
  const latest = page.getByRole('region', { name: '最新の結果' })
  await expect(latest).toBeVisible(STAGE_SHOWN)
  await expect(latest.getByText('段をつないだ推論', { exact: true })).toBeVisible(STAGE_SHOWN)

  // 6. 推論するデータを替えて段をつなぎ直し, 名前の案を付けて 2 つの結果を比べる
  await page.goto(`/infer/chains/${opened}?project=${opened}`)
  await expect(page.getByLabel(/^推論するデータ/)).toHaveValue(table.first, STAGE_SHOWN)
  await page.getByLabel(/^推論するデータ/).fill(table.second)
  await expect(run).toBeEnabled({ timeout: 30_000 })
  await run.click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 120_000 })
  await expect(page).toHaveURL(finalPart, STAGE_SHOWN)
  expect(page.url()).not.toBe(firstResult)
  await showConclusion(page)
  // 結果の名前の欄は ② 調整する欄の中にある
  await openFold(page, /^調整する/)
  const rename = page.getByRole('button', { name: 'この名前にする', exact: true })
  await expect(rename).toBeVisible(STAGE_SHOWN)
  await words.look(page)
  await rename.click()
  await expect(rename).toHaveCount(0)
  await page.goto(`/infer/chains/${opened}?project=${opened}`)
  // この問題の結果は ③ 詳しく見る欄の中にある
  await openFold(page, /^詳しく見る/)
  const results = page.getByRole('region', { name: 'この問題の結果' })
  await expect(results).toBeVisible(STAGE_SHOWN)
  await words.look(page)
  // 段をつないだ結果は 2 つなので, 両方に印を付ける
  const boxes = results.getByRole('checkbox')
  await expect(boxes).toHaveCount(2, STAGE_SHOWN)
  for (const box of await boxes.all()) await box.check()
  await results.getByRole('button', { name: /^選んだ結果を比べる/ }).click()
  await expect(page.getByRole('region', { name: '何が違うか' })).toBeVisible(STAGE_SHOWN)
  await words.look(page)

  // 段に分けた問題の場面の手順の名前が, 通った画面にある
  words.expectAll(
    [
      ...stepNames(chapterOf(4)),
      ...stepNames(chapterOf(5)),
      ...stepNames(chapterOf(6), (text) => !text.includes('読み方を変える')),
    ].filter(({ name: step }) => PARTED_NAMES.includes(step)),
  )
  expect(errors).toEqual([])
})
