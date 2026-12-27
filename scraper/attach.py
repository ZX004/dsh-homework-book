# -*- coding: utf-8 -*-
"""
作业附件：识别 / 下载 / 转文本

学习通附件结构：
    <iframe module="insertAttach" objectid="..." filename="...">
下载流程：
    GET /ananas/status/{objectid}   (必须带 Referer: 作业页)
      -> {"download": "http://d0.cldisk.com/download/...", "filename": "...", "crc": "..."}

注意：部分老师会限制附件「仅支持打开 N 次」。本模块每次只下载一次并记录，
不重复拉取，避免把打开次数耗光。
"""

import io
import os
import re
import csv
import json
import zipfile
from html import unescape
from pathlib import Path

from common import log, log_exc, ATTACH_DIR, read_json, write_json, now_iso

STATUS_API = "https://mooc1.chaoxing.com/ananas/status/{oid}"

TEXT_EXT = {".txt", ".md", ".csv", ".log", ".json", ".xml", ".html", ".py", ".java",
            ".sql", ".c", ".cpp", ".js", ".ts", ".yaml", ".yml", ".ini", ".cfg"}
OFFICE_EXT = {".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".pdf"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}


def collect_attachments(html):
    """从作业页 HTML 里提取附件（objectid + 文件名 + 大小）

    注意：题干里的附件 iframe 常常是 HTML 转义过的
    （&lt;iframe ... module=&quot;insertAttach&quot;），所以先 unescape 再匹配。
    """
    html = unescape(html or "")
    out, seen = [], set()
    for m in re.finditer(r"<iframe[^>]*module=[\"']insertAttach[\"'][^>]*>", html, re.I):
        tag = m.group(0)
        oid = re.search(r"objectid=[\"']([^\"']+)[\"']", tag)
        fn = re.search(r"filename=[\"']([^\"']*)[\"']", tag)
        if not oid:
            continue
        o = oid.group(1)
        if o in seen:
            continue
        seen.add(o)
        out.append({
            "objectid": o,
            "name": (fn.group(1) if fn else "") or f"attachment_{o[:8]}",
            "local": "",
            "status": "pending",
        })
    return out


def attachment_dir(work_id):
    d = ATTACH_DIR / str(work_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def download_attachment(ctx, work_id, att, referer=""):
    """下载单个附件到 data/attachments/<workId>/，返回本地路径"""
    oid = att["objectid"]
    d = attachment_dir(work_id)
    safe = re.sub(r'[\\/:*?"<>|]', "_", att.get("name") or oid)[:120]
    dest = d / safe

    if dest.exists() and dest.stat().st_size > 0:
        att["local"] = str(dest)
        att["status"] = "cached"
        return dest

    try:
        r = ctx.request.get(STATUS_API.format(oid=oid), timeout=20000,
                            headers={"Referer": referer or "https://mooc1.chaoxing.com/"})
        if r.status != 200:
            att["status"] = f"status_{r.status}"
            log(f"    附件状态查询失败 {r.status}：{att['name']}", "warn")
            return None
        meta = r.json()
        url = meta.get("download")
        real_name = meta.get("filename") or safe
        if real_name and real_name != safe:
            dest = d / re.sub(r'[\\/:*?"<>|]', "_", real_name)[:120]
            att["name"] = real_name
        if not url:
            att["status"] = "no_url"
            return None

        rr = ctx.request.get(url, timeout=60000, headers={"Referer": referer or ""})
        if rr.status != 200:
            att["status"] = f"dl_{rr.status}"
            return None
        dest.write_bytes(rr.body())
        att["local"] = str(dest)
        att["size"] = dest.stat().st_size
        att["status"] = "ok"
        log(f"    附件已下载：{dest.name} ({att['size']//1024} KB)")
        return dest
    except Exception as e:
        att["status"] = "error"
        log(f"    附件下载异常：{e}", "warn")
        return None


def _read_text_file(p):
    for enc in ("utf-8", "gbk", "utf-16", "latin-1"):
        try:
            return Path(p).read_text(encoding=enc)
        except Exception:
            continue
    return ""


def _docx_text(p):
    try:
        import docx
        doc = docx.Document(str(p))
        parts = [x.text for x in doc.paragraphs if x.text.strip()]
        for t in doc.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return "\n".join(parts)
    except Exception:
        return ""


def _xlsx_text(p, max_rows=80):
    try:
        import openpyxl
        wb = openpyxl.load_workbook(str(p), data_only=True, read_only=True)
        out = []
        for ws in wb.worksheets[:3]:
            out.append(f"[工作表] {ws.title}")
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if i >= max_rows:
                    out.append("…")
                    break
                vals = [str(v) for v in row if v is not None]
                if vals:
                    out.append(" | ".join(vals))
        wb.close()
        return "\n".join(out)
    except Exception:
        return ""


def _pptx_text(p):
    try:
        from pptx import Presentation
        prs = Presentation(str(p))
        out = []
        for i, s in enumerate(prs.slides, 1):
            texts = [sh.text.strip() for sh in s.shapes
                     if hasattr(sh, "text") and sh.text and sh.text.strip()]
            if texts:
                out.append(f"[第{i}页] " + " / ".join(texts))
        return "\n".join(out)
    except Exception:
        return ""


def _pdf_text(p):
    """优先抽文字层；纯扫描件抽不到时渲染前 2 页为 PNG 供视觉识别"""
    try:
        import pymupdf
        doc = pymupdf.open(str(p))
        txt = "\n".join(page.get_text() for page in doc)
        imgs = []
        if len(txt.strip()) < 40:      # 扫描件
            sub = Path(p).parent / "pages"
            sub.mkdir(exist_ok=True)
            for i in range(min(2, doc.page_count)):
                pix = doc[i].get_pixmap(dpi=150)
                ip = sub / f"{Path(p).stem}_p{i+1}.png"
                pix.save(str(ip))
                imgs.append(str(ip))
            txt = ""
        doc.close()
        return txt, imgs
    except Exception:
        return "", []


def _zip_text(p, limit=6000):
    try:
        z = zipfile.ZipFile(str(p))
        names = [n for n in z.namelist() if not n.endswith("/")]
        out = [f"[压缩包] 共 {len(names)} 个文件"]
        out += [f"  · {n}" for n in names[:40]]
        for n in names:
            if Path(n).suffix.lower() in TEXT_EXT and len(out) < 60:
                try:
                    data = z.read(n).decode("utf-8", "ignore")[:1500]
                    out.append(f"--- {n} ---\n{data}")
                except Exception:
                    pass
        z.close()
        return "\n".join(out)[:limit]
    except Exception:
        return ""


def extract(path):
    """把本地附件转成 {'text': str, 'images': [paths], 'note': str}"""
    p = Path(path)
    if not p.exists():
        return {"text": "", "images": [], "note": "文件不存在"}
    ext = p.suffix.lower()
    res = {"text": "", "images": [], "note": ""}
    try:
        if ext in TEXT_EXT:
            txt = _read_text_file(p)
            if ext == ".csv":
                try:
                    rows = list(csv.reader(io.StringIO(txt)))[:40]
                    txt = "\n".join(" | ".join(r) for r in rows)
                except Exception:
                    pass
            res["text"] = txt[:8000]
        elif ext == ".docx":
            res["text"] = _docx_text(p)[:8000]
        elif ext == ".doc":
            res["note"] = "旧版 .doc 暂不支持解析，请另存为 .docx"
        elif ext == ".xlsx":
            res["text"] = _xlsx_text(p)[:8000]
        elif ext == ".pptx":
            res["text"] = _pptx_text(p)[:8000]
        elif ext == ".pdf":
            t, imgs = _pdf_text(p)
            res["text"] = t[:8000]
            res["images"] = imgs
            if imgs:
                res["note"] = "扫描版 PDF，已转图片"
        elif ext in IMAGE_EXT:
            res["images"] = [str(p)]
            res["note"] = "图片附件，需视觉识别"
        elif ext == ".zip":
            res["text"] = _zip_text(p)
        else:
            res["note"] = f"不支持的格式 {ext}"
    except Exception as e:
        res["note"] = f"解析失败：{e}"
        log_exc()
    return res
