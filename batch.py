"""Persistent DSH batch receipts. Manuscript approval and file writes remain in DSH."""

import secrets

from archive_pg import latest


def rows(db, book):
    return [
        dict(
            run=run,
            chapter=first,
            end=last,
            next=n,
            query=goal,
            status=status,
            detail=detail,
            phase=phase,
            changed=changed.isoformat(),
        )
        for run, first, last, n, goal, status, detail, phase, changed in db.execute(
            """SELECT run,first_n,last_n,
            next_n,goal,status,detail,phase,changed FROM fm_batch WHERE book=%s ORDER BY changed DESC LIMIT 30""",
            (book,),
        )
    ]


def begin(db, book, first, count, goal, run="", renew=False):
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (book,))
    if run:
        current = db.execute(
            """SELECT first_n,last_n,next_n,goal,status FROM fm_batch
                           WHERE book=%s AND run=%s FOR UPDATE""",
            (book, run),
        ).fetchone()
        if not current:
            raise LookupError("找不到续写批次")
        first, last, n, goal, status = current
        if status == "complete":
            return dict(run=run, chapter=n, end=last, query=goal, status="complete")
        if latest(db, book) < n - 1:
            raise ValueError("章节进度与批次不一致")
        if renew and latest(db, book) >= n:
            raise ValueError("定稿已入库，请恢复同步，不能重新写入")
    else:
        if (
            not goal.strip()
            or first != latest(db, book) + 1
            or not 1 <= count <= 1000
            or first + count - 1 > 1000000
        ):
            raise ValueError("目标为空、章号不连续或批量超过 1000 章")
        run = secrets.token_hex(16)
        n, last = first, first + count - 1
    # Each activation fences stale requests from e.g. a disconnected laptop.
    db.execute(
        """UPDATE fm_batch SET status='paused',changed=now(),detail='上次连接中断'
                  WHERE book=%s AND status='running' AND changed<=now()-interval '45 minutes'""",
        (book,),
    )
    if db.execute("SELECT 1 FROM fm_batch WHERE book=%s AND status='running'", (book,)).fetchone():
        raise ValueError("本书已有续写批次，请先暂停")
    epoch = db.execute(
        """INSERT INTO fm_batch(book,run,first_n,last_n,next_n,goal,status,epoch)
               VALUES(%s,%s,%s,%s,%s,%s,'running',1) ON CONFLICT(book,run)
               DO UPDATE SET status='running',detail='',phase='',epoch=fm_batch.epoch+1,
               attempt=fm_batch.attempt+%s,changed=now() RETURNING epoch""",
        (book, run, first, last, n, goal, int(renew)),
    ).fetchone()[0]
    return dict(run=run, chapter=n, end=last, query=goal, status="running", epoch=epoch)


def checkpoint(db, book, run, action, n, detail="", *, epoch=None, phase=""):
    row = db.execute(
        "SELECT next_n,last_n,status,epoch,attempt FROM fm_batch WHERE book=%s AND run=%s FOR UPDATE",
        (book, run),
    ).fetchone()
    if not row:
        raise LookupError("找不到续写批次")
    nxt, end, status, active, attempt = row
    if epoch is not None and epoch != active:
        raise ValueError("当前连接的批次已失效，请刷新进度")
    if action == "progress":
        if phase and status == "running" and n == nxt:
            db.execute(
                "UPDATE fm_batch SET phase=%s,changed=now() WHERE book=%s AND run=%s",
                (phase[:40], book, run),
            )
        return dict(next=nxt, status=status, attempt=attempt)
    if status == "complete":
        return dict(status=status, next=nxt)
    if action == "done":
        if n < nxt:
            return dict(status=status, next=nxt)
        if n != nxt or n > latest(db, book):
            raise ValueError("仅可确认已完整入库的连续章节")
        nxt = n + 1
        attempt = 0
        if nxt > end:
            status = "complete"
    elif action == "halt":
        status = "paused"
    elif action == "failed" and status != "paused":
        status = "failed"
    db.execute(
        """UPDATE fm_batch SET next_n=%s,status=%s,detail=%s,phase='',attempt=%s,changed=now()
                  WHERE book=%s AND run=%s""",
        (nxt, status, detail[:400], attempt, book, run),
    )
    return dict(next=nxt, status=status)
