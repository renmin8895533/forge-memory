// The same authenticated RPC, renderer and modal lifecycle as the rest of the panel.
export function studio(ui) {
  const {
    $,
    app,
    dialog,
    e,
    fmt,
    btn,
    ask,
    chip,
    jump,
    split,
    wrap,
    box,
    field,
    area,
    grid,
    select,
    hint,
    note,
    err,
    stack,
    row,
    modal,
    input,
    num,
    reader,
    confirmBox,
    navigate,
    refresh,
    toast,
    states,
    jobsHtml,
    book,
    status,
    trial,
  } = ui
  let report = null,
    at = 1,
    needle = '',
    nextChapter = 0,
    jumpTo = 0,
    historyPage = 0,
    draft = null,
    copiedPlan = null,
    last = null
  const labels = {
    rewrite: '重写',
    voice: '仿写',
    polish: '润色',
    plan: '细纲',
    manual: '手改稿',
    draft: '初稿',
    revision: '精修稿',
    review: '审稿',
  }
  const active = (j) => ['running', 'queued', 'pausing'].includes(j.status)
  const reset = () => {
    report = last = draft = copiedPlan = null
    at = 1
    previous = []
    needle = ''
    nextChapter = jumpTo = historyPage = 0
  }
  function load(value) {
    if (!report && value.map.preface) at = 1 + value.map.preface
    report = value
    if (!last) last = JSON.stringify(value.jobs.map((j) => [j.id, j.status]))
  }
  const offset = () => Number(report?.map?.preface || 0)
  const ordinal = (n) => Number(n) + offset()
  const label = (n) => (n <= offset() ? '卷首资料' : '第 ' + (n - offset()) + ' 章')
  const get = (k) => input(k, app)
  const val = (k) => num(k, app)
  const digits = 'type="number" min="1" max="1000000"'
  const notice = () => {
    const b = report.budget
    return b.limit == null
      ? '模型按实际用量计费'
      : '模型请求已用 ' + b.used + ' / ' + b.limit + ' 次，余 ' + Math.max(0, b.limit - b.used) + ' 次'
  }
  const asText = (text, cls = 'prose') => '<div class="' + cls + '">' + e(text) + '</div>'
  const clock = (t) =>
    new Date(t).toLocaleString('zh-CN', {
      month: 'numeric',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  const span = (s) =>
    s >= 3600
      ? Math.floor(s / 3600) + ' 时 ' + Math.floor((s % 3600) / 60) + ' 分'
      : s >= 60
        ? Math.floor(s / 60) + ' 分 ' + Math.floor(s % 60) + ' 秒'
        : Math.max(0, Math.round(s)) + ' 秒'
  const reportMetrics = (s) =>
    wrap(
      chip('均句 ' + s.average + ' 字') +
        chip('短句 ' + s.short_pct + '%') +
        chip('对白 ' + s.dialogue_pct + '%'),
    )
  function download(name, text) {
    const a = document.createElement('a')
    const url = URL.createObjectURL(new Blob(['\ufeff', text], { type: 'text/plain;charset=utf-8' }))
    a.href = url
    a.download = (book() + '-' + name).replace(/[\\/:*?"<>|]/g, '_') + '.md'
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 30000)
  }
  function track(name, done, total, unit, sub = '') {
    const p = total ? Math.min(100, Math.floor((1000 * done) / total) / 10) : 0
    return (
      '<div class="track">' +
      split('<strong>' + e(name) + '</strong>', '<b>' + p + '%</b>') +
      '<progress class="bar" aria-label="' +
      e(name) +
      '" value="' +
      done +
      '" max="' +
      (total || 1) +
      '"></progress>' +
      hint(fmt(done) + ' / ' + fmt(total) + ' ' + unit + (sub ? ' · ' + sub : '')) +
      '</div>'
    )
  }
  function metrics() {
    const { status: s, map: m, jobs, runs } = report
    const perf = report.performance
    const modes = { balanced: '均衡', fast: '高性能', eco: '节能' }
    const rows = jobs.filter(active)
    const ongoing = runs.find((r) => r.status === 'running')
    const lastIndex = jobs.find((j) => j.kind === 'index' && j.status === 'complete' && j.total > 0)
    const elapsed = lastIndex
      ? span((Date.parse(lastIndex.changed) - Date.parse(lastIndex.created)) / 1000)
      : ''
    return (
      '<div class="tracks">' +
      track('全书向量化', s.indexed, s.paragraphs, '段') +
      track('本地大纲提炼', m.mapped, m.chapters, '章', m.preface ? '另含卷首' : '') +
      track('场景拆解', report.lens || 0, s.source, '篇') +
      track('模型精读', m.refined, m.total, '篇') +
      track('结构化记忆', s.extracted, s.source + s.latest, '篇') +
      '</div>' +
      '<div class="pulse">' +
      split(
        hint((rows.length ? '后台运行中' : '当前无排队任务') + (elapsed ? '　上次索引历时 ' + elapsed : '')),
        hint(notice()),
      ) +
      (perf
        ? hint(
            (modes[perf.mode] || '均衡') +
              ' · BGE ' +
              (perf.model_loaded ? '已加载' : '待机') +
              (perf.cached ? ' · 本书已缓存' : '') +
              ' · 向量缓存 ' +
              (perf.cache_bytes / 1048576).toFixed(1) +
              ' / ' +
              perf.capacity_mb +
              ' MiB · 命中 ' +
              perf.hits +
              ' 次 · 分词与文风 ' +
              (perf.text_engine === 'rust' ? 'Rust' : 'Python'),
          )
        : '') +
      rows
        .map((j) => {
          const secs = (Date.parse(j.changed) - Date.parse(j.created)) / 1000
          const eta =
            j.status === 'running' && j.done > 0 && j.done < j.total && secs > 5
              ? ' · 预计还需 ' + span(((j.total - j.done) * secs) / j.done)
              : ''
          return track(ui.jobs[j.kind] || '后台任务', j.done, j.total, '', states[j.status] + eta)
        })
        .join('') +
      (ongoing
        ? hint('续作第 ' + ongoing.next + ' / ' + ongoing.end + ' 章 · ' + (ongoing.phase || '准备写作'))
        : '') +
      '</div>'
    )
  }
  function performanceSettings() {
    const p = report.performance
    const labels = { balanced: '均衡', eco: '节能', fast: '高性能' }
    const idle = (sec) => (sec ? span(sec) + '后释放' : '常驻')
    const choices = Object.entries(labels)
    const details = choices.map(([key, title]) => {
      const [mb, model, vectors] = p.presets[key]
      const memory = mb ? '缓存上限 ' + mb + ' MiB，空闲' + idle(vectors) : '不缓存向量'
      return row('<strong>' + e(title) + '</strong>' + hint(memory + ' · 模型' + idle(model)))
    })
    modal(
      '服务器性能',
      select('运行模式', 'perf', choices, p.mode) +
        stack(details.join('')) +
        note('设置对所有书生效，重启后保留。释放缓存不会删除索引，再次检索时按需加载。') +
        btn(
          '保存模式',
          async () => {
            const mode = input('perf')
            await ask('performance', { mode })
            await refresh('已切换到' + labels[mode] + '模式')
          },
          'primary',
        ),
    )
  }
  function dashboard() {
    return box(
      '全书处理进度',
      '<div id="all-progress" aria-live="polite">' + metrics() + '</div>',
      wrap(
        jump('reading', '阅读大纲', 'bare small', 'scroll') +
          jump('library', '管理任务', 'bare small', 'arrow') +
          (report.performance?.presets ? btn('性能设置', performanceSettings, 'bare small') : ''),
      ),
      'db',
    )
  }
  async function update(current) {
    if (!current() || document.hidden || dialog.open) return
    const value = await ask('library')
    if (!current() || dialog.open) return
    const now = JSON.stringify(value.jobs.map((j) => [j.id, j.status]))
    const changed = last !== now
    load(value)
    if ($('#all-progress')) $('#all-progress').innerHTML = metrics()
    const counts = $('#progress-count')
    if (counts) counts.textContent = notice()
    if (changed) {
      last = now
      if ($('#live-jobs')) $('#live-jobs').innerHTML = jobsHtml(value.jobs.slice(0, 5))
      if ($('#versions')) $('#versions').innerHTML = await versions()
      if (current()) toast('后台任务已更新')
    }
    return value
  }
  let previous = []
  async function readAt(n, query = '', direction = 0) {
    const root = $('#atlas-root')
    if (!root || root.hasAttribute('aria-busy')) return
    root.setAttribute('aria-busy', 'true')
    try {
      const start = Math.max(1, Math.min(n, report.map.total || 1))
      const page = await ask('reading', { start, limit: 6, query })
      if (!root.isConnected) return
      if (direction > 0) previous.push(at)
      else if (direction < 0) previous.pop()
      else previous = []
      at = start
      needle = query
      const scroll = $('#atlas-left').scrollTop
      const next = document.createElement('template')
      next.innerHTML = atlas(page)
      const incoming = next.content.firstElementChild
      for (const id of ['atlas-nav', 'atlas-left', 'atlas-pages']) {
        const old = $('#' + id, root)
        ui.release(old)
        old.replaceWith($('#' + id, incoming))
      }
      $('#atlas-left').scrollTop = scroll
      if (matchMedia('(max-width: 900px)').matches) $('#atlas-nav').scrollIntoView({ block: 'start' })
    } finally {
      root.removeAttribute('aria-busy')
    }
  }
  function cite(n, pos, q) {
    return btn(
      '段 ' + pos,
      () => reader({ origin: true, chapter: n, paragraph: pos, quote: q }),
      'bare small',
      'book',
    )
  }
  function mapItem(r) {
    const d = r.outline,
      x = r.detail
    const badges = (x ? chip('已精读') : '') + (d ? chip(d.dense ? '向量摘纲' : '文本摘纲') : '')
    const text = x
      ? asText(x.summary) +
        row('<b>代价与悬念</b>' + asText(x.stakes)) +
        row('<b>叙事手法</b>' + asText(x.craft)) +
        (x.voices.length ? row('<b>人物声音</b>' + x.voices.map((t) => asText(t)).join('')) : '') +
        x.turns
          .map((t) => row(asText(t.event) + split(hint('“' + t.quote + '”'), cite(r.n, t.pos, t.quote))))
          .join('')
      : ''
    const beats = d
      ? d.beats
          .map((b) => '<div class="beat">' + cite(r.n, b.pos, b.quote) + asText(b.quote) + '</div>')
          .join('')
      : ''
    const chips = d ? wrap(d.anchors.map((t) => btn(t, () => readAt(1, t), 'bare small')).join('')) : ''
    return (
      '<section class="box leaf">' +
      split('<h3>' + e(r.title) + '</h3>', wrap(badges)) +
      chips +
      text +
      (x ? '<details><summary>对照本地摘纲</summary>' + beats + '</details>' : beats || hint('待提炼')) +
      wrap(
        btn('阅读原文', () => reader({ origin: true, chapter: r.n }), 'small', 'book') +
          (!x ? btn('精读本章', () => refine(r.n), 'small', 'scroll') : '') +
          (!r.preface
            ? btn(
                '带入改写工坊',
                () => {
                  draft = { mode: 'rewrite', origin: true, start: r.n - offset() }
                  return navigate('workshop')
                },
                'small',
                'pen',
              )
            : ''),
      ) +
      '</section>'
    )
  }
  function refine(n) {
    if (n) return submitReading(n, n)
    modal(
      '模型精读',
      grid(
        field('起始章', 'read-start', Math.max(1, at - offset()), digits) +
          field('结束章', 'read-end', Math.max(1, at - offset()), digits),
      ) +
        note('按原书章号，单次最多 50 章。已有精读的章节会跳过。') +
        btn('核对范围', () => submitReading(ordinal(num('read-start')), ordinal(num('read-end'))), 'primary'),
    )
  }
  function submitReading(a, b) {
    if (!a || a > b || b > report.map.total || b - a >= 50) throw Error('请检查精读范围')
    const count = b - a + 1
    return confirmBox(
      '提交精读',
      label(a) +
        (a === b ? '' : ' 至 ' + label(b)) +
        '。将发送所选原文给提取模型，逐章生成因果梗概、转折引文和人物声音。预计最多处理 ' +
        count +
        ' 篇，重试会另计。' +
        notice(),
      async () => {
        await ask('refine', { start: a, end: b, confirm: true })
        await refresh('已交给 N100，关闭页面后继续处理')
      },
    )
  }
  async function exportMap() {
    const owner = book(),
      lines = ['# ' + owner + ' · 原著大纲', '本地摘纲为原文节选，模型精读为待核对的解读。']
    let start = 1
    while (start) {
      const page = await ask('reading', { start, limit: 100 })
      if (owner !== book()) return
      for (const r of page.items) {
        lines.push('## ' + r.title)
        const d = r.detail
        if (d)
          lines.push(
            '### 模型精读',
            d.summary,
            d.stakes,
            d.craft,
            ...d.voices,
            ...d.turns.map((t) => '- ' + t.event + '（段 ' + t.pos + '，' + t.quote + '）'),
          )
        if (r.outline)
          lines.push(
            '### 本地摘纲',
            r.outline.anchors.join(' · '),
            ...r.outline.beats.map((b) => '- 段 ' + b.pos + '　' + b.quote),
          )
      }
      start = page.next
    }
    download('原著提纲', lines.join('\n\n'))
  }
  async function reading() {
    const m = report.map
    if (at > m.total) at = 1
    const page = await ask('reading', { start: at, limit: 6, query: needle })
    return atlas(page)
  }
  function atlas(page) {
    const m = report.map
    const segment = m.arcs.find((a) => at >= a.start && at <= a.end)
    const controls = wrap(
      btn(
        '补提本地大纲',
        async () => {
          const r = await ask('outline')
          await refresh(r.total ? '本地摘纲已排队' : '本地大纲已是最新')
        },
        '',
        'scroll',
      ) +
        btn('范围精读', () => refine(), 'primary', 'pen') +
        btn('导出大纲', exportMap, '', 'out'),
    )
    const chapterField = field('原书章号', 'read-number', Math.max(1, at - offset()), digits)
    const filter = box(
      '阅读地图',
      stack(
        hint('每 20 章分为一组。关键句可跳回原段，常见词仅供定位。') +
          grid(
            select(
              '章节分组',
              'segment',
              m.arcs.map((a) => [
                a.start,
                '第 ' + a.first + ' – ' + a.last + ' 章　' + a.tags.slice(0, 3).join(' / '),
              ]),
              segment?.start,
            ) + chapterField,
          ) +
          wrap(
            btn('打开分组', () => readAt(val('segment')), 'small') +
              btn('按章跳转', () => readAt(ordinal(val('read-number'))), 'small') +
              (m.preface ? btn('查看卷首', () => readAt(1), 'bare small') : '') +
              btn('返回开篇', () => readAt(ordinal(1)), 'bare small'),
          ) +
          field('筛选章名、关键词或精读内容', 'find-outline', needle, 'maxlength="80"') +
          wrap(
            btn('筛选', () => readAt(1, get('find-outline')), 'primary small', 'search') +
              btn('清除', () => readAt(ordinal(1)), 'bare small'),
          ),
      ),
      chip(fmt(m.chapters) + ' 章'),
      'book',
    )
    const rhythm = box(
      '全书节奏',
      stack(
        reportMetrics(m.style) +
          hint('依据已摘纲的正文段落估算。短句按 12 字及以下统计。') +
          (segment
            ? row(
                '<b>第 ' +
                  segment.first +
                  ' – ' +
                  segment.last +
                  ' 章</b>' +
                  reportMetrics(segment.style) +
                  hint(segment.tags.join(' · ')),
              )
            : ''),
      ),
      '',
      'time',
    )
    const fallback = at > ordinal(1) && !needle ? Math.max(ordinal(1), at - 6) : 0
    const before = previous.at(-1) || fallback
    const pager = wrap(
      (before ? btn('上一页', () => readAt(before, needle, -1), 'small', 'left') : '') +
        chip(page.items.length ? '本页 ' + page.items.length + ' 章' : '暂无结果') +
        (page.next ? btn('下一页', () => readAt(page.next, needle, 1), 'small', 'arrow') : ''),
    )
    return (
      '<div id="atlas-root"><div id="atlas-nav">' +
      split(controls, pager) +
      '</div>' +
      '<div class="atlas"><div class="stack" id="atlas-left" tabindex="0" aria-label="全书节奏与定位">' +
      rhythm +
      filter +
      '</div><div class="stack" id="atlas-pages" tabindex="0" aria-label="章节摘纲" aria-live="polite">' +
      (page.items.map(mapItem).join('') || note('暂无对应提纲。')) +
      '</div></div></div>'
    )
  }

  function checks(report) {
    if (!report) return ''
    const matches = report.overlap
    return stack(
      wrap(
        (report.score == null ? '' : chip('DSH 扫描 ' + report.score, report.score > 60 ? 'warn' : '')) +
          chip('总计 ' + fmt(report.style.chars) + ' 字符') +
          chip('连续重合 ' + matches.percent + '%'),
      ) +
        reportMetrics(report.style) +
        (matches.fragments.length ? hint('重合片段　' + matches.fragments.join(' / ')) : '') +
        (report.flags.map(([n, msg]) => row(hint((n ? '段 ' + n + '　' : '') + msg))).join('') ||
          hint('本地规则未发现明显问题，仍需通读确认。')),
    )
  }
  function editor(key, value, mode, n) {
    modal(
      '保留手改稿',
      area('独立版本，不会覆盖原文或续作', 'hand-text', value, 30000) +
        field('修订说明', 'hand-reason', '', 'maxlength="360"') +
        wrap(
          btn(
            '存为新版本',
            async () => {
              const r = await ask('keep', {
                mode,
                chapter: n,
                text: input('hand-text'),
                query: input('hand-reason'),
                key,
              })
              if ($('#versions')) $('#versions').innerHTML = await versions()
              await compare(r.key)
            },
            'primary',
            'pen',
          ) + btn('导出当前文字', () => download('手改稿', input('hand-text'))),
        ),
      true,
    )
  }
  function diff(a, b) {
    const left = a.split(/\r?\n/).filter(Boolean),
      right = b.split(/\r?\n/).filter(Boolean)
    const column = (items, other, title) => {
      const known = new Set(other.map((t) => t.trim()))
      return (
        '<article><h3>' +
        e(title) +
        '</h3>' +
        items
          .map((t) => '<p class="' + (known.has(t.trim()) ? 'same' : 'edited') + '">' + e(t) + '</p>')
          .join('') +
        '</article>'
      )
    }
    return '<div class="compare">' + column(left, right, '对照稿') + column(right, left, '当前稿') + '</div>'
  }
  async function compare(key, first = false) {
    const r = await ask('manuscript', { key })
    const d = r.data,
      critique = r.siblings.review
    const previous = r.siblings.draft
    const base = (first && previous ? previous.text : r.source) || ''
    const options = wrap(
      btn(
        '导出 Markdown',
        () => download(labels[r.mode] + '-' + key.slice(0, 6), (d.plan ? d.plan + '\n\n' : '') + d.text),
        'small',
        'out',
      ) +
        btn('手动修订', () => editor(key, d.text, r.mode, r.chapter), 'small', 'pen') +
        (r.mode === 'plan'
          ? btn(
              '送到创作台',
              () => {
                nextChapter = r.chapter
                copiedPlan = d
                return navigate('desk')
              },
              'primary small',
              'arrow',
            )
          : btn(
              '再改一版',
              () => {
                draft = { mode: 'polish', text: d.text }
                return navigate('workshop')
              },
              'primary small',
              'arrow',
            )) +
        (r.stage === 'revision' && previous
          ? btn(first ? '对照原始稿' : '对照初稿', () => compare(key, !first), 'small')
          : ''),
    )
    const advice = critique
      ? box(
          '逐句审校',
          asText(critique.keep) +
            critique.issues
              .map((x) => row('<q>' + e(x.quote) + '</q>' + hint(x.why) + asText(x.fix)))
              .join('') +
            hint('已过滤 ' + critique.dropped + ' 条无法定位到初稿的意见。'),
          '',
          'review',
        )
      : ''
    modal(
      labels[r.mode] + ' · ' + labels[r.stage],
      options +
        hint(clock(r.created) + (d.model ? '　' + d.model : '')) +
        asText(d.note || '') +
        checks(d.checks) +
        advice +
        (d.plan ? box('全书大纲草案', asText(d.plan)) : '') +
        (base
          ? hint('左侧为对照稿，右侧为当前稿。浅色标记在另一稿中找不到完全相同文字的段落。') +
            diff(base, d.text)
          : asText(d.text)) +
        options,
      true,
    )
  }
  async function versions() {
    const r = await ask('versions', { limit: 9, offset: historyPage })
    return (
      (r.items
        .slice(0, 8)
        .map((v) =>
          row(
            split(
              btn(labels[v.mode] + ' · ' + labels[v.stage], () => compare(v.key), 'bare small', 'pen'),
              hint(fmt(v.chars) + ' 字符'),
            ) +
              hint(v.note || '独立版本') +
              hint(clock(v.created)),
          ),
        )
        .join('') || hint('尚未保存修订稿。')) +
      wrap(
        (historyPage > 0
          ? btn(
              '上一页',
              () => {
                historyPage -= 8
                return historyRefresh()
              },
              'small',
              'left',
            )
          : '') +
          (r.items.length > 8
            ? btn(
                '下一页',
                () => {
                  historyPage += 8
                  return historyRefresh()
                },
                'small',
                'arrow',
              )
            : ''),
      )
    )
  }
  async function historyRefresh() {
    $('#versions').innerHTML = await versions()
  }
  const taskBox = () =>
    box(
      '后台任务',
      '<div id="live-jobs">' + jobsHtml(report.jobs.slice(0, 5)) + '</div>',
      jump('library', '全部记录'),
      'time',
    )
  const budgetBox = () => '<div class="budget" id="progress-count">' + e(notice()) + '</div>'
  async function workshop() {
    const form = draft || {}
    draft = null
    const args = () => {
      const origin = get('material') === 'chapter'
      const start = ordinal(val('ref-chapter'))
      if (origin && (start <= offset() || start > report.map.total)) throw Error('请选择有效的参考章')
      return {
        mode: get('work-mode'),
        origin,
        start: origin ? start : 1,
        text: get('work-text'),
        query: get('work-goal'),
        target: val('length'),
        feedback: get('work-constraints'),
        chapter: status().latest + 1,
        revise: $('#second-pass').checked,
      }
    }
    function run() {
      const a = args()
      if (!a.query) throw Error('请填写写作目标')
      if (!a.text && !a.origin) throw Error('请粘贴稿件或选择本书章节')
      if (a.mode === 'voice' && !a.origin) throw Error('请选择本书章节作为仿写参考')
      confirmBox(
        '开始' + labels[a.mode],
        (a.origin
          ? '将发送原著' + label(a.start) + '和填写的内容给所选模型。'
          : '将发送你在这里填写的文字给所选模型。') +
          (a.revise ? '分初稿、审校、精修三步，通常 3 次请求。' : '通常为 1 次请求。') +
          '重试另计。' +
          notice(),
        async () => {
          await ask('workshop', { ...a, confirm: true })
          historyPage = 0
          draft = { ...a, start: a.start - offset() }
          await refresh('已交给 N100，稿件会保存到修订历史')
        },
      )
    }
    async function inspect() {
      const a = args()
      if (!a.text) throw Error('请先粘贴准备检查的文字')
      const results = await ask('inspect', { text: a.text, mode: a.mode, origin: a.origin, start: a.start })
      modal(
        '本地诊断',
        checks(results) +
          hint('扫描分数越高，触发的模板化表达越多。重合率按连续 16 字统计，不用于判定作者身份。'),
      )
    }
    const formHtml = stack(
      grid(
        select(
          '处理方式',
          'work-mode',
          [
            ['rewrite', '重写 · 改场面与叙事'],
            ['voice', '仿写 · 新人物与事件'],
            ['polish', '润色 · 保留作者声音'],
          ],
          form.mode || 'rewrite',
        ) +
          field(
            '目标字数，留空时沿用素材长度',
            'length',
            form.target || '',
            'type="number" max="12000" min="0"',
          ),
      ) +
        grid(
          select(
            '参考资料',
            'material',
            [
              ['none', '仅用粘贴稿'],
              ['chapter', '带入本书章节'],
            ],
            form.origin ? 'chapter' : 'none',
          ) + field('原书章号', 'ref-chapter', form.start || 1, digits),
        ) +
        area('稿件或新场景素材 · 选用原书重写时可留空', 'work-text', form.text || '', 18000) +
        area('写作目标 · 视角、欲望、阻碍与转折', 'work-goal', form.query || '', 2000) +
        area(
          '保留项与禁区 · 人物知情边界、设定、不能泄露的事',
          'work-constraints',
          form.feedback || '',
          1600,
        ) +
        '<label class="check"><input id="second-pass" type="checkbox" ' +
        (form.revise ? 'checked' : '') +
        '>增加独立审校与精修，保留初稿与修订意见</label>' +
        budgetBox() +
        wrap(
          btn('开始创作', run, 'primary', 'pen') +
            btn('本地诊断', inspect, '', 'review') +
            btn(
              '保存手稿',
              () => editor('', get('work-text'), get('work-mode'), status().latest + 1),
              '',
              'book',
            ),
        ),
    )
    return (
      '<div class="columns workshop">' +
      stack(
        box('改写工坊', formHtml, chip('独立版本'), 'pen') +
          hint('所有稿件存为独立版本。章节定稿仍需在创作台批准细纲。'),
      ) +
      stack(
        box(
          '修订历史',
          '<div id="versions">' + (await versions()) + '</div>',
          btn('刷新', historyRefresh, 'bare small', 'refresh'),
          'time',
        ) + taskBox(),
      ) +
      '</div>'
    )
  }

  async function desk() {
    const chapter = nextChapter || status().latest + 1
    const state = await ask('desk', { chapter })
    if (!state.exists)
      return box(
        '创建服务器写作项目',
        stack(
          note('原著已在书库。创建项目后，续作大纲、细纲、定稿和版本将保存在 N100。') +
            field('类型', 'genre', '', 'maxlength="20"') +
            area('故事一句话', 'logline', '') +
            btn(
              '为当前书目创建项目',
              async () => {
                await ask('project', { mode: 'init', kind: get('genre'), query: get('logline') })
                await refresh('原生写作项目已创建')
              },
              'primary',
              'book',
            ),
        ),
      )
    const proposed = copiedPlan
    copiedPlan = null
    const approved = state.approved.includes(chapter),
      saved = state.saved.includes(chapter)
    const savedPlan = state.plan.trim(),
      savedOutline = state.outline.trim()
    const data = () => ({ chapter, digest: state.stamp })
    function clean() {
      if (get('plan') !== savedPlan || get('outline') !== savedOutline)
        throw Error('有尚未保存的变更，请先保存后再继续')
    }
    async function project(mode) {
      const text = get(mode === 'save_book' ? 'plan' : 'outline')
      if (mode === 'save_chapter' && get('plan') !== savedPlan) throw Error('请先保存全书大纲')
      if (mode === 'approve') clean()
      const submit = async () => {
        const previous = get('outline')
        await ask('project', { ...data(), mode, text })
        if (mode === 'save_book' && previous !== savedOutline) copiedPlan = { text: previous }
        await refresh(mode === 'approve' ? '本章细纲已批准' : '已保存到 N100')
      }
      if (mode === 'approve')
        return confirmBox(
          '批准本章细纲',
          '批准当前已保存的续作第 ' + chapter + ' 章细纲。开始写作还需另行确认。',
          submit,
        )
      if (mode === 'save_book' && savedPlan)
        return confirmBox('更新全书大纲', '这会更新服务器上本书的大纲。请重新核对相关细纲。', submit)
      await submit()
    }
    const generate = () => {
      const query = get('goal')
      if (!query) throw Error('请填写本章目标')
      const origin = $('#carry-last').checked && status().source > 0
      const args = {
        mode: 'plan',
        chapter,
        text: get('plan'),
        origin,
        start: origin ? status().source : 1,
        query,
        confirm: true,
      }
      confirmBox(
        '起草细纲',
        '将全书大纲、本章目标' +
          (origin ? '和原著最后一章' : '') +
          '发送给规划模型。结果保存为草案，不能自动批准。' +
          notice(),
        async () => {
          await ask('workshop', args)
          dialog.close()
          toast('草案完成后在右侧修订历史查看')
        },
      )
    }
    function start(action) {
      clean()
      const query = get('goal'),
        count = action === 'serial' ? val('quantity') : 1
      if (action !== 'reconcile' && !query.trim()) throw Error('请填写写作目标')
      if (action === 'serial' && (!Number.isInteger(count) || count < 1 || count > 1000))
        throw Error('数量应在 1 到 1000 之间')
      const name = ui.jobs[action]
      const msg =
        action === 'reconcile'
          ? '同步服务器原生项目中的定稿、向量和记忆，记忆提取可能计费。'
          : action === 'serial'
            ? '顺序生成续作第 ' +
              chapter +
              ' 至 ' +
              (chapter + count - 1) +
              ' 章。每章会规划、写作、审校、原生扫描、保存并提取记忆，可能产生多次费用。'
            : '多模型将根据本章简报匿名试写，候选稿只用于盲评，按模型数计费。'
      confirmBox(name, msg + '将发送相关书稿、检索片段和记忆至已配置模型。' + notice(), async () => {
        await ask(action, { ...data(), query, count, confirm: true })
        toast('N100 已接收，关闭浏览器不影响执行')
        if ($('#live-jobs')) $('#live-jobs').innerHTML = jobsHtml((await ask('jobs')).jobs.slice(0, 5))
      })
    }
    const header = split(
      wrap(
        chip('N100 · 原生 DSH') +
          chip('已定稿 ' + state.saved.length + ' 章') +
          chip('已批准 ' + state.approved.length + ' 章'),
      ) + hint('续作独立编号，下一章为第 ' + (status().latest + 1) + ' 章'),
      jump('writing', 'DSH 交接与历史批次', 'bare small', 'arrow'),
    )
    const navigator = wrap(
      field('续作章号', 'edit-number', chapter, digits) +
        btn(
          '打开细纲',
          () => {
            clean()
            nextChapter = val('edit-number')
            if (!Number.isInteger(nextChapter) || nextChapter < 1 || nextChapter > 1000000) {
              nextChapter = 0
              throw Error('请输入有效章号')
            }
            return navigate('desk')
          },
          'small',
          'book',
        ) +
        btn(
          '下一待写章',
          () => {
            clean()
            nextChapter = 0
            return navigate('desk')
          },
          'bare small',
        ),
    )
    const plan = box(
      '全书大纲',
      stack(
        area('卷段、章节范围与关键转折', 'plan', savedPlan || proposed?.plan || '', 80000) +
          wrap(
            btn('保存全书大纲', () => project('save_book'), 'small', 'book') +
              btn('导出大纲', () => download('全书大纲', get('plan')), 'small', 'out'),
          ),
      ),
      '',
      'scroll',
    )
    const outline = box(
      '续作第 ' + chapter + ' 章',
      stack(
        navigator +
          (state.blocked ? err('连续退稿已触发保护。请修改细纲并重新批准，再恢复任务。') : '') +
          (proposed ? note('已载入规划草案，请核对后保存。原有全书大纲会保留。') : '') +
          area('细纲 · 包含卷段对齐、本章必写场景与节拍', 'outline', proposed?.text || savedOutline, 80000) +
          wrap(
            (!saved
              ? btn('保存细纲', () => project('save_chapter'), 'small', 'book') +
                (!approved ? btn('批准细纲', () => project('approve'), 'primary small', 'review') : '')
              : '') +
              btn(
                '查看原生简报',
                async () => {
                  const r = await ask('project', { ...data(), mode: 'brief' })
                  modal('原生章节简报', asText(r.brief), true)
                },
                'small',
                'card',
              ) +
              (saved && chapter <= status().latest
                ? btn('阅读定稿', () => reader({ origin: false, chapter }), 'small', 'book')
                : ''),
          ),
      ),
      chip(saved ? '已定稿' : approved ? '已批准' : '待批准', !saved && !approved ? 'warn' : ''),
      'pen',
    )
    const run = box(
      '写作目标',
      stack(
        area('目标、冲突与边界', 'goal', '') +
          '<label class="check"><input type="checkbox" id="carry-last">起草时参考原著最后一章</label>' +
          wrap(btn('起草细纲', generate, '', 'scroll') + jump('card', '检查连续性')) +
          field('批量续写章数 · 逐章批准后可执行', 'quantity', 1, 'type="number" min="1" max="1000"') +
          budgetBox() +
          wrap(
            saved
              ? btn('同步定稿', () => start('reconcile'), 'primary', 'db')
              : btn('批量续写', () => start('serial'), 'primary', 'pen') +
                  btn('匿名试写', () => start('audition')),
          ),
      ),
      '',
      'pen',
    )
    const latest = report.jobs.find((j) => j.kind === 'audition' && j.params.ticket)
    return (
      header +
      '<div class="columns writing-desk">' +
      stack(plan + outline) +
      stack(
        run +
          (latest
            ? box(
                '匿名试写',
                btn('打开最近一轮盲评', () => trial(latest.params.ticket), 'small', 'review'),
              )
            : '') +
          taskBox() +
          box(
            '修订历史',
            '<div id="versions">' + (await versions()) + '</div>',
            btn('刷新', historyRefresh, 'bare small', 'refresh'),
            'time',
          ),
      ) +
      '</div>'
    )
  }
  return {
    reading,
    workshop,
    desk,
    dashboard,
    update,
    load,
    offset,
    ordinal,
    label,
    reset,
    clock,
    span,
    initial: () => {
      at = ordinal(1)
    },
  }
}
