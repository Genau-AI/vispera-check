# vispera-check

Check that the forecasts Genau delivered to you are the ones it sealed, before the day they
predict, in the Víspera record.

One file, Python 3.10 or later, standard library only. Read it: it is short on purpose.

First time? [`doc/guide.md`](doc/guide.md) runs an example step by step, and explains each input file and result word.

## What you need

- **The record's public site**: `https://vispera.genau-ai.com`, or a local copy of it.
- **Your series keys**, from Genau: `keys.csv` with columns `series_id,month,key_hex`. A series key
  opens one series for one month, and nothing else.
- **The forecasts Genau delivered**: `forecasts.csv` with columns
  `series_id,target,tz,source,hour_of_day,hour,value`.

## Run

    python vispera_check.py --site https://vispera.genau-ai.com --keys keys.csv --forecasts forecasts.csv

It prints one line per forecast day in your file (`OK`, `MISMATCH`, `NO LINE`, `NO GATE`,
`NO KEY`, `NOT DECLARED`), then the SHA-256 of each hash file it used.

Then the coverage. For each series and month in your keys file, it reads every hash file of the
month and counts the days sealed for that series: `X of Y sealed days covered`. Each sealed day
must be in your file; one that is not is listed as `NOT IN YOUR FILE`, and a series you hold
keys for but that is absent from your file as `MISSING`. So a bad day cannot be left out of what
you were given. A day whose gate has passed, from the series' start date, must have its hash file
and its line: one that does not is a `GAP` in the record. Days with a `none` line (nothing sealed)
are counted apart. To check part of a
month, give `--from YYYY-MM-DD` and `--to YYYY-MM-DD` (delivery days).

| Exit | |
|---|---|
| 0 | every forecast matches, and every sealed day is in your file: `ALL FORECASTS MATCH` |
| 1 | a forecast does not match; a sealed day or series is missing from your file; a gap in the record for your series; a plant's terms missing or not the declared ones |
| 2 | bad input: a file that does not read, a wrong site address, a malformed hash file (one line on stderr) |

A CSV saved by Excel as "CSV UTF-8" (with a byte-order mark) is fine. On Windows, `zoneinfo`
needs the time-zone data: `pip install tzdata` once.

The program prints "gate file" for what this page calls the hash file.

## What it checks

For each series and delivery day:

1. It rebuilds the hashed bytes of the forecast from your file (format `vispera-forecast-v3`:
   one line per market hour, 23, 24 or 25 of them; values with the kind's decimals, rounded half-up
   from the text, never through a float: prices 2, dispatch 5, reserves 2, critical-hour probability 3).
2. `salt = HMAC-SHA256(series key, delivery day YYYY-MM-DD)`.
3. `s = SHA-256(salt || forecast bytes)`.
4. `s` must be on the series' line of that day's hash file,
   `gates/<gate_id>/<delivery day - N>.txt`, with the same kind (`forecast` or the fallback named
   in your file). The series' `gate_id` is the one the declarations on the site give
   (`declarations/0001.txt`...), for example `sin.d-2`.

Without the salt, the published hash says nothing about the forecast. With it, only the
forecast Genau sealed gives that hash.

## What it does not check

That each hash file was logged once, before its gate. That is the
public audit, open to anyone without any key: [`vispera-audit`](https://github.com/Genau-AI/vispera-audit).
This program prints each hash file's SHA-256, the entry the audit finds in the logs.

## The code

Everything is in `vispera_check.py`. `doc/` lists every function and option. To rebuild it:

    uv run python tools/make_doc.py vispera_check.py --cli "uv run vispera-check"

## Tests

    uv run --with pytest pytest -q

## License

MIT, copyright (c) 2026 Genau AI LLC: see [`LICENSE`](LICENSE).

---

[Víspera](https://vispera.genau-ai.com) · [Genau](https://genau-ai.com) · [LinkedIn](https://www.linkedin.com/company/genau-ai)
