"""Synthetic only. No provider transport, keys, live permission or network."""
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

from scripts.preflight_regional_insight import HERE, ROOT, rehearse, verify

HISTORY = ROOT/"dynamic-acceptance-budget-20261213.jsonl"
ORIGIN = "b0c3095215dcdc2c79881cdc6ac3de13ef01aa97e7b73531f5fed4066772a1f6"


def checksum(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(",",":")).encode()).hexdigest()


class ShadowLedger:
    """Exercise crash boundaries in a private rehearsal directory."""
    def __init__(self, path, schedule):
        self.path=Path(path)
        self.schedule=schedule
        self.header=dict(mode="rehearsal-only",carry=215000,cap=377000,history=ORIGIN,
                         schedule=checksum(schedule),plan=sha256((HERE/"proposal.json").read_bytes()).hexdigest())

    @staticmethod
    def write(stream,event):
        stream.seek(0,2)
        stream.write(json.dumps(event,sort_keys=True)+"\n")
        stream.flush()
        os.fsync(stream.fileno())

    def create(self):
        with self.path.open("x") as stream:
            self.write(stream,self.header)

    def advance(self, index, request_sha, *, result=None):
        verify(type(index) is int and 0<=index<len(self.schedule))
        verify(self.schedule[index]["request_sha256"]==request_sha)
        with self.path.open("r+") as stream:
            fcntl.flock(stream,fcntl.LOCK_EX)
            verify(sha256(HISTORY.read_bytes()).hexdigest()==ORIGIN)
            header,*events=[json.loads(line) for line in stream]
            verify(header==self.header)
            previous=checksum(header)
            for seq,event in enumerate(events):
                slot=seq//2
                verify(event["previous"]==previous and event["index"]==slot
                       and event["request"]==self.schedule[slot]["request_sha256"]
                       and event["reserved"]==header["carry"]+(slot+1)*3000
                       and event["state"]==("unknown" if seq%2==0 else "verified")
                       and event["sha"]==checksum({k:v for k,v in event.items() if k!="sha"}))
                previous=event["sha"]
            if result is None and len(events)%2:
                raise RuntimeError("unknown_requires_manual_review")
            verify(len(events)==2*index+int(result is not None))
            amount=header["carry"]+(index+1)*3000
            verify(amount<=header["cap"])
            event=dict(previous=previous,index=index,request=request_sha,reserved=amount,state="unknown")
            if result is not None:
                verify(result==dict(status="wire_rehearsed",request=request_sha))
                event.update(state="verified",proof=checksum(result))
            self.write(stream,dict(event,sha=checksum(event)))
            return amount


def denied(fn,errors):
    try:
        fn()
    except errors:
        return
    raise AssertionError("negative control accepted")


def main():
    report=rehearse()
    schedule=report["results"]
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/"exercise.jsonl"
        ledger=ShadowLedger(path,schedule)
        ledger.create()
        denied(ledger.create,FileExistsError)
        for i,row in enumerate(schedule):
            key=row["request_sha256"]
            ledger.advance(i,key)
            if i==0:
                original=path.read_text()
                damaged=original.replace('"reserved": 218000','"reserved": 0',1)
                verify(original!=damaged)
                path.write_text(damaged)
                denied(lambda:ledger.advance(i,key,result=dict(status="wire_rehearsed",request=key)),ValueError)
                path.write_text(original)
            restarted=ShadowLedger(path,schedule)
            denied(lambda:restarted.advance(i,key),RuntimeError)
            denied(lambda:restarted.advance(i,"bad"),ValueError)
            amount=restarted.advance(i,key,result=dict(status="wire_rehearsed",request=key))
            denied(lambda:restarted.advance(i,key),ValueError)
        verify(amount==377000)
        denied(lambda:ledger.advance(54,"bad"),ValueError)
    print(json.dumps(dict(mode="mock-only",simulated_total_microusd=amount,
             restart_denials=54,replay_denials=54,mismatch_denials=54,paid_calls=0,
             schedule_sha256=checksum(schedule)),sort_keys=True))


if __name__=="__main__":
    main()
