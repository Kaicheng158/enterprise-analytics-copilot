"""No retries, synthetic only, one permanent campaign marker per shared repository."""
import fcntl
import json
import os
from pathlib import Path
from hashlib import sha256
import sys
import tempfile
import time
from dotenv import dotenv_values
from backend.synthesis.response_review import ReviewError, check, strict
from scripts.run_insight_live import HISTORY, ORIGIN, OUT, append, audit, checksum, git, send
from scripts.decision_trials import ROOT, GATE, schedule, payload, assess, oracle

OLD=OUT/"live.jsonl"
FREEZE=ROOT/"freeze.sha256"
PUBLIC=ROOT/"events.jsonl"
NAME="eac-decision-v2-434000"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def preflight():
    for entry in FREEZE.read_text().splitlines():
        expected,name=entry.split()
        check(digest(Path(name))==expected,"freeze","asset")
    check(digest(HISTORY)==ORIGIN and digest(OLD)==GATE["history"],"freeze","ledger")
    check(audit(OLD)["reserved_micro_usd"]==218000,"freeze","carry")
    items=schedule()
    check(len(items)==72 and items==json.loads((ROOT/"schedule.json").read_text()),"freeze","schedule")
    return items


def persist(path,blob):
    with path.open("xb") as f:
        f.write(blob)
        f.flush()
        os.fsync(f.fileno())
    sync(path.parent)


def sync(path):
    fd=os.open(path,os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def campaign(folder,transport,mode):
    items=preflight()
    with HISTORY.open("rb") as h, OLD.open("rb") as v:
        for f in (h,v):
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        folder.mkdir(mode=0o700)
        sync(folder.parent)
        with (folder/"events.jsonl").open("x") as out:
            prev=append(out,GATE["history"],dict(state="init",mode=mode,carry=218000,
                        cap=434000,manifest=digest(FREEZE)))
            sync(folder)
            for i,item in enumerate(items,1):
                request=payload(item["slot"])
                check(sha256(request).hexdigest()==item["sha"] and digest(HISTORY)==ORIGIN
                      and digest(OLD)==GATE["history"],"freeze","request")
                amount=218000+3000*i
                check(i<=72 and amount<=434000,"budget","cap")
                prev=append(out,prev,dict(state="unknown",index=i,request=item["sha"],reserved=amount))
                start=time.monotonic()
                info={}
                try:
                    raw=transport(request)
                    elapsed=time.monotonic()-start
                    persist(folder/f"{i:02}.bin",raw[:16385])
                    info.update(seconds=round(elapsed,5),response=sha256(raw).hexdigest())
                    env=strict(raw,"envelope")
                    if isinstance(env,dict) and isinstance(env.get("usage"),dict):
                        u=env["usage"]
                        tokens=[u.get("prompt_tokens"),u.get("completion_tokens")]
                        if all(type(x) is int and x>=0 for x in tokens):
                            info["usage"]=tokens
                    check(elapsed<=10,"transport","timeout")
                    info.update(assess(item["slot"],raw))
                except Exception as err:
                    code=str(err) if isinstance(err,ReviewError) else type(err).__name__
                    if type(err) is RuntimeError and str(err).startswith("http_"):
                        code=str(err)
                    append(out,prev,dict(state="stopped",index=i,code=code,**info))
                    print("STOP",i,code,flush=True)
                    return False
                prev=append(out,prev,dict(state="passed",index=i,**info))
                print(mode,i,item["slot"],info["usage"],flush=True)
    return True


def verify(path):
    items=preflight()
    lines=[json.loads(l) for l in path.read_text().splitlines()]
    prev=GATE["history"]
    for event in lines:
        signature=event.pop("sha")
        check(event["previous"]==prev and checksum(event)==signature,"audit","chain")
        prev=signature
    header=lines.pop(0)
    check(header["carry"]==218000 and header["cap"]==434000 and header["manifest"]==digest(FREEZE),
          "audit","manifest")
    passed=cost=missing=0
    for i,call in enumerate(lines[::2],1):
        item=items[i-1]
        check(call["index"]==i and call["reserved"]==218000+i*3000<=434000 and
              call["state"]=="unknown" and call["request"]==item["sha"],"audit","reservation")
        if len(lines)<2*i:
            missing+=1
            break
        reply=lines[2*i-1]
        check(reply["index"]==i,"audit","identity")
        if "usage" in reply:
            a,b=reply["usage"]
            cost+=3*a+12*b
        else:
            missing+=1
        if reply["state"]=="stopped":
            check(len(lines)==2*i,"audit","stop")
            break
        check(reply["state"]=="passed" and all(reply["plan"][k]==v for k,v in item["expected"].items()),
              "audit","decision")
        passed+=1
    n=(len(lines)+1)//2
    return dict(mode=header["mode"],calls=n,passed=passed,unrun=72-n,missing_usage=missing,
                reserved=218000+3000*n,peak_estimate_usd=cost/10000000)


def simulated():
    for slot in schedule():
        draft=dict(slot["expected"],format="comparison",prose="核对分母和统计窗口。")
        yield json.dumps(dict(model="deepseek-flash",choices=[dict(finish_reason="stop",
             message=dict(role="assistant",content=json.dumps(draft)))],
             usage=dict(prompt_tokens=6000,completion_tokens=800,total_tokens=6800))).encode()


def main():
    if sys.argv[1:]==["--mock"]:
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/NAME
            replies=simulated()
            check(campaign(folder,lambda _:next(replies),"mock"),"mock","failure")
            print(json.dumps(verify(folder/"events.jsonl")))
        return
    check(sys.argv[1:]==["--authorized-v2-72-434000"],"gate","flag")
    check(git("status","--porcelain")=="" and git("branch","--show-current")=="codex/decision-live-v2"
          and git("rev-parse","HEAD")==git("rev-parse","origin/codex/decision-live-v2")
          and not git("log","--all","--format=%H","--",str(PUBLIC)),"gate","git")
    common=Path(git("rev-parse","--git-common-dir")).resolve()
    check(digest(common/"eac-05e-live-377000.jsonl")==GATE["history"],"gate","prior")
    key=dotenv_values(".env",interpolate=False).get("DEEPSEEK_API_KEY")
    check(bool(key) and key.startswith("sk-") and key.isascii() and key.isprintable(),"gate","key")
    folder=common/NAME
    ok=campaign(folder,lambda body:send(body,key),"live")
    log=folder/"events.jsonl"
    print(json.dumps(verify(log)))
    persist(PUBLIC,log.read_bytes())
    if not ok:
        raise SystemExit(1)


if __name__=="__main__":
    main()
