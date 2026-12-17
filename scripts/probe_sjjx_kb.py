"""临时探测: 实践教学学生课表."""

import re

from campus.adapters.sjjx import notices

client = notices._client()
resp = client.get(notices.INDEX)
html = resp.text
print("LEN:", len(html))

# 所有 table 的 class / id / 首个表头
for m in re.finditer(r"<table([^>]*)>(.*?)</table>", html, re.S | re.I):
    attrs = " ".join(m.group(1).split())[:120]
    inner = m.group(2)
    heads = re.findall(r"<th[^>]*>(.*?)</th>", inner, re.S)
    heads = [" ".join(re.sub(r"<[^>]+>", "", h).split())[:12] for h in heads][:10]
    rows = len(re.findall(r"<tr", inner))
    print(f"TABLE {attrs} rows={rows} heads={heads}")

# 课表区域文本
i = html.find("学生课表")
print("CTX:", " ".join(html[i:i + 1200].split())[:1000])
