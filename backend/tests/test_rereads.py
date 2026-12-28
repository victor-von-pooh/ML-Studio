"""続けて来た読み直しをまとめるもののテスト"""

import asyncio
from typing import Any

import httpx
import pytest
from starlette.types import ASGIApp, Receive, Scope, Send
from test_mobile_read import PROBLEM, fake_stages, make_state

from ml_studio.rereads import Rereads
from ml_studio.studio import create_studio_api


def test_reads_after_request() -> None:
    """
    計算中に来た要求には, 計算中の値でなく次の 1 回の値を分け合って渡し,
    同時に 2 つ計算しないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """

    async def scenario() -> None:
        rereads: Rereads[int] = Rereads()
        saved, now, most, times = 0, 0, 0, 0

        async def compute() -> int:
            nonlocal now, most, times
            seen = saved
            now, times = now + 1, times + 1
            most = max(most, now)
            await asyncio.sleep(0.01)
            now -= 1
            return seen

        tasks = []
        for number in range(1, 21):
            saved = number
            tasks.append(asyncio.create_task(rereads.read("a", compute)))
            await asyncio.sleep(0)
        values = await asyncio.gather(*tasks)
        # どの要求も, 頼む前に保存した値が入ったものを受け取る
        assert all(
            value >= number for number, value in enumerate(values, start=1)
        )
        assert values[-1] == 20
        assert (times, most) == (2, 1)
        # 終わった後の要求は, 前の値を使い回さない
        saved = 30
        assert await rereads.read("a", compute) == 30
        assert not rereads.running and not rereads.waiting

    asyncio.run(scenario())


def test_cancel_and_error() -> None:
    """
    要求の 1 つを取り消しても残りの要求に値を渡し, 計算の例外は待っていた要求に
    渡して次の要求を止めないことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """

    async def scenario() -> None:
        rereads: Rereads[str] = Rereads()

        async def good() -> str:
            await asyncio.sleep(0.01)
            return "good"

        async def bad() -> str:
            await asyncio.sleep(0.01)
            raise ValueError("bad")

        first = asyncio.create_task(rereads.read("a", bad))
        await asyncio.sleep(0)
        second = asyncio.create_task(rereads.read("a", good))
        third = asyncio.create_task(rereads.read("a", good))
        await asyncio.sleep(0)
        second.cancel()
        with pytest.raises(ValueError, match="bad"):
            await first
        with pytest.raises(asyncio.CancelledError):
            await second
        assert await third == "good"
        # 別の鍵は待たない
        slow = asyncio.create_task(rereads.read("a", good))
        await asyncio.sleep(0)
        assert await rereads.read("b", good) == "good"
        await slow
        assert not rereads.running and not rereads.waiting

    asyncio.run(scenario())


class Listed:
    """問題の一覧の API が呼ばれた回数を数え, 少し待ってから渡すもの"""

    def __init__(self, app: ASGIApp):
        self.app = app
        self.called = 0

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """
        /problems なら数えて待ってから, 段階の API に渡す関数

        Parameters
        ----------
        scope: Scope
            ASGI の scope
        receive: Receive
            受け取り
        send: Send
            送り

        Returns
        ----------
        None
        """
        if scope["type"] == "http" and scope["path"] == "/problems":
            self.called += 1
            await asyncio.sleep(0.05)
        await self.app(scope, receive, send)


def test_problem_page_requests() -> None:
    """
    問題のページの値を続けて 20 回頼んでも計算は 2 回で済み, 形の違う識別子と
    無い問題は 404 のままなことを確かめる関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    apis: dict[str, ASGIApp] = dict(fake_stages(make_state()))
    listed = Listed(apis["problem"])
    apis["problem"] = listed

    async def scenario() -> list[Any]:
        transport = httpx.ASGITransport(app=create_studio_api(apis))
        async with httpx.AsyncClient(
            transport=transport, base_url="http://studio"
        ) as client:
            pages = await asyncio.gather(
                *(client.get(f"/problems/{PROBLEM}") for _ in range(20))
            )
            assert listed.called == 2
            missing = [
                await client.get(f"/problems/{name}")
                for name in ("no-such", "a.b")
            ]
            return [pages, missing]

    pages, missing = asyncio.run(scenario())
    assert {page.status_code for page in pages} == {200}
    assert all(page.json() == pages[0].json() for page in pages)
    assert [page.status_code for page in missing] == [404, 404]
