"""Command line entry point: ``python -m consent_trace sites.csv``."""
from __future__ import annotations

import argparse
import asyncio
import csv
import io
import math
import re
import shutil
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from .audit import SCENARIOS, Options, run, slug
from .report import OutputLocked, write_outputs

_HOST = re.compile(r"^(localhost|\d{1,3}(\.\d{1,3}){3}|([a-z0-9-]+\.)+([a-z]{2,}|xn--[a-z0-9-]+))$", re.I)
_HEADER = re.compile(r"\burls?\b|web\s?site|\bsite\b|\bweb\b|domain|home\s?page|\blink\b|web address", re.I)
_NOT_OURS = re.compile(r"competitor|rival|e-?mail|referr|linked\s?in|facebook|instagram|twitter|social|youtube|tiktok", re.I)
_SOCIAL = re.compile(r"(^|\.)(linkedin|facebook|instagram|twitter|x|youtube|tiktok|pinterest)\.com$", re.I)

# What read_sites wants the user to know about the last file it read.
NOTICES: list[str] = []


class InputError(Exception):
    """The list of websites could not be read; the message says what to do."""


def normalise_url(raw: str) -> str:
    """Return a clean http(s) URL, or '' if the cell is not a website.

    Bare domains get ``https://``. Scheme and host are lower-cased, a host
    written with accents or in another script is converted to its ASCII form,
    and an empty path, a lone ``/`` or a dangling ``?`` are dropped. Any user
    name and password in the URL are left out.
    """
    value = raw.strip().strip("\"'")
    if not value or any(ch.isspace() for ch in value):
        return ""
    if "@" in value and not re.match(r"^https?://", value, re.I):
        return ""  # an e-mail address is not its domain's website
    if value.startswith("//"):
        value = "https:" + value
    elif not re.match(r"^[a-z][a-z0-9+.-]*:", value, re.I):
        value = "https://" + value
    elif not re.match(r"^https?://", value, re.I):
        # A bare "host:port" looks like a scheme; anything else (ftp:, javascript:) is refused.
        if not re.match(r"^[^/:]+:\d+(/|$)", value):
            return ""
        value = "https://" + value
    try:
        parts = urlsplit(value)
        host = (parts.hostname or "").rstrip(".")
        port = parts.port
        if not host.isascii():
            host = host.encode("idna").decode("ascii")
    except (ValueError, UnicodeError):
        return ""
    if not _HOST.match(host):
        return ""
    netloc = host.lower() + (f":{port}" if port else "")
    path = "" if parts.path in ("", "/") else parts.path
    return f"{parts.scheme.lower()}://{netloc}{path}" + (f"?{parts.query}" if parts.query else "")


def _same_site_key(url: str) -> str:
    """Two spellings of one page: with or without www, http or https, and a
    trailing slash. The first spelling in the list is the one audited."""
    parts = urlsplit(url)
    host = parts.netloc[4:] if parts.netloc.startswith("www.") else parts.netloc
    return host + parts.path.rstrip("/") + ("?" + parts.query if parts.query else "")


def _read_text(path: Path) -> str:
    data = path.read_bytes()
    if data[:4] == b"PK\x03\x04":
        raise InputError(
            f"{path.name} is an Excel workbook, not a CSV. In Excel choose File > Save As > "
            "\"CSV UTF-8 (Comma delimited)\" and pass that file."
        )
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", errors="replace")  # Excel's "Unicode Text"
    elif data[:200].count(b"\x00") > 20:
        text = data.decode("utf-16-le" if data[1:2] == b"\x00" else "utf-16-be", errors="replace")
    else:
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = data.decode("latin-1")
    if "\x00" in text:
        raise InputError(f"{path.name} does not look like a text file. Save the list as CSV and pass that file.")
    # Old Mac line endings (CR only) are not understood by the CSV reader.
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_sites(path: Path) -> tuple[list[str], list[str]]:
    """Read websites from a CSV. Returns (urls, cells that were skipped).

    Comma, semicolon and tab separators are accepted, as are UTF-8, UTF-16 and
    Windows encodings (whatever Excel saves). The column is the one whose
    header says ``url`` (or website, site, domain, link, homepage), otherwise
    the first. A first row that is not a website is taken as a header. Blank
    lines, ``#`` comments and repeats are dropped silently; anything else that
    is not a website is reported.
    """
    NOTICES.clear()
    text = _read_text(path)
    lines = [line for line in text.split("\n") if line.strip()]
    if not lines:
        return [], []
    first_line = lines[0]

    def one_address(line: str) -> bool:
        # A ; inside a query string is part of the address. A comma or a tab
        # is a column separator, and so is a ; that comes before any "?".
        head = line.split("?", 1)[0]
        return bool(normalise_url(line)) and not any(d in head for d in ",;\t") and "," not in line and "\t" not in line

    if all(one_address(line) for line in lines[:5]):
        rows = [[line] for line in lines]
    else:
        delimiter = max(",;\t", key=first_line.count) if any(d in first_line for d in ",;\t") else ","
        csv.field_size_limit(10_000_000)
        try:
            rows = [
                row for row in csv.reader(io.StringIO(text), delimiter=delimiter) if any(cell.strip() for cell in row)
            ]
        except csv.Error as error:
            raise InputError(f"{path.name} could not be read as CSV ({error}). One website per row is enough.") from None
    header = [cell.strip().lower() for cell in rows[0]]
    column = 0
    # A header cell names the column: exactly "url" first, then anything like
    # "Website URL" or "Domain", as long as the cell is not itself a website.
    def holds_websites(index: int) -> bool:
        cells = [row[index] for row in rows[1:26] if index < len(row) and row[index].strip()]
        return not cells or any(normalise_url(cell) for cell in cells)

    # A header that names the column counts only if the column holds
    # addresses: "Site name" and "Website name" are not lists of websites.
    named = [i for i, cell in enumerate(header) if cell == "url" and holds_websites(i)] or [
        i for i, cell in enumerate(header)
        if _HEADER.search(cell) and not re.search(r"\bnames?\b", cell) and not normalise_url(cell) and holds_websites(i)
    ]
    if len(named) > 1:
        preferred = [i for i in named if not _NOT_OURS.search(header[i])] or named
        NOTICES.append(
            f"several columns could hold the websites ({', '.join(repr(rows[0][i].strip()) for i in named)}); "
            f"using {rows[0][preferred[0]].strip()!r}. Rename the right one to 'url' to choose it."
        )
        named = preferred
    if named:
        column, rows = named[0], rows[1:]
    else:
        # No header that names the column: take the one that holds websites.
        sample = rows[:25]
        width = max(len(row) for row in sample)
        def websites(index: int) -> int:
            found = [normalise_url(row[index]) for row in sample if index < len(row)]
            # A column of social profiles is not the list of sites to audit.
            return sum(1 for url in found if url and not _SOCIAL.search(urlsplit(url).hostname or ""))

        counts = [websites(i) for i in range(width)]
        column = counts.index(max(counts))
        if sum(1 for count in counts if count >= max(1, max(counts) // 2)) > 1:
            NOTICES.append(
                f"more than one column holds websites; using column {column + 1}. "
                "Add a header row and call the right column 'url' to choose it."
            )
        first = rows[0][column] if column < len(rows[0]) else ""
        if not normalise_url(first) and not rows[0][0].strip().startswith("#"):
            rows = rows[1:]
    urls: list[str] = []
    seen: set[str] = set()
    skipped: list[str] = []
    repeats = 0
    for row in rows:
        cell = row[column].strip() if column < len(row) else ""
        if not cell or cell.startswith("#"):
            continue
        url = normalise_url(cell)
        if not url:
            skipped.append(cell[:120])
        elif _same_site_key(url) not in seen:
            seen.add(_same_site_key(url))
            urls.append(url)
        else:
            repeats += 1
    if repeats:
        NOTICES.append(f"{repeats} row(s) repeat a site already in the list (www, http/https, trailing slash) and were left out.")
    return urls, skipped


def _number(kind: type, minimum: float, what: str):
    def parse(value: str):
        try:
            number = kind(value)
        except ValueError:
            wanted = "a whole number" if kind is int else "a number"
            raise argparse.ArgumentTypeError(f"{value!r} is not {wanted}") from None
        if isinstance(number, float) and not math.isfinite(number):
            raise argparse.ArgumentTypeError(f"{value!r} is not a number")
        if number < minimum:
            raise argparse.ArgumentTypeError(what)
        if number > 86400:
            raise argparse.ArgumentTypeError(f"{value!r} is too large")
        return number

    return parse


_count = _number(int, 1, "must be 1 or more")
_seconds = _number(float, 0, "must be 0 or more")
_timeout = _number(float, 1, "must be at least 1 second")


def _proxy(value: str) -> str:
    try:
        parts = urlsplit(value)
        usable = parts.scheme.lower() in ("http", "https", "socks5") and parts.hostname and parts.port is not None
    except ValueError:
        usable = False
    if not usable or parts.path not in ("", "/") or parts.query:
        raise argparse.ArgumentTypeError(
            "must look like http://host:port or http://user:password@host:port (https and socks5 also work)"
        )
    if parts.scheme.lower() == "socks5" and parts.username:
        raise argparse.ArgumentTypeError("Chromium does not support a user name and password on a socks5 proxy; use an http proxy")
    return value


def _country(value: str) -> str:
    code = value.strip().upper()
    if code == "UK":  # what everyone writes; the ISO code is GB
        code = "GB"
    if not re.fullmatch(r"[A-Z]{2}", code):
        raise argparse.ArgumentTypeError("must be a two-letter country code such as GB")
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="consent_trace",
        description="Open each site in three independent browser sessions (untouched, reject, accept) "
        "and record cookies, tracker requests, the consent platform and Consent Mode signals.",
    )
    parser.add_argument("sites", type=Path, help="CSV file with one website per row (the column called 'url', or the one that holds the addresses)")
    parser.add_argument("--out", type=Path, help="output folder (default: runs/<timestamp>)")
    parser.add_argument("--scenarios", default=",".join(SCENARIOS), help="comma-separated subset of: " + ", ".join(SCENARIOS))
    parser.add_argument("--concurrency", type=_count, default=2, metavar="N", help="sites audited in parallel (default 2)")
    parser.add_argument("--limit", type=_count, metavar="N", help="only the first N sites")
    parser.add_argument("--proxy", type=_proxy, metavar="URL", help="proxy for all traffic, e.g. http://user:password@host:port (use a UK exit)")
    parser.add_argument("--require-country", type=_country, metavar="CC", help="stop before auditing unless traffic leaves from this country, e.g. GB")
    parser.add_argument("--locale", default="en-GB", help="browser language (default en-GB)")
    parser.add_argument("--timezone", default="Europe/London", help="browser time zone (default Europe/London)")
    parser.add_argument("--settle", type=_seconds, default=6.0, metavar="S", help="seconds to keep listening after each step (default 6)")
    parser.add_argument("--banner-wait", type=_seconds, default=12.0, metavar="S", help="seconds to wait for a banner to appear (default 12)")
    parser.add_argument("--scenario-timeout", type=_timeout, default=240.0, metavar="S", help="seconds allowed for one scenario on one site before it is marked inconclusive (default 240)")
    parser.add_argument("--nav-timeout", type=_timeout, default=45.0, metavar="S", help="seconds allowed for the page to start loading (default 45)")
    parser.add_argument(
        "--headless",
        action="store_true",
        help="run without a browser window. Faster, but some consent platforms hide their banner from "
        "headless browsers, so results can differ from what a visitor sees",
    )
    return parser


def _remove_empty(folders: list[Path]) -> None:
    for folder in folders:  # deepest first
        if not folder.exists():
            continue
        try:
            folder.rmdir()
        except OSError:
            return


def _fail(message: str, code: int = 2) -> int:
    print(f"error: {message}", file=sys.stderr)
    return code


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        # A Windows console that cannot show a character must not stop the run.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    if args.sites.is_dir():
        return _fail(f"{args.sites} is a folder. Give the path to a CSV file with one website per row.")
    if not args.sites.is_file():
        return _fail(f"{args.sites} not found. Give the path to a CSV file with one website per row.")
    try:
        urls, skipped = read_sites(args.sites)
    except InputError as error:
        return _fail(str(error))
    except OSError as error:
        return _fail(f"{args.sites} could not be read ({error.strerror or error})")
    for cell in skipped[:20]:
        print(f"warning: not a website, skipped: {cell!r}", file=sys.stderr)
    if len(skipped) > 20:
        print(f"warning: ... and {len(skipped) - 20} more skipped", file=sys.stderr)
    for notice in NOTICES:
        print(f"note: {notice}", file=sys.stderr)
    if args.limit:
        urls = urls[: args.limit]
    if not urls:
        return _fail("no websites found in the file. It needs one website per row; with several columns, call the right one 'url'.")
    scenarios = tuple(s.strip() for s in args.scenarios.split(",") if s.strip())
    unknown = [s for s in scenarios if s not in SCENARIOS]
    if unknown or not scenarios:
        return _fail(f"unknown scenario(s): {', '.join(unknown) or '(none given)'}. Choose from: {', '.join(SCENARIOS)}")
    scenarios = tuple(s for s in SCENARIOS if s in scenarios)
    out_dir = args.out or Path("runs") / time.strftime("%Y%m%d-%H%M%S")
    if out_dir.exists() and not out_dir.is_dir():
        return _fail(f"--out {out_dir} is a file. Give a folder; it is created if it does not exist.")
    created: list[Path] = []
    try:
        # Find out now, not after the first site, whether results can be written.
        missing = out_dir
        while not missing.exists() and missing.parent != missing:
            created.append(missing)
            missing = missing.parent
        out_dir.mkdir(parents=True, exist_ok=True)
        probe = out_dir / ".write-test"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
    except OSError as error:
        _remove_empty(created)
        return _fail(f"cannot write to --out {out_dir} ({error.strerror or error}). Choose another folder.")
    _remove_empty(created)  # nothing is left behind if the run stops before the first result
    if (out_dir / "summary.csv").exists():
        print(f"note: {out_dir} already holds results; they will be replaced as sites finish.", file=sys.stderr)
        for name in ("summary", "cookies", "tracker_requests", "run", "report"):
            for stale in out_dir.glob(f"{name}.new*.*"):  # this tool's own second copies, nothing else
                if re.fullmatch(rf"{name}\.new\d?\.(csv|json|html)", stale.name):
                    try:
                        stale.unlink()
                    except OSError:
                        pass
    shots = out_dir / "screenshots"
    # Screenshot folders that were there before this run are not this run's to delete.
    shots_before = {child.name for child in shots.iterdir()} if shots.is_dir() else set()
    opts = Options(
        scenarios=scenarios,
        locale=args.locale,
        timezone=args.timezone,
        headless=args.headless,
        proxy=args.proxy,
        concurrency=args.concurrency,
        nav_timeout=args.nav_timeout,
        banner_wait=args.banner_wait,
        settle=args.settle,
        scenario_timeout=args.scenario_timeout,
    )
    print(f"Auditing {len(urls)} site(s), scenarios: {', '.join(scenarios)} -> {out_dir}")
    latest: dict[str, object] = {"records": [], "meta": {}}
    warned = {"locked": False}

    def save(records, meta) -> None:
        # Written after every site, so an interrupted run keeps what it had.
        latest["records"], latest["meta"] = records, meta
        try:
            write_outputs(records, meta, out_dir)
            warned["locked"] = False
        except OutputLocked as error:
            if not warned["locked"]:
                print(f"warning: {error}; close it and the file is updated after the next site. The run continues.",
                      file=sys.stderr)
            warned["locked"] = True

    def finish(records, meta) -> dict[str, Path]:
        paths = write_outputs(records, meta, out_dir, fallback=True)
        for path in paths.values():
            if ".new." in path.name:
                print(f"warning: {path.name.replace('.new', '')} is open in another program; "
                      f"the final version was written to {path.name}", file=sys.stderr)
        return paths

    try:
        records, meta = asyncio.run(
            run(urls, opts, out_dir, require_country=args.require_country, on_site_done=save)
        )
    except RuntimeError as error:
        return _fail(str(error), 3)
    except KeyboardInterrupt:
        records, meta = latest["records"], dict(latest["meta"])  # type: ignore[arg-type]
        done = len({r.url for r in records})  # type: ignore[union-attr]
        # A site that was halfway through leaves screenshots and no rows.
        # Only this run's sites are touched: the folder may hold older results.
        kept = {slug(r.url) for r in records}  # type: ignore[union-attr]
        for name in {slug(url) for url in urls} - kept - shots_before:
            shutil.rmtree(out_dir / "screenshots" / name, ignore_errors=True)
        if records:
            meta["interrupted"] = True
            meta["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            try:
                finish(records, meta)
            except OSError as error:
                print(f"warning: the last results could not be written ({error})", file=sys.stderr)
            print(f"\nInterrupted. Results for {done} of {len(urls)} site(s) are in {out_dir}", file=sys.stderr)
        else:
            if not shots_before:
                _remove_empty([out_dir / "screenshots", out_dir])
            print("\nInterrupted before the first site was finished. Nothing was saved.", file=sys.stderr)
        return 130
    except OSError as error:
        return _fail(f"could not write results to {out_dir} ({error.strerror or error})", 3)
    try:
        paths = finish(records, meta)
    except OSError as error:
        return _fail(f"the results could not be written to {out_dir} ({error}). Close any of its files "
                     "that are open in another program and run again.", 3)
    ok = sum(1 for r in records if r.status == "ok")
    print(f"Done: {ok} scenario(s) completed, {len(records) - ok} inconclusive. Browsing country: {meta.get('egress_country') or 'unknown'}")
    for label in ("summary", "cookies", "trackers", "report"):
        print(f"  {label:9} {paths[label]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
