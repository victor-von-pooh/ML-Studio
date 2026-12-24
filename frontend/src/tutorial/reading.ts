import { findByRole, isVisible } from './driver.ts'
import type { GuidePart, GuideStep } from './script.ts'

/**
 * 画面を操作しない章 (0 章, 1 章, 2 章, 7 章, 付録) の画面の案内の台本 (docs/DESIGN.md の 12 の節の
 * 「画面の案内」). アプリは画面に何も入れず, 押しもしない. 欄の手順の見出し 1 つに 1 つの手順を当て, 「次へ」で
 * 見出し 1 つの短い文を 1 つずつ流す. 文ごとに光らせる所を決め (区切り), 文を替えるときに光らせる所も替える.
 * 光らせる所は ML-Studio が持つ部品 (上部のバー, 次にすることのバー, チュートリアルの欄) だけにし, 役割と画面の
 * 名前で探す. 各アプリの中の作りには頼らない (2 の節). 光らせる所が無い文は, 吹き出しを画面の中ほどに出す
 * (centered)
 */

/** 光らせる所の探し方 */
type Find = (doc: Document) => Element | null

/**
 * ML-Studio の上部のバー. 段階の画面にも header があるので, 問題の欄 (`studio-project`. どの画面にも出す)
 * を含む header にする
 */
export function topBar(doc: Document): HTMLElement | null {
  return doc.getElementById('studio-project')?.closest('header') ?? null
}

/** 上部のバーの, ホームへ戻るリンク (家の絵とアプリの名前) */
export function homeLink(doc: Document): HTMLElement | null {
  const bar = topBar(doc)
  return bar === null ? null : findByRole(bar, 'link', /ML-Studio/)
}

/** 上部のバーの「問題」の欄 */
export function problemSelect(doc: Document): HTMLElement | null {
  const bar = topBar(doc)
  return bar === null ? null : findByRole(bar, 'combobox', '問題')
}

/** 上部のバーの段階の並び (ホームでは出ないので null) */
export function stageList(doc: Document): HTMLElement | null {
  return doc.querySelector<HTMLElement>('nav[aria-label="段階"]')
}

/** 次にすることのバー (問題の段階の画面を開いていなければ出ないので null) */
export function nextStepBar(doc: Document): HTMLElement | null {
  return doc.querySelector<HTMLElement>('section[aria-labelledby="next-step-name"]')
}

/**
 * チュートリアルの欄. 狭い画面で畳んでいるときは右の端のつまみ (案内を始めると, 重ねる幅では欄を畳むため)
 */
export function tutorialPanel(doc: Document): HTMLElement | null {
  return (
    doc.getElementById('tutorial-panel') ??
    doc.querySelector<HTMLElement>('[data-testid="tutorial-handle"]')
  )
}

/** チュートリアルの欄の中で, 役割と名前の合う要素 (欄を畳んでいれば null) */
function inPanel(
  doc: Document,
  role: 'button' | 'link',
  name: string | RegExp,
): HTMLElement | null {
  const panel = doc.getElementById('tutorial-panel')
  return panel === null ? null : findByRole(panel, role, name)
}

/** チュートリアルの欄の「次の章」(欄を畳んでいれば, 欄のつまみ) */
export function nextChapter(doc: Document): HTMLElement | null {
  return inPanel(doc, 'button', '次の章') ?? tutorialPanel(doc)
}

/** チュートリアルの欄の「この章の説明を読む」(欄を畳んでいれば, 欄のつまみ) */
export function detailButton(doc: Document): HTMLElement | null {
  return inPanel(doc, 'button', 'この章の説明を読む') ?? tutorialPanel(doc)
}

/** 2 章の欄の, 気象庁のページへのリンク (欄を畳んでいれば, 欄のつまみ) */
export function jmaLink(doc: Document): HTMLElement | null {
  return inPanel(doc, 'link', /^気象庁の過去の気象データ・ダウンロード/) ?? tutorialPanel(doc)
}

/** 7 章の欄の「気象庁ホームページについて」のリンク (欄を畳んでいれば, 欄のつまみ) */
export function aboutLink(doc: Document): HTMLElement | null {
  return inPanel(doc, 'link', /^気象庁ホームページについて/) ?? tutorialPanel(doc)
}

/** 光らせる所が無い (吹き出しを画面の真ん中に出す) */
export function none(): null {
  return null
}

/** 「この章の説明を読む」で開いた, 手順の全文の並び */
const FULL_STEPS = '#tutorial-detail ol[aria-label="手順の全文"]'

/** selector の要素が見えていればそれ, 無ければ「この章の説明を読む」(説明を閉じているときは, 開く所を光らせる) */
function inDetail(doc: Document, selector: string): HTMLElement | null {
  const element = doc.querySelector<HTMLElement>(selector)
  return element !== null && isVisible(element) ? element : detailButton(doc)
}

/** 手順の全文の並び (付録では答えの一覧. 説明を閉じていれば「この章の説明を読む」) */
export function answerList(doc: Document): HTMLElement | null {
  return inDetail(doc, FULL_STEPS)
}

/**
 * 手順の全文の並びで, 欄の手順の index 番目 (0 から) の行 (付録では, その見出しの答え. 説明を閉じていれば
 * 「この章の説明を読む」)
 */
export function answersOf(index: number): Find {
  return function appendixAnswers(doc) {
    return inDetail(doc, `${FULL_STEPS} > li:nth-child(${index + 1})`)
  }
}

/** 読む章の区切り (同じ所を光らせて出す文の組) */
type ReadPart = Pick<GuidePart, 'lines' | 'target'>

/** target を光らせたまま lines を 1 つずつ出す区切り */
function show(target: Find, ...lines: string[]): ReadPart {
  return { lines, target }
}

/**
 * 欄の手順の panelStep 番目の見出しに当てる, 読むだけの手順. 区切りの文をつないで 1 つずつ出し, 吹き出しに
 * 出している文の区切りの所を光らせる (lineTargets). 3 章の区切り (joinParts) は区切りを始めるときに光らせる所を
 * 先に替えるので, 読む章では文と光らせる所がずれるため, 文ごとに持たせる. last は章の最後の手順 (流れ終えたら
 * 「次へ」を出さずに止まる)
 */
function readStep(panelStep: number, parts: readonly ReadPart[], last = false): GuideStep {
  const lines = parts.flatMap((part) => part.lines)
  const lineTargets = parts.flatMap((part) => part.lines.map(() => part.target))
  return {
    lines,
    lineTargets,
    panelStep,
    target: lineTargets[0] ?? none,
    // 画面を操作しない手順なので, 文を全て順に出す (何も操作しなかった手順は最後の文だけを出すため)
    run: (ctx) => ctx.say(lines.length - 1),
    centered: true,
    ...(last ? { handOff: true } : {}),
  }
}

/**
 * 0 章 (はじめに) の台本. 欄の見出しは 1 章から 6 章の流れなので, ML-Studio の画面の各所を, その所を使う章の
 * 見出しに振り分けて光らせ, 何をする所かを出す
 */
export const CHAPTER0_GUIDE: readonly GuideStep[] = [
  // 課題を段に分けるかを考える. 1 章は欄を読む章なので, 欄と「この章の説明を読む」をここで出す
  readStep(0, [
    show(
      none,
      'チュートリアルは、傘の課題を例に進めます。',
      '傘の課題は、3 日後に折り畳み傘を持っていくかです。',
      '1 章では、課題を段に分けるかを考えます。',
      '1 章は、画面の外で考える章です。',
    ),
    show(
      tutorialPanel,
      '右側は、チュートリアルの欄です。',
      'チュートリアルの欄には、章ごとに手順の見出しが並びます。',
      'チュートリアルの欄は、段階を移っても開いたまま残ります。',
    ),
    show(
      detailButton,
      '欄の「この章の説明を読む」で、章の説明が開きます。',
      '章の説明には、章で決めることと手順の全文があります。',
      '自分の課題ならどう決めるかも、章の説明にあります。',
      '傘の課題での答えも、章の説明で読めます。',
    ),
  ]),
  // データを用意する
  readStep(1, [
    show(
      none,
      '2 章では、課題に使うデータを用意します。',
      '2 章も、画面の外でする章です。',
      '傘の課題では、気象庁の過去の気象データを使います。',
    ),
  ]),
  // 問題の設定で問いに答える. 3 章で使う上部のバーの各所を出す
  readStep(2, [
    show(
      none,
      '3 章では、問題の設定の段階で問いに答えます。',
      '問いに答えたら、問題を段ごとに書き出します。',
    ),
    show(
      topBar,
      '画面の一番上は、上部のバーです。',
      '上部のバーは、どの画面にも出ます。',
      '上部のバーの左には、ホームへ戻るリンクがあります。',
      '上部のバーには、問題の欄と段階の並びもあります。',
      '上部のバーの右の端には、チュートリアルのボタンがあります。',
    ),
    show(
      homeLink,
      '家の絵とアプリの名前を押すと、ホームへ戻ります。',
      'ホームには、問題の一覧と「新しい問題を作る」があります。',
    ),
    show(
      problemSelect,
      '「問題」の欄で、開く問題を選びます。',
      'どの段階も、「問題」の欄で選んだ 1 つの問題を扱います。',
      '段に分けた問題では、「問題」の欄の横に「段」の欄も出ます。',
    ),
    show(
      stageList,
      '段階の並びには、問題の設定から推論までの段階があります。',
      '問題の設定の次は、データの分析とモデルの作成・選定です。',
      'モデルの作成・選定の次は、学習・評価と推論です。',
      '段階の並びの 5 つの段階は、左から順に進めます。',
      '済んだ段階には、段階の並びで緑の点が付きます。',
      '段階の並びはホームでは出ず、問題を開くと出ます。',
    ),
  ]),
  // 次にすることのバーで学習まで通す
  readStep(3, [
    show(
      nextStepBar,
      '4 章では、次にすることのバーで学習まで通します。',
      '段ごとに、データの分析から学習・評価までを通します。',
      '次にすることのバーは、次に何をするかを 1 つ出します。',
      '次にすることのバーには、何をするかに加えて理由も出ます。',
      '次にすることのバーには、行き先へ移るボタンもあります。',
      '3 章で問題を書き出した後は、バーのボタンを押していきます。',
      'バーのボタンを押していけば、結論の画面まで着きます。',
      '次にすることのバーは、ホームでは出ません。',
      '次にすることのバーは、問題の段階の画面を開くと出ます。',
    ),
  ]),
  // 推論して結論を決める
  readStep(4, [
    show(
      none,
      '5 章では、推論の結果から結論を決めます。',
      'あなたが決めるのは、課題をどう言い表すかです。',
      '出た結論を受け入れるかも、あなたが決めます。',
      'データの読み込みから学習と推論までは、アプリが引き受けます。',
      '時間をかけるのは、3 章の問いと 5 章の結論の読み方です。',
    ),
  ]),
  // 前提を変えて結論を見る
  readStep(
    5,
    [
      show(
        none,
        '6 章では、前提や条件を変えます。',
        '前提を変えて、結論がどれだけ動くかを見ます。',
        '0 章の案内はここまでです。',
      ),
      show(
        nextChapter,
        '欄の「次の章」で 1 章へ進んでください。',
        '1 章で「画面で案内する」を押してください。',
        '1 章の案内は、段に分けるかの要点を出します。',
      ),
    ],
    true,
  ),
]

/** 1 章 (課題を段に分けるか) の台本. 画面の外で考える章なので, 要点を順に出す */
export const CHAPTER1_GUIDE: readonly GuideStep[] = [
  // 欲しい答えと判断を書き出す
  readStep(0, [
    show(
      none,
      '1 章は、画面の外で考える章です。',
      '課題に 1 回の予測で答えるか、段に分けて答えるかを決めます。',
      'アプリは画面に何も入れず、要点を順に出します。',
      'まず、最後に欲しい答えを書き出してください。',
      '最後に欲しい答えまでに要る判断も、書き出してください。',
      '傘の課題の答えは、3 日後に折り畳み傘を持っていくかです。',
    ),
  ]),
  // 段に分けるかを決める
  readStep(1, [
    show(
      none,
      '判断が 2 つあり、別々に確認できるなら段に分けます。',
      '傘の課題は、3 日後の天気と傘が要るかの 2 段に分けます。',
      '1 段目は、前の日までの観測から 3 日後の天気を予測します。',
      '1 段目が予測するのは、3 日後の気温、湿度、気圧です。',
      '2 段目「傘」は、予測した天気から傘が要るかを決めます。',
      '段に分けると、段ごとに比べる相手を決められます。',
      '1 段目は、「前の日と同じ」と答えるやり方と比べます。',
      '2 段目は、「いつも持っていかない」やり方と比べます。',
      '段に分けると、外れたときに悪い段を見分けられます。',
    ),
  ]),
  // 境目で渡す値を決める
  readStep(
    2,
    [
      show(
        none,
        '段の境目では、前の段が当てやすい値を渡します。',
        '境目で渡す値は、次の段の判断に効く値にします。',
        '傘の課題では、気温、湿度、気圧の 3 つを渡します。',
        '傘の課題では、降水量は 2 段目に渡しません。',
        '傘が要るかの答えは、降水量から作ります。',
        '降水量を渡すと、2 段目は答えを見るだけになります。',
        '段をつなぐと、前の段の誤差が次の段に乗ります。',
        '湿度と気圧が当たらないなら、1 段の形が良いこともあります。',
        '1 段の形では、「3 日後に 1 mm 以上降るか」を当てます。',
        '1 章の案内はここまでです。',
      ),
      show(
        detailButton,
        '自分の課題での決め方は、「自分の課題なら」にあります。',
        '「自分の課題なら」は、欄の「この章の説明を読む」で開きます。',
      ),
      show(
        nextChapter,
        '欄の「次の章」で 2 章へ進んでください。',
        '2 章で「画面で案内する」を押してください。',
        '2 章の案内は、データの用意の仕方を出します。',
      ),
    ],
    true,
  ),
]

/**
 * 2 章 (データを用意する) の台本. 気象庁のページは別のサイトなので光らせず, どのページで, 何を選んで,
 * どう名前を付けて保存するかを, 吹き出しで手順ごとに出す
 */
export const CHAPTER2_GUIDE: readonly GuideStep[] = [
  // 気象庁のページを開く
  readStep(0, [
    show(
      none,
      '2 章では、気象庁の CSV を 2 つダウンロードします。',
      '学習用の CSV は、10 年分です。',
      '推論用の CSV は、直近の期間です。',
      '気象庁のページは別のサイトなので、アプリは光らせません。',
    ),
    show(
      jmaLink,
      '欄のリンクを押して、気象庁のページを開いてください。',
      '気象庁のページは、新しいタブに開きます。',
      '気象庁のページと吹き出しを、行き来しながら進めてください。',
    ),
  ]),
  // 地点に東京を選ぶ
  readStep(1, [
    show(
      none,
      '「地点を選ぶ」で、都府県の「東京」を押してください。',
      '都府県の「東京」を押すと、地図が出ます。',
      '地図でも、地点の「東京」を押してください。',
      '東京は、雲量と天気概況を観測しています。',
      '東京を選べば、3 章以降の答えがそのまま使えます。',
    ),
  ]),
  // 11 の項目を選ぶ
  readStep(2, [
    show(
      none,
      '「項目を選ぶ」で「日別値」を選んでください。',
      '項目は、分類ごとのタブに分かれています。',
      'チェックを入れる項目を、タブごとに出します。',
      '「気温」のタブで、日平均気温にチェックを入れてください。',
      '日最高気温と日最低気温にも、チェックを入れてください。',
      '「降水」のタブで、降水量の日合計にチェックを入れてください。',
      '「日照/日射」のタブで、日照時間にチェックを入れてください。',
      '「風」のタブで、日平均風速にチェックを入れてください。',
      '「湿度/気圧」のタブを開いてください。',
      '日平均相対湿度にチェックを入れてください。',
      '日平均海面気圧と日平均現地気圧にもチェックを入れてください。',
      '「雲量/天気」のタブを開いてください。',
      '日平均雲量にチェックを入れてください。',
      '天気概況 (昼: 06 時〜18 時) にチェックを入れてください。',
      '全部で 11 項目になります。',
    ),
  ]),
  // 期間を 10 年分にする
  readStep(3, [
    show(
      none,
      '「期間を選ぶ」で「連続した期間で表示する」を選んでください。',
      '学習用には、10 年分の期間を選んでください。',
      '10 年分の始めの例は、2016 年 1 月 1 日です。',
      '10 年分の終わりの例は、2025 年 12 月 31 日です。',
    ),
  ]),
  // データ量の上限を見る
  readStep(4, [
    show(
      none,
      '右上の「選択済みのデータ量」の棒を見てください。',
      'データ量の棒が、端まで届いていないかを見ます。',
      'データ量の棒が端まで届いていたら、期間を分けてください。',
      '分けた期間ごとに、ダウンロードしてください。',
    ),
  ]),
  // CSV をダウンロードする
  readStep(5, [
    show(
      none,
      '「CSV ファイルをダウンロード」を押してください。',
      'CSV は、data.csv という名前で保存されます。',
      'data.csv は、すぐに tokyo_10y.csv に変えてください。',
    ),
  ]),
  // 推論用の直近の CSV を取る
  readStep(6, [
    show(
      none,
      '次に、推論用の直近の期間をダウンロードしてください。',
      '推論用の CSV も同じ地点と項目でダウンロードしてください。',
      '推論用の期間の終わりは、今日にしてください。',
      '推論用の期間の始めは、1 か月前ほどにしてください。',
      '始めを早めるほど、5 章で答え合わせできる日が増えます。',
      '推論用の CSV も、data.csv という名前で保存されます。',
      'data.csv は、tokyo_recent.csv に変えてください。',
      '3 章で、学習用の tokyo_10y.csv を選んでください。',
      '5 章で、推論用の tokyo_recent.csv を選んでください。',
    ),
  ]),
  // 読み方を決める
  readStep(
    7,
    [
      show(
        none,
        'CSV は直さずに、そのまま使います。',
        '3 章で CSV を入れると、「読み方を決める」が開きます。',
        '画面の案内で進めれば、列の名前はアプリが入れます。',
        '案内で進めれば、作る列 umbrella もアプリが入れます。',
        '2 章の案内はここまでです。',
      ),
      show(
        nextChapter,
        '2 つの CSV ができたら、欄の「次の章」で進んでください。',
        '3 章で「画面で案内する」を押してください。',
        '3 章の案内は、新しい問題を作る所から始めます。',
      ),
    ],
    true,
  ),
]

/** 7 章 (出典と使うときの注意) の台本. 読む章なので, 要点を順に出す */
export const CHAPTER7_GUIDE: readonly GuideStep[] = [
  // 公共データ利用規約に従う
  readStep(0, [
    show(
      none,
      '7 章は、結果を人に見せるときの決まりを読む章です。',
      'アプリは画面に何も入れず、要点を順に出します。',
      '気象庁のサイトの情報は、公共データ利用規約に従って使えます。',
      '公共データ利用規約は、第 1.0 版です。',
    ),
  ]),
  // 出典を書く
  readStep(1, [
    show(
      none,
      '気象庁の情報を使うときは、出典を書きます。',
      '出典は、例えば「出典: 気象庁ホームページ」と書きます。',
      '気象庁の情報を加工したときは、加工したことも書きます。',
    ),
  ]),
  // 予報を出すには許可が要る
  readStep(
    2,
    [
      show(
        none,
        '予報を業務で他の人に出すには、気象庁長官の許可が要ります。',
        '許可の決まりは、気象業務法の第 17 条にあります。',
        'このチュートリアルの予測は、自分で学ぶためのものです。',
      ),
      show(aboutLink, '詳しくは、欄の「気象庁ホームページについて」から読めます。'),
      show(none, '7 章の案内はここまでです。'),
      show(
        nextChapter,
        '欄の「次の章」で付録へ進んでください。',
        '付録では、傘の課題の答えの一覧が読めます。',
      ),
    ],
    true,
  ),
]

/**
 * 付録 (傘の課題の答えの一覧) の台本. 一覧の読み方を出してから, 見出しごとに結論を左右する答えと, 答え方で
 * 迷いやすい所を出す. 答えは「この章の説明を読む」の中にあるので, 開いていれば見出しの答えを光らせる
 */
export const APPENDIX_GUIDE: readonly GuideStep[] = [
  // 1〜4 の節に答える. 一覧の読み方を頭に置く
  readStep(0, [
    show(
      none,
      '付録は、傘の課題の答えの一覧です。',
      '付録の答えは、問題の設定の段階で入れる答えです。',
      'アプリは画面に何も入れず、一覧の読み方を順に出します。',
    ),
    show(detailButton, '答えの一覧は、欄の「この章の説明を読む」で開きます。'),
    show(
      answerList,
      '3 章から 6 章の画面の案内は、一覧の答えを問題に入れます。',
      '案内で進めたなら、一覧の答えを書き写さなくてかまいません。',
      '一覧に無い任意の問いには、「答えない」を押してください。',
      '「調整する」の欄には、問いがたたんであります。',
      'たたんである問いは、一覧に無ければ開かなくてかまいません。',
      '列を選ぶ問いは、全て選んで「選び終えた」を押してください。',
    ),
    show(
      answersOf(0),
      '1 の節の「誰の課題ですか」は、自分です。',
      '2 の節の指標は、濡れた日と降らずに持ち歩いた日の数です。',
      '2 の節の単位の「日」は、「調整する」の欄で答えます。',
      '3 の節では、「機械学習で手伝う」にチェックを入れます。',
      '4 の節の「いつ決めますか」は、その日の朝です。',
    ),
  ]),
  // 5 の節の 1 段目に答える
  readStep(1, [
    show(
      answersOf(1),
      '5 の節の「機械学習を使いますか」は、「はい」です。',
      '1 段目の型は、「時系列予測」を押します。',
      '1 段目の目的変数は、temp_mean です。',
      '1 段目は、humidity と pressure もまとめて予測します。',
      '1 段目の何期前は 1、何期先は 3 です。',
      '1 段目の比べる相手に、「3 日後も前の日と同じ」と書きます。',
      '出力を誰が使うかの問いは、空のままでかまいません。',
    ),
  ]),
  // 2 段目を足して答える
  readStep(2, [
    show(
      answersOf(2),
      '2 段目は、「調整する」の欄の「段を足す」で足します。',
      '「足す段の名前」には、傘と書きます。',
      '2 段目の入力には、1 段目の出力を 3 つ使います。',
      '1 段目の 3 つの出力を、2 段目の同じ名前の列に入れます。',
      '2 段目の型は、「クラス分類」を押します。',
      '2 段目の目的変数は、umbrella です。',
      '2 段目の当たりのクラスは、1 です。',
      '2 段目の比べる相手に、「いつも持っていかない」と書きます。',
    ),
  ]),
  // 6〜9 の節に答える. 最後に自分の課題で答えるときの所を出す
  readStep(
    3,
    [
      show(
        answersOf(3),
        '6 の節の 1 段目で分かっている列は、date だけです。',
        '7 の節の損得は、見逃しの損が 5、空振りの損が 1 です。',
        '7 の節で最終の答えを決めるのは、2 段目の傘です。',
        '8 の節の 1 段目の指標は、MAE です。',
        '8 の節の 2 段目の指標は、cross-entropy loss です。',
        '9 の節の成功は、損が「いつも持っていく」を下回ることです。',
        '10 の節は、方策を学ぶ課題でだけ問いが出ます。',
        '傘の課題では、10 の節に答えません。',
      ),
      show(
        none,
        '自分の課題では、付録と同じ問いに自分の課題の言葉で答えます。',
        '結論を左右する 6 つの問いの決め方は、3 章にあります。',
        '付録の案内はここまでです。',
        'これで全ての章を読みました。',
        '自分の課題を持ち込むときは、新しい問題を作ります。',
        'ホームの「新しい問題を作る」から始めてください。',
      ),
    ],
    true,
  ),
]

/** 読むだけの章の台本 (欄の「画面で案内する」の横の文を, 値を入れる章と分けるため) */
const READING: ReadonlySet<readonly GuideStep[]> = new Set([
  CHAPTER0_GUIDE,
  CHAPTER1_GUIDE,
  CHAPTER2_GUIDE,
  CHAPTER7_GUIDE,
  APPENDIX_GUIDE,
])

/** 台本 steps が, 読むだけの章の台本か */
export function isReadingGuide(steps: readonly GuideStep[] | null): boolean {
  return steps !== null && READING.has(steps)
}

/**
 * 台本 steps が, 欄の見出しが後の章でする作業の紹介になっている章 (0 章) の台本か. 欄では, 読み終えた見出しに
 * 済みの印を付けない (まだしていない作業を済んだように見せないため)
 */
export function isOutlineGuide(steps: readonly GuideStep[] | null): boolean {
  return steps === CHAPTER0_GUIDE
}
