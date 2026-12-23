"""Patch a staging copy of the pinned npm package. Never install into a running host."""
from pathlib import Path
import sys
import json
import shutil

root = Path(sys.argv[1]).resolve()
pkg = json.loads((root/'package.json').read_text(encoding='utf8'))
if (pkg['name'],pkg['version']) != ('dsh-novel-forge','1.15.16'):
    raise SystemExit('Expected dsh-novel-forge@1.15.16')
entry = root/'lib/index.js'
source = entry.read_text(encoding='utf8')
marker = '    ctx.tools.register(defineNoaiScanTool(ctx, config));'
if source.count(marker)!=1 or 'memoryTool(' in source:
    raise SystemExit('Unexpected or already patched source')
patch = """    ctx.tools.register(memoryTool(ctx, defineBriefingTool(ctx, config),
        defineNoaiScanTool(ctx, config), defineWriteChapterTool(ctx, config, { engine })));"""
shutil.copyfile(Path(__file__).with_name('forge-memory.js'),root/'lib/forge-memory.js')
entry.write_text("import { memoryTool } from './forge-memory.js';\n"+source.replace(marker,marker+'\n'+patch),encoding='utf8')
