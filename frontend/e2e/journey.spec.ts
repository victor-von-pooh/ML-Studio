import { expect, test, type Locator, type Page } from '@playwright/test'

import {
  exportAndGo,
  problemName,
  proceedToStage,
  reachBundle,
  RED_VERDICT_NAME,
  expectResultBar,
  showConclusion,
  openResultDetails,
  STAGE_SHOWN,
  UNKNOWN_VERDICT,
  verdictCard,
  placeTrainingPython,
  openLaunchDetails,
  openSample,
  openProblemStage,
  confirmText,
  unfoldQuestions,
  expectRecipeOpened,
  openFold,
  modelDecide,
  openModelEditor,
} from './problems.ts'
import { decisionLabel, noDecisionWarning, questionTitle } from './quest.ts'
import { checkEnglish } from './english.ts'
import { chapterOf, PARTED_NAMES, ScreenWords, stepNames } from './tutorial-names.ts'
import { expectMarks } from './stage-marks.ts'

// 小さな表 (テスト用の問題の設定「解約の引き止め」) で 5 つの段階を画面で通す. 前の段階の結果 (問題に記録した学習の
// プロジェクト, 書き出したデータセット, 保存したモデルの定義, 学習の実験) を次の段階が
// ML-Studio で選んだ問題から読むことを確かめ, 段階の間で値やファイルを手でコピーしない.
// テストが決める手元の場所は無い (手元のデータは e2e/serve.sh が作り, テストが問題に入れ,
// 学習のプロジェクトは既定の場所に書き出す). 推論するデータは, 学習に使ったデータセットの
// テスト用の分割を推論の段階の画面で選ぶ

/**
 * 画面に残る英字のキーを確かめ (checkEnglish), チュートリアルの欄の名前を照らすための画面の文字を集める.
 * 英字を確かめる場面は, チュートリアルの 4 章から 6 章の手順で開く主な画面と同じなので, 同じ所で集める
 */
async function checkScreen(
  page: Page,
  words: ScreenWords,
  screen: string,
  ignore: readonly string[] = [],
): Promise<void> {
  await checkEnglish(page, screen, ignore)
  await words.look(page)
}

/**
 * 4 章から 6 章の手順の名前のうち, どの通しも通らない場面の名前と理由 (今は無い). この通しは段が 1 つの問題を
 * 問題から始める. 段に分けた問題の場面の名前 (PARTED_NAMES) は journey-chain.spec.ts が照らすので, ここでは除く
 */
const UNREACHED: Record<string, string> = {}

/**
 * 次の取り込みで画面に出る名前と, 待っている理由. チュートリアルは各アプリの main の画面に合わせて書くので,
 * ML-Studio の submodule がまだ古い間は, ここに置いて見つからなくても落とさない
 */
const WAITING: Record<string, string> = {}

/** 段階の並びで段階に移る */
async function goStage(page: Page, name: string, path: RegExp) {
  await page.getByRole('navigation', { name: '段階' }).getByRole('link', { name }).click()
  await expect(page).toHaveURL(path)
}

/**
 * ML-Studio で選んだ問題を替えて URL を直に開く (docs/DESIGN.md の「問題と段」). 一覧の応答 (5xx は各アプリが 1 回だけ再試行するので,
 * 成功した応答) を待ち, ML-Studio の欄が替えた問題になるまで待つ. 描画の完了は呼び出し側が, 応答から
 * 描かれる要素で確かめる
 */
async function openWith(page: Page, url: string, project: string, listed: RegExp) {
  const target = new URL(url, page.url())
  target.searchParams.set('project', project)
  // 対象の経路の最初の成功か, 5xx の再試行も失敗した応答を待つ (4xx などは再試行されない).
  // ok で無い応答は status を添えて落とす (一般の timeout で理由が見えなくならないため)
  const failed: string[] = []
  const loaded = page.waitForResponse((response) => {
    if (response.request().method() !== 'GET' || !listed.test(new URL(response.url()).pathname))
      return false
    if (response.ok()) return true
    failed.push(`${response.status()} ${response.url()}`)
    // 5xx は 1 回再試行される. 2 回目も失敗したら待たずに落とす
    return response.status() < 500 || failed.length >= 2
  })
  // goto が止まったときに, loaded が未処理の reject で残らないようにする
  const settled = loaded.then(
    (response) => response,
    () => null,
  )
  await page.goto(target.pathname + target.search)
  const response = await settled
  expect(response?.ok(), `一覧の応答が成功しませんでした: ${failed.join(', ')}`).toBe(true)
  await expect(page.getByRole('combobox', { name: '問題', exact: true })).toHaveValue(project)
}

/** 食い違いの文と一覧へのボタンの確認で使う段階ごとの値 (docs/DESIGN.md の「問題と段」) */
interface MismatchStage {
  /** 物の画面の URL */
  url: string
  /** 一覧の描画に使う API の経路 */
  listed: RegExp
  /** 段階の一覧の画面の経路 */
  listPath: string
  text: string
  button: string
  /** 物の画面自身に出る, 物の名前の見出し (物を読めて描かれたことの肯定) */
  heading: Locator
  /** 物の問題を選んだ一覧に出る, 物へ移る要素 (一覧の応答から描かれる). null は段階の頭が物の画面へ移す */
  own: ((page: Page) => Locator) | null
  /** 食い違う問題を選んだ一覧に出る, 一覧の応答から描かれる要素 */
  other: (page: Page, other: string) => Locator
}

/**
 * 開いた物が選んだ問題の物でないときの食い違いの文 (docs/DESIGN.md の「問題と段」) を確かめる. 食い違う問題を選んだまま
 * 直に開くと文が出て, ボタンで一覧へ移り (ML-Studio の選びは替わらない), 物の問題の一覧から物へ移ると
 * 文が出ない (一覧の要素が描かれた後に移るので, 応答の反映の前に「出ない」で通ることは無い)
 */
async function expectMismatch(page: Page, stage: MismatchStage, owner: string, other: string) {
  const select = page.getByRole('combobox', { name: '問題', exact: true })
  const notice = page.getByRole('status').filter({ hasText: stage.text })
  await openWith(page, stage.url, other, stage.listed)
  await expect(notice).toBeVisible()
  await notice.getByRole('button', { name: stage.button, exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`${stage.listPath}(\\?.*)?$`))
  // 一覧の要素が描かれてから ML-Studio の欄を確かめる (移動の直後の値で通さない)
  await expect(stage.other(page, other)).toBeVisible()
  await expect(select).toHaveValue(other)

  await openWith(page, stage.listPath, owner, stage.listed)
  // 段階の頭が選んだ問題の物の画面へ移す段階 (own が null) では, 押さずに物の画面に着く
  const entry = stage.own?.(page) ?? null
  if (entry) {
    await expect(entry).toBeVisible()
    await entry.click()
  }
  await expect(page).toHaveURL(new RegExp(`${new URL(stage.url, page.url()).pathname}(\\?.*)?$`))
  await expect(select).toHaveValue(owner)
  // 物の画面が物を読んで描かれてから, 文が出ないことを確かめる
  await expect(stage.heading).toBeVisible()
  await expect(notice).toHaveCount(0)
}

test('小さな表で 5 つの段階を通し, 前の段階の結果を次の段階が読む', async ({ page }, testInfo) => {
  // 学習を含むので長めに待つ
  test.setTimeout(300_000)
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  // チュートリアルの 4 章から 6 章の手順の名前を照らすための, 画面の文字
  const words = new ScreenWords()
  // この流れでは確認ダイアログ (window.confirm など) は出ない. 出たらエラーとして断る
  // 受けてよい確認ダイアログがあれば, allowed にその文の形を入れる. 受けた文は confirmed に残し, 1 回受けたら
  // null に戻す
  let allowed: RegExp | null = null
  const confirmed: string[] = []
  // 各段階の画面の文の句読点が「, 」から「、」に替わる途中なので, 両方の形を許可
  const overwrite = /には前に書き出したデータセットがあります[.。] ?上書きしますか。?$/
  const recipeReplace = /^今の手順を[,、] ?列の型から作った手順に置き換えて保存しますか。?$/
  page.on('dialog', (dialog) => {
    if (allowed?.test(dialog.message())) {
      // 1 回受けたら閉じる (2 回目以降は想定しない)
      allowed = null
      confirmed.push(dialog.message())
      void dialog.accept()
      return
    }
    errors.push(`想定しない確かめ: ${dialog.message()}`)
    void dialog.dismiss()
  })

  // 学習のプロジェクトは既定の場所 (~/ml-projects/<問題の名前から作ったフォルダ名>) に書き出す.
  // やり直し (CI の retries) と繰り返しでは問題の名前に番号が付くので, 別のフォルダになる

  // 1. 問題の設定: テスト用の問題をデータを入れて作って開くと ML-Studio の欄で選ばれ,
  // 書き出して次の段階へ進む
  await openProblemStage(page)
  await openSample(page, '解約の引き止め', 'churn.csv')
  await expect(page).toHaveURL(/\/problem\/problems\/[^/]+(\?.*)?$/)
  const opened = new URL(page.url()).pathname.split('/').pop()!
  const select = page.getByRole('combobox', { name: '問題', exact: true })
  await expect(select).toHaveValue(opened)
  // 開いた問題の名前 (やり直しや先に流れたテストが同じ問題を作っていると「 (2)」などが付く)
  const name = await problemName(page, opened)
  expect(name).toMatch(/^解約の引き止め( \(\d+\))?$/)
  // 段階の並びの目印 (docs/DESIGN.md の「進捗と次にすること」): 開いたばかりの問題は, 問題の設定の段階が次にする段階で, 後ろの段階は
  // 前の段階が済んでいないので「前提が不足」でなく「未着手」と薄く出る (理由の文を出さない)
  await expectMarks(page, ['none', 'waiting', 'waiting', 'waiting', 'waiting'], '問題の設定')
  // ② 調整する欄と ③ 詳しく見る欄の中の文も見るので, 2 つを開いてから確かめる
  await openFold(page, /^調整する/)
  await openFold(page, /^詳しく見る/)
  await checkScreen(page, words, '表の通し: 問題の設定の問題の画面', [name])

  await page
    .getByRole('navigation', { name: '問いの節' })
    .getByRole('button', { name: /^5\b/ })
    .click()
  await expect(page.getByText('80 行、6 列')).toBeVisible({ timeout: 20_000 })
  // データを入れて変わる答え (使える列, 目的の列, 当たりのクラス) は, 答えの候補のボタンで入れる.
  // 使える列は「入れたデータから読む」で入れた表の列が入る. 目的の列は埋まっていた答えをいったん外して欄を
  // 「選ぶ」に戻し, 当たりのクラスは別の値を確定してから, どちらも「データからの候補」のボタンで入れ直す
  const sectionAnswers = page.getByRole('main')
  await page.getByRole('button', { name: '入れたデータから読む' }).click()
  // 答えた問いは 1 行に畳まれるので, 開いてから答えを読む
  await unfoldQuestions(page)
  await expect(
    page.getByRole('textbox', { name: questionTitle('information.columns') }),
  ).toHaveValue('member_id\nplan\nmonths\ninquiries\nmonthly_fee\nchurned')
  const targetColumn = page.getByRole('combobox', {
    name: questionTitle('ml.parts.0.target.column'),
  })
  await expect(targetColumn).toHaveValue('churned')
  await targetColumn.selectOption('')
  await expect(targetColumn).toHaveValue('')
  await sectionAnswers.getByRole('button', { name: 'churned', exact: true }).click()
  await expect(
    sectionAnswers.getByRole('button', { name: 'churned (回答済み)', exact: true }),
  ).toBeVisible()
  await expect(targetColumn).toHaveValue('churned')
  const positive = page.getByRole('textbox', { name: questionTitle('ml.parts.0.positive') })
  await expect(positive).toHaveValue('yes')
  // 空の答えは確定できないので, いったん別の値を確定してから, 候補のボタンで入れ直す
  await confirmText(positive, 'no')
  await expect(sectionAnswers.getByRole('button', { name: 'yes', exact: true })).toBeEnabled()
  await sectionAnswers.getByRole('button', { name: 'yes', exact: true }).click()
  await expect(
    sectionAnswers.getByRole('button', { name: 'yes (回答済み)', exact: true }),
  ).toBeVisible()
  await expect(positive).toHaveValue('yes')
  // 小さな表なので「見直す」の確認は出るが, 直すところは無い. 主なボタン「書き出して次の段階へ」の
  // 1 回で既定の場所に書き出し, 次にする段階 (docs/DESIGN.md の「進捗と次にすること」) へ選んだ問題のまま移る
  const projectDir = await exportAndGo(page, name, 'データの分析')
  // 書き出すと目印が進む (docs/DESIGN.md の「進捗と次にすること」)
  await expectMarks(page, ['done', 'none', 'waiting', 'waiting', 'waiting'], 'データの分析')

  // 2. データの分析: ML-Studio で選んだ問題のデータがまだ無いので, 段階を開くと押さずに問題から始まり,
  // データの画面が「調整する」の欄 (前処理の手順) を開いて出る. 記録した場所へデータセットを書き出す
  await expectRecipeOpened(page)
  const sourceUrl = page.url()
  // データの名前 (読み込みの間は見出しが識別子で, データの一覧を読み直す前は開けないと出るので,
  // データの画面の書き出しの欄が出てから読む)
  const sourceHeading = page.getByRole('heading', { level: 1 })
  await expect(sourceHeading).not.toHaveText(new URL(sourceUrl).pathname.split('/').pop()!)
  const sourceName = await sourceHeading.innerText()
  const exportDataset = page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })
  await expect(
    exportDataset.getByText('書き出し先: outputs/dataset', { exact: true }),
  ).toBeVisible()
  // 種類の列 (plan) は数でないので, ML-Studio のバーの次にすることが「学習できる形にする手順を作る」になる.
  // 雛形の手順は ID の列の削除だけで, 列の型から作る手順でも同じ列を削除するので, 開いたときに押さず
  // (置き換えの確認ダイアログも出さず) に, ID の列を削除し, 種類の列を one_hot にして標準化する手順を
  // 作って保存する. 手順と学習に使う列 (数の 3 列と plan の 3 つの値) が出て, 数値でない列の案内が
  // 消えたことを確かめる. レシピの手順の一覧と学習に使う列は「詳しく見る」の欄にあるので, 欄を開く
  const encodeHint = page.getByText('plan は数値ではありません', { exact: false })
  await expect(
    page.getByText(/^学習に使う列を学習できる形にする手順を作って保存しました/),
  ).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText('手順 (3)', { exact: true })).toBeVisible()
  await openFold(page, /^詳しく見る/)
  // ML-Fathom は手順を日本語の名前で出し, 関数名 (one_hot) を title に置く
  await expect(
    page
      .getByRole('list', { name: 'レシピの手順' })
      .getByText('ワンホットエンコード', { exact: true }),
  ).toHaveAttribute('title', 'one_hot')
  await expect(page.getByText('学習に使う列: 6')).toBeVisible()
  await expect(encodeHint).toHaveCount(0)
  await checkScreen(page, words, '表の通し: データの分析のデータの画面', [name, sourceName])

  // 前提が不足段階 (docs/DESIGN.md の「進捗と次にすること」): データセットを書き出す前にモデルの作成・選定の段階を開くと,
  // データの分析の段階へ戻る文とボタンが出て, 押すとデータの分析の段階が選んだ問題のまま開く.
  // 問題のデータは既にあるので, 戻っても自動では始め直さず, 一覧に始めたデータが出る
  await goStage(page, 'モデルの作成・選定', /\/model(\?.*)?$/)
  const blockedModel = page.getByRole('region', { name: '前提が不足' })
  await expect(blockedModel.getByRole('status')).toContainText('データセット', STAGE_SHOWN)
  await blockedModel.getByRole('button', { name: 'データの分析の段階へ戻る', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/data\\?project=${opened}$`))
  await expect(select).toHaveValue(opened)
  await expect(
    page.getByRole('region', { name: '選んだ問題', exact: true }).getByText(name, { exact: true }),
  ).toBeVisible(STAGE_SHOWN)
  await expect(page.getByRole('link', { name: sourceName, exact: true })).toBeVisible(STAGE_SHOWN)
  // ML-Studio のバーの次にすること (docs/DESIGN.md の「進捗と次にすること」) は, このデータの書き出しを指す. ボタンを押すと,
  // このデータの画面が「調整する」の欄を開いて出る
  await page
    .getByRole('region', { name: '次にすること', exact: true })
    .getByRole('link', { name: '学習のプロジェクトへ書き出す', exact: true })
    .click()
  await expect(page).toHaveURL(
    new RegExp(`${new URL(sourceUrl).pathname}\\?(.*&)?tab=recipe(&.*)?$`),
  )
  await expectRecipeOpened(page)
  await exportDataset
    .getByRole('button', { name: '学習のプロジェクトへ書き出す', exact: true })
    .click()
  await expect(exportDataset.getByRole('status')).toContainText(
    '学習のプロジェクトへ書き出しました',
    {
      timeout: 30_000,
    },
  )

  await expectMarks(page, ['done', 'done', 'none', 'waiting', 'waiting'], 'モデルの作成・選定')
  // データの分析の段階にいる間の次にすることは, 次の段階の操作なので段階の名前を前に出す (docs/DESIGN.md の「進捗と次にすること」)
  await expect(page.getByTestId('next-step-title')).toHaveText(
    'モデルの作成・選定の段階で、入力と出力を作る',
  )
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${opened}$`))

  // 3. モデルの作成・選定: 定義をまだ保存していないので, 「データセットと学習のプロジェクト」が
  // 開いた状態で始まる. 選んだ問題の記録からデータセットと保存先が入り, 入力と出力を作って
  // 学習のプロジェクトに保存する
  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(
    project
      .getByRole('region', { name: '選んだ問題', exact: true })
      .getByText(name, { exact: true }),
  ).toBeVisible()
  await expect(project.getByLabel('データセットのフォルダ')).toHaveValue(
    `${projectDir}/outputs/dataset`,
    { timeout: 20_000 },
  )
  // 表の分類なので, 役割に合う雛形として全結合の 2 層の例 mlp が開き, 部品の一覧は畳まれる.
  // 開いてから入力と出力を作る (先に押すと白紙の決まりで head だけが置かれるため)
  await expect(project.getByText(/役割に合う雛形 mlp を開きました/)).toBeVisible({
    timeout: 20_000,
  })
  await expect(project.getByText(/部品の一覧は畳みました/)).toBeVisible()
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  await expect(
    project.getByRole('region', { name: 'データセットから入力と出力を作る' }).getByRole('status'),
  ).toContainText('データセットから入れました', { timeout: 20_000 })
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  await expect(
    saving
      .getByRole('group', { name: '保存先' })
      .getByText('保存先: 学習のプロジェクトの models/model.yaml', { exact: true }),
  ).toBeVisible()
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  await expect(modelDecide(page).getByText('エラー 0 件')).toBeVisible({ timeout: 20_000 })
  await expectMarks(page, ['done', 'done', 'done', 'none', 'waiting'], '学習・評価')
  await checkScreen(page, words, '表の通し: モデルの作成・選定の画面', [name])
  placeTrainingPython(projectDir)
  await project.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/train\\?project=${opened}$`))

  // 4. 学習・評価: ML-Studio で選んだ問題が記録した学習のプロジェクトを登録し, 1 エポックだけ学習する
  // 段階を開くと, 選んだ問題が記録した学習のプロジェクトを押さずに登録し, 学習を起動する画面へ直接移る.
  // プロジェクトの名前は登録した場所のディレクトリの名前
  await expect(page).toHaveURL(/\/train\/projects\/[^/?]+\/launch(\?.*)?$/, { timeout: 30_000 })
  const launched = new URL(page.url())
  const trainUrl = `${launched.origin}${launched.pathname.replace(/\/launch$/, '')}${launched.search}`
  const trainName = projectDir.split('/').pop()!
  // 登録した後に段階の並びから開き直すと, そのプロジェクトの画面に着く
  await page
    .getByRole('navigation', { name: '段階' })
    .getByRole('link', { name: /^学習・評価/ })
    .click()
  await expect(page).toHaveURL(trainUrl, { timeout: 30_000 })
  await expect(page.getByRole('heading', { level: 1, name: trainName, exact: true })).toBeVisible()
  // ③ 詳しく見る欄の中の文も見るので, 開いてから確かめる
  await openFold(page, /^詳しく見る/)
  await checkScreen(page, words, '表の通し: 学習・評価のプロジェクトの画面', [name, trainName])
  // プロジェクトの画面から学習を起動する画面へは, 次にすることのバーのボタンで移る
  await page
    .getByRole('region', { name: '次にすること', exact: true })
    .getByRole('link', { name: '学習を開始', exact: true })
    .click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/launch(\?.*)?$/)
  await openLaunchDetails(page)
  const epochs = page.getByLabel('エポック数')
  await epochs.fill('1')
  await epochs.press('Enter')
  await checkScreen(page, words, '表の通し: 学習・評価の学習を起動する画面', [name, trainName])
  await page.getByRole('button', { name: '学習を開始' }).click()
  await expect(page).toHaveURL(/\/train\/jobs\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  // 学習の間は学習・評価の段階が「実行中」と出る (docs/DESIGN.md の「進捗と次にすること」)
  await expect(
    page
      .getByRole('navigation', { name: '段階' })
      .getByRole('link', { name: '学習・評価 (実行中)', exact: true }),
  ).toBeVisible()
  // ジョブの画面は, 学習の後に評価と推論パッケージを書き出してから状態の目印を「完了」にする
  // (書き出しの間は「終了処理中」). 目印は「状態: 完了」などの名前で選ぶ. 失敗か中断で
  // 止まったら, ジョブの画面の文を付けてすぐ落とす
  const main = page.getByRole('main')
  const settled = main.getByRole('img', { name: /^状態: (完了|失敗|中断)$/ })
  await expect(settled).toBeVisible({ timeout: 180_000 })
  expect(await settled.getAttribute('aria-label'), await main.innerText()).toBe('状態: 完了')
  // 学習が終わると学習・評価の段階が「済み」になり, 次にする段階が推論に移る. 実験の詳細の案内の
  // ボタン (実験の詳細) で推論の段階が選んだ問題のまま開く
  await expectMarks(page, ['done', 'done', 'done', 'done', 'none'], '推論')
  // ③ 詳しく見る欄の中の文も見るので, 開いてから確かめる
  await openFold(page, /^詳しく見る/)
  await checkScreen(page, words, '表の通し: 学習・評価のジョブの画面', [name, trainName])
  await main.getByRole('link', { name: '実験を開く', exact: true }).click()
  await expect(page).toHaveURL(/\/train\/projects\/[^/]+\/runs\//)
  // 完了した実験の画面に判定のカードが出る (docs/DESIGN.md の「判定」). 色は小さなデータで変わるので見出しが 4 つの
  // どれかであることだけを確かめ, 書き出した骨組みは判定に使う数を書くので灰でないことを確かめる
  const verdict = verdictCard(page)
  await expect(verdict).toBeVisible(STAGE_SHOWN)
  await expect(verdict.getByRole('heading', { name: UNKNOWN_VERDICT })).toHaveCount(0)
  await checkScreen(page, words, '表の通し: 学習・評価の実験の画面', [name, trainName])
  // 実験が 1 件以上ある実験の一覧には, 表の左端に「学習の評価」の列が出る (チュートリアルの 4 章). 見たら実験の画面に戻る
  const runUrl = page.url()
  await page.goto(trainUrl)
  await expect(page.getByRole('columnheader', { name: '学習の評価', exact: true })).toBeVisible(
    STAGE_SHOWN,
  )
  await words.look(page)
  await page.goto(runUrl)
  await expect(verdict).toBeVisible(STAGE_SHOWN)
  // バーの次にすることは, 開くと登録する推論パッケージの画面の「推論する」(実験が赤なら, 登録を
  // 判定を見て決めるので「実験の一覧から登録」)
  const red = await verdict.getByRole('heading', { name: RED_VERDICT_NAME }).isVisible()
  await expect(
    page
      .getByRole('region', { name: '次にすること', exact: true })
      .getByRole('link', { name: red ? '実験の一覧から登録' : '推論する', exact: true }),
  ).toBeVisible(STAGE_SHOWN)
  await proceedToStage(page, '推論')
  await expect(page).toHaveURL(new RegExp(`/infer\\?project=${opened}$`))

  // 5. 推論: 段階を開くと, 学習した実験の推論パッケージを押さずに登録してその画面へ移り, 推論する
  // データには学習に使ったデータセットのテスト用の分割が選ばれている (場所は推論の段階が推論
  // パッケージの実験から見つける). 赤の実験しか無ければ, 「実験の一覧から登録」で承知の上で
  // 登録してから分割を選ぶ
  const { bundleName, automatic } = await reachBundle(page, name)
  // 自動で登録するのは, 実験が赤でないときだけ
  expect(automatic).toBe(!red)
  const bundleUrl = page.url()
  // 選んだ問題の実験から登録した推論パッケージは登録と同時にその問題につながる
  await expect(
    page.getByText(`選んだ問題「${name}」につなぎました。`, { exact: false }),
  ).toBeVisible({
    timeout: 20_000,
  })
  const splitChoice = page.getByRole('radio', { name: '元のデータセットのテスト用の分割' })
  if (automatic) await expect(splitChoice).toBeChecked(STAGE_SHOWN)
  else await splitChoice.check()
  const split = page.getByRole('region', { name: 'テスト用の分割' })
  // 場所はホームの下を ~ にした短い形で出るので, 全体のパスを持つ title で確かめる
  await expect(split.getByTitle(`${projectDir}/outputs/dataset`, { exact: true })).toBeVisible()
  await checkScreen(page, words, '表の通し: 推論の推論パッケージの画面', [name, bundleName])
  await page.getByRole('button', { name: '推論する', exact: true }).click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 60_000 })
  await expect(page.getByRole('link', { name: 'CSV' })).toBeVisible()
  await checkScreen(page, words, '表の通し: 推論の結果の画面', [name, bundleName])
  // 小さなデータの学習の結果が赤なら結論が止まるので, 判定の見出しを確かめてから承知の上で出す
  await showConclusion(page)
  // 分類の結果の内訳と表は ③ 詳しく見る欄の「詳しく」, 決め直しは ② 調整する欄 (開いてから確認)
  await openResultDetails(page)
  // 結果の入力が, 推論パッケージの実験が指すデータセットのテスト用の分割であること (③ の補足の欄にある)
  await expect(
    page.getByTitle(`元のデータセットのテスト用の分割 (${projectDir}/outputs/dataset の test)`, {
      exact: true,
    }),
  ).toBeVisible()
  // 予測の値と意思決定の表示 (画面に出る結論): テスト用の分割の 12 行が全て予測され, クラスごとの
  // 件数の結論 (件数の多い順で, 片方のクラスだけのこともある), 損得から対象を選んだ件数の文 (0 件も
  // ありうる), 予測と判断の表の行が出る. 件数は学習の結果で変わるので形と合計で確かめ, 対象の件数は
  // 表の action 列の true の数と突き合わせる
  const shown = { timeout: 20_000 }
  await expect(page.getByText(/^12 件のうち 12 件を予測。$/)).toBeVisible(shown)
  const breakdown = page.getByText(/^(?:(?:no|yes) \d+ 件 \(\d+\.\d %\)(?:、)?){1,2}。$/)
  await expect(breakdown).toBeVisible(shown)
  const classCounts = [...(await breakdown.innerText()).matchAll(/ (\d+) 件/g)].map((m) =>
    Number(m[1]),
  )
  expect(classCounts.reduce((sum, n) => sum + n, 0)).toBe(12)
  const chosenText = page.getByText(
    /見込みの得が正の行を上限まで選ぶと、12 件のうち \d+ 件 \(費用の合計 [\d,]+\)/,
  )
  await expect(chosenText).toBeVisible(shown)
  const chosen = Number(/12 件のうち (\d+) 件 \(費用/.exec(await chosenText.innerText())![1])
  const predictions = page.getByRole('table', { name: '予測と判断の表', exact: true })
  await expect(predictions.getByRole('columnheader', { name: '予測', exact: true })).toBeVisible(
    shown,
  )
  await expect(predictions.getByRole('columnheader', { name: '判断', exact: true })).toBeVisible()
  // 前処理で落ちた会員の ID の列が戻っている
  await expect(
    predictions.getByRole('columnheader', { name: 'member_id', exact: true }),
  ).toBeVisible()
  await expect(predictions.getByRole('row')).toHaveCount(13)
  const actionAt = (await predictions.getByRole('columnheader').allInnerTexts()).indexOf('行動')
  expect(actionAt).toBeGreaterThanOrEqual(0)
  const acted = await predictions.evaluate(
    (table, at) =>
      [...table.querySelectorAll('tr')].filter(
        (row) => row.querySelectorAll('td')[at]?.textContent?.trim() === 'true',
      ).length,
    actionAt,
  )
  expect(acted).toBe(chosen)
  await checkScreen(page, words, '表の通し: 推論の結果の画面の詳しく', [name, bundleName])

  // 結論の画面: 一文の結論と根拠のカードが出る. 「前提を変えて試す」のスライダーで人数の上限を 0 に
  // すると結論の文が替わり (選ぶ件数が 0 でなければ), 問題はまだ変わらない. 「この値を問題に反映する」で
  // 問題の設定の値が変わる. 「1 枚に書き出す」で開いたタブに根拠と前提が入る (結果が当てにならないときは, 結論の文は無い)
  const conclusionCard = page.getByRole('region', { name: '結論', exact: true })
  await expect(conclusionCard).toContainText(`12 人のうち ${chosen} 人`)
  // 理由は, 理由の欄か, 結果が失敗のときは結論のカードの中に出る (失敗のときは欄が無い)
  await expect(
    page
      .getByRole('region', {
        name: /^(なぜ当てにできないか|なぜ判定できないか|差がはっきりしない理由|当てにできる理由)$/,
      })
      .or(conclusionCard.getByRole('heading', { name: 'この結論は当てにできません', exact: true })),
  ).toBeVisible()
  // 「前提を変えて試す」は ② 調整する欄の中 (openResultDetails で開いてある)
  const trial = page.getByRole('region', { name: '前提を変えて試す' })
  await trial.getByRole('slider', { name: '引き止めの連絡をする人数の上限' }).fill('0')
  await expect(conclusionCard).toContainText(
    '前提を変えて試した結論。試しただけで、問題の設定はまだ変えていない。',
    shown,
  )
  await expect(conclusionCard).toContainText('12 人のうち 0 人')
  type SavedDecision = Record<string, unknown> & { budget?: number }
  const savedDecision = async () => {
    const response = await page.request.get(`/api/problem/problems/${opened}`)
    const problem = (await response.json()) as {
      questions: { id: string; value: SavedDecision | null }[]
    }
    return problem.questions.find((question) => question.id === 'action.decision')?.value ?? null
  }
  const before = await savedDecision()
  expect(before).not.toBeNull()
  expect(before?.budget).not.toBe(0)
  // 小さなデータの結果の判定は, 学習の結果で当てにならない (赤) か, 差がはっきりしない (黄) か判定できない (灰) かが変わる
  const shaky =
    (await page.locator('[data-verdict]').first().getAttribute('data-verdict')) === 'unreliable'
  const sheetTab = page.waitForEvent('popup')
  await page.getByRole('button', { name: '1 枚に書き出す', exact: true }).click()
  const sheet = await sheetTab
  const unreliableNote = sheet.getByText('この結果は当てにならないため、結論の文は書かない。')
  if (shaky) {
    // 当てにならない結果の 1 枚は, 結論の文を書かず, 赤のラベルと根拠だけを書く
    await expect(sheet.locator('[data-verdict]')).toHaveClass(/red/)
    await expect(sheet.locator('[data-conclusion]')).toHaveCount(0)
    await expect(unreliableNote).toBeVisible()
  } else {
    await expect(sheet.locator('[data-verdict]')).not.toHaveClass(/red/)
    await expect(unreliableNote).toHaveCount(0)
  }
  await expect(sheet.getByRole('region', { name: '根拠' })).toBeVisible()
  await expect(sheet.getByRole('region', { name: '前提' })).toContainText(
    '引き止めの連絡をする人数の上限',
  )
  await sheet.close()
  // 値を動かした後にだけ出る「この値を問題に反映する」を, チュートリアルの名前を照らすために集める
  await words.look(page)
  try {
    await trial.getByRole('button', { name: 'この値を問題に反映する', exact: true }).click()
    await page
      .getByRole('dialog', { name: 'この値を問題に反映する' })
      .getByRole('button', { name: '書き換える', exact: true })
      .click()
    await expect(page.getByText(/^問題に反映した。/)).toBeVisible(shown)
    expect((await savedDecision())?.budget).toBe(0)
  } finally {
    // 問題が変わると後ろの段階が古くなるので, 途中で失敗しても元の値に戻す
    const restored = await page.request.put(`/api/problem/problems/${opened}/answers`, {
      data: { id: 'action.decision', value: before },
    })
    expect(restored.ok()).toBe(true)
  }
  await page.reload()
  await expect(select).toHaveValue(opened)
  await expectMarks(page, ['done', 'done', 'done', 'done', 'done'], null)
  // 推論の段階は済みのまま, バーは「全ての段階が済みました」ではなく, この結果を見る案内を出す
  await expectResultBar(page)

  // 6. 推論パッケージの一覧: ML-Studio で選んだ問題で絞った一覧に, 登録したパッケージが出る. ML-Studio の欄で
  // 選んでいない形にすると絞りが外れ, 選んだ問題に戻すと絞った一覧に戻る.
  // ML-Studio の欄を替えても推論の段階に留まる
  await goStage(page, '推論', /\/infer(\?.*)?$/)
  const bundles = page.getByRole('list', { name: '登録した推論パッケージ', exact: true })
  const bundleLink = bundles.getByRole('link', { name: bundleName, exact: true })
  const showAll = page.getByRole('checkbox', {
    name: `全ての推論パッケージを出す (出さなければ、選んだ問題「${name}」の推論パッケージだけ)`,
    exact: true,
  })
  // 推論パッケージの一覧は, 保存場所に溜まった問題と推論パッケージの数で読み込みに数秒かかる
  await expect(showAll).not.toBeChecked(STAGE_SHOWN)
  await expect(bundleLink).toBeVisible()
  await expect(bundles.getByRole('listitem')).toHaveCount(1)
  await checkScreen(page, words, '表の通し: 推論の推論パッケージの一覧', [name, bundleName])
  await select.selectOption({ label: '-' })
  await expect(page).toHaveURL(/\/infer(\?.*)?$/)
  await expect(showAll).toHaveCount(0)
  await expect(bundleLink).toBeVisible()
  await select.selectOption(opened)
  await expect(page).toHaveURL(/\/infer(\?.*)?$/)
  await expect(showAll).not.toBeChecked(STAGE_SHOWN)
  await expect(bundleLink).toBeVisible()

  // 推論パッケージの一覧にいるときは, バーのボタンが結果の画面 (結論の画面) を開く.
  // 判定が赤なら, ボタンは「当てにならない結果を確認する」になる
  await page
    .getByRole('region', { name: '次にすること', exact: true })
    .getByRole('link', {
      name: shaky ? '当てにならない結果を確認する' : '結論を見る',
      exact: true,
    })
    .click()
  await expect(page).toHaveURL(/\/infer\/results\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  await expect(page.getByRole('link', { name: 'CSV', exact: true })).toBeVisible(shown)

  // 絞りが効くこと: 2 つ目の問題を作ると ML-Studio の欄がその問題を採り, 一覧から登録した推論パッケージが
  // 消えて「選んだ問題の推論パッケージはまだ無い」の文が出る. 元の問題に戻すとパッケージが出る.
  // 名前はやり直しと繰り返しごとに分ける (ML-Studio の保存場所は起動のときに 1 度だけ消すため)
  // 問題の設定の段階は選んだ問題を開く. 開き終えてから選びを外して一覧に戻る
  // (開く途中で外すと, 開いた問題を ML-Studio の欄が採り直すため)
  await goStage(page, '問題の設定', new RegExp(`/problem/problems/${opened}(\\?.*)?$`))
  await expect(page.getByRole('heading', { name, exact: true })).toBeVisible()
  await select.selectOption({ label: '-' })
  await expect(page).toHaveURL(/\/problem(\?.*)?$/)
  const otherName = `パッケージの無い問題 ${testInfo.repeatEachIndex}-${testInfo.retry}`
  await page.getByLabel(/^問題の名前/).fill(otherName)
  await page.getByRole('button', { name: '作る', exact: true }).click()
  await expect(page).toHaveURL(/\/problem\/problems\/[^/]+(\?.*)?$/)
  await expect(page.getByRole('heading', { name: otherName })).toBeVisible()
  const other = new URL(page.url()).pathname.split('/').pop()!
  expect(other).not.toBe(opened)
  await expect(select).toHaveValue(other)
  await goStage(page, '推論', /\/infer(\?.*)?$/)
  await expect(
    page.getByRole('checkbox', {
      name: `全ての推論パッケージを出す (出さなければ、選んだ問題「${otherName}」の推論パッケージだけ)`,
      exact: true,
    }),
  ).not.toBeChecked()
  await expect(
    page.getByText(
      /^選んだ問題の推論パッケージはまだ無い。\s*ほかの問題の分は「全ての推論パッケージを出す」で出る。$/,
    ),
  ).toBeVisible()
  await expect(bundles).toHaveCount(0)
  await expect(bundleLink).toHaveCount(0)

  // 開いている物と選んだ問題の食い違い (docs/DESIGN.md の「問題と段」): 元の問題で作ったデータ, 学習のプロジェクト, 推論パッケージの
  // URL を, ML-Studio で 2 つ目の問題を選んだまま直に開くと, 各段階が食い違いの文と一覧へのボタンを出す
  await expectMismatch(
    page,
    {
      url: sourceUrl,
      listed: /^\/api\/data\/sources$/,
      listPath: '/data',
      text: '開いているデータは選んだ問題のものではありません',
      button: 'データの一覧へ',
      heading: page.getByRole('heading', { level: 1, name: sourceName, exact: true }),
      own: (p) => p.locator(`a[href*="/sources/${new URL(sourceUrl).pathname.split('/').pop()}"]`),
      other: (p) => p.getByText('選んだ問題から始めたデータはまだありません', { exact: false }),
    },
    opened,
    other,
  )
  await expectMismatch(
    page,
    {
      url: trainUrl,
      listed: new RegExp(`^/api/train/problems/(${opened}|${other})/project$`),
      listPath: '/train',
      text: '開いている学習のプロジェクトは選んだ問題のものではありません',
      button: 'プロジェクトの画面へ',
      heading: page.getByRole('heading', { level: 1, name: trainName, exact: true }),
      // 学習・評価の段階の頭は, 選んだ問題のプロジェクトの画面へ移す
      own: null,
      other: (p, id) => p.getByText(id, { exact: true }),
    },
    opened,
    other,
  )
  await expectMismatch(
    page,
    {
      url: bundleUrl,
      listed: /^\/api\/infer\/bundles$/,
      listPath: '/infer',
      text: '開いている推論パッケージは、選んだ問題のものではありません。',
      button: '推論パッケージの一覧へ',
      heading: page.getByRole('heading', { level: 1, name: bundleName, exact: true }),
      own: (p) =>
        p
          .getByRole('list', { name: '登録した推論パッケージ', exact: true })
          .getByRole('link', { name: bundleName, exact: true }),
      other: (p) => p.getByText('選んだ問題の推論パッケージはまだ無い', { exact: false }),
    },
    opened,
    other,
  )

  // ML-Studio の欄を 2 つ目の問題に戻し, 次の確認に進む
  await select.selectOption(other)
  await expect(select).toHaveValue(other)

  // 前提が不足段階 (docs/DESIGN.md の「進捗と次にすること」): 仕上がっていないこの問題では, 後ろの段階は段階の並びで未着手と出るが,
  // 段階を開くと前提が不足と出て, データの分析の段階のボタンが問題の設定の段階へ選んだ問題のまま戻る
  await expectMarks(page, ['none', 'waiting', 'waiting', 'waiting', 'waiting'], '問題の設定')
  await goStage(page, 'データの分析', /\/data(\?.*)?$/)
  await page.getByRole('button', { name: '問題の設定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/problem(/problems/${other})?\\?project=${other}$`))
  await expect(select).toHaveValue(other)

  // 学習が要るテスト用の問題 (学習のプロジェクトも実験も無い) では, 推論の段階のボタンが学習・評価の
  // 段階へ, 学習・評価の段階のボタンが問題の設定の段階へ, 選んだ問題のまま戻る
  await goStage(page, '問題の設定', /\/problem(\/problems\/[^/]+)?(\?.*)?$/)
  await expect(page.getByRole('heading', { name: otherName })).toBeVisible()
  await select.selectOption({ label: '-' })
  await expect(page).toHaveURL(/\/problem(\?.*)?$/)
  await openSample(page, '解約の引き止め', 'churn.csv')
  await expect(page).toHaveURL(/\/problem\/problems\/[^/]+(\?.*)?$/)
  const freshId = new URL(page.url()).pathname.split('/').pop()!
  expect(freshId).not.toBe(opened)
  await expect(select).toHaveValue(freshId)
  await goStage(page, '推論', /\/infer(\?.*)?$/)
  await expect(select).toHaveValue(freshId)
  await expectMarks(page, ['none', 'waiting', 'waiting', 'waiting', 'waiting'], '問題の設定')
  await page.getByRole('button', { name: '学習・評価の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/train\\?project=${freshId}$`))
  await page.getByRole('button', { name: '問題の設定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/problem(/problems/${freshId})?\\?project=${freshId}$`))
  await expect(select).toHaveValue(freshId)
  await goStage(page, '推論', /\/infer(\?.*)?$/)
  await select.selectOption(opened)
  await expect(page).toHaveURL(/\/infer(\?.*)?$/)
  await expect(showAll).not.toBeChecked(STAGE_SHOWN)
  await expect(bundleLink).toBeVisible()
  await expect(bundles.getByRole('listitem')).toHaveCount(1)

  // 実験の後にモデルの定義を保存し直すと, 実験が写したモデルの定義と変わるので, 学習・評価の段階が
  // 古いと出る (データセットと問題の答えは変わらないので他の段階はそのまま). 定義を元に戻して
  // 保存し直すと, 学習・評価の段階が「済み」に戻る (同じ入力と出力から組むと同じ定義が書かれることに頼る.
  // 保存し直しの応答を反映してから確かめる).
  // 画面は段階を移ると作り直され, 選んだ問題に記録した定義 (前に保存した物) を開くので, 開いたと
  // 出るのを待ってから「新規」で白紙にし, 入力と出力を作るところから組む
  const saveModel = async (extraPart: boolean) => {
    await goStage(page, 'モデルの作成・選定', /\/model(\?.*)?$/)
    await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
    // 知らせの場所はホームの下を ~ にした短い形なので, 全体のパスは title で確かめる
    await expect(
      page
        .getByTitle(`${projectDir}/models/model.yaml`, { exact: true })
        .filter({ hasText: 'この問題に記録した定義を開きました' }),
    ).toBeVisible({ timeout: 20_000 })
    // 「新規」と部品の一覧は ② 調整する欄の中にある. 段階を移ると欄はたたんだ形に戻る
    await openModelEditor(page)
    await page.getByRole('button', { name: '新規', exact: true }).click()
    const openProject = async () => {
      await page
        .getByRole('button', { name: 'データセットと学習のプロジェクト', exact: true })
        .click()
      return page.getByRole('dialog', { name: 'データセットと学習のプロジェクト', exact: true })
    }
    let dialog = await openProject()
    await expect(dialog.getByLabel('データセットのフォルダ')).toHaveValue(
      `${projectDir}/outputs/dataset`,
      { timeout: 20_000 },
    )
    // 保存先に定義があるので雛形は開かずに勧める. 学習した定義と同じ mlp から組むため開く
    await dialog.getByRole('button', { name: '雛形 mlp を開く', exact: true }).click()
    await expect(dialog.getByText(/役割に合う雛形 mlp を開きました/)).toBeVisible({
      timeout: 20_000,
    })
    await dialog.getByRole('button', { name: '入力と出力を作る' }).click()
    await expect(
      dialog.getByRole('region', { name: 'データセットから入力と出力を作る' }).getByRole('status'),
    ).toContainText('データセットから入れました', { timeout: 20_000 })
    if (extraPart) {
      // 部品を 1 つ足して, 保存する定義を変える
      await dialog.getByRole('button', { name: '閉じる' }).click()
      // 雛形を開いたので畳まれた部品の一覧を, 1 回の操作で開く
      await page.getByRole('button', { name: '部品の一覧を開く', exact: true }).click()
      await page.getByPlaceholder('部品を探す').fill('nn.ReLU')
      await page
        .getByRole('button', { name: /^nn\.ReLU/ })
        .first()
        .click()
      await expect(page.locator('[data-id="relu1"]')).toBeVisible()
      dialog = await openProject()
    }
    const region = dialog.getByRole('region', { name: '学習のプロジェクトに保存' })
    await region.getByRole('button', { name: 'この場所に保存' }).click()
    await expect(region.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
    await dialog.getByRole('button', { name: '閉じる' }).click()
  }
  await saveModel(true)
  await expectMarks(page, ['done', 'done', 'done', 'stale', 'done'], '学習・評価')
  await saveModel(false)
  await expectMarks(page, ['done', 'done', 'done', 'done', 'done'], null)

  // 前の段階を直すと, 結果が変わる段階だけが古いと出る (docs/DESIGN.md の「進捗と次にすること」). 問題の設定の段階で
  // 答え (何に困っていますか) を直すと, 全ての答えを比べる問題の設定の段階だけが古いと出る. この答えは
  // データセットに効かないので, データの分析の段階と, 比べる物 (データセット, モデルの定義) が変わらない
  // 後ろの段階はそのまま
  await goStage(page, '問題の設定', new RegExp(`/problem/problems/${opened}(\\?.*)?$`))
  await page
    .getByRole('navigation', { name: '問いの節' })
    .getByRole('button', { name: /^1\b/ })
    .click()
  const pain = page.getByRole('textbox', { name: questionTitle('issue.pain') })
  await confirmText(pain, '会員が減っている (言い換え)')
  await expectMarks(page, ['stale', 'done', 'done', 'done', 'done'], '問題の設定')

  // 中身が同じデータセットを書き出し直しても, 作り直しても同じ物ができるので, データの分析の段階と,
  // それから作ったモデルの定義と実験は「済み」のまま
  // 開いたときの URL は前処理を指すので, 欄を押さずに書き出し直す
  await page.goto(sourceUrl)
  await expectRecipeOpened(page)
  const again = page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })
  // 書き出し直すときの上書きの確認は, ブラウザの確認でなく画面のダイアログで聞く
  const overwriteDataset = async () => {
    await again.getByRole('button', { name: '学習のプロジェクトへ書き出す', exact: true }).click()
    await page
      .getByRole('dialog', { name: '学習のプロジェクトへ書き出す' })
      .getByRole('button', { name: '上書きして書き出す', exact: true })
      .click()
    await expect(again.getByRole('status')).toContainText('学習のプロジェクトへ書き出しました', {
      timeout: 30_000,
    })
  }
  await overwriteDataset()
  await expectMarks(page, ['stale', 'done', 'done', 'done', 'done'], '問題の設定')

  // 中身が変わるデータセットを書き出し直すと, それで学習した実験が古いと出る (docs/DESIGN.md の「進捗と次にすること」). 前処理の手順から
  // 標準化を外す. 手順を保存すると, 書き出したデータセットが今の手順と合わないので, データの分析の段階が
  // 古いと出る. 書き出すとデータの分析の段階は「済み」に戻り, 学習・評価の段階が古いと出る. 学習に使う列の
  // 数は 6 のままで入力と出力に関わる値が変わらないので, モデルの作成・選定の段階は「済み」のまま (docs/DESIGN.md の「進捗と次にすること」).
  // 開き直した画面では「詳しく見る」の欄がたたまれているので, レシピの手順の一覧を見るために開く
  await openFold(page, /^詳しく見る/)
  const steps = page.getByRole('list', { name: 'レシピの手順' })
  await expect(steps.getByText('標準化', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '手順 3 を消す', exact: true }).click()
  await expect(steps.getByText('標準化', { exact: true })).toHaveCount(0)
  await page.getByRole('button', { name: 'レシピを保存', exact: true }).click()
  await expectMarks(page, ['stale', 'stale', 'done', 'done', 'done'], '問題の設定')
  await overwriteDataset()
  // ブラウザの確認ダイアログは出ない. モデルの上書きは保存のボタンの上の注意で知らせ, データセットの上書きは
  // 画面のダイアログで聞く. 手順は開いたときに自動で作られ, 置き換えて失う内容が無いので, 置き換えの確認
  // ダイアログも出ない
  expect(confirmed.filter((message) => recipeReplace.test(message))).toHaveLength(0)
  expect(confirmed.filter((message) => overwrite.test(message))).toHaveLength(0)
  expect(confirmed).toHaveLength(0)
  await expectMarks(page, ['stale', 'done', 'done', 'stale', 'done'], '問題の設定')

  // 推論パッケージを作った後に問題の設定を替えてパッケージとずれると, 推論の段階が古いと出る (docs/DESIGN.md の「進捗と次にすること」). 推論の段階は
  // 問題につないだパッケージだけを今の問題と比べる (登録のときにつないである. つないだだけでは
  // ずれず, 推論の段階は「済み」のまま). ずれは目的の列を替えて作る. 問題の設定の確認が
  // エラーにして「前提が不足」にならないよう, 先に意思決定を「しない」にし (対象を選ぶ意思決定は
  // 2 クラスの分類だけ), 予測の時点で分かっている列から新しい目的の列を外す

  await goStage(page, '問題の設定', new RegExp(`/problem/problems/${opened}(\\?.*)?$`))
  const sections = page.getByRole('navigation', { name: '問いの節' })
  const answers = page.getByRole('main')
  // 意思決定の欄 (型の選びと保存のボタンを囲む要素)
  const decision = page.locator('[id="q-action.decision"]')
  await sections.getByRole('button', { name: /^7\b/ }).click()
  await decision.selectOption({ label: decisionLabel('none') })
  await decision.locator('..').getByRole('button', { name: '保存', exact: true }).click()
  // 注意は ③ 詳しく見る欄の「注意と参考」に出る
  await openFold(page, /^詳しく見る/)
  await expect(
    page.getByRole('region', { name: '注意と参考' }).getByText(noDecisionWarning(), {
      exact: false,
    }),
  ).toBeVisible()
  // 意思決定はデータセットに効かないので, データの分析の段階は「済み」のまま. 学習・評価の段階は
  // 前の書き出しで古いまま. パッケージは今の問題と合っているので推論の段階は「済み」
  await expectMarks(page, ['stale', 'done', 'done', 'stale', 'done'], '問題の設定')
  await sections.getByRole('button', { name: /^6\b/ }).click()
  const known = page
    .getByRole('group', { name: '予測の時点で分かっている列はどれですか' })
    .getByRole('checkbox', { name: 'plan', exact: true })
  await expect(known).toBeChecked()
  await known.click()
  await expect(known).not.toBeChecked()
  // 列の役割はデータセットに効くので, データの分析の段階が古いと出る
  await expectMarks(page, ['stale', 'stale', 'done', 'stale', 'done'], '問題の設定')
  await sections.getByRole('button', { name: /^5\b/ }).click()
  await answers.getByRole('button', { name: 'plan', exact: true }).click()
  await expect(answers.getByRole('button', { name: 'plan (回答済み)', exact: true })).toBeVisible()
  await expectMarks(page, ['stale', 'stale', 'done', 'stale', 'stale'], '問題の設定')

  // チュートリアルの 4 章から 6 章の手順の名前が, 通った画面にある (6 章の「読み方を変える」の手順と
  // 「実験の名前」は問題の設定の段階の名前なので tutorial.spec.ts で照らす)
  words.expectAll(
    [
      ...stepNames(chapterOf(4)),
      ...stepNames(chapterOf(5)),
      // 「実験の名前」は問題の設定の段階の, 段を書き出す画面の欄なので tutorial.spec.ts で照らす
      ...stepNames(chapterOf(6), (text) => !text.includes('読み方を変える')).filter(
        ({ name }) => name !== '実験の名前',
      ),
      // 段に分けた問題の場面の名前は journey-chain.spec.ts で照らす
    ].filter(({ name }) => !PARTED_NAMES.includes(name)),
    { waiting: WAITING, unreached: UNREACHED },
  )

  expect(errors).toEqual([])
})
