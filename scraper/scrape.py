# -*- coding: utf-8 -*-
"""
抓取学习通「我学的课」全部作业 -> data/homework.json   （只读，不提交任何东西）

链路（全部走 HTTP，不渲染页面，45 门课约 30~60 秒）
    1. POST /mooc-ans/visit/courselistdata      -> 我学的课列表
    2. GET  /mooc-ans/visit/stucoursemiddle     -> 每门课的 workEnc
    3. GET  /mooc2/work/list?enc=workEnc        -> 作业列表（标题 / 状态 / workId）
    4. GET  /mooc-ans/mooc2/work/task?...       -> 仅「未完成」的作业详情（截止时间 / 题干 / 附件）

用法
    python scrape.py                  # 全量
    python scrape.py --max-courses 3  # 调试
    python scrape.py --no-details     # 只抓列表，不抓详情
"""

import sys
import os
import re
import json
import time
import random
import datetime
import argparse
from urllib.parse import urlparse, parse_qs, unquote
from html import unescape

from lxml import html as LH
from playwright.sync_api import sync_playwright

from common import (
    log, log_exc, ensure_dirs, launch_context, has_login_cookie, mark_login,
    read_json, write_json, append_jsonl, dump_html, parse_dt, now_iso,
    save_storage, STATE_FILE, PREV_FILE, PENDING_FILE, EVENTS_FILE,
    LOG_DIR, ATTACH_DIR, DATA_DIR, TZ, now, semester_key, current_semester,
)

COURSE_LIST_API = "https://mooc1.chaoxing.com/mooc-ans/visit/courselistdata"
COURSE_META_API = "https://mooc1-api.chaoxing.com/mycourse/backclazzdata?view=json&rss=1"
MIDDLE_URL = ("https://mooc1.chaoxing.com/mooc-ans/visit/stucoursemiddle"
              "?courseid={cid}&clazzid={clid}&vc=1&cpi={cpi}&ismooc2=1&v=2")
WORK_LIST_URL = ("https://mooc1.chaoxing.com/mooc2/work/list"
                 "?courseId={cid}&classId={clid}&cpi={cpi}&ut=s&enc={wenc}&pageSize=200")
EXAM_LIST_URL = ("https://mooc1.chaoxing.com/exam-ans/mooc2/exam/exam-list"
                 "?courseid={cid}&clazzid={clid}&cpi={cpi}&ut=s&enc={eenc}")

DONE_WORDS = ("已完成", "已提交", "已交", "待批阅", "已批阅", "已评分", "互评")
TODO_WORDS = ("未完成", "未提交", "未交", "未开始", "待做", "未作答")

# 明显不是课程的条目，直接跳过
SKIP_NAME = re.compile(r"(调查|问卷|答题活动|测验$|讲座|招聘|宣讲|测评|统计表|反馈)")

# 并发锁：Windows 计划任务和 DSH 定时任务是同一分钟，不锁会抢同一个浏览器配置
LOCK_FILE = DATA_DIR / "scrape.lock"
LOCK_TTL = 15 * 60          # 超过 15 分钟的锁视为残留

# 触发反爬时的特征
BLOCK_MARK = "antispiderShowVerify"


def acquire_lock():
    try:
        if LOCK_FILE.exists():
            age = time.time() - LOCK_FILE.stat().st_mtime
            if age < LOCK_TTL:
                return False
        LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
        return True
    except Exception:
        return True


def release_lock():
    try:
        LOCK_FILE.unlink()
    except Exception:
        pass


def polite(lo=0.7, hi=1.6):
    """随机停顿，别把学习通打急了"""
    time.sleep(random.uniform(lo, hi))


def is_blocked(resp):
    try:
        return BLOCK_MARK in (resp.url or "") or "antispider" in (resp.url or "")
    except Exception:
        return False


def is_blocked_text(t):
    return BLOCK_MARK in (t or "") or "验证码" in (t or "")[:3000] and "antispider" in (t or "")


def norm_status(s):
    s = (s or "").strip()
    if not s:
        return "未知"
    for w in DONE_WORDS:
        if w in s:
            return "已完成"
    for w in TODO_WORDS:
        if w in s:
            return "未完成"
    return s


def is_done(status):
    return norm_status(status) == "已完成"


# ---------------------------------------------------------------- 登录
def check_login(ctx):
    try:
        r = ctx.request.get("https://i.chaoxing.com/base", timeout=25000)
        if "passport2" in (r.url or ""):
            return False
        return has_login_cookie(ctx)
    except Exception as e:
        log(f"登录检查异常：{e}", "warn")
        return False


# ---------------------------------------------------------------- 课程
def _parse_meta(data):
    """从 backclazzdata 的 JSON 里抽出课程元信息（含置顶标记）"""
    meta = {}
    for ch in (data or {}).get("channelList", []):
        ct = ch.get("content", {}) or {}
        cr = ct.get("course", {}) or {}
        d0 = (cr.get("data") or [{}])[0]
        cid = str(d0.get("id") or "")
        clid = str(ch.get("key") or ct.get("id") or "")
        if not (cid and clid):
            continue
        ts = d0.get("createtime")
        anchor = None
        if ts:
            try:
                anchor = datetime.datetime.fromtimestamp(ts / 1000, TZ)
            except Exception:
                anchor = None
        meta[(cid, clid)] = {
            "anchor": anchor,
            "teacher": str(d0.get("teacherfactor") or "").strip(),
            "name": str(d0.get("name") or "").strip(),
            # 置顶：学习通的课程置顶标记
            "pinned": str(ch.get("topsign", "0")) == "1",
        }
    return meta


def fetch_course_meta(ctx):
    """课程元信息：开课时间、教师、置顶。网络失败时回退到缓存文件。"""
    try:
        r = ctx.request.get(COURSE_META_API, timeout=25000)
        if not is_blocked(r):
            data = r.json()
            try:
                write_json(DATA_DIR / "courses_raw.json", data)
            except Exception:
                pass
            meta = _parse_meta(data)
            log(f"课程元信息：{len(meta)} 条（置顶 "
                f"{sum(1 for v in meta.values() if v['pinned'])} 门）")
            return meta
        log("课程元信息被反爬拦截，改用缓存", "warn")
    except Exception as e:
        log(f"课程元信息获取失败：{e}", "warn")

    cached = read_json(DATA_DIR / "courses_raw.json", None)
    if cached:
        meta = _parse_meta(cached)
        log(f"课程元信息：用缓存 {len(meta)} 条（置顶 "
            f"{sum(1 for v in meta.values() if v['pinned'])} 门）", "warn")
        return meta
    return {}


def apply_pinned(per_course, meta):
    """把置顶标记写进课程记录"""
    for c in per_course:
        m = meta.get((c["courseId"], c["classId"])) or {}
        c["pinned"] = bool(m.get("pinned"))
    return per_course


def fetch_course_list(ctx):
    r = ctx.request.post(
        COURSE_LIST_API,
        form={"courseType": "1", "courseFolderId": "0", "baseEducation": "0",
              "superstarClass": "", "courseFolderSize": "0"},
        timeout=30000,
    )
    if is_blocked(r):
        log("⚠️ 触发学习通反爬验证（请求太密），本轮放弃，保留上一次数据", "error")
        return []
    html = r.text()
    if "passport2" in (r.url or "") or "用户登录" in html[:4000]:
        log("课程列表被重定向到登录页：登录态已失效", "error")
        return None
    if is_blocked_text(html) or len(html) < 500:
        log(f"课程列表返回异常（HTTP {r.status}，{len(html)} 字节）", "error")
        return []
    try:
        tree = LH.fromstring(html)
    except Exception:
        log_exc()
        return []

    out, seen = [], set()
    for li in tree.xpath("//li[.//a[contains(@href,'stucoursemiddle')]]"):
        a = li.xpath(".//a[contains(@href,'stucoursemiddle')]")[0]
        q = parse_qs(urlparse(a.get("href")).query)
        cid = (q.get("courseid") or [""])[0]
        clid = (q.get("clazzid") or [""])[0]
        cpi = (q.get("cpi") or [""])[0]
        if not (cid and clid) or (cid, clid) in seen:
            continue
        seen.add((cid, clid))

        name_el = li.xpath(".//*[contains(@class,'course-name')]")
        name = " ".join(name_el[0].text_content().split()) if name_el else ""
        if not name:
            name = " ".join(li.text_content().split())[:40]
        # 去掉 UI 前缀
        name = re.sub(r"^(移动到|退课|进入课程)\s*", "", name).strip()

        teacher_el = li.xpath(".//*[contains(@class,'course-teacher') or contains(@class,'teacher')]")
        teacher = " ".join(teacher_el[0].text_content().split()) if teacher_el else ""

        start_txt = ""
        m = re.search(r"开课时间[:：]\s*([0-9\-\.]+)", " ".join(li.text_content().split()))
        if m:
            start_txt = m.group(1)

        out.append({
            "courseId": cid, "classId": clid, "cpi": cpi,
            "name": name or f"课程{cid}", "teacher": teacher[:20],
            "start": start_txt,
        })
    log(f"我学的课：{len(out)} 门")
    return out


# ---------------------------------------------------------------- 作业列表
def get_work_enc(ctx, c):
    url = MIDDLE_URL.format(cid=c["courseId"], clid=c["classId"], cpi=c["cpi"])
    try:
        r = ctx.request.get(url, timeout=25000)
        m = re.search(r'id="workEnc"[^>]*value="([^"]+)"', r.text())
        return m.group(1) if m else ""
    except Exception as e:
        log(f"  workEnc 获取失败：{e}", "warn")
        return ""


def parse_work_list(html, c):
    try:
        tree = LH.fromstring(html)
    except Exception:
        return []
    works = []
    for li in tree.xpath("//li[@data and contains(@onclick,'goTask')]"):
        data = unescape(li.get("data") or "")
        q = parse_qs(urlparse(data).query)
        wid = (q.get("workId") or [""])[0]
        if not wid:
            continue
        title = ""
        te = li.xpath(".//p[contains(@class,'overHidden2')]")
        if te:
            title = " ".join(te[0].text_content().split())
        if not title:
            aria = li.get("aria-label") or ""
            title = aria.split(";")[0].strip()
        st = li.xpath(".//p[contains(@class,'status')]")
        status = " ".join(st[0].text_content().split()) if st else ""

        works.append({
            "workId": wid,
            "course": c["name"],
            "courseId": c["courseId"],
            "classId": c["classId"],
            "title": title or f"作业{wid}",
            "status": norm_status(status) or "未知",
            "status_raw": status,
            "url": data,
            "answerId": (q.get("answerId") or [""])[0],
        })
    return works


def fetch_works(ctx, c):
    wenc = get_work_enc(ctx, c)
    if not wenc:
        return [], False
    url = WORK_LIST_URL.format(cid=c["courseId"], clid=c["classId"], cpi=c["cpi"], wenc=wenc)
    try:
        r = ctx.request.get(url, timeout=25000)
        html = r.text()
        if "无权限" in html or len(html) < 500:
            log(f"  [{c['name']}] 作业列表无权限", "warn")
            return [], False
        return parse_work_list(html, c), True
    except Exception as e:
        log(f"  [{c['name']}] 作业列表异常：{e}", "warn")
        return [], False


# ---------------------------------------------------------------- 考试列表
def parse_exam_list(html, c, list_url):
    """解析 exam-list 页面里的考试条目"""
    try:
        tree = LH.fromstring(html)
    except Exception:
        return []
    exams = []
    for li in tree.xpath("//div[contains(@class,'bottomList')]//li"):
        title_el = li.xpath(".//p[contains(@class,'overHidden2')]")
        status_el = li.xpath(".//p[contains(@class,'status')]")
        onclick = ""
        for el in li.xpath(".//*[@onclick]"):
            oc = el.get("onclick") or ""
            if "goTest(" in oc or "viewExamAnswer(" in oc:
                onclick = oc
                break
        title = " ".join(title_el[0].text_content().split()) if title_el else ""
        status_raw = " ".join(status_el[0].text_content().split()) if status_el else ""
        if not title:
            continue

        exam_id = ""
        m = re.search(r"goTest\(([^)]*)\)", onclick)
        if m:
            args = [a.strip().strip("'\"") for a in m.group(1).split(",")]
            if len(args) > 1:
                exam_id = args[1]
        else:
            m = re.search(r"viewExamAnswer\(([^)]*)\)", onclick)
            if m:
                args = [a.strip().strip("'\"") for a in m.group(1).split(",")]
                if args:
                    exam_id = args[0]
        if not exam_id:
            continue

        dl = None
        dm = re.search(r"(\d{4}-\d{2}-\d{2}\s+\d{1,2}:\d{2}(?::\d{2})?)", onclick)
        if dm:
            dl = parse_dt(dm.group(1))

        time_el = li.xpath(".//*[contains(@class,'time')]")
        time_text = " ".join(time_el[0].text_content().split()) if time_el else ""
        tip_el = li.xpath(".//*[contains(@class,'span_tip')]")
        tip = " ".join(tip_el[0].text_content().split()) if tip_el else ""

        exams.append({
            "type": "exam",
            "examId": exam_id,
            "courseId": c["courseId"],
            "classId": c["classId"],
            "course": c["name"],
            "title": title,
            "status": norm_status(status_raw) or "未知",
            "status_raw": status_raw,
            "deadline": dl.isoformat(timespec="seconds") if dl else "",
            "time_text": time_text,
            "tip": tip,
            "url": list_url,
        })
    return exams


def get_exam_enc(ctx, c):
    mid = MIDDLE_URL.format(cid=c["courseId"], clid=c["classId"], cpi=c["cpi"])
    try:
        r = ctx.request.get(mid, timeout=25000)
        m = re.search(r'id="examEnc"[^>]*value="([^"]+)"', r.text())
        return m.group(1) if m else ""
    except Exception as e:
        log(f"  examEnc 获取失败：{e}", "warn")
        return ""


def fetch_exams(ctx, c):
    eenc = get_exam_enc(ctx, c)
    if not eenc:
        return [], False
    url = EXAM_LIST_URL.format(cid=c["courseId"], clid=c["classId"], cpi=c["cpi"], eenc=eenc)
    try:
        r = ctx.request.get(url, timeout=25000)
        html = r.text()
        if "passport2" in (r.url or "") or len(html) < 500:
            return [], False
        return parse_exam_list(html, c, url), True
    except Exception as e:
        log(f"  [{c['name']}] 考试列表异常：{e}", "warn")
        return [], False


# ---------------------------------------------------------------- 作业详情
ATTACH_EXT = (".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx",
              ".zip", ".rar", ".7z", ".txt", ".md", ".png", ".jpg", ".jpeg",
              ".gif", ".bmp", ".mp4", ".csv")


def resolve_md(s, anchor=None):
    """『09-24 23:55』这种不带年份的时间。

    规则：默认当年；若是 1~2 月且当前处在 9~12 月，则算作下一年。
    这样 9月–次年2月的秋季学期、3月–7月的春季学期都能覆盖，
    也不用每年手动改年份。
    """
    m = re.search(r"(\d{1,2})[-/月](\d{1,2})日?\s*(\d{1,2})[:：](\d{2})", s or "")
    if not m:
        return None
    mo, d, h, mi = map(int, m.groups())
    cur = now()
    year = cur.year
    if mo <= 2 and cur.month >= 9:
        year += 1
    try:
        return datetime.datetime(year, mo, d, h, mi, tzinfo=TZ)
    except ValueError:
        return None


def refresh_dates(merged):
    """用详情页里的『作答时间』重新算截止/开始时间（覆盖旧的错误年份）"""
    fixed = 0
    for w in merged:
        d = w.get("detail") or {}
        et = d.get("end_text") or ""
        if et:
            dt = resolve_md(et)
            if dt:
                new = dt.isoformat(timespec="seconds")
                if w.get("deadline") != new:
                    fixed += 1
                w["deadline"] = new
        st = d.get("start_text") or ""
        if st:
            sdt = resolve_md(st)
            if sdt:
                d["start"] = sdt.isoformat(timespec="seconds")
        if not w.get("deadline"):
            w["deadline"] = d.get("deadline", "")
    if fixed:
        log(f"重新校准时区/年份：{fixed} 条作业的截止时间已更新")
    return merged


def fetch_detail(ctx, w, anchor=None):
    """打开作业详情页，取截止时间、题干文本、附件链接"""
    url = w.get("url")
    if not url:
        return {}
    try:
        r = ctx.request.get(url, timeout=30000)
        if is_blocked(r):
            return {"blocked": True}
        html = r.text()
        if len(html) < 800:
            return {}
    except Exception as e:
        log(f"    详情异常：{e}", "warn")
        return {}

    detail = {"fetched_at": now_iso(), "kind": "作业"}

    # —— 互评页（往期遗留，不是真作业）——
    if "互评" in html and len(html) < 9000:
        detail["kind"] = "互评"
        detail["hidden"] = True
        detail["reason"] = "作业互评（往期）"
        m = re.search(r"互评时间[:：]([^<]{0,40})", html)
        if m:
            detail["note"] = m.group(1).strip()
        return detail

    # —— 作答时间：XX 至 XX ——
    m = re.search(r"作答时间[:：]\s*<em>([^<]+)</em>\s*至\s*<em>([^<]+)</em>", html)
    if not m:
        m = re.search(r"作答时间[:：]\s*([^<]{4,20})</em>\s*至\s*<em>([^<]{4,20})", html)
    if m:
        s_txt, e_txt = m.group(1).strip(), m.group(2).strip()
        detail["start_text"] = s_txt
        detail["end_text"] = e_txt
        dl = resolve_md(e_txt, anchor)
        if dl:
            detail["deadline"] = dl.isoformat(timespec="seconds")
        st = resolve_md(s_txt, anchor)
        if st:
            detail["start"] = st.isoformat(timespec="seconds")

    # —— 题目正文 ——
    try:
        tree = LH.fromstring(html)
        nodes = tree.xpath("//*[contains(@class,'questionLi') or contains(@class,'TiMu') "
                           "or contains(@class,'mark_item') or contains(@class,'question-title')]")
        chunks, seen = [], set()
        for n in nodes:
            t = " ".join(n.text_content().split())
            if not t or t in seen:
                continue
            seen.add(t)
            chunks.append(t)
        text = "\n".join(chunks)
        if not text.strip():
            body = tree.xpath("//body")
            text = " ".join(body[0].text_content().split()) if body else ""
        detail["content"] = re.sub(r"\s{2,}", " ", text)[:4000]
    except Exception:
        pass

    # —— 附件（iframe module=insertAttach，带 objectid / filename）——
    try:
        from attach import collect_attachments
        atts = collect_attachments(html)
        if atts:
            detail["attachments"] = atts
    except Exception:
        log_exc()

    try:
        (LOG_DIR / f"work_{w['workId']}.html").write_text(html, encoding="utf-8")
    except Exception:
        pass
    return detail


# ---------------------------------------------------------------- 合并
def merge(prev_works, new_works):
    # 总结以 summaries.json 为准：即使 prev 里丢了（被抓取覆盖），也能从镜像补回
    mirror = read_json(DATA_DIR / "summaries.json", {}) or {}
    prev = {(w["courseId"], w["workId"]): w for w in prev_works}
    merged = []
    for w in new_works:
        k = (w["courseId"], w["workId"])
        old = prev.get(k) or {}
        item = dict(w)
        item["first_seen"] = old.get("first_seen") or now_iso()
        item["last_change"] = old.get("last_change") or item["first_seen"]
        m = mirror.get(str(w["workId"])) or {}
        item["summary"] = old.get("summary") or m.get("summary", "")
        item["summary_at"] = old.get("summary_at") or m.get("at", "")
        item["detail"] = w.get("detail") or old.get("detail") or {}
        changes = []
        if old and old.get("status") != item.get("status"):
            changes.append(f"状态 {old.get('status')} → {item.get('status')}")
        if old and old.get("title") != item.get("title"):
            changes.append("标题改动")
        item["is_new"] = not old
        item["changes"] = changes if old else ["首次发现"]
        if not old:
            item["first_seen"] = now_iso()
        elif changes:
            item["last_change"] = now_iso()
        merged.append(item)

    new_keys = {(w["courseId"], w["workId"]) for w in merged}
    for k, old in prev.items():
        if k not in new_keys:
            merged.append({**old, "changes": ["本轮未出现"], "is_new": False})
    return merged


def queue_events(prev_works, merged):
    prev_keys = {(w["courseId"], w["workId"]) for w in prev_works}
    for w in merged:
        if not (w.get("is_new") or w.get("changes")):
            continue
        if w.get("is_new") and (w["courseId"], w["workId"]) in prev_keys:
            continue
        ev = {"at": now_iso(), "type": "new" if w.get("is_new") else "change",
              "course": w["course"], "title": w["title"],
              "deadline": (w.get("detail") or {}).get("deadline", ""),
              "status": w["status"], "changes": w.get("changes", [])}
        append_jsonl(PENDING_FILE, ev)
        append_jsonl(EVENTS_FILE, ev)


def apply_semester(merged, per_course):
    """给作业和课程打学期标签，返回当前学期 key"""
    cur_sem = current_semester()
    for w in merged:
        d = w.get("detail") or {}
        ref = (parse_dt(w.get("deadline"))
               or parse_dt(d.get("start"))
               or parse_dt(d.get("start_text")))
        w["_sem"] = semester_key(ref)

    from collections import Counter
    course_sem = {}
    for w in merged:
        if w["_sem"]:
            course_sem.setdefault((w["courseId"], w["classId"]), Counter())[w["_sem"]] += 1
    course_sem = {k: v.most_common(1)[0][0] for k, v in course_sem.items()}

    for w in merged:
        csem = course_sem.get((w["courseId"], w["classId"]), "")
        w["semester"] = w["_sem"] or csem
        w.pop("_sem", None)
        w["in_current_semester"] = (w["semester"] == cur_sem) or (w["semester"] == "")

    for c in per_course:
        csem = course_sem.get((c["courseId"], c["classId"]), "")
        c["semester"] = csem
        c["sem_evidence"] = "dated" if csem else ("works" if c.get("work_count") else "empty")
        c["sem_work_count"] = sum(
            1 for w in merged
            if w["courseId"] == c["courseId"] and w["classId"] == c["classId"]
            and w["in_current_semester"])
        c["open_current"] = sum(
            1 for w in merged
            if w["courseId"] == c["courseId"] and w["classId"] == c["classId"]
            and w["in_current_semester"] and not is_done(w["status"])
            and not (w.get("detail") or {}).get("hidden"))
        # 有日期证据 → 按学期判；有作业但无日期 → 默认纳入；零作业 → 无法判断，不算当前
        if csem:
            c["current"] = (csem == cur_sem)
        else:
            c["current"] = c.get("work_count", 0) > 0
    return cur_sem


def build_state(merged, per_course, cur_sem, exams=None):
    exams = list(exams or [])
    todo = [w for w in merged if not is_done(w["status"])
            and not (w.get("detail") or {}).get("hidden")]
    todo.sort(key=lambda w: w.get("deadline") or "9999")
    todo_cur = [w for w in todo if w.get("in_current_semester")]
    cur_courses = [c for c in per_course if c.get("current")]
    return {
        "status": "ok",
        "generated_at": now_iso(),
        "current_semester": cur_sem,
        "course_count": len(per_course),
        "course_count_current": len(cur_courses),
        "pinned_count": sum(1 for c in per_course if c.get("pinned")),
        "work_count": len(merged),
        "work_count_current": sum(1 for w in merged if w.get("in_current_semester")),
        "open_count": len(todo),
        "open_count_current": len(todo_cur),
        "exam_count": len(exams),
        "exam_open_count": sum(1 for e in exams if not is_done(e.get("status"))),
        "courses": per_course,
        "works": merged,
        "exams": exams,
    }, cur_courses, todo_cur


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-courses", type=int, default=0)
    ap.add_argument("--no-details", action="store_true")
    ap.add_argument("--attach", action="store_true", help="同时下载作业附件")
    ap.add_argument("--offline", action="store_true",
                    help="不联网，用 homework_prev.json 的缓存重算学期与数据")
    ap.add_argument("--max-details", type=int, default=30,
                    help="每轮最多抓多少条详情（增量补齐，避免一次打太猛）")
    args = ap.parse_args()

    ensure_dirs()
    if not acquire_lock():
        log("已有另一个抓取进程在跑，本轮跳过（避免抢同一个浏览器配置）", "warn")
        return 0

    prev = read_json(PREV_FILE, {}) or {}
    prev_works = prev.get("works", [])

    if args.offline:
        merged = prev.get("works", [])
        per_course = prev.get("courses", [])
        if not merged:
            log("没有缓存可以重建", "error")
            return 5
        cached_meta = read_json(DATA_DIR / "courses_raw.json", None)
        if cached_meta:
            apply_pinned(per_course, _parse_meta(cached_meta))
        # 离线重建时也只用置顶课
        pins = [c for c in per_course if c.get("pinned")]
        if pins:
            per_course = pins
            keep = {(c["courseId"], c["classId"]) for c in pins}
            merged = [w for w in merged if (w["courseId"], w["classId"]) in keep]
        refresh_dates(merged)
        cur_sem = apply_semester(merged, per_course)
        exams = prev.get("exams", [])
        state, cur_courses, todo_cur = build_state(merged, per_course, cur_sem, exams)
        state["generated_at"] = prev.get("generated_at") or state["generated_at"]
        write_json(STATE_FILE, state)
        log(f"[离线重建] {len(per_course)} 门课 / {len(merged)} 条作业")
        log(f"本学期（{cur_sem}）：{len(cur_courses)} 门课 / "
            f"{state['work_count_current']} 条作业 / {len(todo_cur)} 条未完成")
        for c in cur_courses:
            log(f"   · {c['name'][:26]:<28} {c['sem_work_count']:>3} 条")
        return 0

    with sync_playwright() as pw:
        ctx = launch_context(pw, headless=True)

        if not check_login(ctx):
            log("登录态失效", "error")
            mark_login(False)
            keep = dict(prev) if prev else {}
            keep.update({"status": "login_required",
                         "message": "登录已失效，请点击面板里的「登录」按钮重新登录"})
            write_json(STATE_FILE, keep)
            ctx.close()
            return 3

        courses = fetch_course_list(ctx)
        if courses is None:
            log("登录态失效（课程列表被重定向到登录页）", "error")
            mark_login(False)
            keep = dict(prev) if prev else {}
            keep.update({"status": "login_required",
                         "message": "登录已失效，请点击面板里的「登录」按钮重新登录"})
            write_json(STATE_FILE, keep)
            ctx.close()
            return 3
        if not courses:
            # 绝不清空已有数据，挂件继续显示上一次的结果
            keep = dict(prev) if prev else {}
            keep.update({"status": "stale",
                         "message": "本轮没拿到数据（可能被限流），显示的是上一次结果"})
            write_json(STATE_FILE, keep)
            ctx.close()
            return 4

        meta = fetch_course_meta(ctx)
        for c in courses:
            m = meta.get((c["courseId"], c["classId"])) or {}
            if not c.get("teacher") and m.get("teacher"):
                c["teacher"] = m["teacher"]
            c["_anchor"] = m.get("anchor")
            c["pinned"] = bool(m.get("pinned"))

        courses = [c for c in courses if not SKIP_NAME.search(c["name"] or "")]
        # 只抓置顶课程：请求量从 ~90 次降到 ~10 次，避免触发反爬
        pinned_only = [c for c in courses if c.get("pinned")]
        if pinned_only:
            log(f"只抓置顶课程：{len(pinned_only)} / {len(courses)} 门")
            courses = pinned_only
        else:
            log("没有检测到置顶课程，退化为抓全部（建议去学习通里置顶当前课程）", "warn")
        if args.max_courses:
            courses = courses[:args.max_courses]
        log(f"待抓课程：{len(courses)} 门")

        all_works, all_exams, per_course = [], [], []
        for i, c in enumerate(courses, 1):
            if i > 1:
                polite(0.25, 0.6)
            ws, ok = fetch_works(ctx, c)
            exs, eok = fetch_exams(ctx, c)
            log(f"[{i}/{len(courses)}] {c['name'][:24]}  ->  {len(ws)} 条作业"
                + ("" if ok else "  (作业失败)")
                + f" / {len(exs)} 场考试" + ("" if eok else " (考试失败)"))
            per_course.append({**{k: v for k, v in c.items() if k != "_anchor"},
                               "work_count": len(ws), "ok": ok,
                               "exam_count": len(exs), "exam_ok": eok})
            all_works.extend(ws)
            all_exams.extend(exs)

        # 详情：全部作业都要（有了截止时间才能判学期），有缓存则复用
        if not args.no_details:
            anchors = {(c["courseId"], c["classId"]): c.get("_anchor") for c in courses}
            prev_map = {(p["courseId"], p["workId"]): p for p in prev_works}
            need = []
            for w in all_works:
                old = prev_map.get((w["courseId"], w["workId"]))
                if old and old.get("detail") and old.get("status_raw") == w.get("status_raw"):
                    w["detail"] = old["detail"]        # 没变化，复用旧详情
                else:
                    need.append(w)
            need.sort(key=lambda w: (is_done(w["status"]), w.get("first_seen") or ""))
            log(f"作业 {len(all_works)} 条，其中 {len(need)} 条需要抓详情"
                f"（本轮上限 {args.max_details}，其余下次补齐）")
            blocked = False
            for j, w in enumerate(need[:args.max_details], 1):
                if j > 1:
                    polite()
                d = fetch_detail(ctx, w, anchors.get((w["courseId"], w["classId"])))
                if d.get("blocked"):
                    log("⚠️ 触发学习通反爬验证，停止本轮详情抓取", "error")
                    blocked = True
                    break
                if d:
                    w["detail"] = d
                    log(f"    [{j}/{min(len(need), args.max_details)}] {w['title'][:24]}  "
                        f"截止={(d.get('deadline') or d.get('note') or '?')[:17]}"
                        f"  附件={len(d.get('attachments') or [])}")
                    if args.attach and d.get("attachments"):
                        from attach import download_attachment
                        for a in d["attachments"]:
                            if a.get("status") in ("ok", "cached"):
                                continue
                            download_attachment(ctx, w["workId"], a, referer=w.get("url", ""))
            if blocked:
                log("已保存本轮已抓到的数据，剩余的下次继续", "warn")
        save_storage(ctx)
        ctx.close()

    merged = merge(prev_works, all_works)
    # 只保留本轮实际抓取的课程（置顶课）的作业，旧的其他课一律丢掉
    keep = {(c["courseId"], c["classId"]) for c in per_course}
    merged = [w for w in merged if (w["courseId"], w["classId"]) in keep]
    refresh_dates(merged)

    # ---------- 学期归属 ----------
    cur_sem = apply_semester(merged, per_course)

    # 考试：抓取失败的课程沿用上一次的结果
    prev_exams = prev.get("exams", [])
    failed = {(c["courseId"], c["classId"]) for c in per_course if not c.get("exam_ok")}
    if failed and prev_exams:
        all_exams.extend(e for e in prev_exams
                         if (e.get("courseId"), e.get("classId")) in failed)
    seen_exams, uniq_exams = set(), []
    for e in all_exams:
        k = (e.get("courseId"), e.get("examId"))
        if k in seen_exams:
            continue
        seen_exams.add(k)
        uniq_exams.append(e)
    prev_exam_map = {(e.get("courseId"), e.get("examId")): e for e in prev_exams}
    for e in uniq_exams:
        olde = prev_exam_map.get((e.get("courseId"), e.get("examId"))) or {}
        e["first_seen"] = olde.get("first_seen") or e.get("first_seen") or now_iso()
        e["last_change"] = olde.get("last_change") or e["first_seen"]
    all_exams = uniq_exams

    queue_events(prev_works, merged)
    state, cur_courses, todo_cur = build_state(merged, per_course, cur_sem, all_exams)

    write_json(STATE_FILE, state)
    write_json(PREV_FILE, {"generated_at": now_iso(), "courses": per_course,
                           "works": merged, "exams": all_exams})

    log(f"完成：{len(per_course)} 门课 / {len(merged)} 条作业 / {len(all_exams)} 场考试 / {state['open_count']} 条未完成")
    log(f"本学期（{cur_sem}）：{len(cur_courses)} 门课 / "
        f"{state['work_count_current']} 条作业 / {len(todo_cur)} 条未完成 / "
        f"{state['exam_open_count']} 场待考")
    for c in cur_courses:
        log(f"   · {c['name'][:26]:<28} {c['sem_work_count']:>3} 条")
    for w in todo_cur[:5]:
        log(f"   ▸ {w['course'][:16]} | {w['title'][:24]} | {w.get('deadline') or '无截止'}")
    for e in all_exams:
        if not is_done(e.get("status")):
            log(f"   ▸ 考试 {e.get('course','')[:16]} | {e.get('title','')[:24]} | {e.get('deadline') or '无截止'}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception:
        log_exc()
        # 绝不清空已有数据：出错时保留上一次的结果
        prev = read_json(PREV_FILE, {}) or {}
        keep = dict(prev) if prev else {}
        keep.update({"status": "error",
                     "message": "抓取异常，见 logs/（显示的是上一次的数据）"})
        write_json(STATE_FILE, keep)
        sys.exit(1)
    finally:
        release_lock()
