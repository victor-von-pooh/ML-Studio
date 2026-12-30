import { EMPTY, toProgress } from './progress'
import screenNames from '../test/screen-names.json'

import {
  answerStepOf,
  isBorrowing,
  formatTime,
  isDimmedDone,
  isFailedResult,
  isInferWaiting,
  isPartUnstarted,
  latestExperimentOf,
  overviewStepOf,
  partHeadline,
  partListOf,
  partNameOf,
  partTitleOf,
  stageProgressOf,
  stepButtonName,
  stepPartOf,
  toOverview,
  type Experiment,
  type InferResult,
  type Overview,
  type PartProgress,
  waitingSummary,
} from './overview'

/** 名前の表を読めたときの応答の読み方 (判定のラベルは名前の表から引く) */
const read = (body: unknown) => toOverview(body, screenNames)

/** 段階の進みの応答の 1 つ */
const mark = (state: string, summary = '', extra: Record<string, unknown> = {}) => ({
  state,
  summary,
  back: null,
  next: null,
  ...extra,
})

const DONE = mark('done', '済みました。')

/** 4 つの段階の進み (省いた段階は済み) */
const part = (values: Record<string, unknown> = {}) => ({
  problem: DONE,
  data: DONE,
  model: DONE,
  train: DONE,
  ...values,
})

/** 段に分けた問題の応答 */
function parted(
  first: Record<string, unknown>,
  second: Record<string, unknown>,
  infer: unknown = mark('none', '推論パッケージがありません。'),
): Overview {
  const view = read({
    id: '111111111111',
    name: '傘',
    updated_at: null,
    broken: false,
    parts: ['1 段目', '傘'],
    progress: { ...part(), infer },
    part_progress: [
      { part: '1 段目', progress: first },
      { part: '傘', progress: second },
    ],
    experiments: [],
    results: { items: [], more: false },
  })
  expect(view).not.toBeNull()
  return view!
}

describe('問題のページの応答を読む', () => {
  it('実験と推論の結果と段ごとの進みを読む', () => {
    const view = read({
      id: '111111111111',
      name: '傘',
      updated_at: '2026-12-09T08:00:00+09:00',
      broken: false,
      parts: ['1 段目', '傘'],
      progress: { ...part(), infer: mark('done') },
      part_progress: [{ part: '1 段目', progress: part({ model: null }) }],
      experiments: [
        {
          part: '1 段目',
          items: [
            {
              job: 'a',
              state: 'completed',
              started_at: null,
              model: 'mlp',
              verdict: { level: 'bad', reason: '下回りました' },
              path: '/projects/p/runs/x/y/z',
            },
          ],
          more: true,
          path: '//evil',
        },
      ],
      results: {
        items: [
          {
            id: 'r',
            created_at: null,
            part: null,
            chain: { final: '傘', parts: ['1 段目', '傘'] },
            brief: { decided: '持っていく', verdict: 'reliable', reason: '', next: '' },
            experiment_verdict: { level: 'unknown', reason: '判定できません' },
            path: '/results/r',
          },
        ],
        more: false,
      },
    })
    expect(view?.partProgress[0]?.progress.model).toBeNull()
    expect(view?.experiments?.[0]?.items[0]?.verdict).toEqual({
      level: 'bad',
      reason: '下回りました',
    })
    // 段階の外を指す行き先は採らない
    expect(view?.experiments?.[0]?.path).toBeNull()
    expect(view?.results?.items[0]).toMatchObject({
      chained: true,
      // 段をつないだ結果は, 最終の答えを決める段の答えを出す
      answerPart: '傘',
      decided: '持っていく',
      verdict: { level: null, reason: '判定できません' },
      conclusion: { level: 'good', label: 'この結果: 良い', head: null },
      caution: null,
    })
  })

  it('段の推論パッケージを単独で使った結果は, その段の答えを出す', () => {
    const view = read({
      id: '111111111111',
      name: 'p',
      results: {
        items: [
          { id: 'a', part: '1 段目', chain: null, path: '/results/a' },
          { id: 'b', part: null, chain: null, path: '/results/b' },
        ],
        more: false,
      },
    })
    expect(view?.results?.items.map((item) => item.answerPart)).toEqual(['1 段目', null])
  })

  it('「この結果: 注意」の行には, 何に注意するかの文だけを添える', () => {
    const result = (reason: string) =>
      read({
        id: '111111111111',
        name: 'p',
        results: {
          items: [
            {
              id: 'r',
              brief: {
                decided: '持っていかない',
                verdict: 'unknown',
                level: 'unclear',
                reason,
                next: '',
              },
              path: '/results/r',
            },
          ],
          more: false,
        },
      })?.results?.items[0]
    expect(
      result(
        '差がはっきりしない。答え合わせできた 16 日で損を数えると、この答えは 15。ただし、答え合わせできた日が 16 日と少ないので、まだ判断できない。',
      ),
    ).toMatchObject({
      // 黄はバッジのすぐ後に理由の文の頭を出す
      conclusion: { level: 'unclear', label: 'この結果: 注意', head: '差がはっきりしない' },
      caution: '答え合わせできた日が 16 日と少ないので、まだ判断できない。',
    })
    // 「ただし、」が無ければ判定の言葉の後ろの続き
    expect(result('差がはっきりしない。テスト用の行がありません。')?.caution).toBe(
      'テスト用の行がありません。',
    )
    expect(result('差がはっきりしない。')?.caution).toBeNull()
    // 「ただし、」が 2 回あれば最後の後ろ. 頭が「ただし、」でも外す
    expect(result('差がはっきりしない。ただし、A。ただし、B。')?.caution).toBe('B。')
    expect(result('差がはっきりしない。ただし、少ない。')?.caution).toBe('少ない。')
    // 判定の言葉で始まらない理由はそのまま
    expect(result('答えの日の実際の値がありません')?.caution).toBe('答えの日の実際の値がありません')
    expect(result('')?.caution).toBeNull()
  })

  it('「この結果: 判定できない」の行は灰で, 頭の言葉の無い理由の文をそのまま添える', () => {
    const item = read({
      id: '111111111111',
      name: 'p',
      results: {
        items: [
          {
            id: 'r',
            brief: {
              decided: 'x',
              verdict: 'unknown',
              level: 'unknown',
              reason: '渡した表に正解の列がありません。',
              next: '',
            },
            path: '/results/r',
          },
        ],
        more: false,
      },
    })?.results?.items[0]
    expect(item).toMatchObject({
      conclusion: { level: 'unknown', label: 'この結果: 判定できない', head: null },
      caution: '渡した表に正解の列がありません。',
    })
  })

  it('色を持たない前の API の要約は, 当てになるを緑, 当てにならないを赤, 他を灰にする', () => {
    const levels = ['reliable', 'unreliable', 'unknown'].map(
      (verdict) =>
        read({
          id: '111111111111',
          name: 'p',
          results: {
            items: [{ id: 'r', brief: { decided: 'x', verdict, reason: 'r', next: '' } }],
            more: false,
          },
        })?.results?.items[0]?.conclusion.level,
    )
    expect(levels).toEqual(['good', 'bad', 'unknown'])
  })

  it('名前の表を読めないときは, ラベルを判定の値のまま出し, 理由の文の頭も外さない', () => {
    const item = toOverview({
      id: '111111111111',
      name: 'p',
      results: {
        items: [
          {
            id: 'r',
            brief: {
              decided: 'x',
              verdict: 'unknown',
              level: 'unclear',
              reason: '差がはっきりしない。少ない。',
              next: '',
            },
            path: '/results/r',
          },
        ],
        more: false,
      },
    })?.results?.items[0]
    expect(item).toMatchObject({
      conclusion: { level: 'unclear', label: 'unclear', head: null },
      caution: '差がはっきりしない。少ない。',
    })
  })

  it('「この結果: 注意」でない行には文を添えない', () => {
    const view = read({
      id: '111111111111',
      name: 'p',
      results: {
        items: [
          {
            id: 'r',
            brief: {
              decided: 'x',
              verdict: 'unreliable',
              reason: '当てにならない。ただし、A。',
              next: '',
            },
            path: '/results/r',
          },
        ],
        more: false,
      },
    })
    expect(view?.results?.items[0]?.caution).toBeNull()
  })

  it('読めない段階は experiments と results が null', () => {
    const view = read({ id: '111111111111', name: '', experiments: null, results: null })
    expect(view).toMatchObject({ name: '111111111111', experiments: null, results: null })
  })

  it('識別子の無い応答は null', () => {
    expect(read({ name: 'x' })).toBeNull()
    expect(read([])).toBeNull()
  })
})

describe('問題のページの次にすること', () => {
  it('段の順に見て, 2 段目の最初の未着手を採る (後ろの古い段階より先)', () => {
    const view = parted(
      part(),
      part({
        data: mark('none', 'データセットがありません。'),
        model: mark('stale', '古くなっています。'),
      }),
    )
    expect(overviewStepOf(view, '1 段目')).toMatchObject({
      stage: 'data',
      part: '傘',
      detail: 'データセットがありません。',
    })
  })

  it('前提が不足で戻る段階があれば, 同じ段の戻る段階を開く', () => {
    const view = parted(
      part({
        data: mark('done', '', { next: null }),
        model: mark('blocked', '', {
          back: 'data',
        }),
      }),
      part(),
    )
    const back = view.partProgress[0]!.progress
    back.data = { ...back.data!, next: { label: '書き出す', detail: '', path: '/x' } }
    expect(overviewStepOf(view, '傘')).toMatchObject({
      stage: 'data',
      part: '1 段目',
      label: '書き出す',
      path: '/x',
    })
  })

  it('前提が不足の組が短い文を持てば, 戻る段階の next を使わず, その文と戻る段階を開くボタンを出す', () => {
    const view = parted(
      part({
        data: mark('done', '', { next: { label: '書き出す', detail: '別の事柄', path: '/x' } }),
        model: mark('blocked', 'データセットが古いです。', { back: 'data' }),
      }),
      part(),
    )
    expect(overviewStepOf(view, '傘')).toMatchObject({
      stage: 'data',
      part: '1 段目',
      label: 'データの分析を開く',
      path: null,
      detail: 'データセットが古いです。',
    })
  })

  it('理由の文があり, 戻る段階の next が別の段を添えても, 戻る段階の段を開く', () => {
    const view = parted(
      part(),
      part({
        data: mark('done', '', {
          next: { label: '答える', detail: '', path: '/p', part: '1 段目' },
        }),
        model: mark('blocked', 'データセットが古いです。', { back: 'data' }),
      }),
    )
    expect(overviewStepOf(view, '1 段目')).toMatchObject({
      stage: 'data',
      part: '傘',
      label: 'データの分析を開く',
      path: null,
      detail: 'データセットが古いです。',
    })
  })

  it('1 段目だけ学習して判定が赤でも, どの段を開いていても推論でなく学習・評価へ案内する', () => {
    // 学習・評価の段階の next は赤の直し方で, 推論の段階の理由とは別の事柄
    const red = mark('done', '', {
      next: {
        label: '直し方を見る',
        detail: '最新の学習が比べる相手を明らかに下回りました。',
        path: '/projects/1/runs/a',
      },
    })
    const view = parted(
      part({ train: red }),
      part({ train: red }),
      mark('blocked', '2 段目「傘」の学習がまだ済んでいません。', { back: 'train' }),
    )
    for (const openPart of ['1 段目', '傘', null]) {
      const step = overviewStepOf(view, openPart)
      expect(step).toMatchObject({
        stage: 'train',
        part: '傘',
        label: '学習・評価を開く',
        detail: '2 段目「傘」の学習がまだ済んでいません。',
        path: null,
      })
      expect(step?.stage).not.toBe('infer')
    }
  })

  it('next が段の名前を添えたときは, その段を開く', () => {
    const view = parted(
      part(),
      part({
        problem: mark('none', '問いが残っています。', {
          next: { label: '答える', detail: '', path: '/p', part: '1 段目' },
        }),
      }),
    )
    expect(overviewStepOf(view, '傘')).toMatchObject({
      stage: 'problem',
      part: '1 段目',
      label: '答える',
    })
  })

  it('戻る段階の next が段の名前を添えたときは, その段を開く', () => {
    const view = parted(
      part(),
      part({
        data: mark('done', '', {
          next: { label: '答える', detail: '', path: '/p', part: '1 段目' },
        }),
        model: mark('blocked', '', { back: 'data' }),
      }),
    )
    expect(overviewStepOf(view, '傘')).toMatchObject({
      stage: 'data',
      part: '1 段目',
      label: '答える',
    })
  })

  it('全て済みで後ろから next を探すときも, 添えた段の名前の段を開く', () => {
    const view = parted(
      part(),
      part({
        train: mark('done', '', {
          next: { label: '比べる', detail: '', path: '/c', part: '1 段目' },
        }),
      }),
      mark('done', '', { next: null }),
    )
    expect(overviewStepOf(view, '傘')).toMatchObject({
      stage: 'train',
      part: '1 段目',
      label: '比べる',
    })
  })

  it('前の組が動いていれば, その段階が動いていると出す', () => {
    const view = parted(part({ train: mark('running', '3 / 10') }), part({ data: mark('none') }))
    expect(overviewStepOf(view, '1 段目')).toMatchObject({
      stage: 'train',
      part: '1 段目',
      detail: '学習・評価が動いています。3 / 10',
    })
  })

  it('全ての段が済めば推論の段階を, 開いている段のまま開く', () => {
    const view = parted(part(), part())
    expect(overviewStepOf(view, '傘')).toMatchObject({ stage: 'infer', part: '傘' })
  })

  it('推論の段階が問題の設定に戻るときは 1 段目で開く', () => {
    const view = parted(part(), part(), mark('blocked', '答えがありません。', { back: 'problem' }))
    expect(overviewStepOf(view, '傘')).toMatchObject({ stage: 'problem', part: '1 段目' })
  })

  it('全て済みなら後ろから next を探し, 無ければ全て済んだと出す', () => {
    const next = { label: '結論を見る', detail: '', path: '/results/r' }
    expect(overviewStepOf(parted(part(), part(), mark('done', '', { next })), '傘')).toMatchObject({
      stage: 'infer',
      label: '結論を見る',
      marked: false,
    })
    expect(overviewStepOf(parted(part(), part(), mark('done')), '傘')).toMatchObject({
      stage: null,
      detail: '全ての段階が済みました。',
    })
  })

  it('後ろの段階が全て不要なら, 1 段目の問題の設定の段階の短い文を出す', () => {
    const skip = mark('skip')
    const declined = mark('done', '機械学習を使わないと決めました (データでは確かめていません)。')
    const rest = { data: skip, model: skip, train: skip }
    expect(
      overviewStepOf(parted(part({ problem: declined, ...rest }), part(rest), skip), '傘'),
    ).toMatchObject({
      stage: null,
      detail: '機械学習を使わないと決めました (データでは確かめていません)。',
    })
  })

  it('採る組より前に読めない組があれば決めない', () => {
    const view = parted(part({ model: null }), part({ data: mark('none') }))
    expect(overviewStepOf(view, '1 段目')).toBeNull()
  })

  it('段が 1 つの問題は段を持たない', () => {
    const view = read({
      id: '111111111111',
      parts: [],
      progress: { ...part({ data: mark('none', 'まだです。') }), infer: mark('none') },
      part_progress: [],
    })!
    expect(overviewStepOf(view, null)).toMatchObject({ stage: 'data', part: null })
  })
})

describe('答えを確定してから次の問いへ進むまで', () => {
  const next = (path: string) => ({ next: { label: '結論を見る', detail: '', path } })
  const link = { id: 'aaaaaaaaaaaa', goal: '売り切れを減らす', question: 'q', order: 1 }
  /** 推論の段階の進みと, テーマとのつながりから, すること */
  const stepOf = (infer: unknown, theme: unknown = null, data: unknown = DONE) => {
    const view = read({
      id: '111111111111',
      parts: [],
      progress: { ...part({ data }), infer },
      part_progress: [],
      theme,
    })!
    return answerStepOf(view, overviewStepOf(view, null))
  }

  it('結論を見る所まで進むか, 全て済めば, 答えを確定して次へ進むことを出す', () => {
    const start = {
      to: 'answer',
      answered: false,
      label: '結論を確定して、次の問いへ進む',
    }
    expect(stepOf(mark('done', '', next('/results/r')))).toMatchObject(start)
    expect(stepOf(mark('done'))).toMatchObject(start)
    // 推論をやり直す段階や, 前の段階が残っている間は出さない
    expect(stepOf(mark('done', '', next('/predict')))).toBeNull()
    expect(stepOf(mark('stale', '', next('/results/r')))).toBeNull()
    expect(stepOf(mark('done', '', next('/results/r')), null, mark('stale'))).toBeNull()
    expect(stepOf(null)).toBeNull()
  })

  it('方策の問題では, 登録していなくても, 学習を終えたら答えを確定して次へ進める', () => {
    const start = { to: 'answer', label: '結論を確定して、次の問いへ進む' }
    expect(stepOf(mark('none', '', next('/policies')))).toMatchObject(start)
    expect(stepOf(mark('done', '', next('/policies/p')))).toMatchObject(start)
    expect(stepOf(mark('none', '', next('/policies')), null, mark('stale'))).toBeNull()
    const renewed = { ...link, policy: true, answered: true, renewed: true, decidable: true }
    expect(stepOf(mark('none', '', next('/policies')), renewed)).toMatchObject({
      title: '新しく学習した方策があります。',
      label: '答えを見直す',
    })
  })

  it('答えた後は, 見直し, 次の問い, 次の問いの問題作りのうち, 残っている 1 つを出す', () => {
    const infer = mark('done', '', next('/results/r'))
    const answered = { ...link, answered: true, review: false, next: null }
    expect(stepOf(infer, { ...answered, answered: false })).toMatchObject({ answered: false })
    expect(stepOf(infer, { ...answered, review: true })).toMatchObject({
      to: 'answer',
      label: '答えを見直す',
    })
    // 新しい推論の結果が出ていれば, 次の問いがあっても先に答えの見直しを出す
    const renewed = stepOf(infer, {
      ...answered,
      review: true,
      renewed: true,
      decidable: true,
      next: { question: 'n', text: '天気を足すか', problem: '222222222222' },
    })
    expect(renewed).toEqual({
      to: 'answer',
      answered: true,
      title: '新しい推論の結果があります。',
      detail: '答えを見直してください。',
      label: '答えを見直す',
    })
    expect(stepOf(infer, answered)).toMatchObject({ to: 'answer', label: '次の問いへ進む' })
    // 新しい結果では確定し直せなければ, 見直しを勧めずに次の問いを出す
    const held = { ...answered, review: true, renewed: true, decidable: false }
    const after = { question: 'n', text: '天気を足すか', problem: '222222222222' }
    expect(stepOf(infer, { ...held, next: after })).toMatchObject({
      to: 'problem',
      label: '次の問いを開く',
    })
    expect(stepOf(infer, { ...held, next: { ...after, problem: null } })).toMatchObject({
      to: 'theme',
    })
    expect(stepOf(infer, held)).toEqual({
      to: 'answer',
      answered: true,
      title: '新しい推論の結果があります。',
      detail: 'この結果からは、まだ答えを決められません。前の答えのまま、次の問いへ進めます。',
      label: '次の問いへ進む',
    })
    // 新しい結果が無くても, 測り方を替えて今の結果では確定し直せなくなった問いは, 見直しを勧めない
    const changed = { ...held, renewed: false }
    expect(stepOf(infer, { ...changed, next: after })).toMatchObject({ label: '次の問いを開く' })
    expect(stepOf(infer, changed)).toMatchObject({
      title: '次の問いへ進む',
      label: '次の問いへ進む',
    })
    const following = { question: 'n', text: '天気を足すか', problem: '222222222222' }
    expect(stepOf(infer, { ...answered, next: following })).toMatchObject({
      to: 'problem',
      title: '次の問い「天気を足すか」へ進む',
    })
    expect(stepOf(infer, { ...answered, next: { ...following, problem: null } })).toMatchObject({
      to: 'theme',
      label: 'テーマの画面で続ける',
    })
  })

  it('前の問いで選んだモデルを使う問いでは, 推論の結果が出るまで, 段階が残っていても答えられる', () => {
    const borrows = { ...link, order: 2, borrows: true }
    const first = {
      to: 'answer',
      answered: false,
      borrows: true,
      label: '前の問いで選んだモデルで答える',
    }
    for (const infer of [mark('none'), mark('blocked'), mark('partial')]) {
      expect(stepOf(infer, borrows, mark('none'))).toMatchObject(first)
      expect(stepOf(infer, borrows, mark('stale'))).toMatchObject(first)
      expect(stepOf(infer, link, mark('none'))).toBeNull()
    }
    // 作り直したモデルの推論まで済めば, その結果で答える
    const done = mark('done', '', next('/results/r'))
    expect(stepOf(done, borrows)).toEqual(stepOf(done, link))
    expect(stepOf(done, borrows)).toMatchObject({ answered: false })
    expect(stepOf(mark('stale'), borrows)).toBeNull()
    // 答えた後は, 段階が残っていても, 次の問いへ進むことか見直しを出す
    const answered = { ...borrows, answered: true, review: false, next: null }
    expect(stepOf(mark('none'), answered, mark('none'))).toMatchObject({
      answered: true,
      borrows: true,
      label: '次の問いへ進む',
    })
    const renewed = { ...answered, review: true, renewed: true, decidable: true }
    expect(stepOf(mark('none'), renewed, mark('none'))).toMatchObject({
      title: '答えの元にするモデルが替わりました。',
      label: '答えを見直す',
    })
  })

  it('推論の結果を読めていれば, 結果があるかで, 選んだモデルで答えるかを決める', () => {
    const view = (items: unknown[]) =>
      read({
        id: '111111111111',
        parts: [],
        progress: { ...part({ data: mark('none') }), infer: mark('none') },
        part_progress: [],
        results: { items, more: false },
        theme: { ...link, borrows: true },
      })!
    expect(isBorrowing(view([]))).toBe(true)
    expect(isBorrowing(view([{ id: 'r', path: '/results/r' }]))).toBe(false)
  })

  it('テーマの値が無い応答と, 形の違う応答は, テーマに付いていないものとして読む', () => {
    for (const theme of [undefined, null, 'x', { goal: '売り切れ' }, { id: 'a', order: '1' }])
      expect(read({ id: '111111111111', theme })!.theme).toBeNull()
  })
})

describe('段のカードの頭の文', () => {
  const map = (values: Record<string, unknown>) =>
    parted(part(values), part()).partProgress[0]!.progress as PartProgress

  it('4 つとも未着手なら, まだ始めていない', () => {
    const none = mark('none', '書き出していません。')
    expect(partHeadline(map({ problem: none, data: none, model: none, train: none }))).toBe(
      'まだ始めていません。',
    )
  })

  it('一番先の未着手, 古い, 前提が不足の段階の短い文を出す', () => {
    expect(partHeadline(map({ data: mark('stale', '問題の答えが変わりました。') }))).toBe(
      '問題の答えが変わりました。',
    )
    // 短い文が無ければ状態から作る
    expect(partHeadline(map({ model: mark('none') }))).toBe(
      'モデルの作成・選定の段階はまだ始めていません。',
    )
  })

  it('前に動いている段階があれば, 動いていると出す', () => {
    expect(partHeadline(map({ data: mark('running'), model: mark('none') }))).toBe(
      'データの分析が動いています。',
    )
  })

  it('全て済みなら学習まで済んだと出し, 読めない段階が先にあれば決めない', () => {
    expect(partHeadline(map({}))).toBe('学習まで済みました。')
    expect(partHeadline(map({ data: null, model: mark('none') }))).toBeNull()
    expect(partHeadline(map({ train: null }))).toBeNull()
  })
})

describe('段の欄の選択肢と段のカードの題', () => {
  it('名前を「<段の順> 段目」の後に「」で囲んで付ける', () => {
    expect(partTitleOf(1, '傘')).toBe('2 段目「傘」')
    expect(partTitleOf(0, '天気')).toBe('1 段目「天気」')
  })

  it('名前が既定の「<段の順> 段目」なら, 番号が 2 つ並ばないよう名前を付けない', () => {
    expect(partTitleOf(0, '1 段目')).toBe('1 段目')
    expect(partTitleOf(2, '3 段目')).toBe('3 段目')
  })

  it('文の中の段の呼び名もカードの題と同じ形にする (並びに無い段は「「<名前>」の段」)', () => {
    const parts = ['1 段目', '傘']
    expect(partNameOf(parts, '1 段目')).toBe('1 段目')
    expect(partNameOf(parts, '傘')).toBe('2 段目「傘」')
    expect(partNameOf(parts, '天気')).toBe('「天気」の段')
  })

  it('段の並びは 2 つなら「と」でつなぎ, 3 つ以上は前を「、」で区切って最後だけ「と」でつなぐ', () => {
    expect(partListOf(['1 段目', '傘'])).toBe('1 段目と 2 段目「傘」')
    expect(partListOf(['1 段目', '傘', '天気'])).toBe('1 段目、2 段目「傘」と 3 段目「天気」')
    expect(partListOf(['天気', '2 段目', '3 段目', '傘'])).toBe(
      '1 段目「天気」、2 段目、3 段目と 4 段目「傘」',
    )
    expect(partListOf(['傘'])).toBe('1 段目「傘」')
    expect(partListOf([])).toBe('')
  })

  it('既定の形でも, 順と違う番号の名前は名前として付ける', () => {
    // 段を消して順が詰まると, 「2 段目」という名前の段が 1 番目に来る
    expect(partTitleOf(0, '2 段目')).toBe('1 段目「2 段目」')
  })
})

describe('時刻とジョブの状態の名前', () => {
  it('時刻は YYYY-MM-DD HH:MM で, 無ければ「-」', () => {
    expect(formatTime(null)).toBe('-')
    expect(formatTime('読めない')).toBe('読めない')
    expect(formatTime(new Date(2026, 11, 9, 8, 5).toISOString())).toBe('2026-12-09 08:05')
  })

  it('状態の名前はバックエンドの state_name を出し, 無ければ状態の値を出す', () => {
    const view = read({
      id: '111111111111',
      experiments: [
        {
          part: null,
          items: [
            { job: 'a', state: 'finishing', state_name: '終了処理中' },
            { job: 'b', state: 'queued' },
          ],
        },
      ],
    })
    expect(view?.experiments?.[0]?.items.map((item) => item.stateName)).toEqual([
      '終了処理中',
      'queued',
    ])
  })
})

describe('段のカードの頭の文 (前提の不足)', () => {
  it('前の段階が済んでいないための前提の不足だけなら, まだ始めていない', () => {
    const view = parted(
      part({
        problem: mark('none', '書き出していません。'),
        data: mark('blocked', 'データがありません。', { back: 'problem' }),
        model: mark('blocked', '', { back: 'problem' }),
        train: mark('blocked', '', { back: 'problem' }),
      }),
      part(),
    )
    expect(partHeadline(view.partProgress[0]!.progress)).toBe('まだ始めていません。')
  })
})

describe('始めたばかりの段', () => {
  it('4 つとも未着手 (前提の不足を含む) なら真で, 1 つでも済みか読めなければ偽', () => {
    const none = mark('none')
    const waiting = mark('blocked', '', { back: 'problem' })
    const view = parted(
      part({ problem: none, data: waiting, model: waiting, train: waiting }),
      part({ problem: none, data: null, model: none, train: none }),
    )
    expect(isPartUnstarted(view.partProgress[0]!.progress)).toBe(true)
    expect(isPartUnstarted(view.partProgress[1]!.progress)).toBe(false)
    expect(isPartUnstarted(parted(part(), part()).partProgress[0]!.progress)).toBe(false)
  })

  it('実験の名前を読む', () => {
    const view = read({
      id: '111111111111',
      experiments: [{ part: null, items: [{ job: 'a', name: '傘は5mm以上' }, { job: 'b' }] }],
    })
    expect(view?.experiments?.[0]?.items.map((item) => item.name)).toEqual(['傘は5mm以上', null])
  })
})

describe('段に分けた問題の推論の前提の不足', () => {
  const blocked = mark('blocked', '問題の設定が仕上がっていません。', { back: 'problem' })

  it('まだ済んでいない段があれば, 未着手として出す', () => {
    const none = mark('none')
    const waiting = mark('blocked', '', { back: 'problem' })
    const view = parted(
      part({ problem: none, data: waiting, model: waiting, train: waiting }),
      part(),
      blocked,
    )
    expect(isInferWaiting(view)).toBe(true)
    expect(waitingSummary('infer', view.progress!.infer!, true)).toBe(
      '全ての段の学習が済むと、段をつないで推論できます。',
    )
  })

  it('全ての段が済んだのに前提が不足なら, ユーザーが直す不足として出す', () => {
    expect(isInferWaiting(parted(part(), part(), blocked))).toBe(false)
  })

  it('段の並びにある段の進みが応答に足りなければ, 全ての段が済んだとみなさない', () => {
    const view = parted(part(), part(), blocked)
    const short = { ...view, partProgress: view.partProgress.slice(0, 1) }
    expect(isInferWaiting(short)).toBe(true)
  })

  it('前提が不足でなければ偽', () => {
    expect(isInferWaiting(parted(part({ train: mark('none') }), part()))).toBe(false)
  })

  it('段に分けていない段階の未着手の文は, 戻る段階の名前から作る', () => {
    const view = parted(part(), part())
    expect(waitingSummary('data', { ...view.progress!.problem!, back: 'problem' }, false)).toBe(
      '問題の設定の段階が済むと始められます。',
    )
    expect(waitingSummary('data', { ...view.progress!.problem!, back: null }, false)).toBe(
      '前の段階が済むと始められます。',
    )
  })
})

describe('古い段階より後ろの済みの段階として薄く出すか', () => {
  /** 推論の段階を見る */
  const infer = (view: Overview) => isDimmedDone(view.progress!, 'infer', view)

  it('段に分けた問題では, どこかの段に古い段階があれば済みの推論の段階を薄く出す', () => {
    const stale = mark('stale', '問題の答えが変わりました。')
    expect(infer(parted(part(), part({ data: stale }), DONE))).toBe(true)
    expect(infer(parted(part({ problem: stale }), part(), DONE))).toBe(true)
  })

  it('古い段階が無いか, 推論の段階が済みでなければ薄くしない', () => {
    const stale = mark('stale')
    expect(infer(parted(part(), part(), DONE))).toBe(false)
    expect(infer(parted(part({ data: stale }), part(), stale))).toBe(false)
    expect(infer(parted(part({ data: stale }), part()))).toBe(false)
  })

  it('問題のページの値がまだ無ければ, 5 つの段階の進捗だけで決める', () => {
    const view = parted(part(), part({ data: mark('stale') }), DONE)
    expect(isDimmedDone(view.progress!, 'infer', null)).toBe(false)
    const progress = { ...view.progress!, data: toProgress(mark('stale'))! }
    expect(isDimmedDone(progress, 'infer', null)).toBe(true)
    expect(isDimmedDone(progress, 'problem', null)).toBe(false)
  })
})

describe('次にすることの段の名前と読み上げの名前', () => {
  const base = {
    label: 'データセットを書き出す',
    detail: '',
    path: '/datasets',
    marked: true,
    opens: false,
  }

  it('段の段階なら段の名前を出し, 読み上げの名前に段と段階を入れる', () => {
    const step = { ...base, stage: 'data' as const, part: '傘' }
    expect(stepPartOf(step)).toBe('傘')
    const parts = ['1 段目', '傘']
    expect(stepButtonName(step, parts)).toBe(
      '2 段目「傘」で、データの分析の段階を開いて、データセットを書き出す',
    )
    // 段階を開くだけの既定の文は, 段階の名前を重ねない
    const opens = { ...step, label: 'データの分析を開く', opens: true }
    expect(stepButtonName(opens, parts)).toBe('2 段目「傘」で、データの分析を開く')
  })

  it('推論の段階と, 段の無い次にすることは段の名前を出さない', () => {
    expect(stepPartOf({ ...base, stage: 'infer', part: '傘' })).toBeNull()
    expect(stepButtonName({ ...base, stage: 'infer', part: '傘' }, ['傘'])).toBeUndefined()
    expect(stepPartOf({ ...base, stage: 'data', part: null })).toBeNull()
    expect(stepPartOf({ ...base, stage: null, part: '傘' })).toBeNull()
    expect(stepPartOf(null)).toBeNull()
  })
})

describe('stageProgressOf', () => {
  it('段が 1 つの問題は, 段を選ばない進みをそのまま使う', () => {
    const view = read({
      id: '222222222222',
      name: '解約',
      updated_at: null,
      broken: false,
      parts: [],
      progress: { ...part({ data: mark('stale') }), infer: mark('none') },
      part_progress: [],
      experiments: [],
      results: { items: [], more: false },
    })!
    expect(stageProgressOf(view, null)).toBe(view.progress)
    expect(stageProgressOf(view, null).data?.state).toBe('stale')
  })

  it('段に分けた問題は, 選んだ段の 4 つの段階に推論の段階を足す', () => {
    const view = parted(part({ data: mark('stale') }), part({ model: mark('none') }), DONE)
    const first = stageProgressOf(view, '1 段目')
    expect(first.data?.state).toBe('stale')
    expect(first.model?.state).toBe('done')
    expect(first.infer?.state).toBe('done')
    const second = stageProgressOf(view, '傘')
    expect(second.data?.state).toBe('done')
    expect(second.model?.state).toBe('none')
    expect(second.infer?.state).toBe('done')
  })

  it('まだ読めていない問題, 読めない問題, 無い段は全て null', () => {
    expect(stageProgressOf(null, null)).toEqual(EMPTY)
    const view = parted(part(), part())
    expect(stageProgressOf(view, '無い段')).toEqual(EMPTY)
    expect(stageProgressOf({ ...view, progress: null }, '傘')).toEqual(EMPTY)
  })
})

describe('latestExperimentOf', () => {
  const experiment = (job: string, startedAt: string | null): Experiment => ({
    job,
    state: 'completed',
    stateName: '完了',
    startedAt,
    name: null,
    model: null,
    verdict: { level: null, reason: null },
    path: null,
  })
  const group = (part: string | null, ...items: Experiment[]) => ({
    part,
    items,
    more: false,
    path: null,
  })

  it('段ごとの先頭のうち, 起動の時刻が最も新しい実験を段の名前と一緒に返す', () => {
    const found = latestExperimentOf([
      group('天気', experiment('a', '2026-12-10T08:00:00'), experiment('b', '2026-12-13T08:00:00')),
      group('傘', experiment('c', '2026-12-12T08:00:00')),
    ])
    expect(found?.item.job).toBe('c')
    expect(found?.part).toBe('傘')
  })

  it('時刻の読めない実験は古いものとして扱い, 実験が無ければ null', () => {
    expect(
      latestExperimentOf([group(null, experiment('a', null)), group('傘', experiment('b', 'x'))])
        ?.item.job,
    ).toBe('a')
    expect(
      latestExperimentOf([
        group(null, experiment('a', null)),
        group('傘', experiment('b', '2026-12-01')),
      ])?.item.job,
    ).toBe('b')
    expect(latestExperimentOf([group(null)])).toBeNull()
    expect(latestExperimentOf(null)).toBeNull()
  })
})

describe('isFailedResult', () => {
  const result = (
    conclusion: InferResult['conclusion']['level'],
    verdict: InferResult['verdict']['level'],
  ) =>
    ({
      id: 'r',
      createdAt: null,
      part: null,
      chained: false,
      answerPart: null,
      decided: null,
      verdict: { level: verdict, reason: null },
      conclusion: { level: conclusion, label: null, head: null },
      caution: null,
      path: null,
    }) satisfies InferResult

  it('結論が失敗か, 学習の評価が赤なら失敗', () => {
    expect(isFailedResult(result('bad', 'good'))).toBe(true)
    expect(isFailedResult(result('good', 'bad'))).toBe(true)
    expect(isFailedResult(result('unclear', 'unclear'))).toBe(false)
    expect(isFailedResult(result(null, null))).toBe(false)
  })
})
