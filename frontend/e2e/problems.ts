import { chmodSync, existsSync, mkdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'

import { expect, type Locator, type Page } from '@playwright/test'

// E2E テスト (journey*.spec.ts) で使う, 開いた問題の読み方と待ち方

/**
 * 段階の画面に移った直後の初回の描画を待つ時間. 段階の画面は遅れて読み込むので, 既定 (5 秒) より
 * 長く待つ
 */
export const STAGE_SHOWN = { timeout: 20_000 }

/**
 * ホームが出るのを待つ時間. 一覧は全ての問題の 5 つの段階の進みを読んでから出るので, 問題の数だけ時間が
 * かかる. journey は 1 つの保存場所に 30 件ほど作り, 後ろのテストほど長く待つ
 */
export const HOME_SHOWN = { timeout: 60_000 }

/**
 * 識別子の問題の名前を問題の設定の段階の API から読む. ML-Studio の保存場所は起動のときに 1 度だけ消すので,
 * やり直しや先に流れたテストが同じ問題を作っていると, 名前に「 (2)」などが付く. 名前を
 * 決め打ちにせず, 開いた問題の名前で確かめるために使う
 */
export async function problemName(page: Page, id: string): Promise<string> {
  const response = await page.request.get(`/api/problem/problems/${encodeURIComponent(id)}`)
  expect(response.ok(), `問題 ${id} を読めませんでした (${response.status()})`).toBe(true)
  const { name } = (await response.json()) as { name?: unknown }
  expect(typeof name === 'string' && name !== '', `問題 ${id} の名前がありません`).toBe(true)
  return name as string
}

/** ホームの URL (`/`) か (origin の後のパスが `/` だけで, 検索の引数が無い) */
export const HOME_URL = /^https?:\/\/[^/]+\/(#.*)?$/

/**
 * トークンを Cookie に置いて ML-Studio を開く. `/api/auth` の後はホーム (`/`) に移り, 問題の一覧か,
 * 問題が無ければ初めての人への入口が出る
 */
export async function openStudio(page: Page): Promise<void> {
  await page.goto('/api/auth?token=e2e-token')
  await expect(page).toHaveURL(HOME_URL)
  await expect(
    page.getByRole('heading', { level: 1, name: /^(問題の一覧|ML-Studio へようこそ)$/ }),
  ).toBeVisible(HOME_SHOWN)
}

/**
 * ML-Studio を開き, ホームの「新しい問題を作る」で問題の設定の段階を問題を選ばずに開く (使う人が
 * 新しい問題を作るときと同じ道)
 */
export async function openProblemStage(page: Page): Promise<void> {
  await openStudio(page)
  await page.getByRole('link', { name: '新しい問題を作る', exact: true }).click()
  await expect(page).toHaveURL(/\/problem$/)
}

/** e2e/serve.sh が backend/tests/sample_data.py で作るデータの場所 */
export const SAMPLE_DATA = `${process.cwd()}/e2e/.work/home/data`

/** e2e/serve.sh が問題の設定の段階に渡す保存場所の, 問題を置く場所 (問題ごとに `<識別子>/problem.yaml`) */
export const PROBLEM_STORE = `${process.cwd()}/e2e/.work/home/.ml-pathfinder/problems`

/**
 * テスト用の問題の設定 (ML-Quest の EXAMPLES) を問題の設定の段階の API で作り, 手元のデータを入れてから
 * 問題の画面を開く. 画面には答えの埋まった問題の一覧が無いので, テストが作る. 名前を指定しないので,
 * 同じ名前の問題が先にあれば「 (2)」などが付く
 *
 * @param example - テスト用の問題の設定の名前
 * @param data - 入れるデータの SAMPLE_DATA からの相対の場所 (null は入れない)
 * @param answers - 開く前に API で替える答え (問いの鍵と値の組. 替えた答えで新しく出る任意の問いも
 *   「答えない」を記録する)
 * @returns 作った問題の識別子
 */
export async function openSample(
  page: Page,
  example: string,
  data: string | null,
  answers: [string, unknown][] = [],
): Promise<string> {
  const created = await page.request.post('/api/problem/problems', { data: { example } })
  expect(created.status(), `問題 ${example} を作れませんでした`).toBe(201)
  const { id } = (await created.json()) as { id: string }
  if (data !== null) {
    const attached = await page.request.post(
      `/api/problem/problems/${encodeURIComponent(id)}/data`,
      { data: { path: `${SAMPLE_DATA}/${data}` } },
    )
    expect(attached.ok(), `問題 ${example} にデータを入れられませんでした`).toBe(true)
  }
  for (const [question, value] of answers) {
    const answered = await page.request.put(
      `/api/problem/problems/${encodeURIComponent(id)}/answers`,
      { data: { id: question, value } },
    )
    expect(answered.ok(), `問題 ${example} の ${question} に答えられませんでした`).toBe(true)
  }
  await declineRest(page, id)
  await page.goto(`/problem/problems/${encodeURIComponent(id)}?project=${encodeURIComponent(id)}`)
  await expect(page.getByRole('heading', { name: example })).toBeVisible(STAGE_SHOWN)
  return id
}

/**
 * まだ答えていない任意の問いに「答えない」を記録する. テスト用の問題は流れで問う任意の問い (当たりの
 * クラスなど) に答えていないことがある. 残っていると次にすることがその問いを指し, 書き出しへ進まない
 * (流れで問う問いの動きは ML-Pathfinder の e2e で確かめる)
 */
export async function declineRest(page: Page, id: string): Promise<void> {
  const view = await page.request.get(`/api/problem/problems/${encodeURIComponent(id)}`)
  expect(view.ok(), `問題 ${id} を読めませんでした`).toBe(true)
  const { questions } = (await view.json()) as {
    questions: { id: string; ask: boolean; applies: boolean; answered: boolean }[]
  }
  for (const question of questions.filter((q) => q.ask && q.applies && !q.answered)) {
    const declined = await page.request.post(
      `/api/problem/problems/${encodeURIComponent(id)}/declined`,
      { data: { id: question.id } },
    )
    expect(declined.ok(), `問い ${question.id} に「答えない」を記録できませんでした`).toBe(true)
  }
}

/** 正規表現の特別な文字を逃がす (名前を正規表現に埋めるため) */
export function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/**
 * 学習・評価の段階の判定が赤のときの見出し (判定のカードと推論の段階の一覧の行で同じ文). ML-Quest の
 * verdict.py の見出しは, 比べた相手の名前を前に置き (「学習済みの特徴の上に頭だけ学習したモデルを明らかに
 * 下回りました」「比べる相手を下回りました」など), 終わり方で色が決まる. 相手の名前は問題と作り方で
 * 変わるので, 名前を決め打ちせずに終わり方で選ぶ
 */
export const RED_VERDICT_NAME = /^.+を(明らかに)?下回りました$/

/** 判定が灰 (判定に使う数が無い) のときの見出し */
export const UNKNOWN_VERDICT = '判定できません'

/** 判定のカードの見出しのどれか (赤, 黄, 緑, 灰. 赤と同じく終わり方で選ぶ) */
export const VERDICT_TITLE =
  /^(.+(を(明らかに)?下回りました|と差があるとは言えません|を上回りました)|判定できません)$/

/**
 * 学習済みの特徴の上に頭だけ学習したモデル (微調整する分類の判定の比べる相手) の呼び方. ML-Quest の
 * verdict.py の KIND_NAMES の head の写しで, backend/tests/test_names_allow.py が同じことを確かめる
 */
export const HEAD_RIVAL = '学習済みの特徴の上に頭だけ学習したモデル'

/** 判定のカードの region を, 見出しのどれかの名前で選ぶ */
export function verdictCard(scope: Page | Locator): Locator {
  return scope.getByRole('region', { name: VERDICT_TITLE })
}

/**
 * 学習・評価の段階の実験から「<段階>の段階へ」を押す. テスト用の問題の学習の結果は小さなデータで赤に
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
      scope
        .getByRole('region', { name: RED_VERDICT_NAME })
        .getByRole('heading', { name: RED_VERDICT_NAME }),
    ).toBeVisible()
    await proceed.click()
  }
  await next.click()
}

/**
 * 登録のボタンを押す. 「承知の上で登録する」なら, 先にその行に赤の判定の見出しが出ていることを
 * 確かめる. 返すのは登録する推論パッケージの名前 (ボタンの名前から「を登録」などを除いた物)
 */
export async function register(dialog: Locator, button: Locator): Promise<string> {
  await expect(button).toBeVisible(STAGE_SHOWN)
  const label = (await button.getAttribute('aria-label'))!
  // filter の has は行から探す形にする (dialog から始めた button をそのまま渡すと, 行の中の dialog を探して
  // 見つからない)
  if (label.endsWith(' を承知の上で登録する'))
    await expect(
      dialog
        .getByRole('row')
        .filter({ has: dialog.page().getByRole('button', { name: label, exact: true }) })
        .getByText(RED_VERDICT_NAME),
    ).toBeVisible()
  await button.click()
  return label.replace(/ を(登録|承知の上で登録する)$/, '')
}

/**
 * 推論の段階を開いた後に, 推論パッケージの画面に着くまで進める. 推論パッケージがまだ無い問題を
 * 開くと, 推論の段階は学習した最も新しい実験 (判定が赤の実験を除く) の推論パッケージを押さずに
 * 登録し, その画面へ移る. テスト用の問題の学習の結果は小さなデータで赤になることがあり, 赤の実験しか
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
  // 自動で登録しなかったのは赤の実験しか無いときだけなので, 押せるのは「承知の上で登録する」だけ
  // (普通の「登録」に合わせると, 赤でない実験を誤って赤と扱っても通ってしまうため)
  const anyway = dialog.getByRole('button', {
    name: new RegExp(`^${escapeRegExp(problem)} \\(.+\\) を承知の上で登録する$`),
  })
  const bundleName = await register(dialog, anyway)
  await expect(page).toHaveURL(/\/infer\/bundles\/[^/]+(\?.*)?$/, { timeout: 30_000 })
  return { bundleName, automatic: false }
}

/**
 * 推論の結果の画面で結論を出す. 判定が赤の実験から作った推論パッケージの結果は, 結論の代わりに「結論は
 * まだ出していません」のバッジに判定と「承知の上で結論を見る」を出す. 判定の中身に頼らないよう,
 * 結果の画面 (見出しの CSV) が出た後にそのバッジがあれば, バッジの赤の判定の見出しを確かめてから押す
 */
export async function showConclusion(page: Page) {
  // 見出しとバッジは同じ結果の応答から一緒に描くので, 見出しが出た後ならバッジの有無が決まっている
  await expect(page.getByRole('link', { name: 'CSV', exact: true })).toBeVisible(STAGE_SHOWN)
  const held = page.getByRole('region', { name: '結論はまだ出していません', exact: true })
  if (await held.isVisible()) {
    await expect(held.getByText(RED_VERDICT_NAME)).toBeVisible()
    await held.getByRole('button', { name: '承知の上で結論を見る', exact: true }).click()
    await expect(held).toHaveCount(0)
  }
}

/**
 * 推論の結果の画面にいるときの, 次にすることのバーの案内を確かめる. 推論の段階は結果があれば, 判定が赤など
 * 当てにならないときは「当てにならない結果を確かめる」を, それ以外は「結論を見る」を, 結果の画面への案内として
 * 返す. 結果の画面にいるので, 案内はボタンでなく「この画面で、<案内>」の文になる. 「全ての段階が済みました」と
 * 出さないことも確かめる
 */
export async function expectResultBar(page: Page) {
  const bar = page.getByRole('region', { name: '次にすること', exact: true })
  // 判定の要素が無ければ, ここで失敗させる (無いまま「結論を見る」の確認に進まないため)
  const verdictLabel = page.locator('[data-verdict]').first()
  await expect(verdictLabel).toBeVisible(STAGE_SHOWN)
  const verdict = await verdictLabel.getAttribute('data-verdict')
  if (verdict === 'unreliable') {
    await expect(bar).toContainText('この画面で、当てにならない結果を確認する', STAGE_SHOWN)
  } else {
    // 判定は当てになる (reliable) か, 黄か灰 (どちらも unknown) のどれか. 他の値は失敗させる
    expect(['reliable', 'unknown']).toContain(verdict)
    await expect(bar).toContainText('この画面で、結論を見る', STAGE_SHOWN)
  }
  await expect(bar).not.toContainText('全ての段階が済みました')
}

/**
 * 推論の結果の画面で, ② 調整する欄 (決めた前提, 前提を変えて試す, 意思決定, 結論の決め方) と
 * ③ 詳しく見る欄を開き, ③ の「詳しく」に畳んだ項目 (予測の内訳, 予測と判断の表, 配る行など) を
 * 全て開く. showConclusion の後に呼ぶ (見出しの CSV が出た後なら, 結論と欄も描いてある)
 */
export async function openResultDetails(page: Page) {
  await expect(page.getByRole('region', { name: '結論', exact: true })).toBeVisible(STAGE_SHOWN)
  await openFold(page, /^調整する/)
  await openFold(page, /^詳しく見る/)
  const more = page.getByRole('region', { name: '詳しく', exact: true })
  await expect(more).toBeVisible()
  for (const item of await more.locator(':scope > details').all()) {
    if (!(await item.evaluate((element) => element.hasAttribute('open'))))
      await item.locator(':scope > summary').click()
  }
}

/**
 * 読み直しの間だけ押せなくなるボタンを, 押せるときに押す. Playwright の click は, 押せると見てから押すまでに
 * 間があり, その間に読み直しが始まると, 押したことが無くなる. 見えていて覆われていないことを確かめた後に, 押せる
 * かを見て押すまでを画面の中の 1 つの処理で行う. 押せない間は待つ. 押せるのに何も起きない不具合は, 押した後の
 * 画面を確かめる所で落ちる
 */
export async function pressEnabled(button: Locator): Promise<void> {
  await expect(async () => {
    // 全体の上限より短く切る (押せないまま落ちたときに, 押せない理由がログに残るように)
    await button.click({ trial: true, timeout: 5_000 })
    // 人が押すときと同じく, 書いている欄から先に離れる (離れたときに保存する欄があるため)
    await button.focus()
    const pressed = await button.evaluate((element: HTMLButtonElement) => {
      if (!element.isConnected || element.matches(':disabled')) return false
      element.click()
      return true
    })
    expect(pressed, 'ボタンを押せないままです').toBe(true)
  }).toPass({ timeout: 60_000 })
}

/**
 * データの画面の「学習のプロジェクトへ書き出す」を押す. 手順を作るか保存した直後は, 画面が問題の設定を読み直し,
 * その間だけ押せない
 */
export async function pressExport(page: Page): Promise<void> {
  await pressEnabled(
    page
      .getByRole('region', { name: '学習のプロジェクトへ書き出す' })
      .getByRole('button', { name: '学習のプロジェクトへ書き出す', exact: true }),
  )
}

/**
 * 学習のプロジェクトに, ML-Studio の Python を呼ぶだけの環境 (`.venv/bin/python`) を置く.
 * 学習・評価の段階の「学習を開始」は, プロジェクトの `.venv` が無ければ作ってから始める.
 * 作ると依存をネットワークから取得して重くなるので, E2E テストでは作らずに ML-Studio の
 * Python で学習する. 環境を作る流れは ML-Dashboard の単体テストで確かめる (ML-Dashboard の
 * e2e は知らせの文だけ). ML-Studio の環境は uv と同じく UV_PROJECT_ENVIRONMENT があればそこを,
 * 無ければ backend/.venv を使う (e2e/serve.sh の uv run が使う環境と同じ Python で学習するため).
 * hold を渡すと, その場所にファイルがある間は学習を始めない. 学習を待つ間の画面を確かめるテストで, 確かめる前に
 * 学習が終わらないようにするために使う (環境の確認など, ほかの呼び出しは止めない)
 */
export function placeTrainingPython(projectDir: string, hold?: string): void {
  const backend = path.resolve(import.meta.dirname, '..', '..', 'backend')
  const environment = path.resolve(backend, process.env.UV_PROJECT_ENVIRONMENT || '.venv')
  const python = path.join(environment, 'bin', 'python')
  const bin = path.join(projectDir, '.venv', 'bin')
  mkdirSync(bin, { recursive: true })
  const wrapper = path.join(bin, 'python')
  // 学習は `python train.py --experiment ...` で始まる. テストが途中で落ちても残り続けないよう, 5 分で始める
  const waiting = hold
    ? `if [ "$1" = train.py ]; then
  left=3000
  while [ -e "${hold}" ] && [ $left -gt 0 ]; do sleep 0.1; left=$((left - 1)); done
fi
`
    : ''
  writeFileSync(wrapper, `#!/bin/sh\n${waiting}exec "${python}" "$@"\n`)
  chmodSync(wrapper, 0o755)
}

/**
 * 問題の設定の段階が書き出す既定の場所の, フォルダ名 (ML-Pathfinder の projectFolderName と同じ作り方)
 */
function projectFolderName(name: string): string {
  const safe = name
    .normalize('NFKC')
    .replace(/\s+/gu, ' ')
    .replace(/[^\p{L}\p{N}_ -]+/gu, '-')
    .replace(/ -+|-+ /g, ' ')
    .replace(/ {2,}/g, ' ')
    .replace(/^[-. ]+|[-. ]+$/g, '')
  return safe.slice(0, 60).replace(/[- ]+$/, '') || 'problem'
}

/**
 * 問題の名前から, 学習のプロジェクトを書き出す既定の場所 (`~/ml-projects/<フォルダ名>`) を返す.
 * e2e/serve.sh はホーム (`HOME`) を作業用の場所 `e2e/.work/home` に替えて起動するので, その下になる
 */
export function defaultProjectDir(name: string): string {
  return path.join(
    path.resolve(import.meta.dirname, '.work', 'home'),
    'ml-projects',
    projectFolderName(name),
  )
}

/**
 * 問いに答え終えた問題の画面で, 主なボタン「書き出して次の段階へ」を 1 回押す. バーの次にすること
 * (書き出すダイアログを開く「書き出す」) と, 押す前に出る書き出す場所を確かめ, 押した後に次の段階
 * (stage) へ移り, 既定の場所に学習のプロジェクトができたことを確かめる
 */
export async function exportAndGo(page: Page, name: string, stage: string): Promise<string> {
  const bar = page.getByRole('region', { name: '次にすること' })
  // 答えを保存し終えるまでは, 見直す問いなど別の次にすることが出ることがある
  await expect(bar.getByRole('link', { name: '書き出す', exact: true })).toBeVisible({
    timeout: 20_000,
  })
  await expect(
    page.getByText(
      `押すと ~/ml-projects/${projectFolderName(name)} に書き出します。書き出した後は${stage}の段階へ移ります。`,
      { exact: false },
    ),
  ).toBeVisible()
  const go = page.getByRole('button', { name: '書き出して次の段階へ', exact: true })
  await expect(go).toBeEnabled()
  await go.click()
  const projectDir = defaultProjectDir(name)
  await expect.poll(() => existsSync(path.join(projectDir, 'problem.yaml'))).toBe(true)
  return projectDir
}

/**
 * たたんだ欄 (共通の部品 Fold) を, 見出しの行のボタンで開く. 開いていればそのままにする.
 * ボタンの名前は頭だけで合わせる (Chrome では「調整する 、 既定のまま」と読まれるため).
 * 段階を移った直後には, 移る前の画面の欄を見ないよう, 先に移った先の画面の要素を待ってから使う
 *
 * @param title - 欄の見出し (/^調整する/ など)
 */
export async function openFold(page: Page, title: RegExp, timeout = 20_000): Promise<void> {
  const fold = page.getByRole('button', { name: title })
  await expect(fold).toBeVisible({ timeout })
  if ((await fold.getAttribute('aria-expanded')) !== 'true') await fold.click()
  await expect(fold).toHaveAttribute('aria-expanded', 'true')
}

/**
 * モデルの作成・選定の画面の ① 決める欄 (見出し「決めること」の欄). 段階が出た目印にし,
 * パラメータ数と「エラー N 件」もこの欄の中で見る (キャンバスは ② 調整する欄の中にたたんである)
 */
export function modelDecide(page: Page): Locator {
  return page.getByRole('region', { name: '決めること', exact: true })
}

/**
 * モデルの作成・選定の画面で, ② 調整する欄 (上の操作, 部品の一覧, キャンバス, 詳細) を開く.
 * 開いたかどうかは段階の画面の中だけで持つので, 段階を移って戻った後と reload の後は開き直す
 */
export async function openModelEditor(page: Page): Promise<void> {
  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  await openFold(page, /^調整する/)
  await expect(page.locator('.react-flow')).toBeVisible(STAGE_SHOWN)
}

/**
 * テスト用の問題「解約の引き止め」に表を入れて作り, 学習のプロジェクトとデータセットを書き出し,
 * モデルの作成・選定の段階で入力と出力を作って定義を保存する. 保存したらダイアログを閉じ,
 * モデルの作成・選定の画面に留まる. モデルの作成・選定の段階は, 問題の設定とデータの分析が済むまで
 * ① に前提が不足の文だけを出し, ② 調整する欄 (キャンバス) を出さないため, キャンバスを触る
 * テストの前に使う. 定義を保存しておくと, 段階を開き直しても「データセットと学習のプロジェクト」の
 * ダイアログが開かず, 保存した定義を開く
 *
 * @returns 作った問題の識別子
 */
export async function sampleWithModel(page: Page): Promise<string> {
  const id = await openSample(page, '解約の引き止め', 'churn.csv')
  await exportAndGo(page, await problemName(page, id), 'データの分析')
  await expect(page).toHaveURL(/\/data\/sources\/[^/?]+\?(.*&)?tab=recipe(&.*)?$/, {
    timeout: 30_000,
  })
  await expect(
    page.getByText(/^学習に使う列を学習できる形にする手順を作って保存しました/),
  ).toBeVisible({ timeout: 30_000 })
  const exportDataset = page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })
  await pressExport(page)
  await expect(exportDataset.getByRole('status')).toContainText(
    '学習のプロジェクトへ書き出しました',
    { timeout: 30_000 },
  )
  await page.getByRole('button', { name: 'モデルの作成・選定の段階へ', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/model\\?project=${id}$`))
  await expect(modelDecide(page)).toBeVisible(STAGE_SHOWN)
  const project = page.getByRole('dialog', {
    name: 'データセットと学習のプロジェクト',
    exact: true,
  })
  await expect(project.getByText(/役割に合うテンプレート mlp を開きました/)).toBeVisible({
    timeout: 20_000,
  })
  await project.getByRole('button', { name: '入力と出力を作る' }).click()
  await expect(
    project.getByRole('region', { name: 'データセットから入力と出力を作る' }).getByRole('status'),
  ).toContainText('データセットから入れました', { timeout: 20_000 })
  const saving = project.getByRole('region', { name: '学習のプロジェクトに保存' })
  await saving.getByRole('button', { name: 'この場所に保存' }).click()
  await expect(saving.getByRole('status')).toContainText('に保存しました', { timeout: 20_000 })
  await project.getByRole('button', { name: '閉じる' }).click()
  await expect(project).toBeHidden()
  return id
}

/**
 * 学習・評価の段階の学習を起動する画面で, エポック数などの欄を入れた「調整する」の欄を開く
 * (ML-Dashboard は既定のままでも進める欄をたたんで出す. 開いていればそのまま)
 */
export async function openLaunchDetails(page: Page): Promise<void> {
  await openFold(page, /^調整する/, 30_000)
}

/**
 * データの分析の段階のデータの画面が, 前処理を指す URL (`?tab=recipe`) で開き, ② 調整する欄が
 * 開いていることを確かめる (ML-Fathom は前処理の手順などを ② に置き, URL が指す欄を開いて出す).
 * 先に ① の書き出しの欄を待つ. 移る前の段階の画面にも「調整する」の欄があるため
 */
export async function expectRecipeOpened(page: Page): Promise<void> {
  await expect(page).toHaveURL(/\/data\/sources\/[^/?]+\?(.*&)?tab=recipe(&.*)?$/, {
    timeout: 30_000,
  })
  await expect(page.getByRole('region', { name: '学習のプロジェクトへ書き出す' })).toBeVisible({
    timeout: 20_000,
  })
  await expect(page.getByRole('button', { name: /^調整する/ })).toHaveAttribute(
    'aria-expanded',
    'true',
  )
}

/**
 * 問題の設定の段階の今の節で, 畳んだ問いを全て出す (畳んでいなければ何もしない). 画面は, 次に答える問いより
 * 後にある未回答の問いと, 回答済みの問いを畳む. 型を選んだ段では, 型が答えを入れた問いを閉じるので
 * 「答えを直す」で開く
 */
export async function unfoldQuestions(page: Page) {
  const more = page.getByRole('button', { name: 'この節の問いを全て出す' })
  // 確定の後に次に答える問いが替わると, 見えた直後にボタンが消えることがある. 消えたら押さずに先へ進む
  // (押す前に消えたボタンを, テストの時間いっぱい待たないため)
  if (await more.isVisible()) await more.click({ timeout: 5_000 }).catch(() => undefined)
  for (const open of await page.getByRole('button', { name: '答えを直す', exact: true }).all())
    if (await open.isVisible()) await open.click()
  // 答えた問いのうち, 要約 1 行に畳んだものも開く. 上の欄 (次にすることのバーなど) に重なっても押せるように,
  // クリックを直接送る. 数えた後に行が消えることがあるので, 毎回あるかを確かめてから押す
  const rows = page
    .locator('button[aria-expanded="false"][aria-controls^="answer-"]')
    .filter({ visible: true })
  for (let i = 0; i < 100; i++) {
    const row = rows.first()
    if ((await row.count()) === 0) break
    await row.dispatchEvent('click', undefined, { timeout: 2000 }).catch(() => undefined)
  }
}

/**
 * 問題の設定の段階の文の欄に書いて「確定」を押す (欄の外へ出ただけでは保存しない). 確定した答えの欄
 * (読むだけの形) は, 先に「修正」で開く. ボタンは問いの枠の中から探す
 */
export async function confirmText(box: Locator, text: string) {
  await unfoldQuestions(box.page())
  const field = box.locator('xpath=ancestor::div[starts-with(@id, "field-")][1]')
  if (!(await box.isEditable()))
    await field.getByRole('button', { name: '修正', exact: true }).click()
  await box.fill(text)
  await field.getByRole('button', { name: '確定', exact: true }).click()
}
