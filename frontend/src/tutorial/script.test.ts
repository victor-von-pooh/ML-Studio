import {
  REDO_EXPERIMENT_NAME,
  SECOND_PART_NAME,
  TRIAL_MISS_COST,
  TRIAL_MISS_COST_ELSE,
  UMBRELLA_ANSWERS,
  UMBRELLA_NAME,
  umbrellaAnswer,
} from './answers'
import { CHAPTERS } from './chapters'
import { GuideMismatch, selectValue } from './driver'
import {
  APPENDIX_GUIDE,
  CHAPTER0_GUIDE,
  CHAPTER1_GUIDE,
  CHAPTER2_GUIDE,
  CHAPTER7_GUIDE,
} from './reading'
import {
  ACCEPT_TEXTS,
  CHAPTER3_GUIDE,
  CHAPTER3_PARTS,
  deriveValueField,
  exportFirst,
  shapeFirst,
  type GuideStep,
  CHAPTER4_GUIDE,
  CHAPTER4_PARTS,
  CHAPTER5_GUIDE,
  CHAPTER6_GUIDE,
  CHAPTER6_PARTS,
  answerQuestion,
  changesCard,
  chapter6Place,
  gapRow,
  missField,
  OVERWRITE_DATASET_TEXTS,
  OVERWRITE_MODEL_TEXTS,
  OVERWRITE_TEXTS,
  PICK_TEXTS,
  TRAINING_TEXTS,
  REDO_TRAINING_TEXTS,
  SETTLE_TEXT,
  partButton,
  reshapeButton,
  secondPartDerive,
  statusChanged,
  trialCheck,
  conclusionCard,
  finalAnswer,
  inferEntry,
  lossLine,
  missingBundle,
  readingState,
  CHAPTER5_PARTS,
  HELD_TEXTS,
  INFERRING_TEXTS,
  PICK_SOURCE_TEXTS,
  PROCEED_TEXTS,
  UNREADABLE_TEXTS,
  answerTable,
  latestAnswer,
  bundleField,
  readableLine,
  verdictLabel,
  currentSection,
  guideFor,
  guideText,
  joinParts,
  type GuidePart,
  openedProblem,
  openedProject,
  launchLink,
  modelEntry,
  trainEntry,
  verdictCard,
  type GuideContext,
} from './script'

/** 光らせずにすぐ入れて押す, テスト用の案内の部品 */
/** 待つ間の文 (1 つの文か文の配列) を 1 つの文字列にする */
function joined(text: string | readonly string[]): string {
  return typeof text === 'string' ? text : text.join('')
}

function fakeContext(pressed: string[]): GuideContext {
  return {
    signal: new AbortController().signal,
    doc: document,
    say: async () => {},
    cue: () => {},
    jump: () => {},
    point: async () => {},
    type: async (element, text) => {
      element.value = text
    },
    press: async (element) => {
      pressed.push(element.textContent?.trim() || element.getAttribute('value') || element.id)
      element.click()
    },
    choose: async (element, value) => {
      selectValue(element, value)
    },
    waitUser: async () => {},
    memo: { problem: null },
  }
}

describe('画面の案内の台本', () => {
  beforeEach(() => {
    document.body.innerHTML = ''
  })

  it('0 章から 7 章と付録の全てに台本があり, 手順の文は「。」で閉じ, 欄の手順の行を指す', () => {
    expect(guideFor(0)).toBe(CHAPTER0_GUIDE)
    expect(guideFor(1)).toBe(CHAPTER1_GUIDE)
    expect(guideFor(2)).toBe(CHAPTER2_GUIDE)
    expect(guideFor(3)).toBe(CHAPTER3_GUIDE)
    expect(guideFor(4)).toBe(CHAPTER4_GUIDE)
    expect(guideFor(5)).toBe(CHAPTER5_GUIDE)
    expect(guideFor(6)).toBe(CHAPTER6_GUIDE)
    expect(guideFor(7)).toBe(CHAPTER7_GUIDE)
    expect(guideFor(null)).toBe(APPENDIX_GUIDE)
    expect(guideFor(8)).toBeNull()
    for (const [number, guide] of [
      [0, CHAPTER0_GUIDE],
      [1, CHAPTER1_GUIDE],
      [2, CHAPTER2_GUIDE],
      [3, CHAPTER3_GUIDE],
      [4, CHAPTER4_GUIDE],
      [5, CHAPTER5_GUIDE],
      [6, CHAPTER6_GUIDE],
      [7, CHAPTER7_GUIDE],
      [null, APPENDIX_GUIDE],
    ] as const) {
      const chapter = CHAPTERS.find((item) => item.number === number)!
      for (const step of guide) {
        expect(step.lines.length).toBeGreaterThan(0)
        for (const line of step.lines) {
          expect(line).toMatch(/。$/)
          expect(line).not.toMatch(/[^ -~], |[^ -~]\. /)
          // 「。」の後に括弧を続けない
          expect(line).not.toMatch(/。[ (（]/)
        }
        if (step.panelStep === null) continue
        expect(step.panelStep).toBeGreaterThanOrEqual(0)
        expect(step.panelStep).toBeLessThan(chapter.steps.length)
      }
      // 最後の手順だけが使う人に任せる手順
      expect(guide.map((step) => step.handOff === true)).toEqual(
        guide.map((_, index) => index === guide.length - 1),
      )
    }
    // 4 章は 2 つの段で同じ区切り (書き出す, …, 判定を読む) を使い, 判定を読む区切りは段ごとに 1 つ
    expect(
      CHAPTER4_PARTS.flat().filter((part) => part.lines[0] === '判定のカードを読みます。'),
    ).toHaveLength(2)
  })

  it('3 章の案内は, 欄の手順の見出し 1 つに 1 つの手順を当て, 見出しを前へ戻らない', () => {
    const chapter = CHAPTERS.find((item) => item.number === 3)!
    expect(chapter.steps).toHaveLength(9)
    // 最後に止まる手順のほかは, 見出しの順に 1 つずつ
    expect(CHAPTER3_GUIDE.map((step) => step.panelStep)).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 8, 8])
    expect(CHAPTER3_PARTS).toHaveLength(chapter.steps.length)
    for (const [index, parts] of CHAPTER3_PARTS.entries())
      expect(CHAPTER3_GUIDE[index]!.lines).toEqual(parts.flatMap((part) => part.lines))
  })

  it('4 章の案内は, 欄の手順の見出し 1 つに 1 つの手順を当て, 見出しが前へ戻らない', () => {
    const chapter = CHAPTERS.find((item) => item.number === 4)!
    expect(chapter.steps.map((step) => step.heading)).toEqual([
      '1 段目のデータの画面を開く',
      '学習のプロジェクトへ書き出す',
      '入力と出力を作る',
      '学習を始める',
      '判定を見る',
      '2 段目のデータの画面を開く',
      '2 段目も学習まで進める',
      '2 段目の判定を見る',
    ])
    // 最後に止まる手順のほかは, 見出しの順に 1 つずつ
    expect(CHAPTER4_GUIDE.map((step) => step.panelStep)).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 7])
    expect(CHAPTER4_PARTS).toHaveLength(chapter.steps.length)
    for (const [index, parts] of CHAPTER4_PARTS.entries())
      expect(CHAPTER4_GUIDE[index]!.lines).toEqual(parts.flatMap((part) => part.lines))
    // 2 段目は, 1 段目の書き出しから学習の開始までと同じ区切りを 1 つの見出しにまとめる
    const [, firstExport, model, start, , , second] = CHAPTER4_PARTS
    expect(second!.slice(1)).toEqual([...model!, ...start!])
    expect(second![0]!.lines.slice(1)).toEqual(
      firstExport![0]!.lines.map((line) => line.replace('1 段目', '2 段目')),
    )
  })

  it('区切りをつないだ手順は, 区切りの文の番号を直し, 何もしなかった区切りの文を流さない', async () => {
    const calls: string[] = []
    const part = (lines: string[], work: boolean): GuidePart => ({
      lines,
      target: () => null,
      run: async (ctx) => {
        if (!work) return
        ctx.cue(1)
        await ctx.press(document.body)
        await ctx.say(0)
      },
    })
    const step = joinParts(
      [part(['a。', 'b。'], true), part(['c。', 'd。'], false), part(['e。', 'f。'], true)],
      0,
    )
    expect(step.lines).toEqual(['a。', 'b。', 'c。', 'd。', 'e。', 'f。'])
    const ctx = fakeContext([])
    ctx.say = async (line) => void calls.push(`say ${line}`)
    ctx.cue = (line) => void calls.push(`cue ${line}`)
    ctx.jump = (line) => void calls.push(`jump ${line}`)
    ctx.press = async () => void calls.push('press')
    await step.run(ctx)
    expect(calls).toEqual([
      // 1 つ目の区切り: 頼まれた文は操作を始めるときに流し, 終えたら残りの文を出す
      'cue 1',
      'press',
      'say 0',
      'say 1',
      // 2 つ目の区切りは何もしなかったので文を出さない. 3 つ目は c と d を飛ばして e から出す
      'jump 4',
      'say 4',
      'cue 5',
      'press',
      'say 4',
      'say 5',
    ])
    // 最後の区切りが何もしなかったときは, 最後の文へ飛ぶ
    calls.length = 0
    await joinParts([part(['a。'], true), part(['b。', 'c。'], false)], 0).run(ctx)
    expect(calls).toEqual(['cue 0', 'press', 'say 0', 'say 0', 'jump 2'])
    // 区切りが操作を始める前に飛ぶよう頼んだときは, 区切りの最初の文を出してから飛ぶ
    calls.length = 0
    const skip: GuidePart = {
      lines: ['b。', 'c。', 'd。'],
      target: () => null,
      run: async (inner) => {
        inner.jump(2)
        await inner.say(2)
      },
    }
    await joinParts([part(['a。'], true), skip], 0).run(ctx)
    expect(calls).toEqual([
      'cue 0',
      'press',
      'say 0',
      'say 0',
      'jump 1',
      'say 1',
      'jump 3',
      'say 3',
      'say 3',
    ])
  })

  it('区切りをつないだ手順が止まったら, 続けるときは止まった区切りから流し, 前の区切りの文も出さない', async () => {
    const ran: string[] = []
    let fail = true
    const part = (name: string, lines: string[], stop = false): GuidePart => ({
      lines,
      target: () => null,
      run: async (ctx) => {
        ran.push(name)
        await ctx.press(document.body)
        if (stop && fail) throw new GuideMismatch('止まった')
      },
    })
    const step = joinParts(
      [part('a', ['a。']), part('b', ['b1。', 'b2。'], true), part('c', ['c。'])],
      4,
    )
    const ctx = fakeContext([])
    const shown: number[] = []
    ctx.say = async (line) => void shown.push(line)
    // 初めは 1 つ目の区切りから流し, 2 つ目の区切りで止まる
    expect(step.firstLine?.(ctx.memo, document)).toBe(0)
    await expect(step.run(ctx)).rejects.toThrow('止まった')
    expect(ran).toEqual(['a', 'b'])
    expect(ctx.memo.resume).toEqual({ step: 4, part: 1 })
    // 続けるときは, 2 つ目の区切りの最初の文から出し, 1 つ目の区切りは流さない
    expect(step.firstLine?.(ctx.memo, document)).toBe(1)
    ran.length = 0
    shown.length = 0
    fail = false
    await step.run(ctx)
    expect(ran).toEqual(['b', 'c'])
    expect(Math.min(...shown)).toBe(2)
    // 最後まで終えたら覚えた区切りを消す
    expect(ctx.memo.resume).toBeUndefined()
    expect(step.firstLine?.(ctx.memo, document)).toBe(0)
  })

  it('止まった区切りに要る画面が止めた後に無くなっていれば, 続けるときは流せる区切りまで戻り, 戻った区切りの決めた文から出す', async () => {
    const ran: string[] = []
    let ready = true
    const part = (name: string, lines: string[], extra: Partial<GuidePart> = {}): GuidePart => ({
      lines,
      target: () => null,
      run: async () => void ran.push(name),
      ...extra,
    })
    const step = joinParts(
      [
        part('a', ['a。']),
        part('b', ['b1。', 'b2。', 'b3。'], { resumeLine: () => 2 }),
        part('c', ['c。'], { resumable: () => ready }),
        part('d', ['d。'], { resumable: () => ready }),
      ],
      3,
    )
    const ctx = fakeContext([])
    // 4 つ目の区切りで止まった
    ctx.memo.resume = { step: 3, part: 3 }
    // 画面が残っていれば, 止まった区切りの最初の文から出す
    expect(step.firstLine?.(ctx.memo, document)).toBe(5)
    expect(ctx.memo.resume).toEqual({ step: 3, part: 3 })
    // 画面が無くなっていれば, 流せる区切り (2 つ目) まで戻り, その区切りが決めた文から出す
    ready = false
    expect(step.firstLine?.(ctx.memo, document)).toBe(3)
    expect(ctx.memo.resume).toEqual({ step: 3, part: 1 })
    // 流すときも, 戻った区切りから流す (続ける前に画面が戻っても, 文と合わせて同じ区切りから)
    ready = true
    await step.run(ctx)
    expect(ran).toEqual(['b', 'c', 'd'])
    expect(ctx.memo.resume).toBeUndefined()
    // 止まっていない手順では区切りを戻さない
    expect(step.firstLine?.(ctx.memo, document)).toBe(0)
  })

  it('区切りをつないだ手順で最初に押す所は, 待つ間は最初の区切りの物, 続けるときは止まった区切りの物', async () => {
    document.body.innerHTML =
      '<button id="a">a</button><button id="a-first">a の最初</button><button id="b">b</button><select id="s"><option value="x">x</option></select>'
    const byId = (id: string) => () => document.getElementById(id)
    const seen: (string | undefined)[] = []
    const calls: string[] = []
    let fail = true
    let step: GuideStep
    const parts: GuidePart[] = [
      { lines: ['a。'], target: byId('a'), firstTarget: byId('a-first'), run: async () => {} },
      {
        lines: ['b1。', 'b2。'],
        target: byId('b'),
        run: async (ctx) => {
          // 続けたときは, まだ何も指していない間, 止まった区切りで最初に押す所を光らせる
          seen.push(step.firstTarget?.(document)?.id)
          await ctx.choose(document.getElementById('s') as HTMLSelectElement, 'x')
          if (fail) throw new GuideMismatch('止まった')
        },
      },
    ]
    step = joinParts(parts, 2)
    // 「次へ」を待つ間は, 最初の区切りの firstTarget (無ければ target)
    expect(step.firstTarget?.(document)?.id).toBe('a-first')
    expect(joinParts(parts.slice(1), 2).firstTarget?.(document)?.id).toBe('b')
    const ctx = fakeContext([])
    ctx.say = async (line, near) => void calls.push(`say ${line} ${near?.id ?? ''}`)
    ctx.choose = async () => void calls.push('choose')
    ctx.jump = (line) => void calls.push(`jump ${line}`)
    await expect(step.run(ctx)).rejects.toThrow('止まった')
    // 選ぶ操作でも, 区切りの最初の文を, 区切りで最初に押す所と一緒に先に出す
    expect(calls).toEqual(['jump 1', 'say 1 b', 'choose'])
    fail = false
    seen.length = 0
    await step.run(ctx)
    expect(seen).toEqual(['b'])
    // 流し終えたら, また最初の区切りの物に戻る
    expect(step.firstTarget?.(document)?.id).toBe('a-first')
  })

  it('3 章と 4 章の文は, 使う人を待つ間の文も, 30 字ほどまでで, 1 つの文に「。」を 1 つだけ置く', () => {
    const lines = [
      ...CHAPTER3_GUIDE.flatMap((step) => step.lines),
      ...PICK_TEXTS.flat(),
      ...ACCEPT_TEXTS,
      ...OVERWRITE_TEXTS,
      ...CHAPTER4_GUIDE.flatMap((step) => step.lines),
      ...OVERWRITE_DATASET_TEXTS,
      ...OVERWRITE_MODEL_TEXTS,
      ...TRAINING_TEXTS,
      SETTLE_TEXT,
    ]
    for (const line of lines) {
      // 英字の列の名前は日本語の字より幅が狭いので, 3 字を 2 字に数える
      const ascii = (line.match(/[ -~]/g) ?? []).length
      expect(Array.from(line).length - ascii / 3, line).toBeLessThanOrEqual(30)
      expect(line.match(/。/g), line).toHaveLength(1)
    }
  })

  it('3 章から 6 章では, 手順の最後の文を押す文にしない', () => {
    // 最後の文は「次へ」を待つ間も出しておき, その間は吹き出しが次の手順で最初に押す所へ移る. 押す文のまま
    // 残すと, 吹き出しの文と光らせる所が食い違う. 押す文のほかに, 「〜が開きます。」のように, これから画面が
    // 替わることを語る文も拾う. 章の最後の止まる手順は, 次の手順が無いので除く
    for (const guide of [CHAPTER3_GUIDE, CHAPTER4_GUIDE, CHAPTER5_GUIDE, CHAPTER6_GUIDE])
      for (const step of guide.slice(0, -1)) {
        const last = step.lines.at(-1)!
        expect(last, last).not.toMatch(
          /(押し|選び|入れ|入り|開き|答え|進み|書き出し|戻り|替え|足し|確認し|読み)ます。$/,
        )
      }
  })

  it('付録の答えは問いごとに 1 つ', () => {
    const ids = UMBRELLA_ANSWERS.map(([id]) => id)
    expect(new Set(ids).size).toBe(ids.length)
    expect(umbrellaAnswer('issue.owner')).toBe('自分')
    expect(umbrellaAnswer('無い問い')).toBeUndefined()
  })

  it('節の見出しから今の節を読み, 「調整する」の欄の見出しは除く', () => {
    document.body.innerHTML = '<h2>2. 解けたと言える指標の任意の問い</h2><h2>3. 課題の分解</h2>'
    expect(currentSection(document)).toBe(3)
    document.body.innerHTML = '<h2>要点</h2>'
    expect(currentSection(document)).toBeNull()
  })

  it('文の問いは入れてから一番近い「確定」を押す', async () => {
    document.body.innerHTML = `
      <div><input id="q-issue.owner" /><button>確定</button></div>
      <div><input id="q-issue.current" /><button>確定</button></div>`
    const pressed: string[] = []
    await answerQuestion(fakeContext(pressed), 'issue.owner')
    expect((document.getElementById('q-issue.owner') as HTMLInputElement).value).toBe('自分')
    expect(pressed).toEqual(['確定'])
  })

  it('選択肢の問いは付録の値の選択肢を選ぶ', async () => {
    document.body.innerHTML = `
      <div role="radiogroup">
        <input type="radio" id="q-ml.use" name="ml.use" value="true" />
        <input type="radio" name="ml.use" value="false" />
      </div>`
    const pressed: string[] = []
    await answerQuestion(fakeContext(pressed), 'ml.use')
    const yes = document.querySelector<HTMLInputElement>('input[value="true"]')!
    expect(yes.checked).toBe(true)
    expect(pressed).toEqual(['true'])
  })

  it('3 の節の要因と施策は行ごとに入れ, チェックを入れて「保存」を押す', async () => {
    document.body.innerHTML = `
      <div>
        <textarea id="q-decomposition" aria-label="要因 1"></textarea>
        <textarea aria-label="施策 1"></textarea>
        <input type="checkbox" aria-label="1 行目を機械学習で手伝う" />
        <button>行を足す</button><button>保存</button>
      </div>`
    const pressed: string[] = []
    await answerQuestion(fakeContext(pressed), 'decomposition')
    expect(document.querySelector<HTMLTextAreaElement>('[aria-label="施策 1"]')!.value).toBe(
      '3 日後の天気を予測して傘が要るかを決める',
    )
    expect(document.querySelector<HTMLInputElement>('input[type="checkbox"]')!.checked).toBe(true)
    expect(pressed.at(-1)).toBe('保存')
  })

  it('付録に答えの無い流れの任意の問いは「答えない」を押し, それも無ければ理由を出して止まる', async () => {
    document.body.innerHTML =
      '<div><input id="q-issue.kpi.target" /><button>答えない</button></div>'
    const pressed: string[] = []
    await answerQuestion(fakeContext(pressed), 'issue.kpi.target')
    expect(pressed).toEqual(['答えない'])
    document.body.innerHTML =
      '<div><input id="q-issue.kpi.target" /><label id="t-issue.kpi.target">今の値</label></div>'
    await expect(answerQuestion(fakeContext([]), 'issue.kpi.target')).rejects.toThrow(GuideMismatch)
    await expect(answerQuestion(fakeContext([]), 'issue.kpi.target')).rejects.toThrow(
      '「今の値」の答えが付録にありません (issue.kpi.target)。',
    )
  })
  it('開いている問題の識別子を URL から読み, 問題の画面でなければ null を返す', () => {
    window.history.replaceState(null, '', '/problem/problems/abc%20d')
    expect(openedProblem(document)).toBe('abc d')
    window.history.replaceState(null, '', '/problem/')
    expect(openedProblem(document)).toBeNull()
  })

  it('案内が作っていない問題の画面では, 答えを入れずに理由を出して止まる', async () => {
    window.history.replaceState(null, '', '/problem/problems/mine')
    document.body.innerHTML = '<div><input id="q-issue.owner" /><button>確定</button></div>'
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    const answerStep = CHAPTER3_GUIDE[1]!
    await expect(answerStep.run(ctx)).rejects.toThrow('案内で作った問題が開いていません。')
    expect(pressed).toEqual([])
    expect(document.querySelector<HTMLInputElement>('input')!.value).toBe('')
    window.history.replaceState(null, '', '/')
  })

  it('機械学習を使うと答える手順は, 既に答えてあれば「機械学習を使いますか」に答える文も「はい」を選ぶ文も出さずに最後の文へ飛ぶ', async () => {
    const useStep = CHAPTER3_PARTS.flat().find((step) =>
      step.lines.includes('「はい」を選びます。'),
    )!
    const record = (pressed: string[]) => {
      const ctx = fakeContext(pressed)
      ctx.memo.problem = 'p1'
      const said: number[] = []
      const cued: number[] = []
      const jumped: number[] = []
      ctx.say = async (line) => void said.push(line)
      ctx.cue = (line) => void cued.push(line)
      ctx.jump = (line) => void jumped.push(line)
      return { ctx, said, cued, jumped }
    }
    window.history.replaceState(null, '', '/problem/problems/p1')
    // 答えてあれば, 次に答える問いは 1 段目の成果物
    document.body.innerHTML = `<h2>5. 作るもの</h2>
      <div><p id="n-ml.parts.0.keeps">次に答える問い</p></div>`
    const answered = record([])
    await useStep.run(answered.ctx)
    expect(answered.said).toEqual([])
    expect(answered.cued).toEqual([])
    expect(answered.jumped).toEqual([useStep.lines.length - 1])
    // 答えていなければ, 答える文を出してから「はい」を選ぶ
    document.body.innerHTML = `<h2>5. 作るもの</h2>
      <div><p id="n-ml.use">次に答える問い</p><div role="radiogroup">
        <input type="radio" id="q-ml.use" name="ml.use" value="true" />
        <input type="radio" name="ml.use" value="false" />
      </div></div>`
    document.querySelector('input[value="true"]')!.addEventListener('click', () => {
      document.querySelector('p[id^="n-"]')!.id = 'n-ml.parts.0.keeps'
    })
    const pressed: string[] = []
    const fresh = record(pressed)
    await useStep.run(fresh.ctx)
    expect(fresh.said).toEqual([1])
    expect(fresh.cued).toEqual([2])
    expect(fresh.jumped).toEqual([])
    expect(pressed).toEqual(['true'])
    window.history.replaceState(null, '', '/')
  })

  it('列を選ぶ問いは列ごとにチェックを入れてから「選び終えた」を押す', async () => {
    document.body.innerHTML = `
      <div>
        <fieldset>
          <label><input type="checkbox" id="q-ml.parts.0.target.extra" />humidity</label>
          <label><input type="checkbox" />pressure</label>
          <label><input type="checkbox" />rain</label>
        </fieldset>
        <button>選び終えた</button>
      </div>`
    const pressed: string[] = []
    await answerQuestion(fakeContext(pressed), 'ml.parts.0.target.extra')
    const checked = Array.from(document.querySelectorAll<HTMLInputElement>('input'))
      .filter((box) => box.checked)
      .map((box) => box.closest('label')!.textContent)
    expect(checked).toEqual(['humidity', 'pressure'])
    expect(pressed.at(-1)).toBe('選び終えた')
  })

  it('段のつなぎは前の段の出力の列ごとに入れる列を書き, 「保存」を押す', async () => {
    document.body.innerHTML = `
      <div><ul>
        <li><input id="q-ml.parts.1.from-1 段目-temp_mean" /></li>
        <li><input id="q-ml.parts.1.from-1 段目-humidity" /></li>
        <li><input id="q-ml.parts.1.from-1 段目-pressure" /></li>
        <li><input id="q-ml.parts.1.from-1 段目-rain" /></li>
      </ul><button>保存</button></div>`
    const pressed: string[] = []
    await answerQuestion(fakeContext(pressed), 'ml.parts.1.from')
    const values = Array.from(document.querySelectorAll<HTMLInputElement>('input')).map(
      (input) => input.value,
    )
    expect(values).toEqual(['temp_mean', 'humidity', 'pressure', ''])
    expect(pressed).toEqual(['保存'])
  })

  it('損得の問いは型を選んでから欄に入れ, 「保存」を押す', async () => {
    document.body.innerHTML = `
      <div>
        <select id="q-action.decision"><option value="">型を選ぶ</option><option value="triage">振り分ける</option></select>
        <input id="d-action.decision-miss_cost" />
        <input id="d-action.decision-false_alarm_cost" />
        <button>保存</button>
      </div>`
    const pressed: string[] = []
    await answerQuestion(fakeContext(pressed), 'action.decision')
    expect((document.getElementById('q-action.decision') as HTMLSelectElement).value).toBe('triage')
    expect((document.getElementById('d-action.decision-miss_cost') as HTMLInputElement).value).toBe(
      '5',
    )
    expect(
      (document.getElementById('d-action.decision-false_alarm_cost') as HTMLInputElement).value,
    ).toBe('1')
    expect(pressed).toEqual(['保存'])
  })

  it('書き出すダイアログに「それでも書き出す」のチェックがあれば, 使う人が入れるのを待ってから書き出す', async () => {
    window.history.replaceState(null, '', '/problem/problems/p1')
    document.body.innerHTML = `
      <dialog open aria-label="学習のプロジェクトを書き出す">
        <label><input type="checkbox" />それでも書き出す (一覧を確認した)</label>
        <button>答えていない問いが残ったまま書き出して次の段階へ</button>
      </dialog>`
    const pressed: string[] = []
    const asked: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    ctx.waitUser = async (target, text, done) => {
      asked.push(joined(text))
      // 光らせるのはチェックボックス. 使う人がチェックを入れたことにする
      const box = target(document) as HTMLInputElement
      box.checked = true
      expect(done()).toBe(true)
    }
    const go = document.querySelector('button')!
    go.addEventListener('click', () => window.history.replaceState(null, '', '/data/sources'))
    const exportStep = CHAPTER3_PARTS.flat().find((step) =>
      guideText(step).includes('「書き出して次の段階へ」を押します。'),
    )!
    await exportStep.run(ctx)
    expect(asked).toHaveLength(1)
    expect(asked[0]).toContain('「それでも書き出す」にチェックを入れてください。')
    expect(pressed).toEqual(['答えていない問いが残ったまま書き出して次の段階へ'])
    window.history.replaceState(null, '', '/')
  })

  it('書き出す場所に前のファイルがあって書き出せなければ, 使う人が「上書きする」にチェックを入れるのを待って書き出し直す', async () => {
    window.history.replaceState(null, '', '/problem/problems/p1')
    document.body.innerHTML = `
      <dialog open aria-label="学習のプロジェクトを書き出す">
        <label><input type="checkbox" />既にあるファイル (problem.yaml) を上書きする</label>
        <p id="note"></p>
        <button>書き出して次の段階へ</button>
      </dialog>`
    const box = document.querySelector<HTMLInputElement>('input')!
    document.querySelector('button')!.addEventListener('click', () => {
      if (box.checked) window.history.replaceState(null, '', '/data/sources')
      else
        document.getElementById('note')!.textContent =
          '同じ名前のファイルがあるので書き出せませんでした。'
    })
    const pressed: string[] = []
    const asked: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    ctx.waitUser = async (target, text, done) => {
      asked.push(joined(text))
      expect(target(document)).toBe(box)
      expect(done()).toBe(false)
      box.checked = true
      expect(done()).toBe(true)
    }
    const exportStep = CHAPTER3_PARTS.flat().find((step) =>
      guideText(step).includes('「書き出して次の段階へ」を押します。'),
    )!
    await exportStep.run(ctx)
    expect(asked).toEqual([expect.stringContaining('「上書きする」にチェックを入れてください。')])
    expect(pressed).toEqual(['書き出して次の段階へ', '書き出して次の段階へ'])
    expect(window.location.pathname).toBe('/data/sources')
    window.history.replaceState(null, '', '/')
  })

  it('案内が作っていない問題の書き出すダイアログは書き出さずに理由を出して止まる', async () => {
    window.history.replaceState(null, '', '/problem/problems/mine')
    document.body.innerHTML = `
      <dialog open aria-label="学習のプロジェクトを書き出す">
        <button>書き出して次の段階へ</button>
      </dialog>`
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    const exportStep = CHAPTER3_PARTS.flat().find((step) =>
      guideText(step).includes('「書き出して次の段階へ」を押します。'),
    )!
    await expect(exportStep.run(ctx)).rejects.toThrow('案内で作った問題が開いていません。')
    expect(pressed).toEqual([])
    window.history.replaceState(null, '', '/')
  })

  it('ファイルを選ぶのを待つ間に使う人が別の節を開いても, 選んだとは取らずに待ち続ける', async () => {
    window.history.replaceState(null, '', '/problem/problems/p1')
    const nav = '<nav aria-label="問いの節"><button>1 課題</button><button>5 解き方</button></nav>'
    const section1 = `${nav}<h2>1. 課題</h2><input id="q-issue.owner" />`
    const section5 = (next: string) => `${nav}<h2>5. 解き方</h2>
      <div><p id="n-${next}">次に答える問い</p><input id="q-data.source" /><button>データを入れる</button></div>`
    const show = (html: string) => {
      document.body.innerHTML = html
      for (const button of Array.from(document.querySelectorAll('nav button')))
        button.addEventListener('click', () =>
          show(button.textContent!.startsWith('5') ? section5('data.source') : section1),
        )
      const open = Array.from(document.querySelectorAll('button')).find(
        (button) => button.textContent === 'データを入れる',
      )
      open?.addEventListener('click', () =>
        document.body.insertAdjacentHTML(
          'beforeend',
          '<dialog open aria-label="手元のデータを選ぶ"><input aria-label="パス" /></dialog>',
        ),
      )
    }
    // 使う人が 1 の節を開いた所から始める
    show(section1)
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    const seen: boolean[] = []
    ctx.waitUser = async (_target, _text, done) => {
      // ダイアログを閉じて 1 の節を開いた (次に答える問いの表示が見えない) 間は, 選んだとは取らない
      show(section1)
      seen.push(done())
      // 5 の節へ戻ってファイルを選び, 手元のデータの問いに答えが入った
      show(section5('ml.parts.0.information.known'))
      seen.push(done())
    }
    const pickStep = CHAPTER3_PARTS.flat().find((step) =>
      guideText(step).includes('ファイルを選ぶダイアログが開きます'),
    )!
    await pickStep.run(ctx)
    // 初めに 5 の節を開いてから「データを入れる」を押す
    expect(pressed).toEqual(['5 解き方', 'データを入れる'])
    expect(seen).toEqual([false, true])
    window.history.replaceState(null, '', '/')
  })

  it('「データを入れる」を押した後の間に使う人がファイルを選び終えていれば, 止まらずに進み, 開くと伝える文を飛ばす', async () => {
    window.history.replaceState(null, '', '/problem/problems/p1')
    const pickStep = CHAPTER3_PARTS.flat().find((step) =>
      guideText(step).includes('ファイルを選ぶダイアログが開きます'),
    )!
    for (const fast of [false, true]) {
      document.body.innerHTML = `<nav aria-label="問いの節"><button>5 解き方</button></nav>
        <h2>5. 解き方</h2>
        <div><p id="n-data.source">次に答える問い</p><input id="q-data.source" /><button>データを入れる</button></div>`
      const open = Array.from(document.querySelectorAll('button')).find(
        (button) => button.textContent === 'データを入れる',
      )!
      open.addEventListener('click', () => {
        document.body.insertAdjacentHTML(
          'beforeend',
          '<dialog open aria-label="手元のデータを選ぶ"><input aria-label="パス" /></dialog>',
        )
        if (!fast) return
        // 押した後の間に使う人がファイルを選び, 読み方を決めるダイアログが開いた
        document.querySelector('dialog')!.remove()
        document.body.insertAdjacentHTML(
          'beforeend',
          '<dialog open aria-label="読み方を決める: data.csv"><button>作る列を足す</button></dialog>',
        )
      })
      const pressed: string[] = []
      const calls: string[] = []
      const ctx = fakeContext(pressed)
      ctx.memo.problem = 'p1'
      ctx.say = async (line) => void calls.push(`say ${line}`)
      ctx.jump = (line) => void calls.push(`jump ${line}`)
      ctx.waitUser = async (_target, _text, done) => void calls.push(`wait ${done()}`)
      await pickStep.run(ctx)
      expect(pressed).toEqual(['データを入れる'])
      // 選び終えていれば, 「ファイルを選ぶダイアログが開きます。」(2) を飛ばし, 待つ文も出さない
      expect(calls).toEqual(
        fast
          ? ['say 1', 'jump 3', 'say 3', 'wait true']
          : ['say 1', 'say 2', 'say 3', 'wait false'],
      )
    }
    window.history.replaceState(null, '', '/')
  })

  it('「データを入れる」を押した後の間に使う人がファイルを選ばずにダイアログを閉じたら, 止まらずに「データを入れる」を光らせて待つ', async () => {
    window.history.replaceState(null, '', '/problem/problems/p1')
    document.body.innerHTML = `<nav aria-label="問いの節"><button>5 解き方</button></nav>
      <h2>5. 解き方</h2>
      <div><p id="n-data.source">次に答える問い</p><input id="q-data.source" /><button>データを入れる</button></div>`
    const open = Array.from(document.querySelectorAll('button')).find(
      (button) => button.textContent === 'データを入れる',
    )!
    open.addEventListener('click', () =>
      document.body.insertAdjacentHTML(
        'beforeend',
        '<dialog open aria-label="手元のデータを選ぶ"><input aria-label="パス" /></dialog>',
      ),
    )
    const pressed: string[] = []
    const calls: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    const press = ctx.press
    ctx.press = async (element) => {
      await press(element)
      // 押した後の間にダイアログが開き, 使う人が選ばずに閉じた
      await new Promise((resolve) => setTimeout(resolve, 250))
      document.querySelector('dialog')!.remove()
    }
    ctx.say = async (line) => void calls.push(`say ${line}`)
    ctx.jump = (line) => void calls.push(`jump ${line}`)
    ctx.waitUser = async (target, _text, done) =>
      void calls.push(`wait ${done()} ${target(document)?.textContent}`)
    const pickStep = CHAPTER3_PARTS.flat().find((step) =>
      guideText(step).includes('ファイルを選ぶダイアログが開きます'),
    )!
    await pickStep.run(ctx)
    expect(pressed).toEqual(['データを入れる'])
    // 開くと伝える文 (2) を飛ばし, 「データを入れる」を光らせて, もう一度開いてもらう
    expect(calls).toEqual(['say 1', 'jump 3', 'say 3', 'wait false データを入れる'])
    window.history.replaceState(null, '', '/')
  })

  it('読み方を決めるダイアログを使う人が閉じていたら, ファイルを選ぶ所からやり直す', async () => {
    window.history.replaceState(null, '', '/problem/problems/p1')
    document.body.innerHTML = `<nav aria-label="問いの節"><button>5 解き方</button></nav>
      <h2>5. 解き方</h2>
      <div><p id="n-data.source">次に答える問い</p><input id="q-data.source" /><button>データを入れる</button></div>`
    const open = Array.from(document.querySelectorAll('button')).find(
      (button) => button.textContent === 'データを入れる',
    )!
    open.addEventListener('click', () =>
      document.body.insertAdjacentHTML(
        'beforeend',
        '<dialog open aria-label="手元のデータを選ぶ"><input aria-label="パス" /></dialog>',
      ),
    )
    const pressed: string[] = []
    const asked: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    ctx.waitUser = async (_target, text) => {
      asked.push(joined(text))
      // 使う人がファイルを選び, 読み方を決めるダイアログが開いた. 読み方は入れず, 閉じずに読む所で止める
      document.querySelector('dialog')!.remove()
      document.body.insertAdjacentHTML(
        'beforeend',
        '<dialog open aria-label="読み方を決める: data.csv"><button>作る列を足す</button></dialog>',
      )
      throw new GuideMismatch('ここまで')
    }
    const shapeStep = CHAPTER3_PARTS.flat().find((step) =>
      guideText(step).startsWith('「読み方を決める」のダイアログで入れます。'),
    )!
    await expect(shapeStep.run(ctx)).rejects.toThrow('ここまで')
    expect(pressed).toEqual(['データを入れる'])
    expect(asked[0]).toContain('2 章でダウンロードした 10 年分の CSV を選んでください。')
    window.history.replaceState(null, '', '/')
  })

  /** 読み方を決めるダイアログ (列 columns の「使う」と名前の欄, 作る列の欄 rule を置く) */
  const shapeDialog = (columns: [string, boolean][], rule = '') =>
    `<dialog open aria-label="読み方を決める: data.csv">${columns
      .map(
        ([header, used], index) =>
          `<label><input type="checkbox"${used ? ' checked' : ''} />${index + 1} 列目（${header}）を使う</label>
          <label>${index + 1} 列目（${header}）の名前<input /></label>`,
      )
      .join('')}${rule}<button>作る列を足す</button><button>この読み方で読む</button></dialog>`

  it('読み方を決める所で最初に押すか入れる所は, 外す「使う」か, 名前を入れる欄で, 最後に押すボタンではない', () => {
    // 先に天気概況の列があり「使う」が入っていれば, それを外すのが最初
    document.body.innerHTML = shapeDialog([
      ['天気概況(昼：06時～18時)', true],
      ['年月日', true],
    ])
    expect(shapeFirst(document)?.parentElement?.textContent).toBe(
      '1 列目（天気概況(昼：06時～18時)）を使う',
    )
    // 「使う」が外れていれば, 名前を入れる最初の欄
    document.body.innerHTML = shapeDialog([
      ['天気概況(昼：06時～18時)', false],
      ['年月日', true],
    ])
    expect(shapeFirst(document)?.parentElement?.textContent).toBe('2 列目（年月日）の名前')
    // 名前を入れる列が無ければ, 作る列の名前の欄 (作る列が無ければ「作る列を足す」)
    document.body.innerHTML = shapeDialog([])
    expect(shapeFirst(document)?.textContent).toBe('作る列を足す')
    document.body.innerHTML = shapeDialog(
      [],
      '<div aria-label="1 番目の作る列"><input id="name" value="umbrella" /><input id="value" value="1" /></div>',
    )
    expect(shapeFirst(document)?.id).toBe('name')
    // ダイアログが開いていなければ null
    document.body.innerHTML = ''
    expect(shapeFirst(document)).toBeNull()
  })

  it('target が最後に押す「この読み方で読む」の手順は, 最初に押すか入れる所を firstTarget に持つ', () => {
    document.body.innerHTML = shapeDialog(
      [['年月日', true]],
      '<div aria-label="1 番目の作る列"><input id="name" value="umbrella" /><input id="value" value="1" /></div>',
    )
    const read = Array.from(document.querySelectorAll('button')).find(
      (button) => button.textContent === 'この読み方で読む',
    )
    const steps: Pick<GuideStep, 'lines' | 'target' | 'firstTarget'>[] = [
      ...CHAPTER3_PARTS.flat(),
      ...CHAPTER4_PARTS.flat(),
      ...CHAPTER5_GUIDE,
      ...CHAPTER6_PARTS.flat(),
    ].filter((step) => step.target(document) === read)
    // 3 章の 2 段目の区切り, 6 章の作り直し (3 章の 1 段目の区切りは, target が最初の列の名前の欄を指す)
    expect(steps).toHaveLength(2)
    for (const step of steps) {
      expect(step.firstTarget, guideText(step)).toBeDefined()
      expect(step.firstTarget!(document), guideText(step)).not.toBe(read)
    }
    // 3 章の区切りをつないだ手順も, 「次へ」を待つ間に「この読み方で読む」を光らせない
    for (const step of CHAPTER3_GUIDE)
      expect(step.firstTarget?.(document) ?? step.target(document), guideText(step)).not.toBe(read)
    const redo = CHAPTER6_PARTS.flat().find((part) =>
      part.lines[0]!.startsWith('作る列 umbrella の'),
    )!
    expect(redo.firstTarget).toBe(deriveValueField)
    expect(deriveValueField(document)?.id).toBe('value')
    expect(
      CHAPTER3_PARTS.flat()
        .filter((step) => step.firstTarget === shapeFirst)
        .map(guideText),
    ).toHaveLength(2)
  })

  it('書き出す手順で最初に押すのは「書き出して次の段階へ」で, チェックの無い「それでも書き出す」があれば光らせない', () => {
    document.body.innerHTML = `
      <dialog open aria-label="学習のプロジェクトを書き出す">
        <label><input type="checkbox" />それでも書き出す (一覧を確認した)</label>
        <button>答えていない問いが残ったまま書き出して次の段階へ</button>
      </dialog>`
    const box = document.querySelector('input')!
    // 書き出すかは使う人が決める所なので, 一覧を読むよう出す文より前に光らせない
    expect(exportFirst(document)).toBeNull()
    box.checked = true
    expect(exportFirst(document)).toBe(document.querySelector('button'))
    const steps = CHAPTER3_PARTS.flat().filter((step) =>
      guideText(step).includes('「書き出して次の段階へ」を押します。'),
    )
    expect(steps).toHaveLength(2)
    for (const step of steps) expect(step.firstTarget).toBe(exportFirst)
    document.body.innerHTML = ''
    expect(exportFirst(document)).toBeNull()
  })

  it('「次へ」を待つ間に使う人が「書き出して次の段階へ」を押していれば, 押し直さずにデータの分析の段階へ移るのを待つ', async () => {
    window.history.replaceState(null, '', '/problem/problems/p1')
    // 使う人が押した後で, 書き出している間はボタンが押せず, 少し後にデータの分析の段階へ移る
    document.body.innerHTML = `
      <dialog open aria-label="学習のプロジェクトを書き出す">
        <button disabled>書き出しています…書き出して次の段階へ</button>
      </dialog>`
    setTimeout(() => {
      document.querySelector('dialog')!.remove()
      window.history.replaceState(null, '', '/data/sources')
    }, 50)
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    const exportStep = CHAPTER3_GUIDE.find((step) =>
      guideText(step).includes('「書き出して次の段階へ」を押します。'),
    )!
    await exportStep.run(ctx)
    expect(pressed).toEqual([])
    window.history.replaceState(null, '', '/')
  })

  it('1 段目を書き出す手順で最初に押すのは, 9 の節からなら節の一覧の 5 の節, 5 の節が開いていれば 1 段目の行の「書き出す」', () => {
    const step = CHAPTER3_GUIDE.find((item) => guideText(item).startsWith('5 の節を開きます。'))!
    const nav =
      '<nav aria-label="問いの節"><button>5 作るもの</button><button>9 成功の基準</button></nav>'
    // 6〜9 の節に答える手順の後は, 9 の節で最後に押した所でなく, 5 の節を開くボタンを光らせる
    document.body.innerHTML = `${nav}<h2>9. 成功の基準</h2><button>修正</button>`
    expect(step.firstTarget?.(document)?.textContent).toBe('5 作るもの')
    document.body.innerHTML = `${nav}<h2>5. 作るもの</h2>
      <section aria-label="段"><ul><li>1 段目 <button>書き出す</button></li></ul></section>`
    expect(step.firstTarget?.(document)?.textContent).toBe('書き出す')
    document.body.innerHTML = ''
  })

  it('2 段目を書き出す手順で最初に押すのは, 問題の設定の段階へ戻った所では節の一覧の 5 の節, 5 の節が開いていれば 2 段目の行の「書き出す」', () => {
    const part = CHAPTER3_PARTS.at(-1)!.find((item) => item.lines[0] === '5 の節を開きます。')!
    const nav =
      '<nav aria-label="問いの節"><button>5 作るもの</button><button>9 成功の基準</button></nav>'
    document.body.innerHTML = `${nav}<h2>9. 成功の基準</h2><button>修正</button>`
    expect(part.firstTarget?.(document)?.textContent).toBe('5 作るもの')
    document.body.innerHTML = `${nav}<h2>5. 作るもの</h2>
      <section aria-label="段"><ul><li>1 段目 <button id="first">書き出す</button></li>
      <li>2 段目 <button id="second">書き出す</button></li></ul></section>`
    expect(part.firstTarget?.(document)?.id).toBe('second')
    // 2 段目の手順を流し始めて 2 つ目の区切りを始めるときに, 区切りの最初の文と一緒に光らせる所も同じ
    const step = CHAPTER3_GUIDE.find((item) => item.lines.includes('次は 2 段目を書き出します。'))!
    expect(step.lines.indexOf('5 の節を開きます。')).toBeGreaterThan(0)
    document.body.innerHTML = ''
  })

  it('「調整する」の欄が開いていれば, 段を足す手順で最初に入れるのは「足す段の名前」', () => {
    const add = CHAPTER3_GUIDE.find((step) => guideText(step).includes('「段を足す」を押します。'))!
    document.body.innerHTML = '<button aria-expanded="false">調整する</button>'
    expect(add.firstTarget!(document)?.textContent).toBe('調整する')
    document.body.innerHTML =
      '<button aria-expanded="true">調整する</button><label>足す段の名前<input id="part" /></label>'
    expect(add.firstTarget!(document)?.id).toBe('part')
  })
})

describe('3 章の 7 の節と書き出し直す所', () => {
  afterEach(() => {
    document.body.innerHTML = ''
    window.history.replaceState(null, '', '/')
    vi.unstubAllGlobals()
  })

  /**
   * 問題 p1 を作った案内の部品. 文を出す所 (say, cue, jump), 押す所, 使う人を待つ所を, 呼んだ順に log に残す.
   * say は文の番号と近くに置いた要素 (id か名前), 待つ所は最後の文を残す. wait は使う人がすることを真似る
   */
  const logged = (log: string[], wait: () => void = () => {}): GuideContext => {
    const ctx = fakeContext([])
    ctx.memo.problem = 'p1'
    const press = ctx.press
    const name = (element: Element) =>
      element.id || element.getAttribute('aria-label') || (element.textContent ?? '').trim()
    ctx.say = async (line, near) =>
      void log.push(near ? `say ${line} ${name(near)}` : `say ${line}`)
    ctx.cue = (line) => void log.push(`cue ${line}`)
    ctx.jump = (line) => void log.push(`jump ${line}`)
    ctx.press = async (element) => {
      log.push(`press ${name(element)}`)
      await press(element)
    }
    ctx.waitUser = async (_target, text, done) => {
      log.push(`wait ${typeof text === 'string' ? text : text.at(-1)}`)
      wait()
      expect(done()).toBe(true)
    }
    return ctx
  }

  /** 7 の節に答える区切り */
  const section7 = () =>
    CHAPTER3_PARTS.flat().find((part) => part.lines[0] === '7 の節に進みます。')!

  /** 「調整する」の欄の問い id の欄 (value が入っていれば確定した形). 「確定」を押すと確定した形になる */
  const adjusted = (id: string, value = '') =>
    `<div><input id="q-${id}" value="${value}"${value ? ' readonly' : ''} /><button>確定</button></div>`

  /** 7 の節を開いた問題 p1 の画面 (「調整する」の欄が開いていれば fields を出す) */
  const problemPage = (expanded: boolean, fields = '') => {
    window.history.replaceState(null, '', '/problem/problems/p1')
    document.body.innerHTML = `<h2>7. 損得</h2>
      <button id="fold" aria-expanded="${expanded}">調整する</button><div id="more">${fields}</div>`
    for (const button of Array.from(document.querySelectorAll('button')))
      if (button.textContent === '確定') confirmOnClick(button)
  }

  /** 「確定」を押すと, 隣の欄を確定した形にする */
  const confirmOnClick = (button: HTMLButtonElement) =>
    button.addEventListener('click', () => {
      ;(button.previousElementSibling as HTMLInputElement).readOnly = true
    })

  /** 「調整する」を押すと, 欄を開いて fields を出す */
  const openOnClick = (fields: string) =>
    document.getElementById('fold')!.addEventListener('click', () => {
      document.getElementById('fold')!.setAttribute('aria-expanded', 'true')
      document.getElementById('more')!.innerHTML = fields
      for (const button of Array.from(document.querySelectorAll('#more button')))
        confirmOnClick(button as HTMLButtonElement)
    })

  /** 問題の API が, 保存した答えとして questions を返すようにする */
  const savedQuestions = (questions: { id: string; value: unknown }[]) => {
    const fetched = vi.fn(async () => Response.json({ questions }))
    vi.stubGlobal('fetch', fetched)
    return fetched
  }

  const TERMS = ['action.terms.action', 'action.terms.unit'] as const
  /** 付録の答えの文 */
  const answer = (id: string) => String(umbrellaAnswer(id))

  it('損得の根拠の文は, 言い表し方の文を飛ばしても, どの欄で入れるかが分かる', () => {
    const lines = section7().lines
    expect(lines[5]).toBe('行動の言い表し方は「調整する」の欄で入れます。')
    expect(lines[6]).toBe('損得の根拠は「調整する」の欄で入れます。')
  })

  it('「調整する」の欄が開いていて根拠だけが残っていれば, 欄の値で見て, 言い表し方の文を飛ばして根拠を入れる', async () => {
    const fetched = savedQuestions([])
    problemPage(
      true,
      TERMS.map((id) => adjusted(id, answer(id))).join('') + adjusted('action.basis'),
    )
    const log: string[] = []
    await section7().run(logged(log))
    expect(log).toEqual(['cue 4', 'jump 6', 'say 6 q-action.basis', 'press 確定'])
    expect((document.getElementById('q-action.basis') as HTMLInputElement).value).toBe(
      answer('action.basis'),
    )
    // 欄が見えるときは, 問題の API を読まない
    expect(fetched).not.toHaveBeenCalled()
  })

  it('「調整する」の欄が閉じていれば, 問題の API の保存した答えで見て, 根拠だけなら言い表し方の文を飛ばす', async () => {
    const fetched = savedQuestions([
      ...TERMS.map((id) => ({ id, value: answer(id) })),
      { id: 'action.basis', value: null },
    ])
    problemPage(false)
    openOnClick(TERMS.map((id) => adjusted(id, answer(id))).join('') + adjusted('action.basis'))
    const log: string[] = []
    await section7().run(logged(log))
    // 根拠の欄はまだ出ていないので, 文は「調整する」の近くに出してから欄を開く
    expect(log).toEqual(['cue 4', 'jump 6', 'say 6 fold', 'press fold', 'press 確定'])
    expect(fetched).toHaveBeenCalledWith('/api/problem/problems/p1', expect.anything())
    // 全て保存してあれば, 欄を開かず, 言い表し方と根拠の文も出さない
    savedQuestions([
      ...TERMS.map((id) => ({ id, value: answer(id) })),
      { id: 'action.basis', value: answer('action.basis') },
    ])
    problemPage(false)
    const done: string[] = []
    await section7().run(logged(done))
    expect(done).toEqual(['cue 4'])
  })

  it('問題の API を読めなければ入っていないとみなし, 言い表し方の文から出して全てを入れる', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('', { status: 404 })),
    )
    problemPage(false)
    openOnClick([...TERMS, 'action.basis'].map((id) => adjusted(id)).join(''))
    const log: string[] = []
    await section7().run(logged(log))
    expect(log).toEqual([
      'cue 4',
      'say 5 fold',
      'press fold',
      'press 確定',
      'press 確定',
      'say 6 q-action.basis',
      'press 確定',
    ])
  })

  it('使う人が押して上書きを断られていたら, チェックを待った後に, 押す文を出してから押し直す', async () => {
    window.history.replaceState(null, '', '/problem/problems/p1')
    // 「次へ」を待つ間に使う人が「書き出して次の段階へ」を押し, 書き出す場所に前のファイルがあって断られた
    document.body.innerHTML = `
      <dialog open aria-label="学習のプロジェクトを書き出す">
        <label><input type="checkbox" />既にあるファイル (problem.yaml) を上書きする</label>
        <p>同じ名前のファイルがあるので書き出せませんでした。</p>
        <button id="go">書き出して次の段階へ</button>
      </dialog>`
    const box = document.querySelector<HTMLInputElement>('input')!
    document.getElementById('go')!.addEventListener('click', () => {
      if (box.checked) window.history.replaceState(null, '', '/data/sources')
    })
    const part = CHAPTER3_PARTS.flat().find((item) =>
      item.lines.includes('「書き出して次の段階へ」を押します。'),
    )!
    const log: string[] = []
    await part.run(logged(log, () => (box.checked = true)))
    // 押す文 (1) と押した後の文 (2) は, 押し直す時に出す (データの分析の段階へ移った後に押す文を出さない)
    expect(part.lines[1]).toBe('「書き出して次の段階へ」を押します。')
    expect(log).toEqual([`wait ${OVERWRITE_TEXTS.at(-1)}`, 'say 1 go', 'press go', 'cue 2'])
    expect(window.location.pathname).toBe('/data/sources')
  })

  it('2 段目の書き出しも, 押した後も合う文で終える', async () => {
    window.history.replaceState(null, '', '/problem/problems/p1')
    document.body.innerHTML = `
      <dialog open aria-label="学習のプロジェクトを書き出す">
        <button id="go">書き出して次の段階へ</button>
      </dialog>`
    document
      .getElementById('go')!
      .addEventListener('click', () => window.history.replaceState(null, '', '/data/sources'))
    const part = CHAPTER3_PARTS.at(-1)!.at(-1)!
    const log: string[] = []
    await part.run(logged(log))
    // 「次へ」を待つ間は手順の最後の文を出すので, 最後の文は移った後の画面でも合う文にする (押す文を出し直さない)
    expect(part.lines.at(-1)).toBe('書き出すと、データの分析の段階へ移ります。')
    expect(log).toEqual(['say 1 go', 'press go', 'cue 2'])
    expect(window.location.pathname).toBe('/data/sources')
  })
})

describe('4 章の台本', () => {
  afterEach(() => {
    document.body.innerHTML = ''
    window.history.replaceState(null, '', '/')
  })

  /** 上部のバーの問題の欄と段の欄 (問題 id で name の問題を選び, 段は parts) */
  const bar = (id: string, name: string, parts = ['天気', SECOND_PART_NAME]) =>
    `<select aria-label="問題"><option value="-">-</option><option value="${id}" selected>${name}</option></select>
      <select aria-label="段">${parts.map((part) => `<option value="${part}">${part}</option>`).join('')}</select>`

  /** 4 章の, 最初の文が text の区切り (2 段目の書き出しは頭に 1 文あるので, 文のどれかが text の区切り) */
  const step = (text: string) => CHAPTER4_PARTS.flat().find((item) => item.lines.includes(text))!

  /**
   * 区切り part を流し, 吹き出しに出る文の番号を順に返す. 区切りの最初の文は始めから出ている. jump は次に出す文を
   * 先へ送り, say と cue はその文まで 1 つずつ出す. 最後は joinParts と同じく, 区切りの最後の文まで出す. near を
   * 渡すと, say で文の近くに置いた要素の名前を順に足す
   */
  const shownLines = async (
    part: GuidePart,
    ctx: GuideContext,
    near: string[] = [],
  ): Promise<number[]> => {
    const shown = [0]
    let floor = 0
    const reach = (line: number) => {
      while (shown.at(-1)! < line) shown.push(Math.max(shown.at(-1)! + 1, floor))
    }
    ctx.say = async (line, element) => {
      if (element) near.push(element.textContent?.trim() ?? '')
      reach(line)
    }
    ctx.cue = reach
    ctx.jump = (line) => {
      floor = Math.max(floor, line)
    }
    await part.run(ctx)
    reach(part.lines.length - 1)
    return shown
  }

  /** 問題 p1 を覚えた ctx (押した所を pressed に残す) */
  const started = (pressed: string[] = []) => {
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    return ctx
  }

  /** 押すと URL を path に替え, html を足す要素 (リンクは移らずに) */
  const onClick = (element: Element, path: string, html = '') =>
    element.addEventListener('click', (event) => {
      event.preventDefault()
      window.history.replaceState(null, '', path)
      if (html !== '') document.body.insertAdjacentHTML('beforeend', html)
    })

  const exported = `<section aria-label="学習のプロジェクトへ書き出す"><button>学習のプロジェクトへ書き出す</button>
    <p role="status">学習のプロジェクトへ書き出しました</p></section>`
  const modelDialog = (inner: string) =>
    `<dialog open aria-label="データセットと学習のプロジェクト">${inner}</dialog>`

  it('データの画面を開く区切りは, 既に開いていればバーを押す文を出さず, 開いた画面の文だけを出す', async () => {
    const region =
      '<section aria-label="学習のプロジェクトへ書き出す"><button>学習のプロジェクトへ書き出す</button></section>'
    /** 上部のバーの段の欄で, 段 index を選ぶ */
    const choosePart = (index: number) => {
      document.querySelector<HTMLSelectElement>('select[aria-label="段"]')!.selectedIndex = index
    }
    for (const [index, part] of [
      [0, CHAPTER4_PARTS[0]![0]!],
      [1, CHAPTER4_PARTS[5]![0]!],
    ] as const) {
      // バーのボタンで開く
      window.history.replaceState(null, '', '/data?project=p1')
      document.body.innerHTML = `${bar('p1', UMBRELLA_NAME)}<section aria-label="次にすること">
        <a href="/data/sources/s" aria-label="${index + 1} 段目で始める">ボタン</a></section>`
      onClick(document.querySelector('a')!, `/data/sources/s${index + 1}?project=p1`, region)
      document.querySelector('a')!.addEventListener('click', () => choosePart(index))
      const pressed: string[] = []
      expect(await shownLines(part, started(pressed))).toEqual([0, 1, 2, 3])
      expect(pressed).toHaveLength(1)
      // 既に開いている. 文は, 次の手順で最初に押す「学習のプロジェクトへ書き出す」の近くに出す
      document.body.innerHTML = bar('p1', UMBRELLA_NAME) + region
      choosePart(index)
      const near: string[] = []
      expect(await shownLines(part, started(), near)).toEqual([0, 3])
      expect(near).toEqual(['学習のプロジェクトへ書き出す'])
    }
  })

  it('モデルの作成・選定の段階へ移る区切りは, 次の段階のボタンが無ければ段階の並びの文を出す', async () => {
    const part = step('モデルの作成・選定の段階へ移ります。')
    // 次の段階のボタンで移ると, ダイアログは自分で開く
    window.history.replaceState(null, '', '/data/sources/s1?project=p1')
    document.body.innerHTML = `${exported}<button>モデルの作成・選定の段階へ</button>`
    onClick(document.querySelector('body > button')!, '/model?project=p1', modelDialog(''))
    const pressed: string[] = []
    expect(await shownLines(part, started(pressed))).toEqual([0, 1, 6, 7])
    expect(pressed).toEqual(['モデルの作成・選定の段階へ'])
    // ボタンが無い (前にモデルを保存した問題) ときは段階の並びから移り, ダイアログを開くボタンを押す
    window.history.replaceState(null, '', '/data/sources/s1?project=p1')
    document.body.innerHTML = `<nav aria-label="段階"><a href="/model">モデルの作成・選定</a></nav>${exported}`
    onClick(
      document.querySelector('nav a')!,
      '/model?project=p1',
      '<button id="open">データセットと学習のプロジェクト</button>',
    )
    document.body.addEventListener('click', (event) => {
      if ((event.target as Element).id === 'open')
        document.body.insertAdjacentHTML('beforeend', modelDialog(''))
    })
    const nav: string[] = []
    expect(await shownLines(part, started(nav))).toEqual([0, 2, 3, 4, 5, 6, 7])
    expect(nav).toEqual(['モデルの作成・選定', 'データセットと学習のプロジェクト'])
  })

  it('学習・評価の段階へ移る区切りは, 起きた所の文だけを出す', async () => {
    const part = step('学習・評価の段階へ移ります。')
    const saved =
      '<section aria-label="学習のプロジェクトに保存"><p role="status">models/a.py に保存しました。</p></section>'
    const launch = '/train/projects/x/launch?project=p1'
    // ダイアログの「学習・評価の段階へ」で, 学習を起動する画面が開く
    window.history.replaceState(null, '', '/model?project=p1')
    document.body.innerHTML = modelDialog(`${saved}<button>学習・評価の段階へ</button>`)
    onClick(document.querySelector('dialog button')!, launch)
    expect(await shownLines(part, started())).toEqual([0, 1, 5, 8])
    // 前に登録したプロジェクトでは, プロジェクトの画面から「学習を起動」を押す
    window.history.replaceState(null, '', '/model?project=p1')
    document.body.innerHTML = modelDialog(`${saved}<button>学習・評価の段階へ</button>`)
    onClick(
      document.querySelector('dialog button')!,
      '/train/projects/x?project=p1',
      '<a id="launch" href="/train/projects/x/launch">学習を起動</a>',
    )
    document.body.addEventListener('click', (event) => {
      if ((event.target as Element).id !== 'launch') return
      event.preventDefault()
      window.history.replaceState(null, '', launch)
    })
    const project: string[] = []
    expect(await shownLines(part, started(project))).toEqual([0, 1, 5, 6, 7, 8])
    expect(project).toEqual(['学習・評価の段階へ', '学習を起動'])
    // ダイアログにボタンが無いときは, ダイアログを閉じて段階の並びの「学習・評価」を押す
    window.history.replaceState(null, '', '/model?project=p1')
    document.body.innerHTML = `<nav aria-label="段階"><a href="/train">学習・評価</a></nav>${modelDialog(
      `${saved}<button>閉じる</button>`,
    )}`
    document
      .querySelector('dialog button')!
      .addEventListener('click', () => document.querySelector('dialog')!.remove())
    onClick(document.querySelector('nav a')!, launch)
    const nav: string[] = []
    expect(await shownLines(part, started(nav))).toEqual([0, 2, 3, 5, 8])
    expect(nav).toEqual(['閉じる', '学習・評価'])
    // 保存した後に止めてダイアログが閉じていれば, 閉じる文を出さずに段階の並びの「学習・評価」を押す
    window.history.replaceState(null, '', '/model?project=p1')
    document.body.innerHTML = '<nav aria-label="段階"><a href="/train">学習・評価</a></nav>'
    onClick(document.querySelector('nav a')!, launch)
    const closed: string[] = []
    expect(await shownLines(part, started(closed))).toEqual([0, 4, 5, 8])
    expect(closed).toEqual(['学習・評価'])
  })

  it('「学習を開始」が押せないうちは, 押せるようになるまで待つ文を出してから押す', async () => {
    const part = step('「学習を開始」を押します。')
    for (const [disabled, want] of [
      [false, [0, 2, 3]],
      [true, [0, 1, 2, 3]],
    ] as const) {
      window.history.replaceState(null, '', '/train/projects/x/launch?project=p1')
      document.body.innerHTML = `<div id="stage"><main><button ${disabled ? 'disabled' : ''}>学習を開始</button></main></div>`
      const button = document.querySelector('button')!
      // 学習に使う環境を確認し終えると押せる
      if (disabled) setTimeout(() => (button.disabled = false), 200)
      button.addEventListener('click', () => {
        window.history.replaceState(null, '', '/train/jobs/j1?project=p1')
        document.querySelector('main')!.innerHTML =
          '<section aria-label="ジョブ"><span role="img" aria-label="状態: 完了"></span></section>'
      })
      const pressed: string[] = []
      expect(await shownLines(part, started(pressed))).toEqual(want)
      expect(pressed).toEqual(['学習を開始'])
    }
  })

  it('使う人が先に「学習を開始」を押していたら, 学習を待った後に押す所の文を出さない', async () => {
    const part = step('「学習を開始」を押します。')
    const job =
      '<section aria-label="ジョブ"><span role="img" aria-label="状態: 完了"></span></section>'
    // 先に押していて (止めた後に続きを任せたときなど), ジョブの画面から続ける
    window.history.replaceState(null, '', '/train/jobs/j1?project=p1')
    document.body.innerHTML = `<div id="stage"><main>${job}</main></div>`
    const pressed: string[] = []
    expect(await shownLines(part, started(pressed))).toEqual([0, 3])
    // 押せるようになるのを待つ間に押した
    window.history.replaceState(null, '', '/train/projects/x/launch?project=p1')
    document.body.innerHTML =
      '<div id="stage"><main><button disabled>学習を開始</button></main></div>'
    setTimeout(() => {
      window.history.replaceState(null, '', '/train/jobs/j1?project=p1')
      document.querySelector('main')!.innerHTML = job
    }, 200)
    expect(await shownLines(part, started(pressed))).toEqual([0, 1, 3])
    expect(pressed).toEqual([])
  })

  it('使う人が先に書き出して上書きを聞かれていたら, 上書きを待った後に押す所までの文を出さない', async () => {
    const part = CHAPTER4_PARTS[1]![0]!
    window.history.replaceState(null, '', '/data/sources/s1?project=p1')
    document.body.innerHTML = `<section aria-label="学習のプロジェクトへ書き出す"><button>学習のプロジェクトへ書き出す</button>
      <p role="status"></p></section>
      <dialog open aria-label="学習のプロジェクトへ書き出す"><button>上書きして書き出す</button></dialog>`
    const ctx = started()
    let waits = 0
    ctx.waitUser = async (_target, _text, done) => {
      waits++
      document.querySelector('dialog')!.remove()
      document.querySelector('[role="status"]')!.textContent = '学習のプロジェクトへ書き出しました'
      expect(done()).toBe(true)
    }
    expect(await shownLines(part, ctx)).toEqual([0, 5, 6])
    expect(waits).toBe(1)
  })

  it('判定を見る手順は, 使う人が先に「実験を開く」を押していれば, 押す文を出さない', async () => {
    const part = step('「実験を開く」を押します。')
    // 最初の文は, 押すときも押さないときも合う
    expect(part.lines[0]).toBe('実験の画面で判定を見ます。')
    window.history.replaceState(null, '', '/train/jobs/j1?project=p1')
    document.body.innerHTML =
      '<div id="stage"><main><a href="/train/projects/x/runs/r1">実験を開く</a></main></div>'
    // 押すと実験の画面へ移り, 判定のカードが出る
    onClick(document.querySelector('a')!, '/train/projects/x/runs/r1?project=p1')
    document.querySelector('a')!.addEventListener('click', () => {
      document.querySelector('main')!.innerHTML =
        '<section aria-labelledby="v"><h2 id="v">比べる相手を上回りました</h2></section>'
    })
    const pressed: string[] = []
    const near: string[] = []
    expect(await shownLines(part, started(pressed), near)).toEqual([0, 1, 2])
    expect(pressed).toEqual(['実験を開く'])
    expect(near).toEqual(['実験を開く'])
    // 実験の画面が開いていれば押さない. 区切りは何もしないので, joinParts は文を出さずに次の区切りへ進む
    const opened: string[] = []
    const ctx = started(opened)
    const said: number[] = []
    ctx.say = async (line) => void said.push(line)
    await part.run(ctx)
    expect(opened).toEqual([])
    expect(said).toEqual([])
  })

  it('「次へ」を待つ間に光らせる, 次の見出しで最初に押す所', () => {
    const first = (index: number) => CHAPTER4_GUIDE[index]!.firstTarget?.(document)?.textContent
    const exportRegion =
      '<section aria-label="学習のプロジェクトへ書き出す"><button>学習のプロジェクトへ書き出す</button></section>'
    // データの画面を開いた後は, 書き出すボタン (1 段目と 2 段目)
    window.history.replaceState(null, '', '/data/sources/s1?project=p1')
    document.body.innerHTML = exportRegion
    expect(first(1)).toBe('学習のプロジェクトへ書き出す')
    expect(first(6)).toBe('学習のプロジェクトへ書き出す')
    // 書き出した後は, 次の段階のボタン. 無ければ段階の並びの「モデルの作成・選定」
    document.body.innerHTML = `${exported}<button>モデルの作成・選定の段階へ</button>`
    expect(first(2)).toBe('モデルの作成・選定の段階へ')
    document.body.innerHTML = `<nav aria-label="段階"><a href="/model">モデルの作成・選定</a></nav>${exported}`
    expect(first(2)).toBe('モデルの作成・選定')
    // 保存した後は, ダイアログの「学習・評価の段階へ」
    window.history.replaceState(null, '', '/model?project=p1')
    document.body.innerHTML = modelDialog('<button>学習・評価の段階へ</button>')
    expect(first(3)).toBe('学習・評価の段階へ')
    // 学習が終わった後は, 「実験を開く」(1 段目と 2 段目)
    window.history.replaceState(null, '', '/train/jobs/j1?project=p1')
    document.body.innerHTML = '<a href="/train/projects/x/runs/r1">実験を開く</a>'
    expect(first(4)).toBe('実験を開く')
    expect(first(7)).toBe('実験を開く')
    // 2 段目のデータの画面を開く手順を流し始めたときに光らせる所は, バーの 2 段目のボタン (「次へ」の待ちでは
    // 判定のカードが光ったまま)
    window.history.replaceState(null, '', '/train/projects/x/runs/r1?project=p1')
    document.body.innerHTML = `<section aria-label="次にすること">
      <a href="/data/sources/s2" aria-label="2 段目「${SECOND_PART_NAME}」で始める">この問題から始める</a></section>`
    expect(first(5)).toBe('この問題から始める')
  })

  it('開いている問題を URL の project から読む', () => {
    window.history.replaceState(null, '', '/data/sources/s1?project=p%201&part=a')
    expect(openedProject(document)).toBe('p 1')
    window.history.replaceState(null, '', '/')
    expect(openedProject(document)).toBeNull()
  })

  it('始めたときに開いていた問題で進め, 問題が無いときと別の問題へ移ったときは止まる', async () => {
    document.body.innerHTML = `${bar('p1', UMBRELLA_NAME)}<section aria-label="次にすること">
      <a href="/data/sources/s1">学習のプロジェクトへ書き出す</a></section>`
    document
      .querySelector('a')!
      .setAttribute('aria-label', '1 段目「天気」で、学習のプロジェクトへ書き出す')
    const first = CHAPTER4_GUIDE[0]!
    const ctx = fakeContext([])
    await expect(first.run(ctx)).rejects.toThrow('問題が開いていません。')
    expect(ctx.memo.problem).toBeNull()

    // 開いている問題を覚え, バーの 1 段目のボタンでデータの画面を開く
    window.history.replaceState(null, '', '/data?project=p1')
    const pressed: string[] = []
    const opened = fakeContext(pressed)
    document.querySelector('a')!.addEventListener('click', (event) => {
      event.preventDefault()
      window.history.replaceState(null, '', '/data/sources/s1?project=p1')
      document.body.insertAdjacentHTML(
        'beforeend',
        '<section aria-label="学習のプロジェクトへ書き出す"><button>学習のプロジェクトへ書き出す</button></section>',
      )
    })
    await first.run(opened)
    expect(opened.memo.problem).toBe('p1')
    expect(pressed).toEqual(['学習のプロジェクトへ書き出す'])

    // 別の問題へ移っていたら, 何も押さずに止まる
    window.history.replaceState(null, '', '/data/sources/s9?project=mine')
    const moved: string[] = []
    const other = fakeContext(moved)
    other.memo.problem = 'p1'
    await expect(
      step('1 段目の下書きを、学習のプロジェクトへ書き出します。').run(other),
    ).rejects.toThrow('案内を始めた問題が開いていません。')
    expect(moved).toEqual([])
  })

  it('傘の課題でない問題では, 何も押さずに理由を出して止まる', async () => {
    window.history.replaceState(null, '', '/data/sources/s1?project=mine')
    const link = `<section aria-label="次にすること"><a href="/data/sources/s1" aria-label="1 段目「天気」で、学習のプロジェクトへ書き出す">学習のプロジェクトへ書き出す</a></section>`
    // 名前が違う問題
    document.body.innerHTML = bar('mine', '来店数の予測') + link
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    await expect(CHAPTER4_GUIDE[0]!.run(ctx)).rejects.toThrow(
      'この章の案内は、3 章で作った傘の課題の問題で使えます。',
    )
    // 名前は傘でも, 段が傘の課題の 2 つでない問題
    document.body.innerHTML = bar('mine', UMBRELLA_NAME, ['天気', '別の段']) + link
    await expect(CHAPTER4_GUIDE[0]!.run(ctx)).rejects.toThrow(
      'この章の案内は、3 章で作った傘の課題の問題で使えます。',
    )
    expect(pressed).toEqual([])
    expect(ctx.memo.problem).toBeNull()
  })

  it('既にその段のデータの画面なら, バーを押さずに書き出す欄が出るのを待つ', async () => {
    window.history.replaceState(null, '', '/data/sources/s1?project=p1')
    document.body.innerHTML = `${bar('p1', `${UMBRELLA_NAME} (2)`)}
      <section aria-label="次にすること"><p>この画面です</p></section>`
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    const done = CHAPTER4_GUIDE[0]!.run(ctx)
    document.body.insertAdjacentHTML(
      'beforeend',
      '<section aria-label="学習のプロジェクトへ書き出す"><button>学習のプロジェクトへ書き出す</button></section>',
    )
    await done
    expect(pressed).toEqual([])
    expect(ctx.memo.problem).toBe('p1')
  })

  it('下書きが問題と食い違っていなければ書き出し, 書き出したことを待つ', async () => {
    window.history.replaceState(null, '', '/data/sources/s1?project=p1')
    document.body.innerHTML = `<p>問題との食い違いはありません。</p>
      <section aria-label="学習のプロジェクトへ書き出す"><button>学習のプロジェクトへ書き出す</button><p role="status"></p></section>`
    document.querySelector('button')!.addEventListener('click', () => {
      document.querySelector('[role="status"]')!.textContent = '学習のプロジェクトへ書き出しました'
    })
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    await step('1 段目の下書きを、学習のプロジェクトへ書き出します。').run(ctx)
    expect(pressed).toEqual(['学習のプロジェクトへ書き出す'])
    // 書き出した後にもう一度動かしても, 押し直さない
    await step('1 段目の下書きを、学習のプロジェクトへ書き出します。').run(ctx)
    expect(pressed).toHaveLength(1)
  })

  it('「次へ」を待つ間に使う人が「学習のプロジェクトへ書き出す」を押していれば, 押し直さずに書き出したことを待つ', async () => {
    window.history.replaceState(null, '', '/data/sources/s1?project=p1')
    // 書き出している間は, ボタンの名前が「書き出し中…」に替わる
    document.body.innerHTML = `<p>問題との食い違いはありません。</p>
      <section aria-label="学習のプロジェクトへ書き出す"><button disabled>書き出し中…</button><p role="status"></p></section>`
    setTimeout(() => {
      document.querySelector('section')!.innerHTML =
        '<button>学習のプロジェクトへ書き出す</button><p role="status">学習のプロジェクトへ書き出しました</p>'
    }, 50)
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    await step('1 段目の下書きを、学習のプロジェクトへ書き出します。').run(ctx)
    expect(pressed).toEqual([])
  })

  it('「次へ」を待つ間に使う人が「学習・評価の段階へ」を押していれば, 押し直さずに学習を起動する画面を待つ', async () => {
    window.history.replaceState(null, '', '/model/editor?project=p1')
    // 押した後でダイアログが閉じ, 少し後に学習・評価の段階へ移る
    document.body.innerHTML = '<div id="stage"></div>'
    setTimeout(
      () => window.history.replaceState(null, '', '/train/projects/x/launch?project=p1'),
      50,
    )
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    await step('学習・評価の段階へ移ります。').run(ctx)
    expect(pressed).toEqual([])
  })

  it('食い違いの確認を待つ間に書き出す欄が描き直されても, 新しい欄のボタンを押す', async () => {
    window.history.replaceState(null, '', '/data/sources/s1?project=p1')
    document.body.innerHTML = `<div id="check"></div>
      <section aria-label="学習のプロジェクトへ書き出す"><button>学習のプロジェクトへ書き出す</button></section>`
    // 少し後に, 確認の文が出るのと同時に書き出す欄が作り直される
    setTimeout(() => {
      document.body.innerHTML = `<p>問題との食い違いはありません。</p>
        <section aria-label="学習のプロジェクトへ書き出す"><button id="fresh">学習のプロジェクトへ書き出す</button><p role="status"></p></section>`
      document.getElementById('fresh')!.addEventListener('click', () => {
        document.querySelector('[role="status"]')!.textContent =
          '学習のプロジェクトへ書き出しました'
      })
    }, 200)
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    await step('1 段目の下書きを、学習のプロジェクトへ書き出します。').run(ctx)
    expect(pressed).toEqual(['学習のプロジェクトへ書き出す'])
  })

  it('前に書き出したデータセットがあれば, 使う人が上書きを押すのを待つ', async () => {
    window.history.replaceState(null, '', '/data/sources/s1?project=p1')
    document.body.innerHTML = `<p>問題との食い違いはありません。</p>
      <section aria-label="学習のプロジェクトへ書き出す"><button>学習のプロジェクトへ書き出す</button><p role="status"></p></section>`
    document
      .querySelector('button')!
      .addEventListener('click', () =>
        document.body.insertAdjacentHTML(
          'beforeend',
          '<dialog open aria-label="学習のプロジェクトへ書き出す"><button>上書きして書き出す</button><button>やめる</button></dialog>',
        ),
      )
    const pressed: string[] = []
    const asked: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    ctx.waitUser = async (target, text, done) => {
      asked.push(joined(text))
      expect(target(document)?.textContent).toBe('上書きして書き出す')
      expect(done()).toBe(false)
      // 使う人が上書きを押した
      document.querySelector('dialog')!.remove()
      document.querySelector('[role="status"]')!.textContent = '学習のプロジェクトへ書き出しました'
      expect(done()).toBe(true)
    }
    await step('1 段目の下書きを、学習のプロジェクトへ書き出します。').run(ctx)
    expect(pressed).toEqual(['学習のプロジェクトへ書き出す'])
    expect(asked).toEqual([OVERWRITE_DATASET_TEXTS.join('')])
  })

  it('学習を開始して終わるのを待ち, 失敗したら理由を出して止まる', async () => {
    const run = step('「学習を開始」を押します。').run
    for (const [state, fails] of [
      ['完了', false],
      ['失敗', true],
    ] as const) {
      window.history.replaceState(null, '', '/train/projects/x/launch?project=p1')
      document.body.innerHTML = '<div id="stage"><main><button>学習を開始</button></main></div>'
      document.querySelector('button')!.addEventListener('click', () => {
        window.history.replaceState(null, '', '/train/jobs/j1?project=p1')
        document.querySelector('main')!.innerHTML =
          '<section aria-label="ジョブ"><span role="img" aria-label="状態: 実行中"></span><button>区切りで止める</button></section>'
      })
      const pressed: string[] = []
      const asked: string[] = []
      const ctx = fakeContext(pressed)
      ctx.memo.problem = 'p1'
      ctx.waitUser = async (target, text, done) => {
        asked.push(joined(text))
        // 待つ間はジョブの欄の枠を光らせ (吹き出しが止めるボタンと進み具合を覆わないように), 学習が
        // 終わるまでは済まない
        expect(target(document)?.getAttribute('aria-label')).toBe('ジョブ')
        expect(done()).toBe(false)
        document.querySelector('[role="img"]')!.setAttribute('aria-label', `状態: ${state}`)
        expect(done()).toBe(true)
      }
      if (fails) await expect(run(ctx)).rejects.toThrow('学習が最後まで進みませんでした。')
      else await run(ctx)
      expect(pressed).toEqual(['学習を開始'])
      expect(asked).toEqual([TRAINING_TEXTS.join('')])
    }
  })

  it('「次へ」を待つ間に使う人が「学習を開始」を押していれば, 押し直さずにジョブの画面へ移るのを待つ', async () => {
    window.history.replaceState(null, '', '/train/projects/x/launch?project=p1')
    // 使う人が押した後で, ボタンは押せない形になり, 少し後にジョブの画面へ移る
    document.body.innerHTML =
      '<div id="stage"><main><button disabled>学習を開始</button></main></div>'
    setTimeout(() => {
      window.history.replaceState(null, '', '/train/jobs/j1?project=p1')
      document.querySelector('main')!.innerHTML =
        '<section aria-label="ジョブ"><span role="img" aria-label="状態: 完了"></span></section>'
    }, 50)
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    await step('「学習を開始」を押します。').run(ctx)
    expect(pressed).toEqual([])
  })

  it('前に保存したモデルの定義があれば, 使う人が「この場所に保存」を押すのを待つ', async () => {
    const save = step('「この場所に保存」を押します。')
    for (const [note, waits] of [
      ['既にファイルがあります。保存すると上書きします。', true],
      ['今保存したファイルがあります。もう一度保存すると上書きします。', false],
      ['', false],
    ] as const) {
      window.history.replaceState(null, '', '/model?project=p1')
      document.body.innerHTML = `<dialog open aria-label="データセットと学習のプロジェクト">
        <section aria-label="学習のプロジェクトに保存"><p>${note}</p><button>この場所に保存</button><p role="status"></p></section></dialog>`
      document.querySelector('dialog button')!.addEventListener('click', () => {
        document.querySelector('[role="status"]')!.textContent = 'models/a.py に保存しました'
      })
      const pressed: string[] = []
      const asked: string[] = []
      const ctx = fakeContext(pressed)
      ctx.memo.problem = 'p1'
      ctx.waitUser = async (target, text, done) => {
        asked.push(joined(text))
        const button = target(document) as HTMLButtonElement | null
        expect(button?.textContent).toBe('この場所に保存')
        expect(done()).toBe(false)
        button!.click()
        expect(done()).toBe(true)
      }
      await save.run(ctx)
      expect(pressed).toEqual(waits ? [] : ['この場所に保存'])
      expect(asked).toEqual(waits ? [OVERWRITE_MODEL_TEXTS.join('')] : [])
    }
  })

  it('前の段の「に保存しました」が残っていても, 「この場所に保存」を押し直す', async () => {
    window.history.replaceState(null, '', '/model?project=p1&part=x')
    // 1 段目で保存したときの文が残っている
    document.body.innerHTML = `<dialog open aria-label="データセットと学習のプロジェクト">
      <section aria-label="学習のプロジェクトに保存"><p></p><button>この場所に保存</button>
      <p role="status">models/weather.yaml に保存しました。</p></section></dialog>`
    const status = document.querySelector('[role="status"]')!
    document.querySelector('dialog button')!.addEventListener('click', () => {
      // 押すと文を空に戻し, 少し後にこの段の保存先を出す
      status.textContent = ''
      setTimeout(() => {
        status.textContent = 'models/umbrella.yaml に保存しました。'
      }, 150)
    })
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    await step('「この場所に保存」を押します。').run(ctx)
    expect(pressed).toEqual(['この場所に保存'])
    expect(status.textContent).toContain('umbrella')
  })

  it('保存がデータセットと形が合わないと断られたら, 入力と出力を作り直してから保存し直す', async () => {
    window.history.replaceState(null, '', '/model?project=p1&part=x')
    // 定義の読み込みが後から終わり, 1 段目の入力と出力の文に戻っている
    document.body.innerHTML = `<dialog open aria-label="データセットと学習のプロジェクト">
      <section aria-label="データセットから入力と出力を作る"><button id="make">入力と出力を作る</button>
      <div role="status">データセットから入れました: 目的変数 temp_mean</div></section>
      <section aria-label="学習のプロジェクトに保存"><p></p><button id="save">この場所に保存</button>
      <p role="status"></p><div id="refused"></div></section></dialog>`
    const refused = document.getElementById('refused')!
    const saveStatus = document.querySelector(
      '[aria-label="学習のプロジェクトに保存"] [role="status"]',
    )!
    let saves = 0
    document.getElementById('save')!.addEventListener('click', () => {
      saves++
      if (saves === 1)
        refused.innerHTML =
          '<p role="alert">保存しませんでした。「入力と出力を作る」で作り直してから保存してください。</p>'
      else {
        refused.innerHTML = ''
        saveStatus.textContent = 'models/umbrella.yaml に保存しました。'
      }
    })
    document.getElementById('make')!.addEventListener('click', () => {
      document.querySelector(
        '[aria-label="データセットから入力と出力を作る"] [role="status"]',
      )!.textContent = 'データセットから入れました: 目的変数 umbrella'
    })
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    await step('「この場所に保存」を押します。').run(ctx)
    expect(pressed).toEqual(['この場所に保存', '入力と出力を作る', 'この場所に保存'])
    expect(saveStatus.textContent).toContain('umbrella')
  })

  it('形が合わずに「この場所に保存」が押せないままなら, 入力と出力を作り直してから保存する', async () => {
    window.history.replaceState(null, '', '/model?project=p1&part=x')
    // 入力と出力を作った後で役割に合うテンプレートの読み込みが終わり, 定義がテンプレートに戻って保存が押せない
    document.body.innerHTML = `<dialog open aria-label="データセットと学習のプロジェクト">
      <section aria-label="データセットから入力と出力を作る"><button id="make">入力と出力を作る</button>
      <div role="status">データセットから入れました: 目的変数 umbrella</div></section>
      <section aria-label="学習のプロジェクトに保存"><p></p><button id="save" disabled>この場所に保存</button>
      <p id="blocked">データセットと入力の形が合わないので、このまま保存すると学習が失敗します。先に「入力と出力を作る」を押してください。</p>
      <p role="status"></p></section></dialog>`
    const save = document.getElementById('save') as HTMLButtonElement
    const saveStatus = document.querySelector(
      '[aria-label="学習のプロジェクトに保存"] [role="status"]',
    )!
    document.getElementById('make')!.addEventListener('click', () => {
      const status = document.querySelector(
        '[aria-label="データセットから入力と出力を作る"] [role="status"]',
      )!
      status.textContent = ''
      setTimeout(() => {
        status.textContent = 'データセットから入れました: 目的変数 umbrella'
        document.getElementById('blocked')!.remove()
        save.disabled = false
      }, 100)
    })
    save.addEventListener('click', () => {
      saveStatus.textContent = 'models/umbrella.yaml に保存しました。'
    })
    const pressed: string[] = []
    await step('「この場所に保存」を押します。').run(started(pressed))
    expect(pressed).toEqual(['入力と出力を作る', 'この場所に保存'])
    expect(saveStatus.textContent).toContain('umbrella')
  })

  it('押した後に定義がテンプレートに戻って保存されなければ, 入力と出力を作り直してから保存し直す', async () => {
    window.history.replaceState(null, '', '/model?project=p1&part=x')
    document.body.innerHTML = `<dialog open aria-label="データセットと学習のプロジェクト">
      <section aria-label="データセットから入力と出力を作る"><button id="make">入力と出力を作る</button>
      <div role="status">データセットから入れました: 目的変数 umbrella</div></section>
      <section aria-label="学習のプロジェクトに保存"><p></p><button id="save">この場所に保存</button>
      <p id="blocked"></p><p role="status"></p></section></dialog>`
    const save = document.getElementById('save') as HTMLButtonElement
    const blocked = document.getElementById('blocked')!
    const saveStatus = document.querySelector(
      '[aria-label="学習のプロジェクトに保存"] [role="status"]',
    )!
    let saves = 0
    save.addEventListener('click', () => {
      saves++
      if (saves === 1) {
        // 押す間際にテンプレートの読み込みが終わって定義が戻り, 押しても保存されない
        save.disabled = true
        blocked.textContent =
          'データセットと入力の形が合わないので、このまま保存すると学習が失敗します。先に「入力と出力を作る」を押してください。'
      } else saveStatus.textContent = 'models/umbrella.yaml に保存しました。'
    })
    document.getElementById('make')!.addEventListener('click', () => {
      const status = document.querySelector(
        '[aria-label="データセットから入力と出力を作る"] [role="status"]',
      )!
      status.textContent = ''
      setTimeout(() => {
        status.textContent = 'データセットから入れました: 目的変数 umbrella'
        blocked.textContent = ''
        save.disabled = false
      }, 100)
    })
    const pressed: string[] = []
    await step('「この場所に保存」を押します。').run(started(pressed))
    expect(pressed).toEqual(['この場所に保存', '入力と出力を作る', 'この場所に保存'])
    expect(saveStatus.textContent).toContain('umbrella')
  })

  it('保存先の確認と役割に合うテンプレートの読み込みが済むまで, 「入力と出力を作る」を押さない', async () => {
    window.history.replaceState(null, '', '/model?project=p1&part=x')
    // 開いたばかりで, 保存先を確かめている
    document.body.innerHTML = `<dialog open aria-label="データセットと学習のプロジェクト">
      <section aria-label="役割に合うテンプレート" id="template"></section>
      <section aria-label="データセットから入力と出力を作る"><button id="make">入力と出力を作る</button>
      <div role="status"></div></section>
      <section aria-label="学習のプロジェクトに保存"><button id="check" disabled>確認しています…</button>
      <div id="place"></div></section></dialog>`
    const template = document.getElementById('template')!
    setTimeout(() => {
      // 保存先を確かめると, テンプレートを読み始める
      document.getElementById('check')!.textContent = '保存先を確認する'
      document.getElementById('place')!.innerHTML = '<button>この場所に保存</button>'
      template.innerHTML = '<button disabled>開いています…</button>'
    }, 200)
    setTimeout(() => {
      template.innerHTML = '<p role="status">テンプレート mlp を開きました。</p>'
    }, 400)
    let early: boolean | null = null
    document.getElementById('make')!.addEventListener('click', () => {
      early = template.querySelector('[role="status"]') === null
      document.querySelector(
        '[aria-label="データセットから入力と出力を作る"] [role="status"]',
      )!.textContent = 'データセットから入れました: 入力 x [4, 3]'
    })
    const pressed: string[] = []
    await step('「入力と出力を作る」を押します。').run(started(pressed))
    expect(pressed).toEqual(['入力と出力を作る'])
    expect(early).toBe(false)
  })

  it('前の文を出し終えてもダイアログの準備が済まなければ, 待つ文を保存の枠の近くに出し, 済んでいれば出さない', async () => {
    vi.useFakeTimers()
    try {
      window.history.replaceState(null, '', '/model?project=p1&part=x')
      const open = () => {
        document.body.innerHTML = `<dialog open aria-label="データセットと学習のプロジェクト">
          <section aria-label="データセットから入力と出力を作る"><button id="make">入力と出力を作る</button>
          <div role="status"></div></section>
          <section aria-label="学習のプロジェクトに保存"><button id="check" disabled>確認しています…</button>
          <div id="place"></div></section></dialog>`
        document.getElementById('make')!.addEventListener('click', () => {
          document.querySelector(
            '[aria-label="データセットから入力と出力を作る"] [role="status"]',
          )!.textContent = 'データセットから入れました: 入力 x [4, 3]'
        })
      }
      const settle = (ms: number) =>
        setTimeout(() => {
          document.getElementById('check')!.textContent = '保存先を確認する'
          document.getElementById('place')!.innerHTML = '<button>この場所に保存</button>'
        }, ms)
      const part = step('「入力と出力を作る」を押します。')
      expect(part.lines).not.toContain(SETTLE_TEXT)
      // useGuide の waitUser と同じく, 前の文を出し終えるまで (ここでは 5 秒) 待ってから済んだかを見て,
      // 済んでいなければ待つ文を出し, 済むまで待つ
      const asked: string[] = []
      const pressedAt: number[] = []
      const ctx = () => {
        const made = started()
        made.waitUser = async (target, text, done) => {
          if (done()) return
          await new Promise((resolve) => setTimeout(resolve, 5_000))
          if (done()) return
          asked.push(`${String(text)} | ${target(document)?.textContent?.trim() ?? ''}`)
          while (!done()) await new Promise((resolve) => setTimeout(resolve, 200))
        }
        const press = made.press
        made.press = async (element) => {
          pressedAt.push(Date.now())
          await press(element)
        }
        return made
      }
      // 確認に 8 秒かかる: 前の文を出し終えた時点で済んでいないので, 待つ文を保存の枠の近くに出す
      open()
      settle(8_000)
      let began = Date.now()
      const slow = shownLines(part, ctx())
      await vi.advanceTimersByTimeAsync(20_000)
      expect(await slow).toEqual([0, 1])
      expect(asked).toEqual([`${SETTLE_TEXT} | 確認しています…`])
      // 済んでから押す
      expect(pressedAt[0]! - began).toBeGreaterThanOrEqual(8_000)
      // 確認が 3 秒で済む: 前の文を出し終える前に済むので, 待つ文を出さない
      open()
      asked.length = 0
      pressedAt.length = 0
      settle(3_000)
      began = Date.now()
      const quick = shownLines(part, ctx())
      await vi.advanceTimersByTimeAsync(20_000)
      expect(await quick).toEqual([0, 1])
      expect(asked).toEqual([])
      expect(pressedAt[0]! - began).toBeLessThan(5_500)
    } finally {
      vi.useRealTimers()
    }
  })

  it('止めた後に使う人が学習のプロジェクトのダイアログを閉じていたら, 続けるときはダイアログを開き直してから入力と出力を作る', async () => {
    window.history.replaceState(null, '', '/model?project=p1&part=x')
    const dialogHtml = `<dialog open aria-label="データセットと学習のプロジェクト">
      <section aria-label="データセットから入力と出力を作る"><button id="make">入力と出力を作る</button>
      <div role="status"></div></section>
      <section aria-label="学習のプロジェクトに保存"><p></p><button id="save">この場所に保存</button>
      <p role="status"></p></section></dialog>`
    // ダイアログの外を押して止めたので, ダイアログは閉じ, 開くボタンだけが残っている
    document.body.innerHTML = '<button id="open">データセットと学習のプロジェクト</button>'
    document.getElementById('open')!.addEventListener('click', () => {
      document.body.insertAdjacentHTML('beforeend', dialogHtml)
      document.getElementById('make')!.addEventListener('click', () => {
        document.querySelector(
          '[aria-label="データセットから入力と出力を作る"] [role="status"]',
        )!.textContent = 'データセットから入れました: 目的変数 umbrella'
      })
      document.getElementById('save')!.addEventListener('click', () => {
        document.querySelector(
          '[aria-label="学習のプロジェクトに保存"] [role="status"]',
        )!.textContent = 'models/umbrella.yaml に保存しました。'
      })
    })
    const heading = CHAPTER4_GUIDE[2]!
    const model = CHAPTER4_PARTS[2]![0]!
    const pressed: string[] = []
    const ctx = started(pressed)
    // 「入力と出力を作る」の区切り (2 つ目) で止まった
    ctx.memo.resume = { step: 2, part: 1 }
    // ダイアログを開く文から出す (段階へ移る文と, 入力と出力を作る文から出さない)
    const first = heading.firstLine!(ctx.memo, document)
    expect(heading.lines[first]).toBe(
      '「データセットと学習のプロジェクト」でダイアログを開きます。',
    )
    expect(first).toBe(model.lines.indexOf(heading.lines[first]!))
    expect(ctx.memo.resume).toEqual({ step: 2, part: 0 })
    const said: number[] = []
    ctx.say = async (line) => void said.push(line)
    await heading.run(ctx)
    expect(pressed).toEqual([
      'データセットと学習のプロジェクト',
      '入力と出力を作る',
      'この場所に保存',
    ])
    // ダイアログを開く文より前の文は出さない
    expect(Math.min(...said)).toBe(first)
    // ダイアログが開いたままなら, 止まった区切りから続ける
    ctx.memo.resume = { step: 2, part: 1 }
    expect(heading.firstLine!(ctx.memo, document)).toBe(model.lines.length)
    expect(ctx.memo.resume).toEqual({ step: 2, part: 1 })
  })

  it('2 段目と 6 章でも, ダイアログの中の区切りで止めた後にダイアログが閉じていたら, ダイアログを開く区切りから続ける', () => {
    window.history.replaceState(null, '', '/model?project=p1&part=x')
    document.body.innerHTML = '<button>データセットと学習のプロジェクト</button>'
    for (const [heading, parts, panelStep] of [
      [CHAPTER4_GUIDE[6]!, CHAPTER4_PARTS[6]!, 6],
      [CHAPTER6_GUIDE[2]!, CHAPTER6_PARTS[2]!, 2],
    ] as const) {
      const open = heading.lines.indexOf(
        '「データセットと学習のプロジェクト」でダイアログを開きます。',
      )
      for (const text of ['「入力と出力を作る」を押します。', '「この場所に保存」を押します。']) {
        // その区切りで止まった
        const part = parts.findIndex((item) => item.lines[0] === text)
        expect(part, text).toBeGreaterThan(0)
        const memo = { problem: 'p1', resume: { step: panelStep, part } }
        expect(heading.firstLine!(memo, document), `${panelStep} ${text}`).toBe(open)
      }
    }
  })

  /**
   * 前に保存したモデルの定義がある保存の枠を置く. 「入力と出力を作る」は, 押すと作り直して押せない形を解く.
   * 返すのは「この場所に保存」, 押せない形の文の置き場所, 保存の結果の文
   */
  const savedBefore = () => {
    window.history.replaceState(null, '', '/model?project=p1&part=x')
    document.body.innerHTML = `<dialog open aria-label="データセットと学習のプロジェクト">
      <section aria-label="データセットから入力と出力を作る"><button id="make">入力と出力を作る</button>
      <div role="status">データセットから入れました: 目的変数 umbrella</div></section>
      <section aria-label="学習のプロジェクトに保存"><p>既にファイルがあります。保存すると上書きします。</p>
      <button id="save">この場所に保存</button><div id="note"></div><p role="status"></p></section></dialog>`
    const save = document.getElementById('save') as HTMLButtonElement
    const note = document.getElementById('note')!
    const saveStatus = document.querySelector(
      '[aria-label="学習のプロジェクトに保存"] [role="status"]',
    )!
    // 押すと入力と出力を作り直し, 押せない形を解く
    document.getElementById('make')!.addEventListener('click', () => {
      const status = document.querySelector(
        '[aria-label="データセットから入力と出力を作る"] [role="status"]',
      )!
      status.textContent = ''
      setTimeout(() => {
        status.textContent = 'データセットから入れました: 目的変数 umbrella'
        note.innerHTML = ''
        save.disabled = false
      }, 100)
    })
    return { save, note, saveStatus }
  }

  /** 使う人を待つ間, done が true になるまで 50ms ごとに見る (useGuide の waitUser と同じく) */
  const untilDone = async (done: () => boolean) => {
    while (!done()) await new Promise((resolve) => setTimeout(resolve, 50))
  }

  it('上書きを使う人が決める前に押せない形になったら, 作り直した後にもう一度使う人を待つ', async () => {
    const { save, note, saveStatus } = savedBefore()
    save.addEventListener('click', () => {
      saveStatus.textContent = 'models/umbrella.yaml に保存しました。'
    })
    const pressed: string[] = []
    const ctx = started(pressed)
    let waits = 0
    ctx.waitUser = async (_target, _text, done) => {
      waits++
      if (waits === 1) {
        // 待つ間にテンプレートの読み込みが終わって定義が戻り, 押せない形になる
        save.disabled = true
        note.innerHTML =
          '<p>データセットと入力の形が合わないので、このまま保存すると学習が失敗します。先に「入力と出力を作る」を押してください。</p>'
      } else save.click()
      await untilDone(done)
    }
    const near: string[] = []
    expect(await shownLines(step('「この場所に保存」を押します。'), ctx, near)).toEqual([0, 1, 2])
    // 作り直す文は「入力と出力を作る」の近くに出し, 上書きは案内が押さずに使う人に任せる
    expect(near).toEqual(['入力と出力を作る'])
    expect(pressed).toEqual(['入力と出力を作る'])
    expect(waits).toBe(2)
    expect(saveStatus.textContent).toContain('umbrella')
  })

  it('使う人が上書きを決めて押した後に断られたら, 作り直した後は案内が押す', async () => {
    const { save, note, saveStatus } = savedBefore()
    let saves = 0
    save.addEventListener('click', () => {
      saves++
      if (saves === 1)
        note.innerHTML =
          '<p role="alert">保存しませんでした。「入力と出力を作る」で作り直してから保存してください。</p>'
      else saveStatus.textContent = 'models/umbrella.yaml に保存しました。'
    })
    const pressed: string[] = []
    const ctx = started(pressed)
    let waits = 0
    ctx.waitUser = async (_target, _text, done) => {
      waits++
      save.click()
      await untilDone(done)
    }
    expect(await shownLines(step('「この場所に保存」を押します。'), ctx)).toEqual([0, 1, 2])
    expect(pressed).toEqual(['入力と出力を作る', 'この場所に保存'])
    expect(waits).toBe(1)
    expect(saveStatus.textContent).toContain('umbrella')
  })

  it('保存し直さずに済んだときは, 作り直す文を出さない', async () => {
    window.history.replaceState(null, '', '/model?project=p1&part=x')
    document.body.innerHTML = `<dialog open aria-label="データセットと学習のプロジェクト">
      <section aria-label="学習のプロジェクトに保存"><button>この場所に保存</button><p role="status"></p></section></dialog>`
    document.querySelector('dialog button')!.addEventListener('click', () => {
      document.querySelector('[role="status"]')!.textContent = 'models/a.yaml に保存しました。'
    })
    expect(await shownLines(step('「この場所に保存」を押します。'), started())).toEqual([0, 2])
  })

  it('判定のカードは実験の画面で見出し (h2) を名前にした一番上の枠とする', () => {
    document.body.innerHTML = `<div id="stage"><main>
      <section aria-labelledby="h1x"><h3 id="h1x">名前</h3></section>
      <section aria-labelledby="v"><h2 id="v">比べる相手を上回りました</h2></section>
      <section aria-labelledby="t"><h2 id="t">次に試すこと</h2></section></main></div>`
    window.history.replaceState(null, '', '/train/projects/x/runs/r1?project=p1')
    expect(verdictCard(document)?.getAttribute('aria-labelledby')).toBe('v')
    window.history.replaceState(null, '', '/train/jobs/j1?project=p1')
    expect(verdictCard(document)).toBeNull()
  })

  it('学習の結果が届くのが遅いときは, 先に出る「要点」を判定とみなさず, 判定が出るまで待つ', async () => {
    const summary = '<section aria-labelledby="s"><div><h2 id="s">要点</h2></div></section>'
    window.history.replaceState(null, '', '/train/jobs/j1?project=p1')
    document.body.innerHTML =
      '<div id="stage"><main><a href="/train/projects/x/runs/r1">実験を開く</a></main></div>'
    onClick(document.querySelector('a')!, '/train/projects/x/runs/r1?project=p1')
    const main = document.querySelector('main')!
    document.querySelector('a')!.addEventListener('click', () => (main.innerHTML = summary))
    const opening = step('「実験を開く」を押します。').run(started())
    let opened = false
    void opening.then(() => (opened = true))
    await vi.waitFor(() => expect(main.textContent).toBe('要点'))
    expect(verdictCard(document)).toBeNull()
    await new Promise((done) => setTimeout(done, 300))
    expect(opened).toBe(false)
    main.insertAdjacentHTML(
      'afterbegin',
      '<section aria-labelledby="v"><h2 id="v">比べる相手を上回りました</h2></section>',
    )
    await opening
    expect(verdictCard(document)?.getAttribute('aria-labelledby')).toBe('v')
  })

  it('前に登録した学習のプロジェクトでは, プロジェクトの画面の「学習を起動」を押す', () => {
    document.body.innerHTML = '<a href="/train/projects/x/launch">学習を起動</a>'
    window.history.replaceState(null, '', '/train/projects/x?project=p1')
    expect(launchLink(document)?.textContent).toBe('学習を起動')
    window.history.replaceState(null, '', '/train/projects/x/launch?project=p1')
    expect(launchLink(document)).toBeNull()
  })

  it('モデルを前に保存した問題では, 段階の並びの「モデルの作成・選定」へ移る', () => {
    const nav = '<nav aria-label="段階"><a href="/model">モデルの作成・選定 済み</a></nav>'
    const written =
      '<section aria-label="学習のプロジェクトへ書き出す"><p role="status">学習のプロジェクトへ書き出しました: outputs/dataset</p></section>'
    // 書き出した後のボタンが「学習・評価の段階へ」のとき
    document.body.innerHTML = `${nav}${written}<button>学習・評価の段階へ</button>`
    expect(modelEntry(document)?.textContent).toBe('モデルの作成・選定 済み')
    // 次にすることのバーが別の段階を勧め, 次の段階へのボタンがどちらも無いとき
    document.body.innerHTML = `${nav}${written}<button>推論の段階へ</button>`
    expect(modelEntry(document)?.textContent).toBe('モデルの作成・選定 済み')
    // 「モデルの作成・選定の段階へ」があれば, それを押す
    document.body.innerHTML = `${nav}${written}<button>モデルの作成・選定の段階へ</button>`
    expect(modelEntry(document)?.textContent).toBe('モデルの作成・選定の段階へ')
    // 書き出す前は押す物が無い
    document.body.innerHTML = `${nav}<section aria-label="学習のプロジェクトへ書き出す"><p role="status"></p></section>`
    expect(modelEntry(document)).toBeNull()
  })

  it('「モデルの作成・選定の段階へ」の行き先が押すまでに学習・評価に替わっても, 段階の並びからモデルの作成・選定へ移り直す', async () => {
    window.history.replaceState(null, '', '/data/sources/s1?project=p1')
    document.body.innerHTML = `<nav aria-label="段階"><a id="model" href="/model">モデルの作成・選定 済み</a></nav>
      <section aria-label="学習のプロジェクトへ書き出す"><p role="status">学習のプロジェクトへ書き出しました</p></section>
      <button id="next">モデルの作成・選定の段階へ</button>`
    // 押したときには行き先が学習・評価の段階に替わっている
    document.getElementById('next')!.addEventListener('click', () => {
      window.history.replaceState(null, '', '/train/projects/x?project=p1')
    })
    document.getElementById('model')!.addEventListener('click', (event) => {
      event.preventDefault()
      window.history.replaceState(null, '', '/model?project=p1')
      document.body.insertAdjacentHTML(
        'beforeend',
        '<dialog open aria-label="データセットと学習のプロジェクト"></dialog>',
      )
    })
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    await step('モデルの作成・選定の段階へ移ります。').run(ctx)
    expect(pressed).toEqual(['モデルの作成・選定の段階へ', 'モデルの作成・選定 済み'])
    expect(window.location.pathname).toBe('/model')
  })

  it('前に学習をした問題で「学習・評価の段階へ」が出なければ, 保存した後に段階の並びの「学習・評価」へ移る', () => {
    const nav = '<nav aria-label="段階"><a href="/train">学習・評価 済み</a></nav>'
    const dialog = (
      status: string,
      button = '',
    ) => `${nav}<dialog open aria-label="データセットと学習のプロジェクト">
      <section aria-label="学習のプロジェクトに保存"><p role="status">${status}</p>${button}</section></dialog>`
    document.body.innerHTML = dialog(
      'models/model.yaml に保存しました。',
      '<button>学習・評価の段階へ</button>',
    )
    expect(trainEntry(document)?.textContent).toBe('学習・評価の段階へ')
    document.body.innerHTML = dialog('models/model.yaml に保存しました。')
    expect(trainEntry(document)?.textContent).toBe('学習・評価 済み')
    // 保存する前は押す物が無い
    document.body.innerHTML = dialog('')
    expect(trainEntry(document)).toBeNull()
    // モデルの作成・選定の段階でダイアログが閉じていれば (保存した後に止めて閉じたなど), 段階の並びを使う
    window.history.replaceState(null, '', '/model?project=p1')
    document.body.innerHTML = nav
    expect(trainEntry(document)?.textContent).toBe('学習・評価 済み')
    // 他の段階では使わない
    window.history.replaceState(null, '', '/data?project=p1')
    expect(trainEntry(document)).toBeNull()
  })

  it('定義を読み込む間に「入力と出力を作る」を押して押し直すよう返されたら, 少し置いて押し直す', async () => {
    window.history.replaceState(null, '', '/model?project=p1')
    document.body.innerHTML = `<dialog open aria-label="データセットと学習のプロジェクト">
      <section aria-label="データセットから入力と出力を作る"><button>入力と出力を作る</button><div role="status"></div></section></dialog>`
    let clicks = 0
    document.querySelector('dialog button')!.addEventListener('click', () => {
      clicks += 1
      document.querySelector('[role="status"]')!.textContent =
        clicks === 1
          ? '入力と出力を作る間に定義が変わったので、何も変えていません。もう一度「入力と出力を作る」を押してください。'
          : 'データセットから入れました: 入力 x [4, 3]'
    })
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    await step('「入力と出力を作る」を押します。').run(ctx)
    expect(pressed).toEqual(['入力と出力を作る', '入力と出力を作る'])
  })

  it('前の段の「入れました」が残っていても, 「入力と出力を作る」を押し直す', async () => {
    window.history.replaceState(null, '', '/model?project=p1&part=x')
    // 1 段目で作ったときの文が残っている (段を替えても編集中の定義と文が残る)
    document.body.innerHTML = `<dialog open aria-label="データセットと学習のプロジェクト">
      <section aria-label="データセットから入力と出力を作る"><button>入力と出力を作る</button>
      <div role="status">データセットから入れました: 入力 x [4, 3]、タスク 時系列の予測</div></section></dialog>`
    const status = document.querySelector('[role="status"]')!
    document.querySelector('dialog button')!.addEventListener('click', () => {
      // 押すと結果の文を空に戻し, 少し後にこの段のデータセットから入れた文を出す
      status.textContent = ''
      setTimeout(() => {
        status.textContent = 'データセットから入れました: 入力 x [4, 3]、タスク クラス分類'
      }, 150)
    })
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    await step('「入力と出力を作る」を押します。').run(ctx)
    expect(pressed).toEqual(['入力と出力を作る'])
    expect(status.textContent).toContain('クラス分類')
  })
})

describe('5 章の台本', () => {
  afterEach(() => {
    document.body.innerHTML = ''
    window.history.replaceState(null, '', '/')
  })

  /** 段をつなぐ画面 (推論パッケージは段ごとに選んである. 推論するデータは source) */
  const chainPage = (source = '', bundle = 'b1') =>
    `<div id="stage"><section aria-label="天気"><label for="s0">推論パッケージ</label>
      <select id="s0"><option value="">-</option><option value="b1"${bundle ? ' selected' : ''}>b1</option></select></section>
      <section aria-label="推論する"><div><label for="src">推論するデータ (最新の数日分など、各段の入力の列があるファイル)</label>
      <div><input id="src" value="${source}"><button>選ぶ</button></div></div>
      <div id="reading"></div><button id="run" disabled>段をつないで推論する</button></section></div>`

  /** 推論するデータの読み方の欄に text を出す (読めたら推論のボタンを押せるようにする) */
  const reading = (text: string, readable: boolean) => {
    document.getElementById('reading')!.innerHTML = `<h3>読み方を決める</h3><p>${text}</p>`
    ;(document.getElementById('run') as HTMLButtonElement).disabled = !readable
  }

  /**
   * 手順の文の出し方と押した所を calls に残す案内の部品. 指した要素は, id, 枠の名前, 文の頭の順で書く
   * (光らせる所が文と合うかを確かめるため)
   */
  const recording = (calls: string[]): GuideContext => {
    const ctx = fakeContext([])
    const name = (element: Element | null | undefined) =>
      element
        ? element.id || element.getAttribute('aria-label') || (element.textContent ?? '').trim()
        : ''
    ctx.say = async (line, near) => void calls.push(`say ${line}${near ? ` ${name(near)}` : ''}`)
    ctx.cue = (line) => void calls.push(`cue ${line}`)
    ctx.jump = (line) => void calls.push(`jump ${line}`)
    const press = ctx.press
    ctx.press = async (element) => {
      calls.push(`press ${name(element)}`)
      await press(element)
    }
    ctx.memo.problem = 'p1'
    return ctx
  }

  it('5 章の案内は, 欄の手順の見出し 1 つに 1 つの手順を当て, 見出しを前へ戻らない', () => {
    const chapter = CHAPTERS.find((item) => item.number === 5)!
    expect(chapter.steps.map((item) => item.heading)).toEqual([
      '推論の段階へ移る',
      '推論するデータを選ぶ',
      '段をつないで推論する',
      '結論と理由を読む',
    ])
    // 最後に止まる手順のほかは, 見出しの順に 1 つずつ
    expect(CHAPTER5_GUIDE.map((step) => step.panelStep)).toEqual([0, 1, 2, 3, 3])
    expect(CHAPTER5_PARTS).toHaveLength(chapter.steps.length)
    for (const [index, parts] of CHAPTER5_PARTS.entries())
      expect(CHAPTER5_GUIDE[index]!.lines).toEqual(parts.flatMap((part) => part.lines))
  })

  it('5 章の文は, 使う人を待つ間の文も, 30 字ほどまでの短い文で, 1 つの文に 1 つの「。」だけを置く', () => {
    const lines = [
      ...CHAPTER5_GUIDE.flatMap((step) => step.lines),
      ...PROCEED_TEXTS,
      ...PICK_SOURCE_TEXTS,
      ...UNREADABLE_TEXTS,
      ...INFERRING_TEXTS,
      ...HELD_TEXTS,
    ]
    for (const line of lines) {
      // 英字の列の名前は日本語の字より幅が狭いので, 3 字を 2 字に数える
      const ascii = (line.match(/[ -~]/g) ?? []).length
      expect(Array.from(line).length - ascii / 3, line).toBeLessThanOrEqual(30)
      expect(line.match(/。/g), line).toHaveLength(1)
    }
  })

  it('「推論の段階へ」が無ければ, 待った後だけ段階の並びの「推論」を使う', () => {
    document.body.innerHTML = '<nav aria-label="段階"><a href="/infer">推論 済み</a></nav>'
    expect(inferEntry(document, false)).toBeNull()
    expect(inferEntry(document, true)?.textContent).toBe('推論 済み')
    document.body.insertAdjacentHTML('beforeend', '<button>推論の段階へ</button>')
    expect(inferEntry(document, false)?.textContent).toBe('推論の段階へ')
  })

  it('推論の段階へ移る手順は, 「推論の段階へ」を押したときは段階の並びと一覧の文を出さない', async () => {
    window.history.replaceState(null, '', '/train/projects/x/runs/r1?project=p1')
    document.body.innerHTML =
      '<nav aria-label="段階"><a id="nav" href="/infer">推論</a></nav><div id="stage"><button id="go">推論の段階へ</button></div>'
    document.getElementById('go')!.addEventListener('click', () => {
      window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    })
    // 「次へ」を待つ間に光らせるのは「推論の段階へ」
    expect(CHAPTER5_GUIDE[0]!.firstTarget?.(document)?.id).toBe('go')
    const calls: string[] = []
    await CHAPTER5_GUIDE[0]!.run(recording(calls))
    // 最後の 'say 5' は, 区切りを終えて残りの文を出しきる所
    expect(calls).toEqual(['say 1 go', 'jump 3', 'press go', 'say 3', 'jump 5', 'say 5', 'say 5'])
  })

  it('推論の段階へ移る手順は, 段階の並びの「推論」と一覧の「段に分けた問題」を使ったときだけ, その文を出す', async () => {
    vi.useFakeTimers()
    try {
      // 推論パッケージの画面からは, 「推論の段階へ」が無いので段階の並びの「推論」で一覧へ戻る
      window.history.replaceState(null, '', '/infer/bundles/b1?project=p1')
      document.body.innerHTML = '<nav aria-label="段階"><a id="nav" href="/infer">推論</a></nav>'
      document.getElementById('nav')!.addEventListener('click', (event) => {
        event.preventDefault()
        window.history.replaceState(null, '', '/infer?project=p1')
        // 推論の段階が段をつなぐ画面へ移らないので, 一覧の「段に分けた問題」から開く
        document.body.insertAdjacentHTML(
          'beforeend',
          '<section aria-label="段に分けた問題"><a id="list" href="/infer/chains/p1">傘</a></section>',
        )
        document.getElementById('list')!.addEventListener('click', (inner) => {
          inner.preventDefault()
          window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
        })
      })
      const calls: string[] = []
      const running = CHAPTER5_GUIDE[0]!.run(recording(calls))
      await vi.advanceTimersByTimeAsync(20_000)
      await running
      // 「推論の段階へ」を押す文は飛ばす. 最初の文 (流し始めたときに出る) は押す文でない
      expect(CHAPTER5_GUIDE[0]!.lines[0]).not.toMatch(/押します/)
      expect(calls).toEqual([
        'jump 2',
        'say 2 nav',
        'press nav',
        'say 3',
        'say 4 list',
        'press list',
        'jump 5',
        'say 5',
        'say 5',
      ])
    } finally {
      vi.useRealTimers()
    }
  })

  it('判定が赤の実験の画面では, 「次へ」を待つ間に「承知の上で進む」を光らせる', () => {
    window.history.replaceState(null, '', '/train/projects/x/runs/r1?project=p1')
    document.body.innerHTML =
      '<nav aria-label="段階"><a href="/infer">推論</a></nav><div id="stage"><button id="proceed">承知の上で進む</button></div>'
    expect(CHAPTER5_GUIDE[0]!.firstTarget?.(document)?.id).toBe('proceed')
  })

  it('判定が赤なら, 使う人が「承知の上で進む」を押すのを待ち, 推論の段階を開いてから登録の仕方を出して止まる', async () => {
    window.history.replaceState(null, '', '/train/projects/x/runs/r1?project=p1')
    document.body.innerHTML = '<div id="stage"><button>承知の上で進む</button></div>'
    const calls: string[] = []
    const asked: string[] = []
    const ctx = recording(calls)
    ctx.waitUser = async (target, text, done) => {
      asked.push(joined(text))
      expect(target(document)?.textContent).toBe('承知の上で進む')
      expect(done()).toBe(false)
      // 使う人が押すと, 次の段階への案内が出る
      document.getElementById('stage')!.innerHTML = '<button>推論の段階へ</button>'
      document.querySelector('button')!.addEventListener('click', () => {
        window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
      })
      expect(done()).toBe(true)
    }
    // 赤の実験は自動で登録されないので, 前の推論パッケージで推論しないよう止まる
    await expect(CHAPTER5_GUIDE[0]!.run(ctx)).rejects.toThrow(
      '判定が赤の実験は、推論パッケージとして自動では登録されません。',
    )
    expect(asked).toEqual([PROCEED_TEXTS.join('')])
    // 赤の実験は自動で登録されないので, 推論パッケージが登録される文を出さない
    expect(calls).toEqual(['say 1 推論の段階へ', 'jump 3', 'press 推論の段階へ', 'jump 4'])
  })

  it('「承知の上で進む」を押した後に案内を始めても, 判定が赤なら止まる', async () => {
    window.history.replaceState(null, '', '/train/projects/x/runs/r1?project=p1')
    document.body.innerHTML =
      '<div id="stage"><button>直し方を見る</button><button>推論の段階へ</button></div>'
    document.querySelectorAll('button')[1]!.addEventListener('click', () => {
      window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    })
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    await expect(CHAPTER5_GUIDE[0]!.run(ctx)).rejects.toThrow('判定が赤の実験は、')
    expect(pressed).toEqual(['推論の段階へ'])
    // 登録して「もう一度試す」を押すと, 段をつなぐ画面からそのまま進む
    await CHAPTER5_GUIDE[0]!.run(ctx)
  })

  it('傘の課題でない問題では, 何も押さずに理由を出して止まる', async () => {
    window.history.replaceState(null, '', '/train/projects/x/runs/r1?project=mine')
    document.body.innerHTML = `<select aria-label="問題"><option value="mine" selected>来店数の予測</option></select>
      <button>推論の段階へ</button>`
    const pressed: string[] = []
    await expect(CHAPTER5_GUIDE[0]!.run(fakeContext(pressed))).rejects.toThrow(
      'この章の案内は、3 章で作った傘の課題の問題で使えます。',
    )
    expect(pressed).toEqual([])
  })

  it('推論するデータは使う人が選ぶのを待ち, 学習のときの読み方で読めたら進む', async () => {
    window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    document.body.innerHTML = chainPage()
    document
      .querySelector('button')!
      .addEventListener('click', () =>
        document.body.insertAdjacentHTML(
          'beforeend',
          '<dialog open aria-label="推論するデータ (最新の数日分など、各段の入力の列があるファイル)"><label for="p">パス</label><input id="p"></dialog>',
        ),
      )
    // 「次へ」を待つ間に光らせるのは, 最初に読む 1 段目の推論パッケージの欄
    expect(bundleField(document)?.id).toBe('s0')
    expect(CHAPTER5_GUIDE[1]!.firstTarget?.(document)?.id).toBe('s0')
    const calls: string[] = []
    const asked: string[] = []
    const ctx = recording(calls)
    ctx.waitUser = async (target, text, done) => {
      asked.push(joined(text))
      // ダイアログが開いていれば, 最初に光らせるのはその「パス」
      expect(CHAPTER5_GUIDE[1]!.firstTarget?.(document)?.id).toBe('p')
      // 待つ間はダイアログの「パス」を光らせる. ダイアログを閉じただけで欄が空なら済まない
      expect(target(document)?.id).toBe('p')
      expect(done()).toBe(false)
      document.querySelector('dialog')!.remove()
      expect(target(document)?.textContent).toBe('選ぶ')
      expect(done()).toBe(false)
      ;(document.getElementById('src') as HTMLInputElement).value = '~/data/recent.csv'
      reading('ファイルを確認しています', false)
      expect(done()).toBe(true)
      setTimeout(() => reading('学習のときと同じ読み方で読めます (14 行)。', true), 150)
    }
    await CHAPTER5_GUIDE[1]!.run(ctx)
    // 推論パッケージの欄を光らせて読む文を出してから「選ぶ」を押し, 読めたら読めた 1 行と推論のボタンを指す
    expect(calls).toEqual([
      'say 0 s0',
      'say 1',
      'say 2',
      'say 3 選ぶ',
      'press 選ぶ',
      'say 4',
      'say 5',
      'say 6 学習のときと同じ読み方で読めます (14 行)。',
      'say 7 run',
      'say 7',
    ])
    expect(asked).toEqual([PICK_SOURCE_TEXTS.join('')])
    expect(readingState(document)).toBe('readable')
    expect(readableLine(document)?.textContent).toBe('学習のときと同じ読み方で読めます (14 行)。')
    // 次の手順で最初に押すのは, 最後に指した「段をつないで推論する」
    const next = CHAPTER5_GUIDE[2]!
    expect((next.firstTarget ?? next.target)(document)?.id).toBe('run')
  })

  it('「選ぶ」を押した後の間に使う人がファイルを選び終えていれば, 止まらずに進み, 開くと伝える文を飛ばす', async () => {
    window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    document.body.innerHTML = chainPage()
    document.querySelector('button')!.addEventListener('click', () => {
      document.body.insertAdjacentHTML(
        'beforeend',
        '<dialog open aria-label="推論するデータ"><label for="p">パス</label><input id="p"></dialog>',
      )
      // 押した後の間に使う人がファイルを選び, ダイアログが閉じて欄にファイルが入った
      document.querySelector('dialog')!.remove()
      ;(document.getElementById('src') as HTMLInputElement).value = '~/data/recent.csv'
      reading('学習のときと同じ読み方で読めます (14 行)。', true)
    })
    const calls: string[] = []
    const ctx = recording(calls)
    ctx.waitUser = async (_target, _text, done) => void calls.push(`wait ${done()}`)
    await CHAPTER5_GUIDE[1]!.run(ctx)
    // 「ファイルを選ぶダイアログが開きます。」(4) を飛ばし, 待つ文も出さない
    expect(calls).toEqual([
      'say 0 s0',
      'say 1',
      'say 2',
      'say 3 選ぶ',
      'press 選ぶ',
      'jump 5',
      'say 5',
      'wait true',
      'say 6 学習のときと同じ読み方で読めます (14 行)。',
      'say 7 run',
      'say 7',
    ])
  })

  it('「選ぶ」を押した後の間に使う人がファイルを選ばずにダイアログを閉じたら, 止まらずに「選ぶ」を光らせて待つ', async () => {
    window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    document.body.innerHTML = chainPage()
    document
      .querySelector('button')!
      .addEventListener('click', () =>
        document.body.insertAdjacentHTML(
          'beforeend',
          '<dialog open aria-label="推論するデータ"><label for="p">パス</label><input id="p"></dialog>',
        ),
      )
    const calls: string[] = []
    const ctx = recording(calls)
    const press = ctx.press
    ctx.press = async (element) => {
      await press(element)
      // 押した後の間にダイアログが開き, 使う人が選ばずに閉じた (欄は空のまま)
      await new Promise((resolve) => setTimeout(resolve, 250))
      document.querySelector('dialog')!.remove()
    }
    ctx.waitUser = async (target, _text, done) => {
      calls.push(`wait ${done()} ${target(document)?.textContent}`)
      // 使う人がもう一度開いてファイルを選んだ
      ;(document.getElementById('src') as HTMLInputElement).value = '~/data/recent.csv'
      reading('学習のときと同じ読み方で読めます (14 行)。', true)
    }
    await CHAPTER5_GUIDE[1]!.run(ctx)
    // 開くと伝える文 (4) を飛ばし, 「選ぶ」を光らせて, もう一度開いてもらう
    expect(calls.slice(4, 8)).toEqual(['press 選ぶ', 'jump 5', 'say 5', 'wait false 選ぶ'])
  })

  it('学習のときの読み方で読めなければ, 何をすればよいかを出して推論できる形になるまで待つ', async () => {
    window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    document.body.innerHTML = chainPage('~/data/old.csv')
    document
      .querySelector('button')!
      .addEventListener('click', () =>
        document.body.insertAdjacentHTML(
          'beforeend',
          '<dialog open aria-label="推論するデータ"><label for="p">パス</label><input id="p"></dialog>',
        ),
      )
    const asked: string[] = []
    const calls: string[] = []
    const ctx = recording(calls)
    ctx.waitUser = async (target, text, done) => {
      asked.push(joined(text))
      if (asked.length === 1) {
        // 前に推論したファイルが入っていれば, 閉じただけでもそのファイルを使う
        document.querySelector('dialog')!.remove()
        reading('このファイルの読み方を決めてください。推論にはこの読み方を使います。', false)
        expect(done()).toBe(true)
        return
      }
      expect(target(document)?.querySelector('h3')?.textContent).toBe('読み方を決める')
      expect(done()).toBe(false)
      reading('この読み方で、3 列、14 行を読めます。', true)
      expect(done()).toBe(true)
    }
    await CHAPTER5_GUIDE[1]!.run(ctx)
    expect(asked).toEqual([PICK_SOURCE_TEXTS.join(''), UNREADABLE_TEXTS.join('')])
    // 学習のときの読み方で読めた文は出ていないので, 読めた文を飛ばして推論のボタンを指す
    expect(calls.slice(-3)).toEqual(['jump 7', 'say 7 run', 'say 7'])
  })

  it('推論パッケージの無い段があれば, 登録するかを使う人に任せて何も押さずに止まる', async () => {
    window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    document.body.innerHTML = chainPage('', '')
    expect(missingBundle(document)).toBe(true)
    const pressed: string[] = []
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    await expect(CHAPTER5_GUIDE[1]!.run(ctx)).rejects.toThrow('推論パッケージの無い段があります。')
    expect(pressed).toEqual([])
  })

  it('「段をつないで推論する」を押して結果を待ち, 結論が止められていれば使う人が出すのを待つ', async () => {
    window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    document.body.innerHTML = chainPage('~/data/recent.csv')
    reading('学習のときと同じ読み方で読めます (14 行)。', true)
    // 元の実験の判定が赤の結果の画面は, 「承知の上で結論を見る」を押すまで, 結論を止めた枠だけを出す
    // (「最終の答え」も出さない)
    document.getElementById('run')!.addEventListener('click', () => {
      window.history.replaceState(null, '', '/infer/results/r1?project=p1&part=x')
      document.body.innerHTML = `<div id="stage">
        <section aria-label="結論はまだ出していません"><button>承知の上で結論を見る</button></section></div>`
    })
    const calls: string[] = []
    const asked: string[] = []
    const ctx = recording(calls)
    ctx.waitUser = async (target, text, done) => {
      asked.push(joined(text))
      if (asked.length === 1) {
        expect(done()).toBe(true)
        return
      }
      expect(target(document)?.textContent).toBe('承知の上で結論を見る')
      // 開いたことの文は, 使う人が結論を出すまで出さない
      expect(calls).toEqual(['say 1 run', 'say 2 run', 'press run'])
      expect(done()).toBe(false)
      document.getElementById('stage')!.innerHTML =
        `<section aria-label="最終の答え"><div id="latest">
        <p>最も新しい答え</p><p>2026-12-13: 傘を持っていく</p></div></section>
        <section aria-label="結論"></section>`
      expect(done()).toBe(true)
    }
    await CHAPTER5_GUIDE[2]!.run(ctx)
    // 押す前にボタンを指し, 結論が出たら, 次の手順で最初に読む「最終の答え」の大きく出る答えの近くに文を出す
    expect(calls).toEqual(['say 1 run', 'say 2 run', 'press run', 'say 3 latest', 'say 3'])
    expect(asked).toEqual([INFERRING_TEXTS.join(''), HELD_TEXTS.join('')])
    // 指した所が消えたときと, 手順を飛ばしたときに, 「次へ」を待つ間に光らせる所も大きく出る答え
    expect(CHAPTER5_GUIDE[2]!.target?.(document)?.id).toBe('latest')
    const next = CHAPTER5_GUIDE[3]!
    expect(next.firstTarget?.(document)?.id).toBe('latest')
    // 結果の画面の後にもう一度動かしても, 推論し直さず, 起きていない操作の文を出さない
    calls.length = 0
    await CHAPTER5_GUIDE[2]!.run(ctx)
    expect(calls).toEqual(['jump 3'])
  })

  it('「次へ」を待つ間に使う人が「段をつないで推論する」を押していれば, 押し直さずに結果の画面を待つ', async () => {
    window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    document.body.innerHTML = chainPage('~/data/recent.csv')
    reading('学習のときと同じ読み方で読めます (14 行)。', true)
    const run = document.getElementById('run') as HTMLButtonElement
    run.textContent = '推論しています…'
    run.disabled = true
    const calls: string[] = []
    const ctx = recording(calls)
    ctx.waitUser = async (_target, _text, done) => {
      expect(done()).toBe(false)
      window.history.replaceState(null, '', '/infer/results/r1?project=p1&part=x')
      document.body.innerHTML =
        '<div id="stage"><section aria-label="最終の答え"><div id="latest"><p>最も新しい答え</p></div></section><section aria-label="結論"></section></div>'
      expect(done()).toBe(true)
    }
    await CHAPTER5_GUIDE[2]!.run(ctx)
    // 押さず, 案内が押す文も出さない (最初の文は押したかに関わらず合う文)
    expect(calls).toEqual(['jump 3', 'say 3 latest', 'say 3'])
    expect(CHAPTER5_GUIDE[2]!.lines[0]).not.toMatch(/押します/)
  })

  it('結果の画面で大きく出る答えが少し待っても出なければ, 「最終の答え」の枠の近くに開いたことの文を出す', async () => {
    vi.useFakeTimers()
    try {
      window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
      document.body.innerHTML = chainPage('~/data/recent.csv')
      reading('学習のときと同じ読み方で読めます (14 行)。', true)
      document.getElementById('run')!.addEventListener('click', () => {
        window.history.replaceState(null, '', '/infer/results/r1?project=p1&part=x')
        // 「最終の答え」の中身が読み込み中のまま
        document.body.innerHTML =
          '<div id="stage"><section aria-label="最終の答え"></section><section aria-label="結論"></section></div>'
      })
      const calls: string[] = []
      const ctx = recording(calls)
      ctx.waitUser = async (_target, _text, done) => {
        expect(done()).toBe(true)
      }
      const running = CHAPTER5_GUIDE[2]!.run(ctx)
      await vi.advanceTimersByTimeAsync(4_000)
      // 5 秒までは大きく出る答えを待つ
      expect(calls).toEqual(['say 1 run', 'say 2 run', 'press run'])
      await vi.advanceTimersByTimeAsync(2_000)
      await running
      expect(calls).toEqual(['say 1 run', 'say 2 run', 'press run', 'say 3 最終の答え', 'say 3'])
    } finally {
      vi.useRealTimers()
    }
  })

  it('押した直後のボタンは推論の終わりとみなさず, 推論した後に結果の画面が開かなければ止まる', async () => {
    window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    document.body.innerHTML = chainPage('~/data/recent.csv')
    reading('学習のときと同じ読み方で読めます (14 行)。', true)
    const ctx = fakeContext([])
    ctx.memo.problem = 'p1'
    ctx.waitUser = async (_target, _text, done) => {
      const run = document.getElementById('run') as HTMLButtonElement
      // 押した直後 (まだ「推論しています…」に替わる前) は終わっていない
      expect(done()).toBe(false)
      run.textContent = '推論しています…'
      run.disabled = true
      expect(done()).toBe(false)
      // 推論が終わって押せる形に戻ったが, 結果の画面は開いていない
      run.textContent = '段をつないで推論する'
      run.disabled = false
      expect(done()).toBe(true)
    }
    await expect(CHAPTER5_GUIDE[2]!.run(ctx)).rejects.toThrow('推論が終わりませんでした。')
  })

  it('推論の段階へ移る手順と推論する手順は, 始めた画面に合わせて, 「次へ」を待つ間に光らせる所を変える', () => {
    // 段をつなぐ画面で始めたときは, 段階の並びの「推論」でなく, 次の手順で最初に読む推論パッケージの欄
    window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    document.body.innerHTML = `<nav aria-label="段階"><a id="nav" href="/infer">推論</a></nav>${chainPage('')}`
    expect(CHAPTER5_GUIDE[0]!.target?.(document)?.id).toBe('s0')
    reading('学習のときと同じ読み方で読めます (14 行)。', true)
    expect(CHAPTER5_GUIDE[2]!.target?.(document)?.id).toBe('run')
    // 結果の画面で始めたときは, 推論の段階へ移る手順は何も光らせない. 推論する手順は「最終の答え」の頭
    window.history.replaceState(null, '', '/infer/results/r1?project=p1')
    document.body.innerHTML = `<nav aria-label="段階"><a id="nav" href="/infer">推論</a></nav>
      <div id="stage"><section id="final" aria-label="最終の答え"><div id="latest"><p>最も新しい答え</p></div></section>
      <section aria-label="結論"></section></div>`
    expect(CHAPTER5_GUIDE[0]!.target?.(document)).toBeNull()
    expect(CHAPTER5_GUIDE[2]!.target?.(document)?.id).toBe('latest')
    // 大きく出る答えがまだ無ければ, 「最終の答え」の枠
    document.getElementById('latest')!.remove()
    expect(CHAPTER5_GUIDE[2]!.target?.(document)?.id).toBe('final')
    // 実験の画面では, 段階の並びの「推論」(「推論の段階へ」が無いとき)
    window.history.replaceState(null, '', '/train/projects/x/runs/r1?project=p1')
    document.body.innerHTML =
      '<nav aria-label="段階"><a id="nav" href="/infer">推論</a></nav><div id="stage"></div>'
    expect(CHAPTER5_GUIDE[0]!.target?.(document)?.id).toBe('nav')
  })

  it('結果の画面で, 最終の答え, 結論, 理由の欄の頭の損の 1 行を指す', () => {
    window.history.replaceState(null, '', '/infer/results/r1?project=p1')
    document.body.innerHTML = `<div id="stage"><section aria-label="最終の答え">
      <div id="latest"><p>最も新しい答え</p><p>2026-12-13: 傘を持っていく</p></div></section>
      <section aria-label="結論"><p>結論</p></section>
      <section aria-labelledby="h"><h2 id="h">差がはっきりしない理由</h2><div><p>成功の基準</p>
      <p>損 (答え合わせできた 11 日): この結論どおりにした場合 10</p></div></section></div>`
    expect(finalAnswer(document)?.getAttribute('aria-label')).toBe('最終の答え')
    // 「最終の答え」は枠の頭の大きく出る答えを指す
    expect(latestAnswer(document)?.id).toBe('latest')
    expect(conclusionCard(document)?.getAttribute('aria-label')).toBe('結論')
    expect(lossLine(document)?.textContent).toMatch(/^損 \(答え合わせできた/)
    // 損の行が無ければ (答え合わせできた日が無い), 結論の後の理由の欄を指す
    lossLine(document)!.remove()
    expect(lossLine(document)?.querySelector('h2')?.textContent).toBe('差がはっきりしない理由')
    // 結果の画面でなければ指さない
    window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    expect(finalAnswer(document)).toBeNull()
    expect(latestAnswer(document)).toBeNull()
    expect(lossLine(document)).toBeNull()
  })

  it('結論と理由を読む手順は, 文に合わせて光らせる所を, 最終の答え, 答えの表, 結論, 判定のラベル, 損の 1 行へ移す', async () => {
    window.history.replaceState(null, '', '/infer/results/r1?project=p1')
    document.body.innerHTML = `<div id="stage">
      <section aria-label="最終の答え"><div id="latest"><p>最も新しい答え</p></div>
      <div id="answers"><table><tr><td>2026-12-13</td></tr></table></div></section>
      <section aria-label="結論"><div id="label" data-verdict="caution"><span>この結果: 注意</span></div><p>結論</p></section>
      <section aria-labelledby="h"><h2 id="h">差がはっきりしない理由</h2><div><p>成功の基準</p>
      <p id="loss">損 (答え合わせできた 11 日): この結論どおりにした場合 10</p></div></section></div>`
    expect(answerTable(document)?.id).toBe('answers')
    expect(verdictLabel(document)?.id).toBe('label')
    const calls: string[] = []
    await CHAPTER5_GUIDE[3]!.run(recording(calls))
    expect(calls).toEqual([
      // 最終の答え (0〜5). 枠の頭の大きく出る答えを光らせ, 表の文では表を光らせる
      'say 0 latest',
      'say 3',
      'say 4 answers',
      'say 5',
      'say 5',
      // 結論 (6〜14). 判定の色の文ではラベルを光らせる
      'jump 6',
      'say 6 結論',
      'say 6 結論',
      'say 8',
      'say 9 label',
      'say 14',
      'say 14',
      // 損の 1 行 (15〜21)
      'jump 15',
      'say 15 loss',
      'say 15 loss',
      'say 21',
      'say 21',
    ])
    // 大きく出る答え, 表, 判定のラベルが無ければ, 枠ごと光らせる
    document.getElementById('latest')!.remove()
    document.getElementById('answers')!.remove()
    document.getElementById('label')!.remove()
    expect(latestAnswer(document)).toBeNull()
    expect(answerTable(document)).toBeNull()
    expect(verdictLabel(document)).toBeNull()
    calls.length = 0
    await CHAPTER5_GUIDE[3]!.run(recording(calls))
    expect(calls).toContain('say 0 最終の答え')
    expect(calls).toContain('say 4 最終の答え')
    expect(calls).toContain('say 9 結論')
  })

  it('結論と理由を読む手順は, 読む所が無ければ理由を出して止まる', async () => {
    window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    document.body.innerHTML = '<div id="stage"></div>'
    await expect(CHAPTER5_GUIDE[3]!.run(recording([]))).rejects.toThrow(
      '「最終の答え」が画面に出ていません。',
    )
  })
})

describe('6 章の台本', () => {
  afterEach(() => {
    document.body.innerHTML = ''
    window.history.replaceState(null, '', '/')
    vi.unstubAllGlobals()
  })

  /** 問題の API が, 2 段目の作る列 umbrella の比べる値を value として返すようにする */
  const problemWithDerive = (value: string) => {
    const fetched = vi.fn(async () =>
      Response.json({
        parts: [
          { name: '1 段目', handoff: { data: { source: { options: { derive: [] } } } } },
          {
            name: SECOND_PART_NAME,
            handoff: {
              data: {
                source: {
                  options: { derive: [{ name: 'umbrella', column: 'rain', compare: '>=', value }] },
                },
              },
            },
          },
        ],
      }),
    )
    vi.stubGlobal('fetch', fetched)
    return fetched
  }

  /** 6 章の見出し heading (0 から) の, index 番目の区切り */
  const part = (heading: number, index: number) => CHAPTER6_PARTS[heading]![index]!

  /** 傘の課題の問題 p1 を始めた案内の部品 */
  const started = (pressed: string[] = []) => {
    const ctx = fakeContext(pressed)
    ctx.memo.problem = 'p1'
    return ctx
  }

  /**
   * 区切り item を流し, 吹き出しに出る文の番号を順に返す (4 章の台本のテストと同じ). 区切りの最初の文は始めから
   * 出ている. jump は次に出す文を先へ送り, say と cue はその文まで 1 つずつ出す. 最後は joinParts と同じく,
   * 区切りの最後の文まで出す. near を渡すと, say で文の近くに置いた要素を, id, 枠の名前, 文の順で足す. waited を
   * 渡すと, 使う人を待つ所 (waitUser) を呼んだときに吹き出しに出ている文を足す (待ちを終えると吹き出しはこの文に
   * 戻る)
   */
  const shownLines = async (
    item: GuidePart,
    ctx: GuideContext,
    near: string[] = [],
    waited: string[] = [],
  ): Promise<number[]> => {
    const shown = [0]
    const wait = ctx.waitUser
    ctx.waitUser = async (target, texts, done) => {
      waited.push(item.lines[shown.at(-1)!]!)
      await wait(target, texts, done)
    }
    let floor = 0
    const reach = (line: number) => {
      while (shown.at(-1)! < line) shown.push(Math.max(shown.at(-1)! + 1, floor))
    }
    ctx.say = async (line, element) => {
      if (element)
        near.push(
          element.id || element.getAttribute('aria-label') || (element.textContent ?? '').trim(),
        )
      reach(line)
    }
    ctx.cue = reach
    ctx.jump = (line) => {
      floor = Math.max(floor, line)
    }
    await item.run(ctx)
    reach(item.lines.length - 1)
    return shown
  }

  /** 結果の画面 (「調整する」の欄の開閉のボタンを持つ. expanded なら開いている) */
  const resultPage = (expanded: boolean, inner = '') => {
    window.history.replaceState(null, '', '/infer/results/r1?project=p1')
    document.body.innerHTML = `<div id="stage"><section aria-label="結論"><p>2026-12-13 は傘を持っていく</p></section>
      <section aria-labelledby="f"><h2 id="f"><button aria-expanded="${expanded}">調整する 既定のまま</button></h2>
      <div id="fold">${inner}</div></section></div>`
  }

  /** 「前提を変えて試す」の枠 (見逃しの損は miss) */
  const trial = (
    miss: string,
  ) => `<section id="trial" aria-labelledby="t"><div><h2 id="t">前提を変えて試す</h2>
    <button id="reset" disabled>元に戻す</button></div>
    <label for="m">見逃し 1 日の損</label><input id="m" type="range" />
    <input type="text" aria-label="見逃し 1 日の損 (数)" value="${miss}" /><div id="check"></div></section>`

  /** 問題の設定の 5 の節 (「段」の欄で 2 段目を選んでいるかは second. 開閉の欄の中身は fold) */
  const sectionFive = (
    second: boolean,
    fold = '',
  ) => `<nav aria-label="問いの節"><button>5 段</button></nav>
    <h2>5. 段</h2><section aria-label="段"><ol aria-label="段の並び">
    <li><button aria-pressed="${!second}">1 段目「天気」</button><button>書き出す</button></li>
    <li><button id="second" aria-pressed="${second}">2 段目「${SECOND_PART_NAME}」</button><button>書き出す</button></li></ol></section>${fold}`

  it('6 章の案内は, 欄の手順の見出し 1 つに 1 つの手順を当て, 見出しを前へ戻らない', () => {
    const chapter = CHAPTERS.find((item) => item.number === 6)!
    expect(chapter.steps.map((item) => item.heading)).toEqual([
      '損の比を動かす',
      '傘の決め方を変える',
      '学習までやり直す',
      'もう一度推論する',
      '2 つの結果を比べる',
    ])
    // 最後に止まる手順のほかは, 見出しの順に 1 つずつ
    expect(CHAPTER6_GUIDE.map((step) => step.panelStep)).toEqual([0, 1, 2, 3, 4, 4])
    expect(CHAPTER6_PARTS).toHaveLength(chapter.steps.length)
    for (const [index, parts] of CHAPTER6_PARTS.entries())
      expect(CHAPTER6_GUIDE[index]!.lines).toEqual(parts.flatMap((item) => item.lines))
    // 学習までやり直す所は, 4 章の 2 段目と同じ区切りを使う (書き出す区切りは頭の 1 文だけが違う)
    const lines = (items: readonly GuidePart[]) => items.map((item) => item.lines)
    const retrain = CHAPTER6_PARTS[2]!
    const [secondTrain, secondVerdict] = [CHAPTER4_PARTS[6]!, CHAPTER4_PARTS[7]!]
    expect(retrain[3]!.lines.slice(1)).toEqual(secondTrain[0]!.lines.slice(1))
    expect(lines(retrain.slice(4, 9))).toEqual(lines(secondTrain.slice(1)))
    expect(retrain[9]!.lines).toEqual(secondVerdict[0]!.lines)
    expect(retrain).toHaveLength(11)
  })

  it('6 章の文は, 学習を待つ間の文も, 30 字ほどまでの短い文で, 1 つの文に 1 つの「。」だけを置く', () => {
    for (const line of [...CHAPTER6_GUIDE.flatMap((step) => step.lines), ...REDO_TRAINING_TEXTS]) {
      // 英字の列の名前は日本語の字より幅が狭いので, 3 字を 2 字に数える
      const ascii = (line.match(/[ -~]/g) ?? []).length
      expect(Array.from(line).length - ascii / 3, line).toBeLessThanOrEqual(30)
      expect(line.match(/。/g), line).toHaveLength(1)
    }
  })

  it('「次へ」を待つ間は, 次の見出しの手順で最初に押すか入れる所を光らせる', () => {
    const first = (heading: number) => {
      const element = CHAPTER6_GUIDE[heading]!.firstTarget?.(document)
      return element?.id || element?.getAttribute('aria-label') || element?.textContent?.trim()
    }
    // 損の比を動かす: たたんだ「調整する」. 開いていれば見逃しの損の欄
    resultPage(false)
    expect(first(0)).toBe('調整する 既定のまま')
    resultPage(true, trial('5'))
    expect(first(0)).toBe('見逃し 1 日の損 (数)')
    // 傘の決め方を変える: 段階の並びの「問題の設定」
    document.body.innerHTML =
      '<nav aria-label="段階"><a href="/problem/problems/p1">問題の設定</a></nav>'
    expect(first(1)).toBe('問題の設定')
    // 学習までやり直す: 2 段目の行の「書き出す」. 5 の節が開いていなければ, 5 の節を開くボタン
    window.history.replaceState(null, '', '/problem/problems/p1')
    document.body.innerHTML = sectionFive(true)
    expect(CHAPTER6_GUIDE[2]!.firstTarget?.(document)?.textContent).toBe('書き出す')
    expect(CHAPTER6_GUIDE[2]!.firstTarget?.(document)?.closest('li')?.textContent).toContain(
      '2 段目',
    )
    document.body.innerHTML =
      '<nav aria-label="問いの節"><button>5 段</button></nav><h2>4. 解き方</h2>'
    expect(first(2)).toBe('5 段')
    // もう一度推論する手順の前は, 学習までやり直す手順が判定のカードを読んで終わるので, 待つ間は判定のカードが
    // 光ったまま (次の手順の最初の所は使わない. 下のテストで見る)
    // 2 つの結果を比べる: 結果の画面のたたんだ「調整する」
    resultPage(false)
    expect(first(4)).toBe('調整する 既定のまま')
  })

  it('もう一度推論する手順を始めたときは, 最初に「推論の段階へ」を光らせ, 判定が赤なら「承知の上で進む」を光らせる', () => {
    const first = () => {
      const element = CHAPTER6_GUIDE[3]!.firstTarget?.(document)
      return element?.textContent?.trim()
    }
    window.history.replaceState(null, '', '/train/projects/x/runs/r1?project=p1')
    document.body.innerHTML = '<div id="stage"><button>推論の段階へ</button></div>'
    expect(first()).toBe('推論の段階へ')
    document.body.innerHTML =
      '<div id="stage"><button>直し方を見る</button><button>承知の上で進む</button></div>'
    expect(first()).toBe('承知の上で進む')
  })

  it('今の画面が手順のどこに当たるかを, URL と作り直しの進みで見分ける', () => {
    const place = (url: string, redo?: 'redo' | 'inferred') => {
      window.history.replaceState(null, '', url)
      return chapter6Place(document, { problem: 'p1', redo })
    }
    expect(place('/infer/results/r1?project=p1')).toBe(0)
    expect(place('/infer/results/r1?project=p1', 'redo')).toBe(7)
    expect(place('/problem/problems/p1')).toBe(1)
    expect(place('/data/sources/s1?project=p1')).toBe(2)
    expect(place('/model?project=p1')).toBe(3)
    expect(place('/train/projects/x/runs/r2?project=p1')).toBe(4)
    expect(place('/infer/chains/p1?project=p1', 'redo')).toBe(5)
    expect(place('/infer/chains/p1?project=p1', 'inferred')).toBe(8)
    // 比べの画面の URL も /infer/results/ で始まるが, 結果の画面とはみなさない
    expect(place('/infer/results/compare?ids=a,b&project=p1', 'inferred')).toBe(9)
  })

  it('結果の画面で見逃しの損を入れ, 決め直した結論を待ち, 「この値を問題に反映する」は押さずに「元に戻す」で戻す', async () => {
    resultPage(false)
    const fold = document.querySelector('button')!
    fold.addEventListener('click', () => {
      fold.setAttribute('aria-expanded', 'true')
      document.getElementById('fold')!.innerHTML = trial('5')
    })
    // 「元に戻す」を押すと, 問題の値に戻って押せなくなる
    document.getElementById('stage')!.addEventListener('click', (event) => {
      const target = event.target as HTMLButtonElement
      if (target.id === 'reset') target.disabled = true
    })
    const pressed: string[] = []
    const ctx = started(pressed)
    ctx.type = async (element, text) => {
      element.value = text
      // 値を動かすと「元に戻す」と「この値を問題に反映する」が出て, 試した前提で結論が決め直される
      ;(document.getElementById('reset') as HTMLButtonElement).disabled = false
      document.getElementById('check')!.innerHTML =
        '<div><h3>試した前提で答え合わせを数え直す</h3><table></table></div><div><button>この値を問題に反映する</button></div>'
      document
        .querySelector('[aria-label="結論"]')!
        .insertAdjacentHTML('beforeend', '<p>前提を変えて試した結論。</p>')
    }
    await CHAPTER6_GUIDE[0]!.run(ctx)
    // 「元に戻す」は押すが, 「この値を問題に反映する」は押さない
    expect(pressed).toEqual(['調整する 既定のまま', '元に戻す'])
    expect(missField(document)?.value).toBe(TRIAL_MISS_COST)
    expect(trialCheck(document)?.querySelector('h3')?.textContent).toBe(
      '試した前提で答え合わせを数え直す',
    )
  })

  it('「調整する」の欄を開く区切りは, 開いていれば何も言わず, 開いたときは開いた枠の近くに文を出す', async () => {
    resultPage(false)
    const fold = document.querySelector('button')!
    fold.addEventListener('click', () => {
      fold.setAttribute('aria-expanded', 'true')
      document.getElementById('fold')!.innerHTML = trial('5')
    })
    const near: string[] = []
    expect(await shownLines(part(0, 0), started(), near)).toEqual([0, 1, 2])
    expect(near).toEqual(['調整する 既定のまま', 'trial'])
    // 開いていれば, 文を出さない (区切りを飛ばす)
    const calls: string[] = []
    const ctx = started()
    ctx.say = async (line) => void calls.push(`say ${line}`)
    await part(0, 0).run(ctx)
    expect(calls).toEqual([])
  })

  it('見逃しの損が試す値以下のときは, 上げる値を入れる文を出して結論を決め直させる', async () => {
    for (const [miss, want, typed] of [
      ['5', [0, 1, 3, 4], TRIAL_MISS_COST],
      ['3', [0, 1, 3, 4], TRIAL_MISS_COST],
      // 空の欄は 0 と数えず, 試す値を入れる
      ['', [0, 1, 3, 4], TRIAL_MISS_COST],
      [TRIAL_MISS_COST, [0, 2, 3, 4], TRIAL_MISS_COST_ELSE],
      [`${TRIAL_MISS_COST}.0`, [0, 2, 3, 4], TRIAL_MISS_COST_ELSE],
      ['1', [0, 2, 3, 4], TRIAL_MISS_COST_ELSE],
    ] as const) {
      resultPage(true, trial(miss))
      const values: string[] = []
      const ctx = started()
      ctx.type = async (element, text) => {
        values.push(text)
        // 同じ値を入れても結論は決め直されないので, 違う値のときだけ数え直しの表を出す
        if (element.value !== text)
          document.getElementById('check')!.innerHTML =
            '<div><h3>試した前提で答え合わせを数え直す</h3><table></table></div>'
        element.value = text
      }
      expect(await shownLines(part(0, 1), ctx)).toEqual(want)
      expect(values).toEqual([typed])
      expect(trialCheck(document)).not.toBeNull()
    }
  })

  it('数え直した表を読む所は, 見逃しの損を下げたか上げたかに合う文だけを出す', async () => {
    const read = part(0, 3)
    expect(read.lines[0]).toBe('「試した前提で答え合わせを数え直す」の表を読みます。')
    for (const [miss, want] of [
      // 付録の値から TRIAL_MISS_COST に下げた: 境目の確率が上がり, 持っていく日は同じか少なくなる
      [TRIAL_MISS_COST, [0, 3, 4, 5, 6]],
      // 問題の値が TRIAL_MISS_COST 以下で, TRIAL_MISS_COST_ELSE に上げた: 持っていく日は同じか多くなる
      [TRIAL_MISS_COST_ELSE, [0, 1, 2, 5, 6]],
    ] as const) {
      resultPage(true, trial(miss))
      document.getElementById('check')!.innerHTML =
        '<div id="table"><h3>試した前提で答え合わせを数え直す</h3><table></table></div>'
      const near: string[] = []
      const shown = await shownLines(read, started(), near)
      expect(shown).toEqual(want)
      expect(near).toEqual(['table'])
      const texts = shown.map((line) => read.lines[line]!)
      expect(
        texts.some((text) => text.includes(miss === TRIAL_MISS_COST ? '多く' : '少なく')),
      ).toBe(false)
    }
  })

  it('この区切りで試した値が欄に残っていれば, 入れ直さず, 入れる文も出さずに決め直した結論を待つ', async () => {
    // 試す値を入れた後に止めて続けた: 欄は試した値のままで, 「元に戻す」が押せる. 問題の値が試す値以下で
    // 上げる値を入れた後も同じ
    for (const miss of [TRIAL_MISS_COST, TRIAL_MISS_COST_ELSE]) {
      resultPage(true, trial(miss))
      ;(document.getElementById('reset') as HTMLButtonElement).disabled = false
      const values: string[] = []
      const ctx = started()
      ctx.type = async (_element, text) => void values.push(text)
      // 決め直しは少し後に届く
      setTimeout(() => {
        document
          .querySelector('[aria-label="結論"]')!
          .insertAdjacentHTML('beforeend', '<p data-tried>前提を変えて試した結論。</p>')
      }, 50)
      const near: string[] = []
      expect(await shownLines(part(0, 1), ctx, near), miss).toEqual([0, 3, 4])
      expect(values, miss).toEqual([])
      expect(near).toEqual(['見逃し 1 日の損 (数)'])
      expect(conclusionCard(document)?.querySelector('[data-tried]')).not.toBeNull()
    }
  })

  it('2 段目を書き出し直す区切りは, 名前を入れる前に名前の文を出し, 書き出した後に続けたときは何もしない', async () => {
    window.history.replaceState(null, '', '/problem/problems/p1')
    document.body.innerHTML = `<dialog open aria-label="学習のプロジェクトを書き出す">
      <label for="name">実験の名前</label><input id="name" />
      <button>書き出して次の段階へ</button></dialog>`
    document.querySelector('button')!.addEventListener('click', () => {
      document.querySelector('dialog')!.removeAttribute('open')
      window.history.replaceState(null, '', '/data/sources?project=p1')
    })
    const pressed: string[] = []
    const near: string[] = []
    const ctx = started(pressed)
    ctx.memo.redo = 'redo'
    expect(await shownLines(part(2, 1), ctx, near)).toEqual([0, 1, 2, 3, 4])
    expect((document.getElementById('name') as HTMLInputElement).value).toBe(REDO_EXPERIMENT_NAME)
    expect(pressed).toEqual(['書き出して次の段階へ'])
    expect(near).toEqual(['name', '書き出して次の段階へ'])
    // 書き出してデータの分析の段階へ移った後は, 名前を入れず, 文も出さない. 最初の文は済んでいても合う
    const calls: string[] = []
    const again = started()
    again.memo.redo = 'redo'
    again.say = async (line) => void calls.push(`say ${line}`)
    again.type = async () => void calls.push('type')
    await part(2, 1).run(again)
    expect(calls).toEqual([])
    expect(part(2, 1).lines[0]).toBe('作り直した 2 段目に、実験の名前を付けます。')
  })

  it('6 章で学習を待つ間は, 「次へ」を待たずに実験の画面を開くことを出す (4 章の文は変えない)', async () => {
    const startPart = CHAPTER6_PARTS[2]!.find((item) =>
      item.lines.includes('「学習を開始」を押します。'),
    )!
    window.history.replaceState(null, '', '/train/projects/x/launch?project=p1')
    document.body.innerHTML = '<div id="stage"><main><button>学習を開始</button></main></div>'
    document.querySelector('button')!.addEventListener('click', () => {
      window.history.replaceState(null, '', '/train/jobs/j1?project=p1')
      document.querySelector('main')!.innerHTML =
        '<section aria-label="ジョブ"><span role="img" aria-label="状態: 完了"></span></section>'
    })
    const asked: string[] = []
    const ctx = started()
    ctx.memo.redo = 'redo'
    ctx.waitUser = async (_target, text, done) => {
      asked.push(joined(text))
      expect(done()).toBe(true)
    }
    await startPart.run(ctx)
    expect(asked).toEqual([REDO_TRAINING_TEXTS.join('')])
    expect(REDO_TRAINING_TEXTS.at(-1)).not.toContain('次へ')
    expect(REDO_TRAINING_TEXTS.slice(0, -1)).toEqual(TRAINING_TEXTS.slice(0, -1))
  })

  it('作り直しを始めた後の画面では, 損の比の手順を飛ばす', async () => {
    window.history.replaceState(null, '', '/data/sources/s1?project=p1')
    const fetched = problemWithDerive('5')
    const pressed: string[] = []
    const ctx = started(pressed)
    await CHAPTER6_GUIDE[0]!.run(ctx)
    expect(pressed).toEqual([])
    expect(ctx.memo.redo).toBe('redo')
    // 問題から読むのは, 作り直しを始めたかを記録していない最初の 1 回だけ
    expect(fetched).toHaveBeenCalledTimes(1)
    expect(fetched.mock.calls[0]).toEqual(['/api/problem/problems/p1', expect.objectContaining({})])
  })

  it('作り直しの進みを記録していないまま実験の画面で始め, 2 段目の比べる値が変わっていなければ, 問題の設定へ戻る所から始める', async () => {
    window.history.replaceState(null, '', '/train/projects/x/runs/r2?project=p1')
    document.body.innerHTML = `<nav aria-label="段階"><a href="/problem/problems/p1">問題の設定</a></nav>`
    problemWithDerive('1')
    const pressed: string[] = []
    const ctx = started(pressed)
    document.querySelector('a')!.addEventListener('click', (event) => {
      event.preventDefault()
      window.history.replaceState(null, '', '/problem/problems/p1')
      document.body.innerHTML = '<nav aria-label="問いの節"></nav>'
    })
    // 損の比の手順は飛ばし, 問題の設定へ戻る区切りは飛ばさない
    await CHAPTER6_GUIDE[0]!.run(ctx)
    expect(pressed).toEqual([])
    expect(ctx.memo.redo).toBeUndefined()
    expect(await shownLines(part(1, 0), ctx)).toEqual([0, 1, 2])
    expect(pressed).toEqual(['問題の設定'])
    expect(ctx.memo.redo).toBe('redo')
  })

  it('問題の API から 2 段目の作る列の比べる値を読み, 読めなければ null を返す', async () => {
    const signal = new AbortController().signal
    problemWithDerive('5')
    expect(await secondPartDerive('p1', signal)).toBe('5')
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('', { status: 404 })),
    )
    expect(await secondPartDerive('p1', signal)).toBeNull()
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('network')
      }),
    )
    expect(await secondPartDerive('p1', signal)).toBeNull()
  })

  it('5 の節の段の欄の 2 段目と, データの読み方の 2 段目の「読み方を変える」を探す', () => {
    document.body.innerHTML = `<section aria-label="段"><ol aria-label="段の並び">
      <li><button aria-pressed="true">1 段目「天気」</button><button>書き出す</button></li>
      <li><button aria-pressed="false">2 段目「傘」</button><button>書き出す</button></li></ol></section>
      <section aria-labelledby="r"><h3 id="r">データの読み方</h3><ul>
      <li><span>「天気」の段: data.csv</span><button>読み方を変える</button></li>
      <li><span>「傘」の段: data.csv</span><button id="second">読み方を変える</button></li></ul></section>`
    expect(partButton(document, '2 段目')?.textContent).toBe('2 段目「傘」')
    expect(reshapeButton(document)?.id).toBe('second')
  })

  it('2 段目を選ぶ区切りは, 押したときだけ押す文を出し, 最後に選ばれた 2 段目を指す', async () => {
    window.history.replaceState(null, '', '/problem/problems/p1')
    // 5 の節が開いておらず, 2 段目も選ばれていない
    document.body.innerHTML =
      '<nav aria-label="問いの節"><button>5 段</button></nav><h2>4. 解き方</h2>'
    document.querySelector('nav button')!.addEventListener('click', () => {
      document.body.innerHTML = sectionFive(false)
      document.getElementById('second')!.addEventListener('click', (event) => {
        ;(event.target as Element).setAttribute('aria-pressed', 'true')
      })
    })
    const pressed: string[] = []
    const near: string[] = []
    expect(await shownLines(part(1, 1), started(pressed), near)).toEqual([0, 1, 2, 3])
    expect(pressed).toEqual(['5 段', `2 段目「${SECOND_PART_NAME}」`])
    expect(near).toEqual(['5 段', 'second', 'second'])
    // 開いていて選ばれていれば, 選ばれた 2 段目を指す文だけを出す
    document.body.innerHTML = sectionFive(true)
    const again: string[] = []
    expect(await shownLines(part(1, 1), started(again))).toEqual([0, 3])
    expect(again).toEqual([])
  })

  it('読み方を変える区切りは, 「調整する」の欄が開いていれば欄を開く文を出さない', async () => {
    window.history.replaceState(null, '', '/problem/problems/p1')
    const rows = `<section aria-labelledby="r"><h3 id="r">データの読み方</h3><ul>
      <li><span>「${SECOND_PART_NAME}」の段: data.csv</span><button id="reshape">読み方を変える</button></li></ul></section>`
    const openShape = () =>
      document.getElementById('reshape')!.addEventListener('click', () => {
        document.body.insertAdjacentHTML(
          'beforeend',
          '<dialog open aria-label="読み方を決める: data.csv"></dialog>',
        )
      })
    document.body.innerHTML = sectionFive(
      true,
      '<h2><button id="fold" aria-expanded="false">調整する</button></h2><div id="more"></div>',
    )
    document.getElementById('fold')!.addEventListener('click', () => {
      document.getElementById('fold')!.setAttribute('aria-expanded', 'true')
      document.getElementById('more')!.innerHTML = rows
      openShape()
    })
    const pressed: string[] = []
    expect(await shownLines(part(1, 2), started(pressed))).toEqual([0, 1, 2, 3])
    expect(pressed).toEqual(['調整する', '読み方を変える'])
    document.body.innerHTML = sectionFive(
      true,
      `<h2><button aria-expanded="true">調整する</button></h2>${rows}`,
    )
    openShape()
    const again: string[] = []
    expect(await shownLines(part(1, 2), started(again))).toEqual([0, 2, 3])
    expect(again).toEqual(['読み方を変える'])
  })

  it('読み方を決めるダイアログで作る列の比べる値を入れ直して読む', async () => {
    window.history.replaceState(null, '', '/problem/problems/p1')
    document.body.innerHTML = `<dialog open aria-label="読み方を決める: data.csv">
      <div aria-label="1 番目の作る列"><input value="umbrella" /><select aria-label="元の列"><option>rain</option></select>
      <input id="value" value="1" /></div><button>この読み方で読む</button></dialog>`
    document.querySelector('dialog button')!.addEventListener('click', () => {
      document.querySelector('dialog')!.removeAttribute('open')
    })
    const pressed: string[] = []
    const near: string[] = []
    expect(await shownLines(part(1, 3), started(pressed), near)).toEqual([0, 1, 2, 3, 4])
    expect((document.getElementById('value') as HTMLInputElement).value).toBe('5')
    expect(pressed).toEqual(['この読み方で読む'])
    expect(near).toEqual(['value', 'この読み方で読む'])
  })

  it('2 段目のデータの画面を開く区切りは, バーのボタンの名前を書いた文を出し, 開いたら書き出す欄を指す', async () => {
    const dataPart = CHAPTER6_PARTS[2]!.find((item) =>
      item.lines.includes('ここが 2 段目のデータの画面です。'),
    )!
    const region =
      '<section aria-label="学習のプロジェクトへ書き出す"><button>学習のプロジェクトへ書き出す</button></section>'
    const parts = `<select aria-label="段"><option>天気</option><option>${SECOND_PART_NAME}</option></select>`
    /** データの分析の段階の一覧で, バーに 2 段目のボタン (見える名前は label) が出ている画面 */
    const listPage = (label: string) => {
      window.history.replaceState(null, '', '/data?project=p1')
      document.body.innerHTML = `${parts}<section aria-label="次にすること">
        <a href="/data/sources/s2" aria-label="2 段目「${SECOND_PART_NAME}」の${label}">${label}</a></section>`
      document.querySelector('a')!.addEventListener('click', (event) => {
        event.preventDefault()
        window.history.replaceState(null, '', '/data/sources/s2?project=p1')
        document.querySelector<HTMLSelectElement>('select')!.selectedIndex = 1
        document.body.insertAdjacentHTML('beforeend', region)
      })
    }
    for (const [label, want] of [
      ['学習のプロジェクトへ書き出す', [0, 1, 3]],
      ['この問題から始める', [0, 2, 3]],
    ] as const) {
      listPage(label)
      const pressed: string[] = []
      const near: string[] = []
      expect(await shownLines(dataPart, started(pressed), near), label).toEqual(want)
      expect(pressed).toEqual([label])
      expect(near).toEqual([
        `2 段目「${SECOND_PART_NAME}」の${label}`,
        '学習のプロジェクトへ書き出す',
      ])
    }
    // 既に開いていれば, バーを押す文を出さない
    window.history.replaceState(null, '', '/data/sources/s2?project=p1')
    document.body.innerHTML = parts + region
    document.querySelector<HTMLSelectElement>('select')!.selectedIndex = 1
    const near: string[] = []
    expect(await shownLines(dataPart, started(), near)).toEqual([0, 3])
    expect(near).toEqual(['学習のプロジェクトへ書き出す'])
  })

  it('推論の段階へ移る区切りは, 押した所の文だけを出し, 判定が赤なら登録される文を出さない', async () => {
    const runPage = (red: boolean) => {
      window.history.replaceState(null, '', '/train/projects/x/runs/r1?project=p1')
      document.body.innerHTML = `<nav aria-label="段階"><a href="/infer">推論</a></nav><div id="stage">
        ${red ? '<button>直し方を見る</button>' : ''}<button id="go">推論の段階へ</button></div>`
      document.getElementById('go')!.addEventListener('click', () => {
        window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
      })
    }
    runPage(false)
    const pressed: string[] = []
    const ctx = started(pressed)
    ctx.memo.redo = 'redo'
    expect(await shownLines(part(3, 0), ctx)).toEqual([0, 1, 3, 5])
    expect(pressed).toEqual(['推論の段階へ'])
    // 判定が赤の実験は自動で登録されないので, 登録される文を出さずに止まる
    runPage(true)
    const red = started()
    red.memo.redo = 'redo'
    const shown: number[] = [0]
    red.say = async (line) => void shown.push(line)
    await expect(part(3, 0).run(red)).rejects.toThrow('判定が赤の実験は、')
    expect(shown).toEqual([0, 1])
    // 「承知の上で進む」が出ていれば, それを光らせ, 押すよう頼んで待つ (案内は押さない)
    runPage(true)
    document
      .getElementById('stage')!
      .insertAdjacentHTML('afterbegin', '<button id="proceed">承知の上で進む</button>')
    expect(CHAPTER6_GUIDE[3]!.target(document)?.id).toBe('proceed')
    const asking = started()
    asking.memo.redo = 'redo'
    const asked: string[] = []
    asking.waitUser = async (target, text, done) => {
      asked.push(joined(text))
      expect(target(document)?.id).toBe('proceed')
      // 使う人が押すと消える
      document.getElementById('proceed')!.remove()
      expect(done()).toBe(true)
    }
    await expect(part(3, 0).run(asking)).rejects.toThrow('判定が赤の実験は、')
    expect(asked).toEqual([PROCEED_TEXTS.join('')])
    // 段をつなぐ画面で始めたときは, 何もしないので段階の並びの「推論」を光らせない
    window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    document.body.innerHTML = '<nav aria-label="段階"><a href="/infer">推論</a></nav>'
    expect(part(3, 0).target(document)).toBeNull()
  })

  it('推論するデータは, 前のファイルが読めればそのまま使い, 選ばれていないか読めなければ選ぶ文を出す', async () => {
    /** 段をつなぐ画面 (推論するデータは source, 読み方の欄の文は reading) */
    const chainPage = (source: string, reading: string) => {
      window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
      document.body.innerHTML = `<div id="stage"><label for="s0">推論パッケージ</label>
        <select id="s0"><option value="b2" selected>b2</option></select>
        <label for="src">推論するデータ</label><div><input id="src" value="${source}"><button id="pick">選ぶ</button></div>
        <div id="reading">${reading}</div></div>`
      // 「選ぶ」でダイアログが開き, 使う人が選ぶと, 学習のときの読み方で読める
      document.getElementById('pick')!.addEventListener('click', () => {
        document.body.insertAdjacentHTML(
          'beforeend',
          '<dialog open aria-label="推論するデータを選ぶ"></dialog>',
        )
        document.getElementById('reading')!.innerHTML =
          '<h3>読み方を決める</h3><p>学習のときと同じ読み方で読めます (14 行)。</p>'
      })
    }
    const readable = '<h3>読み方を決める</h3><p>学習のときと同じ読み方で読めます (14 行)。</p>'
    const unreadable = '<h3>読み方を決める</h3><p>列 rain がありません。</p>'
    for (const [source, reading, want, pressing] of [
      ['~/data/recent.csv', readable, [0, 1, 2, 7], []],
      ['', '', [0, 3, 5, 6, 7], ['選ぶ']],
      ['~/data/old.csv', unreadable, [0, 1, 4, 5, 6, 7], ['選ぶ']],
    ] as const) {
      chainPage(source, reading)
      const pressed: string[] = []
      const waited: string[] = []
      const ctx = started(pressed)
      ctx.memo.redo = 'redo'
      expect(await shownLines(part(3, 1), ctx, [], waited), source || '空').toEqual(want)
      expect(pressed).toEqual(pressing)
      // 使う人が選ぶのを待つ直前の文は, 「選ぶ」を押す文ではなく, ファイルを選ぶのが使う人だと伝える文
      expect(waited).toEqual(pressing.length === 0 ? [] : ['ファイルはあなたが選びます。'])
    }
  })

  it('段をつないで推論したら, 結果の画面の「調整する」の近くに文を出し, 推論したことを記録する', async () => {
    window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    document.body.innerHTML = '<div id="stage"><button id="run">段をつないで推論する</button></div>'
    document.getElementById('run')!.addEventListener('click', () => {
      window.history.replaceState(null, '', '/infer/results/r2?project=p1')
      document.body.innerHTML = `<div id="stage"><section aria-label="結論"><p>傘を持っていく</p></section>
        <h2><button aria-expanded="false">調整する 既定のまま</button></h2></div>`
    })
    const pressed: string[] = []
    const near: string[] = []
    const waited: string[] = []
    const ctx = started(pressed)
    ctx.memo.redo = 'redo'
    expect(await shownLines(part(3, 2), ctx, near, waited)).toEqual([0, 1, 2, 3])
    expect(pressed).toEqual(['段をつないで推論する'])
    expect(near).toEqual(['run', 'run', '調整する 既定のまま'])
    // 推論を待つ直前の文は, 押す文ではなく, 推論が何をするかを伝える文
    expect(waited).toEqual(['前の段の予測を、次の段の入力に渡します。'])
    expect(ctx.memo.redo).toBe('inferred')
  })

  it('名前を付ける区切りは, 「調整する」の欄が開いていれば欄を開く文を出さない', async () => {
    const named = () =>
      document.getElementById('stage')!.addEventListener('click', (event) => {
        const target = event.target as Element
        if (target.textContent !== 'この名前にする') return
        target.replaceWith('名前: 傘は5mm以上')
      })
    resultPage(false)
    const fold = document.querySelector('button')!
    fold.addEventListener('click', () => {
      fold.setAttribute('aria-expanded', 'true')
      document.getElementById('fold')!.innerHTML = '<button>この名前にする</button>'
    })
    named()
    const pressed: string[] = []
    const ctx = started(pressed)
    ctx.memo.redo = 'inferred'
    expect(await shownLines(part(4, 0), ctx)).toEqual([0, 1, 2, 3])
    expect(pressed).toEqual(['調整する 既定のまま', 'この名前にする'])
    resultPage(true, '<button>この名前にする</button>')
    named()
    const again = started()
    again.memo.redo = 'inferred'
    expect(await shownLines(part(4, 0), again)).toEqual([0, 2, 3])
  })

  it('パンくずで段をつなぐ画面へ移る区切りは, URL が替わった後も画面が描かれるまで待つ', async () => {
    resultPage(true)
    document.body.insertAdjacentHTML(
      'afterbegin',
      '<nav aria-label="パンくず"><a href="/infer">推論</a><a href="/infer/chains/p1">傘の問題</a></nav>',
    )
    let drawn = false
    document.querySelector('nav a:last-child')!.addEventListener('click', (event) => {
      event.preventDefault()
      // URL は先に替わり, 段をつなぐ画面は少し後で描かれる
      window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
      setTimeout(() => {
        document.body.innerHTML = '<div id="stage"><button>段をつないで推論する</button></div>'
        drawn = true
      }, 150)
    })
    const pressed: string[] = []
    const ctx = started(pressed)
    ctx.memo.redo = 'inferred'
    expect(await shownLines(part(4, 1), ctx)).toEqual([0, 1, 2])
    expect(pressed).toEqual(['傘の問題'])
    expect(drawn).toBe(true)
  })

  it('段をつなぐ画面で新しい 2 つの結果にチェックを入れて比べ, 比べの画面の読む所を指す', async () => {
    /** 段をつなぐ画面 (「詳しく見る」を開くと, 「この問題の結果」が出る) */
    const drawChain = () => {
      document.body.innerHTML = `<div id="stage"><button>段をつないで推論する</button>
        <section aria-labelledby="d"><h2 id="d"><button id="fold" aria-expanded="false">詳しく見る</button></h2>
        <div id="more"></div></section></div>`
      const fold = document.getElementById('fold')!
      fold.addEventListener('click', () => {
        fold.setAttribute('aria-expanded', 'true')
        document.getElementById('more')!.innerHTML =
          `<section aria-labelledby="c"><header><h2 id="c">この問題の結果</h2>
        <button id="go" disabled>選んだ結果を比べる (0 件)</button></header><ul>
        <li><input type="checkbox" aria-label="傘は5mm以上 (12/22 10:00) の結果を比べる" /></li>
        <li><input type="checkbox" aria-label="12/22 09:00 の結果を比べる" /></li>
        <li><input type="checkbox" aria-label="12/21 09:00 の結果を比べる" /></li></ul></section>`
        document.querySelectorAll('input').forEach((box) =>
          box.addEventListener('click', () => {
            const chosen = document.querySelectorAll('input:checked').length
            ;(document.getElementById('go') as HTMLButtonElement).disabled = chosen < 2
          }),
        )
        document.getElementById('go')!.addEventListener('click', () => {
          window.history.replaceState(null, '', '/infer/results/compare?ids=a,b&project=p1')
          document.body.innerHTML = `<div id="stage"><section aria-labelledby="w"><h2 id="w">何が違うか</h2></section>
          <table><tbody><tr><th scope="row">比べる相手との損の差 違う</th><td>比べる相手より 2 大きい</td></tr></tbody></table></div>`
        })
      })
    }
    // URL が段をつなぐ画面に替わった直後は, 前の結果の画面 (そこにも「詳しく見る」がある) が残る. 消える前の
    // 画面の欄を押さず, 段をつなぐ画面が描かれるのを待つ
    window.history.replaceState(null, '', '/infer/chains/p1?project=p1')
    document.body.innerHTML = `<div id="stage"><section aria-labelledby="r"><h2 id="r">
      <button id="stale" aria-expanded="false">詳しく見る</button></h2></section></div>`
    let stale = false
    document.getElementById('stale')!.addEventListener('click', () => (stale = true))
    setTimeout(drawChain, 150)
    const pressed: string[] = []
    const ctx = started(pressed)
    ctx.memo.redo = 'inferred'
    expect(await shownLines(part(4, 2), ctx)).toEqual([0, 1, 2, 3, 4, 5])
    expect(stale).toBe(false)
    // チェックボックスは名前の文字を持たないので, 押した記録は空の文字になる
    expect(pressed).toEqual(['詳しく見る', '', '', '選んだ結果を比べる (0 件)'])
    expect(changesCard(document)?.textContent).toBe('何が違うか')
    expect(gapRow(document)?.querySelector('td')?.textContent).toBe('比べる相手より 2 大きい')
    // 比べの画面で始め直しても, 比べ直さない
    await part(4, 2).run(ctx)
    expect(pressed).toHaveLength(4)
    // 読む区切りは, 「何が違うか」と損の差の行を光らせる
    const near: string[] = []
    await shownLines(part(4, 3), ctx, near)
    await shownLines(part(4, 4), ctx, near)
    expect(near).toEqual(['何が違うか', '比べる相手との損の差 違う比べる相手より 2 大きい'])
  })
})

describe('押した後に済んだかを見る所', () => {
  it('押す前と同じ文が出ても, ボタンが処理中の名前に替わって戻ったのを見ていれば済みとみなす', () => {
    document.body.innerHTML =
      '<section id="r"><p role="status">入れました</p></section><button id="b">入力と出力を作る</button>'
    let busy = false
    const done = statusChanged(
      () => document.getElementById('r'),
      '入れました',
      () => busy,
    )
    // 押す前の文が残っているだけでは済みとみなさない
    expect(done()).toBe(false)
    // 処理中の間は, 前の段の文が残っていても済みとみなさない
    busy = true
    expect(done()).toBe(false)
    // 処理が終わり, 文が出ていれば済み
    busy = false
    expect(done()).toBe(true)
    // busy を渡さなければ, 同じ文のままでは済みとみなさない
    const plain = statusChanged(() => document.getElementById('r'), '入れました')
    expect(plain()).toBe(false)
  })
})
