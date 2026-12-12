"""Phrase lists for the pre-send spam checklist.

BLOCK  = classic spam / scam wording: the email is NOT sent while any of these appear.
WARN   = wording that is fine in moderation but raises spam-filter scores: shown as a warning."""

BLOCK_PHRASES = [
    "free money", "act now", "click here now", "100% free", "risk-free", "risk free",
    "you have won", "you've won", "you are a winner", "claim your prize", "make money fast",
    "earn money fast", "get rich", "double your income", "no credit check", "cash bonus",
    "guaranteed income", "dear friend", "this is not spam", "not a scam", "viagra", "cialis",
    "online casino", "lottery winner", "crypto giveaway", "bitcoin investment", "wire transfer",
    "urgent response needed", "final notice", "your account has been suspended",
    "verify your account", "confirm your password", "hot singles", "miracle cure",
    "lose weight fast", "lowest price guaranteed", "once in a lifetime", "winner",
    "100% guaranteed", "no obligation", "increase your sales", "work from home",
]

WARN_PHRASES = [
    "free", "guarantee", "guaranteed", "limited time", "urgent", "click here", "buy now",
    "special offer", "exclusive deal", "act fast", "don't miss", "last chance", "hurry",
    "apply now", "order now", "cheap", "discount", "bonus", "earn", "income", "congratulations",
    "amazing", "incredible", "sale", "offer expires", "promotion", "no cost", "bargain",
    "save big", "% off", "best price", "cash", "credit", "investment", "profit", "deal",
    "instant", "unbelievable", "what are you waiting for", "call now", "open immediately",
]

URL_SHORTENERS = {
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly", "rebrand.ly",
    "cutt.ly", "shorturl.at", "tiny.cc", "rb.gy", "lnkd.in", "t.ly",
}
