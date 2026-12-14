# TODO

このリポジトリでまだやっていないことを, 優先度の順に並べる. 終えたら消す.
優先度: 高・中・低は相対で, 項目があるかぎり高と中を空にしない. 高 = 今の節目「利用者本人が使いこなせる」に必要なものと, リポジトリの間の食い違い. 中 = 高の次に進めるもの. 低 = 残り (まだ扱っていない型を足す作業もここに置く). 条件待ち = 実例か利用者の判断か上流のバージョンが必要.

## 優先度 高

### ML-Fathom のデータの画面の 3 つの欄を取り込む
- 何を: ML-Fathom の main (データの画面を 3 つの欄に分けた後) を取り込み, 次の e2e とチュートリアルを合わせる. ML-Fathom の submodule は, 3 つの欄に分ける前の 8cd2989 のままにしている. 「前処理と書き出し」のタブは無くなり, 中身は「調整する」の欄 (Fold) に移った
    - タブの aria-selected を見る所 (journey.spec.ts, journey-forecast.spec.ts, journey-image.spec.ts, journey-uplift.spec.ts) と, タブを押す所 (studio.spec.ts) を, 「調整する」のボタンの aria-expanded を見る形にする. ボタンの名前は頭だけで合わせる (`/^調整する/`. Chrome では「調整する 、 既定のまま」と読まれるため)
    - docs/TUTORIAL.md の「「前処理と書き出し」のタブで開く」を今の画面に合わせる
    - 「レシピの手順」の list と, english-baseline の member_id と plan が, たたんだ欄の中でも見つかるかを確かめる
- なぜ: ML-Studio に取り込むと, 今の e2e とチュートリアルが無くなったタブを探して落ちるため
- 終わりの条件: ML-Fathom の main を取り込んだ ML-Studio で, e2e が全て通り, チュートリアルの手順の名前が画面にあることを e2e が確かめる
- つながり: ML-Fathom の docs/DESIGN.md の「3 つの欄」の節

### リポジトリをまたいだ名前の写しを持ち主の 1 か所にまとめる
- 何を: docs/DESIGN.md の「名前の置き場所」の決まりに合わない名前の写しが, 18 組残っている. 次の順に, 名前を値の持ち主の 1 か所に置き, 他のリポジトリと画面は受け取って出すようにする. 持ち主がまだ決まっていない名前は, 先に DESIGN の表に持ち主を足す
    1. 呼び方が食い違っているもの
        - 分割 (ML-Provide と ML-Dashboard の 5 か所. 持ち主は ML-Inference の `SPLIT_NAMES`)
        - 役割 (ML-Fathom, ML-Dashboard, ML-Provide. 値は ML-Quest の役割)
        - 正解の出どころ (ML-Fathom, ML-Dashboard, ML-Provide. 値は ML-Found の task.yaml の origin)
        - 出力の形 (ML-Provide と ML-Dashboard)
        - 守りの結果 (ML-Fathom と ML-Provide) と, エピソードの終わり方 (ML-Fathom と ML-Dashboard). 値は ML-Found
        - 異常の度合いの決め方 (ML-Provide と ML-Dashboard. 持ち主は ML-Inference の `SCORE_NAMES`)
        - モデルの定義を写さなかった理由 (ML-Dashboard と ML-CreateArchitecture. 持ち主は ML-Found の `SKIP_REASONS`)
        - データの種類 (ML-Fathom の `LOADER_NAMES`. 持ち主は ML-EDA の `KIND_NAMES`)
        - 推論パッケージの種類 (ML-Mobile の strings.xml にあり, uplift が「効果の見積もり」になっている). ML-Studio のスマホ用の API が名前を返す形にする
        - ジョブの状態 (ML-Studio と ML-Mobile. finishing が「終了処理中」と「後の処理中」で食い違う)
    2. 今は同じ名前の写し
        - 前処理の手順 (ML-Dashboard)
        - タスク (ML-Provide)
        - 段階の名前 (5 つのアプリ, ML-Studio, ML-Mobile)
        - 段階の状態 (ML-Studio と ML-Mobile)
        - 列の型の datetime (ML-Fathom)
        - ライセンスの分類 (ML-Inference と ML-ModelControl)
        - 判定の見出し (ML-Studio と ML-Quest)
- なぜ: 使う人は段階をまたいで同じものを同じ名前で読む. 写しが残っていると, 名前を変えるときに直し忘れた所が 1 か所でもあれば, 段階ごとに呼び方が食い違うため
- 終わりの条件: 上の 18 組が持ち主の 1 か所だけにあり, DESIGN の「名前の置き場所」の表に全ての持ち主が載っている
- つながり: ML-Studio の Issue #271. 項目の種類の名前は ML-EDA の `ENTRY_KIND_NAMES` にまとめ済み

### 問題を中心にした画面を作る
- 何を: docs/DESIGN.md の 12 の節のホームと問題のページを, 次の順に 1 本ずつ作る.
    1. 次にすることのバーを, `/api/studio` のエンドポイントで全ての段を読み, 段をまたいで選ぶ規則に替える (済み. バーのボタンで段も替わる)
    2. ML-Pathfinder の R27 (画面の引数 `part` を `handoff` に替える) を ML-Studio に取り込む (済み)
    3. 段を URL の `part` に持つ (済み. 新しいタブ, 再読み込み, 戻ると進むでも URL の段で開く)
    4. ML-Dashboard の R28 と R29, ML-Provide の R30 と R31 を `/api/studio` のまとめ方に使う. 4 つとも各アプリに入り, ML-Studio の submodule にもある. まとめ方はまだ今の API を組み合わせる形のまま
- なぜ: 1 つの問題の進み具合が 1 か所で分からず, 段を替え忘れると前の段のまま進んでしまうため.
- 終わりの条件: 傘のチュートリアルの問題で, ホームから問題のページを開き, 段の欄を触らずに次にすることのボタンだけで 2 段目まで進められることを e2e が確かめる. 段の替え忘れで前の段の画面が開かない. この e2e は `frontend/e2e/journey-parts.spec.ts` で済み. 残りは作る順の 4
- つながり: ML-Pathfinder の R27, ML-Dashboard の R28 と R29, ML-Provide の R30 と R31. 段と段階は段ごとのカードで並べ, 開いたときは毎回ホームを出す (docs/DESIGN.md の 12 の節).

### チュートリアルの欄の「この問題から始める」を e2e で画面から探す
- 何を: 4 章の「この問題から始める」は, `journey.spec.ts` の `UNREACHED` に置いて照らしていない. どの e2e も, データの分析の段階を開くと問題から自動で始まるので, このボタンを押す場面を通らない (段に分けた問題を通す `journey-chain.spec.ts` も同じ). バーにこのボタンが出る場面 (始めたデータを消した後など) を通る e2e を足すか, 手順の文を今の動きに合わせて直し, `UNREACHED` から外す. 段をつないだ場面の名前 (5 章と 6 章) は `journey-chain.spec.ts` で照らしている
- なぜ: 各アプリの画面の文が変わると, 欄の手順が画面と食い違ったまま気付けないため
- 終わりの条件: `UNREACHED` が空になり, 4 章から 6 章の手順の中のボタンと欄の名前が全て画面にあることを e2e が確かめる
- つながり: docs/TUTORIAL.md と `frontend/src/tutorial/chapters.ts` の 4 章

### 5 つの画面を 3 つの欄に組み直す (使いやすさの段 5)
- 何を: 5 つの段階の画面を, ① 決める欄, ② 調整する欄, ③ 詳しく見る欄 の 3 つに組み直す. 欄の分け方, 見せ方, R16 と次にすることのバーの役割分担, ML-Studio と各アプリの持ち分は docs/DESIGN.md の 9 の節の R32 に書いた. たたむ部品 `Fold` は共通の部品の正 (`parts/common.tsx`) と docs/DESIGN.md の部品の表にある. ML-Studio の残りは, 5 つのアプリが `Fold` をコピーして組み直した後に, 見本を ① の操作だけで課題から推論まで通す e2e を足すこと.
- なぜ: 初めての利用者が, 決めることだけを見て進め, 詳しいツールは必要なときだけ開けるようにするため.
- 終わりの条件: 5 つの段階の画面が 3 つの欄に分かれ, ML-Studio で見本を課題から推論まで ① の操作だけで通せることを e2e が確かめる.
- つながり: 各アプリの TODO.md の同じ名前の項目

## 優先度 中

### 変えたファイルに合わせて CI で流す検査を絞る
- 何を: 今の CI (`.github/workflows/ci.yml`) は, PR ごとに docs, backend, frontend, e2e, journey の 5 つのジョブを全て流す. 変えたファイルの場所を見て, 要るジョブだけを流す. 次の決まりで絞る
    - docs のジョブはどの PR でも流す (`check_docs.py` は全てのファイルを見て, `check_versions.py` と `check_parts.py` は backend の依存, submodule, 共通の部品を読むため)
    - 飛ばしてよいのは backend, frontend, e2e, journey だけ. 文書だけの PR では, この 4 つを飛ばす. ただし `docs/TUTORIAL.md` を変えた PR は frontend を流す (`chapters.test.ts` が読むため). `docs/brand/` を変えた PR も frontend を流す (上部のバーがロゴを, 次にすることのバー, ホーム, 問題のページがエミルの絵を読み, `brand.test.ts` がタブのアイコンと比べるため)
    - 次の PR は全てを流す. 5 つのアプリの submodule を上げた PR, 共通の部品 (`parts/`) を変えた PR, `.github/`, `scripts/`, `Makefile`, `.gitmodules` を変えた PR
    - main への push は全てを流す (差分の基準が PR と違うため)
    - 絞り方はジョブの中で変えたファイルを調べて, 要らないジョブを飛ばす形にする (ワークフローごと起動しない形にすると, 後で検査を必須にしたときに結果が来ないまま止まるため)
- なぜ: 文書だけの PR でも backend と e2e の終わりを待つことになり, マージまでが長い. 他の PR の CI とも実行の枠を取り合う
- 終わりの条件: 文書だけの PR で docs のジョブだけが流れ, backend や frontend を変えた PR では今までどおり全てが流れることを, 両方の PR を出して確かめる
- つながり: マージの条件 (CLAUDE.md の「PR の最後のコミットで CI が通っている」) は, 飛ばしたジョブを通ったものとして扱う. 各アプリのリポジトリの CI も同じ作りなので, 同じ考え方でそろえるかを決める

## 優先度 低

### 段階の画面の見出しの帯と右の欄の見出しの形をそろえる
- 何を: 見出しの帯 (`PageHeader`) の形と, 右の欄の見出しの形を, 5 つの段階でそろえる決まりを docs/DESIGN.md に書く. 左の欄の幅のような段階の中の作りは, 今の決まりどおり各段階が決める
- なぜ: 本文の左端, 見出しの高さ, 右の欄の見出しが段階ごとにずれ, 段階を移るたびに枠が動いて見える
- 終わりの条件: 決まりが DESIGN.md にあり, 5 つのアプリが合わせた後の ML-Studio で, 段階を移っても見出しの帯の位置と高さが変わらないことを e2e が確かめる
- つながり: 各アプリの TODO.md の画面の直しと一緒に進める

### 狭い画面で, 段階の中の移動の形を ML-Studio が決めるかを決める
- 何を: 幅 960 より狭いとき, 段階の中を移る手段を頭のタブの帯 1 つにそろえ, 貼り付けず, 左の欄も出さない形にするかを決める. 今の決まり (段階の中の作りは各段階が決める) を変えることになるので, 先にユーザーに聞く. 変えないときは, 推論の 2 つの画面の崩れ (左の欄が残って本文が細くなり, 見出しが切れ, 「消す」が画面の外にはみ出す) が今も残るかを幅 390 で確かめ, 残っていれば ML-Provide の TODO.md に直す項目を足す
- なぜ: 段階の中を移る手段が, 5 つの段階で全て違う (リンク 1 つ, 貼り付いた帯, 絵のボタン, 三本線, 左の欄). データの分析では, 貼り付いた帯が下の要点の見出しを隠す
- 終わりの条件: 決めたことが DESIGN.md の共通の部品の節にあり, 変えるなら各アプリの TODO.md に項目がある
- つながり: 上の帯を 200px 以内にする決まり (済み) と同じ, 狭い画面の形の決まり

## 条件待ち

### Linux の ML-Studio で torchaudio の部品を使えるようにする
- 何を: Linux で `make extras EXTRAS=torchaudio` (と `all`) を足して torchaudio の部品が使えるかを確認し, 必要なら ML-Studio の lock の torch のバージョンを合わせる. docs/DESIGN.md の 6 と 8 の節, README, docs/GUIDE.md の Linux の断りを消す (torch 2.15 と torchaudio 2.11 の上流のバージョンのずれで, Linux では torchaudio を読み込めない)
- 待っているもの: 上流が ML-Studio の torch (2.15) に合う torchaudio を出すこと (今は PyPI にも CPU の index にも無く, 2.11 までしか無い)
