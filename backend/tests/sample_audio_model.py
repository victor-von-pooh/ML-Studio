"""
E2E テストの音声の分類, 文字起こし, 時間の区間, 層ごとの測定で使う, 小さな
Whisper と小さな wav2vec2 を手元のキャッシュに置くスクリプト

学習済みの音声モデルを微調整する通しを, ネットワークに出ずに流すため. 隠れ層の
大きさと入力の形は openai/whisper-tiny と同じにし (勧める同梱の例
pretrained_audio_classifier の頭の幅 384 にそろえるため), 層の数を減らす.
文字起こしの通しは正解の文を tokenizer で番号にし, 文を出す頭も使うので,
1 バイト 1 語の語彙の tokenizer と, 頭のある Whisper を置く (ML-Quest の
tests/test_text_assembly.py の save_tiny_whisper と同じ作り方).
CTC で文字起こしをする通しには, 1 文字 1 語の語彙の Wav2Vec2ForCTC を置く
(勧める同梱の例 pretrained_speech_to_text_ctc の
facebook/wav2vec2-base-960h と同じ作り. 層を減らして小さくする).
時間の区間の通しには, 頭の無い Wav2Vec2Model を置く (勧める同梱の例
pretrained_audio_segments の facebook/wav2vec2-base と同じ作りで, 隠れ層の
大きさを例の頭の幅 768 にそろえ, 層を減らす). 層ごとに測る通しも, このモデル
の層を測る.
Hugging Face のキャッシュの形 (models--<名前>/snapshots/<ハッシュ>, refs/main)
で置くので, ネットワークに出ない設定 (HF_HUB_OFFLINE) でも名前で読め,
ML-EDA がリビジョンをハッシュに固定できる. e2e/serve.sh が起動の前に流す.
transformers が無い環境では何もしない (音声の通しはテストの側で飛ばす)
"""

import argparse
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
from typing import Any

# 置くモデルの名前 (e2e の journey-audio.spec.ts と journey-speech.spec.ts が
# データの分析の段階で書く)
MODEL_NAME = "ml-studio-e2e/tiny-whisper"

# CTC の小さな wav2vec2 の名前 (e2e の journey-speech-ctc.spec.ts がデータの
# 分析の段階で書く)
CTC_MODEL_NAME = "ml-studio-e2e/tiny-wav2vec2-ctc"

# 頭の無い小さな wav2vec2 の名前 (e2e の journey-segments.spec.ts がデータの
# 分析の段階で書き, journey-layers.spec.ts がキャッシュから写して層を測る)
BASE_MODEL_NAME = "ml-studio-e2e/tiny-wav2vec2"

# CTC の tokenizer の語彙の並び. wav2vec2-base-960h と同じく, 詰め物 (CTC の
# 空白を兼ねる) が 0, 始まりと終わりと分からない語が 1 から 3, 語の区切りの
# 印 | が 4 で, その後に文字が並ぶ. 文字は英小文字とアポストロフィ (本物は
# 大文字だが, E2E の正解の文 low と high が小文字なので小文字にする. e2e の
# journey-speech-ctc.spec.ts が, 正解の文の番号をこの並びで求める)
CTC_VOCAB = [
    "<pad>",
    "<s>",
    "</s>",
    "<unk>",
    "|",
    *"abcdefghijklmnopqrstuvwxyz",
    "'",
]

# tokenizer の特別な番号 (Whisper と同じ並び. 言語は 2 つだけ)
SPECIALS = [
    "<|endoftext|>",
    "<|startoftranscript|>",
    "<|en|>",
    "<|ja|>",
    "<|translate|>",
    "<|transcribe|>",
    "<|startoflm|>",
    "<|startofprev|>",
    "<|nocaptions|>",
    "<|notimestamps|>",
]


def snapshot_dir(cache: Path, name: str) -> Path:
    """
    Hugging Face のキャッシュの中の, モデルのスナップショットの場所を作る
    関数

    Parameters
    ----------
    cache: Path
        キャッシュの hub のディレクトリ
    name: str
        モデルの名前 (<持ち主>/<名前>)

    Returns
    ----------
    path: Path
        snapshots/<ハッシュ> のディレクトリ (refs/main にハッシュを書く)
    """
    # ハッシュは名前から決める (起動のたびに同じリビジョンになるため)
    revision = hashlib.sha1(name.encode("utf-8")).hexdigest()
    repo = cache / ("models--" + name.replace("/", "--"))
    (repo / "refs").mkdir(parents=True, exist_ok=True)
    (repo / "refs" / "main").write_text(revision, encoding="utf-8")
    path = repo / "snapshots" / revision
    path.mkdir(parents=True, exist_ok=True)

    return path


def place_ctc(cache: Path, torch: Any, transformers: Any) -> None:
    """
    小さな Wav2Vec2ForCTC と, 1 文字 1 語の tokenizer と, 波形の feature
    extractor をキャッシュに置く関数

    Parameters
    ----------
    cache: Path
        キャッシュの hub のディレクトリ
    torch: Any
        torch のモジュール
    transformers: Any
        transformers のモジュール

    Returns
    ----------
    None
    """
    path = snapshot_dir(cache, CTC_MODEL_NAME)

    # tokenizer は語彙のファイル (vocab.json) から作る. 文の空白は語の区切りの
    # 印 | になる
    vocab = path / "vocab.json"
    vocab.write_text(
        json.dumps({token: number for number, token in enumerate(CTC_VOCAB)}),
        encoding="utf-8",
    )
    tokenizer = transformers.Wav2Vec2CTCTokenizer(
        str(vocab),
        unk_token="<unk>",
        pad_token="<pad>",
        word_delimiter_token="|",
    )
    tokenizer.save_pretrained(path)

    # 16 kHz の波形をそのまま受け, 注意のマスクを返さない (wav2vec2-base-960h
    # と同じ. ML-EDA の特徴の抽出は秒数で長さをそろえる)
    transformers.Wav2Vec2FeatureExtractor(
        feature_size=1,
        sampling_rate=16000,
        padding_value=0.0,
        do_normalize=True,
        return_attention_mask=False,
    ).save_pretrained(path)

    # 畳み込みの刻みと窓は wav2vec2-base と同じで (16 kHz の 1 秒が 49 の
    # 刻みになる), 幅と層を減らして小さくする. 位置は畳み込みで表すので, 並びの長さの上限は無い. 語彙は
    # tokenizer と同じ数で, 詰め物の番号が CTC の空白. 保存した設定の
    # architectures は Wav2Vec2ForCTC になる (ML-EDA が戻し方を ctc にする).
    # 重みは種を固定した乱数
    torch.manual_seed(0)
    config = transformers.Wav2Vec2Config(
        hidden_size=32,
        num_hidden_layers=1,
        num_attention_heads=2,
        intermediate_size=64,
        conv_dim=(16,) * 7,
        num_conv_pos_embeddings=16,
        num_conv_pos_embedding_groups=4,
        vocab_size=len(tokenizer),
        pad_token_id=tokenizer.pad_token_id,
        bos_token_id=tokenizer.bos_token_id,
        eos_token_id=tokenizer.eos_token_id,
    )
    transformers.Wav2Vec2ForCTC(config).save_pretrained(path)


def place_base(cache: Path, torch: Any, transformers: Any) -> None:
    """
    頭の無い小さな Wav2Vec2Model と, 波形の feature extractor をキャッシュに
    置く関数

    Parameters
    ----------
    cache: Path
        キャッシュの hub のディレクトリ
    torch: Any
        torch のモジュール
    transformers: Any
        transformers のモジュール

    Returns
    ----------
    None
    """
    path = snapshot_dir(cache, BASE_MODEL_NAME)

    # 16 kHz の波形をそのまま受け, 注意のマスクを返さない (wav2vec2-base と
    # 同じ. ML-EDA の特徴の抽出は秒数で長さをそろえる)
    transformers.Wav2Vec2FeatureExtractor(
        feature_size=1,
        sampling_rate=16000,
        padding_value=0.0,
        do_normalize=True,
        return_attention_mask=False,
    ).save_pretrained(path)

    # 畳み込みの刻みと窓は wav2vec2-base と同じで (16 kHz の 1 秒が 49 の
    # 刻みになる), 畳み込みの幅と層を減らす. 隠れ層は, 勧める同梱の例の
    # 正規化と頭が受ける wav2vec2-base の 768 のままにする (違うと, 入力と
    # 出力を作っても正規化と頭の幅が合わない). 保存した設定の
    # architectures は Wav2Vec2Model になる. 重みは種を固定した乱数
    torch.manual_seed(0)
    config = transformers.Wav2Vec2Config(
        hidden_size=768,
        num_hidden_layers=1,
        num_attention_heads=2,
        intermediate_size=64,
        conv_dim=(16,) * 7,
        num_conv_pos_embeddings=16,
        num_conv_pos_embedding_groups=16,
    )
    transformers.Wav2Vec2Model(config).save_pretrained(path)


def main() -> None:
    """
    小さな Whisper と小さな wav2vec2 を, tokenizer と feature extractor と
    一緒にキャッシュに置く関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    parser = argparse.ArgumentParser(prog="sample_audio_model")
    parser.add_argument(
        "cache",
        type=Path,
        help="Hugging Face のキャッシュの hub のディレクトリ",
    )
    cache = parser.parse_args().cache.expanduser().resolve()
    if importlib.util.find_spec("transformers") is None:
        print("transformers が無いので, 音声のモデルを置きません")
        return

    # transformers は任意の依存なので, 型を検査しない形で読み込む (入って
    # いない CI の環境でも mypy を通すため)
    torch: Any = importlib.import_module("torch")
    transformers: Any = importlib.import_module("transformers")
    convert: Any = importlib.import_module(
        "transformers.convert_slow_tokenizer"
    )
    path = snapshot_dir(cache, MODEL_NAME)

    # バイトごとの 256 語と特別な番号の tokenizer. 始まりは英語の書き起こし
    chars = list(convert.bytes_to_unicode().values())
    tokenizer = transformers.WhisperTokenizer(
        vocab={char: number for number, char in enumerate(chars)},
        merges=[],
        pad_token="<|endoftext|>",
    )
    tokenizer.add_special_tokens({"additional_special_tokens": SPECIALS})
    tokenizer.set_prefix_tokens(language="english", task="transcribe")
    tokenizer.save_pretrained(path)

    # 隠れ層 384, メルの数 80, フレームの数 3000, 文の長さの上限 448 は
    # whisper-tiny と同じ. 層は 1 つずつにして小さくする. 語彙は tokenizer と
    # 同じ数で, 特別な番号は tokenizer の番号. 重みは種を固定した乱数
    end = int(tokenizer.convert_tokens_to_ids("<|endoftext|>"))
    start = int(tokenizer.convert_tokens_to_ids("<|startoftranscript|>"))
    torch.manual_seed(0)
    config = transformers.WhisperConfig(
        d_model=384,
        encoder_layers=1,
        decoder_layers=1,
        encoder_attention_heads=2,
        decoder_attention_heads=2,
        encoder_ffn_dim=64,
        decoder_ffn_dim=64,
        num_mel_bins=80,
        max_source_positions=1500,
        vocab_size=len(tokenizer),
        max_target_positions=448,
        pad_token_id=end,
        bos_token_id=end,
        eos_token_id=end,
        decoder_start_token_id=start,
        suppress_tokens=[],
        begin_suppress_tokens=[end],
    )
    transformers.WhisperForConditionalGeneration(config).save_pretrained(path)
    transformers.WhisperFeatureExtractor().save_pretrained(path)
    place_ctc(cache, torch, transformers)
    place_base(cache, torch, transformers)
    print(
        "音声のモデルを置きました: "
        f"{MODEL_NAME}, {CTC_MODEL_NAME}, {BASE_MODEL_NAME}"
    )


if __name__ == "__main__":
    main()
