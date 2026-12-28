// Author decisions are optimistic writes against a particular planning revision.
export function rollingStudio(ui) {
  const {
    app,
    dialog,
    e,
    btn,
    ask,
    modal,
    field,
    select,
    area,
    hint,
    note,
    chip,
    wrap,
    stack,
    input,
    toast,
    navigate,
  } = ui
  const names = {
    master: '全书总纲',
    frame: '分卷框架',
    detail: '当前卷规划',
    assess: '完卷评估',
    options: '下卷方案',
    sync: '规划同步',
    chapter: '章节审阅',
    writing: '逐章创作',
    complete: '全书完成',
    title: '书名',
    sections: '总纲内容',
    levels: '调整权限',
    volumes: '分卷',
    arc: '方向与目标',
    name: '卷名',
    words: '预计字数',
    chapters: '章节',
    stages: '剧情阶段',
    blocked: '阻断',
    checks: '连续性检查',
    report: '完卷报告',
    differences: '计划与实际',
    scores: '八项评分',
    changes: '未来分卷调整',
    pov: '视角',
    time: '时间',
    revision: '章节修订',
    next: '下卷构思',
  }
  const keys = ['卷长度', '剧情自由度', '伏笔密度', '人物出场', '主支线比例', '卷末钩子']
  const tips = {
    卷长度:'约束单卷篇幅与起落。建议先留空，让模型按阶段目标划卷，也可写每卷约十万字。',
    剧情自由度:'控制偏离远期设想的幅度。建议固定终局与硬设定，允许过程随正文调整。',
    伏笔密度:'约束线索数量和兑现节奏。建议每卷聚焦一至三条主伏笔，记录回收条件。',
    人物出场:'限定关键人物的登场与退场条件。建议按动机和行程入场，旧人回归先给铺垫。',
    主支线比例:'控制支线篇幅。建议主线约七成，支线应改变利益、信息或关系。',
    卷末钩子:'决定阶段收束方式。建议兑现本卷核心承诺后，通过决定或代价引出下一卷。',
    horizon:'只细跟近期分卷，远期保留弹性。推荐三卷，群像多线可提高到四至六卷。',
    each:'每章保存后等待确认。首卷校准时可开，长篇连续写作建议关闭。',
    opening:'选案后只会将选定方向交给总纲模型。推荐先比较三种方向。希望全程少打断时可委托模型按人物动机、代价与终局可行性选案。',
    review:'关键节点会在完卷、下卷选择、发现设定冲突时停下，首次无冲突的总纲、分卷与细纲自动采用。需要逐项改稿时选逐步确认。',
    skipDetail:'跳过首卷细纲的人工确认，阻断项仍需处理。初次使用建议关闭。',
    manualNext:'完卷核验后停在报告，暂不请求下一卷方案。需要控制费用或亲自调整方向时建议开启。'
  }
  const help=(k,html)=>'<div class="roll-help" title="'+e(tips[k])+'">'+html.replace('<label','<label data-help').replace('<input ','<input aria-describedby="help-'+k+'" ')+
    '<span role="tooltip" id="help-'+k+'">'+e(tips[k])+'</span></div>'
  const tick = (k, t) => help(k,'<label class="check"><input type="checkbox" name="' + k + '">' + e(t) + '</label>')
  const yes = (root, k) => !!root.querySelector('[name="' + k + '"]')?.checked
  const settings = () =>
    '<details class="rolling-controls"><summary>分卷与审阅偏好 · 可选</summary>' +
    stack(
      hint('先定全书方向。每卷完结后核对正文，选用或合并下卷方案。') +
        '<div class="roll-cols">' +
        keys.map((k, i) => help(k,field(k, 'roll' + i, '', 'maxlength="180" placeholder="交给模型"'))).join('') +
        '</div>' +
        help('opening',select('开篇方向','opening',[['pick','生成三案，由我选择'],['delegate','生成三案，由模型择优'],['direct','直接拟定总纲']],'pick')) +
        help('review',select('审阅节点','review',[['key','关键节点与冲突'],['detailed','逐步确认']],'key')) +
        help('horizon',field('近期重点跟踪卷数', 'horizon', 3, 'type="number" min="1" max="12"')) +
        tick('each', '每章存稿后暂停审阅') +
        tick('skipDetail', '逐步确认时跳过无冲突的首卷细纲') +
        tick('manualNext', '完卷后先停留在报告，另行启动下卷构思'),
    ) +
    '</details>'
  const config = () => ({
    ...Object.fromEntries(keys.map((k, i) => [k, input('roll' + i, app)])),
    opening: input('opening', app) || 'pick',
    review: input('review', app) || 'key',
    horizon: Number(input('horizon', app)),
    each: yes(app, 'each'),
    skipDetail: yes(app, 'skipDetail'),
    manualNext: yes(app, 'manualNext'),
  })
  async function open(j, offset = 0, version = 0) {
    const job = j.id
    const d = await ask('canvas', { kind: 'rolling', job, offset, fact: { version } })
    const s = d.state,
      phase = s.phase,
      a = s.accepted,
      draft = s.draft,
      isReview = phase === 'chapter'
    const active = s.waiting && d.status === 'paused' && !version
    const canEdit = active && !['chapter', 'next'].includes(phase)
    let inputs = [],
      picks = [0, 0, 0],
      reason = '',
      ack = false
    function collect() {
      for (const f of inputs) f()
      reason = input('roll-note')
      ack = yes(dialog, 'ack')
      if (phase === 'options') picks = picks.map((x, i) => Number(input('pick' + i)))
    }
    async function send(action, extra = {}) {
      collect()
      const fact = { seq: s.seq, note: reason, action, confirmImpact: ack, ...extra }
      if (action === 'confirm') {
        if (canEdit) fact.draft = draft
        if (phase === 'options') fact.picks = { 主线: picks[0], 人物: picks[1], 卷末: picks[2] }
      }
      if (action === 'revise')
        fact.text = s.proposal || input('chapter-edit') !== d.chapter.text.trim() ? input('chapter-edit') : ''
      if (
        action === 'confirm' &&
        isReview &&
        input('chapter-edit') !== (s.proposal?.text || d.chapter.text).trim()
      )
        throw Error('正文已修改，请先提交复核')
      const res = await ask('create_task', { kind: 'rolling', job, confirm: true, fact })
      if (res.status === 'paused') return open(j)
      dialog.close()
      await navigate('auto')
      toast('规划已保存，后台继续处理')
    }
    const fold = (k, b, on = false) =>
      '<details class="roll-fold"' +
      (on ? ' open' : '') +
      '><summary>' +
      e(k) +
      '</summary>' +
      stack(b) +
      '</details>'
    function render(parent, key, editable = false, section = '', old) {
      const value = parent[key],
        label = names[key] || key
      if (Array.isArray(value)) {
        const vs = key === 'volumes' && editable
        const change = (fn) => {
          collect()
          fn()
          draw()
        }
        const buttons = (i) =>
          wrap(
            (i
              ? btn('上移', () => change(() => value.splice(i - 1, 0, ...value.splice(i, 1))), 'small')
              : '') +
              (i + 1 < value.length
                ? btn('下移', () => change(() => value.splice(i + 1, 0, ...value.splice(i, 1))), 'small')
                : '') +
              (value.length > 1
                ? btn('移除', () => change(() => value.splice(i, 1)), 'bare small danger')
                : ''),
          )
        const compare =
          key === 'options'
            ? '<div class="roll-compare">' +
              value
                .map(
                  (x, i) =>
                    '<article>' +
                    chip(String.fromCharCode(65 + i) + ' · ' + x.卷名) +
                    '<h3>' + e(x.主题) + '</h3>' +
                    ['冲突', '人物弧线', '卷末转折', '风险与待确认']
                      .map((k) => '<p><b>' + k + '</b> ' + e(x[k]) + '</p>')
                      .join('') +
                    hint(
                      Object.entries(x.scores)
                        .map(([k, v]) => k + ' ' + v)
                        .join('　'),
                    ) +
                    '</article>',
                )
                .join('') +
              '</div>'
            : ''
        const body = value
          .map((x, i) => {
            const title =
              key === 'options'
                ? '方案 ' + String.fromCharCode(65 + i) + ' · ' + x.主题
                : key === 'volumes'
                  ? '第 ' +
                    (i + 1) +
                    ' 卷 · ' +
                    x.name +
                    ' · ' +
                    (i < s.vol
                      ? '已完成'
                      : i === s.vol
                        ? phase === 'complete'
                          ? '已完成'
                          : '当前卷'
                        : '方向规划') +
                    ' · ' +
                    (x.chapters ? x.chapters + ' 章' : '方向待定')
                  : key === 'chapters'
                    ? '第 ' + (i + 1) + ' 章 · ' + x.目的
                    : label + ' ' + (i + 1)
            return fold(
              title,
              (vs ? buttons(i) : '') +
                render(value, i, editable, key, old?.[i]) +
                (key === 'options' && editable
                  ? btn('仅重拟本案', () => send('regenerate', { index: i }), 'small')
                  : '') +
                (key === 'changes' && editable
                  ? btn('保留原计划', () => change(() => value.splice(i, 1)), 'small')
                  : ''),
              key === 'options' || value.length === 1,
            )
          })
          .join('')
        return (
          '<div class="roll-group">' +
          chip(label + ' · ' + value.length) +
          compare +
          body +
          (vs
            ? btn(
                '添加分卷',
                () => change(() => value.push({ name: '新卷', arc: '待定', words: 0, chapters: 0 })),
                'small',
              )
            : '') +
          '</div>'
        )
      }
      if (value && typeof value === 'object') {
        const b = Object.keys(value)
          .map((k) =>
            render(
              value,
              k,
              editable && !['scores', '核验阻断', 'checks', '段号', 'blocked', '重大变更'].includes(k),
              key,
              old?.[k],
            ),
          )
          .join('')
        return typeof key === 'number' ? b : fold(label, b, true)
      }
      const asText = (v) => (typeof v === 'boolean' ? (v ? '是' : '否') : String(v ?? '待确认'))
      if (!editable) {
        const delta = old !== undefined && old !== value ? '<del>' + e(asText(old)) + '</del>' : ''
        return '<div class="roll-value"><b>' + e(label) + '</b> ' + delta + e(asText(value)) + '</div>'
      }
      const id = 'f-roll-' + inputs.length
      inputs.push(() => {
        parent[key] = typeof value === 'number' ? Number(input(id)) : input(id)
      })
      if (section === 'levels') return select(label, id, ['锁定', '可调', '开放'], value)
      if (typeof value === 'number')
        return field(key === 'chapters' ? '预计章数 · 远卷可为 0' : label, id, value, 'type="number" min="0"')
      return area(label, id, value, 2800)
    }
    const show = (data, editable = false, other) =>
      Object.keys(data || {})
        .map((k) => render(data, k, editable, '', other?.[k]))
        .join('')
    function draw() {
      inputs = []
      const where = d.impact
      const info =
        hint(
          '第 ' +
            (s.vol + 1) +
            ' 卷 · 已写 ' +
            d.done +
            ' 章 · 版本 ' +
            s.seq +
            '　影响范围从续作第 ' +
            where.fromChapter +
            ' 章起。已写正文保留。',
        ) + (where.locks.length ? note('已锁定　' + where.locks.join('、')) : '')
      const history =
        d.history
          .map(([seq, action, p, at, why, vol, by]) =>
            wrap(
              btn('v' + seq + ' · ' + action, () => open(j, offset, Number(seq)), 'small') +
                hint('卷' + vol + ' · ' + by + ' · ' + new Date(at).toLocaleString() + '　' + why),
            ),
          )
          .join('') +
        wrap(
          (offset ? btn('较新版本', () => open(j, offset - 25), 'small') : '') +
            (d.history.length === 25 ? btn('更早版本', () => open(j, offset + 25), 'small') : ''),
        )
      const prior = Object.keys(a)
        .map((k) =>
          fold(
            '已确认 · ' + names[k],
            show(a[k]) +
              (active && ['master', 'frame', 'detail'].includes(k)
                ? btn('修改' + names[k], () => send('edit', { target: k }), 'small')
                : ''),
          ),
        )
        .join('')
      let body = ''
      if (version) {
        const v = d.version
        body =
          btn('返回当前规划', () => open(j, offset), 'small') +
          note('v' + version + ' · ' + v.reason + '。划线内容为当前值。') +
          fold('当时的草案', show(v.draft, false, s.draft)) +
          Object.keys(v.accepted)
            .map((k) =>
              fold(
                names[k],
                show(v.accepted[k], false, a[k]) +
                  (s.waiting && d.status === 'paused' && a[k] && ['master', 'frame', 'detail'].includes(k)
                    ? btn('恢复为待审草案', () => send('restore', { version, target: k }), 'small')
                    : ''),
              ),
            )
            .join('')
      } else {
        body =
          prior +
          (s.flags?.length ? note(s.flags.map((f) => f.subject + ' · ' + f.kind).join('，')) : '') +
          (draft.blocked ? note('存在硬冲突。请说明依据后重新生成。') : '') +
          (isReview && d.chapter
            ? (s.proposal
                ? fold('已存原稿', hint(d.chapter.text)) +
                  note(
                    (s.proposal.result.ok && !s.proposal.flags.length ? '通过 · ' : '待修 · ') +
                      s.proposal.result.text,
                  ) +
                  btn('放弃候选，保留原稿', () => send('discard'), 'small')
                : '') +
              area('正文 · 可直接修改并提交复核', 'chapter-edit', s.proposal?.text || d.chapter.text, 20000)
            : '') +
          show(draft, canEdit)
        if (active) {
          const choice =
            phase === 'options'
              ? '<div class="roll-cols">' +
                ['主线', '人物', '卷末']
                  .map((k, i) =>
                    select(
                      k,
                      'pick' + i,
                      picks.map((_, n) => [n, '方案 ' + String.fromCharCode(65 + n)]),
                      picks[i],
                    ),
                  )
                  .join('') +
                '</div>'
              : ''
          body +=
            choice +
            area('作者约束、修改原因或重拟要求', 'roll-note', reason, 1500) +
            (phase === 'master' || draft.重大变更
              ? tick('ack', '已核对影响范围，明确同意本次重大调整')
              : '') +
            hint('确认后将根据进度继续调用模型并计费。重拟保留旧版本。') +
            wrap(
              (draft.blocked
                ? ''
                : btn(
                    {
                      options: '采用选案并核验',
                      sync: '确认同步并写作',
                      chapter: s.proposal ? '采纳复核稿并继续' : '保留存稿并继续',
                      next: '生成下卷备选',
                    }[phase] || '确认' + names[phase],
                    () => send('confirm'),
                    'primary',
                  )) +
                (isReview
                  ? btn('修订并重新审阅', () => send('revise'), 'small')
                  : phase === 'next'
                    ? ''
                    : btn('重新生成', () => send('regenerate'), 'small')),
            )
        }
      }
      modal(
        '卷 ' + (s.vol + 1) + ' · ' + (names[phase] || '准备中'),
        '<div class="roll-sheet">' + stack(info + body + fold('版本与来源', history)) + '</div>',
        true,
      )
      if (ack && dialog.querySelector('[name="ack"]')) dialog.querySelector('[name="ack"]').checked = true
    }
    draw()
  }
  return { settings, config, open }
}
