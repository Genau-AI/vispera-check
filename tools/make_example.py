"""Write examples/: a small record site and the files a client holds, for doc/guide.md.

    python tools/make_example.py [folder]      (default: examples/ next to this tools/ folder)

Reads nothing. Writes, under the folder:
  site/                      a local copy of a record: declarations/0001.txt and the hash files
  keys.csv, forecasts.csv    a client with two price series, 24 to 26 December 2026: passes
  forecasts-one-value-changed.csv   the same, with one value changed: fails (MISMATCH)
  forecasts-one-day-left-out.csv    the same, without one day: fails (NOT IN YOUR FILE)
  plant/                     a client with a plant's hidden series: keys.csv, forecasts.csv,
                             terms.json, files.csv, and copies/ (the order file it received)

The keys are test keys, made from a fixed phrase. They open nothing in the real record.
Standard library only. The hashes are computed with vispera_check.py's own rules.
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import vispera_check as C  # noqa: E402

SALT_KEY = hashlib.sha256(b"vispera-check example salt key 2026-12").digest()
DAYS = [date(2026, 12, 24), date(2026, 12, 25), date(2026, 12, 26)]
MTY = "example.mx.prices-mda.sin.zona.monterrey.pnd.d-2"
TIJ = "example.mx.prices-mda.bca.zona.tijuana.pnd.d-1"
PLAN = "example.planta-0a1b2c3d.serie-00000001"
ORDER = "example.planta-0a1b2c3d.serie-00000002"
TZ = {MTY: "America/Mexico_City", TIJ: "America/Tijuana", PLAN: "America/Mexico_City", ORDER: "America/Mexico_City"}
GATES = {   # gate_id -> (lead days, local time, zone, UTC offset in December)
    "sin.d-2": (2, "19:00", "America/Mexico_City", "-06:00"),
    "bca.d-1": (1, "09:00", "America/Tijuana", "-08:00"),
    "sin.d-1": (1, "09:00", "America/Mexico_City", "-06:00"),
}
GATE_OF = {MTY: "sin.d-2", TIJ: "bca.d-1", PLAN: "sin.d-1", ORDER: "sin.d-1"}
TERMS = {sid: json.dumps({"gate_id": "sin.d-1", "horizon": "d-1", "kind": kind, "series_id": sid,
                          "start_date": "2026-12-24"}, separators=(",", ":"), sort_keys=True)
         for sid, kind in ((PLAN, "battery-plan"), (ORDER, "order-file"))}
TERMS_SALT = {sid: hashlib.sha256(f"vispera-check example terms salt {sid}".encode()).digest() for sid in TERMS}
ORDER_FILE = b"hour,MW\n2026-12-24T19:00,20\n2026-12-24T20:00,20\n"


def series_key(sid: str) -> bytes:
    return hmac.new(SALT_KEY, sid.encode(), hashlib.sha256).digest()


def price_forecast(sid: str, day: date) -> C.Forecast:
    hours = C.hours_of(day, TZ[sid])
    seed = int(hashlib.sha256(f"{sid} {day}".encode()).hexdigest(), 16)
    rows = []
    for i, h in enumerate(hours):
        cents = (seed >> (8 * i)) % 10000
        rows.append((h, f"{900 + 40 * min(i, 23 - i) + cents // 100}.{cents % 100:02d}"))
    return C.Forecast(sid, day, TZ[sid], "forecast", tuple(rows))


def plan_forecast(day: date) -> C.Forecast:
    def mw(i: int) -> str:
        return "-12.50000" if i < 6 else "20.00000" if 18 <= i < 22 else "0.00000"
    return C.Forecast(PLAN, day, TZ[PLAN], "forecast", tuple((h, mw(i)) for i, h in enumerate(C.hours_of(day, TZ[PLAN]))))


def order_file(day: date) -> C.SentFile:
    values = (f"order-{day}.csv", hashlib.sha256(ORDER_FILE).hexdigest(), str(len(ORDER_FILE)),
              f"{day - timedelta(days=1)}T13:35:00+00:00", "live")
    return C.SentFile(ORDER, day, TZ[ORDER], "forecast", tuple(zip(C.FILE_FIELDS, values)))


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def forecast_rows(forecasts: list[C.Forecast]) -> list[list[str]]:
    return [[f.series_id, str(f.target), f.tz, f.source, str(k), h, v]
            for f in forecasts for k, (h, v) in enumerate(f.rows, 1)]


def key_rows(series: list[str]) -> list[list[str]]:
    return [[s, "2026-12", series_key(s).hex()] for s in series]


def write_site(site: Path, sealed: list[C.Forecast]) -> None:
    decl = ["vispera-declarations-v1"]
    for gid, (lead, at, tz, _) in sorted(GATES.items()):
        decl.append("gate " + json.dumps({"gate_id": gid, "lead_days": lead, "time": at, "tz": tz},
                                         separators=(",", ":"), sort_keys=True))
    for sid in sorted(GATE_OF):
        t = {"gate_id": GATE_OF[sid], "series_id": sid, "start_date": "2026-12-24"}
        t.update({"terms_sha256": hashlib.sha256(TERMS_SALT[sid] + TERMS[sid].encode()).hexdigest()} if C.is_plant(sid) else {"forecast_format": C.FORMAT, "units": "MXN/MWh"})
        decl.append("series " + json.dumps(t, separators=(",", ":"), sort_keys=True))
    p = site / "declarations" / "0001.txt"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(decl) + "\n", encoding="utf-8")
    files: dict[tuple[str, date], list[str]] = {}
    for f in sealed:
        gid = GATE_OF[f.series_id]
        gday = f.target - timedelta(days=GATES[gid][0])
        files.setdefault((gid, gday), []).append(f"{f.series_id} {f.target} {f.source} {C.salted_hash(series_key(f.series_id), f)}")
    for (gid, gday), lines in sorted(files.items()):
        _, at, _, off = GATES[gid]
        head = [C.GATE_FORMAT, f"gate_id={gid}", f"gate={gday}T{at}{off}", f"deadline={gday}T{at}{off}"]   # nothing after the gate
        p = site / "gates" / gid / f"{gday}.txt"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(head + sorted(lines)) + "\n", encoding="utf-8")


def make(out: Path) -> None:
    prices = [price_forecast(s, d) for s in (MTY, TIJ) for d in DAYS]
    plans = [plan_forecast(d) for d in DAYS[:2]]
    orders = [order_file(DAYS[0])]
    write_site(out / "site", prices + plans + orders)

    write_csv(out / "keys.csv", C.KEYS_HEADER, key_rows([MTY, TIJ]))
    rows = forecast_rows(prices)
    write_csv(out / "forecasts.csv", C.CLIENT_HEADER, rows)
    changed = [list(r) for r in rows]
    changed[0][-1] = f"{changed[0][-1][:-1]}{(int(changed[0][-1][-1]) + 1) % 10}"
    write_csv(out / "forecasts-one-value-changed.csv", C.CLIENT_HEADER, changed)
    write_csv(out / "forecasts-one-day-left-out.csv", C.CLIENT_HEADER,
              forecast_rows([f for f in prices if not (f.series_id == TIJ and f.target == DAYS[1])]))

    plant = out / "plant"
    write_csv(plant / "keys.csv", C.KEYS_HEADER, key_rows([PLAN, ORDER]))
    write_csv(plant / "forecasts.csv", C.CLIENT_HEADER, forecast_rows(plans))
    write_csv(plant / "files.csv", C.FILES_HEADER,
              [[f.series_id, str(f.target), f.tz, f.source, *(v for _, v in f.rows)] for f in orders])
    (plant / "terms.json").write_text(json.dumps([{"series_id": s, "terms": TERMS[s], "salt_hex": TERMS_SALT[s].hex()} for s in TERMS],
                                                 indent=2) + "\n", encoding="utf-8")
    (plant / "copies").mkdir(parents=True, exist_ok=True)
    for f in orders:
        (plant / "copies" / dict(f.rows)["file_name"]).write_bytes(ORDER_FILE)


if __name__ == "__main__":
    make(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "examples")
