import { UMBRELLA_ANSWERS, umbrellaAnswer } from './answers'
import { CHAPTERS } from './chapters'
import { GuideMismatch } from './driver'
import {
  CHAPTER3_GUIDE,
  answerQuestion,
  currentSection,
  guideFor,
  openedProblem,
  type GuideContext,
} from './script'

/** 光らせずにすぐ入れて押す, テスト用の案内の部品 */
function fakeContext(pressed: string[]): GuideContext {
  return {
    signal: new AbortController().signal,
    doc: document,
    point: async () => {},
    type: async (element, text) => {
      element.value = text
    },
    press: async (element) => {
      pressed.push(element.textContent?.trim() || element.getAttribute('value') || element.id)
      element.click()
    },
    waitUser: async () => {},
    memo: { problem: null },
  }
}

describe('画面の案内の台本', () => {
  beforeEach(() => {
    document.body.innerHTML = ''
  })

  it('3 章にだけ台本があり, 手順の文は「。」で閉じ, 欄の手順の行を指す', () => {
    expect(guideFor(3)).toBe(CHAPTER3_GUIDE)
    expect(guideFor(2)).toBeNull()
    expect(guideFor(null)).toBeNull()
    const chapter = CHAPTERS.find((item) => item.number === 3)!
    for (const step of CHAPTER3_GUIDE) {
      expect(step.text).toMatch(/。$/)
      expect(step.text).not.toMatch(/[^ -~], |[^ -~]\. /)
      expect(step.panelStep).toBeGreaterThanOrEqual(0)
      expect(step.panelStep).toBeLessThan(chapter.steps.length)
    }
    // 2 つの段の書き出しまで台本があり, 最後の手順だけが使う人に任せる手順
    expect(CHAPTER3_GUIDE.map((step) => step.handOff === true)).toEqual(
      CHAPTER3_GUIDE.map((_, index) => index === CHAPTER3_GUIDE.length - 1),
    )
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

  it('3 の節の要因と打ち手は行ごとに入れ, チェックを入れて「保存」を押す', async () => {
    document.body.innerHTML = `
      <div>
        <textarea id="q-decomposition" aria-label="要因 1"></textarea>
        <textarea aria-label="打ち手 1"></textarea>
        <input type="checkbox" aria-label="1 行目を機械学習で手伝う" />
        <button>行を足す</button><button>保存</button>
      </div>`
    const pressed: string[] = []
    await answerQuestion(fakeContext(pressed), 'decomposition')
    expect(document.querySelector<HTMLTextAreaElement>('[aria-label="打ち手 1"]')!.value).toBe(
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
      '「今の値」の答えが付録にありません。',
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
    const answerStep = CHAPTER3_GUIDE[2]!
    await expect(answerStep.run(ctx)).rejects.toThrow('案内で作った問題が開いていません。')
    expect(pressed).toEqual([])
    expect(document.querySelector<HTMLInputElement>('input')!.value).toBe('')
    window.history.replaceState(null, '', '/')
  })

  it('列を選ぶ問いは列ごとに印を付けてから「選び終えた」を押す', async () => {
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

  it('書き出すダイアログに直すところの印があれば, 使う人が印を付けるのを待ってから書き出す', async () => {
    document.body.innerHTML = `
      <dialog open aria-label="学習のプロジェクトを書き出す">
        <label><input type="checkbox" />それでも書き出す (一覧を確認した)</label>
        <button>答えていない問いが残ったまま書き出して次の段階へ</button>
      </dialog>`
    const pressed: string[] = []
    const asked: string[] = []
    const ctx = fakeContext(pressed)
    ctx.waitUser = async (target, text, done) => {
      asked.push(text)
      // 光らせるのは印. 使う人が印を付けたことにする
      const box = target(document) as HTMLInputElement
      box.checked = true
      expect(done()).toBe(true)
    }
    const go = document.querySelector('button')!
    go.addEventListener('click', () => window.history.replaceState(null, '', '/data/sources'))
    const exportStep = CHAPTER3_GUIDE.find((step) =>
      step.text.startsWith('「書き出して次の段階へ」'),
    )!
    await exportStep.run(ctx)
    expect(asked).toHaveLength(1)
    expect(asked[0]).toContain('「それでも書き出す」に印を付けてください。')
    expect(pressed).toEqual(['答えていない問いが残ったまま書き出して次の段階へ'])
    window.history.replaceState(null, '', '/')
  })
})
