# Guide: check your forecasts, step by step

This guide shows how to check that the forecasts Genau delivered to you are the ones sealed in
the Víspera record. Plan about one hour the first time. The program itself runs in seconds to
minutes.

You start with an example that ships with this repository. It passes. Then you break it on
purpose, to see a failure. Then you run the check on your own files.

The program prints "gate file". This guide says "hash file". They are the same thing: the file
published at each gate, with one line per series.

## 1. What you need

- Python 3.10 or later. Nothing else: the program uses the standard library only.
- This repository, or just the file `vispera_check.py`.
- For your own check, three things from Genau:
  - your series keys, `keys.csv`;
  - the forecasts Genau delivered, `forecasts.csv`;
  - the address of the record: `https://vispera.genau-ai.com`.
- For a plant's series, also `terms.json`, `files.csv` and your copies of the order files
  (section 6.3).

The record's public site is not live yet. So the example uses a local copy of a record, in
`examples/site/`. The program reads a local folder and a web address the same way.

## 2. Install

Get the code:

    git clone https://github.com/Genau-AI/vispera-check
    cd vispera-check

All commands in this guide run from that folder.

**With plain Python.** Nothing to install. Run the file:

    python vispera_check.py --help

**With uv.** If you use [uv](https://docs.astral.sh/uv/), the same program is also a command:

    uv run vispera-check --help

The two forms take the same options and print the same output.

**On Windows.** Two things differ:

- Python on Windows has no time-zone data. Install it once: `python -m pip install tzdata`.
  Without it, every row fails with `tz: cannot read 'America/Mexico_City'`.
- The command may be `py` instead of `python`. Forward slashes in paths work, as in this guide.
  In PowerShell, write each command on one line.

## 3. A 5-minute example that passes

The folder `examples/` holds a small record and the files of a made-up client:

| Path | What it is |
|---|---|
| `examples/site/` | A local copy of a record: one declaration and eight hash files. |
| `examples/keys.csv` | The client's series keys: two price series, December 2026. |
| `examples/forecasts.csv` | The forecasts delivered: both series, 24 to 26 December 2026. |

The keys are test keys. They open nothing in the real record.

Run:

    python vispera_check.py --site examples/site --keys examples/keys.csv --forecasts examples/forecasts.csv --to 2026-12-26

You see exactly this:

```text
OK        example.mx.prices-mda.bca.zona.tijuana.pnd.d-1 2026-12-24 (forecast)
OK        example.mx.prices-mda.bca.zona.tijuana.pnd.d-1 2026-12-25 (forecast)
OK        example.mx.prices-mda.bca.zona.tijuana.pnd.d-1 2026-12-26 (forecast)
OK        example.mx.prices-mda.sin.zona.monterrey.pnd.d-2 2026-12-24 (forecast)
OK        example.mx.prices-mda.sin.zona.monterrey.pnd.d-2 2026-12-25 (forecast)
OK        example.mx.prices-mda.sin.zona.monterrey.pnd.d-2 2026-12-26 (forecast)

Gate files used, and the entry each one gives (vispera-audit checks they are logged):
  2b610916947135104eb9654a9c61ac23824dfc90df9229c0066ac8ab4f168df8  gates/bca.d-1/2026-12-23.txt
  27b516429ac5c735c302b6f1ca74ffe17017ebd5000f7619f111c1c2ec339cc8  gates/bca.d-1/2026-12-24.txt
  094657de5cc9adf614b87243841d725570ea7161ef4abab29f47465f981448c4  gates/bca.d-1/2026-12-25.txt
  430a14ff661421dddc6bd230166a4419fc9f9e6d1ddc3c64cb0599e9d09d1a2b  gates/sin.d-2/2026-12-22.txt
  149b04a001341a879effb5f98382f188818a26356fe6706603b54d5fa796cb37  gates/sin.d-2/2026-12-23.txt
  d0045c67c808f422c5e7baaba0501a01da8f511e643f9bd9d32990bbad04379f  gates/sin.d-2/2026-12-24.txt

Coverage: every sealed day of the months in your keys file, to 2026-12-26
  example.mx.prices-mda.bca.zona.tijuana.pnd.d-1: 3 of 3 sealed days covered
  example.mx.prices-mda.sin.zona.monterrey.pnd.d-2: 3 of 3 sealed days covered

ALL FORECASTS MATCH
```

The exit code is 0. Check it with `echo $?` (Linux, macOS) or `echo $LASTEXITCODE` (PowerShell).

What happened, in four parts:

1. One line per series and delivery day of your file. `OK` means the salted hash of your forecast
   is on the series' line of the hash file. `(forecast)` is the kind written on that line.
2. Each hash file used, with its SHA-256. That SHA-256 is the entry Genau logged in the public
   logs.
3. The coverage. For each series in your keys file, it counts the days sealed in the record. Each
   one must be in your file. `--to 2026-12-26` stops the count at the example's last day. Without
   it, the days after the 26th would be gaps once their gates have passed: the example record
   stops there.
4. The verdict, on the last line.

Note the lead times. The Monterrey series is `d-2`: its forecast for the 24th is in the hash file
of the 22nd. The Tijuana series is `d-1`: its forecast for the 24th is in the hash file of the
23rd.

## 4. The same example, failing

### 4.1 One value changed

`examples/forecasts-one-value-changed.csv` is the same file with one value changed. On row 2,
`997.92` became `997.93`. You can also make this file yourself: copy `forecasts.csv` and edit
that value in a text editor.

    python vispera_check.py --site examples/site --keys examples/keys.csv --forecasts examples/forecasts-one-value-changed.csv --to 2026-12-26

```text
OK        example.mx.prices-mda.bca.zona.tijuana.pnd.d-1 2026-12-24 (forecast)
OK        example.mx.prices-mda.bca.zona.tijuana.pnd.d-1 2026-12-25 (forecast)
OK        example.mx.prices-mda.bca.zona.tijuana.pnd.d-1 2026-12-26 (forecast)
MISMATCH  example.mx.prices-mda.sin.zona.monterrey.pnd.d-2 2026-12-24: hash differs
OK        example.mx.prices-mda.sin.zona.monterrey.pnd.d-2 2026-12-25 (forecast)
OK        example.mx.prices-mda.sin.zona.monterrey.pnd.d-2 2026-12-26 (forecast)

Gate files used, and the entry each one gives (vispera-audit checks they are logged):
  2b610916947135104eb9654a9c61ac23824dfc90df9229c0066ac8ab4f168df8  gates/bca.d-1/2026-12-23.txt
  27b516429ac5c735c302b6f1ca74ffe17017ebd5000f7619f111c1c2ec339cc8  gates/bca.d-1/2026-12-24.txt
  094657de5cc9adf614b87243841d725570ea7161ef4abab29f47465f981448c4  gates/bca.d-1/2026-12-25.txt
  430a14ff661421dddc6bd230166a4419fc9f9e6d1ddc3c64cb0599e9d09d1a2b  gates/sin.d-2/2026-12-22.txt
  149b04a001341a879effb5f98382f188818a26356fe6706603b54d5fa796cb37  gates/sin.d-2/2026-12-23.txt
  d0045c67c808f422c5e7baaba0501a01da8f511e643f9bd9d32990bbad04379f  gates/sin.d-2/2026-12-24.txt

Coverage: every sealed day of the months in your keys file, to 2026-12-26
  example.mx.prices-mda.bca.zona.tijuana.pnd.d-1: 3 of 3 sealed days covered
  example.mx.prices-mda.sin.zona.monterrey.pnd.d-2: 3 of 3 sealed days covered

SOME FORECASTS DO NOT MATCH
```

The exit code is 1. One cent in one hour is enough. The hash covers every hour of the day, so the
program cannot say which hour differs. It names the series and the day.

### 4.2 One day left out

`examples/forecasts-one-day-left-out.csv` is the same file without the Tijuana forecast for 25
December. Every forecast left in the file matches. The check still fails:

    python vispera_check.py --site examples/site --keys examples/keys.csv --forecasts examples/forecasts-one-day-left-out.csv --to 2026-12-26

```text
OK        example.mx.prices-mda.bca.zona.tijuana.pnd.d-1 2026-12-24 (forecast)
OK        example.mx.prices-mda.bca.zona.tijuana.pnd.d-1 2026-12-26 (forecast)
OK        example.mx.prices-mda.sin.zona.monterrey.pnd.d-2 2026-12-24 (forecast)
OK        example.mx.prices-mda.sin.zona.monterrey.pnd.d-2 2026-12-25 (forecast)
OK        example.mx.prices-mda.sin.zona.monterrey.pnd.d-2 2026-12-26 (forecast)

Gate files used, and the entry each one gives (vispera-audit checks they are logged):
  2b610916947135104eb9654a9c61ac23824dfc90df9229c0066ac8ab4f168df8  gates/bca.d-1/2026-12-23.txt
  094657de5cc9adf614b87243841d725570ea7161ef4abab29f47465f981448c4  gates/bca.d-1/2026-12-25.txt
  430a14ff661421dddc6bd230166a4419fc9f9e6d1ddc3c64cb0599e9d09d1a2b  gates/sin.d-2/2026-12-22.txt
  149b04a001341a879effb5f98382f188818a26356fe6706603b54d5fa796cb37  gates/sin.d-2/2026-12-23.txt
  d0045c67c808f422c5e7baaba0501a01da8f511e643f9bd9d32990bbad04379f  gates/sin.d-2/2026-12-24.txt

Coverage: every sealed day of the months in your keys file, to 2026-12-26
  example.mx.prices-mda.bca.zona.tijuana.pnd.d-1: 2 of 3 sealed days covered
NOT IN YOUR FILE  example.mx.prices-mda.bca.zona.tijuana.pnd.d-1 2026-12-25: sealed, but not in your file
  example.mx.prices-mda.sin.zona.monterrey.pnd.d-2: 3 of 3 sealed days covered

ALL FORECASTS IN YOUR FILE MATCH
SOME SEALED DAYS ARE NOT IN YOUR FILE
```

The exit code is 1. This is on purpose. A forecast was sealed for that day. If it was bad, it
could have been left out of what you received. The coverage makes that visible.

## 5. Your own check

Put your three files in one folder. Then run, on one line:

    python vispera_check.py --site https://vispera.genau-ai.com --keys keys.csv --forecasts forecasts.csv

Read the result as in section 7.

**Several delivery files.** The program takes one forecast file. If Genau delivered one file per
day, join them into one. Keep a single header line, at the top.

**Part of a month.** The coverage counts every sealed day of each month in your keys file. To
count only some days, give delivery days:

    python vispera_check.py --site https://vispera.genau-ai.com --keys keys.csv --forecasts forecasts.csv --from 2026-12-24 --to 2026-12-26

`--from` and `--to` change the coverage only. Every row of your forecast file is still checked.

**Which days are owed.** A day counts once its gate has passed, from the series' start date to its
retirement, if any. The gate's time is in the declaration. To judge at another time than now, give
`--now`, for example `--now 2026-12-26T12:00Z`.

## 6. Input files

All files are CSV or JSON, in UTF-8. Commas separate the columns. The header must be exactly the
one shown, in this order. A byte-order mark is fine: Excel's "CSV UTF-8" adds one.

### 6.1 `keys.csv`: your series keys

    series_id,month,key_hex
    example.mx.prices-mda.sin.zona.monterrey.pnd.d-2,2026-12,e99063b019e5228737e8550dc2fae014f5ba8c20a17b251497d9f4faaacdaee5

| Column | Format |
|---|---|
| `series_id` | The series, as Genau names it. |
| `month` | `YYYY-MM`. One key opens one series for one month. |
| `key_hex` | The series key: 64 hexadecimal characters (32 bytes). |

One row per series and month. The keys file also sets what the coverage expects. Each series and
month in it must be fully in your forecast file. Keep your keys private: with them, anyone can
test guesses of your forecasts against the record.

### 6.2 `forecasts.csv`: the forecasts delivered

    series_id,target,tz,source,hour_of_day,hour,value
    example.mx.prices-mda.sin.zona.monterrey.pnd.d-2,2026-12-24,America/Mexico_City,forecast,1,2026-12-24T00:00,997.92

One row per series, delivery day and market hour.

| Column | Format |
|---|---|
| `series_id` | The series. Its third part gives the kind, and so the decimals (below). |
| `target` | The delivery day, `YYYY-MM-DD`. |
| `tz` | The time zone of the market, for example `America/Mexico_City` or `America/Tijuana`. |
| `source` | `forecast`, or the name of the fallback Genau used that day, as Genau wrote it. |
| `hour_of_day` | 1, 2, 3... in order, without a gap. |
| `hour` | The local start of the hour, `YYYY-MM-DDTHH:MM`. |
| `value` | The forecast value, with a dot for decimals. |

Rules the program enforces:

- A day has every hour of the day in its time zone. That is 24 rows, or 23 and 25 on the days
  the clock changes. On a 25-hour day, the repeated hour appears twice.
- One source per series and day.
- Values are rounded half-up from the text, never through a float. The number of decimals depends
  on the kind: `prices-mda` 2, `dispatch` 5, `reservas` 2, `horas-criticas` 3 (a fraction from 0
  to 1), a plant's series 5. So `997.9` and `997.90` are the same value.

These rows are what the program hashes. Keep them as Genau delivered them.

### 6.3 A plant's series: `--terms`, `--files`, `--folder`

This section is for a record that declares hidden series (Genau's public record has none). A
plant's series has a hidden id: `<prefix>.planta-<id>.serie-<id>`. The record does not say what
it is. Its declaration holds only `SHA-256(salt || terms)`. For these series, Genau gives you
three more things.

**`terms.json`**: the terms of each series, and their salts. A JSON list:

```json
[
  {
    "series_id": "example.planta-0a1b2c3d.serie-00000001",
    "terms": "{\"gate_id\":\"sin.d-1\",\"horizon\":\"d-1\",\"kind\":\"battery-plan\",\"series_id\":\"example.planta-0a1b2c3d.serie-00000001\",\"start_date\":\"2026-12-24\"}",
    "salt_hex": "581799e9634e2298187e89b805033f87b458a72dc5d4ac6f873f6c1e7a27fb7b"
  }
]
```

`terms` is a JSON text inside a string. It is hashed as it is, byte for byte, so do not reformat
it. The program checks two things. `SHA-256(salt || terms)` must be the declared hash. And the
terms' `series_id`, `gate_id` and `start_date` must be the declared ones.

**`files.csv`**: the order files that were stamped. One row per file:

    series_id,target,tz,source,file_name,file_sha256,file_size,sent_at,audience
    example.planta-0a1b2c3d.serie-00000002,2026-12-24,America/Mexico_City,forecast,order-2026-12-24.csv,4a2da20c87b6ccb019d8bf0bc23a47b1c8e117f64ebff9cc9850b06bfe12ca05,48,2026-12-23T13:35:00+00:00,live

| Column | Format |
|---|---|
| `series_id`, `target`, `tz`, `source` | As in `forecasts.csv`. |
| `file_name` | The name of the order file. |
| `file_sha256` | The SHA-256 of the file, in hexadecimal. |
| `file_size` | Its size in bytes. |
| `sent_at` | When it was sent, an ISO 8601 time with its offset. |
| `audience` | Who it was sent to, as Genau wrote it. |

These fields are hashed as text, so keep them as Genau wrote them. Each row is checked like a forecast day.
Its salted hash must be on the series' line of the hash file.

**`--folder`**: a folder with your own copies of those order files. The program finds each file
by its `file_name` and checks its SHA-256 against `file_sha256`. `--folder` needs `--files`.

The example in `examples/plant/` has all three:

    python vispera_check.py --site examples/site --keys examples/plant/keys.csv --forecasts examples/plant/forecasts.csv --terms examples/plant/terms.json --files examples/plant/files.csv --folder examples/plant/copies --to 2026-12-26

```text
OK        file order-2026-12-24.csv
OK        terms example.planta-0a1b2c3d.serie-00000001: battery-plan d-1
OK        terms example.planta-0a1b2c3d.serie-00000002: order-file d-1
OK        example.planta-0a1b2c3d.serie-00000001 2026-12-24 (forecast)
OK        example.planta-0a1b2c3d.serie-00000001 2026-12-25 (forecast)
OK        example.planta-0a1b2c3d.serie-00000002 2026-12-24 (forecast)

Gate files used, and the entry each one gives (vispera-audit checks they are logged):
  02a21de8bdaf0e1161095818ae54bb1f58df2145c860ebb6685fa8b55246f26e  gates/sin.d-1/2026-12-23.txt
  7f17ff066c5fc1c1944fdc715b0939c45ba0c6c1810d176d70637fbec1240723  gates/sin.d-1/2026-12-24.txt

Coverage: every sealed day of the months in your keys file, to 2026-12-26
  example.planta-0a1b2c3d.serie-00000001: 2 of 2 sealed days covered
  example.planta-0a1b2c3d.serie-00000002: 1 of 1 sealed day covered

ALL FORECASTS MATCH
```

The exit code is 0. The `file` and `terms` lines come first. The `OK` lines below them are the
forecast days and the order files.

### 6.4 The site

`--site` takes a web address or a local folder. The program reads two kinds of file from it:

| Path | What it is |
|---|---|
| `declarations/0001.txt`, `0002.txt`... | The declarations. A `gate {...}` line per gate, and a `series {...}` line per series with its `gate_id`. |
| `gates/<gate_id>/<YYYY-MM-DD>.txt` | One hash file per gate and gate day. |

A hash file looks like this (`examples/site/gates/sin.d-2/2026-12-22.txt`):

    vispera-gate-v1
    gate_id=sin.d-2
    gate=2026-12-22T19:00-06:00
    deadline=2026-12-22T19:00-06:00
    example.mx.prices-mda.sin.zona.monterrey.pnd.d-2 2026-12-24 forecast e90af39eda45d9ccee96a0c52d2d009ba14c62a216d09407b5d0d4b78d9dbee3

Each line after the header is `<series_id> <delivery day> <kind> <salted hash>`. A line with kind
`none` and hash `-` means nothing was sealed for that series and day.

## 7. Reading the output

The output has up to five parts, in this order:

1. For a plant's series only: one line per order file (`file`) and per terms (`terms`).
2. One line per series and delivery day of your files.
3. The hash files used, each with its SHA-256.
4. The coverage: one line per series of your keys file, then the days missing from your file.
5. The verdict: `ALL FORECASTS MATCH`, or one or two lines that say what failed.

Each result line starts with one of these words:

| Word | What it means | What to do |
|---|---|---|
| `OK` | The salted hash of this day is on the series' line, with the same kind. For `file` and `terms`, they are the stamped or declared ones. | Nothing. |
| `MISMATCH` ... `hash differs` | The hash of the day in your file is not the one sealed. Your file is not the forecast Genau sealed for that day. | First check your file was not edited, for example by Excel (section 9). Then send the line to Genau. |
| `MISMATCH` ... `(none)` | The hash file says nothing was sealed for this day. You hold a forecast the record does not cover. | Send the line to Genau. |
| `MISMATCH  file` | Your copy of an order file is not in `--folder`, or its SHA-256 is not the stamped one. | Check the file name and that you used the copy you received. |
| `MISMATCH  terms` | The terms Genau gave you are not the declared ones. | Send the line to Genau. |
| `NO LINE` | The hash file exists, but has no line for this series and day. Nothing was sealed for it. | Check the day is after the series' start date. Otherwise send the line to Genau. |
| `NO GATE` | The hash file where this day should be is not on the site. | Check `--site`. A hash file is published at its gate, before the delivery day. If the gate has passed, send the line to Genau. |
| `NO KEY` | Your keys file has no key for this series and month. | Ask Genau for the key. |
| `NOT DECLARED` | No declaration on the site holds this series. | Check `--site` and the series id. Then ask Genau. |
| `NOT IN YOUR FILE` | A forecast was sealed for this day, but the day is not in your file. | Find the delivery of that day and add it to your file. If you never received it, ask Genau. |
| `MISSING` | You hold keys for this series, but none of its sealed days is in your file. Each day is also listed as `NOT IN YOUR FILE`. | Add the series' deliveries. If you hold keys for a series you do not receive, remove its rows from `keys.csv`. |
| `GAP` | The gate of this day has passed, and the series had started, but its hash file is not on the site, or has no line for the series. The record has a gap. | Check `--site`. Then send the line to Genau: the public audit shows the same gap. |
| `NO TERMS` | You hold keys for a series declared only by the hash of its terms, but your `--terms` file does not hold its terms (or no `--terms` was given). | Ask Genau for the terms and their salt. |

The coverage line `X of Y sealed days covered` counts the days with a forecast line in the record.
Days with a `none` line are counted apart, as `; N none (nothing sealed)`. They do not fail this
check. The public audit counts them as missed days.

The verdict lines:

| Line | Meaning |
|---|---|
| `ALL FORECASTS MATCH` | Every line is `OK`, and every sealed day is in your file. |
| `SOME FORECASTS DO NOT MATCH` | At least one `MISMATCH`, `NO LINE`, `NO GATE`, `NO KEY` or `NOT DECLARED`. |
| `ALL FORECASTS IN YOUR FILE MATCH` | Every day in your file matches, but the coverage failed. A second line follows. |
| `SOME SEALED DAYS ARE NOT IN YOUR FILE` | At least one `NOT IN YOUR FILE` or `MISSING`. |
| `SOME SERIES IN YOUR KEYS FILE ARE NOT DECLARED ON THE SITE` | You hold keys for a series no declaration holds (`NOT DECLARED` in the coverage). |
| `THE RECORD HAS GAPS FOR YOUR SERIES` | At least one `GAP`. |
| `SOME TERMS DO NOT MATCH OR ARE MISSING` | At least one `MISMATCH  terms` or `NO TERMS`. |

## 8. Exit codes and run time

| Exit | Meaning |
|---|---|
| 0 | Every forecast matches, and every sealed day is in your file. |
| 1 | A forecast does not match, or a sealed day or series is missing from your file. |
| 2 | Bad input. One line starting `ERROR:` goes to stderr, and nothing to stdout. A bad option prints the usage instead. |

Use the exit code in a script. Do not parse the text: its wording may change.

Run time, measured on a laptop with a local site:

| Check | Time |
|---|---|
| The example in section 3 (6 forecast days) | 0.1 s |
| 30 series for 31 days (22,320 rows) | 0.4 s |

Against the web site, the time is mostly downloads. The program fetches each hash file once, one
after the other. That is about one request per gate and day of each month in your keys file,
plus the declarations. For one gate and one month, that is 33 requests. At 0.1 to 0.5 s each, a
month takes 3 to 16 s for each gate the declarations hold. This is an estimate: the site is not live
yet.

## 9. Troubleshooting

Errors on bad input end with exit 2. The message names the file, the row and the column.

| Message | Cause and fix |
|---|---|
| `the header must be series_id,target,tz,...` | The header is not exactly this one. A common cause: Excel in Spanish or French saves with `;`. Save with commas, or use a text editor. |
| `row 2: target: cannot read '24/12/2026'` | Excel changed the date format. Dates must be `YYYY-MM-DD`. |
| `row 2: 7 columns expected` | A row has a different number of columns. Often a decimal comma: `997,92` instead of `997.92`. |
| `the hours are not those of the day in America/Mexico_City` | The `hour` column is not the local start of every hour, for example `2026-12-24 00:00` without the `T`. |
| `hour_of_day must run 1, 2, 3... without a gap` | An hour of a day is missing. |
| `two sources in one file` | One series and day appear with two `source` values. Keep the one Genau delivered last. |
| `tz: cannot read 'America/Mexico_City'` | On Windows: install `tzdata` (section 2). |
| `key_hex: cannot read` | The key is not hexadecimal. Copy it again from what Genau sent. |
| `no declaration and no gate file at ...: is it the record's address?` | `--site` is wrong. Check the address or the folder. |
| `URLError: ...` | The site cannot be reached. Check the address and your network or proxy. |
| `FileNotFoundError: ...` | A file given on the command line does not exist. Check the path. |

Do not open and save the forecast file in Excel. Excel can change dates, hours and decimals. The
program then rejects the file, or it reports `MISMATCH`. Open it in a text editor instead, or
import the columns as text.

## 10. What this check does not prove

This program proves two things, about the site you gave it:

- each forecast in your file gives a salted hash, and that hash is in the right hash file;
- each day sealed for your series, in the months of your keys file, is in your file;
- each day of your series whose gate has passed has its hash file and its line (no `GAP`).

It does not prove when the hash files were published. It does not prove that they were logged
once, before each gate, and that no day is missing without showing as a gap. That is the public audit, open to
anyone without a key: [`vispera-audit`](https://github.com/Genau-AI/vispera-audit). The SHA-256
of each hash file, printed by this program, is the entry the audit finds in the logs.

It does not say anything about the accuracy of the forecasts.

## 11. Rebuild the example

The files in `examples/` are made by a script, from the rules in `vispera_check.py`:

    python tools/make_example.py

The test `tests/test_example.py` checks that the files in `examples/` are the ones the script
makes. It runs every example command in this guide, and checks that the output shown here is the
real one.
