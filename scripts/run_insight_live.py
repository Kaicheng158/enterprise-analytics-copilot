"""One-shot synthetic campaign. No automatic recovery of an interrupted run."""
import fcntl
from hashlib import sha256
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from dotenv import dotenv_values
from backend.synthesis.insight import contract, decode, request_body, unique
from scripts.preflight_regional_insight import HERE, sample, rehearse, verify
from scripts.rehearse_insight_campaign import HISTORY, ORIGIN, checksum
from scripts.insight_review import oracle, review

OUT=HERE.parent/"insight-live-v1"
MANIFEST=OUT/"freeze.sha256"
SLOTS=json.loads((HERE/"wire.json").read_text())["results"]
CASES=json.loads((HERE/"proposal.json").read_text())["cases"]


def verify_assets():
    for manifest in (MANIFEST,HERE/"shadow.sha256"):
        for line in manifest.read_text().splitlines():
            expected,path=line.split()
            verify(sha256(Path(path).read_bytes()).hexdigest()==expected)
    verify(rehearse()["results"]==SLOTS and len(SLOTS)==54)


def material(slot):
    records=sample(CASES[slot["case"]])
    task=slot["task"]
    token=sha256(f"{slot['repetition']-1}/{slot['case']}/{task}".encode()).hexdigest()
    raw=request_body(records,task,token)
    verify(len(raw)<=3000 and sha256(raw).hexdigest()==slot["request_sha256"])
    return raw,contract(records,task,token)


def send(raw,key):
    conn=HTTPSConnection("api.deepseek.com",timeout=10)
    try:
        conn.request("POST","/chat/completions",raw,headers={
            "Content-Type":"application/json","Authorization":"Bearer "+key})
        response=conn.getresponse()
        if response.status!=200:
            raise RuntimeError("http_"+str(response.status))
        return response.read(16385)
    finally:
        conn.close()


def append(stream,previous,event):
    record=dict(event,previous=previous)
    record["sha"]=checksum(record)
    stream.write(json.dumps(record,sort_keys=True,ensure_ascii=False)+"\n")
    stream.flush()
    os.fsync(stream.fileno())
    return record["sha"]


def execute(path,transport,mode):
    with HISTORY.open("rb") as old:
        fcntl.flock(old,fcntl.LOCK_EX|fcntl.LOCK_NB)
        history=old.read()
        verify(sha256(history).hexdigest()==ORIGIN)
        verify(json.loads(history.splitlines()[-1])["total_reserved_microusd"]==215000)
        with path.open("x",encoding="utf8") as out:
            prev=append(out,ORIGIN,dict(state="initialized",mode=mode,carry=215000,
                cap=377000,manifest=sha256(MANIFEST.read_bytes()).hexdigest()))
            directory=os.open(path.parent,os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
            for i,slot in enumerate(SLOTS,1):
                body,expected=material(slot)
                total=215000+i*3000
                verify(i<=54 and total<=377000 and sha256(HISTORY.read_bytes()).hexdigest()==ORIGIN)
                prev=append(out,prev,dict(index=i,state="unknown",reserved=total,slot=slot))
                start=time.monotonic()
                info={}
                try:
                    raw=transport(body)
                    duration=time.monotonic()-start
                    info.update(seconds=round(duration,5),response_sha=sha256(raw).hexdigest())
                    verify(len(raw)<=16384)
                    envelope=json.loads(raw,object_pairs_hook=unique)
                    usage=envelope["usage"]
                    info["tokens"]=[usage["prompt_tokens"],usage["completion_tokens"]]
                    info["identity"]=sha256(str(envelope.get("id","")).encode()).hexdigest()
                    info["model"]=envelope["model"]
                    msg=envelope["choices"][0]["message"]
                    if "reasoning_content" in msg and msg["reasoning_content"] in (None,""):
                        del msg["reasoning_content"]
                    verify(duration<=10)
                    result=decode(json.dumps(envelope).encode(),expected)
                    draft=result["draft"]
                    verdict=review(slot,draft)
                    info.update(draft=draft,verdict=verdict)
                except Exception as exc:
                    error=str(exc) if type(exc) is RuntimeError and str(exc).startswith("http_") else type(exc).__name__
                    append(out,prev,dict(index=i,state="stopped",error=error,**info))
                    print("STOP",i,error,flush=True)
                    return False
                prev=append(out,prev,dict(index=i,state="passed",**info))
                print(mode,i,verdict,info["tokens"],flush=True)
    return True


def audit(path):
    rows=[json.loads(line,object_pairs_hook=unique) for line in path.read_text().splitlines()]
    prev=ORIGIN
    for row in rows:
        signature=row.pop("sha")
        verify(row["previous"]==prev and checksum(row)==signature)
        prev=signature
    header=rows.pop(0)
    verify(header["carry"]==215000 and header["cap"]==377000 and
           header["manifest"]==sha256(MANIFEST.read_bytes()).hexdigest())
    passed=contrast=cost=unknown=0
    times=[]
    for i,row in enumerate(rows[::2],1):
        slot=SLOTS[i-1]
        verify(row["state"]=="unknown" and row["index"]==i and row["slot"]==slot
               and row["reserved"]==215000+i*3000<=377000)
        if len(rows)<2*i:
            unknown+=1
            break
        reply=rows[2*i-1]
        verify(reply["index"]==i)
        if "tokens" in reply:
            a,b=reply["tokens"]
            cost+=3*a+12*b
        else:
            unknown+=1
        if reply["state"]=="stopped":
            verify(len(rows)==2*i)
            break
        verify(reply["state"]=="passed" and reply["model"]=="deepseek-flash"
               and review(slot,reply["draft"])==reply["verdict"])
        passed+=1
        contrast+=reply["verdict"]=="contrast"
        times.append(reply["seconds"])
    n=(len(rows)+1)//2
    return dict(mode=header["mode"],passed=passed,calls=n,unrun=54-n,unknown_usage=unknown,
                reserved_micro_usd=215000+n*3000,known_peak_usd=cost/10000000,
                same=passed-contrast,contrast=contrast,seconds=times)


def git(*args):
    return subprocess.check_output(["git",*args],text=True).strip()


def main():
    verify_assets()
    if sys.argv[1:]==["--mock"]:
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"mock"
            slots=iter(SLOTS)
            def mock(raw):
                draft=oracle(next(slots))
                if draft["relation"]=="lower":
                    draft["lead"]="contrast"
                return json.dumps(dict(model="deepseek-flash",choices=[dict(finish_reason="stop",
                    message=dict(role="assistant",content=json.dumps(draft)))],
                    usage=dict(prompt_tokens=6000,completion_tokens=800,total_tokens=6800))).encode()
            verify(execute(path,mock,"mock"))
            print(json.dumps(audit(path)))
        return
    verify(sys.argv[1:]==["--authorized-05e-54-377000"])
    verify(git("status","--porcelain")=="" and git("branch","--show-current")=="codex/pv2-05e-live")
    verify(git("rev-parse","HEAD")==git("rev-parse","origin/codex/pv2-05e-live"))
    verify(not git("log","--all","--format=%H","--",str(OUT/"live.jsonl")))
    key=dotenv_values(".env",interpolate=False).get("DEEPSEEK_API_KEY")
    verify(bool(key) and key.startswith("sk-") and key.isascii() and not any(c.isspace() for c in key))
    common=Path(git("rev-parse","--git-common-dir")).resolve()
    path=common/"eac-05e-live-377000.jsonl"
    verify(not (OUT/"live.jsonl").exists())
    ok=execute(path,lambda raw:send(raw,key),"live")
    print(json.dumps(audit(path)))
    with (OUT/"live.jsonl").open("xb") as evidence:
        evidence.write(path.read_bytes())
    if not ok:
        raise SystemExit(1)


if __name__=="__main__":
    main()
