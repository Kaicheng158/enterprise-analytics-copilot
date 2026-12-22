"""MVP-1222. One reservation chain across both trials. No live CLI or retries."""
from contextlib import contextmanager, ExitStack
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path

from backend.synthesis.response_review import strict
from scripts.run_decision_trials import HISTORY, OLD, PUBLIC, NAME, append, checksum, digest, git, persist, sync, verify

GATE = Path("eval/evidence/table-business/mvp1222-gate.json")
CARRY, PRICE, CEILING = 245000, 5000, 6245000
NAMESPACE = "eac-mvp-1222-6245000"
LIMITS = {"semantic":(112,1), "once":(48,2), "dynamic":(48,4)}
MODEL = "deepseek-flash"

# No real request can be enabled by a local flag or an arbitrary release file.
# Independent release must pin the aggregate evidence AND the synthetic-only
# input manifest. An empty pin is deliberately non-runnable.
RELEASE_SHA256 = None


class Halt(RuntimeError):
    pass


def require(ok):
    if not ok:
        raise Halt("campaign_closed")


def history():
    previous = verify(PUBLIC)
    common = Path(git("rev-parse","--git-common-dir")).resolve()
    require(previous["mode"]=="live" and previous["reserved"]==CARRY)
    require(digest(common/"eac-05e-live-377000.jsonl")==digest(OLD))
    require(digest(common/NAME/"events.jsonl")==digest(PUBLIC))
    return common


def valid(slot):
    arm,repeat,item,part = slot
    require(arm in LIMITS and all(type(i) is int for i in (repeat,item,part)))
    count,parts = LIMITS[arm]
    require(0<=repeat<3 and 0<=item<count and 0<=part<parts)


def encode(system,context):
    raw = json.dumps(dict(model=MODEL,thinking={"type":"disabled"},max_tokens=1536,
                          response_format={"type":"json_object"},stream=False,
                          messages=[dict(role="system",content=system),
                                    dict(role="user",content=json.dumps(context,ensure_ascii=False))]),
                     ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    # Conservative UTF-8 envelope plus room for message wrappers.
    require(len(raw)<=7400)
    return raw


def response(raw):
    require(type(raw) is bytes and len(raw)<=16384)
    obj = strict(raw,"response")
    require(obj["model"]==MODEL and len(obj["choices"])==1)
    c = obj["choices"][0]
    m = c["message"]
    require(c["finish_reason"]=="stop" and m["role"]=="assistant" and
            set(m)<={"role","content","reasoning_content"} and not m.get("reasoning_content"))
    usage = obj["usage"]
    a,b,c = (usage[k] for k in ("prompt_tokens","completion_tokens","total_tokens"))
    require(type(a) is type(b) is type(c) is int and 0<a<=8000 and 0<b<=1536 and a+b==c)
    require(3*a+12*b<=10*PRICE)
    require(isinstance(m["content"],str))
    answer = strict(m["content"],"draft")
    require(type(answer) is dict)
    return answer,[a,b]


class Campaign:
    def __init__(self,folder,out,transport,mode,manifest):
        self.folder,self.out,self.transport = folder,out,transport
        self.open = True
        self.seen = set()
        self.prev = append(out,digest(PUBLIC),dict(mode=mode,manifest=manifest,gate=digest(GATE),
                                                   state="init",carry=CARRY,cap=CEILING))
        sync(folder)

    def call(self,slot,system,context,judge):
        require(self.open)
        self.open = False
        valid(slot)
        arm,repeat,item,part = slot
        require(slot not in self.seen and (not part or (*slot[:3],part-1) in self.seen))
        body = encode(system,context)
        n = len(self.seen)+1
        total = CARRY+n*PRICE
        require(n<=1200 and total<=CEILING)
        self.prev = append(self.out,self.prev,dict(state="unknown",slot=slot,index=n,
                           reserved=total,request=sha256(body).hexdigest()))
        self.seen.add(slot)
        # Interruptions leave a durable unknown, including after the response
        # arrives but before client validation finishes.
        try:
            raw = self.transport(body)
            require(type(raw) is bytes)
            persist(self.folder/("response-%04d"%n),raw)
            value,usage = response(raw)
            require(judge(value) is True)
        except Exception:
            self.prev = append(self.out,self.prev,dict(state="stopped",index=n))
            raise Halt("review_required") from None
        self.prev = append(self.out,self.prev,dict(state="passed",index=n,usage=usage,
                           response=sha256(raw).hexdigest()))
        self.open = True
        return value


def audit(folder):
    previous = digest(PUBLIC)
    slots = set()
    state = None
    for i,line in enumerate((folder/"events.jsonl").read_bytes().splitlines()):
        event = strict(line,"event")
        sig = event.pop("sha")
        require(event["previous"]==previous and sig==checksum(event))
        previous = sig
        if i==0:
            require(event["state"]=="init" and event["carry"]==CARRY and
                    event["cap"]==CEILING and event["gate"]==digest(GATE))
        elif i%2:
            require(state in ("init","passed") and event["state"]=="unknown")
            slot = tuple(event["slot"])
            valid(slot)
            require(slot not in slots and (slot[3]==0 or (*slot[:3],slot[3]-1) in slots))
            slots.add(slot)
            require(event["index"]==len(slots) and event["reserved"]==CARRY+PRICE*len(slots)<=CEILING)
        else:
            require(state=="unknown" and event["index"]==len(slots) and event["state"] in ("passed","stopped"))
            if event["state"]=="passed":
                raw = (folder/("response-%04d"%len(slots))).read_bytes()
                require(sha256(raw).hexdigest()==event["response"] and response(raw)[1]==event["usage"])
        state = event["state"]
    require(state)
    if (folder/"semantic-stop").exists():
        state = "stopped"
    elif state!="stopped" and (folder/"pending-review").exists():
        state = "unknown"
    return len(slots),CARRY+PRICE*len(slots),state


@contextmanager
def locked(folder,transport,mode,manifest,paths):
    require(mode=="mock" or (mode=="live" and RELEASE_SHA256 and manifest==RELEASE_SHA256))
    with ExitStack() as cleanup:
        for path in paths:
            lock = cleanup.enter_context(path.open("rb"))
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        folder.mkdir(mode=0o700)
        sync(folder.parent)
        with (folder/"events.jsonl").open("x") as out:
            trial = Campaign(folder,out,transport,mode,manifest)
            try:
                yield trial
            finally:
                trial.open = False


@contextmanager
def synthetic_live(release):
    """Require a sealed, independently cleared batch before even loading credentials."""
    require(RELEASE_SHA256 and digest(release)==RELEASE_SHA256)
    evidence = strict(release.read_bytes(),"release")
    require(evidence["synthetic_only"] is True and evidence["passed"] is True and
            evidence["gate"]==digest(GATE) and evidence["model"]==MODEL)
    require(not git("status","--porcelain") and git("branch","--show-current")=="codex/decision-live-v2"
            and git("rev-parse","HEAD")==git("rev-parse","origin/codex/decision-live-v2"))
    common = history()
    from scripts.run_insight_live import send
    from dotenv import dotenv_values
    key = dotenv_values(".env",interpolate=False).get("DEEPSEEK_API_KEY")
    require(key and key.startswith("sk-") and key.isascii() and key.isprintable())

    def transport(body):
        require(sha256(body).hexdigest() in evidence["authorized_requests"])
        return send(body,key)
    with locked(common/NAMESPACE,transport,"live",RELEASE_SHA256,
                [HISTORY,OLD,PUBLIC,common/"eac-05e-live-377000.jsonl",common/NAME/"events.jsonl"]) as trial:
        require(history()==common)
        yield trial
