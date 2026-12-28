"""Fixed in-container endpoint for an SSH stdio client. Credentials stay on the server."""

import json
import os
import sys
import urllib.error
import urllib.request


def main():
    data = json.loads(sys.stdin.buffer.read(180000))
    allowed = (
        "canvas books status library reading map recall chapter timeline graph style card desk jobs "
        "runs versions manuscript inspect propose keep outline pause resume"
    ).split()
    if not isinstance(data, dict) or data.get("action") not in allowed:
        raise ValueError("不支持的代理操作")
    if data.get("action") == "canvas" and data.get("kind") not in (
        "study",
        "canon",
        "anchors",
        "focus",
        "direction",
        "viewpoint",
        "auto",
        "rolling",
        "skills",
        "entity",
        "evolution",
        "directory",
        "marks",
        "branch",
        "audit",
    ):
        raise ValueError("不支持的代理页面")
    if data["action"] in ("pause", "resume"):
        if not data.get("job") or not data.get("book") or not data.get("expected_changed"):
            raise ValueError("请从最新任务列表指定作品、任务编号和更新时间")
        if data["action"] == "resume" and data.get("confirm_resume") is not True:
            raise ValueError("继续任务可能发送书稿并计费，请先取得作者明确同意")
        data = {key: data[key] for key in ("book", "job", "action", "expected_changed")}
    req = urllib.request.Request(
        "http://127.0.0.1:8765/memory",
        json.dumps(data, ensure_ascii=False).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + os.environ["FORGE_TOKEN"],
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=80) as stream:
            result = json.load(stream)
        if data["action"] == "chapter":
            result = {k: result[k] for k in ("origin", "chapter", "body", "revision", "extracted", "anchors") if k in result}
        if data["action"] == "library":
            result["map"].pop("arcs", None)
            result["jobs"] = result["jobs"][:8]
        raw = json.dumps(result, ensure_ascii=False).encode()
        if len(raw) > 180000:
            raise ValueError("结果较大，请缩小范围或改用阅读地图、检索和时间线")
        sys.stdout.buffer.write(raw)
    except urllib.error.HTTPError as e:
        raise ValueError(str(json.load(e).get("detail", "请求未通过"))[:350]) from None


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        message = str(exc) if isinstance(exc, ValueError) else "无法连接 N100 服务"
        sys.stdout.buffer.write(json.dumps(dict(error=message)).encode())
