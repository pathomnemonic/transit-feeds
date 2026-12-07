# transit-feeds

City sized GTFS timetable extracts for the Improv Itinerary app,
filtered from national aggregate feeds down to a single city agency
so they fit on a phone.

## Downloads

- Amsterdam (GVB): https://pathomnemonic.github.io/transit-feeds/feeds/gtfs-amsterdam.zip
- Oslo (Ruter): https://pathomnemonic.github.io/transit-feeds/feeds/gtfs-oslo.zip

## Sources and licences

- **Netherlands**: national GTFS aggregate published by
  [OVapi](https://gtfs.ovapi.nl/gtfs-nl.zip) from NDOV Loket national
  public transport data. Open data; reuse with attribution to the
  transport operators / NDOV. The Amsterdam extract keeps only
  agency GVB and everything reachable from it.
- **Norway**: national GTFS aggregate published by
  [Entur](https://developer.entur.org/) at
  `https://storage.googleapis.com/marduk-production/outbound/gtfs/rb_norway-aggregated-gtfs.zip`.
  Entur data is published under the Norwegian Licence for Open
  Government Data (NLOD); attribution: Entur / Ruter. The Oslo
  extract keeps only agency Ruter and everything reachable from it.
  Entur asks consumers to download the national file at most once
  per 24 hours; the refresh workflow runs weekly.

## How it works

`src/filter_gtfs.py` (Python standard library only) reads a national
feed and writes a single agency extract: the agency, its routes,
trips, stop_times, stops (with parent stations), service calendars,
and any shapes, frequencies, transfers, pathways and fare rows that
reference the kept ids. Large files are streamed, never loaded whole.

A GitHub Actions workflow (`.github/workflows/refresh.yml`) reruns
the filter weekly and on manual dispatch, and commits refreshed
extracts under `feeds/`. GitHub Pages serves this repo, so the zips
above are the always current downloads.
