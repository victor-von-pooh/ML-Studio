<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/logo-studio-dark.svg">
    <img src="docs/brand/logo-studio.svg" alt="ML-Studio" width="360">
  </picture>
</h1>

機械学習全般を GUI で完結させるための統合アプリ. 5 つの段階 (問題の設定, データの分析, モデルの作成・選定, 学習・評価, 推論) のアプリを, 1 つのコマンドで起動して 1 つのポートで開く. 段階の間は, 上部のバーにある段階の並びで行き来する. 問題の設定の段階は [ML-Pathfinder](https://github.com/victor-von-pooh/ML-Pathfinder), データの分析の段階は [ML-Fathom](https://github.com/victor-von-pooh/ML-Fathom), モデルの作成・選定の段階は [ML-CreateArchitecture](https://github.com/victor-von-pooh/ML-CreateArchitecture), 学習・評価の段階は [ML-Dashboard](https://github.com/victor-von-pooh/ML-Dashboard), 推論の段階は [ML-Provide](https://github.com/victor-von-pooh/ML-Provide) が担当する.

開くと, ホームに問題の一覧が出る. 問題を押すと問題のページが開き, その問題がどこまで進んだかを 1 か所で見られる. 上部のバーで問題を 1 つ選ぶと, 全ての段階がその問題を開く (問題は問題の設定の段階で作る). そのため, 前の段階の結果を, 値やファイルを手でコピーせずに次の段階で使える. 前の段階の結果とは, 問題に記録した学習のプロジェクト, 書き出したデータセット, 保存したモデルの定義, 学習の実験のこと.

![問題の設定の段階: 傘の課題の 1 段目の学習のプロジェクトを書き出したダイアログ. 上部のバーに問題の欄, 段の欄, 段階の並びがあり, ダイアログに「データの分析の段階へ」が出る](docs/images/export.png)

<table>
  <tr>
    <td width="50%"><img src="docs/images/problem.png" alt="問題の設定: 段に分けた問題「3 日後に折り畳み傘を持っていくか」. 左に 10 の節, 中央に問い, 右に要点と確認が並ぶ. 最初の問いで課題の種類を選ぶ"></td>
    <td width="50%"><img src="docs/images/data.png" alt="データの分析: 問題から始めた 1 段目の日ごとの観測の表 (200 行, 6 列). 目的変数 temp_mean, 時系列の読み方, 気付きが出る"></td>
  </tr>
  <tr>
    <td><b>問題の設定</b>. 新しく作った問題の問いに答え, 手元のデータを入れる. 「書き出して次の段階へ」の 1 回で学習のプロジェクトを既定の場所に書き出し, 次の段階へ移る</td>
    <td><b>データの分析</b>. 選んだ問題から始めて表を分析し, 前処理をかけたデータセットを学習のプロジェクトへ書き出す</td>
  </tr>
  <tr>
    <td><img src="docs/images/model.png" alt="モデルの作成・選定: 1 段目のデータセットから入力 x を作り, 全結合の層 (fc1, ReLU, Dropout, head) でつないだモデルの定義. エラー 0 件"></td>
    <td><img src="docs/images/train.png" alt="学習・評価: 1 段目の学習を終えたジョブ. 完了と, 比べる相手を上回ったという判定が出る"></td>
  </tr>
  <tr>
    <td><b>モデルの作成・選定</b>. データセットに合う入力と出力を作ってモデルを組み, 学習のプロジェクトに保存する</td>
    <td><b>学習・評価</b>. 記録した学習のプロジェクトを登録し, 画面から学習を起動して進捗を見る. 学習する場所は, この PC と Google Colab の GPU から選べる. 終えた実験には, 結果の良し悪しの判定 (赤・黄・緑・灰) が出る. 判定は単純な答えとの比較で決まる</td>
  </tr>
  <tr>
    <td><img src="docs/images/infer.png" alt="推論: 2 つの段をつないで推論した結果. 最終の答え (2016-07-22 は傘を持っていく) と決め方, 答え合わせの日数が出る"></td>
    <td><img src="docs/images/dark.png" alt="ダークモード: 上部のバーの切り替えで, 段をつないだ推論の結果の画面もダークモードになる"></td>
  </tr>
  <tr>
    <td><b>推論</b>. 学習した実験から推論パッケージを登録し (ML-Studio で選んだ問題では, 段階を開くと最も新しい実験を自動で登録する), データを推論して結論と意思決定を見る. 判定が赤の実験は「承知の上で登録する」で登録する (学習の結果から作るときは「承知の上で作る」). そのパッケージで推論した結果は, 「承知の上で結論を見る」を押すまで結論を出さない. 段に分けた問題では, 段をつないで推論し, 最後の段の出力から最終の答えを出す</td>
    <td><b>ダークモード</b>. 上部のバーの切り替えが全ての段階の画面に効く</td>
  </tr>
</table>

画面の例は, チュートリアルの傘の課題「3 日後に折り畳み傘を持っていくべきか」を, 架空の日ごとの観測の表 (200 行) で 5 つの段階に通したもの. 1 段目で 3 日後の気温, 湿度, 気圧を予測し, 2 段目「傘」でその日に傘が要るかを決める. 保存場所は既定の場所を使い, 書き出し先はホームの下 (`~`) として示している.

## できること

- **5 つの段階を 1 つのアプリで**: 問題の設定, データの分析, モデルの作成・選定, 学習・評価, 推論の画面と API を 1 つのアプリに載せ, `make serve` で起動して 1 つの URL で開く. 段階の並びを押して, いつでも段階を移り, 前の段階に戻って直せる
- **問題を 1 つ選ぶ**: 問題を 1 つ選ぶと, 全ての段階がその問題を開く. 問題に記録した場所から, データセット, モデルの定義, 学習の実験, 推論パッケージを次の段階が読むので, 段階の間で値やファイルを手でコピーしなくてよい
- **次にすること**: 段階の並びに各段階の状態を出し, 次にすること (何をするか, 理由, そこへ行くボタン) を 1 つだけ出す. 前の段階を直したために, その後の段階が古くなったときも, ここで分かる
- **ホームと問題のページ**: ホームに問題の一覧を並べ, 問題ごとに次にすることを出す. 問題のページには, 段ごとの進み具合, 実験, 推論の結果を並べる
- **答えから次の問いへ**: 出た結論を自分の言葉の答えとして確定し, 次に確かめたいことを書くと, データと設定を引き継いだ次の問題ができる. 表のデータでは (時間の順に分けて学習する問題を除く), 前のモデルが学習に使っていない行を評価に取り分け, 次の問題には残りの行だけを渡す. 次のモデルができると, 前のモデル, 今のやり方, 簡単なやり方と同じ行で測り, 前より良くなったかを差と幅で示して, 答えの下書きにも入れる. 次の問題で列を足しても, 評価の行に足した列の値を入れて, 同じ行で比べる. 列を足した表に評価の行が入っていれば学習の前に知らせ, 除いたデータに替えられる. 答えを確定するときは, 新しいモデルと前のモデルのどちらを次の問いに引き継ぐかも決める. 測った結果に合うほうを先に選んでおくので, 違うと思うときだけ替えればよい. 次の問題は, 選んだモデルを作った問題のデータと設定から始まり, 選んだモデルと比べる. 続けて答えた問いは, 目指すことごとに 1 つのテーマにまとまり, 前の答えと根拠を後から読み返せる
- **リポジトリから作る**: 自分のリポジトリの直下の `ml-studio/` に問題のファイル (YAML) を置き, そこから問題を作れる. 書いた問いは答えた状態で開き, 残りの問いだけを画面で答える. 書き方は[手引き](docs/REPOSITORY.md)にある
- **段に分けた問題**: 1 回の予測では答えが出ない課題は, 1 つの問題の中で段に分けて解く (例: 1 段目で 3 日後の天気を予測し, 2 段目で傘が要るかを決める). データの分析から学習・評価までは選んだ段で進め, 推論の段階が段をつないで最終の答えを出す
- **作成途中の下書き**: 保存していない途中の変更は, 段階を移るときに下書きとして残り, 戻ると復元できる
- **単独と同じ保存場所**: 各段階は各アプリを単独で起動したときと同じ保存場所を開く. 単独で作ったものを ML-Studio で開け, ML-Studio で作ったものを単独で開ける
- ライトとダークの表示

## 使い方

### 必要なもの

- [uv](https://docs.astral.sh/uv/) 0.13.10 以上 (Python 3.11 以上が必要. uv が用意する)
- Node.js 24 以上と [pnpm](https://pnpm.io/) 11 系 (バージョンは `frontend/package.json` の `packageManager` にある). pnpm は `corepack enable` で入る. corepack が使えない環境 (corepack が付かないバージョンの Node.js や, 別の方法で入れた Node.js) では, `npm install -g pnpm@11` などで入れる
- git (submodule の取得に使う)
- Google アカウント (Google Colab の GPU で学習するときだけ使う)
- python3 (`make doctor` と, `make serve` の前の確認に使う. macOS と多くの Linux には最初から入っている)

macOS では [Homebrew](https://brew.sh/) で入れる.

```bash
brew install uv
brew install node@24
echo 'export PATH="$(brew --prefix node@24)/bin:$PATH"' >> ~/.zshrc   # 次の端末から有効にする
export PATH="$(brew --prefix node@24)/bin:$PATH"                    # 今の端末にも通す
corepack enable   # pnpm. 使えなければ npm install -g pnpm@11
```

入っているかは `make doctor` で確認できる. uv, Node.js, pnpm, git のバージョンと, ポート (既定 8760) が空いているかを調べる. 足りないものがあれば, 入れ方を 1 行で出して止まる. `make setup` は最初にツールの確認を, `make serve` は最初にポートの確認を行う.

### 導入と起動

```bash
git clone --recursive https://github.com/victor-von-pooh/ML-Studio.git
cd ML-Studio
make doctor  # ツールとポートの確認 (省いてもよい. make setup はツールを, make serve はポートを確認する)
make setup   # submodule, Python と Node.js の依存 (外部のライブラリの部品も使うなら make setup EXTRAS="timm")
make serve   # 画面をビルドして http://127.0.0.1:8760 で起動し, ブラウザで画面を開く (Ctrl+C で止める)
```

初めての `make setup` は Python の依存 (PyTorch など) をダウンロードするので, 時間がかかる. 容量も, バックエンドの環境 `backend/.venv` で約 1 GB を使う.

起動すると, 端末にトークン付きの URL (`ML-Studio を開く: http://127.0.0.1:8760/api/auth?token=...`) が出て, 既定のブラウザで画面が開く. ブラウザを開くには, macOS では `open`, Linux では `xdg-open` を使う. どちらも使えない環境では URL が出るだけなので, その URL をブラウザで開く. ブラウザを開きたくないときは `make serve OPEN=0` で起動する. トークンは起動ごとに変わる (環境変数 `ML_STUDIO_TOKEN` で決められる). ポートは `make serve PORT=8800` のように変えられる. 他のホストで待ち受ける場合は `make serve ARGS="--host <ホスト> --allowed-host <接続に使う名前>"` で起動する.

初めてなら, ホームの「チュートリアルで始める」を押す. 3 日後に傘を持っていくかを決める課題で, 5 つの段階を結論まで通せる. 更新, 保存場所, 外部のライブラリの部品, スマホとのつなぎ方など, 起動した後に画面の外でやることは [ガイド](docs/GUIDE.md) にある.

## 文書

- [リポジトリから問題を作る手引き](docs/REPOSITORY.md): リポジトリの `ml-studio/` に置く問題のファイルの書き方. 置き場所, 形, 見本, 書けるキーと問いと選べる値の一覧
- [ガイド](docs/GUIDE.md): 起動した後に画面の外でやること. 更新, 保存場所, 外部のライブラリの部品, 学習に使う Python, 自作の部品と手順, スマホとつなぐ, 困ったとき

## 開発

```bash
make dev     # API と画面の開発用のサーバー (開く URL を出す)
make check   # lint, 型検査, テスト
cd frontend && pnpm e2e   # ML-Studio の E2E テスト
```

`make check` は, [リポジトリから問題を作る手引き](docs/REPOSITORY.md)の「キー, 問い, 選べる値」の表が ML-Quest の問いと合っているかも確かめる. 表は手で直さず, ML-Quest の問いが変わったら `cd backend && uv run python ../scripts/check_repository_table.py --write` で作り直す.

`make dev` の画面のサーバーは `/api` を Host を変えずに転送する (`frontend/vite.config.ts` の `changeOrigin: false`). バックエンドは Origin と Host が違う書き込みを断るので, Host を転送先に変えると画面からの書き込みが全て 403 になる.

| ディレクトリ | 内容 |
| --- | --- |
| `backend/` | ML-Studio の API (Python, FastAPI). トークンの確認と画面の配信を担い, 各段階の API を載せる |
| `frontend/` | ML-Studio の画面 (TypeScript, React, Vite). 上部のバーと, 各段階の画面のルートの部品を載せる |
| `ML-Pathfinder/` | 問題の設定の段階のアプリ (submodule) |
| `ML-Fathom/` | データの分析の段階のアプリ (submodule) |
| `ML-CreateArchitecture/` | モデルの作成・選定の段階のアプリ (submodule) |
| `ML-Dashboard/` | 学習・評価の段階のアプリ (submodule) |
| `ML-Provide/` | 推論の段階のアプリ (submodule) |
| `docs/` | ガイド, リポジトリから問題を作る手引き, README の画面の例 (`images/`), ロゴとエミルの絵 (`brand/`) |

## ライセンス

MIT
