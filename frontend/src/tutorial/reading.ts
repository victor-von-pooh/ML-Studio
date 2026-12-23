import { findByRole } from './driver.ts'
import type { GuideStep } from './script.ts'

/**
 * 画面を操作しない章 (0 章, 1 章, 2 章, 7 章, 付録) の画面の案内の台本 (docs/DESIGN.md の 12 の節の
 * 「画面の案内」). アプリは画面に何も入れず, 押しもしない. 吹き出しで要点を 1 つずつ出し, 「次へ」で進む.
 * 光らせる所は ML-Studio が持つ部品 (上部のバー, 次にすることのバー, チュートリアルの欄) だけにし,
 * 役割と画面の名前で探す. 各アプリの中の作りには頼らない (2 の節). 光らせる所が無い手順は, 吹き出しを
 * 画面の中ほどに出す (centered)
 */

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
function detailButton(doc: Document): HTMLElement | null {
  return inPanel(doc, 'button', 'この章の説明を読む') ?? tutorialPanel(doc)
}

/** 読むだけの手順 (アプリは何もしない) */
function read(
  text: string,
  panelStep: number | null,
  target: (doc: Document) => Element | null = () => null,
): GuideStep {
  return { lines: [text], panelStep, target, run: async () => {}, centered: true }
}

/** 章の最後の手順 (光らせて止まり, 「次へ」を出さない) */
function last(
  text: string,
  panelStep: number | null,
  target: (doc: Document) => Element | null,
): GuideStep {
  return { ...read(text, panelStep, target), handOff: true }
}

/** 0 章 (はじめに) の台本. ML-Studio の画面の各所を順に光らせ, 何をする所かを出す */
export const CHAPTER0_GUIDE: readonly GuideStep[] = [
  read(
    '画面の一番上の、上部のバーです。どの画面にも出ます。左から、ホームへ戻るリンク、問題の欄、段階の並びがあり、右の端にチュートリアルのボタンがあります。',
    null,
    topBar,
  ),
  read(
    '家の絵とアプリの名前を押すと、ホームへ戻ります。ホームには問題の一覧と「新しい問題を作る」があります。',
    null,
    homeLink,
  ),
  read(
    '「問題」の欄で、開く問題を選びます。どの段階も、ここで選んだ 1 つの問題を扱います。段に分けた問題では、横に「段」の欄も出ます。',
    null,
    problemSelect,
  ),
  read(
    '段階の並びです。問題の設定、データの分析、モデルの作成・選定、学習・評価、推論の 5 つの段階を、左から順に進めます。済んだ段階には緑の点が付きます。ホームでは出ず、問題を開くと出ます。',
    null,
    stageList,
  ),
  read(
    '次にすることのバーです。次に何をするか、その理由、そこへ行くボタンを 1 つ出します。3 章で問題を書き出した後は、バーのボタンを押していけば結論の画面まで着きます。ホームでは出ず、問題の段階の画面を開くと出ます。',
    null,
    nextStepBar,
  ),
  read(
    'チュートリアルの欄です。章ごとに手順の見出しが並びます。段階を移っても開いたまま残ります。',
    null,
    tutorialPanel,
  ),
  read(
    '欄の「この章の説明を読む」を開くと、この章で決めること、手順の全文、自分の課題ならどう決めるか、傘の課題での答えが読めます。',
    null,
    detailButton,
  ),
  read(
    'あなたが決めるのは、課題をどう言い表すかと、出た結論を受け入れるかです。データの読み込みから学習と推論までの作業は、アプリが引き受けます。時間をかけるのは、3 章の問いと 5 章の結論の読み方です。',
    null,
  ),
  last(
    '0 章の案内はここまでです。欄の「次の章」で 1 章へ進み、「画面で案内する」を押すと、課題を段に分けるかの要点を順に出します。',
    0,
    nextChapter,
  ),
]

/** 1 章 (課題を段に分けるか) の台本. 画面の外で考える章なので, 要点を順に出す */
export const CHAPTER1_GUIDE: readonly GuideStep[] = [
  read(
    '1 章は画面の外で考える章です。課題に 1 回の予測で答えるか、段に分けて答えるかを決めます。アプリは画面に何も入れず、要点を順に出します。',
    null,
  ),
  read(
    'まず、最後に欲しい答えと、そこまでに要る判断を書き出してください。傘の課題で最後に欲しいのは、3 日後に折り畳み傘を持っていくかです。',
    0,
  ),
  read(
    '判断が 2 つあり、別々に確認できるなら段に分けます。傘の課題では、3 日後の天気と、その天気で傘が要るかの 2 つに分けます。',
    1,
  ),
  read(
    '1 段目は、前の日までの観測から 3 日後の気温、湿度、気圧を予測します。2 段目「傘」は、その天気から傘が要るかを決めます。',
    1,
  ),
  read(
    '分けると、段ごとに比べる相手と比べられます。1 段目は「前の日と同じ」と答えるやり方と比べ、2 段目は「いつも持っていかない」やり方と比べます。',
    1,
  ),
  read('分けると、外れたときに、どちらの段が悪いかも見分けられます。', 1),
  read(
    '境目では、前の段が当てやすく、次の段の判断に効く値を渡します。傘の課題では気温、湿度、気圧の 3 つを渡し、降水量は渡しません。傘が要るかは降水量から作るので、渡すと 2 段目は答えを見るだけになります。',
    2,
  ),
  read(
    '段をつなぐと、前の段の誤差が次の段に乗ります。湿度と気圧が当たらないなら、1 段で「3 日後に 1 mm 以上降るか」を当てる形のほうが良いこともあります。',
    2,
  ),
  last(
    '1 章の案内はここまでです。自分の課題での決め方は、欄の「この章の説明を読む」を開くと「自分の課題なら」に書いてあります。欄の「次の章」で 2 章へ進み、「画面で案内する」を押すと、データの用意の仕方を順に出します。',
    2,
    nextChapter,
  ),
]

/**
 * 2 章 (データを用意する) の台本. 気象庁のページは別のサイトなので光らせず, どのページで, 何を選んで,
 * どう名前を付けて保存するかを, 吹き出しで手順ごとに出す
 */
export const CHAPTER2_GUIDE: readonly GuideStep[] = [
  read(
    '2 章では、気象庁のページから CSV を 2 つダウンロードします。学習用の 10 年分と、推論用の直近の期間です。気象庁のページは別のサイトなので、アプリは光らせません。',
    null,
  ),
  read(
    '欄のリンクを押して、気象庁のページを新しいタブに開いてください。ページと吹き出しを行き来しながら進めてください。',
    0,
    (doc) => inPanel(doc, 'link', /^気象庁の過去の気象データ・ダウンロード/) ?? tutorialPanel(doc),
  ),
  read(
    '「地点を選ぶ」で、都府県の「東京」を押し、出た地図でも地点の「東京」を押してください。東京は雲量と天気概況を観測しているので、3 章以降の答えがそのまま使えます。',
    1,
  ),
  read(
    '「項目を選ぶ」で「日別値」を選んでください。項目は分類ごとのタブに分かれています。次の 2 つの吹き出しで、タブごとにチェックを入れる項目を出します。',
    2,
  ),
  read(
    '「気温」のタブで日平均気温、日最高気温、日最低気温にチェックを入れてください。「降水」のタブで降水量の日合計に、「日照/日射」のタブで日照時間に、「風」のタブで日平均風速にチェックを入れてください。',
    2,
  ),
  read(
    '「湿度/気圧」のタブで日平均相対湿度、日平均海面気圧、日平均現地気圧にチェックを入れてください。「雲量/天気」のタブで日平均雲量と天気概況 (昼: 06 時〜18 時) にチェックを入れてください。全部で 11 項目になります。',
    2,
  ),
  read(
    '「期間を選ぶ」で「連続した期間で表示する」を選び、学習用に 10 年分 (例: 2016 年 1 月 1 日から 2025 年 12 月 31 日) を選んでください。',
    3,
  ),
  read(
    '右上の「選択済みのデータ量」の棒が端まで届いていないかを見てください。届いているときは、期間を分けてダウンロードしてください。',
    4,
  ),
  read(
    '「CSV ファイルをダウンロード」を押してください。ファイルは data.csv という名前で保存されるので、すぐに tokyo_10y.csv という名前に変えてください。',
    5,
  ),
  read(
    '次に、推論用の直近の期間を、同じ地点と項目でダウンロードしてください。期間の終わりは今日にし、始めは 1 か月前ほどにしてください。始めを過去へ延ばすほど、5 章で答え合わせできる日が増えます。',
    6,
  ),
  read(
    'これも data.csv という名前で保存されるので、すぐに tokyo_recent.csv という名前に変えてください。3 章では tokyo_10y.csv を、5 章では tokyo_recent.csv を選びます。',
    6,
  ),
  read(
    'CSV は直さずにそのまま使います。3 章でこの CSV を入れると「読み方を決める」が開きます。画面の案内で進めれば、列の名前と作る列 umbrella はアプリが入れます。',
    7,
  ),
  last(
    '2 章の案内はここまでです。2 つの CSV ができたら、欄の「次の章」で 3 章へ進み、「画面で案内する」を押してください。3 章の案内は、新しい問題を作る所から始めます。',
    7,
    nextChapter,
  ),
]

/** 7 章 (出典と使うときの注意) の台本. 読む章なので, 要点を順に出す */
export const CHAPTER7_GUIDE: readonly GuideStep[] = [
  read(
    '7 章は、結果を人に見せるときの決まりを読む章です。アプリは画面に何も入れず、要点を順に出します。',
    null,
  ),
  read('気象庁のホームページの情報は、公共データ利用規約 (第 1.0 版) に従って使えます。', 0),
  read(
    '使うときは出典を書きます。例えば「出典: 気象庁ホームページ」と書きます。加工したときは、加工したことも書きます。',
    1,
  ),
  read(
    '予報を業務として他の人に出すには、気象庁長官の許可が要ります。決まりは気象業務法の第 17 条にあります。このチュートリアルの予測は、自分で学ぶためのものです。',
    2,
  ),
  read(
    '詳しくは、欄の「気象庁ホームページについて」のリンクから読めます。',
    null,
    (doc) => inPanel(doc, 'link', /^気象庁ホームページについて/) ?? tutorialPanel(doc),
  ),
  last(
    '7 章の案内はここまでです。欄の「次の章」で付録へ進むと、傘の課題の答えの一覧が読めます。',
    2,
    nextChapter,
  ),
]

/** 付録 (傘の課題の答えの一覧) の台本. 一覧の読み方と, 案内が答えを入れるときの元になることを出す */
export const APPENDIX_GUIDE: readonly GuideStep[] = [
  read(
    '付録は、問題の設定の段階での、傘の課題の答えの一覧です。アプリは画面に何も入れず、一覧の読み方を順に出します。',
    null,
  ),
  read(
    '答えの一覧は、欄の「この章の説明を読む」を開くと出ます。3 章から 6 章の画面の案内は、この一覧の答えを問題に入れます。案内で進めたなら、ここの答えを書き写さなくてかまいません。',
    null,
    detailButton,
  ),
  read(
    '流れで問われる任意の問いのうち、一覧に無いものは「答えない」を押してください。「調整する」の欄にたたんである問いのうち、一覧に無いものは開かずに進めてかまいません。',
    null,
  ),
  read('列を選ぶ問いは、全ての列を選んでから「選び終えた」を押してください。', null),
  read(
    '自分の課題で答えるときは、同じ問いに自分の課題の言葉で答えます。結論を左右する 6 つの問いの決め方は、3 章にあります。',
    null,
  ),
  last(
    '付録の案内はここまでです。これで全ての章を読みました。自分の課題を持ち込むときは、ホームの「新しい問題を作る」から始めてください。',
    null,
    () => null,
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
