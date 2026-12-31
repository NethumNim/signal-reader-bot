"""Turns a Telegram message into a trade signal. Rule: if anything is unclear, refuse."""
import re
import unicodedata
from dataclasses import dataclass

ALIASES = [
    (r"XAU\s*/?\s*USD|\bXAU\b|\bGOLD\b", "GOLD"),
    (r"XAG\s*/?\s*USD|\bXAG\b|\bSILVER\b", "SILVER"),
    (r"BTC\s*/?\s*USDT?|\bBTC\b|\bBITCOIN\b", "BTCUSD"),
    (r"ETH\s*/?\s*USDT?|\bETH\b|\bETHEREUM\b", "ETHUSD"),
]
CUR = "USD|EUR|GBP|JPY|CHF|AUD|NZD|CAD"
PAIR = re.compile(rf"\b({CUR})\s*/?\s*({CUR})\b")
NUM = r"\d+(?:\.\d+)?"
SL = r"\b(?:SL|S/L|S\.L\.?|STOP\s*-?\s*LOSS)(?![A-Z])"
TP = r"(?:\bTPS?|\bT/P|\bT\.P\.?|\bTAKE\s*-?\s*PROFITS?|\bTARGETS?)(?![A-Z])"
RESULT = re.compile(r"\b(HIT|REACHED|SECURED|BOOKED|CLOSED|RUNNING|SMASHED|DONE)\b")

SIDE = re.compile(r"\b(?:BUY|SELL|LONG|SHORT)\b")
# Words that mean "not a trade for now". Anywhere in the message:
NOT_NOW = re.compile(r"\b(?:CANCEL\w*|INVALID\w*|IGNORE\w*|EXAMPLE|GET READY|STOPPED OUT|EXIT|WAIT|CLOSE (?:NOW|ALL|IT|THIS))\b"
                     r"|\b(?:DO NOT|DON'?T|NEVER|AVOID)\W+(?:\w+\W+){0,2}(?:BUY|SELL|TAKE|ENTER|OPEN)\b")
# ... and in the same line as buy or sell:
MAYBE = re.compile(r"\b(?:IF|WHEN|ONCE|UNTIL|AFTER|CLOSE|SOON|LATER|TOMORROW|YESTERDAY|POSSIBLE|MAYBE)\b|\?")
# Automatic news about an older signal, known by its first line: what to do with that signal's trades.
# "" = nothing. CANCEL only removes orders that are still waiting; open trades keep their own SL and TP.
NEWS = [(re.compile(p), do) for p, do in (
    (r"CLOSE NOW|DIRECTION CHANGE(?: GUIDE)?", "CLOSE"),
    (r"MOVE SL TO (?:BREAK ?EVEN|ENTRY)", "BREAKEVEN"),
    (r"SIGNAL CANCELL?ED|TARGET \d HIT|ALL TARGETS HIT|STOP LOSS HIT", "CANCEL"),
    (r"ENTRY ACTIVATED|TRADE UPDATE|SIGNAL UPDATED|HEADS UP|RUNNING \d+ PIPS", ""))]
TIP = re.compile(r"\b(?:IF|WHEN|ONCE|AFTER|MOVE|CLOSE|SECURE)\b")      # "Move SL to entry after TP1 hit"


@dataclass
class Signal:
    symbol: str
    side: str            # BUY or SELL
    kind: str            # MARKET, LIMIT, STOP or AUTO
    entry: tuple         # () or (low, high)
    sl: float
    tps: list            # every take profit in the message, nearest first


class Unclear(Exception):
    """Looks like a signal, but cannot be read safely."""


def clean(text):
    t = unicodedata.normalize("NFKC", text or "").upper()
    t = re.sub(r"[\uFE0F\u20E3\u200B-\u200F*_`~]", "", t)
    t = re.sub(r"[\u2010-\u2015\u2212]", "-", t)
    t = re.sub(r"[\u2018\u2019\u02BC]", "'", t)
    t = re.sub(r"\(?\s*\bR\s*[:/]?\s*R\b\s*[:=]?\s*1\s*:\s*\d+(?:\.\d+)?\s*\)?", " ", t)      # TP 3547.81 (RR 1:1.07)
    t = re.sub(r"\([^()\n]*PIPS?[^()\n]*\)", "", t)                 # TP1 4353 (+30 pips)
    t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t)      # 4,350.5 -> 4350.5
    return "\n".join(re.sub(r"[ \t]+", " ", x).strip() for x in t.splitlines())


def news(text):
    """CLOSE, BREAKEVEN, CANCEL or "" for automatic news about an older signal. None if it is something else."""
    first = next((x for x in clean(text).split("\n") if re.search(r"[A-Z\d]", x)), "")
    first = " ".join(re.findall(r"[A-Z\d]+", first))
    do = next((do for pat, do in NEWS if pat.fullmatch(first)), None)
    if do == "CLOSE" and re.search(r"\b(?:HALF|PARTIALS?)\b|\d\s*%", clean(text)):
        return None                             # only a part: not for us
    return do


def find_symbol(t):
    found = {name for pat, name in ALIASES if re.search(pat, t)}
    found |= {a + b for a, b in PAIR.findall(t) if a != b}
    if len(found) > 1:
        raise Unclear("more than one symbol")
    return found.pop() if found else None


def numbers(s):
    if re.search(rf"{NUM}\s*(?:PIPS?|POINTS?|%)", s):
        raise Unclear("levels are given in pips or percent, not prices")
    return [float(x) for x in re.findall(NUM, s)]


def cut_levels(t, label):
    """Collect prices after each label. Returns (prices, text without them)."""
    out, keep, lines, i = [], [], t.split("\n"), 0
    stop = re.compile(rf"{SL}|{TP}|\bENTRY\b|\bBUY\b|\bSELL\b")
    lab = re.compile(label + r"\s*(?:[1-9](?![\d]|\.\d)(?=\s*[^\s\d]*\s*\d|\s*[^\d]*$))?")
    while i < len(lines):
        line = lines[i]
        i += 1
        while (m := lab.search(line)):
            nxt = stop.search(line, m.end())
            end = nxt.start() if nxt else len(line)
            got = numbers(line[m.end():end])
            line = line[:m.start()] + " " + line[end:]
            if not got and not nxt:         # the price is on the next line(s)
                while i < len(lines) and re.fullmatch(rf"[^A-Z\d]*{NUM}[^A-Z\d]*|", lines[i]):
                    got += numbers(lines[i])
                    i += 1
            out += got
        keep.append(line)
    return out, "\n".join(keep)


def parse(text):
    """Signal, or None if this is not a signal. Raises Unclear if in doubt."""
    if news(text) is not None:
        return None
    t = clean(text)
    # advice lines without a price are not part of the signal
    t = "\n".join(x for x in t.split("\n") if not (TIP.search(x) and not SIDE.search(x) and not re.search(r"\d{3}|\d\.\d", x)))
    sides = {"BUY" if s in ("BUY", "LONG") else "SELL"
             for s in re.findall(r"\b(BUY|SELL|LONG|SHORT)\b", t)}
    has_sl, has_tp = re.search(SL, t), re.search(TP, t)
    if not sides:
        return None
    symbol = find_symbol(t)
    if RESULT.search(t):
        if symbol and has_sl and has_tp:
            raise Unclear("it looks like news about an older trade")
        return None
    if not (has_sl or has_tp):
        if symbol:
            raise Unclear("no stop loss or take profit in the message")
        return None
    if len(sides) > 1:
        raise Unclear("both buy and sell in one message")
    if not symbol:
        raise Unclear("no symbol found")
    if not has_sl:
        raise Unclear("no stop loss")
    if NOT_NOW.search(t) or any(SIDE.search(x) and MAYBE.search(x) for x in t.split("\n")):
        raise Unclear("it does not say to trade now")
    side = sides.pop()

    tps, rest = cut_levels(t, TP)
    sls, rest = cut_levels(rest, SL)
    if len(sls) != 1:
        raise Unclear("stop loss is not one clear price")
    if not tps:
        raise Unclear("no take profit price")
    sl = sls[0]

    # Entry: numbers on the line with ENTRY, else on the BUY/SELL line
    for pat, _ in ALIASES:
        rest = re.sub(pat, " ", rest)
    rest = PAIR.sub(" ", rest)
    lines = rest.split("\n")
    entry = []
    for key in (r"\bENTRY\b|\bENTER\b|\bZONE\b|@", r"\b(?:BUY|SELL|LONG|SHORT)\b"):
        for n, line in enumerate(lines):
            if re.search(key, line):
                entry = re.findall(NUM, line)
                if not entry and n + 1 < len(lines) and re.fullmatch(
                        rf"[^A-Z\d]*{NUM}(?:\s*[-/]\s*{NUM})?[^A-Z\d]*", lines[n + 1]):
                    entry = re.findall(NUM, lines[n + 1])
            if entry:
                break
        if entry:
            break
    if len(entry) > 2:
        raise Unclear("entry price is not clear")
    if len(entry) == 2:
        a, b = entry
        whole = a.split(".")[0]
        if "." not in b and len(b) < len(whole):         # 4350-48 means 4350-4348
            b = whole[:-len(b)] + b
        entry = [a, b]
    entry = tuple(sorted(float(x) for x in entry))
    if len(entry) == 1:
        entry *= 2

    kind = "AUTO"
    if re.search(r"\b(BUY|SELL)\s*-?\s*LIMIT\b", t):
        kind = "LIMIT"
    elif re.search(r"\b(BUY|SELL)\s*-?\s*STOP\b(?!\s*-?\s*LOSS)", t):
        kind = "STOP"
    elif not entry:
        kind = "MARKET"
    if kind in ("LIMIT", "STOP") and not entry:
        raise Unclear("pending order without an entry price")

    sign = 1 if side == "BUY" else -1
    if [x * sign for x in tps] != sorted({x * sign for x in tps}):
        raise Unclear("take profits are not in order")
    if (tps[0] - sl) * sign <= 0:
        raise Unclear("stop loss is on the wrong side")
    if entry:
        worst, best = (entry[1], entry[0]) if side == "BUY" else entry
        if (best - sl) * sign <= 0 or (tps[0] - worst) * sign <= 0:
            raise Unclear("entry is not between stop loss and take profit")
    return Signal(symbol, side, kind, entry, sl, tps)


def parse_command(text):
    """Only used when the message is a REPLY to a signal we traded."""
    do = news(text)
    if do is not None:
        return do or None
    t = clean(text)
    if re.search(r"\b(HALF|PARTIALS?|\d+\s*%|DON'?T|DO NOT|NOT|IF|WHEN|AFTER)\b|\d%", t):
        return None
    if re.search(r"\b(CANCEL|DELETE)\b", t):
        return "CANCEL"
    if re.search(r"\bCLOSE\b", t):
        return "CLOSE"
    if re.search(r"\b(BREAK\s*-?\s*EVEN|BE)\b|\bSL\s*(TO|AT)\s*ENTRY\b", t):
        return "BREAKEVEN"
    return None
