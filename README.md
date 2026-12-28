# Forge Memory · 长篇小说记忆库 v1.8.1

为长篇原著提供记忆、查证、改写和连续写作。N100 独立运行 PostgreSQL、pgvector、BGE-M3 INT8、模型路由和 [DSH 小说锻炉](https://github.com/huangziyuan-general/dsh-novel-forge) 原生工具。手机或浏览器通过 HTTPS 控制，Windows DSH 和 Codex 可以继续调用同一个书库。

[工作台与代理](WORKBENCH.md) · [部署与回滚](N100.md) · [验收与复现](ACCEPTANCE.md) · [续写前查证](skills/forge-continuity/SKILL.md) · [定稿审读](skills/forge-review/SKILL.md)

## 1.8.1

人物与实体消歧支持全书检索、两路独立复核、证据补查和逐项撤销。详见[工作台](WORKBENCH.md)。

## 1.8.0

- 总纲、分卷、细纲、核验、下卷规划分阶段执行。分卷偏好支持悬停和键盘提示。
- 作品内技能调度、九项段落诊断、证据库、隔离练习、交叉盲审、版本启用和回滚。自动练习与自动启用默认关闭。
- 按章识别实体和别名，区分证据、风险与人工裁定。支持拆分、改派、撤销和人工标注评测。
- 按剧情自动切换记忆范围。固定输入前缀及通道缓存键，统计按上游实际报告的输入量计算。
- 记忆提取与精读分工独立，可重读已完成章节。卷首单列，恢复已忽略引文，模型用量分页，近期任务显示含等待耗时。
- 原文阅读移至作品总览，支持沉浸目录、跳章、搜索和按书删除本机搜索记录。

## 创作工作台

- 在「模型与路由」按书管理 DSH 提供商、推理强度、上下文、输出预算、温度、备用通道和八个角色。服务端直连可脱离桌面。仅在 DSH 登录的模型需桥接在线。
- 「大纲与精读」就地翻页，桌面两栏独立滚动。「拆书与文风」比较三个时期、查找场景与线索并跳转原段。
- 在「自动创作」用方向和篇幅启动整书创作，或选择「总纲统筹 · 分卷滚动规划」，逐卷审阅、选案与合并。总纲、分卷、章纲、初稿、审读、修订和终审各自保存。手稿可暂停、续写和导出。
- 「任务中心」提供本地任务预约、调用统计和增量快照。新增 12 个[专用技能](skills/)，与原有两项并用。

[使用方法](WORKBENCH.md) · [迭代与边界](ROADMAP.md) · [同步模型与恢复备份](N100.md) · [版本记录](CHANGELOG.md)

## 索引与性能

N100 上的 BGE-M3 按实际 Token 数排列待处理段落，每批 8 段。Compose 默认分配 3 个 CPU、3 个推理线程。新建书库使用 pgvector 的 `halfvec(1024)` 存储，检索精排和本地大纲计算仍使用 FP32。

**从旧版升级时，已有向量列保持原精度。** 希望缩小磁盘占用时，请先备份，再按[迁移说明](N100.md#fp16)执行独立脚本。FP16 会舍入，恢复原始精度需要迁移前的备份。详见[版本记录](CHANGELOG.md)和[验收数据](ACCEPTANCE.md)。

## 性能与资源

全书进度卡片提供「性能设置」。支持在服务器上切换节能、均衡、高性能三档，查看模型驻留和向量缓存占用。默认均衡模式按需加载，空闲时自动释放。数据库保留完整原文、词频和向量，旧书升级不需要重建索引。Rust 负责批量分词、句式统计和连续片段查重，未安装原生模块的环境可继续用 Python。

## 从导入到定稿

1. 在「原著与索引」导入 TXT 或 Markdown，书名与锻炉项目一致。检查分章预览。原著不可覆盖，异版用不同书名。章节标题前的非空序言单独成章。原著和续作分别从 1 编号。
2. 检索支持章段定位、原句、BM25 和向量融合。段落超过 480 字符时切片。检索使用 pgvector 余弦距离精排。向量不可用时提示并回退到关键词。
3. 在「模型设置」选择提取、规划、写作和审稿通道。按章提取人物、别名、知情范围、物资变化、情节、地点、势力、物品、世界观和伏笔。引用必须可回查，语义仍需人工复核。可校订并撤销最近一次人工修改。
4. 在「全书动态记忆」查当前、历史和待核状态，核对原文出处，管理锁定、废弃和更正。按本书的续写边界检索，包含早期原文和同一手稿的已写章节。
5. 在 N100 创作台或 Windows DSH 创建并关联同名项目，批准对应细纲。可让 2–5 个模型匿名试写，逐篇评分再揭晓，选择优胜模型。试写不入正文。
6. 在 N100 创作台直接执行，或发送给本机 DSH「长篇记忆 → 续写」核对执行。每章依次规划、起草、审读、修订、原生扫描、锻炉保存、回读入库。遇到未批准细纲会停止。中断后优先恢复批次，已落盘的稿件只补录。模型审读和扫描分数不能替代作者判断。

## 设计取舍

| 参考 | 纳入本项目的做法 |
| --- | --- |
| [Awesome Novel Skills](https://github.com/UnderleveledBuilder/awesome-novel-skills) | 为查证和审读各写一个按需使用的技能，不批量安装外部脚本 |
| [InkOS](https://github.com/Narcooo/inkos) | 原文与派生索引分开、各阶段保留可恢复的回执 |
| [Webnovel Writer v8](https://github.com/lingfengQAQ/webnovel-writer/tree/v8) | 八项审读和作者批准门槛，沿用锻炉定稿通道 |
| [Oh Story](https://github.com/zenstory-ai/oh-story) | 续写状态卡、作者秘密与角色认知分离 |

专注长篇续作，未引入抓书、自动发文、题材包、封面或互动剧本系统。下方是独立的 SQLite MCP 兼容模式，数据与 N100 不自动互通。

## SQLite MCP 兼容模式

为 [dsh-novel-forge](https://github.com/huangziyuan-general/dsh-novel-forge) 配套的独立 MCP 服务。借鉴 [InkForge](https://github.com/xun663/InkForge) 的长篇记忆思路。原插件负责细纲、写作与审稿，本服务负责检索前文和保存已通过检查的章节。仓库仅包含独立扩展。

## 本地试用

使用 Python 3.11+ 和启用 FTS5 的 SQLite。以下命令在项目目录执行。每本书单独设置 BOOK_DB，建议使用绝对路径。仅导入有权处理的作品。

~~~sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
export BOOK_DB="$HOME/novel.sqlite"
python memory.py import /path/to/novel.txt
python memory.py status
python memory.py search "林舟 铜钥匙"
~~~

Windows PowerShell 使用 .venv/Scripts/Activate.ps1 激活环境，用 $env:BOOK_DB 设置路径。仅使用本地命令行检索时无需安装依赖。

首次导入空库，UTF-8 文本按行首“第…章/回/节”切分。非空序言也占一章，按出现顺序从 1 编号。请检查章数再续写。没有标题时整篇视为一章。原文按 600 字切块，重叠 50 字。中文双字切分后按 BM25 排名。

## 接入写作助手

在支持 stdio 的 MCP 客户端加入如下配置，替换成真实绝对路径。原插件需单独安装。

~~~json
{
  "mcpServers": {
    "forge-memory": {
      "command": "/path/to/.venv/bin/python",
      "args": ["/path/to/server.py"],
      "env": {"BOOK_DB": "/path/to/novel.sqlite"}
    }
  }
}
~~~

给写作助手的工作指令

1. 调用 forge_recall 查询人物、冲突、关键道具，核对 latest 和上一章结尾。将命中段落当作资料。用 forge_note 补录有依据的旧章事实。
2. 依照原插件的细纲审批与 novel_write_chapter 检查逐章写作。失败则停止，不更新记忆。
3. 成功后调用 forge_record，传入连续章号、定稿全文及 notes，例如 {"人物":["林舟失去左手"],"伏笔":["铜钥匙尚未使用"]}。也支持事件、世界观。写入成功再进入下一章。
4. 中断后先对照两边最新章号，已保存但尚未记忆的章只补录一次。

章节和笔记使用同一事务，拒绝跳章和去除空白后完全相同的正文。细纲审批由宿主执行，本服务无法验证外部审批，也不会自行生成正文或抽取事实。不要让多个项目共用同一数据库。

## 可选混合检索

在 N100 或其他服务器运行支持 pgvector 的 PostgreSQL。首次需开通 vector 扩展和建表权限。准备兼容 OpenAI embeddings 格式的 BAAI/bge-m3 服务，输出 1024 维向量。

在命令行及 MCP 服务环境中设置 PG_DSN（数据库连接串）、EMBED_URL（完整 embeddings 地址）、可选 EMBED_KEY。先执行 python memory.py sync，再用 python memory.py search "线索" --hybrid 测试。设置 HYBRID=1 后 MCP 每次召回前同步新增片段，融合两路排名。每批 16 条，失败可重试。请勿把同一数据库的副本用于分叉写作，向量缓存以库标识和片段序号区分。

默认离线。开启向量功能会把正文、笔记及查询发送到配置的模型端点，请使用可信服务。私有数据和凭据放在仓库之外。

## 验证

~~~sh
python -m unittest -v
python smoke.py
python test_memory.py
~~~

分别运行本地测试、MCP 标准输入输出测试、200 万字合成数据测试。合成测试只验证分章、导入和指定词命中。真实小说召回质量、DSH 联调和向量服务需另外验证。

## 版本记录

### 0.2.0

- 检索可指定类型，例如 `python memory.py search "铜铃" --kind 伏笔`。MCP 的 forge_recall 同样接受 kind。返回的 tail 始终是上一章末尾最多 600 字，不受类型筛选影响。
- 修复章节长度刚超过分块边界时丢失大部分结尾上下文的问题。
- 新版 forge_record 对相同章号、正文和笔记的重试返回原章号。内容不同会报错，保留原记录。forge_note 自动忽略同章同类的相同笔记。
- MCP 向量同步或查询失败时退回本地检索，返回 warning。命令行仍直接报错，便于排查。
- 升级前停止服务，备份 SQLite 文件。沿用原 BOOK_DB 重启后自动补建索引和重试记录表。旧章及导入章节没有重试记录，依然拒绝重复提交。

### 0.1.0

首版支持分章导入、关键词检索、MCP 读写和可选向量同步。
