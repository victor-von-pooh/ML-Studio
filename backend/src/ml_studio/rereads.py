"""
同じ値を続けて読み直す要求を, 計算中の 1 回とその次の 1 回にまとめるモジュール

画面は答えを保存するたびに問題の値を読み直し, 前の要求を取り消す. 取り消しても
サーバーの計算は止まらないので, まとめないと要らなくなった計算がたまり, 後の要求
が全て遅くなる
"""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Generic, TypeVar

Value = TypeVar("Value")


class Rereads(Generic[Value]):
    """
    鍵ごとに, 同時に 1 回だけ計算するもの

    計算中に来た要求には, 計算中の値を渡さずに次の 1 回の値を渡す (要求の前に
    保存した答えが入っていない古い値を返さないため). 次の 1 回は, 計算中に
    来た要求の全てで分け合う
    """

    def __init__(self) -> None:
        # 鍵ごとの, 計算中のものと, その終わりを待っている次の 1 回
        self.running: dict[str, asyncio.Task[Value]] = {}
        self.waiting: dict[str, asyncio.Task[Value]] = {}

    async def read(
        self, key: str, compute: Callable[[], Awaitable[Value]]
    ) -> Value:
        """
        この要求より後に始めた計算の値を返す関数

        Parameters
        ----------
        key: str
            同じ値を読む要求で同じになる鍵
        compute: Callable[[], Awaitable[Value]]
            値を計算する関数

        Returns
        ----------
        value: Value
            計算した値. 計算の例外は, 待っていた要求の全てに渡す
        """
        task = self.waiting.get(key)
        if task is None:
            before = self.running.get(key)
            task = asyncio.create_task(self.run(key, before, compute))
            if before is None:
                self.running[key] = task
            else:
                self.waiting[key] = task
        # 1 つの要求の取り消しで, 分け合っている計算を止めない
        value = await asyncio.shield(task)

        return value

    async def run(
        self,
        key: str,
        before: "asyncio.Task[Value] | None",
        compute: Callable[[], Awaitable[Value]],
    ) -> Value:
        """
        前の計算の終わりを待ってから, 計算する関数

        Parameters
        ----------
        key: str
            read の鍵
        before: asyncio.Task[Value] | None
            計算中のもの, 無ければ None
        compute: Callable[[], Awaitable[Value]]
            値を計算する関数

        Returns
        ----------
        value: Value
            計算した値
        """
        try:
            if before is not None:
                await asyncio.wait([before])
                # ここから後に来た要求は, さらに次の 1 回を待つ
                self.running[key] = self.waiting.pop(key)
            value = await compute()
        finally:
            task = asyncio.current_task()
            for tasks in (self.running, self.waiting):
                if tasks.get(key) is task:
                    del tasks[key]

        return value
