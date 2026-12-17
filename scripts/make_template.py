"""生成课表竖版模板图 (占位符 X, 无真实数据).

输出:
    assets/templates/kb-template.html
    assets/templates/kb-template.png
    Desktop/课表模板.png
"""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "assets" / "templates"
DESKTOP = Path.home() / "Desktop"

DAYS = [
    ("星期一", "XX-XX", "theory"),
    ("星期二", "XX-XX", "lab"),
    ("星期三", "XX-XX", "event"),
    ("星期四", "XX-XX", "empty"),
    ("星期五", "XX-XX", "theory"),
    ("星期六", "XX-XX", "empty"),
    ("星期日", "XX-XX", "empty"),
]


def row(kind: str, clock: str, name: str, place: str, meta: str) -> str:
    return (
        f'<div class="row {kind}">'
        f'<div class="clock">{clock}</div>'
        f'<div class="body">'
        f'<div class="line"><span class="name">{name}</span>'
        f'<span class="place">{place}</span></div>'
        f'<div class="meta">{meta}</div>'
        f"</div></div>"
    )


def build_html() -> str:
    sections = []
    for name, date_text, kind in DAYS:
        if kind == "empty":
            body = '<div class="empty">无课</div>'
        elif kind == "theory":
            body = row(
                "theory",
                "XX:XX-XX:XX",
                "课程名称占位 XXXXXXXX",
                "地点占位 XXXX",
                "X-X周 · 教师XX",
            )
        elif kind == "lab":
            body = row(
                "lab",
                "XX:XX-XX:XX",
                "实验项目占位 XXXXXXXX",
                "地点占位 XXXX",
                "课程名占位 · 第X周 · 教师XX",
            )
        else:
            body = row(
                "event",
                "XX:XX-XX:XX",
                "临时安排占位 XXXXXXXX",
                "时间或地点占位",
                "说明占位 XX",
            )
        sections.append(
            f'<section class="day"><div class="day-head">{name}  {date_text}</div>'
            f"{body}</section>"
        )

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 30px; background: #f2f3f5;
         font-family: "Microsoft YaHei", "Segoe UI", system-ui; color: #1f2329; }}
  .card {{ max-width: 760px; margin: 0 auto; background: #fff; border-radius: 18px;
           padding: 30px 34px 24px; box-shadow: 0 10px 30px rgba(0,0,0,.06); }}
  h1 {{ font-size: 21px; margin: 0 0 6px; }}
  .sub {{ color: #8a919c; font-size: 12px; margin-bottom: 18px; }}
  .day {{ margin-bottom: 14px; }}
  .day-head {{ font-size: 13px; font-weight: 700; color: #5b6472; padding: 6px 0 5px;
               border-bottom: 1px solid #eef0f3; }}
  .row {{ display: flex; gap: 12px; padding: 8px 10px; margin-top: 6px; border-radius: 8px; }}
  .row.theory {{ background: #eef4ff; border-left: 3px solid #4a7dff; }}
  .row.lab {{ background: #fff4e6; border-left: 3px solid #f08c00; }}
  .row.event {{ background: #f1f3f5; border-left: 3px solid #868e96; }}
  .clock {{ width: 104px; flex: 0 0 104px; font-size: 11px; color: #67707d; padding-top: 3px; }}
  .body {{ flex: 1; min-width: 0; }}
  .line {{ display: flex; align-items: baseline; justify-content: space-between; gap: 14px; }}
  .name {{ font-size: 13px; font-weight: 700; line-height: 1.4; }}
  .place {{ font-size: 13px; font-weight: 600; color: #4b5563; text-align: right;
            white-space: nowrap; }}
  .meta {{ font-size: 11px; color: #8a919c; margin-top: 2px; line-height: 1.45; }}
  .empty {{ font-size: 12px; color: #b3b9c2; padding: 6px 10px; }}
  .legend {{ margin-top: 12px; font-size: 11px; color: #8a919c; }}
  .dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 3px; margin: 0 4px 0 12px; }}
</style></head>
<body><div class="card">
  <h1>第 X 周课表 · XX-XX ~ XX-XX</h1>
  <div class="sub">理论课来自教务系统 · 实验课来自实践教学系统</div>
  {"".join(sections)}
  <div class="legend">
    <span class="dot" style="background:#4a7dff"></span>理论课
    <span class="dot" style="background:#f08c00"></span>实验课
    <span class="dot" style="background:#868e96"></span>临时安排
  </div>
</div></body></html>"""


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    html = build_html()
    html_path = OUT_DIR / "kb-template.html"
    html_path.write_text(html, encoding="utf-8")

    targets = [OUT_DIR / "kb-template.png"]
    if DESKTOP.exists():
        targets.append(DESKTOP / "课表模板.png")

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 820, "height": 900}, device_scale_factor=2)
        page.set_content(html, wait_until="load")
        page.wait_for_timeout(400)
        box = page.evaluate(
            """() => { const r = document.querySelector('.card').getBoundingClientRect();
                       return {x: r.x, y: r.y, w: r.width, h: r.height}; }"""
        )
        pad = 36
        width = 820
        need = int(box["y"] + box["h"] + pad)
        page.set_viewport_size({"width": width, "height": need})
        page.wait_for_timeout(200)
        clip = {
            "x": max(box["x"] - pad, 0),
            "y": max(box["y"] - pad, 0),
            "width": box["w"] + pad * 2,
            "height": box["h"] + pad * 2,
        }
        for target in targets:
            page.screenshot(path=str(target), clip=clip, full_page=True)
            print("written", target)
        browser.close()


if __name__ == "__main__":
    main()
