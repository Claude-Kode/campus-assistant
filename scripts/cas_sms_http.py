"""CAS 短信登录 (纯 HTTP, 无浏览器).

CAS 登录页把 `#getDynamic` 的点击处理整个注释掉了, 所以浏览器里按钮点不动.
实际发码接口是 POST /authserver/getDynamicCode, 现在直接调用它.

两步用法:
    python scripts/cas_sms_http.py --send          # 发码, 把会话存到 .auth/sms-pending.json
    python scripts/cas_sms_http.py --code 123456   # 用验证码完成登录, 保存 TGC + jwxt 会话

成功后会写入:
    .auth/swust-atrust/state.json    CAS cookie (含 TGC)
    .auth/jwxt/session.json          jwxt cookie
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import httpx

AUTH = Path(__file__).resolve().parent.parent / ".auth"
PENDING = AUTH / "sms-pending.json"
CAS_STATE = AUTH / "swust-atrust" / "state.json"
JWXT_STATE = AUTH / "jwxt" / "session.json"

BASE = "https://cas.swust.edu.cn"
JWXT = "https://jwxt.swust.edu.cn"
SERVICE = "https://jwxt.swust.edu.cn/sso/zfiotlogin"
LOGIN_URL = f"{BASE}/authserver/login?service={SERVICE}"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)

HIDDEN = re.compile(r"<input\b[^>]*type=[\"']hidden[\"'][^>]*>", re.I)
NAME = re.compile(r"name=[\"']([^\"']+)[\"']", re.I)
VALUE = re.compile(r"value=[\"']([^\"']*)[\"']", re.I)


def parse_hidden(html: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for tag in HIDDEN.findall(html):
        name = NAME.search(tag)
        if not name:
            continue
        value = VALUE.search(tag)
        fields[name.group(1)] = value.group(1) if value else ""
    return fields


def dump_jar(client: httpx.Client) -> list[dict]:
    return [
        {"name": c.name, "value": c.value, "domain": c.domain or "", "path": c.path or "/"}
        for c in client.cookies.jar
        if c.value
    ]


def load_pending() -> tuple[httpx.Client, dict]:
    data = json.loads(PENDING.read_text(encoding="utf-8"))
    client = httpx.Client(timeout=30.0, follow_redirects=True, headers={"User-Agent": UA})
    for item in data["cookies"]:
        client.cookies.set(item["name"], item["value"], domain=item["domain"], path=item["path"])
    return client, data


def send(phone: str, prepare_only: bool = False) -> int:
    with httpx.Client(
        timeout=30.0,
        follow_redirects=True,
        headers={"User-Agent": UA, "Referer": LOGIN_URL, "X-Requested-With": "XMLHttpRequest"},
    ) as client:
        resp = client.get(LOGIN_URL)
        resp.raise_for_status()
        fields = parse_hidden(resp.text)
        execution = fields.get("execution")
        if not execution:
            print("FAILED 没找到 execution, 页面结构可能变了")
            return 1

        sent = None
        payload: dict = {}
        if not prepare_only:
            sent = client.post(f"{BASE}/authserver/getDynamicCode", data={"mobile": phone})
            try:
                payload = sent.json()
            except Exception:
                print(f"FAILED 发码接口非 JSON: {sent.status_code} {sent.text[:120]}")
                return 1
            # 短时间重复请求会被拒, 但既然码已经发出去了, 仍然值得保留会话
            if not payload.get("success") and "已发送" not in (payload.get("msg") or ""):
                print(f"FAILED 发码失败: {payload.get('msg')}")
                return 1

        PENDING.parent.mkdir(parents=True, exist_ok=True)
        PENDING.write_text(
            json.dumps({"phone": phone, "execution": execution,
                        "fields": fields, "cookies": dump_jar(client)},
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"OK {payload.get('msg') if not prepare_only else '已准备登录会话, 未发码'}")
        print(f"会话已存: {PENDING}")
        return 0


def submit(code: str) -> int:
    if not PENDING.exists():
        print("FAILED 没有待登录会话, 先跑 --send")
        return 1

    client, data = load_pending()
    form = dict(data["fields"])
    form["username"] = data["phone"]
    form["dynamicCode"] = code
    form["lm"] = "dynamicLogin"
    form["_eventId"] = "submit"

    try:
        resp = client.post(LOGIN_URL, data=form)
    except Exception as exc:
        print(f"FAILED 登录请求异常: {type(exc).__name__}: {exc}")
        return 1

    jar = {c.name: c.value for c in client.cookies.jar if "cas.swust.edu.cn" in (c.domain or "")}
    if "TGC" not in jar:
        page = resp.text or ""
        reason = "验证码错误或已过期"
        for kw in ("验证码", "错误", "失败", "锁定"):
            idx = page.find(kw)
            if idx != -1:
                snippet = re.sub(r"<[^>]+>", " ", page[max(0, idx - 80):idx + 80])
                reason = " ".join(snippet.split())
                break
        print(f"FAILED 没有拿到 TGC ({resp.status_code}, {resp.url})")
        print(f"       {reason[:160]}")
        return 1

    CAS_STATE.parent.mkdir(parents=True, exist_ok=True)
    old: dict = {}
    if CAS_STATE.exists():
        try:
            old = json.loads(CAS_STATE.read_text(encoding="utf-8"))
        except Exception:
            old = {}
    keep = [c for c in old.get("cookies", []) if "cas.swust.edu.cn" not in (c.get("domain") or "")]
    old["cookies"] = keep + dump_jar(client)
    old.setdefault("origins", [])
    CAS_STATE.write_text(json.dumps(old, ensure_ascii=False, indent=2), encoding="utf-8")

    jwxt = [c for c in dump_jar(client) if "jwxt.swust.edu.cn" in (c["domain"] or "")]
    if not jwxt:
        print("WARN 登录成功但没有 jwxt cookie, 可能跳转没完成")
    else:
        JWXT_STATE.parent.mkdir(parents=True, exist_ok=True)
        JWXT_STATE.write_text(json.dumps(jwxt, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"OK jwxt cookie {len(jwxt)} 个 -> {JWXT_STATE}")

    print(f"OK TGC 已保存 -> {CAS_STATE}")
    PENDING.unlink(missing_ok=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--send", action="store_true", help="发送短信验证码")
    parser.add_argument("--prepare", action="store_true", help="只准备登录会话, 不发码")
    parser.add_argument("--code", help="短信验证码")
    parser.add_argument("--phone", default="")
    args = parser.parse_args()

    if args.prepare:
        return send(args.phone, prepare_only=True)
    if args.send:
        return send(args.phone)
    if args.code:
        return submit(args.code.strip())
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
