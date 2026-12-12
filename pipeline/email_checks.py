"""Address-quality checks. Bad addresses = bounces = the fastest way to land in spam."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

# Any domain extension is accepted (.com, .in, .co.in, .solutions, punycode such as .xn--p1ai ...).
# Whether the domain can really receive mail is decided by the MX check, not by its extension.
EMAIL_RE = re.compile(r"^[a-z0-9._%+'\-]+@[a-z0-9\-]+(\.[a-z0-9\-]+)*\.([a-z]{2,}|xn--[a-z0-9\-]{2,})$")

# Only unattended / system mailboxes. Business mailboxes such as info@, admin@ and support@ are allowed.
ROLE_PREFIXES = {
    "noreply", "no-reply", "donotreply",
    "do-not-reply", "webmaster", "postmaster", "hostmaster", "abuse", "spam", "root",
    "mailer-daemon", "bounce", "bounces", "unsubscribe", "security", "noc",
}

DISPOSABLE_DOMAINS = {
    "mailinator.com", "guerrillamail.com", "10minutemail.com", "tempmail.com", "temp-mail.org",
    "yopmail.com", "trashmail.com", "getnada.com", "sharklasers.com", "dispostable.com",
    "throwawaymail.com", "maildrop.cc", "fakeinbox.com", "mintemail.com", "mohmal.com",
}

TYPO_DOMAINS = {
    "gmial.com", "gmal.com", "gmai.com", "gamil.com", "gmail.con", "gmail.co", "gmail.cm",
    "gnail.com", "gmail.comm", "yaho.com", "yahooo.com", "yahoo.con", "yhoo.com",
    "hotmial.com", "hotmal.com", "hotmail.con", "outlok.com", "outlook.con", "iclod.com",
    "icloud.con",
}


def check_email(email: str) -> str | None:
    """Offline checks. Returns the reason to reject, or None if the address looks fine."""
    e = (email or "").strip().lower()
    if len(e) > 254 or not EMAIL_RE.match(e):
        return "invalid format"
    local, domain = e.rsplit("@", 1)
    if len(local) > 64 or ".." in local or local.startswith(".") or local.endswith("."):
        return "invalid format"
    if local in ROLE_PREFIXES:
        return "role-based address"
    if domain in DISPOSABLE_DOMAINS:
        return "disposable email domain"
    if domain in TYPO_DOMAINS:
        return "likely typo in domain"
    return None


def domain_has_mail_servers(domain: str) -> bool | None:
    """True = can receive mail, False = definitely cannot, None = couldn't tell (keep the address)."""
    try:
        import dns.exception
        import dns.resolver
    except Exception:
        return None
    resolver = dns.resolver.Resolver()
    resolver.lifetime = 4
    resolver.timeout = 4
    try:
        resolver.resolve(domain, "MX")
        return True
    except dns.resolver.NXDOMAIN:
        return False
    except dns.resolver.NoAnswer:
        try:  # no MX record: mail falls back to the A record
            resolver.resolve(domain, "A")
            return True
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            return False
        except Exception:
            return None
    except Exception:
        return None


def check_domains(domains: set[str]) -> dict[str, bool | None]:
    if not domains:
        return {}
    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(domain_has_mail_servers, sorted(domains)))
    return dict(zip(sorted(domains), results))


EMPTY_VALUES = {"nan", "", "none", "nat", "null", "n/a", "na"}
TITLES = {"dr", "dr.", "mr", "mr.", "mrs", "mrs.", "ms", "ms.", "prof", "prof.", "sir", "shri", "smt"}


def clean_name(value) -> str:
    """Turns spreadsheet junk into a safe display name ('' if there's nothing usable)."""
    s = "" if value is None else str(value)
    s = re.sub(r"[<>{}\[\]\\|]", "", s)
    s = " ".join(s.split())
    if s.lower() in EMPTY_VALUES or "@" in s or re.fullmatch(r"[\d\W]+", s or "x"):
        return ""
    s = " ".join(w.capitalize() if (w.isupper() or w.islower()) else w for w in s.split())
    return s[:60]
