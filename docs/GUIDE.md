# ML-Studio ガイド

ML-Studio を起動した後に, 画面の外でやることをまとめる. 入れ方と起動は [README](../README.md) の「導入と起動」にある. 画面の操作はここには書かない. 初めてなら, 画面の上のバーの「チュートリアル」から, 3 日後に傘を持っていくかを決める課題で 5 つの段階を通せる.

## 更新する

新しいバージョンは git のタグ (`v0.1.0` の形) で出る. ML-Studio のディレクトリで `make update` を実行すると, 一番新しいタグに切り替えて, submodule と依存を入れ直す. `make extras` で足した extra も入れ直す. 決めたタグにするときや前に戻すときは `make update VERSION=v0.1.0` とする.

- コミットしていない変更が手元にあると, 何も変えずに止まり, 変更の一覧を出す
- 問題や学習の記録は ML-Studio のディレクトリの外 (下の「保存場所」) にあるので, 更新しても消えない
- 動いている ML-Studio は, 更新の後に止めて `make serve` で起動し直す. 今のバージョンは, 起動したときの端末の `ML-Studio のバージョン: …` の行とホームの下に出る
- `git pull` で更新すると submodule と依存が古いまま残ることがあるので, `make update` を使う

タグの無い `main` から最初のタグのバージョンに上げるときは, まだ `make update` が無いので次の手順で上げる.

```bash
git fetch --tags origin
git checkout v0.1.0
git submodule update --init --recursive
make update
```

## 保存場所

各段階は, 各アプリを単独で起動したときと同じ場所に保存する. 環境変数があればその場所, 無ければホームの下の既定の場所を使う. 問題は問題の設定の段階の場所に置き, ほかの 4 つの段階もそこから問題を読む.

| 段階 | 既定の場所 | 環境変数 | 置くもの |
| --- | --- | --- | --- |
| 問題の設定 | `~/.ml-pathfinder/` | `ML_PATHFINDER_HOME` | 問題 |
| 問題の設定 (書き出し先) | `~/ml-projects/` | `ML_PATHFINDER_PROJECTS` | 書き出した学習のプロジェクト. この下に問題ごとのフォルダを作る. 書き出すときに別の場所も選べる |
| データの分析 | `~/.ml-fathom/` | `ML_FATHOM_HOME` | 登録したデータ, 前処理の手順, 書き出したデータセット |
| モデルの作成・選定 | `~/.ml-createarchitecture/` | `ML_CREATEARCHITECTURE_HOME` | 保存したモデルの定義 |
| 学習・評価 | `~/.ml-dashboard/` | `ML_DASHBOARD_HOME` | 登録した学習のプロジェクト, 学習のジョブの記録 |
| 推論 | `~/.ml-provide/` | `ML_PROVIDE_HOME` | 登録した推論パッケージ, 推論の結果 |

試すときに普段の場所を使いたくなければ, 6 つの環境変数を別の場所にして起動する. 次の例は一時フォルダの下を使う. 同じ端末で `make serve` し直せば, 同じ場所を開く.

```bash
STUDIO_TRY=$(mktemp -d)
export ML_PATHFINDER_HOME=$STUDIO_TRY/pathfinder
export ML_PATHFINDER_PROJECTS=$STUDIO_TRY/ml-projects
export ML_FATHOM_HOME=$STUDIO_TRY/fathom
export ML_CREATEARCHITECTURE_HOME=$STUDIO_TRY/createarchitecture
export ML_DASHBOARD_HOME=$STUDIO_TRY/dashboard
export ML_PROVIDE_HOME=$STUDIO_TRY/provide
make serve
```

普段の場所に戻すには, 端末を開き直してから起動する. `mktemp -d` の場所は OS が後で消すことがあるので, 残したいものはそこで作らない.

## 外部のライブラリの部品を足す

ML-Studio に最初から入っている外部のライブラリは torchvision だけだ. ほかのライブラリ (huggingface, timm など) の部品は, モデルの作成・選定の部品の一覧に薄く出て, 置けない. 使うときは ML-Studio を止めて extra を足し, 起動し直す.

```bash
make extras-list                  # 選べる名前を出す
make extras EXTRAS="timm"         # 前に足した extra を残して足す
make setup EXTRAS="timm einops"   # 書いた extra だけにし直す (EXTRAS を省くと最初の状態に戻る)
```

- どちらも, 入っている依存のバージョンは変えない
- 部品の一覧に出る入れ方 (ML-CreateArchitecture を単独で起動したときの `make setup EXTRAS="project …"`) も, そのまま使える. `project` は ML-Studio に最初から入っているので, 書いても書かなくてもよい
- Linux では, torchaudio の部品は足しても使えない

## 学習に使う Python

学習・評価の段階の学習は, 登録した学習のプロジェクトの仮想環境で, 別のプロセスとして動く. プロジェクトか, それを含むリポジトリにある `.venv` か `venv` を使う. 登録するときに Python を選ぶこともでき, どれも無ければ ML-Studio の Python で動く.

## 自作の部品と手順を読み込む

自作の部品と手順は, 環境変数に書いたモジュールから読み込む. モジュールの名前は `,` で区切る.

| 段階 | 環境変数 | 読み込むもの |
| --- | --- | --- |
| モデルの作成・選定 | `ML_CREATEARCHITECTURE_MODULES` | 部品 |
| 推論 | `ML_PROVIDE_UNITS` | 部品 |
| 推論 | `ML_PROVIDE_PROCEDURES` | 繰り返しの手順 |

部品の登録簿は 2 つの段階で共有するので, 同じモジュールを両方に書いてよい. 読めないモジュールがあると, ML-Studio は `起動できません: …` と理由を出して止まる. 部品をモジュールにどう書くかは [ML-ModelControl の README](https://github.com/victor-von-pooh/ML-ModelControl#readme) にある.

## リポジトリのファイルから問題を作る

課題の中身を自分のリポジトリで既にまとめているなら, 答えを YAML に書いて, リポジトリの直下の `ml-studio/` に置いておく. 問題の設定の画面の「リポジトリから作る」で, そのファイルから問題を作れる. 書いた問いは答えた状態で開くので, 残りだけを画面で答えればよい. ファイルの書き方は [リポジトリから問題を作る手引き](REPOSITORY.md) にある.

## スマホとつなぐ

Android のアプリ ML-Mobile から, Mac で動いている ML-Studio の問題の進み具合や学習の様子を見られる. つなぐには Tailscale を使い, ML-Studio をインターネットには出さない.

1. Mac と Pixel に Tailscale を入れ, 同じアカウントでログインする. Tailscale の管理画面で MagicDNS をオンにする
2. Mac の Tailscale の IP と MagicDNS の名前 (`<Mac の名前>.<tailnet の名前>.ts.net`) を, メニューバーの Tailscale のアイコンで見る. `tailscale ip -4` と `tailscale status` でも見られる
3. Pixel に ML-Mobile を入れる. 入れ方は [ML-Mobile の README](https://github.com/victor-von-pooh/ML-Mobile#インストールする) にある
4. Mac で ML-Studio を次のように起動する

    ```bash
    make serve ARGS="--mobile --host 100.101.102.103 --mobile-host my-mac.tail1234.ts.net"
    ```

5. 端末に出た QR コードを, ML-Mobile の「QR コードを読み取る」で読む

- `--host` に Tailscale の IP を渡すので, 待ち受けるのはその IP だけになり, 家の Wi-Fi のほかの端末からは届かない
- QR コードを読んだスマホごとに別のトークンを作る. ML-Studio を起動し直すと全てのスマホのトークンが効かなくなるので, QR コードを読み直す
- 端末に出る接続の文には接続コードが入っているので, 人に見せない
- スマホを無くしたら, Mac の画面の上のバーの「スマホ」のボタンから, そのスマホだけを切り離せる. ML-Studio を起動し直さなくてよい

## 困ったとき

画面に出る文で直せるものは, その文に従う. ここには画面の外で直すものだけを置く.

| 症状 | 対処 |
| --- | --- |
| 画面を開いても読み込めない | 端末に出た最新の URL (`/api/auth?token=…`) を開き直す. トークンは起動するたびに変わる |
| ポート 8760 が使われている | `make serve PORT=8800` のように別のポートで起動する |
| 起動すると `起動できません: …` と出て止まる | 出た理由を直す. 自作の部品と手順の環境変数に読めないモジュールがあるときもこう出る |
| 外部のライブラリの部品が薄く出て置けない | 「外部のライブラリの部品を足す」のとおりに extra を足して, 起動し直す |
| ML-Mobile に「ML-Studio に接続できません。」と出る | Mac と Pixel の Tailscale が両方つながっていて, 同じアカウントでログインしているかを確かめる. MagicDNS がオンか, `--mobile-host` の名前がメニューバーで見た名前と同じかも確かめる |
| ML-Studio を起動し直したら ML-Mobile がつながらない | 起動し直すとトークンが効かなくなるので, QR コードを読み直す |
| 学習が終わっても ML-Mobile に通知が来ない | Pixel の設定で ML-Mobile の通知を許可する |
| 上のバーに「スマホ」のボタンが出ない | `--mobile` を付けて起動したかを確かめる |
| ML-Studio を止めたい | `make serve` を動かしている端末で Ctrl+C を押す |
