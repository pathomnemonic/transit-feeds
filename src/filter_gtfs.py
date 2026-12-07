#!/usr/bin/env python3
"""Extract a single agency's GTFS feed from a national aggregate feed.

Keeps only the target agency and everything reachable from it:
agency -> routes -> trips -> stop_times -> stops (+ parent stations),
calendar/calendar_dates for kept services, plus shapes, frequencies,
transfers, pathways and feed_info rows that reference kept ids.

Stdlib only (zipfile, csv). Large members (stop_times, shapes) are
streamed row by row; no whole national CSV is loaded into memory.

Usage:
    python3 filter_gtfs.py INPUT.zip OUTPUT.zip \
        --agency-name GVB [--agency-id GVB] [--agency-id ...]

An agency row matches when its agency_name contains --agency-name
(case-insensitive) or its agency_id is one of the --agency-id values.
"""

import argparse
import csv
import io
import sys
import zipfile

REQUIRED = ["agency.txt", "routes.txt", "trips.txt", "stop_times.txt", "stops.txt"]


def member_names(zf):
    return {n.split("/")[-1]: n for n in zf.namelist() if not n.endswith("/")}


def read_rows(zf, names, filename):
    """Yield (header, row-dict) for a small member; returns list of dicts."""
    if filename not in names:
        return None, []
    with zf.open(names[filename]) as raw:
        text = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
        reader = csv.DictReader(text)
        rows = list(reader)
        return reader.fieldnames, rows


def write_rows(zout, filename, fieldnames, rows):
    if fieldnames is None:
        return
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    zout.writestr(filename, buf.getvalue().encode("utf-8"))


def stream_filter(zf, names, zout, filename, keep):
    """Stream a large member, writing rows where keep(row) is true.
    Returns the set of values collected by the callback side effects."""
    if filename not in names:
        return
    with zf.open(names[filename]) as raw:
        text = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
        reader = csv.DictReader(text)
        with zout.open(filename, "w") as out_raw:
            out = io.TextIOWrapper(out_raw, encoding="utf-8", newline="")
            writer = csv.DictWriter(out, fieldnames=reader.fieldnames,
                                    extrasaction="ignore")
            writer.writeheader()
            for row in reader:
                if keep(row):
                    writer.writerow(row)
            out.flush()
            out.detach()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--agency-name", required=True,
                    help="substring matched against agency_name (case-insensitive)")
    ap.add_argument("--agency-id", action="append", default=[],
                    help="exact agency_id to keep (repeatable)")
    args = ap.parse_args()

    needle = args.agency_name.lower()
    id_set = set(args.agency_id)

    with zipfile.ZipFile(args.input) as zf:
        names = member_names(zf)
        for req in REQUIRED:
            if req not in names:
                sys.exit(f"input is missing required GTFS file {req}")

        # 1. agency
        a_fields, agencies = read_rows(zf, names, "agency.txt")
        kept_agencies = [
            r for r in agencies
            if needle in (r.get("agency_name") or "").lower()
            or (r.get("agency_id") or "") in id_set
        ]
        if not kept_agencies:
            sys.exit(f"no agency matched name~{args.agency_name!r} ids={sorted(id_set)}")
        agency_ids = {r.get("agency_id") or "" for r in kept_agencies}
        print(f"agencies kept: {[(r.get('agency_id'), r.get('agency_name')) for r in kept_agencies]}")

        # 2. routes (by agency_id when the column carries values)
        r_fields, routes = read_rows(zf, names, "routes.txt")
        routes_have_agency = any((r.get("agency_id") or "") for r in routes)
        if routes_have_agency:
            kept_routes = [r for r in routes if (r.get("agency_id") or "") in agency_ids]
        else:
            kept_routes = list(routes)  # pruned after trips, below
        route_ids = {r["route_id"] for r in kept_routes}
        print(f"routes kept: {len(kept_routes)} of {len(routes)}")

        # 3. trips (by route_id)
        t_fields, trips = read_rows(zf, names, "trips.txt")
        kept_trips = [r for r in trips if r.get("route_id") in route_ids]
        trip_ids = {r["trip_id"] for r in kept_trips}
        service_ids = {r.get("service_id") for r in kept_trips if r.get("service_id")}
        shape_ids = {r.get("shape_id") for r in kept_trips if r.get("shape_id")}
        if not routes_have_agency:
            used_routes = {r.get("route_id") for r in kept_trips}
            kept_routes = [r for r in kept_routes if r["route_id"] in used_routes]
            route_ids = {r["route_id"] for r in kept_routes}
            print(f"routes pruned to {len(kept_routes)} via trips")
        print(f"trips kept: {len(kept_trips)} of {len(trips)}")

        # 4. stops need stop_ids from stop_times; stream stop_times last
        #    into the output zip after collecting stop ids in a first pass.
        stop_ids = set()
        if "stop_times.txt" in names:
            with zf.open(names["stop_times.txt"]) as raw:
                text = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
                for row in csv.DictReader(text):
                    if row.get("trip_id") in trip_ids:
                        stop_ids.add(row.get("stop_id"))
        stop_ids.discard(None)
        print(f"stops referenced: {len(stop_ids)}")

        # 5. stops + parent station closure
        s_fields, stops = read_rows(zf, names, "stops.txt")
        by_id = {r["stop_id"]: r for r in stops}
        closure = set(stop_ids)
        frontier = list(stop_ids)
        while frontier:
            sid = frontier.pop()
            row = by_id.get(sid)
            if row:
                parent = row.get("parent_station")
                if parent and parent not in closure:
                    closure.add(parent)
                    frontier.append(parent)
        kept_stops = [r for r in stops if r["stop_id"] in closure]
        stop_ids = closure
        print(f"stops kept: {len(kept_stops)} of {len(stops)}")

        with zipfile.ZipFile(args.output, "w", zipfile.ZIP_DEFLATED) as zout:
            write_rows(zout, "agency.txt", a_fields, kept_agencies)
            write_rows(zout, "routes.txt", r_fields, kept_routes)
            write_rows(zout, "trips.txt", t_fields, kept_trips)
            write_rows(zout, "stops.txt", s_fields, kept_stops)

            # calendar + calendar_dates by service_id
            for fname in ("calendar.txt", "calendar_dates.txt"):
                fields, rows = read_rows(zf, names, fname)
                if rows or fields:
                    kept = [r for r in rows if r.get("service_id") in service_ids]
                    write_rows(zout, fname, fields, kept)
                    print(f"{fname}: kept {len(kept)} of {len(rows)}")

            # feed_info copied whole
            fields, rows = read_rows(zf, names, "feed_info.txt")
            if fields:
                write_rows(zout, "feed_info.txt", fields, rows)

            # frequencies by trip_id
            fields, rows = read_rows(zf, names, "frequencies.txt")
            if fields:
                kept = [r for r in rows if r.get("trip_id") in trip_ids]
                write_rows(zout, "frequencies.txt", fields, kept)
                print(f"frequencies.txt: kept {len(kept)} of {len(rows)}")

            # transfers + pathways by stop_id on both ends
            for fname in ("transfers.txt", "pathways.txt"):
                fields, rows = read_rows(zf, names, fname)
                if fields:
                    kept = [r for r in rows
                            if r.get("from_stop_id") in stop_ids
                            and r.get("to_stop_id") in stop_ids]
                    write_rows(zout, fname, fields, kept)
                    print(f"{fname}: kept {len(kept)} of {len(rows)}")

            # fare tables, when present, pruned to kept references
            fields, fare_rules = read_rows(zf, names, "fare_rules.txt")
            if fields:
                kept = [r for r in fare_rules
                        if not r.get("route_id") or r.get("route_id") in route_ids]
                fare_ids = {r.get("fare_id") for r in kept}
                write_rows(zout, "fare_rules.txt", fields, kept)
                fa_fields, fare_attrs = read_rows(zf, names, "fare_attributes.txt")
                if fa_fields:
                    kept_fa = [r for r in fare_attrs if r.get("fare_id") in fare_ids]
                    write_rows(zout, "fare_attributes.txt", fa_fields, kept_fa)
                    print(f"fare_attributes.txt: kept {len(kept_fa)} of {len(fare_attrs)}")
                print(f"fare_rules.txt: kept {len(kept)} of {len(fare_rules)}")

            # stop_times + shapes streamed straight into the output zip
            count = {"n": 0}

            def keep_stop_time(row):
                if row.get("trip_id") in trip_ids:
                    count["n"] += 1
                    return True
                return False

            stream_filter(zf, names, zout, "stop_times.txt", keep_stop_time)
            print(f"stop_times.txt: kept {count['n']} rows")

            if shape_ids:
                stream_filter(zf, names, zout, "shapes.txt",
                              lambda row: row.get("shape_id") in shape_ids)
                print(f"shapes.txt: kept shape_ids {len(shape_ids)}")

    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
