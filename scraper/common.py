# -*- coding: utf-8 -*-
"""学习通作业流水线 —— 公共配置与工具函数"""

import json
import os
import re
import sys
import datetime
import traceback
from pathlib import Path

# ---------- 路径 ----------
SCRIPTS_DIR = Path(__file__).resolve().parent
# 数据根目录：插件传入 CX_HOME 时用配置目录，直接运行脚本时放在脚本上级目录。
CX_HOME = os.environ.get("CX_HOME")
ROOT = Path(CX_HOME).expanduser().resolve() if CX_HOME else SCRIPTS_DIR.parent
BASE = ROOT.parent

PROFILE_DIR = ROOT / "profile"               # Playwright 持久化配置目录（含登录态）
DATA_DIR = ROOT / "data"
ATTACH_DIR = DATA_DIR / "attachments"
LOG_DIR = ROOT / "logs"
CONFIG_DIR = ROOT / "config"

STATE_FILE = DATA_DIR / "homework.json"      # 挂件读取的唯一数据源
PREV_FILE = DATA_DIR / "homework_prev.json"  # 上一轮快照，用于 diff
PENDING_FILE = DATA_DIR / "pending.jsonl"    # 待播报的变化队列
EVENTS_FILE = DATA_DIR / "events.jsonl"      # 全部事件流水（追加）

STORAGE_STATE = DATA_DIR / "storage_state.json"   # 登录态备份
LOGIN_FLAG = DATA_DIR / "login_ok.flag"
WIDGET_CFG = CONFIG_DIR / "widget.json"

TZ = datetime.timezone(datetime.timedelta(hours=8))

CHANNEL = os.environ.get("CX_CHANNEL", "msedge")   # 用系统已装的 Edge，免下载内核


def ensure_dirs():
    for d in (DATA_DIR, ATTACH_DIR, LOG_DIR, CONFIG_DIR, PROFILE_DIR):
        d.mkdir(parents=True, exist_ok=True)


# ---------- 时间 ----------
def now():
    return datetime.datetime.now(TZ)


def now_iso():
    return now().isoformat(timespec="seconds")


def parse_dt(s):
    """把学习通页面上各种日期写法解析成带时区的 datetime，失败返回 None"""
    if not s:
        return None
    s = str(s).strip()
    # ISO 优先（我们自己写进 json 的就是这种）
    try:
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=TZ)
    except Exception:
        pass
    pats = [
        r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?\s*(\d{1,2})[:：](\d{2})",
        r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?",
        r"(\d{1,2})[-/月](\d{1,2})日?\s*(\d{1,2})[:：](\d{2})",   # 缺年份，按今年/明年猜
    ]
    m = re.search(pats[0], s)
    if m:
        y, mo, d, h, mi = map(int, m.groups())
        return datetime.datetime(y, mo, d, h, mi, tzinfo=TZ)
    m = re.search(pats[1], s)
    if m:
        y, mo, d = map(int, m.groups())
        return datetime.datetime(y, mo, d, 23, 59, tzinfo=TZ)
    m = re.search(pats[2], s)
    if m:
        mo, d, h, mi = map(int, m.groups())
        cur = now()
        dt = datetime.datetime(cur.year, mo, d, h, mi, tzinfo=TZ)
        if dt < cur - datetime.timedelta(days=180):      # 明显在过去 → 明年
            dt = dt.replace(year=cur.year + 1)
        return dt
    return None


def human_left(dt):
    """剩余时间的口语化描述"""
    if dt is None:
        return ""
    delta = dt - now()
    secs = delta.total_seconds()
    if secs < 0:
        return "已过期"
    d = int(secs // 86400)
    h = int(secs % 86400 // 3600)
    m = int(secs % 3600 // 60)
    if d >= 1:
        return f"剩{d}天{h}小时" if h else f"剩{d}天"
    if h >= 1:
        return f"剩{h}小时{m}分"
    return f"剩{m}分钟"


# ---------- 学期 ----------
# 约定：秋季 = 9月 ~ 次年2月，春季 = 3月 ~ 7月。8月归入即将开始的秋季。
def semester_of(dt):
    """返回 (学年起始年, '秋'/'春')"""
    if dt is None:
        return None
    y, m = dt.year, dt.month
    if m >= 9:
        return (y, "秋")
    if m == 8:
        return (y, "秋")
    if m <= 2:
        return (y - 1, "秋")
    return (y, "春")


def semester_key(dt):
    s = semester_of(dt)
    return f"{s[0]}-{s[1]}" if s else ""


def semester_window(dt):
    """该学期的时间范围 (start, end)"""
    s = semester_of(dt)
    if not s:
        return None, None
    y, kind = s
    if kind == "秋":
        start = datetime.datetime(y, 9, 1, tzinfo=TZ)
        end = datetime.datetime(y + 1, 3, 1, tzinfo=TZ)
    else:
        start = datetime.datetime(y, 3, 1, tzinfo=TZ)
        end = datetime.datetime(y, 8, 1, tzinfo=TZ)
    return start, end


def current_semester():
    return semester_key(now())


# ---------- 读写 ----------
def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def append_jsonl(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


# ---------- 日志 ----------
def log(msg, tag="info"):
    line = f"[{now().strftime('%Y-%m-%d %H:%M:%S')}] [{tag}] {msg}"
    try:
        print(line, flush=True)
    except Exception:
        try:
            sys.stdout.write(line + "\n")
            sys.stdout.flush()
        except Exception:
            pass
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_DIR / f"{now():%Y-%m}.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def log_exc(tag="error"):
    log(traceback.format_exc(), tag)


def dump_html(page, name):
    """保存页面 HTML，方便接口改版后重新适配"""
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        p = LOG_DIR / f"{now():%Y%m%d_%H%M%S}_{name}.html"
        p.write_text(page.content(), encoding="utf-8")
        log(f"HTML 快照 -> {p.name}")
        return p
    except Exception:
        log_exc()
        return None


# ---------- 登录态 ----------
def has_login_cookie(ctx):
    names = {"_uid", "uf", "fid", "_d"}
    got = set()
    for c in ctx.cookies():
        if "chaoxing" in (c.get("domain") or "") and c.get("name") in names and c.get("value"):
            got.add(c["name"])
    return "_uid" in got and "uf" in got


def mark_login(ok):
    try:
        if ok:
            LOGIN_FLAG.write_text(now().isoformat(timespec="seconds"), encoding="utf-8")
        elif LOGIN_FLAG.exists():
            LOGIN_FLAG.unlink()
    except Exception:
        pass


# ---------- 浏览器 ----------
def load_storage_cookies():
    """学习通的 _uid / uf / UID / p_auth_token 都是 expires=-1 的会话 cookie，
    浏览器一关就没了。所以每次启动都从 storage_state.json 注回去。"""
    st = read_json(STORAGE_STATE, {}) or {}
    cookies = st.get("cookies") or []
    out = []
    for c in cookies:
        if not c.get("name") or not c.get("domain"):
            continue
        item = {
            "name": c["name"],
            "value": c.get("value", ""),
            "domain": c["domain"],
            "path": c.get("path", "/"),
            "expires": c.get("expires", -1),
            "httpOnly": c.get("httpOnly", False),
            "secure": c.get("secure", False),
            "sameSite": c.get("sameSite", "Lax"),
        }
        out.append(item)
    return out


def save_storage(ctx):
    """抓完把最新 cookie 存回去（学习通会滚动更新 tokten）"""
    try:
        ctx.storage_state(path=str(STORAGE_STATE))
        log(f"登录态已刷新 -> {STORAGE_STATE.name}")
        return True
    except Exception:
        log_exc()
        return False


def launch_context(pw, headless=True, **kw):
    """启动持久化浏览器上下文。用系统 Edge，profile 独立，不碰你日常浏览器。"""
    ensure_dirs()
    opts = dict(
        user_data_dir=str(PROFILE_DIR),
        channel=CHANNEL,
        headless=headless,
        viewport={"width": 1440, "height": 900} if headless else None,
        accept_downloads=True,
        args=["--disable-blink-features=AutomationControlled"],
        locale="zh-CN",
        timezone_id="Asia/Shanghai",
    )
    opts.update(kw)
    ctx = pw.chromium.launch_persistent_context(**opts)
    ctx.set_default_timeout(30000)

    # 会话 cookie 注入
    cookies = load_storage_cookies()
    if cookies:
        try:
            ctx.add_cookies(cookies)
            log(f"已注入 {len(cookies)} 条 cookie（含会话级）")
        except Exception as e:
            log(f"cookie 注入失败：{e}", "warn")
    return ctx
