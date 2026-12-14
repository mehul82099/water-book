# water-book

An apartment's own water sub-meter ledger. The building says the water bill is
high and splits it equally; the meters say something else. This keeps each
flat's cumulative reading, works out what every flat actually used between two
dates, and puts them side by side in litres per person per day, with flags for
a flat that used nothing at all and a flat far above the building average.

Zero dependencies. Python 3.9+. Single file. Data lives in one JSON store
written with atomic replace.

## The itch

Razorpay's [Fix My Itch](https://razorpay.com/m/fix-my-itch/) initiative
lists (Real Estate category, itch score 89.5, verified on the live page on
2026-12-14):

> Why don't apartments have smart water sub-meters?

That list is AI-curated from crowdsourced problems; inclusion is not proof of
market demand. This repo is one small take on one entry. It does not read a
meter, talk to hardware, or settle a dispute. It gives a resident or a
committee one place to write down the readings and see what they say.

## What exists already

A dated look at the landscape (2026-12-14): apartment water metering is a
product category, mostly hardware plus software. A web search that day
surfaced Jogajog's meter-reading module, Avasa's water management and billing
for apartments, KeyMatrix's IoT utility billing for societies, SmarterHomes
(metering for buildings, with a Bangalore case study), Smart Sync
Technologies' residential water management, a WaterApp article on whether
individual water metering is practical, and an open-source project on GitHub,
Utkarsh2730/AquaLedger. By their titles and descriptions these install or
connect meters, bill residents, or discuss metering policy. None of them was
installed or tested for this note, so this repo does not compare features. It
makes no uniqueness claim. It differs only in scope, as far as their
descriptions go: free, offline, one file, no hardware, no account, no billing
or bill splitting, just readings a person types in, the consumption they
imply, and two flags.

## Install

Python 3.9 or newer. No dependencies, nothing to install:

```
curl -O https://raw.githubusercontent.com/mehul82099/water-book/main/water_book.py
python3 water_book.py --help
```

## Commands

Use `--file PATH` before the command to pick the store (default
`water-book.json` in the current folder). The store is created by the first
command that writes.

| Command | What it does |
|---|---|
| `flat NAME [--people N]` | add a flat, with how many people live there; the id is the name in lowercase with dashes |
| `reading FLAT --on D --kl X` | log a cumulative meter reading in kilolitres; prints `m1`, `m2`, ... |
| `report --from D --to D [--high-percent N] [FLAT]` | consumption per flat between two dates; read-only |

Rules, all explicit:

- A reading is the cumulative number on the meter, in kL with up to 3
  decimals. A reading cannot be below the flat's previous reading, and a flat
  gets one reading per date.
- Consumption = the last reading on or before `--to`, minus the last reading
  on or before `--from`. The days are the days between those two readings.
- If the flat has no reading on or before `--from`, its first reading inside
  the window is used and the row is flagged PARTIAL PERIOD, because it covers
  fewer days than the others.
- Litres per person per day = consumption / (people x days). A flat with no
  people set shows no per-person figure and is left out of the average.
- HIGH USE: above the building average by more than `--high-percent`
  (default 50).
- LEAK SUSPECT OR NO USE: the flat used nothing in the window and has people
  recorded.
- The building average includes flats that used nothing, so a zero-use flat
  pulls the average down. That is deliberate: it is shown as a flag, not
  hidden.
- Flats with no usable reading in the window are listed separately.
- Dates are passed in explicitly; the tool never reads the clock.

## A run

Quoted arguments are shown as typed in a shell; the output is verbatim from a
real run (error text goes to stderr and is shown after the command).

```
$ python3 water_book.py flat "A-101" --people 2
flat a-101: A-101, 2 people
$ python3 water_book.py flat "B-202" --people 3
flat b-202: B-202, 3 people
$ python3 water_book.py flat "C-303" --people 4
flat c-303: C-303, 4 people
$ python3 water_book.py flat "D-404" --people 1
flat d-404: D-404, 1 person
$ python3 water_book.py reading "A-101" --on 2026-12-01 --kl 120.000
reading m1 for a-101: 120.000 kL on 2026-12-01
$ python3 water_book.py reading "A-101" --on 2026-12-08 --kl 123.250
reading m2 for a-101: 123.250 kL on 2026-12-08
$ python3 water_book.py reading "B-202" --on 2026-12-01 --kl 98.000
reading m3 for b-202: 98.000 kL on 2026-12-01
$ python3 water_book.py reading "B-202" --on 2026-12-08 --kl 101.500
reading m4 for b-202: 101.500 kL on 2026-12-08
$ python3 water_book.py reading "C-303" --on 2026-12-01 --kl 55.000
reading m5 for c-303: 55.000 kL on 2026-12-01
$ python3 water_book.py reading "C-303" --on 2026-12-08 --kl 55.000
reading m6 for c-303: 55.000 kL on 2026-12-08
$ python3 water_book.py reading "D-404" --on 2026-12-03 --kl 10.000
reading m7 for d-404: 10.000 kL on 2026-12-03
$ python3 water_book.py reading "D-404" --on 2026-12-08 --kl 10.500
reading m8 for d-404: 10.500 kL on 2026-12-08
$ python3 water_book.py report --from 2026-12-01 --to 2026-12-08
water-book report 2026-12-01 to 2026-12-08
Only what you logged is counted. These are your own meter readings.

flat, used, days, per person per day:
  a-101 (A-101): 3.250 kL in 7 days, 232 L/person/day (2 people)
  b-202 (B-202): 3.500 kL in 7 days, 167 L/person/day (3 people)
  c-303 (C-303): 0.000 kL in 7 days, 0 L/person/day (4 people)
  d-404 (D-404): 0.500 kL in 5 days, 100 L/person/day (1 person)

building total: 7.250 kL across 4 flats
average per person per day: 125 L (flats with people set)

flags:
  ! HIGH USE: a-101 at 232 L per person per day, 86% above the building average
  ! LEAK SUSPECT OR NO USE: c-303 used nothing in 7 days with 4 people
  ! PARTIAL PERIOD: d-404 first reading is on 2026-12-03, so it covers 5 days
$ python3 water_book.py reading "A-101" --on 2026-12-09 --kl 120.000
error: reading 120.000 kL is below the previous reading 123.250 kL on 2026-12-08
```

The last command exits with code 2.

## Limits

- It records what you type. It does not read meters, connect to any device, or
  know the building's tariff, common-area use, or how the bill is split.
- It cannot tell a leak from an empty flat from a bypassed meter. It only says
  a flat used nothing while people are recorded there.
- Litres per person per day assumes the people count you entered is right.
- Reading dates differ per flat, so the day counts differ; the per-person
  figure is the comparable number, not the raw kilolitres.
- Readings are in kilolitres with up to 3 decimals, kept as whole litres.
- Single user, one local file. No sync, no backups, no encryption. Flat names,
  people counts and readings are stored in plain text in the JSON file.
- Durability is limited to this: the store is written to a temp file and
  swapped in with an atomic replace, so a failed write leaves the old store in
  place. This is tested. Nothing more is claimed.

## Tests

```
python -m unittest -v
```

27 tests, standard library only, no clock or timezone dependence. CI runs on
ubuntu-24.04 and windows-latest with Python 3.9 and 3.13.

## License

MIT. See LICENSE.
