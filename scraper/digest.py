# -*- coding: utf-8 -*-
"""
把 homework.json 渲染成一份可读简报（Markdown），供定时任务播报 / 存档。

用法
    python digest.py            # 打印 + 写入 data/brief_latest.md
    python digest.py --quiet    # 只写文件
"""

import sys
import re
import json
import argparse
import datetime
from pathlib import Path

from common import (
    now, parse_dt, human_left, read_json, write_json,
    STATE_FILE, PENDING_FILE, DATA_DIR, TZ,
)

BRIEF_MD = DATA_DIR / "brief_latest.md"


def load_state():
    st = read_json(STATE_FILE, {}) or {}
    return st


def classify(st):
    works = st.get("works") or []
    t = now()
    urgent, soon, later, overdue = [], [], [], []
    for w in works:
        s = (w.get("status") or "")
        if any(k in s for k in ("已交", "已完成", "已提交", "已批阅", "待批阅", "已互评")):
            continue
        if (w.get("detail") or {}).get("hidden"):
            continue
        # 只保留本学期
        if w.get("semester") and not w.get("in_current_semester", True):
            continue
        dl = parse_dt(w.get("deadline"))
        if not dl:
            later.append(w)
            continue
        left = (dl - t).total_seconds()
        if left < 0:
            overdue.append((w, dl))
        elif left <= 86400:
            urgent.append((w, dl))
        elif left <= 3 * 86400:
            soon.append((w, dl))
        else:
            later.append(w)
    urgent.sort(key=lambda x: x[1])
    soon.sort(key=lambda x: x[1])
    overdue.sort(key=lambda x: x[1], reverse=True)
    later.sort(key=lambda w: w.get("deadline") or "9999")
    return urgent, soon, later, overdue


def fmt_deadline(dl):
    if not dl:
        return "无截止时间"
    return dl.strftime("%m-%d %H:%M") + f"（{human_left(dl)}）"


def line(w, dl=None):
    course = (w.get("course") or "")[:20]
    title = (w.get("title") or "")[:36]
    d = dl or parse_dt(w.get("deadline"))
    s = f"- **{course}** · {title}　　{fmt_deadline(d)}"
    if (w.get("detail") or {}).get("attachments"):
        s += "　📎" + str(len(w["detail"]["attachments"]))
    if w.get("summary"):
        first = w["summary"].strip().split("\n")[0]
        first = re.sub(r"[*#>`]", "", first).strip()
        if first:
            s += f"\n  > {first[:90]}"
    return s


def build(st):
    urgent, soon, later, overdue = classify(st)
    gen = st.get("generated_at") or ""
    status = st.get("status") or "?"

    out = [f"# 学习通作业简报", ""]
    if status != "ok":
        out.append(f"> ⚠️ 数据状态：**{status}** — {st.get('message','')}")
        out.append("")

    sem = st.get("current_semester") or ""
    total_open = len(urgent) + len(soon) + len(later) + len(overdue)
    out.append(f"学期 **{sem}**　未完成 **{total_open}** 条　·　24h 内 **{len(urgent)}**"
               f"　·　3 天内 **{len(soon)}**　·　已过期 **{len(overdue)}**")
    out.append(f"数据时间：{gen}　本学期 {st.get('course_count_current',0)} 门课 / "
               f"{st.get('work_count_current',0)} 条作业")
    out.append("")

    if urgent:
        out.append("## 🔴 24 小时内截止")
        out += [line(w, dl) for w, dl in urgent]
        out.append("")
    if soon:
        out.append("## 🟠 3 天内截止")
        out += [line(w, dl) for w, dl in soon]
        out.append("")
    if later:
        out.append("## 🔵 时间还宽裕")
        out += [line(w) for w in later[:8]]
        out.append("")
    if overdue:
        out.append("## ⚪ 已过期未交")
        out += [line(w, dl) for w, dl in overdue[:5]]
        out.append("")

    if total_open == 0:
        out.append("🎉 **没有未完成的作业。**")
        out.append("")

    # 本轮新增（只看还没做的）
    news = [w for w in (st.get("works") or []) if w.get("is_new")
            and not any(k in (w.get("status") or "")
                        for k in ("已交", "已完成", "已提交", "已批阅", "待批阅", "已互评"))
            and not (w.get("detail") or {}).get("hidden")]
    if news:
        out.append("## 🆕 本轮新发现")
        for w in news[:10]:
            out.append(f"- **{w.get('course')}** · {w.get('title')}"
                       f"　　{fmt_deadline(parse_dt(w.get('deadline')))}")
        out.append("")

    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    st = load_state()
    if not st:
        print("没有数据，请先运行 scrape.py")
        return 2

    md = build(st)
    BRIEF_MD.parent.mkdir(parents=True, exist_ok=True)
    BRIEF_MD.write_text(md, encoding="utf-8")
    if not args.quiet:
        print(md)
        print(f"\n(已写入 {BRIEF_MD})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
