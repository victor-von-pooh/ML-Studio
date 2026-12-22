import { mkdirSync, writeFileSync } from 'node:fs'

// 傘の課題の e2e (tutorial.spec.ts, tutorial-guide.spec.ts) が「データを入れる」で入れる, 気象庁の形の CSV

/** 気象庁の CSV の項目 (列の名前の行の名前と, チュートリアルで付ける名前) */
export const ITEMS = [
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
export function writeWeather(): string {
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
      // 6 章で傘の決め方を 5 mm 以上にしても, 傘が要る日と要らない日の両方が残るように, 5 mm 以上の日も混ぜる
      day % 3 === 0 ? (day % 6 === 0 ? 6.5 : 2.5) : 0,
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
