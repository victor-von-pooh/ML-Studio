"""方策を環境で動かし始める API と, 止める API のモジュール"""

from typing import Any, Optional

from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool

from ml_studio.theme_first_trials import FirstTrials
from ml_studio.theme_policies import read_used
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import TrialInput
from ml_studio.theme_results import used_evaluation
from ml_studio.theme_store import Attached, ThemeStore, settled
from ml_studio.theme_trials import Match, Trials


def add_trial_routes(
    api: FastAPI,
    problems: ThemeProblems,
    store: ThemeStore,
    trials: Trials,
    firsts: FirstTrials,
) -> None:
    """
    方策を動かす API を, ホームと問題のページの API に足す関数

    動かした様子と結果は, 評価用の行で測った結果と同じ API (measure_rows) が返す

    Parameters
    ----------
    api: FastAPI
        ホームと問題のページの API (テーマの API を足したもの)
    problems: ThemeProblems
        テーマに付く問題を読み書きするもの
    store: ThemeStore
        テーマの記録
    trials: Trials
        テーマに付いた問いの方策を動かしてもらうもの
    firsts: FirstTrials
        まだテーマに付いていないか, 評価をまだ決めていない問題の方策を動かしてもらう
        もの

    Returns
    ----------
    None
    """

    async def read_match(
        problem: str,
    ) -> tuple[Optional[Attached], Optional[Match]]:
        """
        問題の付いた問いと, 動かす方策を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        found: tuple[Optional[Attached], Optional[Match]]
            付いたテーマと問いと, 動かす方策. 方策を動かして答える問いでないか, 評価
            をまだ決めていない問いなら, 動かす方策は None
        """
        attached = await run_in_threadpool(store.attached, problem)
        if attached is None or settled(attached) is None:
            return attached, None
        source = await read_used(
            problems, problem, attached[1], used_evaluation(*attached)
        )
        found = attached, await trials.match(attached, source)

        return found

    @api.post("/problems/{problem}/trials", status_code=201)
    async def start_trials(problem: str, body: TrialInput) -> dict[str, Any]:
        """
        環境を確かめたことを残し, 方策を動かし始める関数

        Parameters
        ----------
        problem: str
            問題の識別子
        body: TrialInput
            simulator (環境が実機につながらないことを確かめたか), more (決まら
            なかったので, 回数を増やすか), kind と line と margin (書きかけの問い方,
            使ってよい線, 気にしない差の範囲), environment (前の問いの環境と新しい
            方策を学習した環境が違うときに, どちらで比べるか)

        Returns
        ----------
        done: dict[str, Any]
            started (真). 様子は measure_rows で読む
        """
        attached, match = await read_match(problem)
        if settled(attached) is None:
            await firsts.start(problem, body, attached and attached[0])
        else:
            await trials.start(attached, match, body)

        return {"started": True}

    @api.post("/problems/{problem}/trials/stop")
    async def stop_trials(problem: str) -> dict[str, Any]:
        """
        動いている方策を止める関数 (続きから動かせる)

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        done: dict[str, Any]
            stopped (真)
        """
        attached, match = await read_match(problem)
        if settled(attached) is None:
            await firsts.stop(problem, attached and attached[0])
        else:
            await trials.stop(attached, match)

        return {"stopped": True}
