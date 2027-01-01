# リポジトリから問題を作る手引き

課題の中身 (何に困っているか, 何で測るか, 何と比べるか) を自分のリポジトリで既に整理しているなら, その答えをファイルに書いておき, ML-Studio の問題をそこから作れる. 書いた問いは答えた状態で開くので, 問題の設定の段階で問いに 1 つずつ答え直さずに済む. 書かなかった問いは, 作った後に画面で答える.

この手引きでは, ファイルの置き場所, 書き方, 取り込み方を説明する. 最後に, 書けるキーと問い, 選べる値の一覧を載せる.

## 目次

1. [置き場所](#1-置き場所)
2. [ファイルの形](#2-ファイルの形)
3. [書く項目と書かなくてよい項目](#3-書く項目と書かなくてよい項目)
4. [データの場所](#4-データの場所)
5. [段の型](#5-段の型)
6. [段に分けた問題](#6-段に分けた問題)
7. [取り込む](#7-取り込む)
8. [書き間違いの知らせ](#8-書き間違いの知らせ)
9. [取り込んだ後](#9-取り込んだ後)
10. [見本](#10-見本)
11. [画面で作った問題を見本にする](#11-画面で作った問題を見本にする)
12. [キー, 問い, 選べる値](#12-キー-問い-選べる値)

## 1. 置き場所

リポジトリの直下に `ml-studio` というフォルダを作り, その中に問題のファイルを置く.

```
my-repository/
├── ml-studio/
│   ├── umbrella.yaml      ← 問題 1 つにつき 1 ファイル
│   └── churn.yml
└── data/
    └── weather.csv
```

- ファイルの名前は自由. 拡張子は `.yaml` か `.yml` にする
- 1 つのリポジトリに問題がいくつあってもよい. 問題 1 つにつき 1 ファイルを置く
- 読むのは `ml-studio` の直下のファイルだけ. 中のフォルダと, `.` で始まる名前のファイルは読まない
- ファイルの大きさは 1 MB まで. 文字コードは UTF-8 にする

## 2. ファイルの形

中身は, ML-Studio が問題を保存する `problem.yaml` と同じ形で, 要るキーだけを書けばよい. 別の形は無いので, 画面で作った問題の `problem.yaml` も置ける. そのときはデータの場所を 11 章のとおりに書き換える.

```yaml
name: 解約の引き止め        # 問題の名前 (省くとファイルの名前になる)
issue:                     # 1 の節: 課題
  owner: 会員サービスの担当
  kpi:                     # 2 の節: 解けたと言える指標
    name: 月の解約の数
    better: lower          # 選べる値の 1 つ (12 章の表)
ml:
  use: true
  parts:                   # 段の並び. 段が 1 つでも並びで書く
    - type: classification # 段の型 (5 章)
      target:
        column: churned
```

- キーは, 12 章の表の「キー」の列の場所を, YAML の入れ子で書いたもの. 例えば `issue.kpi.better` は, `issue` の中の `kpi` の中の `better` になる
- 表のキーの `ml.parts.N` は, 段の並び (`ml.parts`) の N 番目の段を指す. 段が 1 つなら `ml.parts` の並びに段を 1 つだけ書く
- 形のバージョン (`format_version`) は省ける. 省くと今のバージョンとして読む
- 作った時刻と直した時刻 (`created_at`, `updated_at`) は省ける. 省くと取り込んだ時刻が入る
- 値は 12 章の表の「書き方」の列に合わせる. 文で答える問いに数字だけを書くときは引用符で囲み, 真偽は引用符を付けずに `true` か `false` と書く. 陽性クラス (`positive`) などは, 数を書くと「文字列にしてください」と出る. 多くの問いは形が違っても知らせずに受けるので, 書いた後に表と見比べる
- YAML のエイリアス (`*名前`) は使えない

## 3. 書く項目と書かなくてよい項目

どの問いも省いてよい. 書いた問いだけが答えた状態になり, 残りは画面で答える. 既に決まっている答えから書くとよい. 目安は次のとおり.

- 課題の種類 (`issue.kind`). モデルや仕組みを作る課題 (`build`) とデータから何かを知る課題 (`learn`) では, 1〜4 の節で書くのは, 種類のほかは作りたいものか知りたいこと (`issue.pain`) だけでよい. 行動の損得 (`action.decision`) も書かなくてよく, 書いても使わない. ただし, 値段か発注の数を決める段がある問題では, 計算に要るので, 書くか画面で答える
- 課題 (`issue.owner`, `issue.pain`, `issue.current`)
- 解けたと言える指標 (`issue.kpi.name`, `issue.kpi.better`. 分かれば単位, 今の値, 目指す値)
- 機械学習を使うか (`ml.use`) と段の型 (`ml.parts.N.type`)
- 目的変数 (`ml.parts.N.target.column`)
- 機械学習を使わない比べる相手 (`ml.parts.N.baseline`)
- 最も良いモデルを選ぶ指標 (`ml.parts.N.evaluation.metric`)
- データの場所 (`data.source`. 4 章)

次の項目は書かなくてよい.

- `format_version`, `created_at`, `updated_at` (省くと 2 章のとおりに入る)
- 使えるデータの列 (`information.columns`). データの場所を書けば, 取り込むときにデータから読む
- データの読み方 (`data.loader`, `data.options`). 書かなければ, 取り込むときにファイルの種類から決める
- 学習のプロジェクトの記録 (`project`) と元の問題の場所 (`origin`). ML-Studio が書き出しのときに書く記録で, 問いではない

12 章の表の「必須」は, ほかの答えによってその問いが出るときに答えが要るという意味. 書かなかった必須の問いは, 取り込んだ後に, まだ答えていない問いとして画面に出る.

## 4. データの場所

データの場所 (`data.source`) には, リポジトリの中のデータを, リポジトリの直下からの相対パスで書く. 絶対パスと `~` で始まるパスも書けるが, リポジトリの中を指すときだけ読む.

```yaml
data:
  source: data/weather.csv   # リポジトリの直下の data/weather.csv
```

- 取り込むときに, そのデータを問題に入れる. 画面の 5 の節の「手元のデータはどこにありますか」でデータを入れたときと同じになる
- リポジトリの外を指す場所 (`../other/data.csv` や, 外を指す絶対パスなど) は読まない. そのときは問題だけを作り, データは入れずに理由を出す. 問題を開いて, 5 の節の「手元のデータはどこにありますか」で入れ直す
- データを読めなかったとき (ファイルが無いなど) も同じく, 問題だけを作って理由を出す
- 段が 1 つの問題では, `data` は問題の直下に書く. 段に分けた問題では, 段ごとに段の中に書く (6 章)

## 5. 段の型

段に型 (`type`) を書くと, 画面でその型を選んだときと同じ答えがまとめて入る. 型は, よくある課題の形に名前を付けたもの. 役割, 1 件の単位, 出力の形, 正解の出どころ, 作り方, 正解の種類, 問題の種類を 1 つずつ書かずに済む.

| 型 (`type`) | 名前 | 入る答え |
| --- | --- | --- |
| `forecasting` | 時系列予測 | 時刻の順に並んだ過去の値から, 表の列の将来の値を予測する. 問題の種類 (`task`) は `forecasting` |
| `classification` | クラス分類 | 表の行を決まったクラスのどれかに分ける. 問題の種類は `classification` |
| `uplift` | アップリフトモデリング | 無作為に割り付けたデータから, 処置の効果を行ごとに見積もる. 役割 (`role`) は `effect` |
| `manual` | どれにも近くない | 何も入れない. 5 の節の問いを 1 つずつ書く |

- 同じ段に自分で書いた答えは, 型の答えより優先する
- 型に無い組み合わせ (回帰, 異常の検知, 生成など) は, 型を書かずに, 型が入れる 7 つのキー (`role`, `unit`, `output`, `target.source`, `method`, `target.kind`, `task`) を 1 つずつ書く. 表の行を回帰する段なら次のとおり

```yaml
    - role: predict
      unit: row
      output: value
      target:
        source: column
        kind: column
        column: price
      method: scratch
      task: regression
```
- 知らない型と, 段に分けた問題の前の段に置けない型 (アップリフトモデリング) を書くと, 型の答えは入らない. そのことは取り込んだ後に知らせる (8 章)

## 6. 段に分けた問題

1 回の予測では答えが出ない課題は, 段に分けて書く. 例えば「3 日後に折り畳み傘を持っていくか」は, 1 段目で 3 日後の気温, 湿度, 気圧を予測し, 2 段目でその値から傘が要るかを決める. 見本は 10 章にある.

- `ml.parts` に段を順に並べる. 段には名前 (`id`) を付ける. 名前は問題の中で重ならない文字にする
- 段ごとのデータの場所 (`data`) と使える情報 (`information`) は, 段の中に書く. 問題の直下には書かない
- 2 段目からは, 前の段の出力をこの段のどの列に入れるかを `from` に書く. `part` に前の段の名前, `output` に前の段の出力の列, `column` にこの段の入力の列を書いた組の並びにする
- 最終の答えを決める段の名前を `action.part` に書く. 最後の段の名前にする
- 課題, 指標, 決めること, 損得 (`action.decision`), 成功の基準は, 段に分けても問題に 1 つだけ書く
- 前の段に置けるのは, 表の列を予測する段 (型なら時系列予測かクラス分類) だけ

## 7. 取り込む

1. ML-Studio のホームで「リポジトリから作る」を押す. 問題が既にあるときは, ホームの問題の一覧の上にある「新しい問題を作る」を押す. どちらも問題の設定の段階の一覧が開く
2. 右の「リポジトリから作る」の欄で「リポジトリを選ぶ」を押し, リポジトリのフォルダを選ぶ
3. `ml-studio` の中のファイルが並ぶ. 作る問題の行の「この問題を作る」を押す. 問題を作り, その問題を開く
4. 書いた問いは答えた状態になっている. 書いていない問いは, まだ答えていない問いとして出るので, 画面で答える

- 読めないファイル (YAML の書き方の間違いなど) は「読めません」と理由が並ぶ. ファイルを直してから「フォルダを選び直す」で開き直す
- `ml-studio` が無いときと空のときは, そのことが出る

## 8. 書き間違いの知らせ

取り込むときは, 書き間違いがあっても止めずに問題を作る. 書き間違いは, 画面の右の「確認」の欄に「見直す」として出る. 見直すところが残っていても, 学習のプロジェクトを書き出せる.

| 書き間違い | 知らせの例 |
| --- | --- |
| 知らないキー | `isue は知らない項目なので使いません。issue の書き間違いなら直してください。` |
| 選べる値に無い値 | `issue.kpi.better の smaller は選べる値にありません。lower、higher のどれかにしてください。` |
| 知らない型 | `ml.parts.0.type の classfication は知らない型なので、型の答えは入りません。forecasting、classification、uplift、manual のどれかにしてください。` |
| 段が 1 つの問題で, 段の中に `data` を書いた | `ml.parts.0.data は使いません。段が 1 つなら、data は問題の直下に書いてください。` |

- 値の形が違うとき (`target` を辞書でなく文で書いた, `horizon` に数でない値を書いた, 知らない指標を書いた, 段の名前が重なった, 段に分けた問題で `data` を問題の直下に書いた, など) は「直す」として出る. 直すまで学習のプロジェクトは書き出せない
- 知らないキーの値は保存した問題に残るが, どこにも使わない
- 問いに答えていないこと (「「誰の課題ですか」に答えてください。」など) は, 書き間違いではなく, 画面で答える残りの問いとして出る
- 画面で答えて作った問題にも同じ確認をかけるので, 画面で作った `problem.yaml` を置き直しても知らせは出ない

## 9. 取り込んだ後

取り込んだ問題は, ファイルのコピーとして ML-Studio の保存場所に置く. 取り込んだ後は元のファイルとはつながらず, ML-Studio の中のコピーを直していく.

- 元のファイルを直しても, 取り込んだ問題は変わらない. 元のファイルの場所も覚えていない
- 元のファイルを直して取り込み直すと, 別の問題として作る. 前の問題が要らなければ, ホームの一覧から消す
- ML-Studio は元のファイルを書き換えない

## 10. 見本

次の 2 つの見本は, そのまま取り込める. 列の名前はデータの CSV の列に合わせて書き換える.

### 段が 1 つの問題 (解約の引き止め)

会員の表 (`data/members.csv`. 列は `member_id`, `months`, `plan`, `visits`, `calls`, `churned`) から, 来月に解約するかを予測する.

```yaml
name: 解約の引き止め
issue:
  owner: 会員サービスの担当
  pain: 解約が多く、引き止めの連絡が間に合わない
  current: 解約の申し出があってから連絡する
  kpi:
    name: 月の解約の数
    unit: 件 / 月
    better: lower
ml:
  use: true
  parts:
    - type: classification
      what: 来月に解約するか
      target:
        column: churned
      baseline: 先月に来店の無かった会員を解約すると見る
      evaluation:
        metric: loss
data:
  source: data/members.csv
```

取り込むと, 課題, 指標, 型の答え, 目的変数, 比べる相手, 指標, データが答えた状態で開く. 分解, 決めること, 予測の時点で分かっている列, 損得, 成功の基準は画面で答える.

### 段に分けた問題 (3 日後に折り畳み傘を持っていくか)

日ごとの観測の表 (`data/weather.csv`. 列は `date`, `temp_mean`, `humidity`, `pressure`, `rain`, `umbrella`) を, 2 つの段で使う. 1 段目「天気」で 3 日後の気温, 湿度, 気圧を予測し, 2 段目「傘」でその 3 つから傘が要るかを決める.

```yaml
name: 3 日後に折り畳み傘を持っていくか
issue:
  owner: 自分
  pain: 傘を持っていくかを決められず、濡れたり無駄に持ち歩いたりする
  current: 前の日の天気予報を見て決める
  kpi:
    name: 濡れた日と、持っていったのに降らなかった日の数
    unit: 日
    better: lower
decomposition:
  - cause: 3 日後の天気が分からない
    lever: 3 日後の天気を予測して傘が要るかを決める
    ml: true
action:
  what: 3 日後に折り畳み傘を持っていくか
  who: 自分
  when: その日の朝
  part: 傘
  decision:
    type: triage
    miss_cost: 5
    false_alarm_cost: 1
ml:
  use: true
  parts:
    - id: 天気
      type: forecasting
      what: 3 日後の気温、湿度、気圧
      target:
        column: temp_mean
        extra: [humidity, pressure]
      time_column: date
      available_lag: 1
      horizon: 3
      baseline: 3 日後も前の日と同じと答える
      evaluation:
        metric: mae
      information:
        known: [date]
        unknown: [rain, umbrella]
      data:
        source: data/weather.csv
    - id: 傘
      type: classification
      from:
        - {part: 天気, output: temp_mean, column: temp_mean}
        - {part: 天気, output: humidity, column: humidity}
        - {part: 天気, output: pressure, column: pressure}
      what: その日に傘が要るか
      target:
        column: umbrella
      positive: "1"
      baseline: いつも傘を持っていかない
      evaluation:
        metric: loss
      data:
        source: data/weather.csv
verification:
  success: 損がいつも持っていく場合より小さい
```

- 損得 (`action.decision`) の `triage` は「振り分ける」の型で, 見逃したときの損 (`miss_cost`) と空振りの損 (`false_alarm_cost`) を書く. 型ごとに書く欄が違うので, ほかの型は画面で答えて書き出したファイル (11 章) で確かめる
- 2 段目の分かっている列には, 1 段目からつないだ 3 列が入る. 書かなくてよい
- 取り込むと, 1 段目の「目的の値は何期前の分まで分かっていますか」と「何期先を予測しますか」, 損得, 2 段目の「前の段の出力のどれを、この段の入力に使いますか」も答えた状態で開く. 損得の根拠と結論の文に使う言葉, 2 段目の分からない列などが残るので, 画面で答える

## 11. 画面で作った問題を見本にする

型ごとの書き方や損得の欄が分からないときは, 画面で問題を作り, その `problem.yaml` を書き換えると早い.

1. 問題の設定の段階で新しい問題を作り, 書き方を知りたい所まで画面で答える. 型を選ぶと, 5 の節の頭の答えがまとめて入る
2. 節の下のたたんだ「調整する」を開き, 「この問題」の「problem.yaml」を押してファイルを保存する
3. 保存したファイルをリポジトリの `ml-studio` に置き, 名前 (`name`) を書き換える
4. データの場所 (`data.source`) を, リポジトリの直下からの相対パスに書き換える. 画面で入れたデータは ML-Studio の保存場所にコピーしてあり, `data.source` はそのコピーを指しているため. 元の場所は `data.origin` に残っている
5. 要らない答えを消し, 自分の課題の答えに書き換える. `created_at` と `updated_at` は消してよい

画面で作った問題には書き間違いが無いので, このファイルをそのまま取り込んでも知らせは出ない. 書き換えた所に間違いがあれば, 取り込んだときに 8 章の知らせが出る.

## 12. キー, 問い, 選べる値

書ける問いの一覧. 表は ML-Studio が使う問いから作っている.

- キー: ファイルに書く場所. `ml.parts.N` は N 番目の段. 段に分けた問題では, `data` と `information` で始まるキーを段の中 (`ml.parts.N.data.source` など) に書く
- 問い: 画面に出る問いの題
- 書き方: 値の形. 「選べる値の 1 つ」は, 右の列の値のどれかを書く
- 必須: ほかの答えによってその問いが出るときに, 答えが要るか. 例えば `ml.reason` は, `ml.use` を `false` にしたときだけ出る
- 選べる値: 書く値と, 画面での名前. 名前は括弧の中の説明を省いている. 意思決定の型 (`action.decision`) と今のやり方の書き方 (`action.current`, `ml.parts.N.current`) は, `type` に書く値

表では, 段の型 (`ml.parts.N.type`) と段に分けた問題だけの問いを, 節の最後に置いている. 画面では, 段の型は型のカードで選ぶ. 段の名前とつなぎは段の問いの初めに, 段の比べる相手 (`ml.parts.N.current`) は段の問いの終わりに, 最終の答えを決める段 (`action.part`) は損得の前に出る. 段に分けた問題だけの問いは, 段が 2 つ以上のときに出る. 7 の節の名前は, 行動の損得を聞かない問題の画面では「比べる相手と制約」か「制約」になる.

<!-- 表の始まり. scripts/check_repository_table.py --write が作るので手で直さない -->

### 1 の節: 課題

| キー | 問い | 書き方 | 必須 | 選べる値 |
| --- | --- | --- | --- | --- |
| `issue.kind` | 何をする課題ですか | 選べる値の 1 つ | 任意 | `decide` (出力を使って何かを決める), `build` (モデルや仕組みを作る), `learn` (データから何かを知る) |
| `issue.owner` | 誰の課題ですか | 文 | 必須 |  |
| `issue.pain` | 何に困っていますか / 何を作りたいですか / 何を知りたいですか | 文 | 必須 |  |
| `issue.current` | 今はどうしていますか | 文 | 必須 |  |

### 2 の節: 解けたと言える指標

| キー | 問い | 書き方 | 必須 | 選べる値 |
| --- | --- | --- | --- | --- |
| `issue.kpi.name` | 何が変われば解けたと言えますか | 文 | 必須 |  |
| `issue.kpi.unit` | その数字の単位は何ですか | 文 | 任意 |  |
| `issue.kpi.better` | 小さいほど良いですか、大きいほど良いですか | 選べる値の 1 つ | 必須 | `lower` (小さいほど良い), `higher` (大きいほど良い) |
| `issue.kpi.current` | 今の値はいくつですか (分かれば) | 数 | 任意 |  |
| `issue.kpi.target` | 目指す値はいくつですか (分かれば) | 数 | 任意 |  |
| `issue.guard.name` | 引き換えに悪くしてはいけない数字はありますか (ガードレール指標) | 文 | 任意 |  |
| `issue.guard.unit` | その数字の単位は何ですか | 文 | 任意 |  |
| `issue.guard.better` | ガードレール指標は小さいほど良いですか、大きいほど良いですか | 選べる値の 1 つ | 必須 | `lower` (小さいほど良い), `higher` (大きいほど良い) |
| `issue.guard.line` | どこまでなら許せますか (しきい値) | 数 | 必須 |  |
| `issue.guard.measure` | どう測りますか | 文 | 任意 |  |

### 3 の節: 課題の分解

| キー | 問い | 書き方 | 必須 | 選べる値 |
| --- | --- | --- | --- | --- |
| `decomposition` | 課題を生んでいる要因と、施策は何ですか | 要因と施策の並び (見本を参照) | 必須 |  |

### 4 の節: 決めること

| キー | 問い | 書き方 | 必須 | 選べる値 |
| --- | --- | --- | --- | --- |
| `action.what` | 課題を解くために、何を決めますか | 文 | 必須 |  |
| `action.who` | 誰が決めますか | 文 | 必須 |  |
| `action.when` | いつ決めますか | 文 | 必須 |  |

### 5 の節: 作るもの

| キー | 問い | 書き方 | 必須 | 選べる値 |
| --- | --- | --- | --- | --- |
| `ml.use` | 機械学習を使いますか | true か false | 必須 | `true` (はい), `false` (いいえ) |
| `ml.reason` | そう決めた理由は何ですか | 文 | 必須 |  |
| `ml.parts.N.keeps` | 何が手元に残れば、次に進めますか | 選べる値の並び (当てはまるものが無ければ自分の言葉) | 必須 | `answers` (1 件ごとの答え), `work` (生成物), `scene` (観測の元になった状態), `solution` (良い解), `behavior` (方策), `representation` (表現), `model` (モデル), `system` (複数の部品をつないだシステム), `foundation` (後の開発で使うもの), `finding` (分かったこと) |
| `ml.parts.N.receives` | 何を受け取りますか | 文 | 任意 |  |
| `ml.parts.N.what` | 何を出させますか | 文 | 必須 |  |
| `ml.parts.N.materials` | 入力データの種類はどれですか | 選べる値の並び (当てはまるものが無ければ自分の言葉) | 任意 | `table` (表), `series` (時系列), `events` (イベントのログ), `image` (画像), `video` (動画), `capture` (カメラの位置と深度が分かる撮影), `wave` (音声や波形), `signal` (計測の生データ), `points` (点群), `geometry` (メッシュや図面), `graph` (グラフ), `field` (場), `text` (テキスト), `code` (コードや数式), `molecule` (分子や結晶), `trajectory` (軌跡), `model` (学習済みのモデル), `environment` (環境やシミュレータ), `rules` (数式や制約だけ) |
| `ml.parts.N.arrival` | 入力データと答えは、どのように届きますか | 選べる値の並び (当てはまるものが無ければ自分の言葉) | 任意 | `each` (1 件ごとに答えがある), `bag` (まとまりにだけ答えがあり、中の 1 つずつには無い), `whole` (データ全体で答えが 1 つだけある), `interactive` (答えは対話や操作の中で決まる), `single` (対象の 1 件だけに当てはめる), `stream` (途切れずに届く), `late` (正解が後から分かる), `varying` (1 件ごとに数や次元が違う), `unpaired` (入力と正解の対がそろわない), `sparse` (観測に抜けが多い) |
| `ml.parts.N.shapes` | どんな形で出しますか | 選べる値の並び (当てはまるものが無ければ自分の言葉) | 任意 | `class` (クラス), `value` (連続値), `distribution` (分布), `score` (スコア), `dense` (位置ごとのクラス), `map` (位置ごとの値), `located` (箇所の指定), `latent` (潜在ベクトル), `tokens` (トークンの列), `text` (テキスト), `series` (時系列や波形), `image` (画像や動画), `set` (集合やグループ), `order` (順列やルート), `assignment` (割り当てや対応), `graph` (グラフや木), `field` (場を表す関数), `three_d` (3D の形), `drawing` (図面や CAD の操作列), `program` (プログラムや数式), `motion` (動作の系列), `plan` (計画や手順), `weights` (モデルの重み), `dataset` (データセット), `environment` (環境) |
| `ml.parts.N.traits` | 出すものに付けたい条件はありますか | 選べる値の並び (当てはまるものが無ければ自分の言葉) | 任意 | `uncertainty` (不確かさを付ける), `conditioned` (指示や条件に合わせて変える), `several` (何通りも出す), `mixed` (形の違う出力どうしを整合させる), `streaming` (逐次に出す), `lawful` (必ず満たす制約がある) |
| `ml.parts.N.clues` | 何を手がかりに学びますか | 選べる値の並び (当てはまるものが無ければ自分の言葉) | 任意 | `labels` (正解がある), `weak` (弱い正解), `self` (データ自身), `formula` (数式や観測の仕組み), `simulation` (計算の結果), `reward` (報酬や目的関数), `human` (人の実演や好み), `teacher` (別のモデルや検証器), `experiment` (実験や介入の記録), `prior` (置く仮定や事前の知識), `unlearned` (学ばない) |
| `ml.parts.N.role` | 学習のコードは、どのテンプレートから始めますか | 選べる値の 1 つ | 必須 | `predict` (予測する), `generate` (生成する), `rank` (ランキング), `group` (クラスタリング), `effect` (効果を見積もる), `act` (観測から動作を決める), `compose` (式で組み立てる), `own` (合うテンプレートは無い) |
| `ml.parts.N.movable` | 変えてよいものと、その範囲は何ですか | 文 | 任意 |  |
| `ml.parts.N.builds` | どう作りますか | 選べる値の並び (当てはまるものが無ければ自分の言葉) | 任意 | `ready` (事前の学習をしないで使う), `scratch` (一から学習する), `adapt` (学習済みのモデルを合わせる), `staged` (多段階で学ぶ), `search` (探索と学習を行き来する), `interact` (環境の中で学ぶ), `federated` (分散したまま学ぶ), `continual` (運用しながら継続学習する) |
| `ml.parts.N.unit` | 1 件の単位は何ですか | 選べる値の 1 つ | 必須 | `row` (行), `bundle` (まとまり), `pair` (対), `query` (要求と候補の組), `collection` (集まり), `window` (まとめる期間) |
| `ml.parts.N.output` | 出力の形は何ですか | 選べる値の 1 つ | 必須 | `class` (クラス), `value` (値), `distribution` (分布), `region` (領域), `boxes` (バウンディングボックス), `position` (座標), `shape` (3D の形), `text` (文), `structured` (構造化された生成物), `image` (画像), `table` (表), `ranking` (順位), `cluster` (グループ), `effect` (行動ごとの差), `action` (行動), `segments` (時間の区間), `audio` (音声), `array` (数値の配列) |
| `ml.parts.N.target.source` | 正解は誰が、いつ、どう確定させますか (正解の出どころ) | 選べる値の 1 つ | 必須 | `column` (データの列), `files` (対のファイル), `self` (自分自身), `none` (無い), `few` (少し), `process` (今の処理の出力), `objective` (目的の式), `feedback` (行動の結果), `intervention` (介入の記録), `human` (人の判断と好み), `instruction` (指示) |
| `ml.parts.N.target.process.name` | 正解を作る今の処理の名前は何ですか | 文 | 必須 |  |
| `ml.parts.N.target.process.settings` | その処理の設定は何ですか | 文 | 任意 |  |
| `ml.parts.N.method` | どう作りますか (作り方) | 選べる値の 1 つ | 必須 | `head` (学習済みの特徴の上に頭だけ学習), `partial` (一部を微調整), `finetune` (全体を微調整), `scratch` (一から学習) |
| `ml.parts.N.target.kind` | 正解 (出力) の種類は何ですか | 選べる値の 1 つ | 必須 | `column` (表の列), `mask` (画像の領域), `boxes` (バウンディングボックス), `point_labels` (点ごとのクラス), `point_cloud` (点群), `position` (座標), `text` (文), `structured` (構造化された生成物), `image` (画像), `table` (表), `anomaly` (異常か正常か), `demand` (予測期間の需要), `action` (行動), `segments` (時間の区間), `audio` (音声), `array` (数値の配列) |
| `ml.parts.N.autonomous` | 機械学習が続けて自分で行動を選びますか (方策) | true か false | 任意 | `true` (はい), `false` (いいえ) |
| `ml.parts.N.collect` | 行動の結果のデータはどう集めますか | 選べる値の 1 つ | 任意 | `log` (今ある記録から), `online` (実際に試しながら集める), `simulator` (シミュレータで試して集める) |
| `ml.parts.N.varied` | 記録で変えたのは配ったかですか、値段ですか | 選べる値の 1 つ | 任意 | `treat` (配ったか), `price` (値段) |
| `ml.parts.N.simulator` | どのシミュレータを使いますか | 選べる値の 1 つ | 必須 | `mujoco`, `other` (その他) |
| `ml.parts.N.env_id` | Gymnasium の環境の登録名は何ですか (あれば) | 文 | 任意 |  |
| `ml.parts.N.ros2` | 機械を ROS2 で動かしますか | true か false | 任意 | `true` (はい), `false` (いいえ) |
| `data.source` | 手元のデータはどこにありますか | データの場所 (リポジトリの中を指す相対パスか絶対パス) | 任意 |  |
| `ml.parts.N.sets` | どの配列を集めて 1 件のデータにしますか | 選べる値の 1 つ | 任意 | `kinds` (名前の違う配列を集めて 1 件), `swapped` (もう一方の名前で集めて 1 件), `single` (1 つのファイルが 1 件), `table` (初めの配列だけを表として読む) |
| `ml.parts.N.sought` | 求めたい配列はどれですか | 今の答えで決まる値の 1 つ | 任意 |  |
| `ml.parts.N.compose.sought` | 求めたい列はどれですか | 今の答えで決まる値の 1 つ | 任意 |  |
| `ml.parts.N.compose.joined` | 一緒に使う列はどれですか | 列の名前の並び | 任意 |  |
| `ml.parts.N.compose.goals` | 求めたい点ごとの値はどれですか | 選べる値の並び (当てはまるものが無ければ自分の言葉) | 任意 |  |
| `ml.parts.N.compose.integers` | 正解の整数は何を表しますか | 選べる値の 1 つ | 任意 | `classes` (種類の番号), `amounts` (大きさに意味のある数) |
| `ml.parts.N.stacked` | 1 つのファイルに、1 回の計算の全ての時刻が並んでいますか | 選べる値の 1 つ | 任意 | `times` (はい、時刻の数です), `single` (いいえ、違います) |
| `information.columns` | 使えるデータの列はどれですか | 文の並び | 必須 |  |
| `ml.parts.N.rank.user` | ユーザーの列はどれですか | 列の名前 | 必須 |  |
| `ml.parts.N.rank.item` | アイテムの列はどれですか | 列の名前 | 必須 |  |
| `ml.parts.N.rank.time` | 反応の時刻の列はどれですか | 列の名前 | 必須 |  |
| `ml.parts.N.rank.reaction` | 反応の強さの列はどれですか (あれば) | 列の名前 | 任意 |  |
| `ml.parts.N.rank.shown` | 表示だけのフラグの列はどれですか (あれば) | 列の名前 | 任意 |  |
| `ml.parts.N.rank.presentation` | 提示の列はどれですか (あれば) | 列の名前 | 任意 |  |
| `ml.parts.N.rank.k` | ユーザーごとに上位何件を並べますか (K) | 数 | 必須 |  |
| `ml.parts.N.group.columns` | グループ分けに使う列はどれですか | 列の名前の並び | 必須 |  |
| `ml.parts.N.group.id` | 行を見分ける列はどれですか (あれば) | 列の名前 | 任意 |  |
| `ml.parts.N.group.k` | いくつのグループに分けますか | 数 | 必須 |  |
| `ml.parts.N.group.stability` | グループの安定性はどう作り直して数えますか | 選べる値の 1 つ | 必須 | `seed` (種を変えて作り直す), `sample` (標本を変えて作り直す) |
| `ml.parts.N.anomaly.label` | 異常の正解の列はどれですか | 列の名前 | 必須 |  |
| `ml.parts.N.anomaly.id` | 行の id の列はどれですか (あれば) | 列の名前 | 任意 |  |
| `ml.parts.N.anomaly.columns` | 異常スコアを出すのに使う列はどれですか | 列の名前の並び | 必須 |  |
| `ml.parts.N.anomaly.score` | 異常スコアをどう出しますか | 選べる値の 1 つ | 必須 | `autoencoder` (正常の行だけで学ぶオートエンコーダーの再構成誤差), `distance` (学習用の正常の行の中心からの距離) |
| `ml.parts.N.uplift.treatment` | 処置の列はどれですか | 列の名前 | 必須 |  |
| `ml.parts.N.uplift.outcome` | 結果の列はどれですか | 列の名前 | 必須 |  |
| `ml.parts.N.uplift.outcome_kind` | 結果は起きたかですか、量ですか | 選べる値の 1 つ | 必須 | `binary` (起きたか), `amount` (量) |
| `ml.parts.N.uplift.id` | 行の id の列はどれですか (あれば) | 列の名前 | 任意 |  |
| `ml.parts.N.uplift.columns` | 効果の見積もりに使う列はどれですか | 列の名前の並び | 必須 |  |
| `ml.parts.N.uplift.learner` | 効果をどう学びますか (答えなければ 2 つの予測) | 選べる値の 1 つ | 任意 | `t_learner` (処置群と対照群で 2 つの予測を別々に学ぶ), `s_learner` (処置の列を入力の終わりに足して 1 つの予測で学ぶ) |
| `ml.parts.N.price.price` | 値段の列はどれですか | 列の名前 | 必須 |  |
| `ml.parts.N.price.units` | 販売数の列はどれですか | 列の名前 | 必須 |  |
| `ml.parts.N.price.cost` | 原価の列はどれですか (あれば) | 列の名前 | 任意 |  |
| `ml.parts.N.price.product` | 商品の id の列はどれですか (あれば) | 列の名前 | 任意 |  |
| `ml.parts.N.price.id` | 行の id の列はどれですか (あれば) | 列の名前 | 任意 |  |
| `ml.parts.N.price.columns` | 売れ行きの予測に使う列はどれですか (値段の列の他) | 列の名前の並び | 必須 |  |
| `ml.parts.N.demand.product` | 商品の id の列はどれですか | 列の名前 | 必須 |  |
| `ml.parts.N.demand.date` | 日付の列はどれですか | 列の名前 | 必須 |  |
| `ml.parts.N.demand.units` | 日ごとの販売数の列はどれですか | 列の名前 | 必須 |  |
| `ml.parts.N.demand.stock` | 在庫の数の列はどれですか (あれば) | 列の名前 | 任意 |  |
| `ml.parts.N.demand.id` | 行の id の列はどれですか (あれば) | 列の名前 | 任意 |  |
| `ml.parts.N.demand.columns` | 需要の予測に使う商品の特徴の列はどれですか (あれば) | 列の名前の並び | 任意 |  |
| `ml.parts.N.demand.horizon` | 何日先までの需要の合計を予測しますか (予測期間の日数) | 数 | 任意 |  |
| `ml.parts.N.demand.levels` | 学ぶ分位点の水準は何ですか | 数の並び | 任意 |  |
| `ml.parts.N.task` | どの種類の問題ですか | 選べる値の 1 つ | 必須 | `classification` (分類), `regression` (回帰), `forecasting` (時系列の予測) |
| `ml.parts.N.target.steps` | 1 度に何歩分の行動をまとめて出しますか | 数 | 任意 |  |
| `ml.parts.N.frames` | 続けて撮った写真を何枚渡しますか | 数 | 任意 |  |
| `ml.parts.N.goal` | 目標の写真にするカメラはどれですか | 列の名前 | 任意 |  |
| `ml.parts.N.past` | 前の状態を何行分渡しますか | 数 | 任意 |  |
| `ml.parts.N.target.column` | 目的変数はどれですか | 列の名前 | 必須 |  |
| `ml.parts.N.target.extra` | 目的変数の他にも、まとめて予測する列はありますか | 列の名前の並び | 任意 |  |
| `ml.parts.N.target.frame` | 座標はどの座標系で書かれていますか | 選べる値の 1 つ | 必須 | `pixel` (画像の画素の座標), `normalized` (画像の幅と高さで割った 0 から 1 の座標), `robot` (ロボットの座標), `pointcloud` (入力の点群の座標) |
| `ml.parts.N.group_column` | 同じ相手の行をまとめる列はどれですか (分割をまたがせない) | 列の名前 | 任意 |  |
| `ml.parts.N.positive` | 陽性クラスはどれですか (2 クラスの分類で行動を決める場合) / 陽性クラスはどれですか (2 クラスの分類の場合) | 文 | 任意 |  |
| `ml.parts.N.time_column` | 時刻の列はどれですか | 列の名前 | 必須 |  |
| `ml.parts.N.split_time_column` | 時刻の順で分けて確かめるなら、その時刻の列はどれですか | 列の名前 | 任意 |  |
| `ml.parts.N.series_by` | 系列を分ける列はどれですか (複数の系列が並ぶ場合) | 列の名前の並び | 任意 |  |
| `ml.parts.N.available_lag` | 決める時点 (4 の「いつ決めますか」) で、目的の値は何期前の分まで分かっていますか / 予測の時点で、目的の値は何期前の分まで分かっていますか | 数 | 必須 |  |
| `ml.parts.N.horizon` | 何期先を予測しますか | 数 | 必須 |  |
| `ml.parts.N.horizon_mode` | N 期先だけを当てますか、1〜N 期先を全て当てますか | 選べる値の 1 つ | 任意 | `point` (N 期先だけを当てる), `range` (1〜N 期先を全て当てる) |
| `ml.parts.N.compose.names` | 式で使うものは何ですか | 文 | 必須 |  |
| `ml.parts.N.compose.terms` | 小さくするものと、守る条件は何ですか | 文 | 必須 |  |
| `ml.parts.N.compose.measures` | 結果の確認に使う値は何ですか | 文 | 任意 |  |
| `ml.parts.N.compose.uses` | 学習の後に使う値は何ですか | 文 | 任意 |  |
| `ml.parts.N.compose.together` | どの列の値が同じ件を、まとめて分けますか (分割をまたがせない) | 列の名前 | 任意 |  |
| `ml.parts.N.baseline` | 機械学習を使わない比べる相手は何ですか / 比べる相手は何ですか | 文 | 必須 |  |
| `ml.parts.N.consumer` | 出力を誰が (何が) 使いますか | 選べる値の 1 つ | 任意 | `human` (人が見て決める), `rule` (決まりで自動に決める), `system` (下流の仕組みに渡す), `model` (下流の機械学習に渡す), `deliver` (そのまま届ける) |
| `ml.parts.N.downstream` | 下流は何で、出力に何を求めますか | 文 | 任意 |  |
| `ml.parts.N.type` | この段に近い型はどれですか | 選べる値の 1 つ | 任意 | `forecasting` (時系列予測), `classification` (クラス分類), `uplift` (アップリフトモデリング), `manual` (どれにも近くない) |
| `ml.parts.N.id` | この段の名前は何ですか | 文 | 必須 |  |
| `ml.parts.N.from` | 前の段の出力のどれを、この段の入力に使いますか | part, output, column の組の並び (見本を参照) | 必須 |  |
| `ml.parts.N.uses` | ほかの段から何を受け取りますか | part, gives, how の組の並び (gives は選べる値の 1 つ. how は使い方の文で, 省ける) | 任意 | `output` (出した答え), `representation` (表現), `model` (学習済みのモデル), `data` (作ったデータ), `judge` (評価器や報酬), `environment` (環境やシミュレータ) |

### 6 の節: 予測の時点で使える情報

| キー | 問い | 書き方 | 必須 | 選べる値 |
| --- | --- | --- | --- | --- |
| `information.text_column` | 入力の文の列はどれですか | 列の名前 | 必須 |  |
| `information.known` | 予測の時点で分かっている列はどれですか | 列の名前の並び | 必須 |  |
| `information.unknown` | 予測の時点では分からない列はどれですか | 列の名前の並び | 任意 |  |
| `information.forbidden` | 分かっていても使ってはいけない列はどれですか | 列の名前の並び | 任意 |  |

### 7 の節: 損得と制約

| キー | 問い | 書き方 | 必須 | 選べる値 |
| --- | --- | --- | --- | --- |
| `action.decision` | 行動の損得と制約は何ですか / 値段や発注の数を決めるのに必要な数値は何ですか | type に選べる値の 1 つと, 型ごとの欄 | 必須 | `quantity` (量を決める), `select` (対象を選ぶ), `triage` (振り分ける), `move` (位置を決めて動かす), `none` (意思決定しない), `treat` (効果の上位から配る), `price` (利益が最も大きい値段を選ぶ), `order` (損の比で発注の数を決める) |
| `action.terms.action` | 決めた行動を、どう言い表しますか | 文 | 任意 |  |
| `action.terms.unit` | 行動の対象を、何で数えますか | 文 | 任意 |  |
| `action.terms.loss_unit` | 損得の値は、何の単位ですか / 足りないときの損と余ったときの損の単位は何ですか | 文 | 任意 |  |
| `ml.parts.N.anomaly.capacity` | 回せる件数の上限 (人が 1 回に確認する件数) はいくつですか (ガードレール指標) / 異常スコアの高い順に、何件を取り出しますか (Precision@K の K) | 数 | 必須 |  |
| `action.current` | 今のやり方をデータでどう書きますか | type に選べる値の 1 つと, periods か column | 任意 | `lag` (k 期前と同じ), `mean` (直前の k 期の平均), `column` (今のやり方の値の列) |
| `issue.guard.counted` | ガードレール指標は、バックテストで数えられる量のどれに当たりますか | 選べる値の 1 つ | 任意 | `shortage_rate` (足りなかった行の割合), `shortage` (足りなかった量の合計), `surplus` (余った量の合計), `selected` (選んだ件数), `selected_cost` (選んだ行の費用の合計), `selected_hit_rate` (選んだ行のうち当たりの割合), `routed` (回した件数), `missed` (見逃した件数), `false_alarms` (空振りの件数), `none` (指さない) |
| `action.basis` | 損得の値の根拠は何ですか | 文 | 任意 |  |
| `ml.constraints` | 機械学習の仕組みが守る制約は何ですか | 文の並び | 任意 |  |
| `ml.assumptions` | 置いている仮定と、難しいと分かっている所はありますか | 文の並び | 任意 |  |
| `ml.gpu` | GPU (CUDA) が必要ですか | true か false | 任意 | `true` (はい), `false` (いいえ) |
| `ml.parts.N.safety` | 安全のために、何を守りますか | 文の並び | 任意 |  |
| `ml.parts.N.policy.action_limits` | 行動の範囲はどこまでですか (安全上の制約) | 文 | 必須 |  |
| `ml.parts.N.policy.stop` | 何がどの範囲を外れたら、その場で方策の出力を止めますか (止める条件) | 文 | 必須 |  |
| `ml.parts.N.policy.fallback` | 外れたときは、どうしますか | 選べる値の 1 つ | 必須 | `stop` (止める), `handover` (元の制御に戻す), `action` (決めた行動にする) |
| `ml.parts.N.policy.fallback_action` | その決めた行動は何ですか | 文 | 任意 |  |
| `ml.parts.N.policy.safety_key` | 安全の違反を知らせる信号の名前は何ですか | 文 | 任意 |  |
| `ml.parts.N.current` | この段の予測は、データの上の何と比べますか | type に選べる値の 1 つと, periods か column | 任意 | `lag` (k 期前と同じ), `mean` (直前の k 期の平均), `column` (今のやり方の値の列) |
| `action.part` | 最終の答えは、どの段の出力から決めますか / 最終の答えは、どの段の出力ですか | 今の答えで決まる値の 1 つ | 必須 |  |

### 8 の節: 学習で見る指標

| キー | 問い | 書き方 | 必須 | 選べる値 |
| --- | --- | --- | --- | --- |
| `ml.parts.N.checks` | 何が言えれば納得できますか | 選べる値の並び (当てはまるものが無ければ自分の言葉) | 任意 | `truth` (正解と比べる), `downstream` (下流のタスクで測る), `run` (動かして測る), `gap` (既知の最良や下界との差を見る), `rules` (制約や検証器に通るかを見る), `distribution` (生成したものの分布を見る), `calibration` (不確かさが正しいかを見る), `adherence` (指示や入力にどれだけ合うかを見る), `people` (人が評価する), `cost` (質と費用の引き換えを見る), `stress` (条件をずらして見る), `retention` (前に出来たことが落ちないかを見る), `trial` (使った場合と使わない場合を比べる), `trust` (測り方や正解そのものが信用できるかを見る) |
| `ml.parts.N.truth` | 比べられる正解はありますか | 選べる値の 1 つ | 任意 | `solid` (信用できる正解がある), `weak` (あるが、足りないか怪しい), `none` (無い) |
| `ml.parts.N.held` | 学習に使わずに、何を隠して確かめますか | 選べる値の並び (当てはまるものが無ければ自分の言葉) | 任意 | `items` (一部のサンプル), `time` (時期), `place` (場所), `subject` (人や個体), `kind` (種類や対象), `environment` (環境) |
| `ml.parts.N.evaluation.metric` | 最も良いモデルを何で選びますか | 選べる値の 1 つ | 必須 | `accuracy`, `loss` (cross-entropy loss), `mae`, `rmse`, `reward` (報酬), `si_sdr` (SI-SDR), `iou`, `chamfer` (Chamfer 距離), `cer`, `segment_error` (区間の誤り率), `bleu`, `chrf`, `pass_rate` (要件を満たした割合), `miou`, `map`, `position_error` (平均位置誤差), `within_tolerance` (許容範囲に入った割合), `success_rate` (成功率), `fid`, `column_distance` (作った表と本物の表の列ごとの分布の近さ), `average_precision` (PR-AUC), `precision_at_k` (Precision@K), `recall_at_k` (Recall@K), `ndcg`, `silhouette` (シルエット係数), `qini` (Qini 係数), `other` (その他) |
| `ml.parts.N.evaluation.name` | その指標の名前は何ですか | 文 | 必須 |  |
| `ml.parts.N.evaluation.better` | その指標は小さいほど良いですか、大きいほど良いですか | 選べる値の 1 つ | 必須 | `lower` (小さいほど良い), `higher` (大きいほど良い) |
| `ml.parts.N.evaluation.tolerance` | 成功とみなすずれの上限はいくつですか | 数 | 必須 |  |
| `ml.parts.N.uplift.k` | 評価で見る上位の割合 K はいくつですか (0 より大きく 1 以下) | 数 | 必須 |  |
| `ml.parts.N.evaluation.current` | 今のやり方 (人の目視や今の仕組み) で、この指標はいくつですか (分かれば) | 数 | 任意 |  |

### 9 の節: 成功の基準

| キー | 問い | 書き方 | 必須 | 選べる値 |
| --- | --- | --- | --- | --- |
| `verification.success` | どうなれば成功ですか | 文 | 必須 |  |

### 10 の節: 使い始めた後

| キー | 問い | 書き方 | 必須 | 選べる値 |
| --- | --- | --- | --- | --- |
| `ml.upkeep` | 使い始めた後は、どう保ちますか | 選べる値の並び (当てはまるものが無ければ自分の言葉) | 任意 | `watch` (ずれや故障を監視する), `late_truth` (遅れて届く正解で確認する), `handover` (自信が無いときは人に引き渡す), `update` (モデルを差し替える条件を決めておく), `relearn` (定期的に再学習する), `once` (使い続けない) |
| `ml.parts.N.policy.approver` | 方策を使ってよいかと、安全上の制約の範囲は誰が決めますか | 文 | 必須 |  |

<!-- 表の終わり -->
