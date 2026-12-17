"""CAS 钉钉扫码登录入口. 逻辑在 campus/auth/cas_qr.py."""

from __future__ import annotations

import argparse

from campus.access.login.cas_qr import login_via_qr


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=int, default=900, help="等待扫码的秒数")
    args = parser.parse_args()
    return 0 if login_via_qr(timeout=args.timeout) else 1


if __name__ == "__main__":
    raise SystemExit(main())
