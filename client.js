window.__ModuleLoader__.load({
  id: 'dsh-homework-book',
  factory(require) {
    const React = require('react')
    const h = React.createElement
    const DATA_URL = 'homework-book/data'
    const REFRESH_URL = 'homework-book/refresh'
    const LOGIN_URL = 'homework-book/login'
    const DONE_WORDS = ['已交', '已完成', '已提交', '已批阅', '待批阅', '互评']

    function parseDate(s) {
      if (!s) return null
      const d = new Date(s)
      return isNaN(d.getTime()) ? null : d
    }

    function isDone(w) {
      const st = w && w.status ? String(w.status) : ''
      return DONE_WORDS.some(k => st.includes(k))
    }

    function humanLeft(dl, now) {
      if (!dl) return ['', 'var(--dsw-alias-label-tertiary)']
      const secs = (dl.getTime() - now.getTime()) / 1000
      if (secs < 0) return ['已截止', 'var(--dsw-alias-label-tertiary)']
      const d = Math.floor(secs / 86400)
      const hh = Math.floor((secs % 86400) / 3600)
      const mm = Math.floor((secs % 3600) / 60)
      if (d >= 1) return ['剩' + d + '天' + (hh ? hh + 'h' : ''), d >= 3 ? 'var(--dsw-alias-link)' : 'var(--dsw-alias-state-warn-primary)']
      if (hh >= 1) return ['剩' + hh + 'h' + mm + 'm', 'var(--dsw-alias-state-error-primary)']
      return ['剩' + mm + '分', 'var(--dsw-alias-state-error-primary)']
    }

    function urgencyColor(dl, now) {
      if (!dl) return 'var(--dsw-alias-label-tertiary)'
      const secs = (dl.getTime() - now.getTime()) / 1000
      if (secs < 0) return 'var(--dsw-alias-label-tertiary)'
      if (secs < 86400) return 'var(--dsw-alias-state-error-primary)'
      if (secs < 3 * 86400) return 'var(--dsw-alias-state-warn-primary)'
      return 'var(--dsw-alias-link)'
    }

    function fmtDeadline(dl) {
      if (!dl) return ''
      const p = n => String(n).padStart(2, '0')
      return p(dl.getMonth() + 1) + '-' + p(dl.getDate()) + ' ' + p(dl.getHours()) + ':' + p(dl.getMinutes())
    }

    function BookIcon(props) {
      return h('svg', {
        width: props.size || 22, height: props.size || 22, viewBox: '0 0 24 24',
        fill: 'none', stroke: 'currentColor', strokeWidth: 1.6,
        strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true,
      },
      h('path', { d: 'M4 5.5C6.5 4.6 9.5 4.7 12 6.2V19c-2.5-1.5-5.5-1.6-8-.7z' }),
      h('path', { d: 'M20 5.5c-2.5-.9-5.5-.8-8 .7V19c2.5-1.5 5.5-1.6 8-.7z' }),
      h('path', { d: 'M12 6.2v12.8' }))
    }

    function RefreshIcon(props) {
      return h('svg', {
        width: props.size || 14, height: props.size || 14, viewBox: '0 0 24 24',
        fill: 'none', stroke: 'currentColor', strokeWidth: 1.8,
        strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true,
        style: props.spin
          ? { animation: 'homework-book-spin 0.8s linear infinite', transformOrigin: 'center' }
          : undefined,
      },
      h('path', { d: 'M20 12a8 8 0 1 1-2.34-5.66' }),
      h('path', { d: 'M20 4v4h-4' }))
    }

    function itemKey(w) {
      return w && w.type === 'exam'
        ? 'e|' + w.courseId + '|' + w.examId
        : 'w|' + w.courseId + '|' + w.workId
    }

    function Row(props) {
      const w = props.w
      const done = props.done
      const isExam = w.type === 'exam'
      const dl = parseDate(w.deadline)
      const now = props.now
      const color = done ? 'var(--dsw-alias-label-dimmed)' : urgencyColor(dl, now)
      const left = done ? ['', ''] : humanLeft(dl, now)

      const styleRow = {
        display: 'flex', alignItems: 'flex-start', gap: 8, padding: '6px 4px 6px 8px',
        borderLeft: '2px solid ' + color, cursor: (w.url ? 'pointer' : 'default'),
        borderRadius: 4,
      }

      const onDoubleClick = () => {
        if (!w.url) return
        window.open(w.url, '_blank', 'noopener,noreferrer')
      }

      let badge
      if (done) {
        const label = String(w.status || '已完成').replace('待批阅', '已完成').slice(0, 4)
        badge = h('div', { style: { textAlign: 'right', fontSize: 11, color: 'var(--dsw-alias-label-tertiary)', whiteSpace: 'nowrap' } },
          h('div', null, label),
          dl ? h('div', null, fmtDeadline(dl).slice(0, 5)) : null)
      } else {
        badge = h('div', { style: { textAlign: 'right', fontSize: 11, color: left[1], fontWeight: 600, whiteSpace: 'nowrap' } },
          left[0] || (dl ? fmtDeadline(dl) : ''))
      }

      return h('div', { style: styleRow, onDoubleClick, title: w.url ? (isExam ? '双击打开考试列表' : '双击打开这份作业') : w.title },
        h('div', { style: { flex: 1, minWidth: 0 } },
          h('div', { style: { fontSize: 11, color: done ? 'var(--dsw-alias-label-dimmed)' : 'var(--dsw-alias-label-tertiary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' } },
            w.course || ''),
          h('div', { style: { fontSize: 13, color: done ? 'var(--dsw-alias-label-dimmed)' : 'var(--dsw-alias-label-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' } }, w.title || '（无标题）')),
        badge)
    }

    function Section(props) {
      const header = h('button', {
        type: 'button',
        onClick: props.onToggle,
        style: {
          display: 'flex', alignItems: 'center', gap: 6, width: '100%', background: 'transparent',
          border: 'none', padding: '4px', cursor: 'pointer', textAlign: 'left',
          color: props.color, fontSize: 12, fontWeight: 600, fontFamily: 'inherit',
        },
      }, (props.collapsed ? '▸ ' : '▾ ') + props.title + ' ' + props.count)
      return h('div', { style: { marginTop: 8 } }, header, props.collapsed ? null : props.children)
    }

    function HomeworkBook() {
      const [open, setOpen] = React.useState(false)
      const [data, setData] = React.useState(null)
      const [err, setErr] = React.useState(null)
      const [collapsed, setCollapsed] = React.useState({ open: false, exams: false, active: false, hist: true })
      const [now, setNow] = React.useState(new Date())
      const [refreshing, setRefreshing] = React.useState(false)
      const [loggingIn, setLoggingIn] = React.useState(false)
      const rootRef = React.useRef(null)

      React.useEffect(() => {
        if (!open) return undefined
        const onPointerDown = e => {
          if (rootRef.current && !rootRef.current.contains(e.target)) setOpen(false)
        }
        const onKeyDown = e => { if (e.key === 'Escape') setOpen(false) }
        document.addEventListener('pointerdown', onPointerDown, true)
        document.addEventListener('keydown', onKeyDown)
        return () => {
          document.removeEventListener('pointerdown', onPointerDown, true)
          document.removeEventListener('keydown', onKeyDown)
        }
      }, [open])

      React.useEffect(() => {
        const t = setInterval(() => setNow(new Date()), 30000)
        return () => clearInterval(t)
      }, [])

      const load = React.useCallback(() => {
        return fetch(DATA_URL, { cache: 'no-store' })
          .then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json() })
          .then(d => { setData(d); setErr(null) })
          .catch(e => setErr(String(e && e.message ? e.message : e)))
      }, [])

      const refresh = React.useCallback(() => {
        if (refreshing) return
        setRefreshing(true)
        setErr(null)
        fetch(REFRESH_URL, { method: 'POST' })
          .then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json() })
          .then(res => load().then(() => {
            if (!res.ok && !res.busy) {
              throw new Error(res.message || res.error || '抓取失败')
            }
          }))
          .catch(e => setErr(String(e && e.message ? e.message : e)))
          .finally(() => setRefreshing(false))
      }, [refreshing, load])

      const login = React.useCallback(() => {
        if (loggingIn) return
        setLoggingIn(true)
        setErr(null)
        fetch(LOGIN_URL, { method: 'POST' })
          .then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json() })
          .then(res => {
            if (!res.ok) throw new Error(res.message || res.error || '登录失败')
            refresh()
          })
          .catch(e => setErr(String(e && e.message ? e.message : e)))
          .finally(() => setLoggingIn(false))
      }, [loggingIn, refresh])

      React.useEffect(() => {
        load()
        const t = setInterval(load, 60000)
        return () => clearInterval(t)
      }, [load])

      const toggle = key => setCollapsed(c => Object.assign({}, c, { [key]: !c[key] }))

      const pinned = ((data && data.courses) || []).filter(c => c && c.pinned)
      const pinSet = new Set(pinned.map(c => c.courseId + '|' + c.classId))
      const allWorks = ((data && data.works) || []).filter(w => w && pinSet.has(w.courseId + '|' + w.classId))
      const allExams = ((data && data.exams) || []).filter(e => e && pinSet.has(e.courseId + '|' + e.classId))

      const opening = []
      const active = []
      const hist = []
      for (const w of allWorks) {
        const d = w.detail || {}
        const hasWin = !!(d.start && d.deadline)
        const dl = parseDate(w.deadline)
        if (!isDone(w)) opening.push(w)
        else if (hasWin && dl && dl.getTime() >= now.getTime()) active.push(w)
        else hist.push(w)
      }
      const examOpen = allExams.filter(e => !isDone(e))
      const examDone = allExams.filter(e => isDone(e))
      const byDlAsc = (a, b) => {
        const da = parseDate(a.deadline), db = parseDate(b.deadline)
        return (da ? da.getTime() : Infinity) - (db ? db.getTime() : Infinity)
      }
      const byDlDesc = (a, b) => {
        const da = parseDate(a.deadline), db = parseDate(b.deadline)
        return (db ? db.getTime() : -Infinity) - (da ? da.getTime() : -Infinity)
      }
      examOpen.sort(byDlAsc)
      examDone.sort(byDlDesc)
      opening.sort(byDlAsc)
      active.sort(byDlAsc)
      hist.sort(byDlDesc)
      const pendingCount = opening.length + examOpen.length

      const status = (data && data.status) || 'empty'
      let dotColor = 'var(--dsw-alias-state-business-primary)'
      let statusLabel = '正常'
      if (status === 'login_required') { dotColor = 'var(--dsw-alias-state-error-primary)'; statusLabel = '需登录' }
      else if (status === 'error' || status === 'stale') { dotColor = 'var(--dsw-alias-state-warn-primary)'; statusLabel = '同步异常' }
      else if (status === 'empty') { dotColor = 'var(--dsw-alias-label-tertiary)'; statusLabel = '无数据' }

      const clock = String(now.getHours()).padStart(2, '0') + ':' + String(now.getMinutes()).padStart(2, '0')

      const bookButton = h('button', {
        type: 'button',
        'aria-label': '学习通作业',
        title: '学习通作业',
        onClick: () => setOpen(o => !o),
        style: {
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          width: 32, height: 30, borderRadius: 8, padding: 0, cursor: 'pointer',
          background: 'transparent', border: 'none', color: 'var(--dsw-alias-label-secondary)',
          position: 'relative',
        },
      }, h(BookIcon, { size: 20 }),
        pendingCount > 0 ? h('span', {
          style: {
            position: 'absolute', top: 1, right: 0, minWidth: 14, height: 14, borderRadius: 7,
            background: 'var(--dsw-alias-state-error-primary)', color: 'var(--dsw-alias-label-on-color)',
            fontSize: 10, lineHeight: '14px', textAlign: 'center', padding: '0 3px',
          },
        }, String(pendingCount)) : null)

      let panel = null
      if (open) {
        const children = []
        children.push(h('style', { key: 'spin-keyframes' },
          '@keyframes homework-book-spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }'))
        const headerEl = h('div', {
          key: 'head',
          style: { display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', borderBottom: '1px solid var(--dsw-alias-border-l1)', paddingBottom: 8 },
        },
          h('div', null,
            h('div', { style: { fontSize: 14, fontWeight: 700 } }, '学习通作业'),
            h('div', { style: { fontSize: 11, color: 'var(--dsw-alias-label-tertiary)', marginTop: 2 } }, '置顶 ' + pinned.length + ' 门')),
          h('div', { style: { display: 'flex', alignItems: 'center', gap: 6, fontSize: 12 } },
            h('span', { style: { fontWeight: 700 } }, clock),
            h('button', {
              type: 'button',
              title: refreshing ? '正在刷新学习通…' : '刷新学习通作业和考试',
              'aria-label': '刷新学习通作业和考试',
              disabled: refreshing || loggingIn,
              onClick: refresh,
              style: {
                display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                width: 22, height: 22, padding: 0, border: 'none', borderRadius: 6,
                background: 'transparent', cursor: refreshing || loggingIn ? 'default' : 'pointer',
                color: 'var(--dsw-alias-label-secondary)', opacity: refreshing || loggingIn ? 0.45 : 1,
              },
            }, h(RefreshIcon, { size: 13, spin: refreshing })),
            h('span', { title: statusLabel, style: { width: 8, height: 8, borderRadius: 4, background: dotColor, display: 'inline-block' } })))
        children.push(headerEl)

        if (data && data.message && !err) {
          children.push(h('div', { key: 'status-msg', style: { marginTop: 8, fontSize: 12, color: 'var(--dsw-alias-state-warn-primary)' } }, '⚠️ ' + data.message))
        }
        if (status === 'login_required') {
          children.push(h('div', { key: 'login-row', style: { marginTop: 8, display: 'flex', alignItems: 'center', gap: 8 } },
            h('button', {
              type: 'button',
              title: '打开 Edge 窗口登录学习通',
              disabled: loggingIn || refreshing,
              onClick: login,
              style: {
                fontSize: 12, padding: '4px 10px', borderRadius: 6, fontFamily: 'inherit',
                border: '1px solid var(--dsw-alias-border-l2)', background: 'transparent',
                color: 'var(--dsw-alias-label-primary)',
                cursor: loggingIn || refreshing ? 'default' : 'pointer',
                opacity: loggingIn || refreshing ? 0.5 : 1,
              },
            }, loggingIn ? '登录中…' : '登录学习通'),
            loggingIn ? h('span', { style: { fontSize: 11, color: 'var(--dsw-alias-label-tertiary)' } }, '请在 Edge 窗口里完成登录') : null))
        }
        if (err) {
          children.push(h('div', { key: 'err', style: { marginTop: 8, fontSize: 12, color: 'var(--dsw-alias-state-error-primary)' } }, '⚠️ ' + err))
        }
        if (!data && !err) {
          children.push(h('div', { key: 'loading', style: { marginTop: 8, fontSize: 12, color: 'var(--dsw-alias-label-tertiary)' } }, '加载中…'))
        }
        if (data) {
          children.push(h(Section, {
            key: 'sec-open',
            title: '未完成',
            color: opening.length ? 'var(--dsw-alias-state-error-primary)' : 'var(--dsw-alias-label-dimmed)',
            count: opening.length,
            collapsed: collapsed.open,
            onToggle: () => toggle('open'),
          }, opening.length
            ? opening.map(w => h(Row, { key: itemKey(w), w, done: false, now }))
            : h('div', { style: { fontSize: 12, color: 'var(--dsw-alias-label-tertiary)', padding: '4px 8px' } }, '目前没有待做的作业')))

          if (allExams.length) {
            const examRows = examOpen.concat(examDone)
            children.push(h(Section, {
              key: 'sec-exam',
              title: '考试',
              color: examOpen.length ? 'var(--dsw-alias-state-error-primary)' : 'var(--dsw-alias-link)',
              count: examOpen.length,
              collapsed: collapsed.exams,
              onToggle: () => toggle('exams'),
            }, examRows.map(e => h(Row, { key: itemKey(e), w: e, done: isDone(e), now }))))
          }

          if (active.length) {
            children.push(h(Section, {
              key: 'sec-active',
              title: '已完成 · 还未截止',
              color: 'var(--dsw-alias-link)',
              count: active.length,
              collapsed: collapsed.active,
              onToggle: () => toggle('active'),
            }, active.map(w => h(Row, { key: itemKey(w), w, done: true, now }))))
          }
          if (hist.length) {
            children.push(h(Section, {
              key: 'sec-hist',
              title: '历史',
              color: 'var(--dsw-alias-link)',
              count: hist.length,
              collapsed: collapsed.hist,
              onToggle: () => toggle('hist'),
            }, hist.map(w => h(Row, { key: itemKey(w), w, done: true, now }))))
          }
          if (!opening.length && !active.length && !hist.length && !allExams.length) {
            children.push(h('div', { key: 'empty', style: { fontSize: 12, color: 'var(--dsw-alias-label-tertiary)', padding: 8 } }, '暂无作业'))
          }
        }
        panel = h('div', {
          key: 'panel',
          style: {
            marginTop: 6, width: 360, maxWidth: '80vw', maxHeight: 520, overflowY: 'auto',
            background: 'var(--dsw-alias-bg-base)', border: '1px solid var(--dsw-alias-border-l2)',
            borderRadius: 12, boxShadow: '0 8px 24px rgba(0,0,0,0.18)', padding: 12,
            color: 'var(--dsw-alias-label-primary)', textAlign: 'left',
          },
        }, children)
      }

      return h('div', {
        ref: rootRef,
        style: {
          position: 'absolute', top: 'calc(var(--dsh-windows-titlebar-height, 0px) + 10px)', right: 140, zIndex: 30,
          display: 'flex', flexDirection: 'column', alignItems: 'flex-end',
          fontFamily: 'inherit',
        },
      }, bookButton, panel)
    }

    return {
      inject: ['slots'],
      apply(ctx) {
        ctx.slots.inject('shell.overlay', () => ctx.slots.register({
          name: 'shell.overlay', id: 'homework-book', order: 10,
        }, HomeworkBook))
      },
    }
  },
})
