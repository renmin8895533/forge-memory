"""Grounded consequences, volume checkpoints and previewable changes to future plans."""
import hashlib
import json
import re
from psycopg.types.json import Jsonb


RULES = {
    "project": "内部比较三种动机和结局，选定一条。每卷可附 needs 和 yields 两个短字符串数组，写清赖以成立和本卷促成的条件。另附 ending 数组列出终局成立必须兑现的具体承诺，最多五个。",
    "volume": "从人物无法继续采用的旧办法和对手的选择推演后果。预算吃紧时合并重复场景，富余时补足动机、代价和余波。不要填充流水账。",
    "plan": "关键转折先比较两种可行选择，只保留选中方案。决定胜负的工具、技能或规则须在解题前露出能被察觉的用途与限制，避免临场宣布新本领。另附 decision 对象，包含 actor、want、choice、gain、cost、lost、reaction，记录得失、失去的办法和对手未来的行动。安静过渡场可省略。前文未核实的反应不得当作事实。",
    "text": "人物只能用在场可知的信息。让对手也采取行动，失去的选项不能无代价恢复。转折展示选择怎样改变处境。规则和步骤写到读者能看懂下一步的风险即可，给失手或伤人之后的反应留出篇幅。允许安静收尾、留白及人物口癖，避免连续以敲门、来电或故意断句制造悬念。",
    "check": "标明最可能弃读和最想继续读的位置。对照最早一处可见线索，检查关键能力是否到解题时才出现。核查是否用旁白解释已演出的情绪，遮掉名字还能否从立场、避答和话语目的辨人。同一套操作反复演示时，核查每轮是否改变人物关系、选择或读者判断。若没有，指出可以合并的动作和需要留给人物反应的瞬间。只指出损害阅读的句子，保留有功能的停顿、方言和重复。",
    "chief": "仅在成稿真实出现时附 effects 数组。每项含 subject 短名、choice 已采取的行动、cost 当下代价、lost 已失去的选项、reaction 已写出的他人反应、quote 本章同段唯一逐字引文。另附 reader 对象含 want 读者期待、guess 合理猜测、open 未决问题、reward 本章实际回报、quote 同段唯一短引。回收须附 consequence 说明改变了谁的理解或行动，仅提及、改期和部分兑现均写发展。收官须给 endingProof 数组逐项写 promise、quote（成稿原文）、n（章序），缺少依据须退修。",
    "repair": "只改有依据的缺口。保留未受影响的句群和说话习惯，勿把误信改成内幕。"
}


# Count only explicitly delimited, short Chinese inscriptions. Guesses,
# transcriptions containing punctuation and ordinary spoken numbers are
# deliberately outside the check.
INSCRIPTION = re.compile(
    r"(?<![零〇一二两三四五六七八九十百千万\d约多几近])"
    r"(?P<number>[一二两三四五六七八九十]|10|[1-9])个[大小]?字[：:]\s*"
    r"[“「『《]?(?P<value>[\u3400-\u9fff]{1,12})(?=[”」』》。！？]|$)"
)


MEASURE = re.compile(
    r"(?<![第零〇一二两三四五六七八九十百千万\d])"
    r"([零〇一二两三四五六七八九十百千万\d]{1,7})(道|张|只|把|颗|枚|根|支|盏|封|份|块|页|件|瓶|串|本|扇|双|箱|袋|条|卷|间|辆|艘|次|人|点|分|秒|天|年)"
)


def quantity_context(db, lane, chapter, body):
    """Find prior literal counts for editors, never infer a contradiction from a count alone."""
    import passages
    if not lane or chapter <= 1:
        return []
    keys = list(dict.fromkeys(
        m[0] for m in MEASURE.finditer(body) if m[1] not in ("一", "1", "零", "0")
    ))[:16]
    terms = sorted({term for k in keys for term in passages.tokens(k) if len(term) > 1})
    if not terms:
        return []
    passages.backfill(db, lane, chapter-1)
    out = []
    for n, pos, line in db.execute(
        """select p.n,p.pos,p.body from fm_passage p
        where p.lane=%s and p.n<%s and p.pos>0 and p.terms && %s::text[]
        and not exists(select from fm_leaf l where l.lane=p.lane and l.n=p.n and l.rev>p.rev)
        order by p.n desc,p.pos limit 100""", (lane, chapter, terms)
    ):
        for m in MEASURE.finditer(line):
            if m[0] in keys:
                out.append(dict(n=n, pos=pos, count=m[0],
                                quote=line[max(0,m.start()-42):m.end()+50]))
                break
    out.sort(key=lambda x: (-len(x["count"]), -x["n"], x["pos"]))
    seen = set()
    refs = []
    for entry in out:
        tag = (entry["n"], entry["count"])
        if tag not in seen:
            seen.add(tag)
            refs.append(entry)
    return refs[:5]


def inscription_checks(body, chapter):
    from canon import paragraphs
    results = []
    for pos, line in enumerate(paragraphs(body), 1):
        for m in INSCRIPTION.finditer(line):
            lead = line[max(0, m.start()-22):m.start()]
            if not re.search(r"挤着|题着|刻着|写着|写了|写下|印着|落着|绣着|题了|刻了|多了|添了|留着", lead):
                continue
            if re.search(r"约|似乎|好像|大概|看不清|仿佛|看错|误以为|以为|至少|只有.{2,}", lead):
                continue
            number = m["number"].replace("两", "二")
            declared = int(number) if number.isdigit() else "〇一二三四五六七八九十".index(number)
            actual = len(m["value"])
            if actual != declared:
                results.append(dict(
                    kind="题字数量与原句不符", pos=pos, quote=m[0],
                    reference=dict(id=f"literal-{chapter}-{pos}-{m.start()}", n=chapter,
                                   quote=f"原文标为{declared}个字，逐字数得{actual}个。核对原字和数量。")
                ))
    return results


def brief(value, maximum=120):
    return value.strip()[:maximum] if isinstance(value,str) else ""


def labels(values):
    return list(dict.fromkeys(brief(v,80) for v in values if brief(v,80)))[:8] if isinstance(values,list) else []


def fields(value, keys):
    if not isinstance(value,dict):
        return {}
    return {k:brief(value[k]) for k in keys.split() if brief(value.get(k))}


def unique(body, q):
    if not isinstance(q,str) or not 4<=len(q)<=160 or len(q.splitlines())!=1:
        return False
    where=body.find(q)
    return where>=0 and body.find(q,where+1)<0


def annotate(body, verdict):
    effects=[]
    for raw in verdict.get("effects",[])[:10] if isinstance(verdict.get("effects"),list) else ():
        effect=fields(raw,"subject choice cost lost reaction quote")
        if effect.get("subject") and effect.get("choice") and unique(body,effect.get("quote")):
            effects.append(effect)
    reader=fields(verdict.get("reader"),"want guess open reward quote")
    if not unique(body,reader.get("quote")):
        reader={}
    return dict(effects=effects,reader=reader)


def patch_text(body, edits):
    """Apply non-overlapping literal edits atomically; never guess at a missing anchor."""
    if not isinstance(edits,list) or not 1<=len(edits)<=12:
        raise ValueError("请提供一至十二处局部修改")
    changes=[]
    for e in edits:
        old=e.get("old") if isinstance(e,dict) else None
        new=e.get("new") if isinstance(e,dict) else None
        if not isinstance(old,str) or len(old)<4 or len(old)>600 or not isinstance(new,str) or len(new)>900:
            raise ValueError("局部修改格式有误")
        a=body.find(old)
        if a<0 or body.find(old,a+1)>=0 or old==new or "\0" in new:
            raise ValueError("修改前的原句无法唯一定位")
        changes.append((a,a+len(old),new))
    changes.sort()
    if any(a[1]>b[0] for a,b in zip(changes,changes[1:])):
        raise ValueError("修改位置重叠")
    if sum(b-a for a,b,_ in changes) > .55*len(body):
        raise ValueError("超过局部修改范围")
    for start,stop,value in reversed(changes):
        body=body[:start]+value+body[stop:]
    return body


def ending_style(body):
    end=body.rstrip()[-95:]
    for k,pat in (("敲门",r"敲门|叩门|门外.{0,4}(响|传来)"),("来电",r"来电|手机.{0,4}(响|震)|电话铃"),
                  ("突然截断",r"(?:——|……|可是|突然)[！”」\s]*$")):
        if re.search(pat,end):
            return k
    return ""


def ledger(db,lane,before,signal):
    rows=db.execute("""select n,volume,trail,ending from (select distinct on(n) n,
        data->>'volume' volume,data->'trail' trail,data->>'endingStyle' ending
        from fm_leaf where lane=%s and n<%s order by n desc,rev desc) x order by n desc""",(lane,before))
    effects=[]
    readers={}
    endings=[]
    for n,vol,trail,ending in rows:
        if len(endings)<3:
            endings.append(ending)
        if not trail:
            continue
        for e in trail.get("effects",[]):
            priority=any(v and v in signal for v in [e.get("subject"),e.get("lost")])
            effects.append((priority,n,e))
        reader=trail.get("reader")
        if reader and len(readers)<4:
            readers.setdefault(vol,dict(n=n,**reader))
    ordered=sorted(effects,key=lambda e:(e[0],e[1]),reverse=True)
    return dict(选择与后果待核=[dict(n=n,**e) for _,n,e in ordered[:8]],
                读者预期仅供评审=list(readers.values()),
                收尾提醒="前两章均以"+endings[0]+"收尾，核查是否有意呼应" if len(endings)>=2 and endings[0] and endings[0]==endings[1] else "")


def validate_payoff(changes):
    # Only story consequences count as full repayment. Keep unrelated facts verbatim.
    out=[]
    for x in changes:
        if x.get("kind")=="回收" and (not brief(x.get("consequence")) or
            re.search(r"仅提及|再次提到|部分回收|尚未兑现|只提到|仅回忆",str(x.get("detail","")))):
            x=dict(x,kind="发展",attribute="进度",value="待确认实际回报")
        out.append(x)
    return out


def proof(db,lane,n,body,promises,submitted):
    if not promises:
        return []
    remaining=list(promises)
    for p in submitted[:12] if isinstance(submitted,list) else ():
        if not isinstance(p,dict) or p.get("promise") not in remaining:
            continue
        at=p.get("n")
        if type(at)!=int or not 1<=at<=n:
            continue
        prev=db.execute("select data->>'text' from fm_leaf where lane=%s and n=%s order by rev desc limit 1",
                        (lane,at)).fetchone() if at!=n else (body,)
        if not prev or not isinstance(prev[0],str):
            continue
        q=p.get("quote")
        if not isinstance(q,str) or not 4<=len(q.strip())<=320:
            continue
        from canon import SourceAnchors
        anchor=SourceAnchors(prev[0],1).locate(q,1)
        if anchor["status"]=="unique":
            remaining.remove(p["promise"])
    return remaining


def overlap(note, text):
    parts=re.findall(r"[\u3400-\u9fff]{2,}|[a-zA-Z0-9]{3,}",note)
    return any(w in text or any(w[i:i+2] in text for i in range(len(w)-1)) for w in parts)


def locked_sections(master,note):
    # Locked sections live in "sections", not alongside the title.
    sections=master.get("sections",{})
    return [k for k,v in master.get("levels",{}).items() if v=="锁定" and
            (k in note or overlap(note,str(sections.get(k,master.get(k,"")))))]


def impact(volumes, done, note, locks=()):
    """Compute forward closure only. Locked material is never silently re-planned."""
    cursor=0
    changed=set()
    targets=[]
    kept=[]
    for idx,v in enumerate(volumes,1):
        first=cursor+1
        cursor+=v.get("chapters",0)
        if cursor<=done:
            continue
        depends=set(labels(v.get("needs",[])))
        direct=overlap(note,json.dumps(v,ensure_ascii=False))
        if direct or depends & changed:
            targets.append(dict(volume=idx,first=max(done+1,first),last=cursor,reason="直接涉及" if direct else "依赖前卷"))
            changed.update(labels(v.get("yields",[])))
        else:
            kept.append(idx)
    return dict(keep=kept,targets=targets,locks=list(locks),written=done)


def direction(db,book,q):
    import rolling
    import autowrite
    if not q.job and q.action=="canvas" and q.key:
        q=q.model_copy(update={"job":q.key})
    row=db.execute("""select params,status,done,changed::text from fm_job where book=%s and id=%s
        and kind='create' and params->>'task'='auto' for update""",(book,q.job)).fetchone()
    if not row or row[1] not in ("paused","failed"):
        raise ValueError("请先暂停自动创作，待当前步骤完成后再修改方向")
    p,_,done,_=row
    note=q.query.strip()
    if not 2<=len(note)<=500 or not p.get("volumes") or done>=p["count"]:
        raise ValueError("请在完成规划后，为未写部分填写 2 至 500 字的调整")
    s=rolling.read(db,q.job) if p.get("flow")=="rolling" else None
    master=s["accepted"].get("master",{}) if s else {}
    locks=locked_sections(master,note)
    plan=impact(p["volumes"],done,note,locks)
    token=hashlib.sha256(json.dumps([row,note,s],ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    if q.action=="canvas":
        return dict(plan,token=token)
    doc=q.fact or {}
    if doc.get("token")!=token or doc.get("op")!="apply":
        raise ValueError("进度或方向已变更，请重新预览")
    if locks:
        raise ValueError("可能触及锁定项，请先在分卷规划审阅锁定内容")
    future={*plan["keep"],*(v["volume"] for v in plan["targets"])}
    chosen=doc.get("volumes")
    if not isinstance(chosen,list) or not chosen or any(type(v)!=int or v not in future for v in chosen):
        raise ValueError("请确认受影响的未来卷")
    selected=set(chosen)
    if not selected.issuperset(x["volume"] for x in plan["targets"]):
        raise ValueError("请包含全部直接及关联卷")
    start=p["n"]
    current=autowrite.segment(p["volumes"],done)
    p.setdefault("amendments",[]).append(dict(note=note,volumes=sorted(selected),fromChapter=done+1))
    if current["卷序"] in selected:
        autowrite.archive_steps(db,q.job,start+done,["plan","text","check","repair1","repair2","chief0","chief1","chief2","plan-safe","retry-feedback"])
        autowrite.archive_steps(db,q.job,start+current["本组序号"][0]-1,["volume"])
        if s:
            if s["waiting"] or s["phase"]!="writing":
                raise ValueError("请先完成当前规划审阅，再在写作阶段调整方向")
            s["note"]="保留定稿，仅调整尚未写作的部分。"+note
            rolling.advance(s,"detail")
            rolling.record(db,q.job,s,"调整未来方向",note,done)
    db.execute("update fm_job set params=%s,changed=now() where id=%s",(Jsonb(p),q.job))
    return dict(updated=sorted(selected),written=done)
