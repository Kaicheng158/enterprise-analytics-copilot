"""Offline review boundary. Never interpolate provider bytes into diagnostics."""
from hashlib import sha256
import json
import os
from pathlib import Path
from .grounded import unique, digest
from .insight import decode


class ReviewError(ValueError):
    def __init__(self,stage,field):
        self.stage,self.field=stage,field
        super().__init__(stage+"."+field)


def check(ok,stage,field):
    if not ok:
        raise ReviewError(stage,field)


def strict(raw,stage):
    try:
        return json.loads(raw,object_pairs_hook=unique,parse_constant=reject)
    except (ValueError,RecursionError,TypeError):
        raise ReviewError(stage,"json") from None


def reject(_):
    raise ValueError()


def inspect_envelope(raw):
    check(isinstance(raw,bytes) and 0<len(raw)<=16384,"transport","size")
    data=strict(raw,"envelope")
    check(type(data) is dict and data.get("model")=="deepseek-flash","envelope","model")
    choices=data.get("choices")
    check(type(choices) is list and len(choices)==1 and type(choices[0]) is dict,
          "envelope","choices")
    choice=choices[0]
    check(choice.get("finish_reason")=="stop","envelope","finish")
    msg=choice.get("message")
    check(type(msg) is dict and msg.get("role")=="assistant","message","role")
    if msg.get("reasoning_content") in (None,""):
        msg.pop("reasoning_content",None)
    check(set(msg)=={"role","content"},"message","keys")
    usage=data.get("usage")
    check(type(usage) is dict,"envelope","usage")
    a,b,c=[usage.get(k) for k in ("prompt_tokens","completion_tokens","total_tokens")]
    check(type(a) is type(b) is type(c) is int and 0<a<=6000 and 0<b<=800 and a+b==c,
          "envelope","usage")
    check(type(msg["content"]) is str and bool(msg["content"].strip()),"message","content")
    draft=strict(msg["content"],"draft")
    check(type(draft) is dict,"draft","type")
    return data,draft


def diagnose_v1(raw,expected):
    data,draft=inspect_envelope(raw)
    for field in ("token","format","gap","relation","citations","lead"):
        allowed=[expected[field]]
        if field=="lead" and expected["relation"]=="lower":
            allowed.append("contrast")
        check(draft.get(field) in allowed,"draft",field)
    check(set(draft)==set(expected),"draft","extra")
    return decode(json.dumps(data).encode(),expected)


def record_once(directory,request_bytes,raw,expected):
    """Directory owned by caller. Commit bounded synthetic response before parsing."""
    root=Path(directory)
    key=sha256(request_bytes).hexdigest()
    path=root/key
    path.mkdir(mode=0o700)
    def write(name,blob):
        with (path/name).open("xb") as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
    write("response.bin",raw[:16385])
    event=dict(request=key,response=sha256(raw).hexdigest(),contract=digest(expected),
               size=len(raw),stage="unknown",field="unknown")
    try:
        result=diagnose_v1(raw,expected)
        event.update(stage="passed",field="none")
        return result
    except ReviewError as exc:
        event.update(stage=exc.stage,field=exc.field)
        raise
    finally:
        write("diagnostic.json",json.dumps(event,sort_keys=True).encode())
