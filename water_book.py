#!/usr/bin/env python3
"""water-book: an apartment's own water sub-meter ledger.

The building says the water bill is high and splits it equally. This keeps the
cumulative meter reading for each flat, works out what each flat actually used
between two dates, and puts the flats side by side: kilolitres, litres per
person per day, and flags for a flat using nothing at all and a flat far above
the building average.

Zero dependencies, Python 3.9+. Data is one JSON file, replaced atomically.
"""
import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime
from decimal import Decimal, InvalidOperation

DEFAULT_FILE = "water-book.json"


class BookError(Exception):
    pass


def parse_date(text):
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise BookError("bad date %r, use YYYY-MM-DD" % text)


def parse_kl(text):
    """Meter reading in kilolitres to whole litres. Up to 3 decimals."""
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise BookError("bad reading %r" % text)
    if not value.is_finite() or value < 0:
        raise BookError("reading must be zero or more: %r" % text)
    if value != value.quantize(Decimal("0.001")):
        raise BookError("reading has more than 3 decimals: %r" % text)
    return int(value * 1000)


def parse_people(text):
    try:
        value = int(text)
    except (TypeError, ValueError):
        raise BookError("bad people count %r, use a whole number" % text)
    if value < 0:
        raise BookError("people must be zero or more")
    return value


def parse_whole(text, label):
    try:
        value = int(text)
    except (TypeError, ValueError):
        raise BookError("bad %s %r, use a whole number" % (label, text))
    if value < 0:
        raise BookError("%s must be zero or more" % label)
    return value


def fmt_kl(litres):
    return "%.3f kL" % (litres / 1000.0)


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not s:
        raise BookError("name needs letters or digits")
    return s


def load(path):
    if not os.path.exists(path):
        return {"flats": {}, "readings": [], "next_reading": 1}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise BookError("cannot read %s: %s" % (path, exc))
    for key in ("flats", "readings", "next_reading"):
        if key not in data:
            raise BookError("%s is not a water-book file" % path)
    return data


def save(path, data):
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".water-book-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def find_flat(data, name):
    key = slug(name)
    if key not in data["flats"]:
        raise BookError("no flat %r, add it first" % name)
    return key


def cmd_flat(data, args):
    key = slug(args.name)
    if key in data["flats"]:
        raise BookError("flat %r already exists" % key)
    data["flats"][key] = {
        "name": args.name,
        "people": parse_whole(args.people, "people") if args.people is not None else None,
    }
    people = data["flats"][key]["people"]
    print("flat %s: %s%s" % (key, args.name,
                             ", " + people_text(people) if people is not None else ""))


def cmd_reading(data, args):
    key = find_flat(data, args.flat)
    on = parse_date(args.on)
    litres = parse_kl(args.kl)
    same_flat = [r for r in data["readings"] if r["flat"] == key]
    if any(r["date"] == on.isoformat() for r in same_flat):
        raise BookError("flat %r already has a reading on %s" % (key, on.isoformat()))
    if same_flat:
        latest = max(same_flat, key=lambda r: r["date"])
        if litres < latest["litres"]:
            raise BookError("reading %s is below the previous reading %s on %s"
                            % (fmt_kl(litres), fmt_kl(latest["litres"]), latest["date"]))
    reading_id = "m%d" % data["next_reading"]
    data["next_reading"] += 1
    data["readings"].append({
        "id": reading_id,
        "flat": key,
        "date": on.isoformat(),
        "litres": litres,
    })
    print("reading %s for %s: %s on %s" % (reading_id, key, fmt_kl(litres), on.isoformat()))


def flat_window(data, key, start, end):
    """Consumption for one flat between two dates, with its reading dates."""
    readings = sorted([r for r in data["readings"] if r["flat"] == key],
                      key=lambda r: r["date"])
    if not readings:
        return None
    before = [r for r in readings if parse_date(r["date"]) <= start]
    inside = [r for r in readings if parse_date(r["date"]) <= end]
    if not inside:
        return None
    finish = inside[-1]
    if before:
        baseline = before[-1]
        partial = False
    else:
        baseline = readings[0]
        partial = True
    days = (parse_date(finish["date"]) - parse_date(baseline["date"])).days
    if days <= 0:
        return None
    return {
        "baseline": baseline,
        "finish": finish,
        "litres": finish["litres"] - baseline["litres"],
        "days": days,
        "partial": partial,
    }


def people_text(count):
    return "%d person" % count if count == 1 else "%d people" % count


def per_person_day(litres, people, days):
    if not people or days <= 0:
        return None
    return litres / (people * days)


def cmd_report(data, args):
    start = parse_date(args.from_)
    end = parse_date(args.to)
    if end < start:
        raise BookError("--to %s is before --from %s" % (end.isoformat(), start.isoformat()))
    high_percent = parse_whole(args.high_percent, "high-percent") if args.high_percent else 50
    keys = sorted(data["flats"])
    if args.flat:
        keys = [find_flat(data, args.flat)]
    print("water-book report %s to %s" % (start.isoformat(), end.isoformat()))
    print("Only what you logged is counted. These are your own meter readings.")
    if not keys:
        print("no flats yet")
        return
    rows = []
    flags = []
    missing = []
    for key in keys:
        flat = data["flats"][key]
        window = flat_window(data, key, start, end)
        if window is None:
            missing.append((key, flat))
            continue
        ppd = per_person_day(window["litres"], flat["people"], window["days"])
        rows.append((key, flat, window, ppd))
    total = sum(row[2]["litres"] for row in rows)
    per_day = [(row[3], row[0]) for row in rows if row[3] is not None]
    average = sum(v for v, _ in per_day) / len(per_day) if per_day else None
    if rows:
        print("")
        print("flat, used, days, per person per day:")
        for key, flat, window, ppd in rows:
            line = "  %s (%s): %s in %d days" % (key, flat["name"], fmt_kl(window["litres"]),
                                                window["days"])
            if ppd is None:
                line += ", people not set"
            else:
                line += ", %d L/person/day (%s)" % (int(round(ppd)), people_text(flat["people"]))
            print(line)
        print("")
        print("building total: %s across %d flats" % (fmt_kl(total), len(rows)))
        if average is not None:
            print("average per person per day: %d L (flats with people set)" % int(round(average)))
        limit = average * (100 + high_percent) / 100.0 if average is not None else None
        for key, flat, window, ppd in rows:
            if window["partial"]:
                flags.append("PARTIAL PERIOD: %s first reading is on %s, so it covers %d days"
                             % (key, window["baseline"]["date"], window["days"]))
            if window["litres"] == 0 and flat["people"]:
                flags.append("LEAK SUSPECT OR NO USE: %s used nothing in %d days with %s"
                             % (key, window["days"], people_text(flat["people"])))
            if ppd is not None and limit is not None and ppd > limit:
                flags.append("HIGH USE: %s at %d L per person per day, %d%% above the building average"
                             % (key, int(round(ppd)),
                                int(round((ppd - average) / average * 100)) if average else 0))
    if missing:
        print("")
        print("no usable reading in this window:")
        for key, flat in missing:
            print("  %s (%s)" % (key, flat["name"]))
    if flags:
        print("")
        print("flags:")
        for flag in flags:
            print("  ! %s" % flag)


def build_parser():
    p = argparse.ArgumentParser(prog="water_book.py",
                                description="Apartment water sub-meter ledger.")
    p.add_argument("--file", default=DEFAULT_FILE, help="data file (default %s)" % DEFAULT_FILE)
    sub = p.add_subparsers(dest="command", required=True)

    f = sub.add_parser("flat", help="add a flat")
    f.add_argument("name")
    f.add_argument("--people", help="how many people live there")

    r = sub.add_parser("reading", help="log a cumulative meter reading")
    r.add_argument("flat")
    r.add_argument("--on", required=True, help="date YYYY-MM-DD")
    r.add_argument("--kl", required=True, help="cumulative reading in kilolitres")

    rp = sub.add_parser("report", help="consumption per flat between two dates")
    rp.add_argument("--from", dest="from_", required=True, help="start date YYYY-MM-DD")
    rp.add_argument("--to", required=True, help="end date YYYY-MM-DD")
    rp.add_argument("--high-percent", help="flag a flat this percent above the average (default 50)")
    rp.add_argument("flat", nargs="?", help="only this flat")
    return p


HANDLERS = {
    "flat": cmd_flat,
    "reading": cmd_reading,
    "report": cmd_report,
}


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        data = load(args.file)
        HANDLERS[args.command](data, args)
        if args.command in ("flat", "reading"):
            save(args.file, data)
    except BookError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
