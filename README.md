# ML-Studio

機械学習全般を GUI で完結させるための統合アプリ. 5 つの段階のアプリ (問題の設定, データの分析, モデルの作成・選定, 学習・評価, 推論) を 1 つのコマンドと 1 つのポートで開き, 上の帯の段階の並びで行き来する. 問題の設定の段階は [ML-Pathfinder](https://github.com/victor-von-pooh/ML-Pathfinder), データの分析の段階は [ML-Fathom](https://github.com/victor-von-pooh/ML-Fathom), モデルの作成・選定の段階は [ML-CreateArchitecture](https://github.com/victor-von-pooh/ML-CreateArchitecture), 学習・評価の段階は [ML-Dashboard](https://github.com/victor-von-pooh/ML-Dashboard), 推論の段階は [ML-Provide](https://github.com/victor-von-pooh/ML-Provide) が受け持つ.

上の帯で選んだ 1 つの問題 (問題の設定の段階で作る 1 つ) を全ての段階が開くので, 前の段階の結果 (問題に記録した学習のプロジェクト, 書き出したデータセット, 保存したモデルの定義, 学習の実験) を, 値やファイルを手で写さずに次の段階で使える.

![問題の設定の段階: 上の帯に問題の欄と段階の並び. 学習のプロジェクトを書き出すと, 書き出した場所が問題に記録され, 後ろの段階でする次のことが出る](docs/images/export.png)

<table>
  <tr>
    <td width="50%"><img src="docs/images/problem.png" alt="問題の設定: 見本の「解約の引き止め」に手元の表を入れ, 行と列の数とデータの確認が出る"></td>
    <td width="50%"><img src="docs/images/data.png" alt="データの分析: ML-Studio で選んだ問題から始め, 表の概要と気付き (ID らしい列) が出る"></td>
  </tr>
  <tr>
    <td><b>問題の設定</b>. 見本か新しく作った問題の問いに答え, 手元のデータを入れて学習のプロジェクトを書き出す</td>
    <td><b>データの分析</b>. 選んだ問題から始めて表を分析し, 前処理をかけたデータセットを学習のプロジェクトへ書き出す</td>
  </tr>
  <tr>
    <td><img src="docs/images/model.png" alt="モデルの作成・選定: データセットから入力 x と出力 out を作り, 全結合の head でつないだモデルの定義. 誤り 0 件"></td>
    <td><img src="docs/images/train.png" alt="学習・評価: 登録した学習のプロジェクトを 1 エポックだけ学習したジョブ. 完了と終了コード 0, 標準出力の末尾"></td>
  </tr>
  <tr>
    <td><b>モデルの作成・選定</b>. データセットに合う入力と出力を作ってモデルを組み, 学習のプロジェクトに保存する</td>
    <td><b>学習・評価</b>. 記録した学習のプロジェクトを登録し, 画面から学習を起動して進み具合を見る. 終えた実験には, 単純な答えと比べた, 結果の良し悪しの判定 (赤・黄・緑・灰) が出る</td>
  </tr>
  <tr>
    <td><img src="docs/images/infer.png" alt="推論: 実験から登録した推論の一式で, 元のデータセットのテスト用の分割を推論した結果. 結論の件数と, 意思決定 (だから何をするか)"></td>
    <td><img src="docs/images/dark.png" alt="暗い表示: 上の帯の切り替えで, 推論の結果の画面も暗い表示になる"></td>
  </tr>
  <tr>
    <td><b>推論</b>. 学習した実験から推論の一式を登録し, データを推論して結論と意思決定を見る. 判定が赤の実験は「承知の上で登録する」(学習の結果から作るときは「承知の上で作る」) で登録し, その一式の推論の結果は「承知の上で結論を見る」を押すまで結論を出さない</td>
    <td><b>明暗</b>. 上の帯の切り替えが全ての段階の画面に効く</td>
  </tr>
</table>

画面の例は ML-Pathfinder の見本「解約の引き止め」に作り物の 80 行の会員の表を入れ, [操作ガイド](docs/GUIDE.md)の順に 5 つの段階を通したもの. 保存場所は既定で, 書き出し先はホームの下 (`~`) で示している.

## できること

- **1 つのコマンドと 1 つのポート**: 5 つの段階の画面と API を 1 つのアプリに載せ, `make serve` で起動して 1 つの URL で開く. 段階の画面はその段階を初めて開くときに読む
- **段階の並び**: 上の帯の「問題の設定 → データの分析 → モデルの作成・選定 → 学習・評価 → 推論」をいつでも押して段階を移る. 前の段階に戻って直せ, 今の段階を押し直すと段階の最初の画面に戻る. ブラウザの戻ると進むも使える
- **問題の欄**: 問題を 1 つ選ぶと, 全ての段階がその問題を開く (データの分析はその問題から始め, モデルの作成・選定は記録したデータセットと保存先を入れ, 学習・評価は記録した学習のプロジェクトを出し, 推論はその実験だけを並べる). 問題の設定の段階で問題を作るか開くと, 欄もそれに替わる. 再読み込みしても選びは残る
- **段階の受け渡し**: 問題に記録した場所から, データセット, モデルの定義, 学習の実験, 推論の一式を次の段階が読む. 値やファイルを段階の間で手でコピーしない
- **作成途中の下書き**: 保存していない途中の変更 (モデルの定義, 学習の起動の書き換えなど) は, 段階を移るときと欄の問題を替えるときに下書きに残り, 戻ると下書きから戻せる
- **単独と同じ保存場所**: 各段階は各アプリを単独で起動したときと同じ保存場所を開くので, 単独で作ったものを ML-Studio で, ML-Studio で作ったものを単独で開ける
- ライトとダークの表示 (上の帯で切り替え, 全ての段階に効く)

## 使い方

### 必要なもの

- [uv](https://docs.astral.sh/uv/) 0.13.10 以上 (Python は uv が用意する. 3.10 以上)
- Node.js 24 以上と [pnpm](https://pnpm.io/) 11 系 (`frontend/package.json` の `packageManager` の版. `corepack enable` で入る. `corepack enable` が使えない環境 (corepack が付かない版の Node.js や, 別の道具で入れた Node.js) では `npm install -g pnpm@11` などで入れる)
- git (submodule を取り出す), python3 (`make doctor` と `make serve` の前の確認に使う. macOS と多くの Linux に付いている)

macOS では [Homebrew](https://brew.sh/) で入れる.

```bash
brew install uv
brew install node@24
echo 'export PATH="$(brew --prefix node@24)/bin:$PATH"' >> ~/.zshrc   # 次の端末から有効にする
export PATH="$(brew --prefix node@24)/bin:$PATH"                    # 今の端末にも通す
corepack enable   # pnpm. 使えなければ npm install -g pnpm@11
```

入っているかは `make doctor` で確認できる. uv, Node.js, pnpm, git の版と, ポート (既定 8760) が空いているかを見て, 足りない物は入れ方を 1 行で出して止まる. `make setup` は最初に道具の確認を, `make serve` は最初にポートの確認を行う.

### 導入と起動

```bash
git clone --recursive https://github.com/victor-von-pooh/ML-Studio.git
cd ML-Studio
make doctor  # 道具とポートの確認 (省いてもよい. make setup は道具を, make serve はポートを確認する)
make setup   # submodule, Python と Node.js の依存 (外部のライブラリの部品も使うなら make setup EXTRAS="timm")
make serve   # 画面をビルドして http://127.0.0.1:8760 で起動し, ブラウザで画面を開く (Ctrl+C で止める)
```

初めての `make setup` は Python の依存 (PyTorch など) を取ってくるので, 時間と容量 (バックエンドの環境 `backend/.venv` で約 1 GB) がかかる.

起動すると, トークン付きの URL (`ML-Studio を開く: http://127.0.0.1:8760/api/auth?token=...`) が端末に出て, 既定のブラウザで画面が開く (macOS は `open`, Linux は `xdg-open`. 使えない環境では URL が出るだけなので, その URL をブラウザで開く). 開きたくないときは `make serve OPEN=0`. トークンは起動ごとに変わる (環境変数 `ML_STUDIO_TOKEN` で決められる). ポートは `make serve PORT=8800` のように変えられる. 他のホストで待ち受ける場合は `ml-studio --host <ホスト> --allowed-host <接続に使う名前>` で起動する.

上の帯の問題の欄で問題を選ぶと, 全ての段階がその問題を開く.

#### 初めて試す

問題の設定の段階の一覧の「見本を開く」から, 試したい見本を押す. ML-Studio が見本の手元のデータを作り, データが入った状態で見本が開く (上の帯の下の「次の 1 手」が次にすることを出す).

| 見本 | 型 | 入るデータ |
| --- | --- | --- |
| 解約の引き止め | 表の予測 | `churn.csv` (80 行の会員の表) |
| 図形の写真の仕分け (自前の学習) | 画像の分類 | `shapes/` (`circle/` と `square/` に 20 枚ずつ) |
| クーポンを配る相手 (効果の見積もり) | 効果の見積もり | `coupons/coupons.csv` (無作為にクーポンを配った記録 600 行). 推論には同じフォルダの `coupons/coupons_trial.csv` (400 行) を使う |

- 解約の引き止め: 続きは[操作ガイド](docs/GUIDE.md)の 5 章から
- 図形の写真の仕分け: データの分析で中身の手順を作ってから書き出し, モデルの作成・選定では例 `cnn_classifier` を開く. 5 つの段階の操作は[操作ガイド](docs/GUIDE.md#10-別の見本を通す-図形の写真の仕分けとクーポンを配る相手)の 10 章. 推論では `shapes` をもう一度選べる
- クーポンを配る相手: モデルの作成・選定では例 `tabular_uplift` を開く. 5 つの段階の操作は[操作ガイド](docs/GUIDE.md#10-別の見本を通す-図形の写真の仕分けとクーポンを配る相手)の 10 章. 推論では `coupons/coupons_trial.csv` を選ぶ

見本のデータの保存場所は `~/.ml-studio/samples/` (環境変数 `ML_STUDIO_HOME` を決めればその下の `samples/`). 保存場所には目印のファイル `.ml-studio-samples` を置き, 目印の無い場所に `churn.csv`, `shapes`, `coupons` があれば (自分のデータを守るため) 作らずに, 見本を開いた画面に理由を出す. 目印のある場所は作り直す (`shapes/` の中は見本の画像 `00.png` から `19.png` だけを作り直す). 端末で先に作るときは `make samples` (`make samples DIR=~/data/samples` のように場所を指せる. 作った場所は端末に出る).

#### 保存場所

各段階は各アプリを単独で起動したときと同じ保存場所を開く. 環境変数を設定すればその場所, 無ければホームの下の既定の場所. 問題は問題の設定の段階の保存場所に置き, 他の 4 つの段階も同じ保存場所の問題を読む.

| 段階 | アプリ | 既定の場所 | 環境変数 | 置くもの |
| --- | --- | --- | --- | --- |
| 問題の設定 | ML-Pathfinder | `~/.ml-pathfinder/` | `ML_PATHFINDER_HOME` | 問題 |
| データの分析 | ML-Fathom | `~/.ml-fathom/` | `ML_FATHOM_HOME` | 登録したデータ, 前処理の手順, 書き出したデータセット |
| モデルの作成・選定 | ML-CreateArchitecture | `~/.ml-createarchitecture/` | `ML_CREATEARCHITECTURE_HOME` | 保存したモデルの定義 |
| 学習・評価 | ML-Dashboard | `~/.ml-dashboard/` | `ML_DASHBOARD_HOME` | 登録した学習のプロジェクト, 学習のジョブの記録 |
| 推論 | ML-Provide | `~/.ml-provide/` | `ML_PROVIDE_HOME` | 登録した推論の一式, 推論の結果 |

普段の保存場所を使わずに試す場合は, 5 つの環境変数を別の場所にして起動する (例は[操作ガイド](docs/GUIDE.md#1-起動する)の「保存場所」).

#### 外部のライブラリの部品

モデルの作成・選定の段階では, 外部のライブラリのうち既定で ML-Studio の環境に入っているのは torchvision だけなので, 使える外部のライブラリの部品はおおむね torchvision のものに限る. 入っていないライブラリ (huggingface, timm など) は, よく使う部品だけが部品の一覧に薄く載り, 置けず, 理由 (そのライブラリが入っていないことと入れ方) が出る. ライブラリを入れると, そのライブラリの部品が全て一覧に載る. 他のライブラリの部品を使う場合は, `make setup EXTRAS="timm einops"` のように ML-CreateArchitecture の extra を空白で区切って選ぶ.

- 選べる名前は `make extras-list` で出る. `project` は ML-Studio に既に入っているので, 書いても書かなくてもよい (一覧の理由に出る ML-CreateArchitecture を単独で起動したときの入れ方 `make setup EXTRAS="project …"` をそのまま使える)
- `make setup` は選んだ extra だけにし直し, `make extras EXTRAS="timm"` は前に足した extra を残して足す. どちらも入っている依存の版は変えない
- `make setup` を `EXTRAS` 無しで実行すると既定に戻る
- Linux では torchaudio の部品は足しても使えない

#### 学習の環境

学習・評価の段階の学習は登録した学習のプロジェクトの仮想環境 (プロジェクトか, それを含むリポジトリの `.venv` か `venv`. 登録するときに Python を選べ, 無ければ ML-Studio の Python) で別のプロセスとして動く.

#### 自作の部品と手順

自作の部品と手順は, 各アプリの起動の設定の環境変数で読み込む (モデルの作成・選定の段階は `ML_CREATEARCHITECTURE_MODULES`, 推論の段階は部品を `ML_PROVIDE_UNITS`, 繰り返しの手順を `ML_PROVIDE_PROCEDURES`. どれもモジュールの名前を `,` で区切る). 自作の部品は 2 つの段階で 1 つの登録簿を共有するので, 同じモジュールを両方に書いてよい. 読めないモジュールがあると, ML-Studio は `起動できません: ...` の理由を出して終わる.

#### スマホとつなぐ

Android のアプリ ML-Mobile で, Mac の ML-Studio の問題の進みと学習の様子を見て, 学習が終わった通知を受け, 写真で推論する. つなぐ道は Tailscale で, ML-Studio をインターネットに出さない.

1. Mac と Pixel の両方に Tailscale を入れ, 同じアカウントでログインする. Tailscale の管理画面で MagicDNS を有効にする
2. メニューバーの Tailscale のアイコンのこの Mac の欄で, Tailscale の IP と MagicDNS の名前 (`<Mac の名前>.<tailnet の名前>.ts.net`) を見る (`tailscale` の命令が使える Mac では `tailscale ip -4` と `tailscale status` でも見られる)
3. Pixel に ML-Mobile を入れる. 入れ方は [ML-Mobile の README](https://github.com/victor-von-pooh/ML-Mobile#入れ方) の「入れ方」にある (署名した APK を Release から入れる方法が手軽. 手元で組み立てて入れる方法もある)
4. Mac で ML-Studio を `--mobile`, `--host` (Tailscale の IP), `--mobile-host` (MagicDNS の名前) で起動する

```bash
make serve ARGS="--mobile --host 100.101.102.103 --mobile-host my-mac.tail1234.ts.net"
```

5. 端末に出た QR コード (同じ中身の `ML-Mobile とつなぐ: mlstudio://connect?...` の行も出る) を ML-Mobile の「QR コードを読む」で読み, 「問題を見る」を押す

QR コードの接続コードは 5 分で切れて 1 回しか使えない. 切れたら Mac の端末で Enter を押して出し直す.

つないだ後は, ML-Mobile の下の 4 つのタブで次のことができる. 使い方は [ML-Mobile の操作ガイド](https://github.com/victor-von-pooh/ML-Mobile/blob/main/docs/GUIDE.md) にある.

- 「問題」: 問題の一覧と 5 つの段階の進みを見る. 問題を押すと選べる
- 「学習」: 学習のジョブの一覧と損失の曲線を見て, 動いている学習を止める. 学習が終わると端末の通知で知らせる (通知は許可が要る)
- 「結果」: 推論の結果の要約を見る. 元の実験の判定が赤の結果は結論を隠し, 「承知の上で結論を見る」を押すと出る. 札の「詳細を見る」で 1 件の詳細を開け, 「共有する」で他のアプリへ渡せる
- 「写真」: カメラで撮るかギャラリーで選んだ写真で推論する. 結果と小さな写真はスマホに履歴として残り, 見返せる

タブの他に, 上の帯の歯車の「設定」(通知の入り切りと確認の間隔, 接続の解除), ホーム画面の「学習の進み」のウィジェット, アイコンの長押しで学習と写真のタブを開くショートカットを使える.

学習の終わりの通知は, 学習が終わってから確認の間隔の約 2 倍まで (既定の 15 分なら 30 分ほど) に出る. スマホの省電力でさらに延びることがある. Mac の ML-Studio の画面を開いていなくても同じ.

待ち受けは Tailscale の IP だけになり, 家の Wi-Fi の他の端末からは届かない. QR コードを読んだスマホごとに別のトークンを作り, ML-Mobile はそれを暗号化して保存する. 起動し直すと全てのスマホのトークンが効かなくなるので, QR コードを読み直す.

スマホを無くしたときは, ML-Studio を起動し直さなくても, 画面の上の帯の「スマホ」のボタンを押すと, つないでいるスマホの一覧が開く. そこから, そのスマホだけを切り離せる (「切り離す」). 手順は操作ガイドの 11 章を見る. 端末に出た文には接続コードが入るので, 人に見せない.

詳しい手順と困ったときは[操作ガイド](docs/GUIDE.md#11-スマホとつなぐ)の 11 章.

## 文書

- [操作ガイド](docs/GUIDE.md): 画面の順の操作ガイド (ML-Studio の使い方と, 見本で 5 つの段階を通す流れ). 各段階の細かい操作は各アプリの操作ガイドを指す. 最後の章が「困ったとき」
- [設計](docs/DESIGN.md): 今の設計と決まり (各アプリとの約束, 画面, API, 置き場, 安全)
- [TODO](TODO.md): まだやっていないこと (優先度の順)

## 開発

```bash
make dev     # API と画面の開発用のサーバー (開く URL を出す)
make check   # lint, 型検査, テスト
cd frontend && pnpm e2e   # ML-Studio の通しのテスト
```

`make dev` の画面のサーバーは `/api` を Host を変えずに転送する (`frontend/vite.config.ts` の `changeOrigin: false`). バックエンドは Origin と Host が違う書き込みを断るので, Host を転送先に変えると画面からの書き込みが全て 403 になる.

| ディレクトリ | 内容 |
| --- | --- |
| `backend/` | ML-Studio の API (Python, FastAPI). トークンの確認と画面の配信を持ち, 各段階の API を載せる |
| `frontend/` | ML-Studio の画面 (TypeScript, React, Vite). 上の帯と, 各段階の画面の根の部品を載せる |
| `ML-Pathfinder/` | 問題の設定の段階のアプリ (submodule) |
| `ML-Fathom/` | データの分析の段階のアプリ (submodule) |
| `ML-CreateArchitecture/` | モデルの作成・選定の段階のアプリ (submodule) |
| `ML-Dashboard/` | 学習・評価の段階のアプリ (submodule) |
| `ML-Provide/` | 推論の段階のアプリ (submodule) |
| `docs/` | 操作ガイド, 設計, README と操作ガイドの画面の例 (`images/`) |

## ライセンス

MIT
