"""Authenticated studio commands and reading export."""

import io, zipfile, base64, os, time, re, datetime, html
from pathlib import Path
from psycopg.types.json import Jsonb
import jobs, novel, lens, vault, model_router, atelier
import studio_policy as policy


def init(db):
    novel.init(db)
    vault.init(db)


def epub(db, book, key):
    name = book
    if key:
        branch = novel.lane(db, book, key)
        name += " · " + branch["name"]
        rows = db.execute(
            """SELECT n,data->>'text' FROM (select distinct on(n) n,data from fm_leaf
            where lane=%s order by n,rev desc) t WHERE data->>'approved'='true' order by n""",
            (key,),
        ).fetchall()
    else:
        rows = db.execute(
            "select n,body from fm_chapter where book=%s and origin order by n", (book,)
        ).fetchall()
    if not rows:
        raise ValueError("没有可导出的原著或已确认章节")

    def esc(value):
        return html.escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value))

    def page(title, body):
        return f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="zh"><head><title>{title}</title></head><body>{body}</body></html>'

    out = io.BytesIO()
    manifest = []
    spine = []
    nav = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr(
            "META-INF/container.xml",
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
        )
        for n, s in rows:
            title = esc(s.strip().splitlines()[0][:55]) if s.strip() and not key else f"第 {n} 章"
            z.writestr(f"c{n}.xhtml", page(title, "".join(f"<p>{esc(t)}</p>" for t in s.splitlines())))
            nav.append(f'<li><a href="c{n}.xhtml">{title}</a></li>')
            manifest.append(f'<item id="c{n}" href="c{n}.xhtml" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="c{n}"/>')
        z.writestr(
            "nav.xhtml", page("目录", '<nav epub:type="toc"><h1>目录</h1><ol>' + "".join(nav) + "</ol></nav>")
        )
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        z.writestr(
            "book.opf",
            f"""<package version="3.0" unique-identifier="id" xmlns="http://www.idpf.org/2007/opf">
        <metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{esc(name)}</dc:title><dc:language>zh</dc:language>
        <dc:identifier id="id">forge-{novel.uid()}</dc:identifier><meta property="dcterms:modified">{stamp}</meta></metadata>
        <manifest><item id="toc" href="nav.xhtml" properties="nav" media-type="application/xhtml+xml"/>{"".join(manifest)}</manifest>
        <spine>{"".join(spine)}</spine></package>""",
        )
    return dict(name=name, data=base64.b64encode(out.getvalue()).decode())


def skills(db):
    disabled = system(db, "disabled", [])
    result = []
    for f in sorted(Path(__file__).with_name("skills").glob("forge-*/SKILL.md")):
        content = f.read_text("utf8")
        name = f.parent.name
        if "description:" not in content:
            continue
        result.append(
            dict(
                name=name,
                description=content.split("description:", 1)[-1].splitlines()[0].strip(),
                enabled=name not in disabled,
                body=content.split("---", 2)[-1].strip(),
            )
        )
    return result


def system(db, key, default):
    row = db.execute("SELECT value FROM fm_system WHERE name=%s", (key,)).fetchone()
    return row[0] if row else default


def ops(db, book, offset=0, *, queue_only=False):
    queue = [
        dict(
            id=i,
            book=b,
            kind=k,
            status=s,
            done=d,
            total=t,
            due=due.isoformat() if due else None,
            priority=p,
            error=e,
            params=options, changed=changed.isoformat(), elapsed_seconds=max(0, int(elapsed)),
        )
        for i, b, k, s, d, t, due, p, e, options, elapsed, changed in db.execute("""SELECT id,book,kind,status,done,total,due,priority,error,
       jsonb_strip_nulls(jsonb_build_object('task',params->'task','reread',params->'reread','parallel',params->'parallel','pack',params->'pack','gate',params->'gate','split_calls',params->'split_calls','last_split',params->'last_split')),
       extract(epoch from (case when status in ('running','queued','pausing') then now() else changed end)-created),changed FROM fm_job
       ORDER BY (status in ('running','queued','pausing')) DESC,changed DESC limit 50""")
    ]
    if queue_only:
        return dict(queue=queue)
    page_size=10
    rows=db.execute("""SELECT book,chapter,model,count(*),count(*) filter(where outcome='failed'),
        sum(coalesce(input_tokens,0)+coalesce(output_tokens,0)),count(*) filter(where amount is null),sum(amount),
        sum(cache_hits) filter(where input_tokens>0),sum(input_tokens) filter(where cache_hits is not null),
        role, (started at time zone 'Asia/Shanghai')::date::text as day, t.version, count(cache_hits),sum(t.paid),
        count(*) filter(where settlement='subscription'),count(*) filter(where input_tokens is null),
        count(*) filter(where (outcome='unknown' or outcome='started' and started<now()-interval '1 hour') and not coalesce(t.retry_ok,false)),count(*) over()
        FROM fm_calls c left join fm_call_trace t using(id)
        GROUP BY book,chapter,model,role,day,t.version ORDER BY max(started) desc,max(id) desc limit %s offset %s""",
        (page_size, offset)).fetchall()
    if offset and not rows:
        return ops(db,book)
    costs=[dict(book=b,n=n,model=m,count=c,errors=f,tokens=t or 0,unknown=u,amount=float(a) if a is not None else None,
                role=role,day=day,version=ver,reported=reported,paid=paid,subscription=sub,no_input=absent,
                unsettled=unsettled,cache_hits=hits,cache_input=inputs)
           for b,n,m,c,f,t,u,a,hits,inputs,role,day,ver,reported,paid,sub,absent,unsettled,_ in rows]
    daily = db.execute(
        """select coalesce(sum(length(data->>'text')),0) from
          (select distinct on(lane,n) data from fm_leaf l join fm_lane b on l.lane=b.id where b.book=%s
          and l.created>=date_trunc('day',now() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai'
          order by lane,n,rev desc) t""",
        (book,),
    ).fetchone()[0]
    memory = Path("/sys/fs/cgroup/memory.current")
    return dict(
        queue=queue,
        costs=costs, cost_total=rows[0][-1] if rows else 0, cost_offset=offset, cost_limit=page_size,
        daily=daily,
        threads=os.getenv("BGE_THREADS", "2"),
        memory=int(memory.read_text()) // 1048576 if memory.is_file() else None,
        load=round(os.getloadavg()[0], 2) if hasattr(os, "getloadavg") else None,
        schedules=system(db, "backup", -1),
        snapshots=vault.latest(),
        backup=bool(vault.root()),
        state="running" if vault.LOCK.locked() else system(db, "backup_status", ""),
        mirror=bool(os.getenv("FORGE_SNAPSHOT_MIRROR")),
        notify=bool(os.getenv("FORGE_NOTIFY_WEBHOOK")),
        limit=system(db, "limit", 2),
        budget=model_router.budget(db),
    )


def focus(db,book):
    jobs=[]
    for jid,status,done,total,start,step,gate,key,chapter,error,choice in db.execute("""
        select j.id,j.status,j.done,j.total,(j.params->>'n')::int,s.data->>'phase',j.params->>'gate',l.id,
            (select max(n) from fm_leaf where lane=l.id),j.error,
            (j.params->>'flow' in ('choose','rolling') and coalesce(j.params->'controls'->>'opening','')<>'delegate' and not j.params ? 'choice' and
             exists(select 1 from fm_step where job=j.id and n=0 and stage='ideas'))
        from fm_job j join fm_lane l on l.book=j.book and l.id=j.params->>'key'
        left join fm_step s on s.job=j.id and s.stage='state'
        where j.book=%s and j.params->>'task'='auto' and j.status<>'cancelled'
        order by (j.status in ('queued','running','pausing')) desc,
                 (j.status <> 'complete') desc, j.changed desc limit 12""",(book,)):
        waiting=bool(gate or choice)
        decision=status=="failed" or (status=="paused" and waiting)
        impact=("等待选择创作方向，已生成章节保留" if choice else
                "确认当前规划后才会继续写作" if gate else
                "本次写作已停止，先查看失败原因" if status=="failed" else "")
        jobs.append(dict(id=jid,status=status,done=done,total=total,key=key,last=chapter,start=start,
            phase=step or "",needs_action=decision,resumable=status=="paused" and not waiting,
            impact=impact if decision else "",reason=error if decision else ""))
    return dict(jobs=jobs,decisions=sum(j["needs_action"] for j in jobs))


def dispatch(db, book, q):
    k = q.kind
    if k=="directory" and q.action=="canvas":
        origin=q.origin is not False
        rows=db.execute("""with titles as (select c.n,coalesce(nullif(o.title,''),nullif(left(split_part(trim(c.body),chr(10),1),64),''),'第'||c.n||'章') title
        from fm_chapter c left join fm_outline o on o.chapter=c.id where c.book=%s and c.origin=%s)
        select n,title,count(*) over() from titles where strpos(title,%s)>0 order by n limit %s offset %s""",
        (book,origin,q.query.strip(),q.limit,q.offset)).fetchall()
        return dict(items=[dict(n=n,title=t) for n,t,_ in rows],total=rows[0][2] if rows else 0)
    if k=="evolution":
        import evolution
        return evolution.view(db,book,q)
    if k=="entity" and q.action=="create_task":
        import identity_review
        return identity_review.enqueue(db,book,q)
    if k=="entity" and q.action in ("canvas","notebook"):
        import entity
        return entity.dashboard(db,book,q)
    if k=="rolling":
        import rolling
        if q.action=="canvas":return rolling.view(db,book,q if q.job else q.model_copy(update={'job':q.key}))
        if q.action=="create_task":return rolling.action(db,book,q)
        raise ValueError("请在规划工作台操作")
    if k=="viewpoint" and q.action=="canvas":
        import canon
        return canon.dashboard(db,book,q.model_copy(update={"mode":"viewpoint"}))
    if k=="focus" and q.action=="canvas":return focus(db,book)
    if k=="direction" and q.action in ("canvas","notebook"):
        import narrative
        return narrative.direction(db,book,q)
    if k=="receipts":
        import meter
        if q.action=="canvas":return meter.receipts(db,book,q.offset,q.limit)
        if q.action=="notebook":return meter.settle(db,book,q.fact or {})
    if k=="anchors":
        import citations
        if q.action=="notebook": return citations.control(db,book,q.fact or {})
        if q.action=="canvas": return dict(**citations.policy(db,book),preview=citations.scan(db,book))
    if k=="canon":
        import canon
        if q.action=="canvas":return canon.dashboard(db,book,q)
        if q.action=="notebook":return canon.decide(db,book,q.fact or {})
    if q.action == "canvas":
        if k=="export_auto":
            rows=db.execute("""select distinct on(f.n) f.data->>'volume',f.data->>'title',f.data->>'text' from fm_leaf f
              join fm_job j on f.lane=j.params->>'key' where j.book=%s and j.id=%s and j.params->>'task'='auto' and f.n>=%s order by f.n,f.rev desc limit %s""",(book,q.job,q.chapter,min(25,q.limit))).fetchall()
            return dict(pages=[dict(volume=v,title=t,text=s) for v,t,s in rows])
        if k=="manuscript":
            import autowrite
            return autowrite.manuscript(db,book,q)
        if k=="tariffs":return policy.page(db,book)
        if k=="notices":return {"items":policy.reminders(db,book,q.fact)}
        if k=="auto":
            import autowrite
            return autowrite.status(db,book,q.key)
        if k == "study":
            return lens.study(db, book, q)
        if k == "branch":
            return novel.branch_page(db, book, q)
        if k == "exams":
            return novel.exams(db, book, q.key)
        if k == "ops":
            return ops(db, book, q.offset, queue_only=q.mode == "queue")
        if k == "skills":
            return dict(items=skills(db))
        if k == "epub":
            return epub(db, book, q.key)
        if k == "marks":
            return dict(
                items=[
                    dict(origin=o, n=n, pos=p, note=t)
                    for o, n, p, t in db.execute(
                        "select origin,n,pos,note from fm_mark where book=%s order by origin desc,n,pos",
                        (book,),
                    )
                ]
            )
        if k == "audit":
            text = novel.clean(q.text, 60000)
            alternatives = [
                dict(key=j, value=v)
                for j, v in db.execute(
                    """select s.job,s.data from fm_step s join fm_job j on j.id=s.job where j.book=%s and s.stage='paragraph' and j.status='complete' order by j.changed desc limit 8""",
                    (book,),
                )
            ]
            return dict(
                issues=lens.audit(text),
                alternatives=alternatives,
                diagnosis=atelier.diagnostics(text, q.brief, native=False),
            )
        raise ValueError("未知页面")
    if q.action == "notebook":
        if k=="tariffs":return policy.update(db,q.fact)
        if k in ("backup", "disabled", "limit"):
            value = q.index
            if k == "disabled":
                if q.key not in [x["name"] for x in skills(db)]:
                    raise ValueError("未知技能")
                names = set(system(db, k, []))
                if q.op == "remove":
                    names.add(q.key)
                else:
                    names.discard(q.key)
                value = sorted(names)
            if k == "backup":
                if not vault.root():
                    raise ValueError("未配置备份目录")
                if value > 24:
                    raise ValueError("请检查时间")
                value -= 1
            if k == "limit" and value not in (1, 2):
                raise ValueError("并发只能是 1 或 2")
            db.execute(
                "insert into fm_system values(%s,%s) on conflict(name) do update set value=excluded.value",
                (k, Jsonb(value)),
            )
            return dict(ok=True)
        if k == "snapshot":
            return vault.launch(db)
        if k == "schedule":
            if q.mode not in ("lens", "outline", "index"):
                raise ValueError("只能预约本地任务")
            due = datetime.datetime.fromisoformat(q.query) if q.query else None
            if due and due.tzinfo is None:
                raise ValueError("请指定时区")
            result = jobs.enqueue(db, book, q.mode, {})
            if "total" in result:
                db.execute(
                    "update fm_job set due=%s,priority=%s where id=%s", (due, min(q.index, 5), result["job"])
                )
            return result
        return novel.edit(db, book, q)
    if q.action == "create_task":
        if k=="pick":
            import autowrite
            return autowrite.choose(db,book,q)
        if k=="auto":
            import autowrite
            return autowrite.start(db,book,q)
        payload = dict(
            task=k,
            n=q.chapter,
            mode=q.mode,
            goal=q.query,
            text=q.text,
            revision=q.revision,
            target=q.target,
            key=q.key,
            count=q.count,
        )
        if q.basis:
            chosen = next((x for x in skills(db) if x["name"] == q.basis and x["enabled"]), None)
            if not chosen:
                raise ValueError("该技能未启用")
            payload["goal"] += "\n编辑要求\n" + chosen["body"]
        return jobs.enqueue(db, book, "create", payload)
    raise ValueError("未知操作")
