# -*- coding: utf-8 -*-
"""
首次登录 / 重新登录 学习通。

运行后会弹出一个 Edge 窗口，停在超星登录页。
请你自己在里面输入手机号 + 密码登录（有图形验证码也请在窗口里填）。
脚本检测到登录成功就自动保存登录态并退出。

用法：
    python login.py            # 正常登录等待
    python login.py --timeout 900
"""

import sys
import time
import json
import argparse

from playwright.sync_api import sync_playwright

from common import (
    log, log_exc, ensure_dirs, launch_context, has_login_cookie,
    mark_login, STORAGE_STATE, PROFILE_DIR, now_iso, write_json,
)

LOGIN_URL = "https://passport2.chaoxing.com/login?fid=&refer=http%3A%2F%2Fi.chaoxing.com"
HOME_URL = "https://i.chaoxing.com/base"
COURSE_LIST_API = "https://mooc1.chaoxing.com/mooc-ans/visit/courselistdata"


def session_ok(ctx):
    """真正校验登录态：课程列表能拿到（不是被重定向回登录页）才算登录成功"""
    try:
        r = ctx.request.post(
            COURSE_LIST_API,
            form={"courseType": "1", "courseFolderId": "0", "baseEducation": "0",
                  "superstarClass": "", "courseFolderSize": "0"},
            timeout=20000,
        )
        if "passport2" in (r.url or ""):
            return False
        return "stucoursemiddle" in r.text()
    except Exception:
        return False


def wait_login(ctx, timeout=600):
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
    except Exception as e:
        log(f"打开登录页失败：{e}", "warn")

    log("=" * 64)
    log("请在弹出的 Edge 窗口里登录学习通（手机号 + 密码）")
    log("  1. 输入手机号、密码，必要时填图形验证码")
    log("  2. 点『登录』，看到进入个人空间或课程页即可，脚本会自动识别")
    log(f"  3. 最多等待 {timeout} 秒，登录成功后窗口会自动关闭")
    log("=" * 64)

    start = time.time()
    last_note = 0
    while time.time() - start < timeout:
        try:
            # 必须同时满足：cookie 已存在 + 页面已离开登录页 + 课程列表能拿到
            if has_login_cookie(ctx):
                for p in ctx.pages:
                    u = (p.url or "")
                    if ("i.chaoxing.com" in u or "mooc1.chaoxing.com" in u
                            or "mooc2.chaoxing.com" in u) and "passport2" not in u:
                        if session_ok(ctx):
                            log("检测到登录成功（课程列表可访问）✅")
                            return p, True
                        if time.time() - last_note > 15:
                            last_note = time.time()
                            log(f"页面已到 {u}，但课程列表还不可访问，继续等待…", "warn")
        except Exception:
            pass
        time.sleep(1.5)

    return ctx.pages[0] if ctx.pages else page, False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeout", type=int, default=600, help="等待登录的秒数")
    args = ap.parse_args()

    ensure_dirs()
    log(f"使用浏览器通道：Edge / profile 目录：{PROFILE_DIR}")

    with sync_playwright() as pw:
        ctx = launch_context(pw, headless=False, viewport=None,
                             args=["--start-maximized",
                                   "--disable-blink-features=AutomationControlled"])
        # 关键：先清掉旧的（已过期的）cookie，否则会被误判成“已登录”而立刻关窗
        try:
            ctx.clear_cookies()
            log("已清除旧 cookie，等待你重新登录")
        except Exception:
            log_exc()
        page, ok = wait_login(ctx, timeout=args.timeout)

        if not ok:
            log("等待超时，未检测到登录成功。窗口保持打开，请重试或重新运行 login.py", "error")
            try:
                ctx.close()
            except Exception:
                pass
            return 2

        # 保存一份 storage_state 作为备份（profile 目录本身已含 cookie）
        try:
            ctx.storage_state(path=str(STORAGE_STATE))
            log(f"登录态已备份 -> {STORAGE_STATE.name}")
        except Exception:
            log_exc()

        mark_login(True)
        try:
            page.screenshot(path=str(__import__("common").LOG_DIR / "login_success.png"))
        except Exception:
            pass

        log("3 秒后关闭窗口…")
        time.sleep(3)
        try:
            ctx.close()
        except Exception:
            pass

    log("登录流程结束。接下来运行：python scrape.py")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log("用户中断", "warn")
        sys.exit(130)
    except Exception:
        log_exc()
        sys.exit(1)
