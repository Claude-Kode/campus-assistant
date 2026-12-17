"""全局路径与常量.

只放路径, 不放业务. 所有目录都在需要时创建, 避免 import 副作用.

ROOT: 代码仓库根目录, 由本文件位置计算, 不依赖当前工作目录.
HOME: 运行数据根目录, 默认就是 ROOT, 保持既有目录布局:
      config/  vault/  data/  .auth/
      也可以用环境变量 CAMPUS_HOME 指向单独的目录.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_env_home = os.environ.get("CAMPUS_HOME", "").strip()
HOME = Path(_env_home).expanduser().resolve() if _env_home else ROOT

CONFIG_DIR = HOME / "config"
DATA_DIR = HOME / "data"
RAW_DIR = DATA_DIR / "raw"
DB_DIR = DATA_DIR / "db"

# 每个平台一个持久化浏览器 profile, 登录态跨次复用
AUTH_DIR = HOME / ".auth"

VAULT_DIR = HOME / "vault"

# 仓库自带的静态资源和配置模板, 随代码走, 不随 CAMPUS_HOME 走
ASSETS_DIR = ROOT / "assets"
EXAMPLES_DIR = ROOT / "examples"


def ensure_dirs() -> None:
    for path in (CONFIG_DIR, DATA_DIR, RAW_DIR, DB_DIR, AUTH_DIR, VAULT_DIR):
        path.mkdir(parents=True, exist_ok=True)
