"""モデルの層ごとの測定を, 問いのために頼む API と, 読む, 止める, 消す API のモジュール"""

from typing import Any

from fastapi import FastAPI

from ml_studio.theme_layers import Layers
from ml_studio.theme_records import LayersInput

# 問いで頼んだ測定の API の頭
QUESTION_LAYERS = "/themes/{theme_id}/questions/{question_id}/layers"


def add_layer_routes(api: FastAPI, layers: Layers) -> None:
    """
    層ごとの測定の API を, ホームと問題のページの API に足す関数

    測るのに数分から数十分かかるので, 頼む API は測り終えるのを待たずに返る. どの API も
    問いの全ての測定の様子を返すので, 画面は応答で置き換えるだけでよい

    Parameters
    ----------
    api: FastAPI
        ホームと問題のページの API (テーマの API を足したもの)
    layers: Layers
        層ごとに測ってもらうもの

    Returns
    ----------
    None
    """

    @api.get(QUESTION_LAYERS)
    async def list_layers(theme_id: str, question_id: str) -> dict[str, Any]:
        """
        問いで頼んだ測定の様子と, 測り終えたものの結果を返す関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子

        Returns
        ----------
        view: dict[str, Any]
            items (頼んだ順の, theme_layers.item_view の値), clue_metrics (手がかりが
            あるかを言える項目の名前)
        """
        view = await layers.look(theme_id, question_id)

        return view

    @api.post(QUESTION_LAYERS, status_code=201)
    async def start_layers(
        theme_id: str, question_id: str, body: LayersInput
    ) -> dict[str, Any]:
        """
        層ごとに測り始める関数. 同じ設定で前に測っていれば, 測り直さずにその結果を使う

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        body: LayersInput
            model (公開のモデルの name と revision か, 推論パッケージの bundle), data
            (評価のデータ), metric (測る項目の name と better), target (読み取る答えの
            列), positive, id_column, group_column, untrained, limit

        Returns
        ----------
        view: dict[str, Any]
            list_layers の値 (頼んだものは最後)
        """
        await layers.start(theme_id, question_id, body)
        view = await layers.look(theme_id, question_id)

        return view

    @api.post(QUESTION_LAYERS + "/{key}/stop")
    async def stop_layers(
        theme_id: str, question_id: str, key: str
    ) -> dict[str, Any]:
        """
        測っている途中のものを止める関数

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        key: str
            測定の番号 (items の id)

        Returns
        ----------
        view: dict[str, Any]
            list_layers の値
        """
        await layers.stop(theme_id, question_id, key)
        view = await layers.look(theme_id, question_id)

        return view

    @api.delete(QUESTION_LAYERS + "/{key}")
    async def delete_layers(
        theme_id: str, question_id: str, key: str
    ) -> dict[str, Any]:
        """
        測定を問いから外して消す関数 (答えの根拠にした数の表は残る)

        Parameters
        ----------
        theme_id: str
            テーマの識別子
        question_id: str
            問いの識別子
        key: str
            測定の番号 (items の id)

        Returns
        ----------
        view: dict[str, Any]
            list_layers の値
        """
        await layers.remove(theme_id, question_id, key)
        view = await layers.look(theme_id, question_id)

        return view
