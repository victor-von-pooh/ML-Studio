// 評価に使うデータの数え方. 表は「行」, 画像や音声のフォルダは「件」で数える. どちらで数えるかは
// ML-Studio が応答の unit で返すので, 画面では決めない

/** 数えるときの呼び方 */
export type Unit = '行' | '件'

/** 数を付けずに呼ぶときの言い方 (「同じ行」と「同じデータ」) */
export const nounOf = (unit: Unit): string => (unit === '行' ? '行' : 'データ')

/** 数を文にする (「2,402 行」と「2,402 件」) */
export const countText = (count: number, unit: Unit): string =>
  `${count.toLocaleString('ja-JP')} ${unit}`

/** 評価用のものを除いた後のデータの呼び方 */
export const restOf = (unit: Unit): string =>
  unit === '行' ? '評価用の行を除いたデータ' : '評価用のデータを除いたフォルダ'
