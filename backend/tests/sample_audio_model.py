"""
E2E テストの音声の分類で使う, 小さな Whisper を手元のキャッシュに置く
スクリプト

既製の音声モデルを微調整する通しを, ネットワークに出ずに流すため. 隠れ層の
大きさと入力の形は openai/whisper-tiny と同じにし (勧める同梱の例
pretrained_audio_classifier の頭の幅 384 にそろえるため), 層の数を減らす.
Hugging Face のキャッシュの形 (models--<名前>/snapshots/<ハッシュ>, refs/main)
で置くので, ネットワークに出ない設定 (HF_HUB_OFFLINE) でも名前で読め,
ML-EDA がリビジョンをハッシュに固定できる. e2e/serve.sh が起動の前に流す.
transformers が無い環境では何もしない (音声の通しはテストの側で飛ばす)
"""

import argparse
import hashlib
import importlib
import importlib.util
from pathlib import Path
from typing import Any

# 置くモデルの名前 (e2e の journey-audio.spec.ts がデータの分析の段階で書く)
MODEL_NAME = "ml-studio-e2e/tiny-whisper"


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


def main() -> None:
    """
    小さな Whisper と feature extractor をキャッシュに置く関数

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
        print("transformers が無いので, 音声の分類のモデルを置きません")
        return

    # transformers は任意の依存なので, 型を検査しない形で読み込む (入って
    # いない CI の環境でも mypy を通すため)
    torch: Any = importlib.import_module("torch")
    transformers: Any = importlib.import_module("transformers")

    # 隠れ層 384, メルの数 80, フレームの数 3000 は whisper-tiny と同じ. 層は
    # 1 つずつにして小さくする. 重みは種を固定した乱数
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
        vocab_size=100,
        max_target_positions=8,
        pad_token_id=0,
        bos_token_id=1,
        eos_token_id=2,
        decoder_start_token_id=1,
    )
    path = snapshot_dir(cache, MODEL_NAME)
    transformers.WhisperModel(config).save_pretrained(path)
    transformers.WhisperFeatureExtractor().save_pretrained(path)
    print(f"音声の分類のモデルを置きました: {MODEL_NAME}")


if __name__ == "__main__":
    main()
