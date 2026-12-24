// Authenticated workbench. Only the presentation preference persists on this device.
export function workspace(ui) {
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
    book,
    status,
    studioUI,
    jobs,
  } = ui
  const { ordinal, label, offset } = studioUI
  const get = (k) => input(k, app),
    number = (k) => num(k, app)
  const canvas = (kind, args = {}) => ask('canvas', { kind, ...args })
  const write = (kind, args = {}) => ask('notebook', { kind, ...args })
  const many = (v, fn, empty = '') => (v.length ? v.map(fn).join('') : empty ? hint(empty) : '')
  const folds = (name, body, open = false) =>
    '<details class="fold"' +
    (open ? ' open' : '') +
    '><summary>' +
    e(name) +
    '</summary>' +
    body +
    '</details>'
  const prose = (t) => '<div class="prose">' + e(t) + '</div>'
  const tri = (html) => '<div class="three">' + html + '</div>'
  const nums = 'type="number" min="1" step="1"'
  const roles = {
    EXTRACT: '原著提取',
    PLAN: '剧情规划',
    WRITE: '正文创作',
    REVIEW: '逻辑审稿',
    STYLE: '文风校准',
    READER: '读者评审',
    REVISE: '文字精修',
    CHIEF: '主编终审',
  }
  const scopes = { book: '本书', genre: '同类型', all: '全书库' }
  const stage = { ...roles, SCENE: '场景设计' }
  let lane = '',
    chapter = 1,
    exam = '',
    filters = {},
    suggest = [],
    working = new Map(),
    ignored = new Set()
  function reset() {
    lane = exam = ''
    chapter = 1
    filters = {}
    suggest = []
    working.clear()
    ignored.clear()
  }
  function stash() {
    const root = $('#manuscript')
    if (root && root.dataset.book === book() && root.dataset.idKey.startsWith(lane + ':')) {
      const item = {
        text: get('manuscript'),
        plan: get('plot'),
        memory: get('memory'),
        rev: +root.dataset.rev,
      }
      if (root.dataset.dirty) working.set(root.dataset.idKey, item)
    }
  }
  app.addEventListener('input', (ev) => {
    const root = ev.target.closest('#manuscript')
    if (root) root.dataset.dirty = '1'
  })
  window.addEventListener('beforeunload', (ev) => {
    if ($('#manuscript')?.dataset.dirty || working.size) {
      ev.preventDefault()
      ev.returnValue = true
    }
  })
  function task(kind, body, warning, finish) {
    const target = book()
    confirmBox('提交模型任务', warning + ' 将发送所需素材并消耗模型额度。', async () => {
      if (target !== book()) throw Error('书库已更换')
      await ask('create_task', { kind, ...body, confirm: true })
      if (finish) return finish()
      await navigate('ops')
      toast('任务已排队，完成后返回查看')
    })
  }
  async function download(key = '') {
    const x = await canvas('epub', { key })
    const url = URL.createObjectURL(
      new Blob([Uint8Array.from(atob(x.data), (c) => c.charCodeAt(0))], { type: 'application/epub+zip' }),
    )
    const a = document.createElement('a')
    a.href = url
    a.download = x.name.replace(/[\\/:*?"<>|]/g, '_') + '.epub'
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 30000)
  }
  async function models() {
    const d = await ask('models'),
      s = d.settings,
      c = d.catalog
    const names = Object.keys(c)
    const labelFor = (k) => [c[k]?.display, c[k]?.label || k].filter(Boolean).join(' · ')
    const options = (keys) => keys.map((k) => [k, labelFor(k)])
    const route = (k) =>
      d.server.includes(k)
        ? 'N100 直连'
        : d.bridge.includes(k)
          ? d.online.includes(k)
            ? 'DSH 在线'
            : '需 DSH 在线'
          : '服务端'
    function probe(role) {
      const model = get(role)
      if (!model) throw Error('请先选择模型')
      confirmBox(
        '测试连接',
        '使用已保存的参数测试 ' + labelFor(model) + '，会产生一次模型请求，不发送书稿。',
        async () => {
          const result = await ask('probe', { role, model, confirm: true })
          toast('连接正常 · ' + result.elapsed_ms + ' ms')
        },
      )
    }
    const save = async () => {
      const routes = Object.fromEntries(Object.keys(roles).map((k) => [k, get(k)]))
      routes.CANDIDATES = Array.from(app.querySelectorAll('[name=writer]:checked'), (x) => x.value)
      if (routes.CANDIDATES.length === 1 || routes.CANDIDATES.length > 5)
        throw Error('请选择 2 至 5 个候选，或清空以停用')
      const profiles = {},
        fallback = {}
      names.forEach((k, i) => {
        profiles[k] = {}
        for (const p of ['effort', 'context', 'output', 'temperature', 'input_price', 'output_price']) {
          const val = get(p + i)
          if (val !== '') profiles[k][p] = p === 'effort' ? val : Number(val)
        }
        const other = get('fallback' + i)
        if (other) fallback[k] = other
      })
      await ask('configure', {
        routes,
        fact: {
          profiles,
          fallback,
          daily: number('daily'),
          daily_cost: number('daily_cost'),
          genre: get('genre'),
        },
      })
      await refresh('已保存本书模型、参数和预算')
    }
    const providers = Object.groupBy
      ? Object.groupBy(names, (k) => c[k].display || '已有通道')
      : names.reduce((a, k) => {
          ;(a[c[k].display || '已有通道'] ??= []).push(k)
          return a
        }, Object.create(null))
    const price = 'type="number" min="0" step="any"'
    const params = (k) => {
      const i = names.indexOf(k),
        v = c[k],
        p = s.profiles?.[k] || {}
      const efforts = v.efforts?.length
        ? v.efforts
        : ['off', 'none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max']
      return folds(
        (v.label || k) + '　·　' + route(k),
        stack(
          hint(k + '　' + (v.protocol || '')) +
            tri(
              select('思考强度', 'effort' + i, [['', '跟随模型'], ...efforts], p.effort) +
                field(
                  '上下文上限',
                  'context' + i,
                  p.context,
                  'type="number" min="1024" placeholder="' + (v.context || '自动') + '"',
                ) +
                field(
                  '输出上限',
                  'output' + i,
                  p.output,
                  'type="number" min="128" placeholder="' + (v.output || '自动') + '"',
                ),
            ) +
            tri(
              field('温度 0–2', 'temperature' + i, p.temperature, price + ' max="2"') +
                field('输入单价 / 百万词元', 'input_price' + i, p.input_price, price) +
                field('输出单价 / 百万词元', 'output_price' + i, p.output_price, price),
            ) +
            select(
              '临时故障时切换至',
              'fallback' + i,
              [['', '不切换'], ...options(names.filter((x) => x !== k))],
              s.fallback?.[k],
            ),
        ),
      )
    }
    return (
      '<div class="savebar">' +
      split(hint('本书独立设置 · 密钥保留在服务端或 DSH'), btn('保存全部设置', save, 'primary', 'check')) +
      '</div>' +
      box(
        '模型提供商',
        hint(
          '展开模型可修改推理强度、上下文、温度、单价和备用通道。留空沿用默认参数，实际能力以提供商为准。',
        ) +
          many(
            Object.entries(providers),
            ([name, keys]) =>
              row(split('<b>' + e(name) + '</b>', chip(keys.length + ' 个模型')) + many(keys, params)),
            '尚未同步模型',
          ),
        chip(names.length + ' 个通道'),
        'db',
      ) +
      box(
        '角色分工',
        grid(
          many(Object.entries(roles), ([k, name]) =>
            stack(
              select(name, k, [['', '沿用默认或停用'], ...options(d.options[k])], d.selected[k]) +
                split(
                  hint(d.selected[k] ? route(d.selected[k]) : '未指定'),
                  btn('测试连接', () => probe(k), 'bare small'),
                ),
            ),
          ),
        ),
        hint('测试单独计费'),
        'people',
      ) +
      box(
        '盲评候选',
        grid(
          many(
            d.options.WRITE,
            (k) =>
              '<label class="check"><input name="writer" type="checkbox" value="' +
              e(k) +
              '" ' +
              (d.selected.CANDIDATES.includes(k) ? 'checked' : '') +
              '>' +
              e(labelFor(k)) +
              '</label>',
          ),
        ),
        hint('选 2–5 个，读者评审需独立'),
      ) +
      box(
        '预算与偏好',
        stack(
          tri(
            field('作品类型', 'genre', s.genre, 'maxlength="36"') +
              field('每日请求上限', 'daily', s.daily || 0, 'type="number" min="0"') +
              field('每日费用阈值', 'daily_cost', s.daily_cost || 0, price),
          ) +
            hint(
              '每日按北京时间重置。0 关闭本书限制。请按统一币种填写单价，费用根据接口用量估算。全局请求上限始终生效。',
            ),
        ),
        chip('全局已用 ' + d.budget.used + (d.budget.limit == null ? '' : ' / ' + d.budget.limit)),
      )
    )
  }
  function cite(v) {
    return row(
      btn(
        label(v.n) + ' · 段 ' + v.pos,
        () => reader({ chapter: v.n, origin: true, paragraph: v.pos, quote: v.quote }),
        'bare small',
        'book',
      ) + prose(v.quote),
    )
  }
  async function study() {
    const x = await canvas('study', { limit: 12, ...filters })
    const pairs = (a) =>
      a
        .slice(0, 5)
        .map(([k, v]) => k + ' ' + v)
        .join(' · ')
    const move = async (n) => {
      filters.offset = n
      await navigate('study', true)
    }
    const filter = async () => {
      const start = number('from'),
        end = number('until')
      if (end && end < start) throw Error('终章须大于或等于起章')
      filters = {
        query: get('scene'),
        text: get('match'),
        start: start ? ordinal(start) : 1,
        end: end ? ordinal(end) : null,
        offset: 0,
      }
      await navigate('study', true)
    }
    const pos = filters.offset || 0
    return (
      box(
        '原文场景库',
        stack(
          grid(
            select('场景与设定', 'scene', x.scenes, filters.query || '交锋') +
              field('词句或章名', 'match', filters.text, 'maxlength="80"'),
          ) +
            grid(
              field('起章 · 可空', 'from', filters.start > offset() ? filters.start - offset() : '', nums) +
                field('终章 · 可空', 'until', filters.end ? filters.end - offset() : '', nums),
            ) +
            wrap(
              btn('查找例段', filter, 'primary small', 'search') +
                btn(
                  '清空条件',
                  () => {
                    filters = {}
                    return navigate('study')
                  },
                  'bare small',
                ) +
                btn(
                  '补全拆解',
                  async () => {
                    await write('schedule', { mode: 'lens', index: 1 })
                    await navigate('ops')
                  },
                  'small',
                  'refresh',
                ) +
                jump('reading', '精读地图'),
            ),
        ),
        chip('范围内已拆 ' + x.done + ' 章'),
        'book',
      ) +
      (x.done
        ? box(
            '三个时期的写法',
            tri(
              many(x.phases, (p) =>
                row(
                  stack(
                    '<b>' +
                      e(label(p.first) + ' — ' + label(p.last)) +
                      '</b>' +
                      hint(
                        '句均 ' +
                          p.style.average +
                          ' 字 · 短句 ' +
                          p.style.short_pct +
                          '% · 对白 ' +
                          p.style.dialogue_pct +
                          '%',
                      ) +
                      hint('视角线索　' + pairs(p.pov)) +
                      hint('场景　' + pairs(p.counts)) +
                      hint('常用词　' + pairs(p.words)) +
                      hint('段首　' + pairs(p.leads)) +
                      hint('收尾　' + pairs(p.endings)),
                  ),
                ),
              ),
            ),
            hint('本地统计 · 线索需核对'),
          ) +
          grid(
            stack(
              box('匹配例段', many(x.samples, cite, '该条件下没有例段。'), chip(x.count + ' 处'), 'search') +
                wrap(
                  (pos ? btn('上一页', () => move(Math.max(0, pos - 12)), 'small', 'left') : '') +
                    (pos + 12 < Math.max(x.count, x.cause_count)
                      ? btn('下一页', () => move(pos + 12), 'small', 'arrow')
                      : ''),
                ),
            ) +
              stack(
                box(
                  '因果线索',
                  many(x.causes.slice(0, 12), cite, '暂无因果标记。'),
                  hint(x.cause_count + ' 条 · 按原文顺序'),
                  'thread',
                ) +
                  box(
                    '待核实的伏笔',
                    many(
                      x.inferences,
                      (t) => folds(t.term + ' · ' + t.confidence, many(t.evidence, cite)),
                      '缺少跨章重复证据。',
                    ),
                  ),
              ),
          ) +
          grid(
            box(
              '阶段与转折',
              many(x.arcs, (a) =>
                folds(
                  label(a.start) + ' — ' + label(a.end),
                  hint(a.tags.join(' · ')) +
                    prose(a.hint) +
                    btn(
                      '查看峰值 · ' + label(a.peak),
                      () => reader({ origin: true, chapter: a.peak }),
                      'bare small',
                    ),
                ),
              ),
            ) +
              box(
                '人物轨迹',
                many(
                  x.people,
                  (p) =>
                    folds(
                      p.name + ' · ' + label(p.first) + ' 至 ' + label(p.last),
                      many(p.events, (v) =>
                        row(btn(label(v.chapter), () => reader(v), 'bare small') + hint(v.detail)),
                      ),
                    ),
                  '提取并校订原著记忆后会显示人物状态。',
                ),
                jump('graph', '人物图谱'),
              ),
          )
        : note('可先补全本地拆解，或调整章节范围。'))
    )
  }

  function fork(d) {
    modal(
      '创建独立分支',
      stack(
        field('名称', 'name', '', 'maxlength="64"') +
          select('写作模式', 'mode', Object.entries(d.modes), 'continue') +
          field('从原书第几章开始写', 'first', Math.max(1, status().source - offset() + 1), nums) +
          hint(
            '续写或平行世界只取分叉前的原文。重写、重构和精修还会取对应原章。仿写只取统计特征。分支稿与原书分开保存。',
          ) +
          btn(
            '创建分支',
            async () => {
              const first = num('first')
              if (!first) throw Error('请指定起章')
              const out = await write('fork', {
                mode: input('mode'),
                query: input('name'),
                start: ordinal(first),
              })
              stash()
              lane = out.key
              chapter = ordinal(first)
              suggest = []
              await navigate('branches')
            },
            'primary',
            'plus',
          ),
      ),
    )
  }
  function ruleEditor(t = '') {
    modal(
      '记录写作偏好',
      stack(
        area('编辑后确认，后续分支生成才会采用', 'rule', t, 300) +
          select('适用范围', 'scope', Object.entries(scopes), 'book') +
          hint('同类型偏好需要先在模型设置里填写作品类型。') +
          btn(
            '确认采用',
            async () => {
              await write('rule', { text: input('rule'), mode: input('scope') })
              suggest = suggest.filter((x) => x !== t)
              await refresh('已录入')
            },
            'primary',
            'check',
          ),
      ),
    )
  }
  function rules(d) {
    return box(
      '写作偏好' + (d.genre ? ' · ' + d.genre : ''),
      hint('保存修改后，本地会根据前后差异提出建议。仅经你确认的规则才会生效。') +
        many(suggest, (x) =>
          row(
            split(
              hint('建议 · ' + x),
              wrap(
                btn('编辑采用', () => ruleEditor(x), 'small') +
                  btn(
                    '忽略',
                    () => {
                      suggest = suggest.filter((s) => s !== x)
                      return navigate('branches', true)
                    },
                    'bare small',
                  ),
              ),
            ),
          ),
        ) +
        many(d.rules, (x) =>
          row(
            split(
              wrap(chip(scopes[x.scope]) + e(x.rule)),
              btn(
                '移除',
                () =>
                  confirmBox('移除偏好', '会影响范围内的所有分支。', async () => {
                    await write('rule', { op: 'remove', key: x.key })
                    await refresh('已移除')
                  }),
                'bare small',
              ),
            ),
          ),
        ),
      btn('添加', () => ruleEditor(), 'small', 'plus'),
    )
  }
  function manuscript() {
    return $('[name=manuscript]', app)
  }
  async function audit() {
    const editor = manuscript(),
      raw = editor.value
    const lines = raw.split('\n'),
      positions = lines.map((t, i) => (t.trim() ? i : null)).filter((i) => i !== null)
    const report = await canvas('audit', { text: raw })
    const show = (i, tip) => {
      const source = lines[positions[i]].trim()
      const key = lane + ':' + chapter + ':' + i + ':' + source
      const options = report.alternatives.find((x) => x.value.source === source)?.value
      const choose = (t) => {
        if (!editor.isConnected || editor.value !== raw) throw Error('正文已变，请重新诊断')
        lines[positions[i]] = t
        if (lines.join('\n').length > 60000) throw Error('正文超过 6 万字')
        editor.value = lines.join('\n')
        editor.dispatchEvent(new Event('input', { bubbles: true }))
        dialog.close()
        editor.focus()
        toast('已替换，可继续修改并保存新版本')
      }
      modal(
        '逐段精修 · 第 ' + (i + 1) + ' 段',
        stack(
          note(tip) +
            prose(source) +
            (options
              ? grid(
                  box(
                    '克制版',
                    prose(options.a),
                    btn('采用 A', () => choose(options.a), 'small'),
                  ) +
                    box(
                      '场景版',
                      prose(options.b),
                      btn('采用 B', () => choose(options.b), 'small'),
                    ),
                )
              : '') +
            area('手动修订', 'patch', source, 6000) +
            wrap(
              btn('采用手改', () => choose(input('patch')), 'primary') +
                btn('保留原段', () => {
                  ignored.add(key)
                  dialog.close()
                  toast('本次保留原段')
                }) +
                btn(options ? '重新生成两版' : '模型精修两版', () =>
                  task(
                    'paragraph',
                    { text: source, chapter, query: tip },
                    '仅发送所选段落和精修目标。完成后重新打开逐段精修即可选稿。',
                    () => toast('已提交，可在任务中心查看进度'),
                  ),
                ),
            ),
        ),
        true,
      )
    }
    const active = report.issues.filter(
      (x) => !ignored.has(lane + ':' + chapter + ':' + x.index + ':' + lines[positions[x.index]].trim()),
    )
    modal(
      '逐段精修',
      stack(
        hint('本地提示仅供编辑参考。确认替换后仍需保存正文。') +
          wrap(
            field('指定非空段号', 'paragraph', 1, nums) +
              btn(
                '查看段落',
                () => {
                  const i = num('paragraph') - 1
                  if (positions[i] == null) throw Error('超出段落范围')
                  show(i, '保留原意和叙述视角，修正不自然的节奏与措辞')
                },
                'small',
              ),
          ) +
          many(
            active,
            (x) =>
              row(
                split(
                  chip('段 ' + (x.index + 1) + ' · ' + x.label),
                  btn('比较与修订', () => show(x.index, x.tip), 'small'),
                ) +
                  prose(x.excerpt) +
                  hint(x.tip),
              ),
            '暂无未处理的规则提示。',
          ),
      ),
      true,
    )
  }
  async function branches() {
    const [d, skills] = await Promise.all([canvas('branch', { key: lane, chapter }), canvas('skills')])
    const change = (key, i) => {
      stash()
      lane = key
      chapter = i
      suggest = []
      return navigate('branches')
    }
    const header = box(
      '分支书架',
      wrap(
        many(
          d.lanes,
          (x) =>
            btn(
              x.name + ' · ' + d.modes[x.mode],
              () => change(x.key, x.cut + 1),
              lane === x.key ? 'primary small' : 'small',
            ),
          '创建分支后即可独立写作、精修或复盘历史版本。',
        ),
      ),
      btn('新建分支', () => fork(d), 'small', 'plus'),
      'nodes',
    )
    if (!lane) return header + rules(d)
    const { n, leaf, chapters } = d
    chapter = n
    const id = lane + ':' + n,
      cached = working.get(id)
    const doc = cached || leaf
    async function save(approved) {
      const out = await write('save', {
        key: d.lane.key,
        chapter: n,
        revision: doc.rev,
        text: manuscript().value,
        brief: get('plot'),
        query: get('memory'),
        fact: { approved },
      })
      working.delete(id)
      delete $('#manuscript').dataset.dirty
      suggest = out.suggest
      await refresh('已保存第 ' + out.rev + ' 版')
    }
    const versions = folds(
      '历史版本 · ' + d.versions.length,
      many(
        d.versions,
        (x) =>
          row(
            split(
              hint('v' + x.rev + ' · ' + x.date),
              btn(
                '查看',
                async () => {
                  const old = (await canvas('branch', { key: lane, chapter: n, revision: x.rev })).leaf
                  modal(
                    '历史稿 · v' + x.rev,
                    stack(
                      prose(old.plan) +
                        prose(old.text) +
                        note(old.memory) +
                        btn(
                          '载入编辑区',
                          () => {
                            for (const [k, v] of [
                              ['manuscript', old.text],
                              ['memory', old.memory],
                              ['plot', old.plan],
                            ])
                              $('[name=' + k + ']', app).value = v
                            $('#manuscript').dataset.dirty = '1'
                            dialog.close()
                          },
                          'small',
                        ),
                    ),
                    true,
                  )
                },
                'bare small',
              ),
            ),
          ),
        '本章尚未保存。',
      ),
    )
    const next = (chapters.at(-1)?.n || d.lane.cut) + 1
    const openDraft = () => {
      if ($('#manuscript').dataset.dirty || cached) throw Error('先保存手动修改，再生成新版本。')
      const mode = get('pipeline'),
        count = number('batch'),
        steps = { eco: 2, fine: 5, max: 8 }[mode]
      if (!Number.isInteger(count) || count < 1 || count > 50) throw Error('每批限 1–50 章')
      task(
        'draft',
        {
          chapter: n,
          revision: leaf.rev,
          key: lane,
          mode,
          count,
          target: number('length'),
          query: get('goal'),
          basis: get('skill'),
        },
        '将按顺序生成 ' +
          count +
          ' 章草稿，共 ' +
          steps * count +
          ' 个模型步骤，重试或切换通道可能增加请求。原稿和历史版本保留。',
      )
    }
    const editor = box(
      label(n) + ' · ' + d.lane.name,
      '<div id="manuscript" data-book="' +
        e(book()) +
        '" data-id-key="' +
        id +
        '" data-rev="' +
        doc.rev +
        '"' +
        (cached ? ' data-dirty="1"' : '') +
        ' class="stack">' +
        (cached && cached.rev !== leaf.rev
          ? err('服务端已有新版本。请复制你的修改，再丢弃暂存稿并合并。')
          : '') +
        area('本章计划', 'plot', doc.plan, 12000) +
        area('正文', 'manuscript', doc.text, 60000) +
        wrap(
          btn('逐段精修', audit, 'small', 'review') +
            btn('专注写作', () => $('#manuscript').classList.toggle('focus-write'), 'small', 'pen'),
        ) +
        area('分支记忆 · 人物、道具、认知和悬念', 'memory', doc.memory) +
        wrap(
          btn('保存草稿', () => save(false), 'primary', 'check') +
            btn('确认定稿', () => save(true), '', 'book') +
            btn(
              '放弃修改',
              () =>
                confirmBox('放弃修改', '将重新载入本章已保存的最新版本。', () => {
                  working.delete(id)
                  delete $('#manuscript').dataset.dirty
                  return navigate('branches', true)
                }),
              'bare small',
            ),
        ) +
        '</div>' +
        versions +
        many(Object.entries(leaf.reviews || {}), ([k, t]) => folds(stage[k] || k, prose(t))),
      chip('v' + leaf.rev + (leaf.approved ? ' · 定稿' : ' · 草稿')),
      'pen',
    )
    const shelf = box(
      '分支章节',
      wrap(
        many(chapters, (x) =>
          btn(
            label(x.n) + (x.approved ? ' ✓' : ''),
            () => change(lane, x.n),
            x.n === n ? 'primary small' : 'small',
          ),
        ) + btn(label(next), () => change(lane, next), 'small', 'plus'),
      ),
      btn('导出定稿', () => download(lane), 'bare small', 'out'),
    )
    return (
      header +
      shelf +
      '<div class="columns">' +
      editor +
      stack(
        box(
          '生成新稿',
          stack(
            hint(
              '原书分界 · ' +
                (d.lane.cut ? label(d.lane.cut) : '开篇前') +
                '。电脑关机后仅服务端直连模型可用。',
            ) +
              select(
                '协作流程',
                'pipeline',
                [
                  ['eco', '轻量 · 规划 / 写作'],
                  ['fine', '精修 · 加审校、修订、终审'],
                  ['max', '全流程 · 加分镜、风格、读者评审'],
                ],
                'eco',
              ) +
              select('专项技能', 'skill', [
                ['', '不附加'],
                ...skills.items
                  .filter((x) => x.enabled)
                  .map((x) => [x.name, x.name.replace('forge-', '') + ' · ' + x.description.split('。')[0]]),
              ]) +
              grid(
                field('目标字数', 'length', 2000, nums + ' max="12000"') +
                  field('连续章数', 'batch', 1, nums + ' max="50"'),
              ) +
              area('目标与约束', 'goal') +
              wrap(
                btn('提交生成', openDraft, 'primary', 'pen') +
                  jump('models', '模型分工') +
                  jump('ops', '任务状态'),
              ),
          ),
        ) + rules(d),
      ) +
      '</div>'
    )
  }

  async function exams() {
    const x = await canvas('exams', { key: exam }),
      a = x.exam,
      weights = Object.entries(x.weights)
    const item = x.items.find((o) => o.key === exam)
    const head = grid(
      box(
        '留章试写',
        stack(
          hint('候选只读目标章之前的短片段。全部生成后加入原著，随机排序。提交个人评分后揭晓。') +
            grid(
              field('目标原书章号', 'exam-n', 2, nums) +
                field('目标字数', 'exam-l', 1800, nums + ' max="12000"'),
            ) +
            field('共同要求 · 避免透露本章情节', 'exam-g', '', 'maxlength="2000"') +
            wrap(
              btn(
                '创建盲评',
                () =>
                  task(
                    'exam',
                    { chapter: ordinal(number('exam-n')), target: number('exam-l'), query: get('exam-g') },
                    '将发送前文给 2 至 5 个候选模型。',
                  ),
                'primary',
                'pen',
              ) + jump('models', '指定候选'),
            ),
        ),
        '',
        'review',
      ) +
        box(
          '历次盲评',
          wrap(
            many(
              x.items,
              (v, i) =>
                btn(
                  label(v.n) + ' · ' + (v.revealed ? '已揭晓' : '待评分') + ' #' + (x.items.length - i),
                  () => {
                    exam = v.key
                    return navigate('exams')
                  },
                  exam === v.key ? 'primary small' : 'small',
                ),
              '尚无完成的轮次。',
            ),
          ) +
            many(
              Object.entries(x.ranking).sort((a, b) => b[1] - a[1]),
              ([k, v]) => row(split(e(k), chip('均分 ' + v))),
            ),
          jump('ops', '任务进度'),
        ),
    )
    if (!a) return head
    const fieldName = (i, j) => 'grade-' + i + '-' + j
    const score = () => {
      const ratings = a.entries.map((_, i) => weights.map((_, j) => number(fieldName(i, j))))
      if (ratings.flat().some((n) => !Number.isInteger(n) || n < 1 || n > 10))
        throw Error('请给每篇十个维度分别打 1–10 整数分')
      confirmBox('揭晓', '本轮评分提交后将锁定。', async () => {
        await write('score', { key: exam, fact: { ratings } })
        await refresh('已揭晓本轮作者')
      })
    }
    return (
      head +
      box(
        label(item.n) + ' · ' + a.entries.length + ' 篇',
        stack(
          (a.ratings ? hint('得分按权重折合百分制。') : hint('按 1–10 分独立打分。括号内为权重。')) +
            many(a.entries, ({ text }, i) =>
              folds(
                '稿件 ' +
                  String.fromCharCode(65 + i) +
                  (a.ratings
                    ? '　' +
                      a.labels[i] +
                      ' · ' +
                      a.ratings[i].total +
                      ' 分' +
                      (a.judge ? ' · 模型 ' + a.judge.scores[i].total + ' 分' : '')
                    : ''),
                stack(
                  prose(text) +
                    tri(
                      many(weights, ([name, w], j) =>
                        a.ratings
                          ? hint(
                              name +
                                '　' +
                                a.ratings[i].values[j] +
                                (a.judge ? ' / ' + a.judge.scores[i].values[j] : ''),
                            )
                          : field(name + ' (' + w + '%)', fieldName(i, j), '', nums + ' max="10"'),
                      ),
                    ),
                ),
                i === 0,
              ),
            ) +
            (a.judge ? note('读者评审 · ' + a.judge.note) : '') +
            (!a.ratings ? btn('提交评分并揭晓', score, 'primary', 'check') : ''),
        ),
        a.judged || a.judge
          ? chip('模型已评')
          : btn(
              '邀请独立评审',
              () =>
                task('judge', { key: exam, chapter: item.n }, '评审模型将收到匿名稿件，含原著答案及前文。'),
              'small',
              'people',
            ),
      )
    )
  }
  async function annotate(c, pos) {
    const data = { origin: c.origin, chapter: c.chapter, offset: pos }
    const existing = (await canvas('marks')).items.find(
      (x) => x.origin === c.origin && x.n === c.chapter && x.pos === pos,
    )
    modal(
      pos ? '批注 · 段 ' + pos : '收藏本章',
      stack(
        area('笔记 · 可以留空', 'annotation', existing?.note, 900) +
          wrap(
            btn(
              '保存',
              async () => {
                await write('mark', { ...data, text: input('annotation') })
                if ($('#bookmarks')) await refresh('已更新书签')
                else {
                  await reader({ ...c, paragraph: pos })
                  toast('已保存书签')
                }
              },
              'primary',
              'check',
            ) + btn('返回阅读', () => reader({ ...c, paragraph: pos }), 'bare small'),
          ),
      ),
    )
  }
  async function marks() {
    const x = await canvas('marks')
    return box(
      '我的书签 · ' + x.items.length,
      '<div id="bookmarks">' +
        many(
          x.items,
          (v) => {
            const data = { origin: v.origin, chapter: v.n }
            return row(
              split(
                btn(
                  (v.origin ? label(v.n) : '续写 ' + v.n) + (v.pos ? ' · 段 ' + v.pos : ''),
                  () => reader({ ...data, paragraph: v.pos }),
                  'bare small',
                  'book',
                ),
                wrap(
                  btn('编辑', () => annotate(data, v.pos), 'bare small') +
                    btn(
                      '移除',
                      () =>
                        confirmBox('移除书签', '将同时删除此处批注。', async () => {
                          await write('mark', { ...data, offset: v.pos, op: 'remove' })
                          await refresh('已移除')
                        }),
                      'bare small',
                    ),
                ),
              ) + prose(v.note),
            )
          },
          '从原文阅读器收藏章节或批注段落。',
        ) +
        '</div>',
      btn('原著 EPUB', () => download(), 'small', 'out'),
      'thread',
    )
  }
  async function skills() {
    const x = await canvas('skills')
    return box(
      '写作技能库',
      hint('展开查看具体工作方法。这里控制整台服务器的分支生成选项。DSH 和 Codex 各自管理本机技能。') +
        grid(
          many(x.items, (v) =>
            row(
              split(
                '<b>' + e(v.name) + '</b>',
                btn(
                  v.enabled ? '已启用 · 停用' : '启用',
                  async () => {
                    await write('disabled', { key: v.name, op: v.enabled ? 'remove' : 'add' })
                    await refresh('已更新写作技能')
                  },
                  v.enabled ? 'bare small' : 'small',
                ),
              ) +
                hint(v.description) +
                folds('查看步骤', prose(v.body)),
            ),
          ),
        ),
      chip(x.items.filter((x) => x.enabled).length + ' 项已启用'),
      'card',
    )
  }
  function queues(d) {
    return many(
      d.queue,
      (j) =>
        row(
          split(
            wrap(
              '<b>' +
                e(j.book) +
                '</b>' +
                e(jobs[j.kind] || j.kind) +
                chip(states[j.status] || j.status, j.status === 'failed' ? 'bad' : ''),
            ),
            hint(fmt(j.done) + ' / ' + fmt(j.total)),
          ) +
            (j.due
              ? hint('预约 ' + new Date(j.due).toLocaleString('zh-CN') + ' · 优先级 ' + j.priority)
              : '') +
            (j.error ? err(j.error) : '') +
            (j.book === book()
              ? wrap(
                  (['queued', 'running'].includes(j.status)
                    ? btn(
                        '暂停',
                        async () => {
                          await ask('pause', { job: j.id })
                          await refresh('已请求暂停')
                        },
                        'small',
                      )
                    : '') +
                    (['failed', 'paused'].includes(j.status)
                      ? btn(
                          '恢复',
                          () =>
                            confirmBox('恢复任务', '将继续未完成步骤，模型任务可能产生费用。', async () => {
                              await ask('resume', { job: j.id, confirm: true })
                              await refresh('已恢复')
                            }),
                          'small',
                        ) +
                        btn(
                          '取消',
                          () =>
                            confirmBox('取消任务', '保留已完成结果。', async () => {
                              await ask('cancel', { job: j.id })
                              await refresh('已取消')
                            }),
                          'small',
                        )
                      : '') +
                    (j.kind === 'lens' ? jump('study', '查看拆解') : ''),
                )
              : ''),
        ),
      '队列为空。',
    )
  }
  async function ops() {
    const d = await canvas('ops')
    const set = async (kind, index = 0) => {
      await write(kind, { index })
      await refresh(kind === 'snapshot' ? '已提交快照' : '已保存')
    }
    const schedule = async () => {
      const query = get('when')
      const r = await write('schedule', {
        mode: get('type'),
        query: query ? new Date(query).toISOString() : '',
        index: number('prio'),
      })
      await refresh(r.total === 0 ? '已是最新，无需重新计算' : '已加入队列')
    }
    return (
      box(
        'N100 · 运行概况',
        wrap(
          chip('负载 ' + (d.load ?? '—')) +
            chip('内存 ' + (d.memory ?? '—') + ' MiB') +
            chip('向量线程 ' + d.threads) +
            chip('本书今日编辑 ' + fmt(d.daily) + ' 字') +
            chip('全局请求 ' + d.budget.used + ' / ' + (d.budget.limit ?? '不限')),
        ),
        jump('models', '预算设置'),
        'db',
      ) +
      '<div class="columns">' +
      box(
        '近期任务',
        '<div id="ops-list">' + queues(d) + '</div>',
        hint('跨书查看 · 切到对应书库管理'),
        'time',
      ) +
      stack(
        box(
          '安排本书任务',
          stack(
            grid(
              select('类型', 'type', [
                ['lens', '全书拆解'],
                ['outline', '本地摘纲'],
                ['index', '向量化'],
              ]) + select('优先级', 'prio', [0, 1, 2, 3, 4, 5], 1),
            ) +
              field('预约时间 · 当前设备时区，留空立即运行', 'when', '', 'type="datetime-local"') +
              btn('安排任务', schedule, 'primary', 'plus') +
              hint('同一本书每次安排一项。两路并发分别用于本地计算和模型请求。') +
              split(
                select('全局并发上限', 'workers', [1, 2], d.limit),
                btn('应用', () => set('limit', number('workers')), 'small'),
              ),
          ),
        ) +
          box(
            '增量快照',
            stack(
              hint('数据库与创作项目 · 保留本机副本，模型密钥独立管理。') +
                (d.backup
                  ? stack(
                      select(
                        '每日执行 · 北京时间',
                        'hour',
                        [
                          [0, '关闭'],
                          ...Array.from({ length: 24 }, (_, i) => [
                            i + 1,
                            String(i).padStart(2, '0') + ':00',
                          ]),
                        ],
                        d.schedules + 1,
                      ) +
                        wrap(
                          btn('保存时间', () => set('backup', number('hour')), 'small') +
                            btn('立即快照', () => set('snapshot'), 'small', 'db'),
                        ) +
                        hint('最近状态　' + (d.state || '尚未执行')) +
                        many(d.snapshots, (k) => hint(k)),
                    )
                  : hint('尚未挂载快照目录')) +
                hint(
                  '异地副本 ' +
                    (d.mirror ? '已配置' : '未配置') +
                    ' · 事件通知 ' +
                    (d.notify ? '已配置' : '未配置'),
                ),
            ),
          ),
      ) +
      '</div>' +
      box(
        '模型用量 · 最近 80 组',
        many(
          d.costs,
          (r) =>
            row(
              split(
                '<b>' + e(r.book + ' · ' + (r.n ? label(r.n) : '未分章') + ' · ' + r.model) + '</b>',
                chip(fmt(r.count) + ' 次 / ' + fmt(r.errors) + ' 失败'),
              ) +
                hint(
                  fmt(r.tokens) +
                    ' 词元 · 估算 ' +
                    Number(r.amount).toFixed(5) +
                    (r.unknown ? ' · ' + r.unknown + ' 次用量或价格缺失' : ''),
                ),
            ),
          '暂无请求记录。',
        ),
      )
    )
  }
  async function tick() {
    const el = $('#ops-list')
    if (!el || document.hidden || dialog.open || el.contains(document.activeElement)) return
    const data = await canvas('ops')
    if (el.isConnected && !dialog.open && !el.contains(document.activeElement)) {
      ui.release(el)
      el.innerHTML = queues(data)
    }
  }
  return { models, branches, study, exams, skills, ops, marks, annotate, reset, stash, tick }
}
