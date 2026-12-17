"""目标平台登记表.

start_url 只是"省得手打"的默认值, 一律可以用 --url 覆盖.
宁可留空, 也不写死一个可能过期的入口.
"""

from __future__ import annotations

from dataclasses import dataclass

from campus import settings


@dataclass(frozen=True)
class Preset:
    key: str
    name: str
    start_url: str | None
    hint: str = ""
    # 每次页面加载前注入的 JS, 用来把站点默认值纠成我们需要的值.
    prep_js: str = ""


# 实践教学系统的角色下拉框默认停在"教师", 登录会报"用户名或密码错误"
_SWUST_ROLE_JS = """
document.addEventListener('DOMContentLoaded', function () {
  var s = document.querySelector('select[name="juese"]');
  if (s) { s.value = '2'; }
});
"""


_PRESETS = [
    # ---------------- 本校 ----------------
    Preset(
        "swust-atrust",
        "西南科技大学 aTrust 门户",
        settings.url("atrust_portal"),
        "统一身份认证走微信扫码 (CAS), 没有密码; 登录后点应用图标跳转到内网系统",
    ),
    Preset(
        "swust-sjjx",
        "实践教学综合管理系统 (实验课)",
        settings.url("sjjx_home"),
        "JSP 站; 学生实际走 aTrust 门户 SSO 进入, 本地 login.jsp 表单不是主路径",
        prep_js=_SWUST_ROLE_JS,
    ),
    Preset(
        "swust-jwxt",
        "西南科技大学教务系统",
        None,
        "入口待确认, 用 --url 指定",
    ),
    # ---------------- 公共平台 ----------------
    Preset(
        "chaoxing",
        "学习通 (超星)",
        settings.url("chaoxing"),
        "登录后进 课程 / 作业 / 考试; 接口域名一般在 mooc1.chaoxing.com",
    ),
    Preset(
        "zhihuishu",
        "智慧树 / 知到",
        settings.url("zhihuishu_home"),
        "知到 App 与智慧树共用账号体系, 可能只需一套采集器",
    ),
    Preset("xuetangx", "学堂在线", settings.url("xuetangx"), ""),
    Preset("duifenyi", "对分易", None, "入口域名待确认, 用 --url 指定"),
    Preset("uplus", "U+", None, "入口待确认, 用 --url 指定"),
]

PRESETS: dict[str, Preset] = {p.key: p for p in _PRESETS}


def get_preset(key: str) -> Preset | None:
    return PRESETS.get(key)
