// Original test story. Only call this against an empty, disposable DSH directory.
export const source =
  '第一章 退潮\n林苇是渡口的报潮员，乳名阿苇。她和修表匠许砚是同母异父的兄妹。许砚把一枚铜哨按进妹妹的掌心，叮嘱她，听到水下的第三声钟响才能吹。那晚水底只响了两声。\n第二章 封门\n渡口的北闸被红漆封住。许砚随船离港，林苇留在岸上，铜哨仍在她的衣袋里。林苇发现那枚铜哨的气孔里，塞着一小截沾了蓝墨的棉线。'
export const goal =
  '接续渡口的悬念。克制的现实笔法，近距离第三人称。严格执行各章批准的场景与顺序，逐字写入每条场景冒号后的短语；每章写足 2500 至 3100 个汉字，不要章节标题、场景小标题或总结。'
export const outlines = [
  [
    '潮尺',
    '林苇留在渡口，许砚仍在海上。先检查铜哨，去水尺找刻痕，在值班簿上确认前一夜有人动过交班时间。不要让第三声钟响起。',
    ['旧物', '蓝墨棉线', '指尖解线/铁壶冒气/窗外喊船/纸上拓痕'],
    ['低潮', '水尺背面', '挪开石块/比对两道刻痕/鞋底陷泥/留下脚印'],
    ['旧账', '交班时间', '寻找账本/辨认刮痕/核算潮差/守住值班室'],
  ],
  [
    '渡费',
    '送报人老岑登门，林苇通过渡费和修钟票据发现第三声是水下的旧钟机械报时，并非神怪。北闸仍封，不能让许砚直接现身。',
    ['来客', '湿报纸', '老岑进门/报纸包钱/借火烘鞋/问昨日收班'],
    ['账外', '修钟收据', '核对铜钱/翻看修钟票据/讲起旧渡口/识出蓝墨'],
    ['沉钟', '旧钟的齿轮', '蹲在栈桥/听水下轻响/对照收据/暂不吹哨'],
  ],
  [
    '放行',
    '在涨潮前，林苇听到第三声钟响后第一次吹哨，循着回声找到困在闸外的摆渡人，交代铜哨是水上联络信号。结尾保留一项新疑点。',
    ['涨水', '第三声钟响', '水纹爬高/踮脚计数/等足三响/握紧手掌'],
    ['应答', '吹响铜哨', '试清气孔/隔雾传声/听见回哨/摸向闸外'],
    ['归岸', '摆渡人的手', '抛下绳索/拖回小舟/解释联络信号/留下一封干信'],
  ],
]
export async function prepareFixture(call, book, approve = true) {
  if (!/^验收渡口[a-zA-Z0-9_-]{4,32}$/.test(book)) throw Error('fixture book name required')
  await call('novel_project', {
    action: 'init',
    book,
    genre: '现实悬疑',
    logline: '报潮员林苇追查渡口水下的钟声。一切谜团都有现实的原因。',
  })
  await call('novel_outline', {
    action: 'save_book',
    book,
    outline:
      '# 渡口来信\n## 卷一 逆潮（第1-3章）\n1. 报潮员林苇发现被改动的交班时间。\n2. 送报人带来旧收据。\n3. 第三声钟响，林苇用铜哨救起摆渡人。\n',
  })
  for (let index = 0; index < outlines.length; index++) {
    const [name, plan, ...scenes] = outlines[index]
    const chapter = index + 1
    const outline = [
      '# 第' + chapter + '章 ' + name,
      '对齐：卷一 · 逆潮',
      '## 细纲',
      plan,
      '## 本章必写场景',
      ...scenes.flatMap(([title, phrase, beats]) => [
        '- ' + title + '：' + phrase,
        ...beats.split('/').map((beat) => '  拍：' + beat),
      ]),
    ].join('\n')
    await call('novel_outline', { action: 'align', book, chapter })
    await call('novel_outline', { action: 'save_chapter', book, chapter, outline })
    if (approve) await call('novel_outline', { action: 'approve', book, chapter })
  }
}
