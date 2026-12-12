"""Checks that your sending domain is properly authenticated (SPF, DKIM, DMARC).

Without these, Gmail/Yahoo/Outlook send you to spam no matter how good the email is."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

CACHE_PATH = Path(__file__).parent.parent / "data" / "dns_status.json"
DKIM_SELECTORS = ["brevo1", "brevo2", "mail", "default", "sib"]


def _resolver():
    import dns.resolver

    r = dns.resolver.Resolver()
    r.lifetime = 5
    r.timeout = 5
    return r


def _lookup(name: str, rtype: str) -> list[str] | None:
    """[] = record doesn't exist, None = couldn't look it up, otherwise the record texts."""
    try:
        import dns.resolver
    except Exception:
        return None
    try:
        answers = _resolver().resolve(name, rtype)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except Exception:
        return None
    out = []
    for r in answers:
        if rtype == "TXT":
            out.append("".join(s.decode("utf-8", "ignore") if isinstance(s, bytes) else s for s in r.strings))
        else:
            out.append(str(r))
    return out


def check_domain(domain: str) -> dict:
    res = {"domain": domain, "checked_at": datetime.now(timezone.utc).isoformat(), "time": time.time()}
    if not domain:
        for k in ("spf", "dkim", "dmarc"):
            res[k] = {"status": "unknown", "detail": "FROM_EMAIL is not set."}
        return res

    # SPF
    txts = _lookup(domain, "TXT")
    if txts is None:
        res["spf"] = {"status": "unknown", "detail": "Couldn't look up DNS (offline, or dnspython isn't installed)."}
    else:
        spf = [t for t in txts if t.lower().startswith("v=spf1")]
        if not spf:
            res["spf"] = {"status": "missing", "detail": "No SPF record. Add the SPF TXT record Brevo shows for your domain."}
        elif len(spf) > 1:
            res["spf"] = {"status": "warn", "detail": "More than one SPF record — that is invalid. Merge them into one."}
        elif "brevo" in spf[0].lower() or "sendinblue" in spf[0].lower():
            res["spf"] = {"status": "ok", "detail": "SPF present and includes Brevo."}
        else:
            res["spf"] = {"status": "warn", "detail": "SPF exists but doesn't include Brevo (include:spf.brevo.com)."}

    # DKIM
    found = None
    lookup_failed = False
    for sel in DKIM_SELECTORS:
        for rtype in ("CNAME", "TXT"):
            r = _lookup(f"{sel}._domainkey.{domain}", rtype)
            if r is None:
                lookup_failed = True
            elif r:
                found = sel
                break
        if found:
            break
    if found:
        res["dkim"] = {"status": "ok", "detail": f"DKIM record found (selector “{found}”)."}
    elif lookup_failed:
        res["dkim"] = {"status": "unknown", "detail": "Couldn't look up DNS."}
    else:
        res["dkim"] = {
            "status": "missing",
            "detail": "No DKIM record found. In Brevo open Senders, Domains & Dedicated IPs → Domains and authenticate your domain.",
        }

    # DMARC
    d = _lookup(f"_dmarc.{domain}", "TXT")
    if d is None:
        res["dmarc"] = {"status": "unknown", "detail": "Couldn't look up DNS."}
    else:
        rec = [t for t in d if t.lower().startswith("v=dmarc1")]
        if not rec:
            res["dmarc"] = {"status": "missing", "detail": f"No DMARC record. Add a TXT record at _dmarc.{domain}: v=DMARC1; p=none; rua=mailto:you@{domain}"}
        else:
            policy = next((p.split("=", 1)[1].strip() for p in rec[0].replace(" ", "").split(";") if p.lower().startswith("p=")), "none")
            res["dmarc"] = {"status": "ok", "detail": f"DMARC present (policy: {policy})."}
    return res


def blockers(res: dict) -> list[str]:
    """Only DEFINITE gaps block sending (a failed lookup never does)."""
    out = []
    if res.get("spf", {}).get("status") == "missing":
        out.append("SPF record is missing for your sending domain.")
    if res.get("dmarc", {}).get("status") == "missing":
        out.append("DMARC record is missing for your sending domain.")
    return out


def cached(max_age_hours: float = 24) -> dict | None:
    try:
        res = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        if time.time() - res.get("time", 0) < max_age_hours * 3600:
            return res
    except Exception:
        pass
    return None


def cached_or_run(domain: str, max_age_hours: float = 24, force: bool = False) -> dict:
    if not force:
        c = cached(max_age_hours)
        if c and c.get("domain") == domain:
            return c
    res = check_domain(domain)
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(res), encoding="utf-8")
    return res


if __name__ == "__main__":
    from shared import config

    r = check_domain(config.from_domain())
    for k in ("spf", "dkim", "dmarc"):
        print(f"{k.upper():6} {r[k]['status']:8} {r[k]['detail']}")
