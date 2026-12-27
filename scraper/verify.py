# -*- coding: utf-8 -*-
"""
解除学习通反爬验证（出现「【9010】操作异常，请输入图片中的验证码」时用）

脚本会打开一个可见的 Edge 窗口，停在验证页。
你在窗口里输入图片中的验证码，脚本检测到恢复正常后自动保存并退出。
"""

import sys
import time

from playwright.sync_api import sync_playwright

from common import log, log_exc, ensure_dirs, launch_context, save_storage, has_login_cookie

VERIFY_URL = "https://mooc1.chaoxing.com/antispiderShowVerify.ac"
TEST_URL = "https://mooc1.chaoxing.com/mooc-ans/visit/courselistdata"


def try_course_list(ctx):
    try:
        r = ctx.request.post(
            TEST_URL,
            form={"courseType": "1", "courseFolderId": "0", "baseEducation": "0",
                  "superstarClass": "", "courseFolderSize": "0"},
            timeout=20000,
        )
        ok = "stucoursemiddle" in r.text() and "antispider" not in (r.url or "")
        return ok, r.status, len(r.text())
    except Exception as e:
        return False, -1, str(e)


def main():
    ensure_dirs()
    with sync_playwright() as pw:
        ctx = launch_context(pw, headless=False, viewport=None,
                             args=["--start-maximized"])

        ok, st, n = try_course_list(ctx)
        if ok:
            log(f"当前没有被拦（HTTP {st}），无需验证", "warn")
            ctx.close()
            return 0

        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            pg.goto(VERIFY_URL, wait_until="domcontentloaded", timeout=30000)
        except Exception:
            pass

        log("=" * 64)
        log("请在弹出的 Edge 窗口里输入图片中的验证码，然后提交")
        log("脚本会自动检测是否恢复，最多等 5 分钟")
        log("=" * 64)

        start = time.time()
        while time.time() - start < 300:
            ok, st, n = try_course_list(ctx)
            if ok:
                log("验证已通过 ✅ 学习通恢复正常")
                save_storage(ctx)
                time.sleep(2)
                try:
                    ctx.close()
                except Exception:
                    pass
                return 0
            time.sleep(4)

        log("等待超时。可以关掉窗口，稍后再试", "error")
        try:
            ctx.close()
        except Exception:
            pass
        return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception:
        log_exc()
        sys.exit(1)
