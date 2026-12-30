import { defineConfig } from '@playwright/test'

// ML-Studio の E2E テスト. e2e/serve.sh が作業用の保存場所で ML-Studio を起動する
const port = Number(process.env.E2E_PORT ?? 8796)

export default defineConfig({
  testDir: 'e2e',
  workers: 1,
  timeout: 60_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  // E2E テスト (学習を含む) と ML-Studio の画面の確認を分け, CI では別のジョブで流す. ML-Studio と保存場所を
  // 1 つで共有するので, workers: 1 の直列が前提 (E2E テストは問題ごとに分かれるが, ML-Studio の欄と
  // 一覧は共有する)
  projects: [
    { name: 'studio', testIgnore: /(journey(-[^/]+)?|mobile)\.spec\.ts$/ },
    // つないでいるスマホの画面 (スマホ用の API 付きの ML-Studio を, このテストが自分で起動する)
    { name: 'mobile', testMatch: /mobile\.spec\.ts$/ },
    // CI の機械が遅いと, 答えを保存した後の注意などが既定の 5 秒では出ないことがある
    {
      name: 'journey',
      testMatch: /journey(-[^/]+)?\.spec\.ts$/,
      expect: { timeout: 20_000 },
    },
  ],
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    // 手元では入っている Chrome を使い, CI では Playwright の Chromium を使う
    channel: process.env.CI ? undefined : 'chrome',
    viewport: { width: 1600, height: 900 },
    trace: 'retain-on-failure',
    // 画面の操作 1 回の待ちの上限. 既定は 60 秒 (押す先が消えたまま, テスト全体の上限 (journey は 15 分) まで
    // 待ち続けないため. 学習などの長い待ちは expect に上限を書いて待つ). scripts/bump_submodules.py が欄の無い
    // ときに長く待たないよう E2E_ACTION_TIMEOUT (ミリ秒) で短くする
    actionTimeout: Number(process.env.E2E_ACTION_TIMEOUT ?? 60_000),
  },
  webServer: {
    // 手元では古い画面で確かめないように, 先に画面をビルド (CI はビルド済み)
    command: process.env.CI ? 'bash e2e/serve.sh' : 'pnpm build && bash e2e/serve.sh',
    url: `http://127.0.0.1:${port}/problem`,
    env: { E2E_PORT: String(port) },
    timeout: 180_000,
    reuseExistingServer: false,
  },
})
