"""Build a reversible overlay on a pristine, pinned npm package. No user configuration is changed."""

import json
import shutil
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parent


def once(source, anchor, replacement):
    if source.count(anchor) != 1:
        raise ValueError("无法匹配上游插件接口，请使用未修改的 dsh-novel-forge@1.15.16")
    return source.replace(anchor, replacement)


def install(root):
    pkg = json.loads((root / "package.json").read_text(encoding="utf8"))
    if (pkg["name"], pkg["version"]) != ("dsh-novel-forge", "1.15.16"):
        raise ValueError("Expected dsh-novel-forge@1.15.16")
    lib = root / "lib"
    index, server, client = [
        (lib / name).read_text(encoding="utf8") for name in ("index.js", "server-api.js", "client.js")
    ]
    if "./forge-memory.js" in index:
        raise ValueError("已经打过补丁，请从干净副本构建新版插件")
    anchor = "    ctx.tools.register(defineNoaiScanTool(ctx, config));"
    index = once(
        index,
        anchor,
        anchor
        + """
    const forgeMemory = memoryTool(ctx, defineBriefingTool(ctx, config),
        defineNoaiScanTool(ctx, config), defineWriteChapterTool(ctx, config));
    ctx.tools.register(forgeMemory);
    registerBridge(ctx);""",
    )
    index = once(
        index,
        "registerServerApi(ctx, config, { engine, sessionServices });",
        "registerServerApi(ctx, config, { engine, sessionServices, forgeMemory });",
    )
    index = (
        """// Modified by Forge Memory 1.4.0. Original license and NOTICE retained.
import { memoryTool } from './forge-memory.js';
import { registerBridge } from './forge-connection.js';
"""
        + index
    )
    server = once(
        server,
        "const ROUTE_HANDLERS = [handleProjects,",
        "const ROUTE_HANDLERS = [handleMemory, handleProjects,",
    )
    server = once(
        server,
        "config, engine, sessionProbe,",
        "config, engine, sessionProbe, forgeMemory: deps.forgeMemory,",
    )
    server = "// Modified by Forge Memory 1.4.0\nimport { handleMemory } from './forge-routes.js';\n" + server
    registration = lib / "skill-registration.js"
    extra = """skills.register(novelSkillDefinition());
        for (const name of ["forge-continuity","forge-review","forge-deconstruct","forge-style","forge-character","forge-world","forge-plot","forge-suspense","forge-combat","forge-rewrite","forge-humanize","forge-reader","forge-evaluate","forge-learn"]) {
            const dir = fileURLToPath(new URL('../skills/' + name + '/', import.meta.url));
            const path = join(dir, 'SKILL.md');
            const {attrs, body} = parseSkillFrontmatter(readFileSync(path, 'utf8'));
            skills.register({name, description: attrs.description, content: body, path,
                source:'plugin:dsh-novel-forge', resourceBase:{kind:'directory',path:dir}});
        }"""
    registrar = once(
        registration.read_text(encoding="utf8"), "skills.register(novelSkillDefinition());", extra
    )
    for name in [
        "forge-continuity",
        "forge-review",
        "forge-deconstruct",
        "forge-style",
        "forge-character",
        "forge-world",
        "forge-plot",
        "forge-suspense",
        "forge-combat",
        "forge-rewrite",
        "forge-humanize",
        "forge-reader",
        "forge-evaluate",
        "forge-learn",
    ]:
        target = root / "skills" / name
        target.mkdir(exist_ok=True)
        shutil.copyfile(SOURCE.parent / "skills" / name / "SKILL.md", target / "SKILL.md")
    registration.write_text("// Modified by Forge Memory 1.4.0\n" + registrar, encoding="utf8", newline="\n")
    panel = (SOURCE / "memory-panel.js").read_text(encoding="utf8")
    css = (SOURCE / "memory-panel.css").read_text(encoding="utf8")
    panel = once(panel, "'__FORGE_CSS__'", json.dumps(css, ensure_ascii=False))
    client = once(
        client,
        "function apply(ctx) {",
        "\n// Modified by Forge Memory 1.4.0\n"
        + panel
        + """
function apply(ctx) {
  try { registerMemoryPanel(ctx); }
  catch (e) { console.error("Forge Memory 侧栏注册失败", e); }""",
    )
    for src, dest in (
        ("forge-memory.js", "forge-memory.js"),
        ("connection.js", "forge-connection.js"),
        ("forge-routes.js", "forge-routes.js"),
    ):
        shutil.copyfile(SOURCE / src, lib / dest)
    for filename, text in (("index.js", index), ("client.js", client), ("server-api.js", server)):
        (lib / filename).write_text(text, encoding="utf8", newline="\n")
    print("Forge Memory 1.4.0 + dsh-novel-forge 1.15.16")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("python dsh/install.py staging/node_modules/dsh-novel-forge")
    install(Path(sys.argv[1]).resolve())
