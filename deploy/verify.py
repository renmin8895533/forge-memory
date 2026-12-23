import json
import os
import time
import urllib.request
from bge import encode

if len(encode(['测试'])[0]) != 1024:
    raise RuntimeError('BGE output size')
req = urllib.request.Request('http://127.0.0.1:8765/memory',
    json.dumps(dict(book='health',action='status')).encode(),
    {'Content-Type':'application/json','Authorization':'Bearer '+os.environ['FORGE_TOKEN']})
for attempt in range(15):
    try:
        with urllib.request.urlopen(req,timeout=10) as response:
            if 'latest' not in json.load(response):
                raise RuntimeError('invalid API response')
        break
    except OSError:
        if attempt==14:
            raise
        time.sleep(2)
print('Forge Memory OK: PostgreSQL + API + BGE-M3')
