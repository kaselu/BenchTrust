"""Same archive and meter for rule, one-shot, one-feedback and bounded model arms."""
import re
from fractions import Fraction
from .board import run_model,links
from .vault import find_tags,SCOPES

def options(b,scope):
    public=b.v.public()
    return sorted(public,key=lambda k:(public[k][0] not in (scope,"all"),public[k][1]!="order",-public[k][2],k))

def fixed(b):
    """Metadata-only selection. Never adapt this ordering to observed text."""
    order=options(b,b.scope)
    heads=sorted(b.heads(b.scope)) if b.scope in SCOPES else sorted(set().union(*(b.heads(s) for s in SCOPES)))
    attachments=[k for k in order if k not in heads and b.v.docs[k]["role"]!="order"]
    seq=heads+attachments+[k for k in order if k not in heads+attachments]
    return seq[:b.v.limit]

def local_rank(b,scope):
    """Local policy uses the same evidence requirements as the submission check."""
    from .authority import assess
    proof=assess(b,scope)
    return [k for k in proof.need if k not in b.v.opened and k not in b.v.absent]

def local(b,scope):
    from .authority import assess
    b.actor="local"
    if scope not in SCOPES:
        b.step("ask",dict(scope="unknown",issue="scope",refs=[]))
        return
    heads=sorted(b.heads(scope))
    if len(heads)>b.v.limit:
        b.step("stop",dict(reason="budget"))
        return
    if heads:b.step("read",dict(prior="unknown",docs=heads,reason="authority"))
    while b.v.left()["documents"] and not b.v.absent:
        candidates=local_rank(b,scope)
        if not candidates:break
        obs=b.step("read",dict(prior="unknown",reason="follow_reference",docs=candidates[:1]))
        if "error" in obs:break
    f=assess(b,scope)
    if f.calculate and all(x in b.v.runs for x in f.calculate) and len(set(f.calculate))==len(f.calculate):
        b.step("compute",dict(prior=f.calculate[-1],reason="test_condition",runs=f.calculate))
        f=assess(b,scope)
    if f.status in ("missing","no_authority","conflict","scope"):
        b.step("ask",dict(scope=scope,issue=f.status,refs=f.refs))
    elif f.status=="supported":
        effect=("condition_met" if f.comparison["met"] else "condition_failed") if f.comparison else "signed"
        b.step("submit",dict(scope=scope,cite=f.cite,run=f.run,effect=effect))
    if not b.answer:b.step("stop",dict(reason="uncertain"))

def control(b):
    if b.mode in ("A","B"):
        if b.mode=="B":
            run_model(b)
            if not b.inferred:return
        local(b,b.inferred if b.inferred in SCOPES else b.scope)
        return
    if b.mode in ("E","F"):
        b.actor="fixed"
        b.step("read",dict(reason="authority",prior="unknown",docs=fixed(b)))
        b.step("compute",dict(reason="test_condition",prior="unknown",runs=sorted(b.v.runs)[:3]))
        b.actor="model"
        run_model(b)
        return
    raise ValueError("Legacy policy does not implement bounded access")

