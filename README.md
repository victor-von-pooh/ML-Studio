# ML-Studio

機械学習全般を GUI で完結させるための統合アプリ. 5 つの段階 (問題の設定, データの分析, モデルの作成・選定, 学習・評価, 推論) のアプリを, 1 つのコマンドで起動して 1 つのポートで開く. 段階の間は, 上部のバーにある段階の並びで行き来する. 問題の設定の段階は [ML-Pathfinder](https://github.com/victor-von-pooh/ML-Pathfinder), データの分析の段階は [ML-Fathom](https://github.com/victor-von-pooh/ML-Fathom), モデルの作成・選定の段階は [ML-CreateArchitecture](https://github.com/victor-von-pooh/ML-CreateArchitecture), 学習・評価の段階は [ML-Dashboard](https://github.com/victor-von-pooh/ML-Dashboard), 推論の段階は [ML-Provide](https://github.com/victor-von-pooh/ML-Provide) が担当する.

上部のバーで問題を 1 つ選ぶと, 全ての段階がその問題を開く (問題は問題の設定の段階で作る). そのため, 前の段階の結果を, 値やファイルを手でコピーせずに次の段階で使える. 前の段階の結果とは, 問題に記録した学習のプロジェクト, 書き出したデータセット, 保存したモデルの定義, 学習の実験のこと.

![問題の設定の段階: 上部のバーに問題の欄と段階の並び. 学習のプロジェクトを書き出すと, 書き出した場所が問題に記録され, 後続の段階で次にすることが出る](docs/images/export.png)

<table>
  <tr>
    <td width="50%"><img src="docs/images/problem.png" alt="問題の設定: 見本の「解約の引き止め」を開くと見本の表が入り, 行と列の数とデータの確認が出る"></td>
    <td width="50%"><img src="docs/images/data.png" alt="データの分析: ML-Studio で選んだ問題から始め, 表の概要と気付き (ID らしい列) が出る"></td>
  </tr>
  <tr>
    <td><b>問題の設定</b>. 見本か新しく作った問題の問いに答え, 手元のデータを入れる. 「書き出して次の段階へ」の 1 回で学習のプロジェクトを既定の場所に書き出し, 次の段階へ移る</td>
    <td><b>データの分析</b>. 選んだ問題から始めて表を分析し, 前処理をかけたデータセットを学習のプロジェクトへ書き出す</td>
  </tr>
  <tr>
    <td><img src="docs/images/model.png" alt="モデルの作成・選定: データセットから入力 x と出力 logits を作り, 全結合の層 (fc1, ReLU, Dropout, head) でつないだモデルの定義. エラー 0 件"></td>
    <td><img src="docs/images/train.png" alt="学習・評価: 登録した学習のプロジェクトを学習したジョブ (エポック数を増やした). 完了と終了コード 0, 標準出力の末尾"></td>
  </tr>
  <tr>
    <td><b>モデルの作成・選定</b>. データセットに合う入力と出力を作ってモデルを組み, 学習のプロジェクトに保存する</td>
    <td><b>学習・評価</b>. 記録した学習のプロジェクトを登録し, 画面から学習を起動して進捗を見る. 終えた実験には, 結果の良し悪しの判定 (赤・黄・緑・灰) が出る. 判定は単純な答えとの比較で決まる</td>
  </tr>
  <tr>
    <td><img src="docs/images/infer.png" alt="推論: 実験から登録した推論パッケージ (エポック数を増やして学習した実験) で, 元のデータセットのテスト用の分割を推論した結果. 要約の「当てになります」と, 結論の件数と, 意思決定 (だから何をするか)"></td>
    <td><img src="docs/images/dark.png" alt="ダークモード: 上部のバーの切り替えで, 推論の結果の画面もダークモードになる"></td>
  </tr>
  <tr>
    <td><b>推論</b>. 学習した実験から推論パッケージを登録し (ML-Studio で選んだ問題では, 段階を開くと最も新しい実験を自動で登録する), データを推論して結論と意思決定を見る. 判定が赤の実験は「承知の上で登録する」で登録する (学習の結果から作るときは「承知の上で作る」). そのパッケージで推論した結果は, 「承知の上で結論を見る」を押すまで結論を出さない</td>
    <td><b>ダークモード</b>. 上部のバーの切り替えが全ての段階の画面に効く</td>
  </tr>
</table>

画面の例は, ML-Pathfinder の見本「解約の引き止め」に架空の会員の表 (80 行) を入れ, [操作ガイド](docs/GUIDE.md)の順に 5 つの段階を通したもの. 保存場所は既定の場所を使い, 書き出し先はホームの下 (`~`) として示している.

## できること

- **1 つのコマンドと 1 つのポート**: 5 つの段階の画面と API を 1 つのアプリに載せ, `make serve` で起動して 1 つの URL で開く. 段階の画面はその段階を初めて開くときに読む
- **段階の並び**: 上部のバーの「問題の設定 → データの分析 → モデルの作成・選定 → 学習・評価 → 推論」をいつでも押して段階を移る. 前の段階に戻って直せる. 今の段階を押し直すと, その段階の最初の画面に戻る. ブラウザの「戻る」と「進む」も使える
- **問題の欄**: 問題を 1 つ選ぶと, 全ての段階がその問題を開く. データの分析はその問題から始める. モデルの作成・選定は, 記録したデータセットと保存先を入れる. 学習・評価は記録した学習のプロジェクトを出す. 推論はその問題の実験だけを並べ, その問題の推論パッケージがまだ無ければ, 学習した最も新しい実験 (判定が赤の実験を除く) の推論パッケージを自動で登録して開く. 問題の設定の段階で問題を作るか開くと, 欄もその問題に替わる. 再読み込みしても選んだ問題は残る
- **段階の受け渡し**: 問題に記録した場所から, データセット, モデルの定義, 学習の実験, 推論パッケージを次の段階が読む. 値やファイルを段階の間で手でコピーする必要はない
- **作成途中の下書き**: 保存していない途中の変更 (モデルの定義, 学習の起動の書き換えなど) は, 段階を移るときや欄の問題を替えるときに下書きとして残る. 戻ると下書きから復元できる
- **単独と同じ保存場所**: 各段階は各アプリを単独で起動したときと同じ保存場所を開くので, 単独で作ったものを ML-Studio で, ML-Studio で作ったものを単独で開ける
- ライトとダークの表示 (上部のバーで切り替え, 全ての段階に効く)

## 使い方

### 必要なもの

- [uv](https://docs.astral.sh/uv/) 0.13.10 以上 (Python 3.11 以上が必要. uv が用意する)
- Node.js 24 以上と [pnpm](https://pnpm.io/) 11 系 (バージョンは `frontend/package.json` の `packageManager` にある). pnpm は `corepack enable` で入る. corepack が使えない環境 (corepack が付かないバージョンの Node.js や, 別の方法で入れた Node.js) では, `npm install -g pnpm@11` などで入れる
- git (submodule の取得に使う)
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

起動すると, 端末にトークン付きの URL (`ML-Studio を開く: http://127.0.0.1:8760/api/auth?token=...`) が出て, 既定のブラウザで画面が開く. ブラウザを開くには, macOS では `open`, Linux では `xdg-open` を使う. どちらも使えない環境では URL が出るだけなので, その URL をブラウザで開く. ブラウザを開きたくないときは `make serve OPEN=0` で起動する. トークンは起動ごとに変わる (環境変数 `ML_STUDIO_TOKEN` で決められる). ポートは `make serve PORT=8800` のように変えられる. 他のホストで待ち受ける場合は `ml-studio --host <ホスト> --allowed-host <接続に使う名前>` で起動する.

上部のバーの問題の欄で問題を選ぶと, 全ての段階がその問題を開く.

#### チュートリアル

初めて使うときは [チュートリアル](docs/TUTORIAL.md) から始める. 気象庁の過去の気象データを自分で落とし, 「3 日後に折り畳み傘を持っていくべきか」を 5 つの段階で解く. 画面の操作だけでなく, データの分析の結果の読み方, 学習の結果の判断, 段に分けた課題のつなぎ方を学べる. 決まった正解は無く, 落とすデータの地点や年数を変えると結果が変わる.

#### 初めて試す

問題の設定の段階の一覧の「見本を開く」から, 試したい見本を押す. ML-Studio が見本用のデータを手元に作り, データが入った状態で見本が開く. 次にすることは, 上部のバーの下の「次にすること」に出る.

| 見本 | 型 | 入るデータ |
| --- | --- | --- |
| 解約の引き止め | 表の予測 | `churn.csv` (80 行の会員の表) |
| 図形の写真の仕分け (自前の学習) | 画像の分類 | `shapes/` (`circle/` と `square/` に 20 枚ずつ) |
| クーポンを配る相手 (効果の見積もり) | 効果の見積もり | `coupons/coupons.csv` (無作為にクーポンを配った記録 600 行). 推論には同じフォルダの `coupons/coupons_trial.csv` (400 行) を使う |

- 解約の引き止め: 続きは[操作ガイド](docs/GUIDE.md)の 5 章から
- 図形の写真の仕分け: データの分析で 1 件ごとの前処理を作ってから書き出し, モデルの作成・選定では役割に合う雛形として例 `cnn_classifier` が開く. 5 つの段階の操作は[操作ガイド](docs/GUIDE.md#10-別の見本を通す-図形の写真の仕分けとクーポンを配る相手)の 10 章. 推論では `shapes` をもう一度選べる
- クーポンを配る相手: モデルの作成・選定では例 `tabular_uplift` を開く. 5 つの段階の操作は[操作ガイド](docs/GUIDE.md#10-別の見本を通す-図形の写真の仕分けとクーポンを配る相手)の 10 章. 推論では `coupons/coupons_trial.csv` を選ぶ

見本のデータの保存場所は `~/.ml-studio/samples/` (環境変数 `ML_STUDIO_HOME` を決めればその下の `samples/`). 保存場所には目印のファイル `.ml-studio-samples` を置く. 目印の無い場所に `churn.csv`, `shapes`, `coupons` があれば, 利用者のデータを上書きしないように作らず, 見本を開いた画面に理由を出す. 目印のある場所では作り直す (`shapes/` の中は, 見本の画像 `00.png` から `19.png` だけを作り直す). 見本のデータを端末で先に作るときは `make samples` を実行する. `make samples DIR=~/data/samples` のように場所を指定でき, 作った場所は端末に出る.

#### 保存場所

各段階は各アプリを単独で起動したときと同じ保存場所を開く. 環境変数を設定すればその場所を, 設定しなければホームの下の既定の場所を開く. 問題は問題の設定の段階の保存場所に置き, 他の 4 つの段階もそこにある問題を読む.

| 段階 | アプリ | 既定の場所 | 環境変数 | 置くもの |
| --- | --- | --- | --- | --- |
| 問題の設定 | ML-Pathfinder | `~/.ml-pathfinder/` | `ML_PATHFINDER_HOME` | 問題 |
| データの分析 | ML-Fathom | `~/.ml-fathom/` | `ML_FATHOM_HOME` | 登録したデータ, 前処理の手順, 書き出したデータセット |
| モデルの作成・選定 | ML-CreateArchitecture | `~/.ml-createarchitecture/` | `ML_CREATEARCHITECTURE_HOME` | 保存したモデルの定義 |
| 学習・評価 | ML-Dashboard | `~/.ml-dashboard/` | `ML_DASHBOARD_HOME` | 登録した学習のプロジェクト, 学習のジョブの記録 |
| 推論 | ML-Provide | `~/.ml-provide/` | `ML_PROVIDE_HOME` | 登録した推論パッケージ, 推論の結果 |

普段の保存場所を使わずに試す場合は, 5 つの環境変数を別の場所にして起動する (例は[操作ガイド](docs/GUIDE.md#1-起動する)の「保存場所」).

#### 外部のライブラリの部品

ML-Studio の環境に既定で入っている外部のライブラリは torchvision だけなので, モデルの作成・選定の段階で使える外部のライブラリの部品は, おおむね torchvision のものに限る. 入っていないライブラリ (huggingface, timm など) は, よく使う部品だけが部品の一覧に薄く載る. その部品は置けず, 理由として, そのライブラリが入っていないことと入れ方が出る. ライブラリを入れると, そのライブラリの部品が全て一覧に載る. 他のライブラリの部品を使う場合は, `make setup EXTRAS="timm einops"` のように ML-CreateArchitecture の extra を空白で区切って選ぶ.

- 選べる名前は `make extras-list` で出る. `project` は ML-Studio に既に入っているので, 書いても書かなくてもよい. そのため, 一覧の理由に出る入れ方 (ML-CreateArchitecture を単独で起動したときの `make setup EXTRAS="project …"`) をそのまま使える
- `make setup` は選んだ extra だけにし直し, `make extras EXTRAS="timm"` は前に足した extra を残して足す. どちらも入っている依存のバージョンは変えない
- `make setup` を `EXTRAS` 無しで実行すると既定に戻る
- Linux では torchaudio の部品は足しても使えない

#### 学習の環境

学習・評価の段階の学習は, 登録した学習のプロジェクトの仮想環境で, 別のプロセスとして動く. 仮想環境は, プロジェクトか, それを含むリポジトリの `.venv` か `venv` を使う. 登録するときに Python を選べ, 見つからなければ ML-Studio の Python を使う.

#### 自作の部品と手順

自作の部品と手順は, 環境変数で指定したモジュールから読み込む. モデルの作成・選定の段階は `ML_CREATEARCHITECTURE_MODULES` で指定する. 推論の段階は, 部品を `ML_PROVIDE_UNITS` で, 繰り返しの手順を `ML_PROVIDE_PROCEDURES` で指定する. どれもモジュールの名前を `,` で区切る. 自作の部品の登録簿は 2 つの段階で共有するので, 同じモジュールを両方に書いてよい. 読めないモジュールがあると, ML-Studio は `起動できません: ...` の理由を出して終わる.

#### スマホとつなぐ

Android のアプリ ML-Mobile では, Mac で動く ML-Studio について, 問題の進捗と学習の様子を見られる. 学習が終わると通知を受け取れ, 写真で推論もできる. 終わった学習を同じ設定でやり直すこともできる. 接続には Tailscale を使い, ML-Studio をインターネットに公開しない.

1. Mac と Pixel の両方に Tailscale を入れ, 同じアカウントでログインする. Tailscale の管理画面で MagicDNS を有効にする
2. メニューバーの Tailscale のアイコンのこの Mac の欄で, Tailscale の IP と MagicDNS の名前 (`<Mac の名前>.<tailnet の名前>.ts.net`) を見る (`tailscale` の命令が使える Mac では `tailscale ip -4` と `tailscale status` でも見られる)
3. Pixel に ML-Mobile を入れる. [ML-Mobile の README](https://github.com/victor-von-pooh/ML-Mobile#入れ方) の「入れ方」に従う (署名した APK を Release から入れる方法が手軽. 手元で組み立てて入れる方法もある)
4. Mac で ML-Studio を `--mobile`, `--host` (Tailscale の IP), `--mobile-host` (MagicDNS の名前) で起動する

```bash
make serve ARGS="--mobile --host 100.101.102.103 --mobile-host my-mac.tail1234.ts.net"
```

5. 端末に出た QR コード (同じ中身の `ML-Mobile とつなぐ: mlstudio://connect?...` の行も出る) を ML-Mobile の「QR コードを読む」で読み, 「問題を見る」を押す

QR コードの接続コードは 5 分で期限が切れ, 1 回しか使えない. 期限が切れたら, Mac の端末で Enter を押して出し直す.

つないだ後は, ML-Mobile の下の 4 つのタブで次のことができる.

- 「問題」: 問題の一覧と, 5 つの段階の進捗を見る. 問題を押すと選べる
- 「学習」: 学習のジョブの一覧と損失の曲線を見て, 動いている学習を止め, 終わった学習は「同じ設定でやり直す」で新しく始める. 学習が終わると端末の通知で知らせる (通知の許可が必要)
- 「結果」: 推論の結果の要約を見る. 元の実験の判定が赤の結果は結論を隠し, 「承知の上で結論を見る」を押すと出る. 結果の詳細の「損失の曲線を開く」で, 元になった学習の損失の曲線を見られる
- 「写真」: カメラで撮るかギャラリーで選んだ写真で推論する. 学習の評価が赤の実験から作った推論パッケージでは, 結論の代わりに判定が出る

タブの他に, 結果の詳細と共有, 写真の履歴, 設定, ホーム画面のウィジェット, アイコンの長押しのショートカットがある. 設定, ウィジェット, ショートカット, 通知の待ち時間などの使い方は [ML-Mobile の操作ガイド](https://github.com/victor-von-pooh/ML-Mobile/blob/main/docs/GUIDE.md) にある.

待ち受けは Tailscale の IP だけになり, 家の Wi-Fi の他の端末からは届かない. QR コードを読んだスマホごとに別のトークンを作り, ML-Mobile はそれを暗号化して保存する. 起動し直すと全てのスマホのトークンが効かなくなるので, QR コードを読み直す.

スマホを無くしたときは, ML-Studio を起動し直さなくても, 画面の上部のバーの「スマホ」のボタンを押すと, つないでいるスマホの一覧が開く. そこから, そのスマホだけを切り離せる (「切り離す」). 手順は操作ガイドの 11 章を見る. 端末に出た文には接続コードが入るので, 人に見せない.

詳しい手順と困ったときは[操作ガイド](docs/GUIDE.md#11-スマホとつなぐ)の 11 章.

## 文書

- [チュートリアル](docs/TUTORIAL.md): 気象庁のデータで「3 日後に折り畳み傘を持っていくべきか」を解きながら, 各段階で何を見て何を決めるかを学ぶ
- [操作ガイド](docs/GUIDE.md): 画面の順に, ML-Studio の使い方と, 見本で 5 つの段階を通す流れを説明する. 各段階の細かい操作は, 各アプリの操作ガイドを案内する. 最後の章が「困ったとき」
- [設計](docs/DESIGN.md): 今の設計と決まり (各アプリとの約束, 画面, API, 保存場所, 安全)
- [TODO](TODO.md): まだやっていないこと (優先度の順)

## 開発

```bash
make dev     # API と画面の開発用のサーバー (開く URL を出す)
make check   # lint, 型検査, テスト
cd frontend && pnpm e2e   # ML-Studio の E2E テスト
```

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
| `docs/` | 操作ガイド, 設計, README と操作ガイドの画面の例 (`images/`) |

## ライセンス

MIT
