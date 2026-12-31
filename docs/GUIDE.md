# ML-Studio ガイド

ML-Studio を起動した後に画面の外でやることをまとめる. 入れ方と起動は [README](../README.md) の「導入と起動」にある. 画面の操作はここには書かない.

## 更新する

新しいバージョンは git のタグ (`v0.1.0` の形) で出る. ML-Studio のディレクトリで `make update` を実行すると, 一番新しいタグに切り替えて, submodule と依存を入れ直す. `make extras` で足した extra も入れ直す. 特定のバージョンにするときや前に戻すときは `make update VERSION=v0.1.0` とする.

- コミットしていない変更が手元にあると, 何も変えずに止まり, 変更の一覧を出す
- 問題や学習の記録は ML-Studio のディレクトリの外 (下の「保存場所」) にあるので, 更新しても消えない
- 動いている ML-Studio は, 更新の後に止めて `make serve` で起動し直す. 今のバージョンは, 起動したときの端末の `ML-Studio のバージョン: …` の行とホームの下に出る

タグがまだ 1 つも無い間は, `make update` は「バージョンのタグ (v0.1.0 の形) がまだありません」と出して止まる. その間は次のように更新する. `make setup` は足した extra を外すので, extra を足していたら `EXTRAS` に書く.

```bash
git pull
make setup EXTRAS="timm"   # extra を足していなければ make setup だけ
```

## 保存場所

各段階は, 各アプリを単独で起動したときと同じ場所に保存する. 環境変数があればその場所, 無ければホームの下の既定の場所を使う. 問題は問題の設定の段階の場所に置き, ほかの 4 つの段階もそこから問題を読む.

| 段階 | 既定の場所 | 環境変数 | 置くもの |
| --- | --- | --- | --- |
| 問題の設定 | `~/.ml-pathfinder/` | `ML_PATHFINDER_HOME` | 問題 |
| 問題の設定 (書き出し先) | `~/ml-projects/` | `ML_PATHFINDER_PROJECTS` | 書き出した学習のプロジェクト. この下に問題ごとのフォルダを作る. 書き出すときに別の場所も選べる |
| データの分析 | `~/.ml-fathom/` | `ML_FATHOM_HOME` | 登録したデータ, 前処理の手順, 書き出したデータセット |
| モデルの作成・選定 | `~/.ml-createarchitecture/` | `ML_CREATEARCHITECTURE_HOME` | 保存したモデルの定義と, 前の問題から引き継いだ定義の写し |
| 学習・評価 | `~/.ml-dashboard/` | `ML_DASHBOARD_HOME` | 登録した学習のプロジェクト, 学習のジョブの記録, 前の問題から引き継いだ学習の設定の写し |
| 推論 | `~/.ml-provide/` | `ML_PROVIDE_HOME` | 登録した推論パッケージ, 推論の結果 |
| 段階によらないもの | `~/.ml-studio/` | `ML_STUDIO_HOME` | テーマ (問いと, 確定した結論のつながり, 評価に取り分けたデータ, 層ごとの測定を頼んだ記録, 強化学習の方策を動かすための環境のコピー). 1 つのテーマを `themes/` の下の 1 つのフォルダに置く. 答えを決める画面を開くと, 確定する前でも, 評価に取り分けたデータだけのフォルダができる. 強化学習の問題では, 環境を確かめて方策を動かすと, 環境のコピーだけのフォルダができる |

試すときに普段の場所を使いたくなければ, 7 つの環境変数に別の場所を書いて起動する. 次の例は一時フォルダの下を使う. 同じ端末で `make serve` し直せば, 同じ場所を開く.

```bash
STUDIO_TRY=$(mktemp -d)
export ML_PATHFINDER_HOME=$STUDIO_TRY/pathfinder
export ML_PATHFINDER_PROJECTS=$STUDIO_TRY/ml-projects
export ML_FATHOM_HOME=$STUDIO_TRY/fathom
export ML_CREATEARCHITECTURE_HOME=$STUDIO_TRY/createarchitecture
export ML_DASHBOARD_HOME=$STUDIO_TRY/dashboard
export ML_PROVIDE_HOME=$STUDIO_TRY/provide
export ML_STUDIO_HOME=$STUDIO_TRY/studio
make serve
```

普段の場所に戻すには, 端末を開き直してから起動する. `mktemp -d` の場所は OS が後で消すことがあるので, 残したいものはそこで作らない.

## 相談に答える LLM

問題の設定の「相談する」では, PC の中で動く LLM が返事を書く. LLM は最初は入っていない. 使うときは ML-Studio を止めて次を実行し, 起動し直す. 約 3 GB をダウンロードする.

```bash
make advisor
```

- Apple silicon の Mac でだけ動く
- 質問と問題の中身は PC の外に送らない
- 返事を書く間は, メモリを約 4 GB 使う. 書き終えると約 2.4 GB に減り, 5 分の間に次の相談が無ければ全て手放す
- `make advisor` を実行しても, 前に `make extras` で足した extra は残る
- `make setup` か `make update` を実行すると, LLM を動かすライブラリが外れる. その後にもう一度 `make advisor` を実行する. LLM は PC に残っているので, ダウンロードし直さない

## 外部のライブラリの部品を足す

ML-Studio に最初から入っている外部のライブラリは torchvision, transformers (extra の名前は huggingface), diffusers だ. ほかのライブラリ (timm, einops など) は, モデルの作成・選定の段階で, よく使う部品だけが薄い色で出て, 置けない. extra を足すと, そのライブラリの部品が全て出て置けるようになる. 足すときは ML-Studio を止めて次のどれかを実行し, 起動し直す.

```bash
make extras-list                  # 選べる名前を出す
make extras EXTRAS="timm"         # 前に足した extra を残して足す
make setup EXTRAS="timm einops"   # 書いた extra だけにし直す (EXTRAS を省くと最初の状態に戻る)
```

- `make extras` と `make setup` のどちらも, 入っている依存のバージョンは変えない
- 薄く出た部品に添えて出る入れ方 (ML-CreateArchitecture を単独で起動したときの `make setup EXTRAS="project …"`) も, そのまま使える. `project` は ML-Studio に最初から入っているので, 書いても書かなくてもよい
- Linux では torchaudio の部品は足しても使えない

## 学習に使う Python

学習は, ML-Studio とは別のプロセスで動く. そのため, ML-Studio を止めても学習は動き続ける. 学習を止めるときは学習・評価の画面で止める.

この PC で学習するときは, 学習・評価の段階に登録したプロジェクトの仮想環境を使う. 仮想環境は, プロジェクトか, それを含むリポジトリにある `.venv` か `venv` を使う. どちらも無ければ, 学習を始める前にプロジェクトに `.venv` を作り, その Python を使う.

Google Colab の GPU で学習するときは, この PC の仮想環境を使わない. 学習に使うライブラリは, 学習を始める前に Colab に入る.

## 自作の部品と手順を読み込む

自作の部品と手順は, 環境変数に書いたモジュールから読み込む. モジュールの名前は `,` で区切る.

| 段階 | 環境変数 | 読み込むもの |
| --- | --- | --- |
| モデルの作成・選定 | `ML_CREATEARCHITECTURE_MODULES` | 部品 |
| 推論 | `ML_PROVIDE_UNITS` | 部品 |
| 推論 | `ML_PROVIDE_PROCEDURES` | 繰り返しの手順 |

モジュールを置いたディレクトリは, 環境変数 `PYTHONPATH` に足して, ML-Studio のバックエンドの Python から import できるようにする. `make serve` は `backend` のディレクトリで起動するので, `PYTHONPATH` は絶対パスで書く. バックエンドの環境にパッケージとして入れると, `make setup` と `make update` のたびに消える. モジュールを直したら起動し直す. 環境変数に書いたモジュールは, 読み込んだときに中のコードがそのまま動く. そのため, 自分や仲間が書いた信頼できるものだけを書く.

登録した部品は 2 つの段階で共有するので, 同じモジュールを両方に書いてよい. 読めないモジュールがあると, ML-Studio は `起動できません: …` と理由を出して止まる. 部品の書き方は [ML-ModelControl の README](https://github.com/victor-von-pooh/ML-ModelControl#readme) にある. 手順は ML-Inference の `register_procedure` で登録する.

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

- `--host` に Tailscale の IP を渡すので, 待ち受けるのはその IP だけになる. 家の Wi-Fi のほかの端末からは届かない. 同じ tailnet の端末からは届くが, トークンが無ければ使えない
- QR コードを読んだスマホごとに別のトークンを作る. ML-Studio を起動し直すと全てのスマホのトークンが効かなくなるので, QR コードを読み直す
- 端末に出る QR コードと `ML-Mobile とつなぐ: …` の行には接続コードが入っているので, 人に見せない
- スマホを無くしたら, ML-Studio の上のバーにあるスマホの絵のボタン (広い画面では「スマホ (N 台)」と出る) から, そのスマホだけを切り離せる. ML-Studio を起動し直さなくてよい

## 困ったとき

画面と端末に出る文で直せるものは, その文に従う. ここには画面の外で直すものだけを置く.

| 症状 | 対処 |
| --- | --- |
| ML-Mobile に「ML-Studio に接続できません。」と出る | Mac と Pixel の Tailscale が両方つながっていて, 同じアカウントでログインしているかを確かめる. MagicDNS がオンか, `--mobile-host` の名前がメニューバーで見た名前と同じかも確かめる |
| 上のバーにスマホの絵のボタンが出ない | `--mobile` を付けて起動したかを確かめる |
| 大きなモデルの推論でメモリが足りない | 推論の段階は推論パッケージ 4 つ分のモデルをメモリに残して使い回すので, 環境変数 `ML_PROVIDE_MODEL_CACHE=1` を付けて起動し, 1 つ分にする |
