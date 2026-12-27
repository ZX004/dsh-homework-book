/**
 * Host half of the homework book bundle.
 *
 * Serves the local homework.json behind the DSH connection trust fence, and exposes
 * on-demand refresh and login routes that run the bundled Python scraper.
 */
import { readFile } from 'node:fs/promises'
import { spawn } from 'node:child_process'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { homedir } from 'node:os'

export const name = 'homework-book'
export const inject = ['webServer', 'connection']

const DATA_PATH = '/homework-book/data'
const REFRESH_PATH = '/homework-book/refresh'
const LOGIN_PATH = '/homework-book/login'
const PLUGIN_DIR = dirname(fileURLToPath(import.meta.url))
const DEFAULT_HOME = join(homedir(), '.chaoxing-homework')
const SCRAPE_TIMEOUT_MS = 180000
const LOGIN_TIMEOUT_MS = 620000

function sendJson(res, status, payload) {
  res.statusCode = status
  res.setHeader('content-type', 'application/json; charset=utf-8')
  res.setHeader('cache-control', 'no-store')
  res.end(JSON.stringify(payload))
}

function childEnv(homeDir) {
  return Object.assign({}, process.env, {
    CX_HOME: homeDir,
    PYTHONIOENCODING: 'utf-8',
    PYTHONUTF8: '1',
  })
}

function missingDeps(text) {
  return /No module named ['"]?(playwright|lxml)/.test(text)
}

function runPython(pythonPath, scriptsDir, script, args, options) {
  return new Promise(resolvePromise => {
    let out = ''
    let err = ''
    let settled = false
    const done = result => {
      if (settled) return
      settled = true
      resolvePromise(result)
    }
    const finish = base => {
      const tail = (out + '\n' + err).slice(-2000)
      done(Object.assign({}, base, { out, err, tail }))
    }
    let child
    try {
      child = spawn(pythonPath, [script, ...args], {
        cwd: scriptsDir,
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe'],
        env: options.env,
      })
    } catch (e) {
      const message = String(e && e.message ? e.message : e)
      done({ ok: false, code: -1, error: message, message, out, err, tail: '' })
      return
    }
    const timer = setTimeout(() => {
      try { child.kill() } catch {}
      done({ ok: false, code: -2, error: 'timeout', message: '操作超时', out, err, tail: (out + '\n' + err).slice(-2000) })
    }, options.timeoutMs)

    child.stdout.setEncoding('utf8')
    child.stderr.setEncoding('utf8')
    child.stdout.on('data', d => { out += d; if (out.length > 40000) out = out.slice(-40000) })
    child.stderr.on('data', d => { err += d; if (err.length > 40000) err = err.slice(-40000) })
    child.on('error', e => {
      clearTimeout(timer)
      let message = String(e && e.message ? e.message : e)
      if (e && e.code === 'ENOENT') {
        message = '找不到 Python（' + pythonPath + '）。请安装 Python 3 并执行 pip install -r scraper/requirements.txt，或在插件配置里设置 pythonPath。'
      }
      done({ ok: false, code: -1, error: message, message, out, err, tail: (out + '\n' + err).slice(-2000) })
    })
    child.on('close', code => { clearTimeout(timer); finish({ ok: code === 0, code }) })
  })
}

function scrapeMessage(result) {
  const text = result.out + '\n' + result.err
  if (result.error) return result.message || result.error
  if (text.includes('已有另一个抓取进程在跑')) return '已有抓取任务在运行，请稍后再试'
  if (text.includes('登录态失效') || text.includes('登录已失效') || text.includes('passport2')) {
    return '学习通登录已失效，请点击「登录」按钮重新登录'
  }
  if (missingDeps(text)) return '缺少 Python 依赖，请先执行 pip install -r scraper/requirements.txt'
  if (!result.ok) return '抓取失败（退出码 ' + result.code + '）'
  return ''
}

function loginMessage(result) {
  const text = result.out + '\n' + result.err
  if (result.error) return result.message || result.error
  if (missingDeps(text)) return '缺少 Python 依赖，请先执行 pip install -r scraper/requirements.txt'
  if (!result.ok) return '登录未完成（退出码 ' + result.code + '）'
  return ''
}

function summarise(result) {
  return {
    ok: result.ok,
    code: result.code,
    busy: (result.out || '').includes('已有另一个抓取进程在跑'),
    message: result.ok ? '' : (result.message || ''),
    tail: result.tail || '',
  }
}

export function apply(ctx, config = {}) {
  const cfg = config && typeof config === 'object' ? config : {}
  const dataPath = typeof cfg.dataPath === 'string' && cfg.dataPath.trim() ? resolve(cfg.dataPath.trim()) : ''
  const homeDir = typeof cfg.homeDir === 'string' && cfg.homeDir.trim()
    ? resolve(cfg.homeDir.trim())
    : dataPath ? dirname(dirname(dataPath)) : DEFAULT_HOME
  const file = dataPath || join(homeDir, 'data', 'homework.json')
  const scriptsDir = typeof cfg.scriptsDir === 'string' && cfg.scriptsDir.trim()
    ? resolve(cfg.scriptsDir.trim())
    : join(PLUGIN_DIR, 'scraper')
  const pythonPath = typeof cfg.pythonPath === 'string' && cfg.pythonPath.trim()
    ? cfg.pythonPath.trim()
    : (process.env.CX_PYTHON || (process.platform === 'win32' ? 'python' : 'python3'))
  const env = childEnv(homeDir)

  const rejected = (req, res) => {
    const conn = Reflect.get(ctx, 'connection')
    if (!conn || typeof conn.requestRejection !== 'function') return false
    const rejection = conn.requestRejection(req)
    if (rejection === undefined || rejection === null) return false
    res.statusCode = rejection
    res.end()
    return true
  }

  ctx.effect(() => ctx.webServer.register({
    kind: 'exact',
    path: DATA_PATH,
    handler: async (req, res) => {
      if (rejected(req, res)) return
      if (req.method !== 'GET' && req.method !== 'HEAD') {
        res.setHeader('allow', 'GET, HEAD')
        sendJson(res, 405, { error: 'method not allowed' })
        return
      }
      try {
        const text = await readFile(file, 'utf8')
        const data = JSON.parse(text)
        if (req.method === 'HEAD') {
          res.statusCode = 200
          res.setHeader('content-type', 'application/json; charset=utf-8')
          res.end()
          return
        }
        sendJson(res, 200, data)
      } catch (err) {
        if (err && err.code === 'ENOENT') {
          const empty = { status: 'empty', message: '还没有抓取数据，点击右上角刷新按钮开始', courses: [], works: [], exams: [] }
          if (req.method === 'HEAD') {
            res.statusCode = 200
            res.setHeader('content-type', 'application/json; charset=utf-8')
            res.end()
            return
          }
          sendJson(res, 200, empty)
          return
        }
        sendJson(res, 500, { error: String(err && err.message ? err.message : err) })
      }
    },
  }), 'homework-book: GET ' + DATA_PATH)

  ctx.effect(() => ctx.webServer.register({
    kind: 'exact',
    path: REFRESH_PATH,
    handler: async (req, res) => {
      if (rejected(req, res)) return
      if (req.method !== 'POST') {
        res.setHeader('allow', 'POST')
        sendJson(res, 405, { error: 'method not allowed' })
        return
      }
      try {
        const result = await runPython(pythonPath, scriptsDir, 'scrape.py', ['--attach'], {
          timeoutMs: SCRAPE_TIMEOUT_MS,
          env,
        })
        const message = scrapeMessage(result)
        sendJson(res, 200, Object.assign(summarise(result), { message }))
      } catch (err) {
        sendJson(res, 500, { ok: false, error: String(err && err.message ? err.message : err) })
      }
    },
  }), 'homework-book: POST ' + REFRESH_PATH)

  ctx.effect(() => ctx.webServer.register({
    kind: 'exact',
    path: LOGIN_PATH,
    handler: async (req, res) => {
      if (rejected(req, res)) return
      if (req.method !== 'POST') {
        res.setHeader('allow', 'POST')
        sendJson(res, 405, { error: 'method not allowed' })
        return
      }
      try {
        const result = await runPython(pythonPath, scriptsDir, 'login.py', ['--timeout', '600'], {
          timeoutMs: LOGIN_TIMEOUT_MS,
          env,
        })
        sendJson(res, 200, Object.assign(summarise(result), { message: loginMessage(result) }))
      } catch (err) {
        sendJson(res, 500, { ok: false, error: String(err && err.message ? err.message : err) })
      }
    },
  }), 'homework-book: POST ' + LOGIN_PATH)
}
