"""vispera-check: check that the forecasts Genau delivered to you are the ones it sealed.

You need three things:
  - the public site of the record (a URL, or a local copy of it);
  - the series keys Genau gave you (CSV: series_id,month,key_hex);
  - the forecast file Genau delivered (CSV: series_id,target,tz,source,hour_of_day,hour,value).

For each forecast day it rebuilds the hashed bytes from your file, derives that day's salt from
your series key, computes the salted hash, and finds it on the series' line of the gate file
published for that day. Then, for each series and month of your keys file, it reads every gate
file of the period and counts the sealed days: each must be in your file, and each day whose gate
has passed must have its gate file and its line (else a GAP), or the check fails. It also prints each gate file's SHA-256: that is the entry Genau logged
in Sigsum, Rekor and Algorand. Whether those entries were logged once, on time and without a gap
is the public audit's job (vispera-audit), not this program's.

Standard library only, Python 3.10 or later. Usage:

    python vispera_check.py --site https://vispera.genau-ai.com --keys keys.csv --forecasts forecasts.csv

Exit: 0 every forecast matches and every sealed day is in your file; 1 a forecast does not match,
or a sealed day or series is missing from your file; 2 bad input (one line on stderr).

A plant's series (`<prefix>.planta-<id>.serie-<id>`) are declared without saying what they are: the
declaration holds SHA-256(salt || terms). For them Genau also gives you:
  --terms terms.json   the terms and their salts: the program checks they are the declared ones;
  --files files.csv    the order files stamped (name, SHA-256, size, time sent, audience);
  --folder <folder>    your own copies of those files: each must have the stamped SHA-256.

The method: https://vispera.genau-ai.com/method (spec section 4 and 10). Rules used here:

    series key = HMAC-SHA256(salt key, series_id)            (given to you, one per month)
    salt       = HMAC-SHA256(series key, delivery day YYYY-MM-DD)
    s          = SHA-256(salt || canonical forecast bytes)
    values     = the kind's decimals, half-up from the text: prices-mda 2, dispatch 5, reservas 2,
                 horas-criticas 3 (a fraction 0-1)
    gate file  = gates/<gate_id>/<delivery day - N>.txt, gate_id as the declarations give it
                 (declarations/0001.txt, 0002.txt...: one `series {...}` line per series)
    line       = <series_id> <delivery day> <kind> <s>       (kind `none`, s `-`: nothing was sealed)
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import hmac
import json
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

FORMAT = "vispera-forecast-v3"
GATE_FORMAT = "vispera-gate-v1"
CLIENT_HEADER = ["series_id", "target", "tz", "source", "hour_of_day", "hour", "value"]
KEYS_HEADER = ["series_id", "month", "key_hex"]
FILE_FORMAT = "vispera-file-v1"
FILE_FIELDS = ["file_name", "file_sha256", "file_size", "sent_at", "audience"]
FILES_HEADER = ["series_id", "target", "tz", "source", *FILE_FIELDS]
PLANT_DECIMALS = 5   # MW
DECIMALS = {"prices-mda": 2, "dispatch": 5, "reservas": 2, "horas-criticas": 3}


class CheckError(ValueError):
    pass


# --- forecast bytes --------------------------------------------------------------------------

@dataclass(frozen=True)
class Forecast:
    series_id: str
    target: date
    tz: str
    source: str
    rows: tuple[tuple[str, str], ...]  # (local "YYYY-MM-DDTHH:MM", "1234.56"), in hour_of_day order

    def canonical(self) -> bytes:
        lines = [FORMAT, f"series_id={self.series_id}", f"target={self.target.isoformat()}",
                 f"tz={self.tz}", f"source={self.source}"]
        lines += [f"{k} {ts} {v}" for k, (ts, v) in enumerate(self.rows, 1)]
        return ("\n".join(lines) + "\n").encode("utf-8")


@dataclass(frozen=True)
class SentFile(Forecast):
    """An order file: `rows` are its fields (FILE_FIELDS) instead of hours."""

    def canonical(self) -> bytes:
        lines = [FILE_FORMAT, f"series_id={self.series_id}", f"target={self.target.isoformat()}",
                 f"tz={self.tz}", f"source={self.source}"] + [f"{k}={v}" for k, v in self.rows]
        return ("\n".join(lines) + "\n").encode("utf-8")


def is_plant(series_id: str) -> bool:
    parts = series_id.split(".")
    return len(parts) == 3 and parts[1].startswith("planta-") and parts[2].startswith("serie-")


def decimals_of(series_id: str) -> int:
    """<prefix>.mx.<kind>.<sistema>... -> the kind's number of decimals."""
    if is_plant(series_id):
        return PLANT_DECIMALS
    parts = series_id.split(".")
    if len(parts) < 5 or parts[2] not in DECIMALS:
        raise CheckError(f"not a series id of a known kind: {series_id}")
    return DECIMALS[parts[2]]


def number(text: str, decimals: int = 2) -> str:
    """Exactly `decimals` decimals, rounded half-up from the decimal text, never through a float; no -0."""
    try:
        q = Decimal(text.strip()).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    except InvalidOperation as e:
        raise CheckError(f"not a number: {text!r}") from e
    return str(q.copy_abs() if q.is_zero() else q)


def money(text: str) -> str:
    return number(text, 2)


def hours_of(target: date, tz: str) -> list[str]:
    """Local start of every hour of the delivery day: 23, 24 or 25 of them."""
    zone = ZoneInfo(tz)
    start = datetime(target.year, target.month, target.day, tzinfo=zone).astimezone(timezone.utc)
    end = (datetime(target.year, target.month, target.day, tzinfo=zone) + timedelta(days=1)).astimezone(timezone.utc)
    out, t = [], start
    while t < end:
        out.append(t.astimezone(zone).strftime("%Y-%m-%dT%H:%M"))
        t += timedelta(hours=1)
    return out


def csv_rows(path: Path, header: list[str]):
    """(row number, row) of a CSV with exactly this header. A byte-order mark (Excel's "CSV UTF-8") is fine."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != header:
            raise CheckError(f"{path}: the header must be {','.join(header)}")
        for i, r in enumerate(reader, 2):
            if None in r or None in r.values():
                raise CheckError(f"{path} row {i}: {len(header)} columns expected")
            yield i, r


def field(path: Path, i: int, name: str, parse, text: str):
    try:
        return parse(text)
    except (ValueError, ZoneInfoNotFoundError):
        raise CheckError(f"{path} row {i}: {name}: cannot read {text!r}") from None


def zone(tz: str) -> str:
    ZoneInfo(tz)
    return tz


def read_forecasts(path: Path) -> list[Forecast]:
    groups: dict[tuple[str, str, str, str], list[tuple[int, str, str]]] = {}
    for i, r in csv_rows(path, CLIENT_HEADER):
        field(path, i, "target", date.fromisoformat, r["target"])
        field(path, i, "tz", zone, r["tz"])
        key = (r["series_id"], r["target"], r["tz"], r["source"])
        groups.setdefault(key, []).append((field(path, i, "hour_of_day", int, r["hour_of_day"]), r["hour"], r["value"]))
    out, seen = [], set()
    for (sid, target, tz, source), rows in groups.items():
        if (sid, target) in seen:
            raise CheckError(f"{sid} {target}: two sources in one file")
        seen.add((sid, target))
        rows.sort()
        if [k for k, _, _ in rows] != list(range(1, len(rows) + 1)):
            raise CheckError(f"{sid} {target}: hour_of_day must run 1, 2, 3... without a gap")
        day = date.fromisoformat(target)
        if [h for _, h, _ in rows] != hours_of(day, tz):
            raise CheckError(f"{sid} {target}: the hours are not those of the day in {tz}")
        n = decimals_of(sid)
        out.append(Forecast(sid, day, tz, source, tuple((h, number(v, n)) for _, h, v in rows)))
    return sorted(out, key=lambda f: (f.series_id, f.target))


def read_files(path: Path) -> list[Forecast]:
    return [SentFile(r["series_id"], field(path, i, "target", date.fromisoformat, r["target"]), r["tz"], r["source"],
                     tuple((k, r[k]) for k in FILE_FIELDS)) for i, r in csv_rows(path, FILES_HEADER)]


def check_copies(folder: Path, files: list[Forecast]) -> tuple[bool, list[str]]:
    """Your copy of each stamped order file, found by its name, against the stamped SHA-256."""
    ok, report = True, []
    for f in files:
        name, want = dict(f.rows)["file_name"], dict(f.rows)["file_sha256"]
        p = folder / Path(name).name
        same = p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest() == want
        ok &= same
        report.append(f"{'OK       ' if same else 'MISMATCH '} file {name}" + (
            "" if same else ": not in the folder" if not p.is_file() else ": your copy is not the stamped file"))
    return ok, report


def check_terms(site: Site, path: Path | None, held: set[str]) -> tuple[bool, list[str]]:
    """The terms Genau gave you are the ones behind the declared hashes, and every series you hold keys
    for that is declared by the hash of its terms (`held`) has its terms in your file."""
    declared, ok, report = declared_terms(site), True, []
    given = json.loads(path.read_text(encoding="utf-8")) if path else []
    for sid in sorted(held - {x["series_id"] for x in given}):
        if "terms_sha256" in declared.get(sid, {}):
            ok = False
            report.append(f"NO TERMS  terms {sid}: declared by the hash of its terms, but not in "
                          + (f"{path}" if path else "a --terms file"))
    for x in given:
        t, d = json.loads(x["terms"]), declared.get(x["series_id"], {})
        h = hashlib.sha256(bytes.fromhex(x["salt_hex"]) + x["terms"].encode("utf-8")).hexdigest()
        same = h == d.get("terms_sha256") and all(t.get(k) == d.get(k) for k in ("series_id", "gate_id", "start_date"))
        ok &= same
        report.append(f"{'OK       ' if same else 'MISMATCH '} terms {x['series_id']}: "
                      + (f"{t.get('kind')} {t.get('horizon')} {t.get('partner') or ''}".strip() if same else "not the declared ones"))
    return ok, report


def month(text: str) -> str:
    datetime.strptime(text, "%Y-%m")
    return text


def read_keys(path: Path) -> dict[tuple[str, str], bytes]:
    return {(r["series_id"], field(path, i, "month", month, r["month"])): field(path, i, "key_hex", bytes.fromhex, r["key_hex"])
            for i, r in csv_rows(path, KEYS_HEADER)}


# --- the rules -------------------------------------------------------------------------------

def salt(series_key: bytes, day: date) -> bytes:
    return hmac.new(series_key, day.isoformat().encode(), hashlib.sha256).digest()


def salted_hash(series_key: bytes, f: Forecast) -> str:
    return hashlib.sha256(salt(series_key, f.target) + f.canonical()).hexdigest()


def gate_of(series_id: str, day: date, gate_ids: dict[str, str] | None = None,
            leads: dict[str, int] | None = None) -> tuple[str, date]:
    """<prefix>.mx.<kind>.<sistema>....d-<N> -> (gate id, gate day). The gate id is the declared one
    (`gate_ids`, from the declarations); without it, `<sistema>.d-<N>`."""
    if is_plant(series_id):   # its id says nothing: the declared gate gives the horizon
        gid = (gate_ids or {}).get(series_id, "")
        if gid not in (leads or {}):
            raise CheckError(f"{series_id}: no declared gate")
        return gid, day - timedelta(days=(leads or {})[gid])
    parts = series_id.split(".")
    horizon = parts[-1]
    if len(parts) < 5 or not horizon.startswith("d-") or not horizon[2:].isdigit():
        raise CheckError(f"not a series id: {series_id}")
    gid = (gate_ids or {}).get(series_id, f"{parts[3]}.{horizon}")
    return gid, day - timedelta(days=int(horizon[2:]))


# --- the site ----------------------------------------------------------------------------------

class Site:
    def __init__(self, where: str):
        self.where = where.rstrip("/")
        self.cache: dict[str, bytes | None] = {}

    def get(self, path: str) -> bytes | None:
        if path not in self.cache:
            self.cache[path] = self._fetch(path)
        return self.cache[path]

    def _fetch(self, path: str) -> bytes | None:
        if self.where.startswith(("http://", "https://")):
            req = urllib.request.Request(f"{self.where}/{path}", headers={"User-Agent": "vispera-check"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return r.read()
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                raise
        p = Path(self.where) / path
        return p.read_bytes() if p.exists() else None


def declared_gates(site: Site) -> dict[str, str]:
    """series_id -> gate_id, from every declaration on the site (declarations/0001.txt, 0002.txt...)."""
    out: dict[str, str] = {}
    n = 1
    while (blob := site.get(f"declarations/{n:04d}.txt")) is not None:
        for ln in blob.decode("utf-8").splitlines():
            if ln.startswith("series {"):
                terms = json.loads(ln[len("series "):])
                out[terms["series_id"]] = terms["gate_id"]
        n += 1
    return out


def declared_terms(site: Site) -> dict[str, dict]:
    """series_id -> its declared terms."""
    out, n = {}, 1
    while (blob := site.get(f"declarations/{n:04d}.txt")) is not None:
        out.update((t["series_id"], t) for ln in blob.decode("utf-8").splitlines() if ln.startswith("series {")
                   for t in [json.loads(ln[len("series "):])])
        n += 1
    return out


def declared_gate_terms(site: Site) -> dict[str, dict]:
    """gate_id -> its declared terms (time, tz, lead_days)."""
    out, n = {}, 1
    while (blob := site.get(f"declarations/{n:04d}.txt")) is not None:
        out.update((g["gate_id"], g) for ln in blob.decode("utf-8").splitlines() if ln.startswith("gate {")
                   for g in [json.loads(ln[len("gate "):])])
        n += 1
    return out


def declared_retired(site: Site) -> dict[str, date]:
    """series_id -> its last delivery day (`retire <series_id> <YYYY-MM-DD>` lines)."""
    out, n = {}, 1
    while (blob := site.get(f"declarations/{n:04d}.txt")) is not None:
        for ln in blob.decode("utf-8").splitlines():
            if ln.startswith("retire "):
                sid, last = ln.split(" ")[1:3]
                out.setdefault(sid, date.fromisoformat(last))
        n += 1
    return out


def deadline(gate: dict, gate_day: date) -> datetime | None:
    """The gate's deadline on `gate_day`: the gate itself, since nothing counts after it."""
    if "time" not in gate or "tz" not in gate:
        return None
    hh, mm = map(int, gate["time"].split(":"))
    at = datetime(gate_day.year, gate_day.month, gate_day.day, hh, mm, tzinfo=ZoneInfo(zone(gate["tz"])))
    return at


def declared_leads(site: Site) -> dict[str, int]:
    """gate_id -> days before the delivery day."""
    out, n = {}, 1
    while (blob := site.get(f"declarations/{n:04d}.txt")) is not None:
        out.update((g["gate_id"], int(g["lead_days"])) for ln in blob.decode("utf-8").splitlines() if ln.startswith("gate {")
                   for g in [json.loads(ln[len("gate "):])] if "lead_days" in g)
        n += 1
    return out


def gate_lines(blob: bytes, gate_id: str, gate_day: date) -> dict[tuple[str, str], tuple[str, str]]:
    text = blob.decode("utf-8")
    lines = text.split("\n")
    if not text.endswith("\n") or lines[0] != GATE_FORMAT or lines[1] != f"gate_id={gate_id}":
        raise CheckError(f"gate file {gate_id} {gate_day}: bad header")
    if not lines[2].startswith(f"gate={gate_day.isoformat()}T"):
        raise CheckError(f"gate file {gate_id} {gate_day}: its gate line is not on {gate_day}")
    out = {}
    for ln in lines[4:-1]:
        p = ln.split(" ")
        if len(p) != 4:
            raise CheckError(f"gates/{gate_id}/{gate_day}.txt: not a line of a gate file: {ln[:80]!r}")
        out[(p[0], p[1])] = (p[2], p[3])
    return out


# --- the check ---------------------------------------------------------------------------------

def check(site: Site, keys: dict[tuple[str, str], bytes], forecasts: list[Forecast]) -> tuple[bool, list[str]]:
    ok, report, entries = True, [], {}
    gate_ids, leads = declared_gates(site), declared_leads(site)
    for f in forecasts:
        tag = f"{f.series_id} {f.target}"
        key = keys.get((f.series_id, f.target.strftime("%Y-%m")))
        if key is None:
            ok = False
            report.append(f"NO KEY    {tag}: no series key for {f.target:%Y-%m}")
            continue
        if gate_ids and f.series_id not in gate_ids:
            ok = False
            report.append(f"NOT DECLARED {tag}: no declaration on the site holds this series")
            continue
        gate_id, gate_day = gate_of(f.series_id, f.target, gate_ids, leads)
        path = f"gates/{gate_id}/{gate_day.isoformat()}.txt"
        blob = site.get(path)
        if blob is None:
            ok = False
            report.append(f"NO GATE   {tag}: {path} is not on the site")
            continue
        entries[path] = hashlib.sha256(blob).hexdigest()
        line = gate_lines(blob, gate_id, gate_day).get((f.series_id, f.target.isoformat()))
        if line is None:
            ok = False
            report.append(f"NO LINE   {tag}: no line for it in {path}")
            continue
        kind, published = line
        if kind == "none":
            ok = False
            report.append(f"MISMATCH  {tag}: the gate file says nothing was sealed (none)")
            continue
        mine = salted_hash(key, f)
        if published == mine and kind == f.source:
            report.append(f"OK        {tag} ({kind})")
        else:
            ok = False
            why = "hash differs" if published != mine else f"kind {kind} but the file says {f.source}"
            report.append(f"MISMATCH  {tag}: {why}")
    if not entries and forecasts and site.get("declarations/0001.txt") is None:   # a 1.5 site has no declaration
        raise CheckError(f"no declaration and no gate file at {site.where} (declarations/0001.txt): is it the record's address?")
    report.append("")
    report.append("Gate files used, and the entry each one gives (vispera-audit checks they are logged):")
    report += [f"  {h}  {p}" for p, h in sorted(entries.items())]
    return ok, report


def coverage(site: Site, keys: dict[tuple[str, str], bytes], forecasts: list[Forecast],
             first: date | None = None, last: date | None = None,
             now: datetime | None = None) -> tuple[set[str], list[str]]:
    """Every sealed day of every series and month in your keys file (from `first` to `last`, if
    given) must be in your file: we cannot leave a bad day out. A day of the series (from its start
    date to its retirement) whose gate has passed must be sealed: a missing gate file, or no line for
    the series in it, is a gap in the record. Days whose gate has not passed are not counted; `none`
    days are counted apart (nothing was sealed; vispera-audit counts them as misses).
    Returns the problems found ("undeclared", "not in file", "gap") and the report."""
    gate_ids, leads = declared_gates(site), declared_leads(site)
    gates, terms, retired = declared_gate_terms(site), declared_terms(site), declared_retired(site)
    now = now or datetime.now(timezone.utc)
    have = {(f.series_id, f.target) for f in forecasts}
    months: dict[str, list[str]] = {}
    for sid, m in sorted(keys):
        months.setdefault(sid, []).append(m)
    problems, report = set(), ["", "Coverage: every sealed day of the months in your keys file"
                        + (f", from {first}" if first else "") + (f", to {last}" if last else "")]
    for sid, ms in months.items():
        if gate_ids and sid not in gate_ids:
            problems.add("undeclared")
            report.append(f"NOT DECLARED {sid}: you hold its keys, but no declaration on the site holds it")
            continue
        start = date.fromisoformat(terms.get(sid, {}).get("start_date", "0001-01-01"))
        end = retired.get(sid, date.max)
        sealed, missing, nones, gaps = 0, [], 0, []
        for m in ms:
            day = date.fromisoformat(f"{m}-01")
            while day.strftime("%Y-%m") == m:
                if (first is None or day >= first) and (last is None or day <= last):
                    gid, gday = gate_of(sid, day, gate_ids, leads)
                    path = f"gates/{gid}/{gday.isoformat()}.txt"
                    blob = site.get(path)
                    line = gate_lines(blob, gid, gday).get((sid, day.isoformat())) if blob is not None else None
                    due = start <= day <= end and (d := deadline(gates.get(gid, {}), gday)) is not None and d <= now
                    if line is None and due:
                        gaps.append(f"GAP  {sid} {day}: " + (f"{path} is not on the site" if blob is None
                                                             else f"no line for it in {path}"))
                    elif line is not None and line[0] == "none":
                        nones += 1
                    elif line is not None:
                        sealed += 1
                        if (sid, day) not in have:
                            missing.append(day)
                day += timedelta(days=1)
        report.append(f"  {sid}: {sealed - len(missing)} of {sealed} sealed {'day' if sealed == 1 else 'days'} covered"
                      + (f"; {nones} none (nothing sealed)" if nones else "")
                      + (f"; {len(gaps)} {'gap' if len(gaps) == 1 else 'gaps'} in the record" if gaps else ""))
        if missing:
            problems.add("not in file")
            if len(missing) == sealed:
                report.append(f"MISSING  {sid}: the series is missing from your file ({sealed} sealed days)")
            report += [f"NOT IN YOUR FILE  {sid} {d}: sealed, but not in your file" for d in missing]
        if gaps:
            problems.add("gap")
            report += gaps
    return problems, report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vispera-check", description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--site", required=True, help="the record's public site: a URL or a local folder")
    ap.add_argument("--keys", required=True, type=Path, help="CSV series_id,month,key_hex")
    ap.add_argument("--forecasts", required=True, type=Path, help="CSV " + ",".join(CLIENT_HEADER))
    ap.add_argument("--terms", type=Path, help="JSON: a plant's terms and their salts")
    ap.add_argument("--files", type=Path, help="CSV " + ",".join(FILES_HEADER))
    ap.add_argument("--folder", type=Path, help="your copies of the order files in --files")
    ap.add_argument("--from", dest="first", type=date.fromisoformat, metavar="YYYY-MM-DD",
                    help="count sealed days from this delivery day only (default: the first day of each month in --keys)")
    ap.add_argument("--to", dest="last", type=date.fromisoformat, metavar="YYYY-MM-DD",
                    help="count sealed days up to this delivery day only (default: the last day of each month in --keys)")
    ap.add_argument("--now", type=lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")), metavar="ISO-TIME",
                    help="judge which gates have passed at this time (default: now), e.g. 2026-12-26T12:00Z")
    a = ap.parse_args(argv)
    if a.folder and not a.files:
        ap.error("--folder needs --files")
    try:
        site, files = Site(a.site), read_files(a.files) if a.files else []
        keys, forecasts = read_keys(a.keys), read_forecasts(a.forecasts) + files
        ok, report = check(site, keys, forecasts)
        terms_ok, terms_lines = check_terms(site, a.terms, {sid for sid, _ in keys})
        report = terms_lines + report
        if a.folder:
            good, lines = check_copies(a.folder, files)
            ok, report = ok and good, lines + report
        problems, lines = coverage(site, keys, forecasts, a.first, a.last, a.now)
    except (CheckError, ValueError, KeyError, OSError) as e:   # OSError: a missing file, a site that cannot be read
        msg = str(e).splitlines()[0] if str(e) else type(e).__name__
        print(f"ERROR: {msg if isinstance(e, CheckError) else f'{type(e).__name__}: {msg}'}", file=sys.stderr)
        return 2
    print("\n".join(report + lines))
    print()
    if ok and terms_ok and not problems:
        print("ALL FORECASTS MATCH")
        return 0
    print("SOME FORECASTS DO NOT MATCH" if not ok else "ALL FORECASTS IN YOUR FILE MATCH")
    if not terms_ok:
        print("SOME TERMS DO NOT MATCH OR ARE MISSING")
    if "not in file" in problems:
        print("SOME SEALED DAYS ARE NOT IN YOUR FILE")
    if "undeclared" in problems:
        print("SOME SERIES IN YOUR KEYS FILE ARE NOT DECLARED ON THE SITE")
    if "gap" in problems:
        print("THE RECORD HAS GAPS FOR YOUR SERIES")
    return 1


if __name__ == "__main__":
    sys.exit(main())
