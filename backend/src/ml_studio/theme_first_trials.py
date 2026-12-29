"""
まだテーマに付いていない問題で, 学習した方策を環境で動かすモジュール

2 つ目からの問いは, テーマに残した環境で前の方策と比べる. 1 つ目の問いにはテーマがまだ
無いので, 人が環境を確かめたときに, 答えを確定したときに使うテーマのフォルダを先に作り,
方策を学習した環境を写しておく. 答えを確定すると, その環境がそのままテーマの評価に使う
環境になるので, 次の問いでは, 環境を確かめ直すことも, 前の方策を動かし直すことも要らない.
問題の無い問いから始めたテーマで初めて作った問題では, そのテーマのフォルダに写す

動かした様子の読み方と答えの決め方は, テーマに付いた問いと同じ (theme_trials)
"""

import asyncio
from collections import defaultdict
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Optional

from starlette.concurrency import run_in_threadpool

from ml_studio.stages import StageError, is_identifier, text
from ml_studio.theme_drafts import mapping
from ml_studio.theme_environments import environment_digest
from ml_studio.theme_first import Looked, first_attached
from ml_studio.theme_measures import Measures
from ml_studio.theme_policies import PolicyGround, read_policy
from ml_studio.theme_problems import ThemeProblems
from ml_studio.theme_records import (
    EvaluationInput,
    FirstTrial,
    TrialInput,
    now_stamp,
)
from ml_studio.theme_results import Asked
from ml_studio.theme_store import (
    TRIAL_FILE,
    Attached,
    StoredTheme,
    ThemeError,
    ThemeStore,
    held_name,
    new_id,
    open_theme,
)
from ml_studio.theme_trials import (
    CONFIRM_FIRST,
    NO_MORE,
    NOT_KEPT,
    NOT_TRIAL,
)


class FirstTrials:
    """1 つ目の問いのために, 環境を残して方策を動かしてもらうもの"""

    def __init__(
        self, problems: ThemeProblems, store: ThemeStore, measures: Measures
    ):
        self.problems = problems
        self.store = store
        self.measures = measures
        # 同じ問題を 2 つの窓で開いても, 環境を残すのは 1 度だけにする
        self.locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def ground(self, problem: str) -> Optional[PolicyGround]:
        """
        まだテーマに付いていない問題の, 学習した方策を読む関数

        Parameters
        ----------
        problem: str
            問題の識別子

        Returns
        ----------
        ground: Optional[PolicyGround]
            read_policy の値. 問題を開けないか, 方策の問題でなければ None

        Raises
        ----------
        StageError
            段階が答えない場合
        """
        if not is_identifier(problem):
            return None
        try:
            view = await self.problems.owner.for_request(
                self.problems.seconds
            ).get("problem", f"/problems/{problem}")
        except StageError as error:
            if error.status is None:
                raise
            return None
        ground = await read_policy(
            self.problems, problem, mapping(view), None, None
        )

        return ground

    def recorded(
        self,
        problem: str,
        ground: PolicyGround,
        stored: Optional[StoredTheme] = None,
    ) -> Optional[FirstTrial]:
        """
        この方策を動かすのに使える, 先に残した環境を返す関数

        学習し直した方策でも, 学習した環境と動かし方が同じなら, 確かめた環境をその
        まま使う. 増やした回数だけは, 前の方策のものなので引き継がない

        Parameters
        ----------
        problem: str
            問題の識別子
        ground: PolicyGround
            学習した方策
        stored: Optional[StoredTheme] = None
            評価をまだ決めていない問いのあるテーマ. 問題がまだテーマに付いていな
            ければ None

        Returns
        ----------
        trial: Optional[FirstTrial]
            残した環境. まだ残していないか, 違う環境で学習していれば None
        """
        trial = self.store.read_trial(problem, stored.id if stored else None)
        result = ground.source.result
        if trial is None or result is None or trial.run == result["id"]:
            return trial if result is not None else None
        simulation = ground.trained.simulation
        copy = mapping(simulation.get("environment"))
        found = mapping(simulation.get("evaluation"))
        fresh = environment_digest(text(copy.get("path")))
        same = (
            fresh is not None
            and fresh == environment_digest(trial.data.source)
            and mapping(found.get("data")).get("options") == trial.data.options
        )
        renewed = trial.model_copy(
            update={"run": result["id"], "episodes": None}
        )

        return renewed if same else None

    def attached(
        self,
        problem: str,
        ground: PolicyGround,
        trial: Optional[FirstTrial],
        kind: str,
    ) -> Attached:
        """
        動かす間だけ使う, 答えを確定したときと同じ評価のテーマを作る関数

        Parameters
        ----------
        problem: str
            問題の識別子
        ground: PolicyGround
            学習した方策
        trial: Optional[FirstTrial]
            先に残した環境. 残していなければ None
        kind: str
            書きかけの問い方

        Returns
        ----------
        attached: Attached
            テーマと, その 1 つ目の問い. ファイルには書かない
        """
        evaluation = EvaluationInput.model_validate(ground.evaluation)
        attached = first_attached(
            problem, None, evaluation, kind, self.store.themes_dir, trial
        )

        return attached

    async def look(
        self,
        problem: str,
        ground: PolicyGround,
        asked: Asked,
        stored: Optional[StoredTheme] = None,
    ) -> Looked:
        """
        方策を動かした様子を読み, 今の結果から言えることを決める関数

        環境を確かめてもらうまでは動かさない

        Parameters
        ----------
        problem: str
            問題の識別子
        ground: PolicyGround
            学習した方策
        asked: Asked
            書きかけの問い方と線
        stored: Optional[StoredTheme] = None
            recorded と同じ

        Returns
        ----------
        looked: Looked
            動かして分かったこと

        Raises
        ----------
        StageError
            段階が答えない場合
        """
        trial = await run_in_threadpool(self.recorded, problem, ground, stored)
        attached = self.attached(problem, ground, trial, asked.kind)
        standing = await self.measures.look(
            problem, attached, "environment", ground.source, asked
        )
        looked = Looked(standing, attached, None, trial=trial)

        return looked

    async def start(
        self,
        problem: str,
        sent: TrialInput,
        stored: Optional[StoredTheme] = None,
    ) -> None:
        """
        人が確かめた環境を残し, 方策を動かし始める関数

        続きから動かすときも, 回数を増やして動かし直すときも同じ

        Parameters
        ----------
        problem: str
            問題の識別子
        sent: TrialInput
            環境を確かめたか, 回数を増やすかと, 書きかけの問い方
        stored: Optional[StoredTheme] = None
            recorded と同じ

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            環境を確かめていなければ 400, 動かせる方策が無いか, 動かせないか,
            増やせないか, 待っている間にほかの画面でテーマが直されていれば 409, 写し
            ている間にテーマが消されていれば 404, 環境を残せなければ 500
        StageError
            段階が答えない場合
        """
        # テーマのフォルダに写すときは, 同じテーマで次の問題を作っている間は待つ. 記録
        # する前の環境を, 使われていないものとして消されないようにするため
        lock = (
            self.problems.making[stored.id] if stored else self.locks[problem]
        )
        async with lock:
            if stored is not None:
                now = await run_in_threadpool(self.store.read, stored.id)
                open_theme(now, stored.revision)
            ground = await self.ground(problem)
            if ground is None or ground.evaluation is None:
                raise ThemeError(409, NOT_TRIAL)
            asked = Asked(sent.kind, sent.line, sent.margin)
            trial = await run_in_threadpool(
                self.recorded, problem, ground, stored
            )
            if trial is None and not sent.simulator:
                raise ThemeError(400, CONFIRM_FIRST)
            if sent.more:
                looked = await self.look(problem, ground, asked, stored)
                measured = looked.standing.measured
                view = mapping(measured.trials if measured else None)
                if trial is None or view.get("more") is None:
                    raise ThemeError(409, NO_MORE)
                trial = trial.model_copy(update={"episodes": view["more"]})
            trial = trial or await self.keep(problem, ground, stored)
            await self.record(problem, trial, stored)
        attached = self.attached(problem, ground, trial, asked.kind)
        trials = self.measures.trials
        match = await trials.match(attached, ground.source)
        if match is None:
            raise ThemeError(409, NOT_TRIAL)
        await trials.resume(attached, match, asked)

    async def stop(
        self, problem: str, stored: Optional[StoredTheme] = None
    ) -> None:
        """
        動いている方策を止める関数 (続きから動かせる)

        Parameters
        ----------
        problem: str
            問題の識別子
        stored: Optional[StoredTheme] = None
            recorded と同じ

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            動いていなければ 409
        StageError
            学習・評価の段階が答えない場合
        """
        ground, trials = await self.ground(problem), self.measures.trials
        attached = match = None
        if ground is not None and ground.evaluation is not None:
            trial = await run_in_threadpool(
                self.recorded, problem, ground, stored
            )
            attached = self.attached(problem, ground, trial, "usable")
            match = await trials.match(attached, ground.source)
        await trials.stop(attached, match)

    async def keep(
        self,
        problem: str,
        ground: PolicyGround,
        stored: Optional[StoredTheme] = None,
    ) -> FirstTrial:
        """
        方策を学習した環境を, 答えを確定したときに使うテーマのフォルダに写す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        ground: PolicyGround
            学習した方策
        stored: Optional[StoredTheme] = None
            recorded と同じ

        Returns
        ----------
        trial: FirstTrial
            残した環境 (まだ記録していない)

        Raises
        ----------
        ThemeError
            コピーできなければ 409, 写せなければ 500
        StageError
            学習・評価の段階が答えない場合
        """
        run: Mapping[str, Any] = ground.source.result or {}
        evaluation = EvaluationInput.model_validate(ground.evaluation)
        copy = mapping(ground.trained.simulation.get("environment"))
        trials = self.measures.trials
        theme = stored.id if stored else new_id()
        source = text(copy.get("path")) or await trials.copy_run(run)
        place = await trials.place_copy(Path(source), theme)
        assert evaluation.data is not None
        trial = FirstTrial(
            theme=theme,
            evaluation=new_id(),
            problem=problem,
            run=str(run["id"]),
            data=evaluation.data.model_copy(update={"source": str(place)}),
            simulated_at=now_stamp(),
        )

        return trial

    async def record(
        self,
        problem: str,
        trial: FirstTrial,
        stored: Optional[StoredTheme] = None,
    ) -> None:
        """
        残した環境を記録し, 使わなくなった環境を消す関数

        Parameters
        ----------
        problem: str
            問題の識別子
        trial: FirstTrial
            残した環境
        stored: Optional[StoredTheme] = None
            recorded と同じ

        Returns
        ----------
        None

        Raises
        ----------
        ThemeError
            書き込めなければ 500. 写している間にテーマが消されていれば 404
        """
        name = held_name(TRIAL_FILE, problem) if stored else TRIAL_FILE
        before = (
            None
            if stored
            else await run_in_threadpool(self.store.read_trial, problem)
        )
        try:
            await run_in_threadpool(self.store.write_trial, trial, name)
        except (OSError, ThemeError) as error:
            await run_in_threadpool(self.store.drop_first, trial.theme)
            if isinstance(error, ThemeError):
                raise
            raise ThemeError(500, NOT_KEPT) from error
        if stored is not None:
            # 試した方策の数は, テーマごとに数えているので移さなくてよい
            await run_in_threadpool(self.store.clear_rows, stored.id)
        if before is not None and before.theme != trial.theme:
            # 環境を変えて学習し直しても, 同じ種で試した方策の数は減らさない
            tried = self.store.read_tried(before.theme)
            for seed, runs in tried.items():
                await run_in_threadpool(
                    self.store.add_tried, trial.theme, seed, runs
                )
            await run_in_threadpool(self.store.drop_first, before.theme)
