"""定时任务入口: 检查隧道/会话, 能查就刷新考试缓存.

退出码:
    0  OK
    2  NEEDS_ATRUST
    3  NEEDS_CAS
    4  查询失败
"""

from __future__ import annotations

import sys

from campus.access import net
from campus.adapters.jwxt import exams


def main() -> int:
    line = net.status_line()
    if not net.tunnel_up() or not net.jwxt_reachable():
        print(f"NEEDS_ATRUST {line}")
        return 2
    # 每次都用 TGC 换票, 顺便续期 TGC 和 jwxt 会话
    from campus.access.login.jwxt_tgc import login_with_tgc

    refreshed = login_with_tgc()
    if not refreshed and not net.jwxt_session_ok():
        print(f"NEEDS_CAS {line}")
        return 3
    try:
        path = exams.export()
    except Exception as exc:
        print(f"FAILED {type(exc).__name__}: {exc}")
        return 4
    # 顺手把未来考试同步进日历, 覆盖旧考试事件
    try:
        added, _, _ = exams.import_into_calendar(use_live=False)
        print(f"OK {path} (calendar exams +{added})")
    except Exception as exc:
        print(f"OK {path} (calendar sync failed: {type(exc).__name__})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
