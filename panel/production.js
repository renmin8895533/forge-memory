// Persistent book jobs. The form keeps user input while the progress area refreshes.
import { rollingStudio } from './rolling.js'
export function production(ui) {
  const planner=rollingStudio(ui)
  const {
    $,
    app,
    dialog,
    e,
    fmt,
    btn,
    ask,
    chip,
    wrap,
    stack,
    field,
    area,
    input,
    row,
    box,
    split,
    grid,
    hint,
    note,
    select,
    confirmBox,
    navigate,
    jump,
    release,
    modal,
    toast,
    book,
  } = ui
  const get = (k) => input(k, app)
  const labels = {
    queued: '等待中',
    running: '创作中',
    failed: '需处理',
    pausing: '正在暂停',
    paused: '已暂停',
    cancelled: '已取消',
    complete: '全稿已生成',
  }
  const ctrl = async (j, action) => {
    await ask(action, { job: j.id, expected_changed: j.changed, ...(action === 'resume' ? { confirm: true } : {}) })
    if ($('#book-run-list',app)) await tick(true)
    else await navigate('overview',true)
  }
  let lane = '',
    query = '',
    offset = 0
  const prose = (t) => '<div class="prose">' + e(t) + '</div>'
  const fold = (label, body) =>
    '<details class="fold"><summary>' + e(label) + '</summary>' + body + '</details>'
  const openMemory = async (key = '') => {
    lane = key
    query = ''
    offset = 0
    return navigate('canon')
  }
  const caption = (x) =>
    (x.lane || x.n > (ui.status?.().source || 0) ? '手稿 · ' : '') + ui.studioUI.label(x.n)
  const riskList = (r) =>
    stack(
      (r.risks || [])
        .map((x) =>
          row(
            '<b>' +
              e(x.subject) +
              ' · ' +
              e(x.state) +
              '</b>' +
              hint(x.rule + ' · ' + caption(x) + (x.pos ? ' 段 ' + x.pos : '')) +
              (x.quote ? prose(x.quote) : ''),
          ),
        )
        .join('') || hint('当前没有已命中的限制。未提取的章节可能遗漏事实。'),
    )
  const conflictList = (xs) =>
    xs
      .map((x) =>
        row(
          '<b>' +
            e(x.kind) +
            '</b>' +
            hint('依据 · ' + caption(x.reference)) +
            prose(x.reference.quote || x.reference.detail) +
            hint('待核 · 段 ' + x.pos) +
            prose(x.quote),
        ),
      )
      .join('')
  async function read(j, n) {
    const data = await ask('canvas', { kind: 'manuscript', job: j.id, chapter: n })
    const { item, steps, reports } = data
    const first = j.start,
      latest = first + j.done - 1
    const max = Math.max(first, latest, Number(j.detail.chapter || 0))
    const view = item.rev ? item : steps.repair2 || steps.repair1 || steps.text || {}
    const page = ui.pageJump(n - first + 1, max - first + 1, (p) => read(j, first + p - 1))
    const r = reports.find((x) => x[0] === 'before')?.[1] || reports[0]?.[1]
    const risk = r
      ? fold(
          '写前核对 · ' + (r.risks || []).length + ' 条提示',
          riskList(r) +
            conflictList(r.conflicts || []) +
            (r.sources || [])
              .map((s) =>
                row(hint(caption(s) + ' 段 ' + s.pos + ' · ' + s.channels.join(' / ')) + prose(s.quote)),
              )
              .join(''),
        )
      : ''
    const review = reports
      .filter((x) => x[0].startsWith('after'))
      .map((x) => conflictList(x[1].conflicts || []))
      .join('')
    const versions = Object.entries(steps)
      .map(([k, v]) =>
        fold(
          {
            plan: '本章设计',
            text: '初稿',
            check: '初审',
            repair1: '第一次修订',
            repair2: '第二次修订',
            chief0: '终审',
            chief1: '复核',
            chief2: '再次复核',
          }[k] || k,
          prose(v.text),
        ),
      )
      .join('')
    modal(
      j.name + ' · ' + ui.studioUI.label(n),
      stack(
        page +
          split(
            '<b>' + e((item.volume || '') + ' ' + (view.title || '正在准备本章')) + '</b>',
            chip(item.rev ? '已存稿' : '过程稿'),
          ) +
          (view.text ? prose(view.text) : hint('已保存的步骤可在下方查看。')) +
          risk +
          review +
          versions +
          (item.memory ? fold('本章变化与后续线索', prose(item.memory) + prose(item.threads)) : '')+
          (item.trail?.effects?.length ? fold('人物的选择和代价',item.trail.effects.map(v=>row(
            '<b>'+e(v.subject)+'</b>'+prose(v.choice)+hint([v.cost,v.lost&&'失去 '+v.lost,v.reaction].filter(Boolean).join(' · '))+
            '<blockquote>'+e(v.quote)+'</blockquote>')).join('')):'')+
          (item.trail?.reader?.quote ? fold('读者此时的期待',prose([item.trail.reader.want,item.trail.reader.guess,item.trail.reader.open,item.trail.reader.reward].filter(Boolean).join('\n'))+
            '<blockquote>'+e(item.trail.reader.quote)+'</blockquote>'):''),

      ),
      true,
    )
  }
  async function exportText(j) {
    const before = book(),
      parts = []
    for (let at = j.start; at < j.start + j.done; at += 25) {
      if (before !== book()) throw Error('书库已切换')
      const { pages } = await ask('canvas', {
        kind: 'export_auto',
        job: j.id,
        chapter: at,
        limit: Math.min(25, j.start + j.done - at),
      })
      for (const x of pages) parts.push([x.volume || '', x.title || '', x.text].join('\n'))
    }
    if (parts.length !== j.done) throw Error('章节数变化，请刷新')
    const a = document.createElement('a')
    a.href = URL.createObjectURL(
      new Blob(['\ufeff' + parts.join('\n\n')], { type: 'text/plain;charset=utf-8' }),
    )
    a.download = j.name.replace(/[\\/:*?"<>|]/g, '_') + '.txt'
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 30000)
  }
  function ideas(j) {
    modal(
      '选择故事走向',
      stack(
        j.options
          .map((o, index) =>
            box(
              o.title + (j.recommendation === index+1 ? ' · 模型推荐' : ''),
              prose(o.text)+(j.recommendation===index+1 && j.rationale ? hint(j.rationale) : ''),
              btn(
                '选用这个大纲',
                () =>
                  confirmBox(
                    '确认选案',
                    '模型将按这个方向精修设定并自动写作。每章都会审读，可随时暂停。后续模型调用持续计费。',
                    async () => {
                      await ask('create_task', { kind: 'pick', job: j.id, index, confirm: true })
                      await tick(true)
                    },
                  ),
                'primary small',
              ),
            ),
          )
          .join(''),
      ),
      true,
    )
  }
  async function canon() {
    const titles = await ask('canvas', { kind: 'auto' })
    if (!titles.items.some((j) => j.key === lane)) lane = ''
    const d = await ask('canvas', { kind: 'canon', key: lane, query, offset, limit: 12 })
    const rep = d.report
    const move = (p) => {
      offset = (p - 1) * 12
      return navigate('canon', true)
    }
    function resolve(x, op, label) {
      const chooseSource = !x.pos && x.candidates?.length && !['undo', 'reject'].includes(op)
      const ok = async () => {
        const reason = input('reason')
        if (!reason) throw Error('请填写依据')
        if (chooseSource && !input('citation')) throw Error('请先选择引文出处')
        const fact = {
          ...(chooseSource ? { citation: Number(input('citation')) } : {}),
          id: x.id,
          seq: x.seq,
          op,
          at: Number(input('from')),
          reason,
          ...(op==='knowledge'?Object.fromEntries(['topic','target','scope','via','audience','belief'].map(k=>[k,input(k)])):{}),
          state: input('state'),
          detail: input('detail'),
        }
        const r = await ask('notebook', { kind: 'canon', fact })
        dialog.close()
        await navigate('canon', true)
        toast('已记录，关联 ' + r.affected + ' 条记忆待核对')
      }
      modal(
        label,
        stack(
          hint(x.subject + ' · 历史版本保留，已保存的正文不会被改动。') +
            prose(x.quote || '没有可定位的原文证据') +
            (chooseSource
              ? select(
                  '同一句出现多次，请按上下文选择出处',
                  'citation',
                  [['', '选择原段'], ...x.candidates.map((c, i) => [String(i), '第 ' + c.pos + ' 段 · ' + c.excerpt])],
                  '',
                )
              : '') +
            (op==='knowledge' ? grid(
              field('事件名 · 同一件事才用相同名称','topic',x.topic||x.target||'','maxlength="120"')+
              field('消息内容','target',x.target||'','maxlength="120"')+
              select('人物此时的认知','scope',[['','请选择'],'已知','未知','听说','误信','存疑','已纠正','作者','公开'],x.scope||'')+
              select('读者看到的范围','audience',[['','请选择'],'保密','线索','已揭露'],x.audience||'')+
              field('获知途径','via',x.via||'','maxlength="120" placeholder="未说明"')+
              field('角色实际相信的说法（可选）','belief',x.belief||'','maxlength="120"')):'')+
            (op === 'correct'
              ? field('新状态', 'state', x.state) + area('修正说明', 'detail', x.detail, 300)
              : '') +
            field(
              '生效章节序号（含卷首）',
              'from',
              x.n,
              'type="number" min="' + x.n + '" max="' + (x.lane ? rep.until : rep.cut) + '"',
            ) +
            area('变更依据', 'reason', '', 400) +
            btn('确认并记录', ok, 'primary'),
        ),
      )
    }
    async function preview(name, end, start=0) {
      if (end && (!Number.isSafeInteger(end)||end<1)) throw Error('截止章序须为正整数')
      const result=name?await ask('canvas',{kind:'canon',mode:'viewpoint',query:name,key:lane,end:end||null,limit:10,offset:start}):null
      const again=i=>preview(name,end,i)
      modal('视角预览',stack(
        grid(field('人物姓名','pov-name',name==='〔读者〕'?'':name,'maxlength="80"')+
             field('截止章序（含卷首）','pov-end',end||'','type="number" min="1" placeholder="最新"'))+
        wrap(btn('人物所知',()=>{if(!input('pov-name'))throw Error('请填写人物姓名');return preview(input('pov-name'),Number(input('pov-end')))},'primary')+
             btn('读者已知',()=>preview('〔读者〕',Number(input('pov-end'))),'small'))+
        (result?hint(name+' · '+result.total+' 条。未标注不代表角色不知道。已隐藏不能直接写明的信息。')+
          result.items.map(v=>row(split('<b>'+e(v.subject)+' · '+v.n+' 章</b>',chip(v.scope))+
            hint(v.via+' · 读者 '+v.audience)+prose(v.content||'此视角不能把这条消息当作事实陈述'))).join('')+
          (result.total>10?ui.pageJump(1+start/10,Math.ceil(result.total/10),p=>again((p-1)*10)):''):'')
      ),true)
    }
    const positions = d.anchors || {enabled:false,seq:0,counts:{}}
    const changeAnchors = async op => {
      const state = await ask('notebook',{kind:'anchors',fact:{op,seq:positions.seq}})
      await navigate('canon',true)
      toast(state.enabled ? '已恢复 '+(state.counts.unique||0)+' 条引文位置，原裁定不变' : '已切回原段落定位')
    }
    const article = (x) =>
      row(
        stack(
          split(
            '<b>' + e(x.subject + (x.target ? ' → ' + x.target : '')) + '</b>',
            wrap(chip(x.domain) + chip(x.state) + chip(x.locked ? '已锁定' : x.validity)),
          ) +
            prose(x.detail) +
            hint(
              [
                caption(x),
                '序号 ' + x.n,
                x.pos ? '段 ' + x.pos : x.anchor?.status==='unique' ?
                  '原文唯一 · 第 '+x.anchor.spans[0].pos+'–'+x.anchor.spans.at(-1).pos+' 段' :
                  x.candidates?.length || x.anchor?.status==='multiple' ? '多处匹配 · 待选段' :
                  x.anchor?.status==='stale'?'原文已变更':'引文待核',
                x.confidence,
                x.domain==='知情'?[x.scope||'知情未标注', x.via||'途径未说明',x.audience&&'读者 · '+x.audience].filter(Boolean).join(' · '):'',
                x.time,
                x.change_reason,
              ]
                .filter(Boolean)
                .join(' · '),
            ) +
            (x.quote ? prose('“' + x.quote + '”') : '') +
            wrap(
              (!x.lane && (x.pos || x.anchor?.status === 'unique')
                ? btn(
                    x.pos ? '核对原段' : '核对跨段原文',
                    () => ui.reader({ origin: true, chapter: x.n, paragraph: x.pos, quote: x.quote, revision:x.revision,anchorId:x.anchor?x.id:undefined }),
                    'small bare',
                  )
                : '') +
                (x.domain==='知情'?btn('核对知情',()=>resolve(x,'knowledge','核对人物与读者所知'),'small'):'')+
                (x.domain === '伏笔' ? btn('废弃', () => resolve(x, 'abandon', '废弃伏笔'), 'small') : '') +
                btn('锁定', () => resolve(x, 'lock', '锁定设定'), 'small') +
                btn('修正', () => resolve(x, 'correct', '修正并锁定'), 'small') +
                btn('确认', () => resolve(x, 'confirm', '确认记忆并解除锁定'), 'small') +
                btn('驳回', () => resolve(x, 'reject', '驳回记忆'), 'small bare') +
                (x.seq ? btn('撤销', () => resolve(x, 'undo', '撤销最近一次裁定'), 'small bare') : ''),
            ),
        ),
      )
    const test = async () => {
      const text = get('check-text')
      if (!text) throw Error('粘贴准备续写的片段')
      const check = await ask('canvas', {
        kind: 'canon',
        key: lane,
        query: text.slice(0, 700),
        text,
        limit: 1,
      })
      modal(
        '写前核对',
        stack(
          (conflictList(check.conflicts) || hint('未发现可直接判定的冲突。仍需核对以下条件。')) +
            riskList(check.report),
        ),
        true,
      )
    }
    return stack(
      box(
        '全书动态记忆',
        stack(
          grid(
            select(
              '校验范围',
              'canon-lane',
              [['', '原著'], ...titles.items.map((j) => [j.key, j.name])],
              lane,
            ) + field('人物、物品、伏笔或状态', 'canon-q', query, 'maxlength="500"'),
          ) +
            wrap(
              btn(
                '检索与核对',
                () => {
                  query = get('canon-q')
                  ui.insights.remember('canon-q',query)
                  lane = get('canon-lane')
                  return move(1)
                },
                'primary',
                'search',
              ) + btn('视角预览',()=>preview(get('canon-q'),0),'small','book')+btn('人物与实体消歧',()=>ui.insights.identities('pending','',0,get('canon-lane')),'small','people')+btn('重置', () => openMemory(), 'bare'),
            ) +
            (!lane ? '<details><summary>旧引文定位 · '+(positions.enabled?'已启用':'已关闭')+'</summary>'+
              hint('上次扫描 · 唯一定位 '+(positions.counts.unique||0)+' 条，多处匹配 '+(positions.counts.multiple||0)+' 条。仅保存原文位置，不会确认事实或调用模型。')+
              wrap(btn(positions.enabled?'重新扫描':'启用并扫描',()=>changeAnchors('rebuild'),'small')+
                 (positions.enabled?btn('切回原定位',()=>changeAnchors('disable'),'bare small'):''))+'</details>':'')+
            hint(
              '按原文和已保存的稿件核验。待核条目不会覆盖当前设定。点击修正或废弃可保留历史并阻止自动重开。',
            ),
        ),
        chip(rep.total + ' 条记录'),
        'nodes',
      ) +
        '<div class="auto-grid">' +
        stack(
          box(
            '状态及证据',
            (d.items.map(article).join('') ||
              hint('暂无对应记忆。可先在原著与索引中提取，或切换到已写的手稿。')) +
              ui.pageJump(1 + offset / 12, Math.ceil(d.total / 12), move),
            chip(d.total + ' 条'),
          ),
        ) +
        stack(
          box(
            '剧情核对',
            '<div class="conflict-check">'+area('待检查片段', 'check-text', '', 30000) + wrap(btn('检查冲突', test, 'small')) + '</div>'+riskList(rep),
          ) +
            box(
              '长期未推进',
              rep.due.map((x) => row('<b>' + e(x.subject) + '</b>' + hint(x.detail))).join('') ||
                hint('暂无，提醒不会强制回收'),
            ) +
            box(
              '原文召回',
              rep.sources
                .map((x) =>
                  row(hint(caption(x) + ' 段 ' + x.pos + ' · ' + x.channels.join(' / ')) + prose(x.quote)),
                )
                .join('') || hint('输入具体线索查看证据'),
            ) +
            box(
              '裁定记录',
              d.audit
                .map((a) =>
                  row(
                    hint(
                      a[5] +
                        ' · 序号 ' +
                        a[3] +
                        ' · ' +
                        {
                          lock: '锁定',
                          confirm: '确认',
                          abandon: '废弃',
                          reject: '驳回',
                          correct: '修正',
                          undo: '撤销',
                        }[a[1]],
                    ) + prose(a[2]),
                  ),
                )
                .join('') || hint('暂无变更'),
            ),
        ) +
        '</div>',
    )
  }
  function direction(j,query='') {
    const owner=book()
    const preview = async () => {
      const note=input('future-note'), info=await ask('canvas',{kind:'direction',job:j.id,query:note})
      if (book()!==owner) return
      const targets=info.targets.map(t=>t.volume)
      const save = async () => {
        if(book()!==owner) throw Error('作品已切换')
        const volumes=[...targets,...info.keep.filter(n=>input('scope'+n)==='include')]
        if (!volumes.length) throw Error('请选择要调整的未来卷')
        await ask('notebook',{kind:'direction',job:j.id,query:note,fact:{op:'apply',token:info.token,volumes}})
        dialog.close()
        await tick(true)
        toast('已保留定稿，恢复创作后按新方向写作')
      }
      modal('后续方向 · 影响预览',stack(
        prose(note)+hint('已写 '+info.written+' 章保持原样。以下依赖由本地筛选，请补选遗漏卷。')+
        info.targets.map(t=>row('第 '+t.volume+' 卷 · 第 '+t.first+'–'+t.last+' 章 · '+e(t.reason))).join('')+
        (info.locks.length?hint('涉及锁定项，请先审阅 '+info.locks.join('、')):'')+
        info.keep.map(n=>select('第 '+n+' 卷 · '+j.volumes[n-1].name,'scope'+n,[['keep','保留现有计划'],['include','也按新方向写作']],'keep')).join('')+
        wrap((info.locks.length?'':btn('确认调整未写部分',save,'primary'))+btn('返回修改',()=>direction(j,note),'bare'))),true)
    }
    modal('调整后续方向',stack(hint('只作用于未写章节，不覆盖已保存的稿件。预览不调用模型。')+
      area('一句话说明改动','future-note',query,500)+btn('预览影响',preview,'primary')),true)
  }
  const card = (j) => {
    const choose = j.options?.length > 0 && j.status === 'paused'
    const done = j.initial + (j.detail.written || 0)
    const progress = Math.min(100, Math.round((100 * done) / j.words))
    const action = (key, t) =>
      btn(
        t,
        () =>
          confirmBox(
            t,
            key === 'resume'
              ? '将从上一次成功的步骤继续，后续调用按模型计费。'
              : '已保存章节会保留。当前正在生成的步骤结束后生效。',
            () => ctrl(j, key),
          ),
        key === 'cancel' ? 'bare small danger' : 'small',
      )
    return row(
      stack(
        split('<b>' + e(j.name) + '</b>', chip(choose ? '等待选案' : labels[j.status] || j.status)) +
          hint(j.goal) +
          '<progress class="book-meter" value="' +
          progress +
          '" max="100" aria-label="全本进度"></progress>' +
          split(
            hint(fmt(done) + ' / 约 ' + fmt(j.words) + ' 字符 · ' + j.done + ' / ' + j.count + ' 章'),
            chip(j.detail.phase || '待规划'),
          ) +
          (j.error ? note(j.error) : '') +
          wrap(
            (j.rolling && !choose ? btn((j.rolling.waiting?'待确认 · ':'查看规划 · ')+(j.rolling.label||'总纲'),()=>planner.open(j),'small primary','book'):'') +
            (choose ? btn('选择故事大纲', () => ideas(j), 'small primary', 'book') : '') +
              (j.done ? btn('导出整稿', () => exportText(j), 'small', 'out') : '') +
              (j.detail.chapter && !choose && j.status !== 'complete'
                ? btn('查看当前进度', () => read(j, j.detail.chapter), 'small')
                : '') +
              btn('核对记忆', () => openMemory(j.key), 'small') +
              (j.done
                ? btn('阅读最新章', () => read(j, j.start + j.done - 1), 'small primary', 'book')
                : '') +
              (j.outline
                ? btn(
                    '查看总纲',
                    () =>
                      modal(
                        j.name,
                        '<div class="prose">' +
                          e(j.outline) +
                          '</div>' +
                          (j.volumes || [])
                            .map((v) =>
                              row('<b>' + e(v.name) + ' · ' + v.chapters + ' 章</b>' + prose(v.arc)),
                            )
                            .join(''),
                        true,
                      ),
                    'small',
                  )
                : '') +
              (['paused','failed'].includes(j.status)&&j.volumes?.length&&!j.rolling?.waiting&&j.done<j.count ?
                btn('调整后续方向',()=>direction(j),'small','pen'):'')+
              (['queued', 'running'].includes(j.status) ? action('pause', '暂停') : '') +
              (['failed', 'paused'].includes(j.status)
                ? (choose || j.rolling?.waiting ? '' : action('resume', '恢复')) + action('cancel', '取消任务')
                : '') +
              jump('ops', '任务详情', 'bare small'),
          ),
      ),
    )
  }
  function focusBar(info) {
    const jobs=info?.jobs||[], j=jobs[0]
    if (!j) return ''
    const last=jobs.find(item=>item.last)
    return wrap((last?btn('继续读',()=>read({...last,detail:{},name:book()},last.last),'small primary','book'):'')+
      (['queued','running'].includes(j.status)?btn('暂停生成',()=>ctrl(j,'pause'),'small'):'')+
      (j.status==='pausing'?hint('正在保存当前步骤，完成后暂停'):'')+
      (j.resumable?btn('继续生成',()=>confirmBox('继续生成','从上次保存的步骤继续。后续模型请求按量计费。',()=>ctrl(j,'resume')),'small primary'):'')+
      (info.decisions ? btn('需要我决定 '+info.decisions,()=>navigate('auto'),'small','pen'):'')+
      (jobs.some(item=>item.needs_action)?hint(jobs.find(item=>item.needs_action).impact):''))
  }
  const cards = (d) =>
    d.items.map(card).join('') || hint('启动后可在这里看总纲和成稿。关闭页面后任务仍在 N100 上继续。')
  let refreshing = false, version = null
  async function tick(force = false) {
    const el = $('#book-run-list', app)
    if (!el || (!force && (refreshing || el.contains(document.activeElement)))) return
    refreshing = true
    try {
      const d = await ask('canvas', { kind: 'auto' })
      if (!el.isConnected || (!force && (document.hidden || dialog.open || el.contains(document.activeElement)))) return
      const nextVersion = JSON.stringify(d.items)
      if (!force && version === nextVersion) return
      version = nextVersion
      release(el)
      el.innerHTML = cards(d)
      el.dataset.active = d.items.some((j) => ['running', 'queued', 'pausing'].includes(j.status))
        ? 'yes'
        : ''
    } finally {
      refreshing = false
    }
  }
  async function auto() {
    const d = await ask('canvas', { kind: 'auto' })
    version = JSON.stringify(d.items)
    const launch = () => {
      const mode = $('[name=book-mode]:checked', app).value,
        goal = get('auto-goal'),
        words = Number(get('auto-words'))
      const fact = { words, flow: get('flow'), evolve:get('evolve') }
      if (fact.flow==='rolling')fact.controls=planner.config()
      if (!goal) throw Error('写一句想让故事走向何处即可')
      if (!Number.isInteger(words) || words < 500 || words > 10000000)
        throw Error('全本目标在 500 到 1000 万字符之间')
      if (mode === 'continue' && get('auto-cut')) {
        const raw = Number(get('auto-cut'))
        if (!Number.isInteger(raw) || raw < 1) throw Error('请检查原书起点')
        fact.cut = ui.studioUI.ordinal(raw)
        if (fact.cut > d.latest) throw Error('起点超出原著')
      }
      const prev = mode === 'continue' ? (fact.cut ? d.cumulative?.[fact.cut] : d.existing) : 0
      if (mode === 'continue' && !prev) throw Error('起点无对应原文，请先导入原著并核对章号')
      if (words - prev < 500) throw Error('前文已有 ' + fmt(prev) + ' 字，请至少给续写预留 500 字')
      const rough = Math.max(1, Math.round((words - prev) / 2300))
      const before = book()
      confirmBox(
        '启动整本创作',
        (prev ? '保留前文约 ' + fmt(prev) + ' 字，计划续写约 ' + fmt(words - prev) + ' 字。' : '') +
        (fact.evolve==='full'?'独立评审每章会额外调用多名编辑和主编，重要修订另作盲评。':'')+
        (fact.flow === 'rolling'
          ? ({pick:'模型先生成三个方向，等你选案。',delegate:'模型将从三个方向中选择并给出理由。',direct:'从总纲开始规划。'}[fact.controls.opening] +
              (fact.controls.review==='key'?'无冲突时自动采用首次规划，在完卷和关键选择处暂停。':'总纲、分卷规划会逐步等待确认。')+
              '将发送必要前文，后续按实际用量计费。')
          : '以每章约 2300 字估计，约 ' +
              rough +
              ' 章，约 ' +
              (1 + Math.ceil(rough / 12) + 4 * rough) +
              ' 至 ' +
              (1 + Math.ceil(rough / 12) + 9 * rough) +
              ' 次模型调用，实际随章长、退修与重试变化。将向所选模型发送必要前文，持续计费至完成、暂停或预算用尽。手稿单独保存，不自动发布。'),
        async () => {
          if (before !== book()) throw Error('当前书库已更换')
          const res = await ask('create_task', { kind: 'auto', mode, query: goal, fact, confirm: true })
          if (res.book !== before) await ui.choose(res.book, 'auto')
          else await navigate('auto')
          toast(fact.flow === 'rolling' ? (fact.controls.opening==='direct' ? '正在拟定全书总纲' : '正在构思三个创作方向') : '模型正在规划卷数和章数')
        },
      )
    }
    const running = d.items.some((j) => ['running', 'queued', 'pausing'].includes(j.status))
    return (
      '<div class="auto-top"><span>整本创作</span><h2>给故事一个方向</h2><p>从设定到收束，由模型完成总纲、分卷、逐章写作、审读、精修与终审。</p></div>' +
      '<div class="auto-grid">' +
      box(
        '创作意图',
        stack(
          '<div class="auto-choice">' +
            '<label class="check"><input type="radio" name="book-mode" value="new" ' +
            (!d.latest ? 'checked' : '') +
            '>开新书</label>' +
            (d.latest
              ? '<label class="check"><input type="radio" name="book-mode" value="continue" checked>续写当前原著</label>'
              : '') +
            '</div>' +
            select(
              '创作方式',
              'flow',
              [
                ['auto', '全自动 · 从构思写到结局'],
                ['rolling', '总纲统筹 · 分卷滚动规划'],
              ],
              'auto',
            ) +
            planner.settings() +
            select('写作诊断与技能进化','evolve',[['balanced','均衡 · 随审稿收集九项证据'],['full','深入 · 六位编辑独立评阅与主编汇总'],['off','仅常规审稿 · 关闭学习']],'balanced')+
            hint('独立评阅会增加调用。候选只在验证通过并启用后参与新稿。')+
            area('大致想要的结局或方向', 'auto-goal', '', 1600) +
            hint('例如，最后他救下整座城，却没有人记得他。其他交给模型。') +
            field(
              '全本大概字数',
              'auto-words',
              Math.max(100000, Math.ceil((d.existing + 40000) / 10000) * 10000),
              'type="number" step="100" min="500" max="10000000"',
            ) +
            (d.latest
              ? '<details class="auto-cut"><summary>续写起点 · 默认接原著结尾</summary>' +
                hint('原著约 ' + fmt(d.existing) + ' 个非空白字符。续写按全本字数扣除可见前文。') +
                field('从原书第几章结束处接写（可选）', 'auto-cut', '', 'type="number" min="1"') +
                '</details>'
              : '') +
            wrap(btn('开始自动创作', launch, 'primary', 'pen') + jump('models', '分工与预算', 'bare small')) +
            hint('新书会自动命名并建立书库，沿用当前模型分工与预算设置。全本字数按去除空白后的字符估算。'),
        ),
        '',
        'pen',
      ) +
      box(
        '创作进度',
        '<div id="book-run-list" data-active="' + (running ? 'yes' : '') + '">' + cards(d) + '</div>',
        wrap(btn('技能进化',()=>ui.insights.growth(),'small')+btn('刷新', () => tick(true), 'small', 'refresh')),
        'book',
      ) +
      '</div>'
    )
  }
  const policyPanel = async () => {
    const d = await ask('canvas', { kind: 'tariffs' })
    function edit(x) {
      function show(r) {
        const selected = r.days || []
        const view = stack(
          hint(x.name + ' · ' + x.model + ' · 北京时间。规则用于提醒，不改变供应商计费。') +
            select(
              '计费时段',
              'band-mode',
              [
                ['flat', '不分峰谷'],
                ['peak', '以下为高峰，其余为低谷'],
                ['valley', '以下为低谷，其余为高峰'],
              ],
              r.mode,
            ) +
            '<div class="band-window">' +
            stack(
              wrap(
                ['一', '二', '三', '四', '五', '六', '日']
                  .map(
                    (t, i) =>
                      '<label class="check"><input name="band-day" type="checkbox" value="' +
                      (i + 1) +
                      '" ' +
                      (selected.includes(i + 1) ? 'checked' : '') +
                      '>周' +
                      t +
                      '</label>',
                  )
                  .join(''),
              ) +
                field(
                  '时间段 · 支持跨午夜，用逗号分隔',
                  'band-time',
                  r.windows.map((y) => y.join('-')).join(', '),
                  'placeholder="09:00-12:00, 14:00-18:00"',
                ) +
                hint(
                  '按起始日计算。中国法定节假日自动按全天低谷处理。官方工作日规则下，周末补班也按低谷。' +
                    (x.holiday ? ' 今天是' + x.holiday : '') +
                    (r.quiet.length + r.busy.length ? ' 已保留旧版自定义例外日期，优先于日历。' : ''),
                ),
            ) +
            '</div>' +
            '<label class="check"><input type="checkbox" name="band-notify" ' +
            (r.notify ? 'checked' : '') +
            '>调用前提醒，后台任务显示最近时段</label>' +
            wrap(
              btn('保存规则', save, 'primary', 'check') +
                btn('填入工作日双高峰', () => show(d.preset), 'small') +
                btn('返回', policyPanel, 'bare small'),
            ),
        )
        modal('峰谷设置', view, true)
        const mode = $('[name=band-mode]', dialog)
        const toggle = () => {
          const flat = mode.value === 'flat'
          $('.band-window', dialog).hidden = flat
          const notify = $('[name=band-notify]', dialog)
          notify.disabled = flat
          notify.closest('label').hidden = flat
        }
        mode.onchange = toggle
        toggle()
      }
      async function save() {
        const list = (k) =>
          input(k)
            .split(/[,，、;；\n]/)
            .map((t) => t.trim())
            .filter(Boolean)
        const rule = {
          mode: input('band-mode'),
          days: Array.from(dialog.querySelectorAll('[name=band-day]:checked'), (el) => +el.value),
          windows: list('band-time').map((s) => s.split(/[-–—至]/).map((t) => t.trim())),
          quiet: x.rule.quiet,
          busy: x.rule.busy,
          notify: input('band-mode') !== 'flat' && $('[name=band-notify]', dialog).checked,
        }
        await ask('notebook', { kind: 'tariffs', fact: { alias: x.alias, rule } })
        await policyPanel()
      }
      show(x.rule)
    }
    modal(
      '峰谷提醒与缓存',
      stack(
        hint(d.clock + ' · 北京时间 · 规则按供应商和模型区分，适用于所有书库。') +
          d.items
            .map((x) =>
              row(
                split(
                  stack(
                    '<b>' +
                      e(x.name) +
                      '</b>' +
                      hint(x.model + ' · ' + (x.rule.notify ? '提醒已开' : '提醒已关')),
                  ),
                  wrap(
                    chip(x.rule.mode === 'flat' ? '不分峰谷' : x.band) + btn('设置', () => edit(x), 'small'),
                  ),
                ),
              ),
            )
            .join('') +
          box(
            '本书最近 7 天的输入缓存',
            hint('命中率仅统计供应商回传缓存计数的请求，按输入 token 加权。') +
              (d.stats
                .map((x) =>
                  row(
                    split('<b>' + e(x.model) + '</b>', chip(x.ratio == null ? '未回传' : x.ratio + '%')) +
                      hint(
                        '命中 ' +
                          fmt(x.hits) +
                          ' / ' +
                          fmt(x.tokens) +
                          ' · 可观测 ' +
                          x.observed +
                          ' / ' +
                          x.requests +
                          ' 次',
                      ),
                  ),
                )
                .join('') || hint('暂无请求。')),
          ) +
          (d.last ? hint('最近提醒 · ' + d.last) : ''),
      ),
      true,
    )
  }
  return {
    auto,
    tick,
    policyPanel,
    canon, focusBar,
    reset: () => {
      lane = query = ''
      offset = 0
    },
  }
}
