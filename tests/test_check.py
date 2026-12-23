"""Tests: a small record site written in a temp folder, then checked."""

from __future__ import annotations

import csv
import hashlib
import hmac
import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import vispera_check as C  # noqa: E402

SALT_KEY = bytes(range(32))
SID = "vispera.mx.prices-mda.sin.zona.monterrey.pnd.d-2"
SID_BCA = "vispera.mx.prices-mda.bca.zona.tijuana.pnd.d-1"


def series_key(sid: str) -> bytes:
    return hmac.new(SALT_KEY, sid.encode(), hashlib.sha256).digest()


def forecast(sid: str, day: date, tz: str, source: str = "forecast", base: str = "1000") -> C.Forecast:
    hours = C.hours_of(day, tz)
    n = C.decimals_of(sid)
    return C.Forecast(sid, day, tz, source, tuple((h, C.number(f"{base}.{i:02d}5", n)) for i, h in enumerate(hours)))


def write_site(root: Path, forecasts: list[C.Forecast], gate_ids: dict[str, str] | None = None) -> None:
    """A reference gate-file writer: one file per gate and gate day, lines sorted by series id; with
    `gate_ids`, a declaration holding those series."""
    if not gate_ids:   # every record has a declaration; without one given, the gates the ids imply
        gate_ids = {f.series_id: C.gate_of(f.series_id, f.target)[0] for f in forecasts}
    d = root / "declarations" / "0001.txt"
    d.parent.mkdir(parents=True, exist_ok=True)
    d.write_text("vispera-declarations-v1\n" + "".join(
        f'series {{"gate_id":"{g}","series_id":"{s}"}}\n' for s, g in sorted(gate_ids.items())))
    gates: dict[tuple[str, date], list[str]] = {}
    for f in forecasts:
        gid, gday = C.gate_of(f.series_id, f.target, gate_ids)
        s = C.salted_hash(series_key(f.series_id), f)
        gates.setdefault((gid, gday), []).append(f"{f.series_id} {f.target} {f.source} {s}")
    for (gid, gday), lines in gates.items():
        p = root / "gates" / gid / f"{gday}.txt"
        p.parent.mkdir(parents=True, exist_ok=True)
        head = [C.GATE_FORMAT, f"gate_id={gid}", f"gate={gday}T18:00-06:00", f"deadline={gday}T18:45-06:00"]
        p.write_text("\n".join(head + sorted(lines)) + "\n", encoding="utf-8")


def write_client(tmp: Path, forecasts: list[C.Forecast], key_series: list[str] | None = None) -> tuple[Path, Path]:
    fpath, kpath = tmp / "forecasts.csv", tmp / "keys.csv"
    with open(fpath, "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(C.CLIENT_HEADER)
        for f in forecasts:
            for k, (h, v) in enumerate(f.rows, 1):
                w.writerow([f.series_id, f.target, f.tz, f.source, k, h, v])
    with open(kpath, "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(C.KEYS_HEADER)
        for sid in key_series or sorted({f.series_id for f in forecasts}):
            for m in sorted({f.target.strftime("%Y-%m") for f in forecasts}):
                w.writerow([sid, m, series_key(sid).hex()])
    return fpath, kpath


def days(n: int, first: date = date(2026, 12, 24)) -> list[date]:
    return [first + timedelta(days=i) for i in range(n)]


def run(tmp: Path, sealed: list[C.Forecast], delivered: list[C.Forecast], gate_ids: dict[str, str] | None = None) -> int:
    write_site(tmp / "site", sealed, gate_ids)
    fpath, kpath = write_client(tmp, delivered)
    return C.main(["--site", str(tmp / "site"), "--keys", str(kpath), "--forecasts", str(fpath)])


def test_all_match(tmp_path):
    fs = [forecast(SID, d, "America/Mexico_City") for d in days(3)]
    assert run(tmp_path, fs, fs) == 0


def test_changed_value_fails(tmp_path):
    sealed = [forecast(SID, date(2026, 12, 24), "America/Mexico_City")]
    changed = [forecast(SID, date(2026, 12, 24), "America/Mexico_City", base="1001")]
    assert run(tmp_path, sealed, changed) == 1


def test_fallback_kind_must_match(tmp_path):
    sealed = [forecast(SID, date(2026, 12, 24), "America/Mexico_City", source="fallback-prices-d-1")]
    told = [forecast(SID, date(2026, 12, 24), "America/Mexico_City", source="forecast")]
    assert run(tmp_path, sealed, sealed) == 0
    assert run(tmp_path, sealed, told) == 1


def test_missing_gate_file_fails(tmp_path):
    sealed = [forecast(SID, date(2026, 12, 24), "America/Mexico_City")]
    asked = sealed + [forecast(SID, date(2026, 12, 25), "America/Mexico_City")]
    assert run(tmp_path, sealed, asked) == 1


def test_clock_change_day_has_25_hours(tmp_path):
    day = date(2026, 11, 1)  # Tijuana goes back one hour
    f = forecast(SID_BCA, day, "America/Tijuana")
    assert len(f.rows) == 25
    assert run(tmp_path, [f], [f]) == 0
    assert (tmp_path / "site" / "gates" / "bca.d-1" / "2026-10-31.txt").exists()


def test_rounding_is_half_up_from_text():
    assert C.money("1.005") == "1.01"
    assert C.money("-0.001") == "0.00"
    assert C.money("2.675") == "2.68"  # 2.67 through a float


CO_DISPATCH = "vispera.mx.dispatch.sin.zona.centro-oriente.d-1"
PROBA = "vispera.mx.horas-criticas.bcs.d-3"


def test_declared_gate_and_kind_decimals(tmp_path):
    gate_ids = {CO_DISPATCH: "sin.d-1", PROBA: "bcs.d-3"}
    fs = [forecast(CO_DISPATCH, date(2026, 12, 25), "America/Mexico_City", base="-0"),
          forecast(PROBA, date(2026, 12, 25), "America/Mazatlan", base="0")]
    assert fs[0].rows[0][1] == "-0.00500" and fs[1].rows[0][1] == "0.005"
    assert run(tmp_path, fs, fs, gate_ids) == 0
    assert (tmp_path / "site" / "gates" / "sin.d-1" / "2026-12-24.txt").exists()


def test_undeclared_series_fails(tmp_path):
    fs = [forecast(CO_DISPATCH, date(2026, 12, 25), "America/Mexico_City")]
    assert run(tmp_path, fs, fs, {PROBA: "bcs.d-3"}) == 1


def test_none_line_fails(tmp_path):
    f = forecast(SID, date(2026, 12, 24), "America/Mexico_City")
    write_site(tmp_path / "site", [f])
    p = tmp_path / "site" / "gates" / "sin.d-2" / "2026-12-22.txt"
    head, line = p.read_text().splitlines()[:4], f"{SID} 2026-12-24 none -"
    p.write_text("\n".join(head + [line]) + "\n")
    fpath, kpath = write_client(tmp_path, [f])
    assert C.main(["--site", str(tmp_path / "site"), "--keys", str(kpath), "--forecasts", str(fpath)]) == 1


def test_decimals_by_kind():
    assert C.number("0.0005", 3) == "0.001" and C.number("-0.000004", 5) == "0.00000"
    assert C.decimals_of(CO_DISPATCH) == 5 and C.decimals_of(PROBA) == 3 and C.decimals_of(SID) == 2


def test_a_plants_series(tmp_path, capsys):
    """Hidden ids and terms: values with 5 decimals, the declared gate's horizon, an order file, its copy, the terms."""
    day, tz = date(2026, 12, 24), "America/Mexico_City"
    plan_id, file_id = "t.planta-0a1b2c3d.serie-00000001", "t.planta-0a1b2c3d.serie-00000002"
    plan = C.Forecast(plan_id, day, tz, "forecast", tuple((h, "-0.12346") for h in C.hours_of(day, tz)))
    blob = b"%PDF"
    sent = C.SentFile(file_id, day, tz, "forecast", tuple(zip(C.FILE_FIELDS, (
        "orden.pdf", hashlib.sha256(blob).hexdigest(), str(len(blob)), "2026-12-23T12:35:00+00:00", "live"))))
    terms, salt = json.dumps({"series_id": plan_id, "gate_id": "sin.d-1", "start_date": "2026-12-24",
                              "kind": "battery-plan", "horizon": "d-1"}), b"\x07" * 32
    fterms = json.dumps({"series_id": file_id, "gate_id": "sin.d-1", "start_date": "2026-12-24",
                         "kind": "order-file", "horizon": "d-1", "partner": "p"})
    hashes = {plan_id: hashlib.sha256(salt + terms.encode()).hexdigest(), file_id: hashlib.sha256(salt + fterms.encode()).hexdigest()}
    site = tmp_path / "site"
    (site / "declarations").mkdir(parents=True)
    (site / "gates" / "sin.d-1").mkdir(parents=True)
    (site / "declarations" / "0001.txt").write_text("vispera-declarations-v1\n" + 'gate {"gate_id":"sin.d-1","lead_days":1}\n'
        + "".join("series " + json.dumps({"series_id": s, "gate_id": "sin.d-1", "start_date": "2026-12-24", "terms_sha256": hashes[s]}) + "\n"
                  for s in (plan_id, file_id)))
    (site / "gates" / "sin.d-1" / "2026-12-23.txt").write_text(
        "vispera-gate-v1\ngate_id=sin.d-1\ngate=2026-12-23T09:00-06:00\ndeadline=2026-12-23T09:00-06:00\n"
        + "".join(f"{f.series_id} {day} forecast {C.salted_hash(series_key(f.series_id), f)}\n" for f in (plan, sent)))
    forecasts, keys = write_client(tmp_path, [plan])
    with open(keys, "a") as fh:
        fh.write(f"{file_id},2026-12,{series_key(file_id).hex()}\n")
    (tmp_path / "files.csv").write_text(",".join(C.FILES_HEADER) + "\n"
        + ",".join([file_id, str(day), tz, "forecast", *(v for _, v in sent.rows)]) + "\n")
    given = [{"series_id": plan_id, "terms": terms, "salt_hex": salt.hex()}, {"series_id": file_id, "terms": fterms, "salt_hex": salt.hex()}]
    (tmp_path / "terms.json").write_text(json.dumps(given))
    (tmp_path / "copies").mkdir()
    (tmp_path / "copies" / "orden.pdf").write_bytes(blob)
    args = ["--site", str(site), "--keys", str(keys), "--forecasts", str(forecasts), "--files", str(tmp_path / "files.csv"),
            "--terms", str(tmp_path / "terms.json"), "--folder", str(tmp_path / "copies")]
    assert C.main(args) == 0, capsys.readouterr().out
    (tmp_path / "copies" / "orden.pdf").write_bytes(blob + b" ")
    assert C.main(args) == 1
    (tmp_path / "copies" / "orden.pdf").write_bytes(blob)
    (tmp_path / "terms.json").write_text(json.dumps([{**given[0], "terms": terms.replace("d-1", "d-2")}, given[1]]))
    assert C.main(args) == 1
    capsys.readouterr()
    (tmp_path / "terms.json").write_text(json.dumps(given[:1]))          # a hidden series you hold keys for, without its terms
    assert C.main(args) == 1
    out = capsys.readouterr().out
    assert f"NO TERMS  terms {file_id}" in out and "SOME TERMS DO NOT MATCH OR ARE MISSING" in out
    assert C.main([x for x in args if x not in ("--terms", str(tmp_path / "terms.json"))]) == 1   # no --terms at all


# --- coverage: every sealed day of the period, not only the days in your file ---------------------

def check(tmp: Path, sealed, delivered, *extra, key_series=None, gate_ids=None) -> int:
    write_site(tmp / "site", sealed, gate_ids)
    fpath, kpath = write_client(tmp, delivered, key_series)
    return C.main(["--site", str(tmp / "site"), "--keys", str(kpath), "--forecasts", str(fpath), *extra])


def test_coverage_is_printed(tmp_path, capsys):
    fs = [forecast(SID, d, "America/Mexico_City") for d in days(3)]
    assert check(tmp_path, fs, fs) == 0
    out = capsys.readouterr().out
    assert f"{SID}: 3 of 3 sealed days covered" in out and "ALL FORECASTS MATCH" in out, out


def test_a_sealed_day_left_out_of_the_file_fails(tmp_path, capsys):
    fs = [forecast(SID, d, "America/Mexico_City") for d in days(3)]
    assert check(tmp_path, fs, fs[:1] + fs[2:]) == 1
    out = capsys.readouterr().out
    assert f"{SID}: 2 of 3 sealed days covered" in out, out
    assert f"NOT IN YOUR FILE  {SID} 2026-12-25" in out and "ALL FORECASTS MATCH" not in out, out


def test_a_series_left_out_of_the_file_fails(tmp_path, capsys):
    a = [forecast(SID, d, "America/Mexico_City") for d in days(2)]
    b = [forecast(SID_BCA, d, "America/Tijuana") for d in days(2)]
    assert check(tmp_path, a + b, a, key_series=[SID, SID_BCA]) == 1
    out = capsys.readouterr().out
    assert f"{SID_BCA}: 0 of 2 sealed days covered" in out and "missing from your file" in out, out
    assert "ALL FORECASTS MATCH" not in out


def test_period_can_be_narrowed(tmp_path, capsys):
    fs = [forecast(SID, d, "America/Mexico_City") for d in days(3)]
    assert check(tmp_path, fs, fs[:2], "--to", "2026-12-25") == 0
    assert f"{SID}: 2 of 2 sealed days covered" in capsys.readouterr().out
    assert check(tmp_path, fs, fs[1:], "--from", "2026-12-25") == 0


def test_series_of_another_client_are_not_owed(tmp_path):
    a = [forecast(SID, d, "America/Mexico_City") for d in days(2)]
    b = [forecast(SID_BCA, d, "America/Tijuana") for d in days(2)]
    assert check(tmp_path, a + b, a) == 0   # no key for SID_BCA: not yours


# --- bad input: one line on stderr, exit 2 -----------------------------------------------------

def one_line_error(capsys) -> str:
    cap = capsys.readouterr()
    assert "Traceback" not in cap.err and len(cap.err.strip().splitlines()) == 1, cap.err
    return cap.err


def bad_csv(tmp_path, capsys, column: str, value: str) -> str:
    fs = [forecast(SID, date(2026, 12, 24), "America/Mexico_City")]
    write_site(tmp_path / "site", fs)
    fpath, kpath = write_client(tmp_path, fs)
    target = kpath if column == "key_hex" else fpath
    rows = list(csv.DictReader(open(target, newline="")))
    rows[0][column] = value
    with open(target, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    assert C.main(["--site", str(tmp_path / "site"), "--keys", str(kpath), "--forecasts", str(fpath)]) == 2
    return one_line_error(capsys)


def test_bad_hour_of_day(tmp_path, capsys):
    assert "hour_of_day" in bad_csv(tmp_path, capsys, "hour_of_day", "one")


def test_bad_key(tmp_path, capsys):
    assert "key_hex" in bad_csv(tmp_path, capsys, "key_hex", "not-hex")


def test_bad_date(tmp_path, capsys):
    assert "target" in bad_csv(tmp_path, capsys, "target", "24/12/2026")


def test_unknown_time_zone(tmp_path, capsys):
    assert "tz" in bad_csv(tmp_path, capsys, "tz", "Mars/Olympus")


def test_byte_order_mark_is_accepted(tmp_path):
    fs = [forecast(SID, date(2026, 12, 24), "America/Mexico_City")]
    write_site(tmp_path / "site", fs)
    fpath, kpath = write_client(tmp_path, fs)
    fpath.write_bytes(b"\xef\xbb\xbf" + fpath.read_bytes())   # Excel's "CSV UTF-8"
    assert C.main(["--site", str(tmp_path / "site"), "--keys", str(kpath), "--forecasts", str(fpath)]) == 0


def test_malformed_gate_file(tmp_path, capsys):
    fs = [forecast(SID, date(2026, 12, 24), "America/Mexico_City")]
    write_site(tmp_path / "site", fs)
    p = tmp_path / "site" / "gates" / "sin.d-2" / "2026-12-22.txt"
    p.write_text(p.read_text() + "a line with too many words in it\n")
    fpath, kpath = write_client(tmp_path, fs)
    assert C.main(["--site", str(tmp_path / "site"), "--keys", str(kpath), "--forecasts", str(fpath)]) == 2
    assert "gates/sin.d-2/2026-12-22.txt" in one_line_error(capsys)


def test_wrong_site_address(tmp_path, capsys):
    fs = [forecast(SID, date(2026, 12, 24), "America/Mexico_City")]
    fpath, kpath = write_client(tmp_path, fs)
    assert C.main(["--site", str(tmp_path / "nowhere"), "--keys", str(kpath), "--forecasts", str(fpath)]) == 2
    assert "no declaration" in one_line_error(capsys)


def test_missing_input_file(tmp_path, capsys):
    assert C.main(["--site", str(tmp_path), "--keys", str(tmp_path / "k.csv"), "--forecasts", str(tmp_path / "f.csv")]) == 2
    assert "k.csv" in one_line_error(capsys)


# --- continuity for your series: a gate that has passed must have sealed your series (22 Dec) -----

def declare_gate(tmp: Path, start: str = "2026-12-24") -> None:
    """Rewrite the declaration with the gate's time, as the record declares it, and SID's start date."""
    (tmp / "site" / "declarations" / "0001.txt").write_text(
        "vispera-declarations-v1\n"
        'gate {"gate_id":"sin.d-2","lead_days":2,"time":"19:00","tz":"America/Mexico_City"}\n'
        f'series {{"gate_id":"sin.d-2","series_id":"{SID}","start_date":"{start}"}}\n')


def test_a_missing_hash_file_after_its_gate_is_a_gap(tmp_path, capsys):
    fs = [forecast(SID, d, "America/Mexico_City") for d in days(3)]
    write_site(tmp_path / "site", fs)
    declare_gate(tmp_path)
    (tmp_path / "site" / "gates" / "sin.d-2" / "2026-12-23.txt").unlink()   # delivery day 25 Dec
    fpath, kpath = write_client(tmp_path, fs[:1] + fs[2:])
    args = ["--site", str(tmp_path / "site"), "--keys", str(kpath), "--forecasts", str(fpath)]
    assert C.main(args + ["--now", "2026-12-31T00:00Z", "--to", "2026-12-26"]) == 1
    out = capsys.readouterr().out
    assert f"GAP  {SID} 2026-12-25: gates/sin.d-2/2026-12-23.txt is not on the site" in out, out
    assert "THE RECORD HAS GAPS FOR YOUR SERIES" in out and f"{SID}: 2 of 2 sealed days covered; 1 gap" in out, out
    # before that gate (19:00 Mexico City on 23 Dec = 01:00 UTC on 24 Dec), the day is not owed yet
    assert C.main(args + ["--now", "2026-12-24T00:59Z", "--to", "2026-12-25"]) == 0


def test_a_hash_file_without_your_series_line_is_a_gap(tmp_path, capsys):
    fs = [forecast(SID, d, "America/Mexico_City") for d in days(2)]
    other = [forecast("vispera.mx.prices-mda.sin.zona.durango.pnd.d-2", days(2)[1], "America/Mexico_City")]
    write_site(tmp_path / "site", fs[:1] + other)
    declare_gate(tmp_path)
    fpath, kpath = write_client(tmp_path, fs[:1])
    assert C.main(["--site", str(tmp_path / "site"), "--keys", str(kpath), "--forecasts", str(fpath),
                   "--now", "2026-12-31T00:00Z", "--to", "2026-12-25"]) == 1
    assert f"GAP  {SID} 2026-12-25: no line for it in gates/sin.d-2/2026-12-23.txt" in capsys.readouterr().out


def test_days_before_the_series_start_are_not_owed(tmp_path):
    fs = [forecast(SID, d, "America/Mexico_City") for d in days(2, date(2026, 12, 25))]
    write_site(tmp_path / "site", fs)
    declare_gate(tmp_path, start="2026-12-25")
    fpath, kpath = write_client(tmp_path, fs)
    assert C.main(["--site", str(tmp_path / "site"), "--keys", str(kpath), "--forecasts", str(fpath),
                   "--now", "2026-12-31T00:00Z", "--to", "2026-12-26"]) == 0


def test_keys_for_an_undeclared_series_get_their_own_verdict(tmp_path, capsys):
    fs = [forecast(SID, d, "America/Mexico_City") for d in days(1)]
    assert check(tmp_path, fs, fs, key_series=[SID, "vispera.mx.prices-mda.sin.zona.durango.pnd.d-2"]) == 1
    out = capsys.readouterr().out
    assert "SOME SERIES IN YOUR KEYS FILE ARE NOT DECLARED ON THE SITE" in out
    assert "SOME SEALED DAYS ARE NOT IN YOUR FILE" not in out, out
