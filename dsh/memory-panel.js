function registerMemoryPanel(ctx) {
  const id = 'forge-memory'
  ctx.effect(
    () =>
      ctx.sidebarRightTabs.register({
        id,
        kind: id,
        priority: 'extension',
        title: () => '长篇记忆',
        guide: [{ order: 91, title: () => '长篇记忆', description: () => '查原文、看人物与伏笔，逐章续写' }],
      }),
    'forge-memory: 右侧栏',
  )
  ctx.effect(
    () =>
      ctx.slots.inject('sidebar.right.pane.tab', () =>
        ctx.slots.register(
          {
            name: 'sidebar.right.pane.tab',
            key: id,
            inject: (sessionId) => ({ sessionId }),
          },
          (props) => h(ForgeMemoryPanel, { ...props, resolveSession: () => currentSessionId(ctx) }),
        ),
      ),
    'forge-memory: 工作台',
  )
}

// Client-side components share React and the authenticated API client from lib/client.js.
// Every server string is a React text node, including excerpts, errors and model replies.
const fmIcons = {
  library: 'M4 4h4v16H4z M10 4h3v16h-3z M15 5l3-1 3 15-3 1z',
  search: 'M16.5 16.5L21 21 M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0',
  nodes:
    'M7 16l4-10m2 0 4 10M8 18h8 M14 5a2 2 0 1 1-4 0 2 2 0 1 1 4 0M8 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M21 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0',
  time: 'M5 7v3m0 4v3 M7 5a2 2 0 1 1-4 0 2 2 0 1 1 4 0M7 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M7 19a2 2 0 1 1-4 0 2 2 0 1 1 4 0M11 5h10m-10 7h7m-7 7h9',
  thread: 'M6 21V4c5-4 7 4 14 0v10c-7 4-9-4-14 0',
  pen: 'M4 20l4.5-1 12-12a1.5 1.5 0 0 0 0-2l-2-2a1.5 1.5 0 0 0-2 0l-12 12zM14 5l5 5M3 22h17',
  more: 'M4 7h5m4 0h7M4 17h9m4 0h3M13 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  back: 'M19 12H5m6-6-6 6 6 6',
  next: 'M5 12h14m-6-6 6 6-6 6',
  plus: 'M5 12h14M12 5v14',
  x: 'M5 5l14 14M5 19 19 5',
  sync: 'M21 11a9 9 0 0 0-16-5L3 9m0 0V3m0 6h6M3 13a9 9 0 0 0 16 5l2-3m0 0v6m0-6h-6',
  spin: 'M21 12a9 9 0 1 1-9-9',
  upload: 'M12 16V3m-5 5 5-5 5 5 M4 15v5h16v-5',
  check: 'M3 12l6 6L21 6',
  down: 'M6 9l6 6 6-6',
  book: 'M12 6C9 4 6 4 2 5v14c4-1 7-1 10 1 3-2 6-2 10-1V5c-4-1-7-1-10 1v14',
  copy: 'M9 9h11v12H9zM15 5V3H4v12h1',
}
function fmIcon(name, size = 16) {
  return h(
    'svg',
    {
      viewBox: '0 0 24 24',
      width: size,
      height: size,
      stroke: 'currentColor',
      fill: 'none',
      strokeWidth: 1.75,
      strokeLinecap: 'round',
      strokeLinejoin: 'round',
      'aria-hidden': 'true',
      className: name === 'spin' ? 'fm-spin' : '',
    },
    h('path', { d: fmIcons[name] }),
  )
}
const fmD = (cls, ...children) => h('div', { className: cls }, ...children)
const fmTxt = (cls, ...children) => h('span', { className: cls }, ...children)
const fmBtn = (text, click, cls = '', icon = '', props = {}) =>
  h(
    'button',
    { type: 'button', onClick: click, className: ('fm-btn ' + cls).trim(), ...props },
    icon && fmIcon(icon),
    text,
  )
const fmIconBtn = (title, fn, icon, extra = {}) =>
  fmBtn(null, fn, 'icon', icon, { title, 'aria-label': title, ...extra })
const fmLabel = (text, field) => h('label', { className: 'fm-label' }, h('span', null, text), field)
const fmInput = (value, set, props = {}) =>
  h('input', { value, onChange: (e) => set(e.target.value), ...props })
const fmArea = (value, set, props = {}) =>
  h('textarea', { rows: 3, value, onChange: (e) => set(e.target.value), ...props })
const fmSelect = (value, set, options, props = {}) =>
  h(
    'select',
    { value, onChange: (e) => set(e.target.value), ...props },
    options.map((o) =>
      Array.isArray(o) ? h('option', { key: o[0], value: o[0] }, o[1]) : h('option', { key: o, value: o }, o),
    ),
  )
const fmNum = (n) => Number(n || 0).toLocaleString('zh-CN')
const fmChapter = (r) => (r.origin ? '原著' : '续作') + ' · 第 ' + r.chapter + ' 章'
const fmTitle = (name, more) => fmD('fm-row between', h('h2', null, name), more)
const fmEmpty = (title, note, button) =>
  fmD('fm-empty', fmIcon('book', 29), h('strong', null, title), note && h('p', null, note), button)
const fmKinds = [
  '人物',
  '别名',
  '状态',
  '知情',
  '物资',
  '关系',
  '事件',
  '地点',
  '势力',
  '世界观',
  '物品',
  '伏笔',
  '发展',
  '回收',
]
const fmScope = [
  ['all', '全部来源'],
  ['source', '仅原著'],
  ['new', '仅续作'],
]
const fmOrigin = (s) => (s === 'all' ? null : s === 'source')
const fmTabs = [
  ['library', '书库'],
  ['search', '检索'],
  ['nodes', '人物'],
  ['time', '时间线'],
  ['thread', '伏笔'],
  ['pen', '续写'],
]
const fmStates = {
  running: '进行中',
  queued: '排队中',
  pausing: '正在暂停',
  paused: '已暂停',
  failed: '失败',
  complete: '完成',
  cancelled: '已取消',
}
const fmJobLabels = {
  index: '向量化',
  extract: '提取记忆',
  import: '导入原著',
  outline: '本地摘纲',
  refine: '模型精读',
  workshop: '写作与修订',
  serial: '服务器批量续写',
  audition: '服务器盲测',
  reconcile: '服务器同步',
}

function fmApi(action, book, params = {}, session) {
  return apiFetch('/memory', {
    method: 'POST',
    timeoutMs: 0,
    body: JSON.stringify({ ...params, session, action, book }),
  })
}

function ForgeMemoryPanel({ sessionId, resolveSession }) {
  const css = '__FORGE_CSS__'
  const [books, setBooks] = useState([])
  const [book, setBook] = useState('')
  const [empty, setEmpty] = useState(false)
  const [error, setError] = useState('')
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState('')
  const current = useRef('')
  const session = sessionId || resolveSession?.()
  const refresh = async () => {
    try {
      const data = await fmApi('books', '书库', {}, session)
      setBooks(data.books)
      setEmpty(!data.books.length)
      setError('')
      if (!current.current && data.books.length) choose(data.books[0].book)
      if (!data.books.length && !current.current) setAdding(true)
    } catch (e) {
      setError(e.message)
    }
  }
  const choose = (value) => {
    current.current = value
    setBook(value)
    setAdding(false)
    setName('')
  }
  useEffect(() => {
    refresh()
  }, [session])
  const options = books.map((b) => b.book)
  if (book && !options.includes(book)) options.push(book)
  return fmD(
    'fm-panel',
    h('style', null, css),
    error && fmD('fm-note bad', error, fmBtn('重新连接', refresh, 'small', 'sync')),
    !book && !adding && !error && fmD('fm-empty', fmIcon('spin'), '正在连接书库'),
    adding
      ? fmD(
          'fm-page fm-new',
          fmTitle(
            empty ? '开始整理第一本书' : '新建书库',
            book && fmIconBtn('关闭', () => setAdding(false), 'x'),
          ),
          h('p', null, '使用与锻炉项目相同的书名，区分原著和后续定稿。'),
          h(
            'form',
            {
              onSubmit: (e) => {
                e.preventDefault()
                if (name.trim() && !/[\\/]/.test(name) && !name.trim().startsWith('.')) choose(name.trim())
              },
            },
            fmLabel(
              '书名',
              fmInput(name, setName, {
                placeholder: '输入锻炉项目名称',
                maxLength: 64,
                required: true,
                autoFocus: true,
              }),
            ),
            fmBtn(options.includes(name.trim()) ? '打开已有书库' : '打开书库', null, 'main', 'next', {
              type: 'submit',
              disabled: !name.trim() || /[\\/]/.test(name) || name.trim().startsWith('.'),
            }),
          ),
        )
      : book &&
          h(FmBook, {
            key: book + '-' + (session || ''),
            book,
            options,
            choose,
            session,
            refresh,
            add: () => setAdding(true),
          }),
  )
}

function FmBook({ book, options, choose, session, refresh, add }) {
  const ask = (a, p = {}) => fmApi(a, book, p, session)
  const [state, setState] = useState(null)
  const [graph, setGraph] = useState(null)
  const [tab, setTab] = useState('library')
  const [chapter, setChapter] = useState(null)
  const [editing, setEditing] = useState(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState('')
  const [version, setVersion] = useState(0)
  const [query, setQuery] = useState('')
  const [severity, setSeverity] = useState(false)
  const previous = useRef(null)
  const loading = useRef(false)
  const scroller = useRef(null)
  const request = useRef(0)
  const alive = useRef(true)
  const status = async () => {
    if (loading.current) return
    loading.current = true
    try {
      const data = await ask('status')
      if (!alive.current) return
      const old = previous.current
      previous.current = data
      setState(data)
      setSeverity(false)
      if (
        old &&
        (data.source !== old.source || data.extracted !== old.extracted || data.latest !== old.latest)
      ) {
        refresh()
        setVersion((v) => v + 1)
      }
    } catch (e) {
      setError(e.message)
      setSeverity(true)
    } finally {
      loading.current = false
    }
  }
  useEffect(() => {
    alive.current = true
    status()
    const timer = setInterval(() => {
      if (!document.hidden) status()
    }, 6000)
    return () => {
      alive.current = false
      clearInterval(timer)
    }
  }, [])
  useEffect(() => {
    let active = true
    if (!['nodes', 'thread', 'library', 'time'].includes(tab)) return
    ask('graph')
      .then((g) => {
        if (active) setGraph(g)
      })
      .catch((e) => {
        if (active) setError(e.message)
      })
    return () => {
      active = false
    }
  }, [tab, version])
  const run = async (label, fn) => {
    const id = ++request.current
    setError('')
    setMessage('')
    setBusy(label)
    try {
      return await fn()
    } catch (e) {
      setError(e.message || '操作失败')
    } finally {
      if (request.current === id) setBusy('')
    }
  }
  const reload = async () => {
    await status()
    setVersion((v) => v + 1)
    refresh()
  }
  const switchTab = (t) => {
    setTab(t)
    setChapter(null)
    setEditing(null)
    setError('')
    setMessage('')
  }
  const inspect = (item) =>
    run('正在读取原文', async () => {
      const data = await ask('chapter', { origin: item.origin, chapter: item.chapter })
      setChapter({ ...data, focus: item.paragraph, quote: item.quote })
    })
  const edit = (fact) => {
    setEditing(fact)
    setError('')
    setMessage('')
  }
  useEffect(() => {
    if (scroller.current) scroller.current.scrollTop = 0
  }, [tab, chapter, editing])
  const actions = {
    book,
    ask,
    run,
    reload,
    busy,
    edit,
    inspect,
    setError,
    setMessage,
    state,
    graph,
    version,
    switchTab,
    query,
    setQuery,
    session,
  }
  const screen = {
    library: FmLibrary,
    search: FmSearch,
    nodes: FmGraph,
    time: FmTimeline,
    thread: FmThreads,
    pen: FmWriting,
    models: FmModels,
    upload: FmUpload,
    review: FmReview,
    card: FmCard,
  }
  return fmD(
    'fm-shell',
    fmD(
      'fm-top',
      fmD(
        'fm-row',
        fmTxt('fm-monogram', fmIcon('book', 20)),
        fmD(
          'fm-grow fm-book-name',
          fmSelect(book, choose, options, { 'aria-label': '当前书库' }),
          fmD(
            'fm-row fm-small',
            fmTxt('fm-dot' + (severity ? ' off' : '')),
            state && !severity ? 'N100 已连接' : '连接中',
            state && fmTxt('fm-muted', 'v' + state.version),
          ),
        ),
        fmIconBtn('新建书库', add, 'plus'),
        fmIconBtn('刷新书库', reload, 'sync'),
        fmIconBtn('模型设置', () => switchTab('models'), 'more', { 'aria-pressed': tab === 'models' }),
      ),
    ),
    h(
      'nav',
      { 'aria-label': '记忆导航' },
      fmTabs.map(([key, label]) =>
        fmBtn(
          label,
          () => switchTab(key),
          'tab' + (tab === key && !chapter && !editing ? ' active' : ''),
          key,
          { key, 'aria-current': tab === key ? 'page' : undefined },
        ),
      ),
    ),
    error &&
      fmD(
        'fm-note bad',
        fmTxt('fm-grow', error),
        fmIconBtn('关闭提示', () => setError(''), 'x'),
      ),
    message &&
      !error &&
      fmD(
        'fm-note',
        fmIcon('check'),
        fmTxt('fm-grow', message),
        fmIconBtn('关闭提示', () => setMessage(''), 'x'),
      ),
    busy && fmD('fm-note mild', fmIcon('spin'), busy),
    h(
      'div',
      { ref: scroller, className: 'fm-scroll' },
      h('section', { className: 'fm-page', hidden: !!(chapter || editing) }, h(screen[tab], actions)),
      chapter &&
        !editing &&
        h(
          'section',
          { className: 'fm-page' },
          h(FmReader, { ...actions, chapter, back: () => setChapter(null) }),
        ),
      editing &&
        h(
          'section',
          { className: 'fm-page' },
          h(FmEditor, {
            ...actions,
            editing,
            back: () => setEditing(null),
            saved: async () => {
              setEditing(null)
              if (chapter) await inspect(chapter)
              await reload()
            },
          }),
        ),
    ),
  )
}

function FmTrack({ value, total }) {
  const pct = total ? Math.min(100, Math.round((1000 * value) / total) / 10) : 0
  return fmD(
    'fm-track',
    h('div', {
      role: 'progressbar',
      'aria-valuenow': pct,
      'aria-valuemin': 0,
      'aria-valuemax': 100,
      'aria-label': '完成进度',
      style: { width: pct + '%' },
    }),
  )
}

function FmLibrary(p) {
  const { state: s, graph: g, ask, busy, run, reload, switchTab, setMessage, inspect } = p
  const [scope, setScope] = useState('source'),
    [start, setStart] = useState('1'),
    [end, setEnd] = useState('1')
  const [style, setStyle] = useState(null)
  const [open, setOpen] = useState(false)
  const [confirm, setConfirm] = useState(false)
  useEffect(() => {
    if (s?.source)
      ask('style')
        .then(setStyle)
        .catch(() => {})
  }, [s?.source])
  if (!s) return fmD('fm-empty', fmIcon('spin'), '正在读取数据')
  const active = s.jobs.some((j) => ['queued', 'running', 'pausing'].includes(j.status))
  const submit = (a, params = {}) =>
    run('提交任务', async () => {
      await ask(a, params)
      setConfirm(false)
      await reload()
      setMessage(a === 'extract' ? '提取任务已提交，可在下方查看进度' : '任务状态已更新')
    })
  const max = scope === 'source' ? s.source : s.latest
  const slots = [
    ['原著', s.source, '章'],
    ['续作', s.latest, '章'],
    ['已提取', s.extract_ready ?? s.extracted, '章'],
    ['人物', g?.nodes?.length, '人'],
  ]
  const openThreads = (g?.threads || []).filter((t) => !t.resolution)
  return h(
    Fragment,
    null,
    fmD(
      'fm-hero',
      fmD(
        'fm-row between',
        fmTxt('fm-overline', '全书概览'),
        fmBtn('导入原著', () => switchTab('upload'), 'ghost', 'upload'),
      ),
      fmD('fm-total', fmNum(s.characters), h('small', null, ' 字符')),
      fmD(
        'fm-stats',
        slots.map(([label, n, u]) =>
          h('div', { key: label }, h('strong', null, fmNum(n)), h('small', null, label)),
        ),
      ),
    ),
    !s.source &&
      !s.latest &&
      fmEmpty(
        '尚未导入原著',
        '选择本地 TXT 或 Markdown 文件，核对分章后开始索引。',
        fmBtn('选择书稿', () => switchTab('upload'), 'main', 'upload'),
      ),
    s.jobs.length > 0 &&
      fmD(
        'fm-block',
        s.focus?.decisions>0 && fmTxt('fm-meta','有 '+s.focus.decisions+' 项写作决定等待处理，已生成内容保留。'),
        fmTitle('近期任务'),
        s.jobs.map((j) =>
          h(
            'div',
            { className: 'fm-job', key: j.id },
            fmD(
              'fm-row wrap',
              h('strong', null, fmJobLabels[j.kind]),
              fmTxt('fm-meta', j.done + ' / ' + j.total),
              fmTxt('fm-grow fm-small', fmStates[j.status]),
              ['failed', 'paused'].includes(j.status) &&
                fmBtn(
                  '恢复',
                  () => {
                    if (
                      ['index', 'import', 'outline'].includes(j.kind) ||
                      window.confirm('恢复后可能继续将书稿发送给模型并发生费用，确认继续？')
                    )
                      return submit('resume', { job: j.id, expected_changed: j.changed })
                  },
                  'small',
                ),
              ['running', 'queued'].includes(j.status) &&
                fmBtn('暂停', () => submit('pause', { job: j.id, expected_changed: j.changed }), 'small'),
              ['failed', 'paused', 'queued'].includes(j.status) &&
                fmBtn('取消', () => submit('cancel', { job: j.id, expected_changed: j.changed }), 'small'),
            ),
            j.error && h('p', { className: 'fm-error' }, j.error),
          ),
        ),
      ),
    s.source + s.latest > 0 &&
      h(
        Fragment,
        null,
        fmD(
          'fm-block',
          fmTitle(
            '原文索引',
            fmTxt(
              'fm-chip' + (s.remaining ? ' warn' : ''),
              s.remaining ? '待索引 ' + fmNum(s.remaining) : '索引完整',
            ),
          ),
          h(
            'p',
            { className: 'fm-meta' },
            'BGE-M3  ·  ' + fmNum(s.indexed) + ' / ' + fmNum(s.paragraphs) + ' 段',
          ),
          h(FmTrack, { value: s.indexed, total: s.paragraphs }),
          s.outline &&
            fmTxt(
              'fm-meta',
              '本地摘纲 ' +
                fmNum(s.outline.ready) +
                ' / ' +
                fmNum(s.outline.total) +
                ' 篇　模型精读 ' +
                fmNum(s.refined_body ?? s.outline.refined) +
                (s.refined_body == null ? ' 篇' : ' / ' + fmNum(s.source - (s.preface || 0)) + ' 章正文'),
            ),
          s.outline && h(FmTrack, { value: s.outline.ready, total: s.outline.total }),
          fmD(
            'fm-row wrap',
            fmBtn('检索原文', () => switchTab('search'), 'main', 'search'),
            s.remaining > 0 &&
              fmBtn('补建向量', () => submit('index'), '', null, { disabled: active || !!busy }),
            fmBtn('核对人物与线索', () => switchTab('review'), '', 'book'),
            fmBtn(
              '提取记忆',
              () => {
                if(!open){
                  const key=s.pending_extract?.source?'source':s.pending_extract?.new?'new':scope
                  const first=String(s.pending_extract?.[key]?.first||1)
                  setScope(key)
                  setStart(first)
                  setEnd(first)
                }
                setOpen(!open)
                setConfirm(false)
              },
              '',
              null,
              { 'aria-expanded': open },
            ),
          ),
          open &&
            fmD(
              'fm-inset',
              fmD(
                'fm-grid3',
                fmLabel(
                  '来源',
                  fmSelect(
                    scope,
                    (v) => {
                      setScope(v)
                      const first=String(s.pending_extract?.[v]?.first||1)
                      setStart(first)
                      setEnd(first)
                      setConfirm(false)
                    },
                    fmScope.slice(1),
                  ),
                ),
                fmLabel(
                  '起始章',
                  fmInput(
                    start,
                    (v) => {
                      setStart(v)
                      setConfirm(false)
                    },
                    { type: 'number', min: 1, max },
                  ),
                ),
                fmLabel(
                  '结束章',
                  fmInput(
                    end,
                    (v) => {
                      setEnd(v)
                      setConfirm(false)
                    },
                    { type: 'number', min: 1, max },
                  ),
                ),
              ),
              fmD(
                'fm-row wrap',
                fmBtn(
                  '全书范围',
                  () => {
                    setStart('1')
                    setEnd(String(max))
                    setConfirm(false)
                  },
                  'text',
                ),
                fmBtn('模型设置', () => switchTab('models'), 'text'),
              ),
              h('p', { className: 'fm-meta' }, '跳过已提取章节。选定内容会发送给提取模型，长章分段计费。'),
              confirm
                ? fmBtn(
                    '确认提取第 ' + start + '–' + end + ' 章',
                    () => submit('extract', { origin: fmOrigin(scope), start: +start, end: +end }),
                    'main',
                  )
                : fmBtn('检查范围', () => setConfirm(true), 'main', null, {
                    disabled:
                      active ||
                      !Number.isInteger(+start) ||
                      !Number.isInteger(+end) ||
                      +start < 1 ||
                      +end < +start ||
                      +end > max,
                  }),
            ),
        ),
        fmD(
          'fm-block',
          fmTitle(
            '写作提醒',
            fmBtn('复核记忆', () => switchTab('review'), 'text', 'next'),
          ),
          fmD(
            'fm-row wrap',
            fmBtn(openThreads.length + ' 条未回收', () => switchTab('thread'), 'small'),
            fmBtn(
              openThreads.filter((t) => t.overdue).length + ' 条逾期',
              () => switchTab('thread'),
              'small',
            ),
            fmBtn((g?.flags?.length || 0) + ' 条待辨认', () => switchTab('review'), 'small'),
          ),
        ),
        style &&
          fmD(
            'fm-block',
            fmTitle('原著文风'),
            fmD(
              'fm-metrics',
              fmTxt('', h('b', null, style.sentence), ' 字 / 句'),
              fmTxt('', h('b', null, style.paragraph), ' 字 / 段'),
              fmTxt('', h('b', null, Math.round(style.dialogue * 100) + '%'), ' 对话'),
            ),
            h('p', { className: 'fm-meta' }, '从全书分段取样，供规划与审稿参考。'),
          ),
        fmD(
          'fm-row wrap',
          s.source > 0 &&
            fmBtn('读原著末章', () => inspect({ origin: true, chapter: s.source }), 'text', 'book'),
          s.latest > 0 &&
            fmBtn('读最新续作', () => inspect({ origin: false, chapter: s.latest }), 'text', 'book'),
        ),
      ),
  )
}

function FmUpload({ ask, busy, run, switchTab, setMessage, reload }) {
  const [report, setReport] = useState(null),
    [filename, setFilename] = useState(''),
    [progress, setProgress] = useState(0)
  const [index, setIndex] = useState(true)
  const read = (file) =>
    run('正在上传并检查分章', async () => {
      setReport(null)
      setProgress(0)
      setFilename(file.name)
      if (!/\.(txt|md|markdown)$/i.test(file.name) || file.size > 48000000)
        throw Error('请使用 48 MB 以内的 TXT 或 Markdown 文件')
      const data = new Uint8Array(await file.arrayBuffer())
      let text
      try {
        text = new TextDecoder(
          data[0] === 255 && data[1] === 254
            ? 'utf-16le'
            : data[0] === 254 && data[1] === 255
              ? 'utf-16be'
              : 'utf-8',
          { fatal: true },
        ).decode(data)
      } catch {
        text = new TextDecoder('gb18030', { fatal: true }).decode(data)
      }
      if (!text.trim() || text.includes('\0') || text.length > 12000000)
        throw Error('书稿须为非空文本，每册最多 1,200 万字符')
      const chunks = []
      for (let i = 0; i < text.length; ) {
        let end = Math.min(i + 250000, text.length)
        if (end < text.length && /[\uD800-\uDBFF]/.test(text[end - 1])) end--
        chunks.push(text.slice(i, end))
        i = end
      }
      let upload = ''
      for (let i = 0; i < chunks.length; i++) {
        upload = (await ask('upload', { index: i, count: chunks.length, text: chunks[i], upload })).upload
        setProgress(((i + 1) / chunks.length) * 100)
      }
      setReport({ ...(await ask('preview', { upload })), upload })
    })
  const commit = () =>
    run('正在提交书稿', async () => {
      await ask('import', {
        upload: report.upload,
        digest: report.digest,
        auto_index: index,
        auto_outline: true,
      })
      switchTab('library')
      await reload()
      setMessage('导入已提交，进度会自动刷新')
    })
  return h(
    Fragment,
    null,
    fmTitle(
      '导入原著',
      fmBtn('返回书库', () => switchTab('library'), 'text', 'back'),
    ),
    h(
      'label',
      { className: 'fm-drop' },
      fmIcon('upload', 28),
      h('strong', null, filename || '选择本地书稿'),
      h('small', null, 'TXT / Markdown · UTF-8 / GB18030 / UTF-16'),
      h('input', {
        type: 'file',
        accept: '.txt,.md,.markdown',
        disabled: !!busy,
        onChange: (e) => {
          const f = e.target.files[0]
          e.target.value = ''
          if (f) read(f)
        },
      }),
    ),
    !!progress && h(FmTrack, { value: progress, total: 100 }),
    report &&
      fmD(
        'fm-block',
        fmTitle('分章预览', fmTxt('fm-chip', report.chapters + ' 章')),
        h('p', { className: 'fm-meta' }, fmNum(report.chars) + ' 字符。非空序言单独计为一章。'),
        fmD(
          'fm-preview',
          report.headings.map((c) =>
            h(
              'div',
              { key: c.chapter, className: 'fm-row' },
              fmTxt('fm-seq', c.chapter),
              fmTxt('fm-grow', c.title),
              fmTxt('fm-meta', fmNum(c.chars)),
            ),
          ),
        ),
        h(
          'label',
          { className: 'fm-row' },
          h('input', { type: 'checkbox', checked: index, onChange: (e) => setIndex(e.target.checked) }),
          '导入后在 N100 上建立向量索引',
        ),
        fmBtn('确认导入', commit, 'main', 'check', { disabled: !!busy }),
      ),
    h(
      'p',
      { className: 'fm-meta' },
      '仅导入有权使用的文本。上传到个人记忆服务后先预览，确认后写入书库。导入不会自动调用外部生成模型。',
    ),
  )
}

function fmMark(text, pattern) {
  const parts = String(pattern || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .sort((a, b) => b.length - a.length)
    .slice(0, 12)
  if (!parts.length) return text
  const escaped = parts.map((s) => s.replace(/[.*+?^$()|[\]{}\\]/g, '\\$&'))
  return text
    .split(new RegExp('(' + escaped.join('|') + ')', 'igu'))
    .map((s, i) => (i % 2 ? h('mark', { key: i }, s) : s))
}
function FmSearch({ ask, state, inspect, busy, run, query, setQuery }) {
  const [scope, setScope] = useState('all'),
    [hybrid, setHybrid] = useState(true)
  const [start, setStart] = useState(''),
    [end, setEnd] = useState(''),
    [chapter, setN] = useState('1')
  const [results, setResults] = useState(null)
  const [searched, setSearched] = useState('')
  const search = (e) => {
    e.preventDefault()
    run('正在检索原文', async () => {
      if (!query.trim()) throw Error('请输入要查找的线索')
      const data = await ask('recall', {
        query,
        origin: fmOrigin(scope),
        hybrid,
        limit: 10,
        start: +start || 1,
        end: +end || null,
      })
      setResults(data)
      setSearched(query)
    })
  }
  return h(
    Fragment,
    null,
    fmTitle('原文检索', fmTxt('fm-meta', fmNum(state?.indexed) + ' 段已向量化')),
    h(
      'form',
      { className: 'fm-stack', onSubmit: search },
      fmD(
        'fm-row',
        fmInput(query, setQuery, {
          placeholder: '人名、物件或一段情节…',
          'aria-label': '检索关键词',
          maxLength: 2000,
          required: true,
        }),
        fmBtn('检索', null, 'main', 'search', { type: 'submit', disabled: !!busy }),
      ),
      fmD(
        'fm-grid2',
        fmSelect(scope, setScope, fmScope, { 'aria-label': '检索来源' }),
        fmSelect(
          hybrid ? 'hybrid' : 'bm25',
          (v) => setHybrid(v === 'hybrid'),
          [
            ['hybrid', '向量 + BM25'],
            ['bm25', '仅关键词'],
          ],
          { 'aria-label': '检索模式' },
        ),
      ),
      h(
        'details',
        null,
        h('summary', null, '限定范围与章节跳转'),
        fmD(
          'fm-grid2',
          fmLabel('起始章', fmInput(start, setStart, { type: 'number', min: 1, placeholder: '首章' })),
          fmLabel('结束章', fmInput(end, setEnd, { type: 'number', min: 1, placeholder: '末章' })),
        ),
        fmD(
          'fm-row',
          fmInput(chapter, setN, { type: 'number', min: 1, 'aria-label': '跳转章号' }),
          fmBtn('原著', () => inspect({ chapter: +chapter, origin: true }), 'small', 'book', {
            disabled: !+chapter || +chapter > state?.source,
          }),
          fmBtn('续作', () => inspect({ chapter: +chapter, origin: false }), 'small', 'book', {
            disabled: !+chapter || +chapter > state?.latest,
          }),
        ),
      ),
    ),
    !results && fmEmpty('从情节找到原文', '输入记得的细节，例如“雨夜里遗失的信物”。点击结果可跳到对应段落。'),
    results &&
      h(
        Fragment,
        null,
        (results.warnings || []).map((w, i) => h('p', { key: i, className: 'fm-note mild' }, w)),
        fmTitle(results.hits.length + ' 条相关段落', fmTxt('fm-meta', '按相关度排序')),
        results.hits.map((r, i) =>
          h(
            'button',
            { type: 'button', key: i, className: 'fm-hit', onClick: () => inspect(r) },
            fmD(
              'fm-row between',
              h('strong', null, fmChapter(r) + ' · 第 ' + r.paragraph + ' 段'),
              fmIcon('next'),
            ),
            h('p', { className: 'fm-prose' }, fmMark(r.text, searched)),
            fmD(
              'fm-row wrap',
              r.ranks.exact && fmTxt('fm-chip', '原词命中'),
              r.ranks.vector && fmTxt('fm-tag', '向量 #' + r.ranks.vector),
              r.ranks.bm25 && fmTxt('fm-tag', 'BM25 #' + r.ranks.bm25),
            ),
          ),
        ),
        results.hits.length === 0 && fmEmpty('没有找到段落', '调整检索范围或减少关键词。'),
      ),
  )
}

function FmReader({ chapter: c, state, back, inspect, edit, setMessage, setError }) {
  const focus = useRef(null)
  const max = c.origin ? state?.source : state?.latest
  const prev = () => inspect({ origin: c.origin, chapter: c.chapter - 1 })
  const next = () => inspect({ origin: c.origin, chapter: c.chapter + 1 })
  const anchor = c.anchors?.find(a => c.quote && a.quote === c.quote)
  const spans = anchor?.status === 'unique' ? anchor.spans : []
  const target = c.focus || spans[0]?.pos ||
    (!anchor && c.paragraphs.find((p) => c.quote && p.text.includes(c.quote))?.pos)
  const highlighted = r => {
    const span = spans.find(s => s.pos === r.pos)
    if (!span) return anchor ? r.text : fmMark(r.text, c.quote)
    const a = Array.from(r.text)
    return h(Fragment, null, a.slice(0,span.start).join(''),h('mark',null,a.slice(span.start,span.end).join('')),a.slice(span.end).join(''))
  }
  useEffect(() => {
    const id = requestAnimationFrame(() => focus.current?.scrollIntoView({ block: 'center' }))
    return () => cancelAnimationFrame(id)
  }, [c])
  return h(
    Fragment,
    null,
    fmD(
      'fm-row fm-sticky between',
      fmIconBtn('返回', back, 'back'),
      h('strong', null, fmChapter(c)),
      fmD(
        'fm-row',
        fmIconBtn('上一章', prev, 'back', { disabled: c.chapter <= 1 }),
        fmIconBtn('下一章', next, 'next', { disabled: c.chapter >= max }),
      ),
    ),
    fmD(
      'fm-row between',
      fmBtn('添加记忆', () => edit({ origin: c.origin, chapter: c.chapter }), 'text', 'plus'),
      fmBtn(
        '复制本章',
        async () => {
          try {
            await navigator.clipboard.writeText(c.body)
            setMessage('已复制本章')
          } catch {
            setError('无法写入剪贴板，请自行选取文字复制')
          }
        },
        'text',
        'copy',
      ),
    ),
    h(
      'details',
      null,
      h('summary', null, '本章记忆 · ' + c.facts.length),
      c.facts.map((f, i) =>
        h(
          'button',
          {
            className: 'fm-hit',
            key: i,
            onClick: () =>
              edit({ ...f, origin: c.origin, chapter: c.chapter, revision: c.revision, slot: i }),
          },
          h('strong', null, f.subject),
          h('p', null, f.detail),
          h('blockquote', null, f.quote),
        ),
      ),
    ),
    fmD(
      'fm-reading',
      c.paragraphs.map((r) =>
        h(
          'p',
          {
            key: r.pos,
            ref: r.pos === target ? focus : null,
            className: 'fm-prose' + (r.pos === target ? ' focus' : ''),
            id: 'fm-p-' + r.pos,
          },
          fmTxt('fm-seq', r.pos),
          highlighted(r),
        ),
      ),
    ),
    fmD(
      'fm-row between',
      fmBtn('上一章', prev, 'small', 'back', { disabled: c.chapter <= 1 }),
      fmBtn('下一章', next, 'small', 'next', { disabled: c.chapter >= max }),
    ),
  )
}

function FmFact({ r, inspect, edit, label }) {
  return fmD(
    'fm-fact',
    fmD(
      'fm-row between',
      fmTxt('fm-chip', label || r.kind),
      r.time && fmTxt('fm-meta', r.time),
      fmBtn(fmChapter(r), () => inspect(r), 'text', 'book'),
    ),
    h('strong', null, r.subject, r.target ? ' → ' + r.target : ''),
    h('p', null, r.detail),
    r.quote && h('blockquote', null, r.quote),
    edit && fmBtn('校订', () => edit(r), 'text', 'pen'),
  )
}

function FmEditor({ editing: e, back, ask, run, busy, saved, setMessage }) {
  const [f, setF] = useState(() => ({ ...e, kind: e.kind || '事件', aliases: e.aliases?.join('、') || '' }))
  const [deleting, setDeleting] = useState(false)
  const update = (k, v) => setF((old) => ({ ...old, [k]: v }))
  const field = (k, name, props = {}) =>
    fmLabel(
      name,
      fmInput(f[k] ?? '', (v) => update(k, v), props),
    )
  const submit = (op) =>
    run('核对原文证据', async () => {
      const fact = {}
      for (const key of ['kind', 'subject', 'quote', 'detail', 'time']) if (f[key]) fact[key] = f[key].trim()
      if (['关系', '别名'].includes(f.kind)) fact.target = f.target || ''
      if (f.kind === '人物' && f.aliases)
        fact.aliases = f.aliases
          .split(/[,，、]/)
          .map((a) => a.trim())
          .filter(Boolean)
      if (f.kind === '别名' && op !== 'remove') {
        if (!f.entity_type) throw Error('请先确认别名所属的实体类型')
        fact.entity_type = f.entity_type
      }
      if (['人物', '状态', '关系', '别名'].includes(f.kind) && f.identity) fact.identity = f.identity
      if (f.kind === '关系' && f.target_identity) fact.target_identity = f.target_identity
      if (['状态', '人物'].includes(f.kind) && f.attribute) {
        fact.attribute = f.attribute
        fact.value = f.value
      }
      if (['伏笔', '发展'].includes(f.kind) && f.due) fact.due = Number(f.due)
      await ask('edit', {
        origin: e.origin,
        chapter: e.chapter,
        slot: e.slot,
        revision: e.revision,
        op,
        proposal: e.proposal,
        fact,
      })
      await saved()
      setMessage(op === 'remove' ? '已移除该条记忆' : '已按原文更新记忆')
    })
  return h(
    Fragment,
    null,
    fmTitle('校订记忆', fmBtn('返回', back, 'text', 'back')),
    h('p', { className: 'fm-meta' }, fmChapter(e) + ' · 仅修改记忆，保留章节正文。'),
    h(
      'form',
      {
        className: 'fm-stack',
        onSubmit: (event) => {
          event.preventDefault()
          submit(e.slot === undefined ? 'add' : 'replace')
        },
      },
      fmD(
        'fm-grid2',
        fmLabel(
          '类型',
          fmSelect(f.kind, (v) => update('kind', v), fmKinds),
        ),
        field('subject', '名称', { required: true, maxLength: 80 }),
      ),
      f.kind === '人物' && field('aliases', '别称（以顿号分隔，须有引文）'),
      f.kind === '别名' &&
        fmLabel(
          '实体类型',
          fmSelect(f.entity_type || '', (v) => update('entity_type', v), [
            ['', '请选择实体类型'],
            '人物',
            '物品',
            '地点',
            '势力',
            '世界观',
          ]),
        ),
      ['关系', '别名'].includes(f.kind) &&
        field('target', f.kind === '别名' ? '别称' : '关系另一方', { required: true }),
      ['人物', '状态', '关系', '别名'].includes(f.kind) &&
        field('identity', '人物身份标识（同名时填写）', { placeholder: '如 张宁（医师）' }),
      f.kind === '关系' && field('target_identity', '另一方的身份标识（可选）'),
      ['状态', '人物'].includes(f.kind) &&
        fmD(
          'fm-grid2',
          field('attribute', '属性', { placeholder: '所在地' }),
          field('value', '当前值', { placeholder: '长安' }),
        ),
      ['伏笔', '发展'].includes(f.kind) &&
        field('due', '预计回收章号（原著和续作累计）', { type: 'number', min: 1 }),
      field('time', '故事时间（可选）'),
      fmLabel(
        '简述',
        fmArea(f.detail || '', (v) => update('detail', v), { required: true, maxLength: 300 }),
      ),
      fmLabel(
        '原文引文',
        fmArea(f.quote || '', (v) => update('quote', v), {
          required: true,
          maxLength: 300,
          minLength: 2,
          placeholder: '从本章复制连续的 2 至 300 个字符',
        }),
      ),
      fmD(
        'fm-row between',
        fmBtn('核对并保存', null, 'main', 'check', { type: 'submit', disabled: !!busy }),
        e.slot !== undefined &&
          fmBtn(
            deleting ? '确认移除' : '移除记忆',
            () => (deleting ? submit('remove') : setDeleting(true)),
            'danger',
            null,
            { disabled: !!busy },
          ),
      ),
    ),
  )
}

function FmTimeline(p) {
  const [term, setTerm] = useState(''),
    [kind, setKind] = useState(''),
    [scope, setScope] = useState('all')
  const [offset, setOffset] = useState(0),
    [data, setData] = useState(null)
  const size = 24
  useEffect(() => {
    let current = true
    const timer = setTimeout(
      () =>
        p
          .ask('timeline', { origin: fmOrigin(scope), kind, query: term, offset, limit: size })
          .then((d) => {
            if (current) setData(d)
          })
          .catch((e) => {
            if (current) p.setError(e.message)
          }),
      180,
    )
    return () => {
      clearTimeout(timer)
      current = false
    }
  }, [term, kind, scope, offset, p.version])
  return h(
    Fragment,
    null,
    fmTitle(
      '剧情时间线',
      fmBtn('复核记忆', () => p.switchTab('review'), 'text', 'check'),
    ),
    fmInput(
      term,
      (v) => {
        setOffset(0)
        setTerm(v)
      },
      { placeholder: '查姓名、事件、物品或时间…', 'aria-label': '筛选时间线' },
    ),
    fmD(
      'fm-grid2',
      fmSelect(
        scope,
        (v) => {
          setOffset(0)
          setScope(v)
        },
        fmScope,
        { 'aria-label': '时间线来源' },
      ),
      fmSelect(
        kind,
        (v) => {
          setOffset(0)
          setKind(v)
        },
        [['', '全部类型'], ...fmKinds],
        { 'aria-label': '记忆类型' },
      ),
    ),
    data &&
      fmD(
        'fm-row between',
        fmTxt('fm-meta', fmNum(data.total) + ' 条记忆 · 按章节排列'),
        fmD(
          'fm-row',
          fmIconBtn('上一页', () => setOffset(offset - size), 'back', { disabled: offset === 0 }),
          fmTxt('fm-small', Math.floor(offset / size) + 1),
          fmIconBtn('下一页', () => setOffset(offset + size), 'next', {
            disabled: offset + size >= data.total,
          }),
        ),
      ),
    data?.total === 0 && fmEmpty('没有匹配的记忆', '请调整筛选条件，或从书库中选取章节提取。'),
    data &&
      fmD(
        'fm-line',
        data.items.map((r) => h(FmFact, { key: r.id, r, edit: p.edit, inspect: p.inspect })),
      ),
  )
}

function FmReview(p) {
  const [items, setItems] = useState(null)
  const [ignored,setIgnored]=useState(false)
  const [offset,setOffset]=useState(0)
  const [total,setTotal]=useState(0)
  useEffect(() => {
    let current=true
    const kind=ignored?'dismissed':'pending'
    p.ask('review_queue',{kind,offset,limit:20})
      .then(r=>{
        if(!current)return
        if(!r.items.length&&offset){setOffset(Math.max(0,offset-20));return}
        setItems(r.items)
        setTotal(r.counts?.[kind]??r.items.length)
      }).catch(e=>{if(current)p.setError(e.message)})
    return ()=>{current=false}
  }, [p.version,ignored,offset])
  const flags = ignored?[]:(p.graph?.flags || [])
  return h(
    Fragment,
    null,
    fmTitle(
      ignored?'已忽略':'待复核',
      fmD('fm-row wrap',
        fmBtn(ignored?'返回待复核':'已忽略',()=>{setItems(null);setTotal(0);setOffset(0);setIgnored(!ignored)},'text'),
        fmBtn('时间线', () => p.switchTab('time'), 'text', 'time')),
    ),
    h('p', { className: 'fm-meta' }, '缺少证据的候选不会加入正式记忆。直接核对原章，再补充引文或纠正名称。'),
    flags.map(({ fact, reason }) =>
      h(
        'div',
        { key: fact.id, className: 'fm-block' },
        fmTxt('fm-chip warn', reason),
        h(FmFact, { r: fact, inspect: p.inspect, edit: p.edit }),
      ),
    ),
    items?.map((r) =>
      h(
        'div',
        { className: 'fm-block', key: r.id },
        fmTxt('fm-chip warn', r.reason),
        h('strong', null, (r.fact.subject || '无名称') + ' · ' + (r.fact.kind || '类型待定')),
        h('p', null, r.fact.detail),
        r.fact.quote && h('blockquote', null, r.fact.quote),
        fmD(
          'fm-row wrap',
          fmBtn(fmChapter(r), () => p.inspect(r), 'text', 'book'),
          !ignored && fmBtn(
            '修正并采纳',
            () => p.edit({ ...r.fact, origin: r.origin, chapter: r.chapter, proposal: r.id }),
            'small',
            'pen',
          ),
          fmBtn(
            ignored?'恢复到待复核':'忽略',
            () =>
              p.run('更新复核记录', async () => {
                await p.ask('edit', { op: ignored?'restore':'dismiss', origin: r.origin, chapter: r.chapter, proposal: r.id })
                await p.reload()
              }),
            'text',
          ),
        ),
      ),
    ),
    total>20&&fmD('fm-row wrap',
      fmBtn('上一页',()=>setOffset(offset-20),'small',null,{disabled:offset===0}),
      fmTxt('fm-meta',String(offset/20+1)+' / '+Math.ceil(total/20)),
      fmBtn('下一页',()=>setOffset(offset+20),'small',null,{disabled:offset+20>=total})),
    items &&
      items.length + flags.length === 0 &&
      fmEmpty(ignored?'没有已忽略条目':'没有待复核的条目', '仍可在时间线中查证或校订每一条记忆。'),
  )
}

function FmThreads(p) {
  const [filter, setFilter] = useState('all')
  const [term, setTerm] = useState('')
  const list = (p.graph?.threads || []).filter(
    (t) =>
      (filter === 'all' ||
        (filter === 'open' && !t.resolution) ||
        (filter === 'overdue' && t.overdue) ||
        (filter === 'closed' && t.resolution)) &&
      (!term ||
        [t.setup, ...t.developments, t.resolution].some(
          (x) => x && (x.subject + x.detail + x.quote).includes(term),
        )),
  )
  const current = (p.state?.source || 0) + (p.state?.latest || 0)
  return h(
    Fragment,
    null,
    fmTitle('伏笔追踪', fmTxt('fm-chip', list.length + ' 条')),
    fmD(
      'fm-grid2',
      fmInput(term, setTerm, { placeholder: '筛选线索', 'aria-label': '筛选线索' }),
      fmSelect(
        filter,
        setFilter,
        [
          ['all', '全部阶段'],
          ['open', '未回收'],
          ['overdue', '已逾期'],
          ['closed', '已回收'],
        ],
        { 'aria-label': '线索状态' },
      ),
    ),
    fmD('fm-meta', '当前累计 ' + current + ' 章。未指定期限时，埋设 30 章后提醒。'),
    list.length === 0 && fmEmpty('没有匹配的伏笔', '在原文页添加线索，或从书库提取记忆。'),
    list.map((t) =>
      h(
        'details',
        { className: 'fm-thread', key: t.setup.id },
        h(
          'summary',
          null,
          fmD(
            'fm-row between',
            h('strong', null, t.setup.subject),
            fmTxt('fm-chip' + (t.overdue ? ' warn' : ''), t.status),
          ),
          fmD(
            'fm-meta',
            fmChapter(t.setup),
            ' · ',
            t.developments.length + ' 次发展 · ',
            t.resolution ? '回收于' + fmChapter(t.resolution) : '预计累计第 ' + t.due + ' 章回收',
          ),
        ),
        fmD(
          'fm-line',
          [t.setup, ...t.developments, ...(t.resolution ? [t.resolution] : [])].map((r, i) =>
            h(FmFact, { key: r.id, r, inspect: p.inspect, edit: p.edit, label: i === 0 ? '埋设' : r.kind }),
          ),
        ),
      ),
    ),
  )
}

function FmGraph(p) {
  const [slice, setSlice] = useState(null),
    [cut, setCut] = useState(''),
    [scope, setScope] = useState('source')
  const [selected, setSelected] = useState(''),
    [filter, setFilter] = useState(''),
    [page, setPage] = useState(0)
  const [zoom, setZoom] = useState(1)
  useEffect(() => {
    setSlice(null)
    setPage(0)
  }, [p.version])
  const g = slice || p.graph
  const graphId = useRef('arrow-' + Math.random().toString(36).slice(2)).current
  const choose = (name) => {
    setSelected(name)
    setPage(0)
    setFilter('')
  }
  const rewind = () =>
    p.run('按章节还原关系', async () => {
      if (!cut) {
        setSlice(null)
        setPage(0)
        return
      }
      const max = scope === 'source' ? p.state.source : p.state.latest
      if (!Number.isInteger(+cut) || +cut < 1 || +cut > max) throw Error('请输入有效的章节号')
      setSlice(await p.ask('graph', { origin: fmOrigin(scope), end: +cut }))
      setPage(0)
    })
  if (!g) return fmD('fm-empty', fmIcon('spin'), '正在整理图谱')
  const degree = Object.create(null)
  g.edges.forEach((e) => {
    degree[e.subject] = (degree[e.subject] || 0) + 1
    degree[e.target] = (degree[e.target] || 0) + 1
  })
  const names = g.nodes.slice().sort((a, b) => (degree[b] || 0) - (degree[a] || 0))
  const filtered = names.filter((x) => [x, ...g.people[x].aliases].some((y) => y.includes(filter.trim())))
  const main = names.includes(selected) ? selected : names[0]
  const person = g.people[main]
  const edges = g.edges.filter((e) => e.subject === main || e.target === main)
  const others = Array.from(new Set(edges.map((e) => (e.subject === main ? e.target : e.subject))))
  const group = others.slice(page * 8, page * 8 + 8)
  const coord = (i) => {
    const a = (i / group.length) * Math.PI * 2 - Math.PI / 2
    return [175 + Math.cos(a) * 134, 151 + Math.sin(a) * 117]
  }
  const node = (name, x, y, root = false) => {
    const fill = root ? 'var(--fm-deep)' : 'var(--fm-paper)'
    const r = root ? 31 : 23
    const lines =
      name.length > 4 ? [name.slice(0, 4), name.slice(4, 8) + (name.length > 8 ? '…' : '')] : [name]
    return h(
      'g',
      {
        className: 'fm-node',
        role: 'button',
        tabIndex: 0,
        key: name,
        transform: 'translate(' + x + ' ' + y + ')',
        'aria-label': '查看 ' + name,
        onClick: () => choose(name),
        onKeyDown: (e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            choose(name)
          }
        },
      },
      h('title', null, name),
      h('circle', { r, fill, stroke: root ? 'var(--fm-deep)' : 'var(--fm-edge)', strokeWidth: 1.4 }),
      h(
        'text',
        {
          x: 0,
          y: 4 - (lines.length - 1) * 6,
          fill: root ? 'white' : 'var(--fm-ink)',
          fontSize: name.length > 3 ? 10 : 12,
          fontWeight: 600,
          textAnchor: 'middle',
        },
        lines.map((s, i) => h('tspan', { key: i, x: 0, dy: i ? 12 : 0 }, s)),
      ),
    )
  }
  const graph =
    main &&
    h(
      'svg',
      {
        className: 'fm-graph',
        viewBox: '0 0 350 302',
        role: 'group',
        'aria-label': '以' + main + '为中心的关系图',
        style: { width: zoom * 100 + '%', minWidth: 260 },
      },
      h(
        'defs',
        null,
        h(
          'marker',
          { id: graphId, markerWidth: 6, markerHeight: 6, refX: 5, refY: 3, orient: 'auto-start-reverse' },
          h('path', { d: 'M0 0L6 3L0 6Z', fill: 'var(--fm-edge)' }),
        ),
      ),
      h('circle', {
        cx: 175,
        cy: 151,
        r: 82,
        fill: 'none',
        stroke: 'var(--fm-line)',
        strokeDasharray: '2 5',
      }),
      group.map((name, i) => {
        const [x, y] = coord(i),
          dx = x - 175,
          dy = y - 151,
          len = Math.hypot(dx, dy)
        const match = edges.filter((e) => e.subject === name || e.target === name)
        const detail = match[0].detail
        const label =
          detail.match(
            /如师|为侄|义儿|之妻|之弟|次子|叹服|异志|临终荐|结义|义兄|义弟|义父|养子|父子|父女|母女|母子|兄弟|兄妹|姐弟|姐妹|夫妻|夫妇|挚友|好友|师徒|师生|弟子|主仆|上下级|同僚|部下|主公|君臣|主臣|盟友|结盟|决裂|敌对|仇敌|背叛|投奔|追随|拜师|拜为|效力|举荐|推荐|劝说|救助|交战|同乡|相识|相救/,
          )?.[0] ||
          detail
            .replaceAll(name, '')
            .replaceAll(main, '')
            .replace(/^[与和是为、，的 ]+/, '') ||
          '关联'
        const marker = 'url(#' + graphId + ')'
        const lx = 175 + dx * 0.55,
          ly = 151 + dy * 0.55
        return h(
          'g',
          { key: name },
          h('title', null, match.map((e) => e.subject + ' → ' + e.target + ' · ' + e.detail).join('\n')),
          h('line', {
            x1: 175 + (dx * 33) / len,
            y1: 151 + (dy * 33) / len,
            x2: x - (dx * 25) / len,
            y2: y - (dy * 25) / len,
            stroke: 'var(--fm-edge)',
            markerEnd: match.some((e) => e.target === name) ? marker : undefined,
            markerStart: match.some((e) => e.subject === name) ? marker : undefined,
          }),
          h(
            'text',
            {
              x: lx,
              y: ly + 3.5,
              fontSize: 10,
              textAnchor: 'middle',
              stroke: 'var(--fm-tint)',
              strokeWidth: 4,
              paintOrder: 'stroke',
              fill: 'var(--fm-mid)',
            },
            label.length > 4 ? label.slice(0, 4) + '…' : label,
          ),
        )
      }),
      node(main, 175, 151, true),
      group.map((name, i) => node(name, ...coord(i))),
    )
  return h(
    Fragment,
    null,
    fmTitle('人物关系', fmTxt('fm-meta', names.length + ' 人 · ' + g.edges.length + ' 条关系')),
    fmD(
      'fm-row',
      fmInput(filter, setFilter, { placeholder: '搜索姓名或别名', 'aria-label': '搜索姓名或别名' }),
      fmSelect(filtered.includes(main) ? main : '', choose, [['', '选择人物'], ...filtered], {
        'aria-label': '图谱中心人物',
      }),
    ),
    filter &&
      fmD(
        'fm-row wrap',
        filtered.length === 0
          ? '未找到相关人物'
          : filtered.slice(0, 12).map((n) => fmBtn(n, () => choose(n), 'small', null, { key: n })),
      ),
    h(
      'details',
      null,
      h('summary', null, slice ? '已按章回溯 · 修改范围' : '回溯到指定章节'),
      fmD(
        'fm-row wrap',
        fmSelect(scope, setScope, fmScope.slice(1), { 'aria-label': '回溯来源' }),
        fmInput(cut, setCut, { type: 'number', min: 1, placeholder: '章号', 'aria-label': '回溯章号' }),
        fmBtn('回溯', rewind, 'small'),
        fmBtn(
          '看最新',
          () => {
            setCut('')
            setSlice(null)
            setPage(0)
          },
          'text',
        ),
      ),
    ),
    !person
      ? fmEmpty('还没有人物', '到书库提取人物，或从章节原文中添加关系。')
      : h(
          Fragment,
          null,
          fmD(
            'fm-map',
            fmD(
              'fm-zoom',
              fmBtn('−', () => setZoom(Math.max(1, zoom - 0.25)), 'small', null, { 'aria-label': '缩小' }),
              fmBtn(Math.round(zoom * 100) + '%', () => setZoom(1), 'text'),
              fmBtn('+', () => setZoom(Math.min(2.25, zoom + 0.25)), 'small', null, { 'aria-label': '放大' }),
            ),
            fmD('fm-canvas', graph),
            fmD(
              'fm-row between',
              fmTxt('fm-meta', '点击人名切换中心'),
              others.length > 8 &&
                fmD(
                  'fm-row',
                  fmIconBtn('上一组', () => setPage(page - 1), 'back', { disabled: page === 0 }),
                  fmTxt('fm-small', page + 1 + ' / ' + Math.ceil(others.length / 8)),
                  fmIconBtn('下一组', () => setPage(page + 1), 'next', {
                    disabled: (page + 1) * 8 >= others.length,
                  }),
                ),
            ),
          ),
          fmTitle(main, fmTxt('fm-chip', others.length + ' 位关联人物')),
          person.aliases.length > 0 && fmD('fm-meta', '别称 · ' + person.aliases.join('、')),
          Object.entries(person.states).map(([k, r]) =>
            fmBtn(k + ' · ' + r.value, () => p.inspect(r), 'small', 'book', { key: k }),
          ),
          edges.map((e) =>
            h(
              'details',
              { key: e.id, className: 'fm-thread' },
              h('summary', null, e.subject + ' → ' + e.target + ' · ' + e.detail),
              e.history.map((r) => h(FmFact, { key: r.id, r, inspect: p.inspect, edit: p.edit })),
            ),
          ),
          person.history.length > 0 && fmTitle('人物经历'),
          person.history.map((r) => h(FmFact, { key: r.id, r, inspect: p.inspect, edit: p.edit })),
        ),
    g.ambiguous.length > 0 &&
      fmD(
        'fm-block',
        fmTitle('同名待辨认'),
        g.ambiguous.map((a) => h('p', { key: a.name }, a.name + ' · ' + a.candidates.join(' / '))),
        fmBtn('核对原文', () => p.switchTab('review'), 'small', 'book'),
      ),
  )
}

function FmModels({ ask, run, setError, setMessage, switchTab, busy }) {
  const [data, setData] = useState(null),
    [routes, setRoutes] = useState(null),
    [confirm, setConfirm] = useState('')
  const [test, setTest] = useState({})
  const roles = { EXTRACT: '记忆提取', REFINE: '模型精读', PLAN: '剧情规划', WRITE: '正文续写', REVIEW: '逐章审稿' }
  const update = (d) => {
    setData(d)
    setRoutes(d.selected)
  }
  useEffect(() => {
    ask('models')
      .then(update)
      .catch((e) => setError(e.message))
  }, [])
  if (!routes) return fmD('fm-empty', fmIcon('spin'), '正在读取可用模型')
  const candidates = routes.CANDIDATES || []
  const wantsFixed = !!data.options.WRITE.length
  const probe = (role) =>
    run('正在测试 ' + roles[role], async () => {
      setConfirm('')
      const d = await ask('probe', { role, model: routes[role] })
      setTest((t) => ({ ...t, [role]: { ms: d.elapsed_ms, model: routes[role] } }))
      setData((old) => ({ ...old, budget: d.budget }))
    })
  const save = () =>
    run('写入本书配置', async () => {
      const payload = { ...routes }
      if (candidates.length === 1) throw Error('试写请选择至少两个模型')
      update(await ask('configure', { routes: payload }))
      setMessage('本书模型设置已保存')
    })
  return h(
    Fragment,
    null,
    fmTitle(
      '模型设置',
      fmBtn('返回书库', () => switchTab('library'), 'text', 'back'),
    ),
    fmD(
      'fm-note mild',
      '当前服务累计请求 ' +
        data.budget.used +
        (data.budget.limit !== null ? ' / ' + data.budget.limit : '') +
        ' 次',
    ),
    h(
      'p',
      { className: 'fm-meta' },
      '按书选择通道。连接测试会发送一条不含书稿的付费请求。密钥由宿主或服务器管理。',
    ),
    Object.keys(roles).map((role) =>
      h(
        'div',
        { className: 'fm-block', key: role },
        fmD(
          'fm-row between',
          h('strong', null, roles[role]),
          routes[role] &&
            fmTxt(
              'fm-chip',
              data.server?.includes(routes[role])
                ? 'N100 直连'
                : data.bridge.includes(routes[role])
                  ? data.online.includes(routes[role])
                    ? 'DSH 已连接'
                    : 'DSH 等待连接'
                  : '服务器直连',
            ),
        ),
        fmSelect(
          routes[role] || '',
          (v) => {
            setRoutes({ ...routes, [role]: v })
            setConfirm('')
          },
          [['', role === 'EXTRACT' ? '关闭自动提取' : role === 'REFINE' ? '跟随记忆提取' : '未启用'], ...(data.options[role] || [])],
          { 'aria-label': roles[role] },
        ),
        fmD(
          'fm-row between',
          fmBtn(
            confirm === role ? '确认测试 1 次' : '测试连接',
            () => (confirm === role ? probe(role) : setConfirm(role)),
            'small',
            null,
            { disabled: !routes[role] || !!busy },
          ),
          test[role]?.model === routes[role] &&
            test[role] &&
            fmTxt('fm-meta', '通过 · ' + test[role].ms + ' ms'),
        ),
      ),
    ),
    wantsFixed
      ? fmD(
          'fm-block',
          fmTitle('匿名试写', fmTxt('fm-meta', '选择 2–5 个候选')),
          data.options.WRITE.map((m) =>
            h(
              'label',
              { key: m, className: 'fm-row fm-check' },
              h('input', {
                type: 'checkbox',
                checked: candidates.includes(m),
                disabled: candidates.length >= 5 && !candidates.includes(m),
                onChange: (e) =>
                  setRoutes({
                    ...routes,
                    CANDIDATES: e.target.checked ? [...candidates, m] : candidates.filter((x) => x !== m),
                  }),
              }),
              m,
            ),
          ),
        )
      : fmEmpty('尚未配置模型', '在服务器配置可选通道，或启用 Windows DSH 连接后刷新。'),
    fmBtn('保存本书模型', save, 'main', 'check', {
      disabled: !!busy || !Object.values(data.options).some((list) => list.length),
    }),
  )
}

function FmCard({ ask, busy, run, setError, switchTab, inspect }) {
  const [data, setData] = useState(null),
    [kind, setKind] = useState('长期约束'),
    [subject, setSubject] = useState('')
  const [detail, setDetail] = useState(''),
    [due, setDue] = useState(''),
    [phrase, setPhrase] = useState('')
  const load = () => ask('card').then(setData)
  useEffect(() => {
    load().catch((e) => setError(e.message))
  }, [])
  if (!data) return fmD('fm-empty', '正在读取续写状态')
  const add = () =>
    run('保存作者约束', async () => {
      await ask('rule', { rule: { kind, subject, detail, due: due ? +due : null, phrase } })
      setSubject('')
      setDetail('')
      setDue('')
      setPhrase('')
      await load()
    })
  return h(
    Fragment,
    null,
    fmTitle(
      '续写状态卡',
      fmBtn('书库', () => switchTab('library'), 'text', 'back'),
    ),
    fmD(
      'fm-block',
      fmTitle('下一章 · 续作 ' + data.next),
      fmD('fm-meta', data.open + ' 条伏笔待回收 · ' + data.unknown + ' 章尚未提取'),
      data.last && h('p', null, data.last.tail),
      data.last && fmBtn('回看末章', () => inspect(data.last), 'text', 'book'),
    ),
    fmD(
      'fm-block',
      fmTitle('作者约束', fmTxt('fm-meta', '使用续作章号')),
      data.active.map((r) =>
        h(
          'details',
          { key: r.id },
          h('summary', null, r.kind + ' · ' + r.subject + ' · ' + r.status),
          h('p', null, r.detail),
          r.due && fmD('fm-meta', '第 ' + r.due + ' 章'),
          r.phrase && fmD('fm-meta', '禁用短语 · ' + r.phrase),
          fmBtn(
            '归档此条',
            () =>
              run('归档', async () => {
                await ask('archive_rule', { key: r.id })
                await load()
              }),
            'small',
          ),
        ),
      ),
      h(
        'details',
        null,
        h('summary', null, '添加约束或承诺'),
        fmSelect(
          kind,
          (k) => {
            setKind(k)
            setPhrase('')
          },
          ['长期约束', '剧情承诺', '作者真相', '角色知情', '物资限制', '禁用表达'],
        ),
        fmLabel('对象', fmInput(subject, setSubject, { maxLength: 80 })),
        fmLabel('说明', fmArea(detail, setDetail, { maxLength: 400 })),
        fmLabel(
          kind === '作者真相' ? '最早可揭晓章' : '截止章（可选）',
          fmInput(due, setDue, { type: 'number', min: 1 }),
        ),
        ['作者真相', '禁用表达'].includes(kind) &&
          fmLabel('禁用短语', fmInput(phrase, setPhrase, { maxLength: 80 })),
        fmBtn('保存约束', add, 'main', null, { disabled: !!busy || !subject.trim() || !detail.trim() }),
      ),
    ),
    data.people.map((p) =>
      h(
        'details',
        { key: p.name },
        h('summary', null, p.name + ' · 知情与物资'),
        [...Object.values(p.states), ...p.changes].map((r) => h(FmFact, { key: r.id, r, inspect })),
      ),
    ),
    fmD(
      'fm-block',
      fmTitle('近期变化'),
      data.recent.map((r) => h(FmFact, { key: r.id, r, inspect })),
    ),
    fmBtn('转到续写', () => switchTab('pen'), 'main', 'pen'),
  )
}

function FmWriting(p) {
  const { ask, run, reload, busy, setMessage, setError, state: s, version, switchTab } = p
  const [chapter, setChapter] = useState(''),
    [count, setCount] = useState('1'),
    [goal, setGoal] = useState('')
  const [confirm, setConfirm] = useState(null),
    [runs, setRuns] = useState([]),
    [trial, setTrial] = useState(null)
  const [scores, setScores] = useState([]),
    [winner, setWinner] = useState('')
  const [ticket, setTicket] = useState(''),
    [receipts, setReceipts] = useState([])
  const [trials, setTrials] = useState([]),
    [pending, setPending] = useState(null)
  const first = chapter ? +chapter : (s?.latest || 0) + 1
  const labels = {
    blind: '匿名试写',
    batch: '开始逐章续写',
    sync: '补录已存章节',
    resume_batch: '恢复批次',
    accept: '执行已核对的请求',
  }
  const refresh = async () => {
    const data = await ask('runs')
    setPending(data.requests?.find((x) => x.status === 'pending') || null)
    setRuns(data.runs)
    setTrials(data.trials || [])
    setReceipts(data.receipts || [])
  }
  useEffect(() => {
    refresh().catch((e) => setError(e.message))
    const timer = setInterval(() => {
      if (!document.hidden) refresh().catch(() => {})
    }, 6000)
    return () => clearInterval(timer)
  }, [version])
  const show = (r) => {
    setTrial(r)
    setTicket(r.ticket)
    setScores(r.scores || r.entries.map(() => ''))
    setWinner(r.chosen ? String(r.chosen) : '')
  }
  const execute = ({ action, id, renew, key }) =>
    run(labels[action] + '中，请保留 DSH 连接', async () => {
      setConfirm(null)
      let d
      if (action === 'accept') {
        if (!pending || pending.id !== key) throw Error('待确认请求已变更')
        d = { key }
      } else if (action === 'resume_batch') d = { run: id, renew: !!renew }
      else {
        if (!Number.isInteger(first) || first < 1 || !Number.isInteger(+count) || +count < 1 || +count > 1000)
          throw Error('请检查章号与连续章节数')
        if (action !== 'sync' && !goal.trim()) throw Error('请填写续写方向')
        d = { chapter: first, count: action === 'blind' ? 1 : +count, query: goal }
      }
      try {
        const result = await ask(action, d)
        if (result.ticket) show(result)
        else {
          setReceipts(result.audits || [])
          setMessage('已核对并入库 ' + result.completed.length + ' 章')
          setChapter('')
        }
      } finally {
        await reload()
        await refresh()
      }
    })
  const vote = (action) =>
    run('更新试写记录', async () => {
      if (!ticket.trim()) throw Error('请输入试写票号')
      if (action !== 'ballot' && ticket !== trial?.ticket) throw Error('请先打开对应的匿名试写')
      const d = { query: ticket.trim() }
      if (action === 'score') {
        if (scores.some((x) => x === '' || !Number.isInteger(+x) || +x < 0 || +x > 100))
          throw Error('请逐项填入 0 到 100 的整数评分')
        d.scores = scores.map(Number)
        if (winner) d.pick = +winner
      }
      const r = await ask(action, d)
      if (!r.entries) throw Error('旧版试写只保留了模型名称')
      show(r)
      if (action === 'choose') setMessage('已启用优胜模型 ' + r.models[r.chosen - 1])
      await refresh()
    })
  const phase = (step) =>
    ({ context: '整理记忆', plan: '规划', write: '写稿', review: '审稿', approved: '复核与入库' })[
      step?.split('-')[0]
    ] || ''
  const name = (i) => '候选 ' + String.fromCharCode(65 + i)
  return h(
    Fragment,
    null,
    fmTitle(
      '逐章续写',
      fmBtn('模型设置', () => switchTab('models'), 'text', 'more'),
    ),
    pending &&
      fmD(
        'fm-block',
        fmTitle('来自公网面板的请求'),
        h('strong', null, labels[pending.payload.action]),
        h(
          'p',
          null,
          pending.payload.action === 'resume_batch'
            ? '批次 ' + pending.payload.run
            : '续作第 ' + pending.payload.chapter + ' 章起 · ' + pending.payload.count + ' 章',
        ),
        h('p', null, pending.payload.query),
        h('p', { className: 'fm-meta' }, '核对来源和内容后再执行。仍需在当前会话关联项目并批准细纲。'),
        fmD(
          'fm-row wrap',
          fmBtn('审核请求', () => setConfirm({ action: 'accept', key: pending.id }), 'main', null, {
            disabled: !!busy,
          }),
          fmBtn(
            '拒绝',
            () =>
              run('拒绝请求', async () => {
                await ask('withdraw', { key: pending.id })
                setConfirm(null)
                await refresh()
              }),
            'small',
          ),
        ),
      ),
    fmD('fm-meta', '已同步至续作第 ' + (s?.latest || 0) + ' 章。原著与续作分开编号。'),
    fmD(
      'fm-block',
      fmD(
        'fm-grid2',
        fmLabel(
          '续作起始章',
          fmInput(chapter, setChapter, { placeholder: String((s?.latest || 0) + 1), type: 'number', min: 1 }),
        ),
        fmLabel('章数', fmInput(count, setCount, { type: 'number', min: 1, max: 1000 })),
      ),
      fmLabel(
        '本批续写方向',
        fmArea(goal, setGoal, {
          maxLength: 2000,
          placeholder: '人物目标、必须保留的冲突，以及本批的收束点…',
        }),
      ),
      h(
        'p',
        { className: 'fm-meta' },
        '先在锻炉中关联同名项目并批准细纲。每章依次规划、写作、审稿、原生扫描和入库；遇到未批准章节就停下。',
      ),
      fmD(
        'fm-row wrap',
        fmBtn('匿名试写', () => setConfirm({ action: 'blind' }), '', null, { disabled: !!busy }),
        fmBtn('批量续写', () => setConfirm({ action: 'batch' }), 'main', 'pen', { disabled: !!busy }),
        fmBtn('补录定稿', () => setConfirm({ action: 'sync' }), 'text', 'sync', { disabled: !!busy }),
      ),
      confirm &&
        fmD(
          'fm-inset',
          h(
            'strong',
            null,
            confirm.key
              ? '执行上方请求 · ' + (labels[pending?.payload.action] || '请求已变化')
              : confirm.renew
                ? '重新生成未落盘章节'
                : confirm.id
                  ? '恢复已选批次'
                  : labels[confirm.action] +
                    ' · 第 ' +
                    first +
                    ' 章起，共 ' +
                    (confirm.action === 'blind' ? 1 : count) +
                    ' 章',
          ),
          confirm.renew && h('p', null, '将重新规划并生成当前章，重新计费。已落盘的章节只做同步。'),
          h(
            'p',
            null,
            confirm.action === 'blind'
              ? '向候选模型发送简报和相关原文，产生费用但不落盘。'
              : confirm.action === 'sync'
                ? '按 DSH 落盘文件补录，已启用记忆提取时可能产生费用。'
                : '已批准的内容将发送给配置的模型并产生费用。通过检查后会写入锻炉项目和 N100。',
          ),
          fmD(
            'fm-row',
            fmBtn('确认' + labels[confirm.action], () => execute(confirm), 'main', null, {
              disabled: !!busy,
            }),
            fmBtn('取消', () => setConfirm(null), 'text'),
          ),
        ),
    ),
    runs.length > 0 &&
      fmD(
        'fm-block',
        fmTitle('续写批次'),
        runs.slice(0, 8).map((r) =>
          h(
            'div',
            { className: 'fm-job', key: r.run },
            fmD(
              'fm-row between',
              h('strong', null, '第 ' + r.chapter + '–' + r.end + ' 章'),
              fmTxt('fm-chip', fmStates[r.status]),
              r.status === 'running'
                ? fmBtn(
                    '暂停',
                    async () => {
                      try {
                        await ask('halt', { run: r.run })
                        await refresh()
                      } catch (e) {
                        setError(e.message)
                      }
                    },
                    'small',
                  )
                : r.status !== 'complete' &&
                    fmBtn('恢复', () => setConfirm({ action: 'resume_batch', id: r.run }), 'small', null, {
                      disabled: !!busy,
                    }),
            ),
            r.status === 'failed' &&
              r.next > (s?.latest || 0) &&
              fmBtn(
                '重新生成本章',
                () => setConfirm({ action: 'resume_batch', id: r.run, renew: true }),
                'text',
                null,
                { disabled: !!busy },
              ),
            r.status === 'running' &&
              r.phase &&
              h('p', { className: 'fm-meta' }, '第 ' + r.next + ' 章 · ' + phase(r.phase)),
            h(
              'p',
              { className: 'fm-meta' },
              '已完成 ' +
                (r.next - r.chapter) +
                ' / ' +
                (r.end - r.chapter + 1) +
                ' 章 · ' +
                r.query.slice(0, 64),
            ),
            r.detail && h('p', null, r.detail),
          ),
        ),
      ),
    receipts.length > 0 &&
      fmD(
        'fm-block',
        fmTitle('近期定稿检查'),
        receipts.map((a) =>
          h(
            'details',
            { key: a.chapter },
            h(
              'summary',
              null,
              '第 ' +
                a.chapter +
                ' 章 · ' +
                a.chars +
                ' 字 · 文风分 ' +
                a.score +
                ' · 修订 ' +
                a.revision +
                ' 次',
            ),
            h(
              'p',
              { className: 'fm-meta' },
              a.reviewed ? '审稿通过，未发现阻断性冲突。' : '未取得审核回执。',
            ),
            Object.entries(a.observations || {}).map(([k, v]) =>
              h('p', { key: k }, h('strong', null, k + ' · '), v),
            ),
            [...(a.style || []), ...(a.warnings || []), ...(a.suggestions || [])].map((line, i) =>
              h('p', { key: i }, line),
            ),
          ),
        ),
      ),
    h(
      'details',
      { open: !!trial },
      h('summary', null, '匿名试写记录'),
      trials.length > 0 &&
        fmSelect(
          ticket,
          setTicket,
          [
            ['', '选择过往试写'],
            ...trials.map((t) => [
              t.ticket,
              '第 ' + t.chapter + ' 章 · ' + t.ticket.slice(0, 8) + ' · ' + (t.scored ? '已评分' : '未评分'),
            ]),
          ],
          { 'aria-label': '试写记录' },
        ),
      fmD(
        'fm-row',
        fmInput(ticket, setTicket, { placeholder: '粘贴票号', 'aria-label': '票号' }),
        fmBtn('打开', () => vote('ballot'), 'small'),
      ),
      trial &&
        trial.ticket === ticket &&
        fmD(
          'fm-stack',
          trial.entries.map((e, i) =>
            h(
              'details',
              { className: 'fm-thread', key: i },
              h('summary', null, name(i) + ' · ' + e.title + (trial.chosen === i + 1 ? ' · 优胜' : '')),
              trial.models && h('strong', null, trial.models[i]),
              fmD('fm-meta', fmNum(e.metrics?.chars) + ' 字 · 平均句长 ' + (e.metrics?.sentence || '—')),
              h('p', { className: 'fm-prose' }, e.content),
              fmLabel(
                '评分（0–100）',
                fmInput(scores[i] ?? '', (v) => setScores((old) => old.map((x, j) => (j === i ? v : x))), {
                  type: 'number',
                  min: 0,
                  max: 100,
                  disabled: !!trial.scores || !!trial.models,
                }),
              ),
            ),
          ),
          !trial.scores &&
            !trial.models &&
            fmLabel(
              '同分时优胜者',
              fmSelect(winner, setWinner, [
                ['', '自动选最高分'],
                ...trial.entries.map((_, i) => [i + 1, name(i)]),
              ]),
            ),
          trial.models &&
            trial.models.map((m, i) =>
              h('p', { key: m }, name(i) + ' · ' + m + ' · ' + (trial.scores?.[i] ?? '未评分')),
            ),
          fmD(
            'fm-row wrap',
            !trial.scores && !trial.models && fmBtn('提交匿名评分', () => vote('score'), 'main'),
            trial.scores && !trial.models && fmBtn('揭晓模型', () => vote('reveal'), 'main'),
            trial.chosen && trial.models && fmBtn('使用优胜模型', () => vote('choose'), 'main', 'check'),
          ),
        ),
    ),
  )
}
