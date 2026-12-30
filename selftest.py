"""Quick check that this version reads signals safely. Run before every update."""
import ast
from pathlib import Path

import account  # noqa: F401
import panel  # noqa: F401  (these must at least load)
import setup_flow  # noqa: F401
import start  # noqa: F401
from core import load_config
from signal_parser import Unclear, parse

for f in Path(__file__).parent.glob("*.py"):
    ast.parse(f.read_text(encoding="utf-8"))

s = parse("GOLD BUY NOW 4350-4348\nSL 4343\nTP1 4353\nTP2 4356\nTP3 4380")
assert (s.symbol, s.side, s.entry, s.sl, s.tps) == ("GOLD", "BUY", (4348, 4350), 4343, [4353, 4356, 4380])
s = parse("XAUUSD SELL 4350\nTP 4347\nTP 4344\nTP 4300\nSL 4356")
assert (s.side, s.sl, s.tps[:2]) == ("SELL", 4356, [4347, 4344])
assert parse("TP1 HIT, gold buy +30 pips") is None
for bad in ("GOLD BUY 4350 TP 4355", "GOLD BUY 4350 SL 4360 TP 4370"):
    try:
        parse(bad)
    except Unclear:
        continue
    raise AssertionError("accepted an unsafe signal: " + bad)
c = load_config(Path(__file__).parent / "settings.example.ini")
assert c.real_account == 0 and c.place_trades is False and c.use_take_profits == 2
print("Self test passed")
