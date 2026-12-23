"""Separate replayable findings from scheduling metadata and report integrity."""
from copy import deepcopy
import hashlib
import json


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(",",":"),allow_nan=False).encode()).hexdigest()


def stable_digest(report):
    keys=("schema_version","version","params","findings","plan","verdict","first_only",
          "evaluation_scope","needs_confirmation","parent_evidence","revision")
    snapshot=deepcopy({k:report.get(k) for k in keys})
    snapshot["files"]=report["project"]["files"]
    snapshot["archive"]=report["project"]["archive_sha256"]
    snapshot["confirmed_average"]=(report.get("confirmation") or {}).get("average")
    for row in snapshot["findings"]:
        for key in ("id","audit_id","logs"): row.pop(key,None)
    if snapshot.get("verdict"):
        rows=snapshot["verdict"]["inquiry"]["evidence"]
        rows.sort(key=lambda r:(r["path"],r["line"],r["kind"]))
    return digest(snapshot)


def seal(report):
    report["evidence_sha256"]=stable_digest(report)
    report.pop("content_sha256",None)
    report["content_sha256"]=digest(report)
    return report


def link(parent,child):
    if parent["version"]!=child["version"] or parent["evidence_sha256"]!=stable_digest(parent):
        raise ValueError("父报告版本或指纹不匹配。")
    def files(r): return {x["path"]:x["sha256"] for x in r["project"]["files"]}
    before,after=files(parent),files(child)
    old,new=parent["verdict"]["blockers"],child["verdict"]["blockers"]
    child.update(parent_id=parent["audit_id"],parent_evidence=parent["evidence_sha256"],
        revision=dict(changed=sorted(k for k in before.keys()|after.keys() if before.get(k)!=after.get(k)),
        previous_sha256=parent["project"]["archive_sha256"],removed=[x for x in old if x not in new],
        persistent=[x for x in new if x in old],added=[x for x in new if x not in old],
        paired=[next(f for f in r["findings"] if f["rule"]=="ALIGN-01").get("paired") for r in (parent,child)]))
    changed=set(child["revision"]["changed"])
    altered=sorted(k for k in parent["params"] if parent["params"][k]!=child["params"].get(k))
    child["revision"].update(parameters_changed=altered,
        revoked=parent["params"].get("confirmed",[]) if changed else [],
        invalidated=[r["ref"] for r in parent.get("agent_result",{}).get("facts",[])
                     if r["path"] in changed or (r["kind"] in ("trial","recalculation","patch","join","flip","counterexample","group","scope","handover") and (changed or altered))],
        recheck="full")
    return seal(child)
