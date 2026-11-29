"""
scripts/doctor.py の確かめのテスト (標準の unittest. python -m unittest
discover -s scripts)
"""
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import doctor  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def fake(outputs: Dict[str, Optional[str]]) -> doctor.Runner:
    """
    道具ごとの出力を返す偽の処理を作る関数

    Parameters
    ----------
    outputs: Dict[str, Optional[str]]
        コマンドの名前ごとの出力 (None は見つからない)

    Returns
    ----------
    runner: doctor.Runner
        偽の処理
    """
    def runner(args: List[str], cwd: Optional[Path]) -> Optional[str]:
        return outputs.get(args[0])

    return runner


class DoctorTest(unittest.TestCase):
    def test_parse_version(self) -> None:
        self.assertEqual(doctor.parse_version("uv 0.13.10 (abc)"),
                         (0, 13, 10))
        self.assertEqual(doctor.parse_version("v24.1.0"), (24, 1, 0))
        self.assertIsNone(doctor.parse_version("なし"))

    def test_read_repo_files(self) -> None:
        self.assertRegex(doctor.required_uv(ROOT), r"^\d+\.\d+\.\d+$")
        self.assertRegex(doctor.package_manager_version(ROOT), r"^\d+\.")

    def test_uv(self) -> None:
        need = doctor.required_uv(ROOT)
        ok = fake({"uv": f"uv {need} (x)"})
        self.assertIsNone(doctor.check_uv(ROOT, "Linux", ok))
        none = doctor.check_uv(ROOT, "Darwin", fake({}))
        self.assertIn("brew install uv", none or "")
        old = doctor.check_uv(ROOT, "Darwin", fake({"uv": "uv 0.1.0"}))
        self.assertIn("brew upgrade uv", old or "")
        linux = doctor.check_uv(ROOT, "Linux", fake({}))
        self.assertIn("astral.sh/uv/install.sh", linux or "")

    def test_node(self) -> None:
        self.assertIsNone(doctor.check_node("Linux", fake({"node": "v24.0.0"})))
        self.assertIsNone(doctor.check_node("Linux", fake({"node": "v25.2.1"})))
        old = doctor.check_node("Darwin", fake({"node": "v23.11.0"}))
        self.assertIn("brew install node@24", old or "")
        self.assertIn("PATH", old or "")
        self.assertIn("nvm", doctor.check_node("Linux", fake({})) or "")

    def test_pnpm(self) -> None:
        need = doctor.package_manager_version(ROOT)
        self.assertIsNone(doctor.check_pnpm(ROOT, fake({"pnpm": need})))
        missing = doctor.check_pnpm(ROOT, fake({}))
        self.assertIn("corepack enable", missing or "")
        self.assertIn(f"pnpm@{need}", missing or "")
        self.assertIsNotNone(doctor.check_pnpm(ROOT, fake({"pnpm": "9.0.0"})))

    def test_git(self) -> None:
        ok = fake({"git": str(ROOT)})
        self.assertIsNone(doctor.check_git(ROOT, ok))
        self.assertIn("git がありません", doctor.check_git(ROOT, fake({})) or "")

    def test_port(self) -> None:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            sock.listen()
            busy = doctor.check_port(port)
            self.assertIn("使われています", busy or "")
        # 閉じた直後 (TIME_WAIT を含む) は空きと見る
        self.assertIsNone(doctor.check_port(port))

    def test_port_after_connection_closed(self) -> None:
        with socket.socket() as server:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind(("127.0.0.1", 0))
            server.listen()
            port = server.getsockname()[1]
            client = socket.create_connection(("127.0.0.1", port))
            conn, _ = server.accept()
            conn.close()
            client.close()
        self.assertIsNone(doctor.check_port(port))

    def test_broken_repo_files(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            self.assertIn("読めません", doctor.check_uv(root, "Linux", fake({})) or "")
            self.assertIn("読めません", doctor.check_pnpm(root, fake({})) or "")
            (root / "backend").mkdir()
            (root / "backend" / "pyproject.toml").write_text("[tool.uv]\n")
            self.assertIn("読めません", doctor.check_uv(root, "Linux", fake({})) or "")
            (root / "frontend").mkdir()
            (root / "frontend" / "package.json").write_text("{}")
            self.assertIn("読めません", doctor.check_pnpm(root, fake({})) or "")

    def test_git_toplevel_and_gitmodules(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            runner = fake({"git": str(root)})
            self.assertIn("リポジトリではありません", doctor.check_git(root, runner) or "")
            (root / ".gitmodules").write_text("")
            self.assertIsNone(doctor.check_git(root, runner))
            other = fake({"git": str(root.parent)})
            self.assertIn("リポジトリではありません", doctor.check_git(root, other) or "")

    def test_only_tools_or_port(self) -> None:
        tools = doctor.diagnose(ROOT, None, "Linux", fake({}))
        self.assertEqual([n for n, _ in tools], ["uv", "Node.js", "pnpm", "git"])
        port = doctor.diagnose(ROOT, 0, "Linux", fake({}), tools=False)
        self.assertEqual([n for n, _ in port], ["ポート 0"])

    def test_diagnose_lists_all(self) -> None:
        results = doctor.diagnose(ROOT, 0, "Linux", fake({}))
        self.assertEqual(len(results), 5)
        self.assertTrue(all(problem for _, problem in results[:4]))


if __name__ == "__main__":
    unittest.main()
