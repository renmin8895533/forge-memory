# Forge Memory · 长篇小说记忆库 · v0.3.0

新增 [N100 部署和 DSH 原生集成](N100.md)。该模式由 PostgreSQL 保存原著与续作，支持本地 BGE-M3、人物关系、伏笔、匿名试写与逐章续写。下方为兼容旧版的 SQLite 独立 MCP 模式。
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
