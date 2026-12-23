"""Allowlisted SDK accounting. No messages, provider URLs or credentials are exported."""
import math
import os
from urllib.parse import urlsplit


class BudgetReached(Exception):
    pass


# SDK_LOCK serializes all model calls. A batch budget spans audits in this process.
_spent = 0.0
_unpriced = False


def settings():
    def value(key, default=""):
        return os.getenv("BENCHTRUST_"+key, default).strip()

    url = urlsplit(value("API_BASE"))
    local = url.hostname in {"localhost","127.0.0.1","::1"}
    if (not url.hostname or url.username or url.password or url.query or url.fragment
            or not (url.scheme=="https" or local and url.scheme=="http")
            or not value("API_KEY") or not value("MODEL")):
        raise ValueError("检查模型名称、密钥及 HTTPS 地址，本机模拟接口可用 HTTP。")
    try:
        tokens = int(value("MAX_TOKENS","1024"))
        calls = int(value("MAX_CALLS","7"))
        limit = float(value("USD_LIMIT","0"))
        batch = float(value("SESSION_USD_LIMIT","0"))
        rates = [float(x) for x in value("USD_PER_MILLION").split(",")] if value("USD_PER_MILLION") else []
    except ValueError:
        raise ValueError("请检查模型预算和费率数字。") from None
    thinking = value("THINKING","default")
    if (not 1<=calls<=7 or not 1<=tokens<=8192 or thinking not in ("default","enabled","disabled")
            or len(rates) not in (0,3) or any(not math.isfinite(x) or x<0 or x>1e9 for x in [limit,batch,*rates])
            or (limit or batch) and (not rates or not any(rates))):
        raise ValueError("模型请求上限、思考模式或费率无效。")
    return dict(max_tokens=tokens, max_calls=calls, thinking=thinking, usd_limit=limit, session_limit=batch, rates=rates)


def before(stats):
    config = stats["limits"]
    if config.get("session_limit") and (_unpriced or _spent>=config["session_limit"]):
        raise BudgetReached("session")
    if stats.get("unknown_requests") and config["rates"]:
        raise BudgetReached("unknown usage")
    if stats["requests"]>=config["max_calls"]:
        raise BudgetReached()
    if stats["requests"] and config.get("session_limit"):
        if stats.get("estimated_usd") is None or _spent+stats["estimated_usd"]>=config["session_limit"]:
            raise BudgetReached("session")
    if stats["requests"] and config["usd_limit"]:
        if stats.get("estimated_usd") is None or stats["estimated_usd"]>=config["usd_limit"]:
            raise BudgetReached()
    stats["requests"]+=1
    stats["estimated_usd"]=None
    stats["usage_complete"]=False


def record(stats, message, elapsed):
    usage = getattr(message,"usage_metadata",None)
    if usage is None and isinstance(message,BaseException):
        # Only accept structured counters. Never persist exception text or response bodies.
        raw=getattr(message,"usage",None)
        if isinstance(raw,dict):
            from types import SimpleNamespace
            if all(type(raw.get(k)) is int for k in ("prompt_tokens","completion_tokens")):
                def count(k):
                    v=raw.get(k)
                    return v if type(v) is int and v>=0 else None
                usage=SimpleNamespace(input_tokens=raw["prompt_tokens"],output_tokens=raw["completion_tokens"],
                    cache_read_tokens=count("prompt_cache_hit_tokens"),cache_miss_tokens=count("prompt_cache_miss_tokens"),
                    reasoning_tokens=count("reasoning_tokens"))
    row = dict(ms=round(elapsed,2), tools=len(getattr(message,"tool_calls",None) or []))
    reason=getattr(message,"finish_reason",None)
    if reason in ("stop","tool_calls","length","content_filter"):
        row["finish_reason"]=reason
    rows = stats.setdefault("steps",[])
    row.update(stage=stats.get("phase","decision"),request=stats["requests"],known_usd=None)
    if isinstance(message,BaseException):
        row.update(failed=True,error_type=type(message).__name__)
    rows.append(row)
    stats.setdefault("known_usd",0.0)
    stats["unknown_requests"]=stats["requests"]-sum(r.get("known_usd") is not None for r in rows)
    if usage is None:
        return
    prompt, output = usage.input_tokens, usage.output_tokens
    hit = getattr(usage,"cache_read_tokens",None)
    miss = getattr(usage,"cache_miss_tokens",None)
    if hit is None and miss is not None:
        hit = prompt-miss
    if hit is not None and (not 0<=hit<=prompt or miss is not None and hit+miss!=prompt):
        hit = None
    if min(prompt,output)<0 or not prompt+output:
        return
    row.update(prompt_tokens=prompt,completion_tokens=output,cache_hit=hit,
               cache_miss=prompt-hit if hit is not None else None,
               reasoning_tokens=getattr(usage,"reasoning_tokens",None))
    stats["usage_complete"]=all("prompt_tokens" in r for r in rows) and len(rows)==stats["requests"]
    for key in ("prompt_tokens","completion_tokens","cache_hit","cache_miss","reasoning_tokens"):
        stats[key]=sum(r[key] for r in rows) if all(r.get(key) is not None for r in rows) else None
    rates = stats["limits"]["rates"]
    if rates:
        cached,uncached,generated=rates
        if hit is not None or cached==uncached:
            amount=(prompt*uncached+(hit or 0)*(cached-uncached)+output*generated)/1e6
            if math.isfinite(amount):
                row["known_usd"]=round(amount,12)
                stats["known_usd"]=round(stats["known_usd"]+amount,12)
                stats["unknown_requests"]-=1
    if rates and stats["usage_complete"]:
        cached, uncached, generated = rates
        if stats["cache_hit"] is not None or cached==uncached:
            cost = (stats["prompt_tokens"]*uncached+(stats["cache_hit"] or 0)*(cached-uncached)
                    +stats["completion_tokens"]*generated)/1e6
            if math.isfinite(cost):
                stats["estimated_usd"]=round(cost,12)


def settle(stats):
    global _spent, _unpriced
    if not stats["requests"]:
        return
    amount=stats.get("estimated_usd")
    if amount is None:
        _spent+=stats.get("known_usd",0)
        _unpriced=True
    else:
        _spent+=amount
    stats["session_known_usd"]=round(_spent,12)
    stats["session_unpriced"]=_unpriced
