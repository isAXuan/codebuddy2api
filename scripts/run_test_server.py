"""测试用启动脚本——监听 8112，绕过 config.yaml 的 8111 写死。"""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.core import config as cfg  # noqa: E402

cfg.load_config()
cfg._config_cache["server"]["port"] = 8112
cfg._config_cache["server"]["host"] = "127.0.0.1"

from hypercorn.asyncio import serve  # noqa: E402
from hypercorn.config import Config  # noqa: E402

import web  # noqa: E402

if __name__ == "__main__":
    c = Config()
    c.bind = ["127.0.0.1:8112"]
    asyncio.run(serve(web.app, c))  # type: ignore[arg-type]
