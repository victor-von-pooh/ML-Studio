"""スマホ用の API 付きの ML-Studio を 127.0.0.1 で起動する (e2e 用).

つないだ 2 台のトークンを JSON に書き出し, テストが各スマホの呼び出しを確かめられるようにする.
"""

import json
import sys
from pathlib import Path

import uvicorn

from ml_studio.app import create_app

SHELL_TOKEN = "e2e-token"
FIXED_TOKEN = "e2e-fixed-token-0123456789abcdef"
PHONES = ["Pixel 8", "Galaxy S24"]


def main() -> None:
    """
    スマホ用の API 付きの ML-Studio を起動する関数

    Parameters
    ----------
    None

    Returns
    ----------
    None
    """
    port = int(sys.argv[1])
    out = Path(sys.argv[2])
    app = create_app(token=SHELL_TOKEN, mobile_token=FIXED_TOKEN)
    tokens = {name: app.state.devices.add(name) for name in PHONES}
    tokens["fixed"] = FIXED_TOKEN
    out.write_text(json.dumps(tokens), encoding="utf-8")
    uvicorn.run(app, host="127.0.0.1", port=port, proxy_headers=False)


if __name__ == "__main__":
    main()
