"""Run against the real MCP server over stdio, using a disposable book."""
import asyncio
import sys
import tempfile
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        params = StdioServerParameters(command=sys.executable, args=['server.py'],
                                       env={'BOOK_DB':str(Path(tmp)/'test.sqlite')})
        async with stdio_client(params) as (read,write), ClientSession(read,write) as client:
            await client.initialize()
            assert len((await client.list_tools()).tools)==3
            data = dict(chapter=1,text='孤岛风声',notes={'事件':['白帆抵港']})
            assert not (await client.call_tool('forge_record',data)).isError
            note = dict(chapter=1,kind='人物',fact='船长林雨')
            assert not (await client.call_tool('forge_note',note)).isError
            result = await client.call_tool('forge_recall',dict(query='船长',kind='人物'))
            assert not result.isError and '林雨' in result.content[0].text
            print('MCP OK')


asyncio.run(main())
