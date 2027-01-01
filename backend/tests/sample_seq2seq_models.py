"""
E2E テストの翻訳と画像の説明文で使う, 小さな文を出すモデルを手元のキャッシュに
置くスクリプト

学習済みのモデルを微調整して文を出す通しを, ネットワークに出ずに流すため. 翻訳は
勧める同梱の例 pretrained_text_to_text (Helsinki-NLP/opus-mt-ja-en) と同じ
Marian, 画像の説明文は pretrained_image_to_text
(nlpconnect/vit-gpt2-image-captioning) と同じ ViT と GPT-2 の組で, どちらも
層を 1 つにして小さくする. 翻訳の tokenizer は sentencepiece を使わず, 1 文字
1 語の語彙を tokenizers で作る (英小文字と sample_data.py の元の文のかなを
持つ. 本物の MarianTokenizer と違い, 元の文と訳で語彙を分けない). 画像の説明文の tokenizer は GPT-2 と同じく 1 バイト 1 語で, 始まりと
終わりに同じ番号を使い, 詰め物の語を持たない. sample_audio_model.py と同じく Hugging Face の
キャッシュの形で置く. e2e/serve.sh が起動の前に流す. transformers が無い環境
では何もしない (通しはテストの側で飛ばす)
"""

import argparse
import importlib
import importlib.util
from pathlib import Path
from typing import Any

from sample_audio_model import snapshot_dir
from sample_data import SENTENCE_PAIRS

# 置くモデルの名前 (e2e の journey-translate.spec.ts と journey-caption.spec.ts
# がデータの分析の段階で書く)
TRANSLATE_MODEL = "ml-studio-e2e/tiny-marian"
CAPTION_MODEL = "ml-studio-e2e/tiny-vit-gpt2"

# 翻訳の tokenizer の語彙の並び. opus-mt と同じく終わりが 0, 分からない語が
# 1 で, 詰め物を最後に置く. 間は語の区切りの印, 英小文字, 元の文のかなの順
# (e2e の journey-translate.spec.ts が, 正解の英語の文の番号をこの並びで
# 求める)
TRANSLATE_HEAD = ["</s>", "<unk>", "▁", *"abcdefghijklmnopqrstuvwxyz"]

# 画像の大きさ (画像の前処理器がこの大きさにそろえる)
IMAGE_SIZE = 32


def place_translate(
    cache: Path, torch: Any, transformers: Any, tokenizers: Any
) -> None:
    """
    小さな Marian と 1 文字 1 語の tokenizer をキャッシュに置く関数

    Parameters
    ----------
    cache: Path
        キャッシュの hub のディレクトリ
    torch: Any
        torch のモジュール
    transformers: Any
        transformers のモジュール
    tokenizers: Any
        tokenizers のモジュール

    Returns
    ----------
    None
    """
    path = snapshot_dir(cache, TRANSLATE_MODEL)

    # 文の後ろに終わりの番号を付ける (Marian の tokenizer と同じ)
    kana = sorted({char for source, _ in SENTENCE_PAIRS for char in source})
    vocab = {token: number for number, token in enumerate(TRANSLATE_HEAD)}
    for char in [*kana, "<pad>"]:
        vocab.setdefault(char, len(vocab))
    tokenizer = tokenizers.Tokenizer(
        tokenizers.models.WordLevel(vocab=vocab, unk_token="<unk>")
    )
    tokenizer.pre_tokenizer = tokenizers.pre_tokenizers.Sequence(
        [
            tokenizers.pre_tokenizers.Metaspace(),
            tokenizers.pre_tokenizers.Split("", "isolated"),
        ]
    )
    tokenizer.decoder = tokenizers.decoders.Metaspace()
    tokenizer.post_processor = tokenizers.processors.TemplateProcessing(
        single="$A </s>", special_tokens=[("</s>", vocab["</s>"])]
    )
    fast = transformers.PreTrainedTokenizerFast(
        tokenizer_object=tokenizer,
        pad_token="<pad>",
        eos_token="</s>",
        unk_token="<unk>",
    )
    fast.save_pretrained(path)

    # 始まりは詰め物の番号 (Marian と同じ). 位置の数は opus-mt と同じ 512
    # (レシピの並びの長さ 128 が入るように). 重みは種を固定した乱数
    torch.manual_seed(0)
    config = transformers.MarianConfig(
        vocab_size=len(fast),
        d_model=16,
        encoder_layers=1,
        decoder_layers=1,
        encoder_attention_heads=2,
        decoder_attention_heads=2,
        encoder_ffn_dim=32,
        decoder_ffn_dim=32,
        max_position_embeddings=512,
        pad_token_id=vocab["<pad>"],
        eos_token_id=0,
        decoder_start_token_id=vocab["<pad>"],
        forced_eos_token_id=0,
    )
    transformers.MarianMTModel(config).save_pretrained(path)


def place_caption(
    cache: Path, torch: Any, transformers: Any, tokenizers: Any
) -> None:
    """
    小さな ViT と GPT-2 の組と, 画像の前処理器と tokenizer をキャッシュに置く
    関数

    Parameters
    ----------
    cache: Path
        キャッシュの hub のディレクトリ
    torch: Any
        torch のモジュール
    transformers: Any
        transformers のモジュール
    tokenizers: Any
        tokenizers のモジュール

    Returns
    ----------
    None
    """
    convert: Any = importlib.import_module(
        "transformers.convert_slow_tokenizer"
    )
    path = snapshot_dir(cache, CAPTION_MODEL)

    # 1 バイト 1 語の語彙. 番号 0 が <|endoftext|> で, 始まりと終わりを
    # 兼ね, 詰め物の語は持たない (GPT-2 と同じ. ML-EDA が終わりの番号で
    # 詰める). 見える ASCII の文字は文字の番号から 32 を引いた番号になる
    # (e2e の journey-caption.spec.ts がこの並びで正解の番号を求める)
    vocab = {"<|endoftext|>": 0}
    for char in convert.bytes_to_unicode().values():
        vocab.setdefault(char, len(vocab))
    tokenizer = tokenizers.Tokenizer(
        tokenizers.models.BPE(vocab=vocab, merges=[])
    )
    tokenizer.pre_tokenizer = tokenizers.pre_tokenizers.ByteLevel(
        add_prefix_space=False
    )
    tokenizer.decoder = tokenizers.decoders.ByteLevel()
    fast = transformers.GPT2TokenizerFast(
        tokenizer_object=tokenizer,
        bos_token="<|endoftext|>",
        eos_token="<|endoftext|>",
        unk_token="<|endoftext|>",
    )
    fast.save_pretrained(path)
    transformers.ViTImageProcessor(
        size={"height": IMAGE_SIZE, "width": IMAGE_SIZE},
        do_resize=True,
        do_normalize=True,
        image_mean=[0.5] * 3,
        image_std=[0.5] * 3,
    ).save_pretrained(path)

    # 位置の数は GPT-2 より小さい 512 (レシピの並びの長さ 128 が入れば
    # よい). 重みは種を固定した乱数
    torch.manual_seed(0)
    encoder = transformers.ViTConfig(
        hidden_size=16,
        num_hidden_layers=1,
        num_attention_heads=2,
        intermediate_size=32,
        image_size=IMAGE_SIZE,
        patch_size=8,
    )
    decoder = transformers.GPT2Config(
        vocab_size=len(fast),
        n_embd=16,
        n_layer=1,
        n_head=2,
        n_positions=512,
        bos_token_id=0,
        eos_token_id=0,
        add_cross_attention=True,
        is_decoder=True,
    )
    config = (
        transformers.VisionEncoderDecoderConfig.from_encoder_decoder_configs(
            encoder, decoder
        )
    )
    config.decoder_start_token_id = 0
    config.pad_token_id = 0
    config.eos_token_id = 0
    transformers.VisionEncoderDecoderModel(config=config).save_pretrained(path)


def main() -> None:
    """
    小さな翻訳のモデルと画像の説明文のモデルをキャッシュに置く関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    parser = argparse.ArgumentParser(prog="sample_seq2seq_models")
    parser.add_argument(
        "cache",
        type=Path,
        help="Hugging Face のキャッシュの hub のディレクトリ",
    )
    cache = parser.parse_args().cache.expanduser().resolve()
    if importlib.util.find_spec("transformers") is None:
        print("transformers が無いので, 文を出すモデルを置きません")
        return

    # transformers は任意の依存なので, 型を検査しない形で読み込む (入って
    # いない CI の環境でも mypy を通すため)
    torch: Any = importlib.import_module("torch")
    transformers: Any = importlib.import_module("transformers")
    tokenizers: Any = importlib.import_module("tokenizers")
    place_translate(cache, torch, transformers, tokenizers)
    place_caption(cache, torch, transformers, tokenizers)
    print(f"文を出すモデルを置きました: {TRANSLATE_MODEL}, {CAPTION_MODEL}")


if __name__ == "__main__":
    main()
