import { englishKeys } from '../../e2e/english-words.ts'

// 画面に残る英字のキーの検査 (e2e/english.ts) が, 機械学習の言葉を許し, 英字のキーは拾い続けることを確認する
describe('englishKeys', () => {
  it('機械学習で普通に使う言葉は数えない', () => {
    const text = [
      '検証の loss が下がっていません',
      'accuracy は 0.8 です',
      'precision と recall',
      'F1 は数字を含むので数えない',
      'auc と mae と rmse',
      '分位点の pinball loss',
      'cross-entropy loss と average precision',
    ].join('\n')
    expect(englishKeys(text)).toEqual([])
  })

  it('英字のキーと, 許していない小文字の英単語は拾う', () => {
    expect(englishKeys('expected_gain と config と loss')).toEqual(['config', 'expected_gain'])
  })

  it('average precision は句ごと許し, average だけなら拾う', () => {
    expect(englishKeys('平均 (average)')).toEqual(['(average)'])
    expect(englishKeys('average epoch time')).toEqual(['average', 'epoch', 'time'])
    expect(englishKeys('average_precision と (average precision)')).toEqual(['average_precision'])
  })

  it('括弧の中の英字の併記は括弧ごと 1 つに数える', () => {
    expect(englishKeys('種類 (unknown)')).toEqual(['(unknown)'])
  })
})
