# -*- coding: utf-8 -*-
"""
作业总结的读写接口（供 AI 定时任务调用）

    python summary.py new                 # 列出「未完成且还没总结」的作业（含题干与附件摘录）
    python summary.py new --json          # 同上，JSON 输出
    python summary.py set <workId> --file s.txt
    python summary.py set <workId> --text "解题思路……"
    python summary.py show <workId>

总结写入 homework.json 的 works[].summary，同时镜像到 data/summaries.json。
"""

import sys
import json
import argparse

from common import (
    now_iso, read_json, write_json, STATE_FILE, PREV_FILE, DATA_DIR, parse_dt, human_left,
)

SUM_FILE = DATA_DIR / "summaries.json"
DONE = ("已交", "已完成", "已提交", "已批阅", "待批阅", "已互评")


def unfinished(st, only_new=False):
    out = []
    for w in st.get("works") or []:
        if any(k in (w.get("status") or "") for k in DONE):
            continue
        if (w.get("detail") or {}).get("hidden"):
            continue
        if only_new and w.get("summary"):
            continue
        out.append(w)
    return out


def cmd_new(args):
    st = read_json(STATE_FILE, {}) or {}
    if not st:
        print("没有数据，先运行 scrape.py")
        return 2
    items = unfinished(st, only_new=True)
    if args.json:
        payload = []
        for w in items:
            d = w.get("detail") or {}
            payload.append({
                "workId": w["workId"],
                "course": w.get("course"),
                "title": w.get("title"),
                "status": w.get("status_raw"),
                "deadline": w.get("deadline"),
                "content": (d.get("content") or "")[:3000],
                "attachments": [{"name": a.get("name"), "local": a.get("local"),
                                 "status": a.get("status")}
                                for a in (d.get("attachments") or [])],
            })
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if not items:
        print("没有需要总结的未完成作业。")
        return 0
    print(f"待总结 {len(items)} 条\n" + "=" * 60)
    for w in items:
        d = w.get("detail") or {}
        print(f"\n[{w['workId']}] {w.get('course')} · {w.get('title')}")
        print(f"  状态：{w.get('status_raw')}　截止：{w.get('deadline') or '无'}")
        if d.get("notes"):
            print(f"  {d['notes']}")
        for a in d.get("attachments") or []:
            print(f"  附件：{a.get('name')}  ({a.get('status')}) {a.get('local') or ''}")
        c = (d.get("content") or "").strip()
        if c:
            print("  题干摘录：")
            for ln in c[:1200].split("\n"):
                print("    " + ln)
    return 0


def _find(st, wid):
    for w in st.get("works") or []:
        if str(w.get("workId")) == str(wid):
            return w
    return None


def cmd_set(args):
    st = read_json(STATE_FILE, {}) or {}
    w = _find(st, args.workId)
    if not w:
        print(f"找不到 workId={args.workId}")
        return 3
    text = args.text
    if args.file:
        text = open(args.file, encoding="utf-8").read()
    if not text:
        print("没有总结内容")
        return 4
    w["summary"] = text.strip()
    w["summary_at"] = now_iso()
    write_json(STATE_FILE, st)

    # 同步写回 prev，避免下一次抓取合并时把总结覆盖掉
    prev = read_json(PREV_FILE, {}) or {}
    for pw in prev.get("works", []):
        if str(pw.get("workId")) == str(args.workId):
            pw["summary"] = w["summary"]
            pw["summary_at"] = w["summary_at"]
            break
    write_json(PREV_FILE, prev)

    mirror = read_json(SUM_FILE, {}) or {}
    mirror[str(args.workId)] = {
        "course": w.get("course"), "title": w.get("title"),
        "summary": w["summary"], "at": w["summary_at"],
    }
    write_json(SUM_FILE, mirror)
    print(f"已写入 {w.get('course')} · {w.get('title')}  ({len(w['summary'])} 字)")
    return 0


def cmd_show(args):
    st = read_json(STATE_FILE, {}) or {}
    w = _find(st, args.workId)
    if not w:
        print("找不到")
        return 3
    print(f"{w.get('course')} · {w.get('title')}")
    print(f"截止：{w.get('deadline') or '无'}")
    print("-" * 60)
    print(w.get("summary") or "（还没有总结）")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("new")
    p1.add_argument("--json", action="store_true")
    p1.set_defaults(func=cmd_new)

    p2 = sub.add_parser("set")
    p2.add_argument("workId")
    p2.add_argument("--text", default="")
    p2.add_argument("--file", default="")
    p2.set_defaults(func=cmd_set)

    p3 = sub.add_parser("show")
    p3.add_argument("workId")
    p3.set_defaults(func=cmd_show)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
