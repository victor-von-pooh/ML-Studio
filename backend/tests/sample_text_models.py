"""
E2E テストの文の見比べで使う, 小さなモデル 2 つの重みと, 渡す文のデータを書くスク
リプト

学習済みのモデルは sample_seq2seq_models.py がキャッシュに置く小さな Marian を使い, 重
みは種の違う乱数にする (学習はしない. 2 つのモデルが違う文を作ればよい). e2e/serve.sh
が起動の前に流す. transformers が無い環境では何もしない (e2e はテストの側で飛ばす)
"""

import argparse
import importlib
import importlib.util
import json
from pathlib import Path
from typing import Any

import pandas as pd
import yaml
from ml_eda import export_dataset, load_data
from ml_modelcontrol import build_model
from sample_seq2seq_models import TRANSLATE_MODEL

# 渡す文に使う文字と, 学習に使ったことにする件数と, 使っていない件数 (30 組に足りない
# 数でも見比べられることを確かめる)
LETTERS = "abcdefghij"
LEARNED = 40
FRESH = 12

# 入力の文と正解の文の番号の並びの長さ
LENGTH = 10


def write_rows(root: Path) -> Path:
    """
    渡す文と正解の文の表と, 学習に使った行だけの表を書く関数

    Parameters
    ----------
    root: Path
        書くディレクトリ

    Returns
    ----------
    learned: Path
        学習に使った行だけの表 (全ての行の表は rows.csv)
    """
    # 長さを 3〜6 文字に散らす (誤りの割合が全ての件で同じだと, 信頼区間を出せない)
    digits = [
        str(number * 37).zfill(3 + number % 4)
        for number in range(LEARNED + FRESH)
    ]
    texts = ["".join(LETTERS[int(char)] for char in item) for item in digits]
    rows = pd.DataFrame(
        {"text": texts, "reply": [text[::-1] for text in texts]}
    )
    rows.to_csv(root / "rows.csv", index=False)
    learned = root / "learned.csv"
    rows.head(LEARNED).to_csv(learned, index=False)

    return learned


def write_models(root: Path, dataset: Path) -> None:
    """
    モデルの定義と, 種の違う 2 つの重みと, 推論パッケージの作り方を書く関数

    Parameters
    ----------
    root: Path
        書くディレクトリ
    dataset: Path
        学習に使ったことにするデータセット

    Returns
    ----------
    None
    """
    torch: Any = importlib.import_module("torch")
    names = ("input_ids", "attention_mask", "decoder_input_ids")
    spec = {
        "format_version": 1,
        "inputs": {
            name: {"shape": [2, LENGTH], "dtype": "int64"} for name in names
        },
        "nodes": {
            "seq2seq": {
                "unit": "hf.AutoModelForSeq2SeqLM",
                "params": {"model_name": TRANSLATE_MODEL},
                "inputs": {name: name for name in names},
            }
        },
        "outputs": {"logits": "seq2seq:logits"},
    }
    (root / "spec.yaml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    model = build_model(spec, seed=0)
    for seed in (0, 1):
        chance = torch.Generator().manual_seed(seed)
        with torch.no_grad():
            for weight in model.parameters():
                weight.normal_(generator=chance)
        torch.save(model.state_dict(), root / f"weights-{seed}.pt")

    # 文の始まりと終わりの番号は, データセットの正解の文の手順が決めた値
    recipe = yaml.safe_load((dataset / "recipe.yaml").read_text("utf-8"))
    state = recipe["target_steps"][-1]["state"]
    bundle = {
        "spec": str(root / "spec.yaml"),
        "dataset": str(dataset),
        "role": "predict",
        "form": "text",
        "inputs": {
            "input_ids": {"source": "items", "row": 0},
            "attention_mask": {"source": "items", "row": 1},
            "decoder_input_ids": {
                "source": "state",
                "prepend": state["prefix"],
            },
        },
        "procedure": {
            "name": "greedy",
            "steps": LENGTH,
            "seed": 0,
            "options": {"eos": state["eos"]},
        },
    }
    (root / "bundle.json").write_text(json.dumps(bundle), encoding="utf-8")


def main() -> None:
    """
    文の見比べで使うデータとモデルを書く関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    parser = argparse.ArgumentParser(prog="sample_text_models")
    parser.add_argument("root", type=Path, help="書くディレクトリ")
    root = parser.parse_args().root.expanduser().resolve()
    if importlib.util.find_spec("transformers") is None:
        print("transformers が無いので, 文の見比べのモデルを書きません")
        return
    root.mkdir(parents=True, exist_ok=True)
    step = {
        "op": "pretrained_tokenizer",
        "model": TRANSLATE_MODEL,
        "length": LENGTH,
    }
    recipe = {
        "format_version": 1,
        "target": "reply",
        "task": "none",
        "steps": [],
        "item_steps": [step],
        "target_steps": [dict(step)],
        "split": {"method": "random", "valid": 0.2, "test": 0.0, "seed": 0},
    }
    dataset = root / "dataset"
    learned = load_data(write_rows(root), text_column="text")
    export_dataset(learned, recipe, dataset)
    write_models(root, dataset)
    print(f"文の見比べのモデルを書きました: {root}")


if __name__ == "__main__":
    main()
