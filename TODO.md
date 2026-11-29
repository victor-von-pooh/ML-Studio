# TODO

このリポジトリでまだやっていないことを, 優先度の順に並べる. 終えたら消す.
優先度: 高・中・低は相対で, 項目があるかぎり高と中を空にしない. 高 = 今の節目「スマホから使える」に要るものと, リポジトリの間の食い違い. 中 = 高の次に進めるもの. 低 = 残り (まだ扱っていない型を足す作業もここに置く). 条件待ち = 実例か利用者の判断か上流の版が要る.

## 優先度 高

### スマホ用の API の読む経路
- 何を: `GET /problems`, `GET /problems/{problem}/training`, `GET /jobs/{job}/curve`, `GET /problems/{problem}/results`, `GET /problems/{problem}/photo-bundles` を, 段階の API を ASGI で中から呼んで作る (11 の節の「経路」「ジョブの状態」「曲線の形」「中身の集め方」)
- なぜ: ML-Mobile の問題の一覧と進み, 学習の進み具合, 結果の要約の画面のため
- 終わりの条件: README と GUIDE に ML-Mobile で QR コードを読んでつなぐ手順と見られる物がある (ML-Mobile が QR コードを読めるようになってから). 経路ごとの形, 識別子の形の確かめ (404), ジョブの状態が `JobInfo` の `state` の写しであること, 問題の一式が `problem_id` か `problem_ids` で絞られること, 段階の誤りの文を載せないこと, 呼ぶ段階の経路が表の物だけであることをテストが確かめる
- つながり: ジョブの状態と残りの秒と問題の識別子は 9 の節の R19 (ML-Dashboard の main にあり, 殻の ML-Dashboard の submodule を上げてから使う). 結果の要約 `brief` と写真を受け付ける一式の印 `accepts_photo` は R20 (ML-Provide の main にあり, 殻の ML-Provide の submodule を上げてから使う)

### スマホ用の API の写真の推論
- 何を: `POST /bundles/{bundle}/photo` を作る (11 の節の「写真」. 量と種類と画素の確かめ, 一時の置き場への書き込みと消し方). 殻の依存に `python-multipart` を足す
- なぜ: ML-Mobile の写真で推論の画面のため
- 終わりの条件: 10 MiB を超える体 (`chunked` も) で 413, 中身が JPEG と PNG でなければ 415, 画素の上限で 400 になり, 推論の段階が `top_classes` を `null` で返すと 400 になり, 推論の後に一時の写真が残らず, 送ったファイル名が段階に渡らず, 応答に一時の置き場の場所が出ないことをテストが確かめる
- つながり: 写真を受け付ける一式の印 `accepts_photo` と `top_classes` は 9 の節の R20 (`top_classes` は ML-Provide に入ってから, 殻の submodule を上げて使う)

### スマホ用の API の知らせ
- 何を: `GET /events?since=` を作る (11 の節の「知らせ」)
- なぜ: ML-Mobile の学習の終わりの知らせの画面のため
- 終わりの条件: `since` の形の誤りで 400 になり, 続けて呼んだときに同じジョブを 2 度返さず, 読む間に終わったジョブを落とさないことをテストが確かめる
- つながり: スマホ用の API の読む経路のジョブの状態の写し方を使う

## 優先度 中

### 時系列の予測を殻で本物のブラウザの操作で通す
- 何を: 時系列の予測を, 問題の設定から推論まで, 表の予測の journey と同じ作りの e2e で通す. 推論は学習に使ったデータセットのテスト用の分割を選ぶ道で通る
- なぜ: 節目の 3 つの型の次に, 殻の e2e が通す型を広げるため
- 終わりの条件: 時系列の予測の e2e が通り, 通しで見つけた迷う所が各リポジトリの TODO.md に残っていない
- つながり: 表の予測の journey (frontend/e2e/journey.spec.ts) と同じ作り. ML-Quest に時系列の見本の問題が無いので, 見本が入ってから

## 優先度 低

無し

## 条件待ち

### Linux の殻で torchaudio の部品を使えるようにする
- 何を: Linux で `make extras EXTRAS=torchaudio` (と `all`) を足して torchaudio の部品が使えるかを確かめ, 要るなら殻の lock の torch の版を合わせる. docs/DESIGN.md の 6 と 8 の節, README, docs/GUIDE.md の Linux の断りを消す (torch 2.15 と torchaudio 2.11 の上流の版のずれで, Linux では torchaudio を読み込めない)
- 待っているもの: 上流が殻の torch (2.15) に合う torchaudio を出すこと (今は PyPI にも CPU の index にも無く, 2.11 までしか無い)
