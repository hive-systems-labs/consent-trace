"""Turns scenario records into CSV files and a single-page HTML report.

The output states what was observed. It does not say whether a site complies
with anything: that reading belongs to the person running the audit.
"""
from __future__ import annotations

import re
import csv
import html
import json
import os
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit

from .audit import Record, slug
from .consent_mode import describe_gcs, parse_gcd, signals_from_url
from .domains import host_of, is_third_party
from .trackers import classify_cookie, classify_request

_URL_LIMIT = 2000


def _unique(values: Iterable[str]) -> list[str]:
    return list(OrderedDict.fromkeys(v for v in values if v))


def _runs(values: Iterable[str]) -> list[str]:
    """Drop immediate repeats but keep the order of changes: a, a, b, a -> a, b, a."""
    out: list[str] = []
    for value in values:
        if value and (not out or out[-1] != value):
            out.append(value)
    return out


def analyse(record: Record) -> dict[str, Any]:
    """Derive the per-scenario facts shared by the CSV and the HTML report.
    The result is kept on the record: a finished scenario does not change."""
    cached = record.__dict__.get("_facts")
    if cached is not None:
        return cached
    # The site is first party under the address that was audited and under the
    # one it redirected to (bbc.co.uk -> bbc.com).
    own = [u for u in (record.url, record.final_url) if u]

    def third_party(url_or_host: str) -> bool:
        return all(is_third_party(url_or_host, site) for site in own)

    tracker_rows: list[dict[str, str]] = []
    third_party_hosts: list[str] = []
    gcs: list[str] = []
    gcd: list[str] = []
    for request in record.requests:
        url = request["url"]
        host = host_of(url)
        third = third_party(url)
        if third:
            third_party_hosts.append(host)
        signature = classify_request(url)
        if signature and not third and request["resource_type"] == "document" and request.get("main_frame", True):
            # The page being audited is not a tracker on itself, even when
            # the site belongs to a vendor (hotjar.com loading hotjar.com).
            signature = None
        signals = signals_from_url(url)
        # A gcs= parameter only means something on a request made by a Google
        # tag: to a Google host, or to a collection endpoint recognised above
        # (server-side tagging on the site's own domain).
        if signals and not (signals["google_host"] == "yes" or (signature and signature.name.startswith("Google"))):
            signals = None
        if signals:
            if signals["gcs"]:
                gcs.append(f"{request['phase']}:{signals['gcs']}")
            if signals["gcd"]:
                gcd.append(f"{request['phase']}:{signals['gcd']}")
        if signature or signals:
            tracker_rows.append(
                {
                    "site": record.site,
                    "url": record.url,
                    "scenario": record.scenario,
                    "phase": request["phase"],
                    "tracker": signature.name if signature else "Google (other request)",
                    "category": signature.category if signature else "other",
                    # "signal": not a known library or collection endpoint,
                    # listed because it carries a Consent Mode value.
                    "kind": signature.kind if signature else "signal",
                    "host": host,
                    "third_party": "yes" if third else "no",
                    "method": request["method"],
                    "resource_type": request["resource_type"],
                    "gcs": signals["gcs"] if signals else "",
                    "gcd": signals["gcd"] if signals else "",
                    "request_url": url[:_URL_LIMIT],
                }
            )
    cookie_rows: list[dict[str, Any]] = []
    # Lifetimes are measured from the moment the cookies were read, so that
    # writing the files later does not change them.
    read_at = record.captured_at or time.time()
    for cookie in record.cookies:
        vendor, purpose = classify_cookie(cookie.get("name", ""), cookie.get("domain", ""))
        expires = cookie.get("expires", -1)
        cookie_rows.append(
            {
                "site": record.site,
                "url": record.url,
                "scenario": record.scenario,
                "name": cookie.get("name", ""),
                "domain": cookie.get("domain", ""),
                "party": "third" if third_party(cookie.get("domain", "")) else "first",
                "vendor": vendor,
                "purpose": purpose,
                "session": "yes" if expires in (-1, None) else "no",
                "expires_days": "" if expires in (-1, None) else round((expires - read_at) / 86400, 1),
                "secure": "yes" if cookie.get("secure") else "no",
                "http_only": "yes" if cookie.get("httpOnly") else "no",
                "same_site": cookie.get("sameSite", ""),
                "value_length": len(cookie.get("value", "")),
            }
        )

    def sending(*phases: str) -> list[str]:
        """Vendors with a collection request in these phases (all if none are
        given). A Google hit says which consent state it was sent with, and
        that is shown next to the name, with how many of the vendor's requests
        carried one: a ping sent with everything denied is not the same
        finding as one sent with consent granted, and a request without the
        parameter says nothing either way."""
        states: "OrderedDict[str, list[Any]]" = OrderedDict()
        for row in tracker_rows:
            if row["kind"] == "hit" and (not phases or row["phase"] in phases):
                entry = states.setdefault(row["tracker"], [[], 0, 0])
                entry[2] += 1
                if row["gcs"]:
                    entry[1] += 1
                    if row["gcs"] not in entry[0]:
                        entry[0].append(row["gcs"])
        out = []
        for name, (values, with_state, total) in states.items():
            if values:
                share = "" if with_state == total else f" on {with_state} of {total} requests"
                name += f" [gcs {'/'.join(values)}{share}]"
            out.append(name)
        return out

    hit_names = {row["tracker"] for row in tracker_rows if row["kind"] == "hit"}
    facts = {
        "tracker_rows": tracker_rows,
        "cookie_rows": cookie_rows,
        "third_party_hosts": _unique(third_party_hosts),
        "trackers_sending": sending(),
        "trackers_sending_initial_load": sending("initial_load"),
        "trackers_sending_after_choice": sending("after_choice", "after_reload"),
        "trackers_loaded_only": _unique(
            row["tracker"] for row in tracker_rows if row["kind"] == "loader" and row["tracker"] not in hit_names
        ),
        "tracking_cookies": _unique(
            f"{row['name']} ({row['vendor']})"
            for row in cookie_rows
            if row["purpose"] in ("analytics", "advertising", "session_replay", "marketing")
        ),
        "consent_cookies": _unique(row["name"] for row in cookie_rows if row["purpose"] == "consent"),
        # In the order they were sent, with a value listed again if it came back.
        "gcs": _runs(gcs),
        "gcd": _runs(gcd),
    }
    record.__dict__["_facts"] = facts
    return facts


def _join(values: Iterable[str]) -> str:
    return "; ".join(values)


def summary_row(record: Record, facts: dict[str, Any], egress: str) -> dict[str, Any]:
    cookies = facts["cookie_rows"]
    return {
        "site": record.site,
        "url": record.url,
        "final_url": record.final_url,
        "scenario": record.scenario,
        "status": record.status,
        "inconclusive_reason": record.inconclusive_reason,
        "inconclusive_detail": record.inconclusive_detail,
        "http_status": record.http_status if record.http_status is not None else "",
        "egress_country": egress,
        "cmp": record.cmp,
        "cmp_evidence": record.cmp_evidence,
        "banner_found": "yes" if record.banner_found else "no",
        "banner_recognised_by": record.banner_recognised_by,
        "choice_method": record.choice_method,
        "choice_confirmed": record.choice_confirmed,
        "cookies_total": len(cookies),
        "cookies_first_party": sum(1 for c in cookies if c["party"] == "first"),
        "cookies_third_party": sum(1 for c in cookies if c["party"] == "third"),
        "tracking_cookies": _join(facts["tracking_cookies"]),
        "consent_cookies": _join(facts["consent_cookies"]),
        "local_storage_keys": len(record.local_storage_keys),
        "requests_total": len(record.requests),
        "third_party_hosts": len(facts["third_party_hosts"]),
        "third_party_host_names": _join(facts["third_party_hosts"]),
        "trackers_sending": _join(facts["trackers_sending"]),
        "trackers_sending_initial_load": _join(facts["trackers_sending_initial_load"]),
        "trackers_sending_after_choice": _join(facts["trackers_sending_after_choice"]),
        "trackers_loaded_only": _join(facts["trackers_loaded_only"]),
        "consent_mode_gcs": _join(facts["gcs"]),
        "consent_mode_gcd": _join(facts["gcd"]),
        "datalayer_consent": json.dumps(record.datalayer_consent, separators=(",", ":")) if record.datalayer_consent else "",
        "screenshot": record.screenshot,
        "duration_s": record.duration_s,
        "notes": _join(record.notes),
    }


def _cell(value: Any) -> Any:
    # Cookie names and URLs come from the audited sites. A cell that starts
    # with one of these characters would be run as a formula by a spreadsheet.
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


class OutputLocked(OSError):
    """A results file could not be replaced, usually because it is open in Excel."""


def _replace_file(path: Path, write: Any) -> None:
    """Write next to the target and swap it in, so a reader never sees half a
    file and a failed write leaves the previous version in place."""
    temporary = path.with_name(path.name + ".tmp")
    try:
        write(temporary)
        os.replace(temporary, path)
    except PermissionError as error:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise OutputLocked(f"{path.name} is open in another program") from error


def _write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    def write(target: Path) -> None:
        # utf-8-sig so that Excel opens accented text correctly on double click.
        with target.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows({key: _cell(value) for key, value in row.items()} for row in rows)

    _replace_file(path, write)


SUMMARY_COLUMNS = [
    "site", "url", "final_url", "scenario", "status", "inconclusive_reason", "inconclusive_detail", "http_status",
    "egress_country", "cmp", "cmp_evidence", "banner_found", "banner_recognised_by", "choice_method", "choice_confirmed", "cookies_total",
    "cookies_first_party", "cookies_third_party", "tracking_cookies", "consent_cookies", "local_storage_keys",
    "requests_total", "third_party_hosts", "third_party_host_names", "trackers_sending",
    "trackers_sending_initial_load", "trackers_sending_after_choice", "trackers_loaded_only", "consent_mode_gcs",
    "consent_mode_gcd", "datalayer_consent", "screenshot", "duration_s", "notes",
]
COOKIE_COLUMNS = [
    "site", "url", "scenario", "name", "domain", "party", "vendor", "purpose", "session", "expires_days",
    "secure", "http_only", "same_site", "value_length",
]
TRACKER_COLUMNS = [
    "site", "url", "scenario", "phase", "tracker", "category", "kind", "host", "third_party", "method",
    "resource_type", "gcs", "gcd", "request_url",
]


def write_outputs(
    records: list[Record], meta: dict[str, Any], out_dir: Path, fallback: bool = False
) -> dict[str, Path]:
    """Write every output file. A file that is open in another program cannot
    be replaced: with ``fallback`` it is written under a second name
    (``summary.new.csv``) and that path is returned; without it the other
    files are still written and OutputLocked is raised at the end."""
    out_dir.mkdir(parents=True, exist_ok=True)
    egress = meta.get("egress_country", "")
    analysed = [(record, analyse(record)) for record in records]
    summary = [summary_row(record, facts, egress) for record, facts in analysed]
    cookies = [row for _, facts in analysed for row in facts["cookie_rows"]]
    trackers = [row for _, facts in analysed for row in facts["tracker_rows"]]
    meta = dict(meta)
    meta["sites_in_results"] = len({record.url for record in records})
    meta["scenarios_ok"] = sum(1 for r in records if r.status == "ok")
    meta["scenarios_inconclusive"] = sum(1 for r in records if r.status != "ok")

    jobs = {
        "summary": ("summary.csv", lambda path: _write_csv(path, summary, SUMMARY_COLUMNS)),
        "cookies": ("cookies.csv", lambda path: _write_csv(path, cookies, COOKIE_COLUMNS)),
        "trackers": ("tracker_requests.csv", lambda path: _write_csv(path, trackers, TRACKER_COLUMNS)),
        "meta": ("run.json", lambda path: _replace_file(
            path, lambda target: target.write_text(json.dumps(meta, indent=2), encoding="utf-8"))),
        "report": ("report.html", lambda path: _replace_file(
            path, lambda target: target.write_text(render_html(analysed, meta), encoding="utf-8"))),
    }
    paths: dict[str, Path] = {}
    locked: list[str] = []
    for key, (name, job) in jobs.items():
        path = out_dir / name
        try:
            job(path)
        except OutputLocked:
            locked.append(name)
            if fallback:
                # summary.new.csv, and if that one is open too, summary.new2.csv...
                for number in ("", "2", "3", "4"):
                    path = (out_dir / name).with_name(f"{Path(name).stem}.new{number}{Path(name).suffix}")
                    try:
                        job(path)
                        break
                    except OutputLocked:
                        if number == "4":
                            raise
        paths[key] = path
    if locked and not fallback:
        raise OutputLocked(", ".join(locked) + (" is" if len(locked) == 1 else " are") + " open in another program")
    return paths


# --------------------------------------------------------------------- HTML

_CSS = """
:root{--ink:#16202a;--muted:#5b6875;--line:#dde3e9;--bg:#f6f8fa;--card:#fff;--ok:#0f6b4b;--okbg:#e3f4ec;
--warn:#8a5a00;--warnbg:#fdf1d7;--accent:#1f4fd8}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--bg)}
main{max-width:1180px;margin:0 auto;padding:32px 20px 60px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:0}
p.lead{color:var(--muted);margin:0 0 20px;max-width:820px}
.meta{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 14px}
.chip{background:var(--card);border:1px solid var(--line);border-radius:999px;padding:3px 11px;font-size:13px}
.chip.warn{background:var(--warnbg);border-color:#efd9a3;color:var(--warn)}
.note{background:var(--warnbg);border:1px solid #efd9a3;color:#5c3d00;border-radius:8px;padding:10px 14px;margin:0 0 22px;font-size:14px}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);border-radius:8px;overflow:hidden}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top;font-size:13.5px}
th{background:#eef2f6;font-weight:600}tr:last-child td{border-bottom:0}
.site{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:22px 0;overflow:hidden}
.site header{display:flex;flex-wrap:wrap;gap:10px;align-items:baseline;padding:14px 18px;border-bottom:1px solid var(--line)}
.site header span{color:var(--muted);font-size:13.5px}
.cols{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))}
.col{padding:14px 18px;border-right:1px solid var(--line);min-width:0}.col:last-child{border-right:0}
.col h3{margin:0 0 8px;font-size:14px;text-transform:uppercase;letter-spacing:.05em;display:flex;gap:8px;align-items:center}
.badge{font-size:11.5px;border-radius:4px;padding:1px 7px;text-transform:none;letter-spacing:0;font-weight:600}
.badge.ok{background:var(--okbg);color:var(--ok)}.badge.inc{background:var(--warnbg);color:var(--warn)}
dl{margin:0;display:grid;grid-template-columns:auto 1fr;gap:3px 10px;font-size:13.5px}
dt{color:var(--muted)}dd{margin:0;overflow-wrap:anywhere}
.col img{width:100%;border:1px solid var(--line);border-radius:6px;margin-top:10px;display:block}
.reason{color:var(--warn);font-size:13px;margin:0 0 8px;overflow-wrap:anywhere}
code{font:12.5px ui-monospace,Consolas,monospace;background:#eef2f6;padding:1px 4px;border-radius:3px}
footer{color:var(--muted);font-size:13px;margin-top:30px}
@media(max-width:860px){.cols{grid-template-columns:1fr}.col{border-right:0;border-bottom:1px solid var(--line)}}
"""


def _e(value: Any) -> str:
    return html.escape(str(value))


def _list(values: list[str]) -> str:
    return _e(", ".join(values)) if values else "<span style='color:#5b6875'>none seen</span>"


def _title(url: str) -> str:
    """Host, plus the path when the audited page is not the home page."""
    parts = urlsplit(url)
    extra = (parts.path if parts.path not in ("", "/") else "") + ("?" + parts.query if parts.query else "")
    return parts.netloc + extra


def _consent_mode_text(facts: dict[str, Any]) -> str:
    if not facts["gcs"] and not facts["gcd"]:
        return "<span style='color:#5b6875'>no signal on the wire</span>"
    parts = []
    for item in facts["gcs"]:
        phase, value = item.split(":", 1)
        parts.append(f"<code>{_e(describe_gcs(value))}</code> <span style='color:#5b6875'>{_e(phase)}</span>")
    # The last gcd of each phase, which is the state the phase ended in. Every
    # value, in order, is in summary.csv.
    last: "OrderedDict[str, str]" = OrderedDict()
    for item in facts["gcd"]:
        phase, value = item.split(":", 1)
        last[phase] = value
    for phase, value in last.items():
        decoded = parse_gcd(value)
        hint = ""
        if decoded:
            hint = " title=\"" + _e("; ".join(f"{k}: {v}" for k, v in decoded.items())) + " (unofficial decoding)\""
        parts.append(f"<code{hint}>gcd {_e(value)}</code> <span style='color:#5b6875'>{_e(phase)}, last value</span>")
    return "<br>".join(parts)


def _base_name(entry: str) -> str:
    return entry.split(" [gcs", 1)[0]


def before_choice(group: list[tuple[Record, dict[str, Any]]]) -> str:
    """Everything seen sending before a choice was made, in any of the
    sessions: all of the untouched one, and the others up to the press."""
    states: "OrderedDict[str, list[Any]]" = OrderedDict()
    seen = False
    for record, facts in group:
        if record.inconclusive_reason in ("navigation_failed", "http_error", "blocked_or_challenge", "unexpected_error"):
            continue
        seen = True
        for row in facts["tracker_rows"]:
            if row["kind"] != "hit" or (record.scenario != "baseline" and row["phase"] != "initial_load"):
                continue
            # Every consent state seen in any session, with how many of the
            # requests carried one: a G111 must not hide behind a G100 from
            # another session, and one G100 does not speak for seven requests.
            entry = states.setdefault(row["tracker"], [[], 0, 0])
            entry[2] += 1
            if row["gcs"]:
                entry[1] += 1
                if row["gcs"] not in entry[0]:
                    entry[0].append(row["gcs"])
    names = []
    for name, (values, with_state, total) in states.items():
        if values:
            share = "" if with_state == total else f" on {with_state} of {total} requests"
            name += f" [gcs {'/'.join(values)}{share}]"
        names.append(name)
    return _list(names) if seen else "<span style='color:#8a5a00'>inconclusive</span>"


def render_html(analysed: list[tuple[Record, dict[str, Any]]], meta: dict[str, Any]) -> str:
    sites: "OrderedDict[str, list[tuple[Record, dict[str, Any]]]]" = OrderedDict()
    for record, facts in analysed:
        sites.setdefault(record.url, []).append((record, facts))
    egress = meta.get("egress_country") or "unknown"
    planned = meta.get("sites", len(sites))
    sites_text = f"{len(sites)} sites" if len(sites) >= planned else f"{len(sites)} of {planned} sites"
    out = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<title>Consent audit run</title><style>", _CSS, "</style></head><body><main>",
        "<h1>Consent audit run</h1>",
        "<p class='lead'>Each site was opened in three independent browser sessions: untouched, after rejecting, "
        "and after accepting. This page lists what was observed in each. It makes no compliance judgement.</p>",
        "<div class='meta'>",
        f"<span class='chip{' warn' if len(sites) < planned else ''}'>{_e(sites_text)}</span>",
        f"<span class='chip'>{_e(meta.get('scenarios_ok', 0))} scenarios completed</span>",
        f"<span class='chip{' warn' if meta.get('scenarios_inconclusive') else ''}'>{_e(meta.get('scenarios_inconclusive', 0))} inconclusive</span>",
        f"<span class='chip{'' if egress == 'GB' else ' warn'}'>browsing from: {_e(egress)}</span>",
        f"<span class='chip'>locale {_e(meta.get('locale', ''))} · {_e(meta.get('timezone', ''))}</span>",
        f"<span class='chip{' warn' if meta.get('headless') else ''}'>Chromium {_e(meta.get('browser_version', ''))}{' headless' if meta.get('headless') else ' with window'}</span>",
        f"<span class='chip'>{_e(meta.get('started_utc', ''))}</span>",
        "</div>",
    ]
    if len(sites) < planned:
        out.append(
            f"<p class='note'><strong>Partial results.</strong> {len(sites)} of the {_e(planned)} sites in the list "
            + ("had been audited when the run was stopped." if meta.get("interrupted") else "have been audited so far.")
            + "</p>"
        )
    if egress != "GB":
        out.append(
            f"<p class='note'><strong>Not a UK vantage point.</strong> This run left from {_e(egress)}. "
            "Banners and tags can differ by visitor country, so treat these results as a method check. "
            "Run with <code>--proxy</code> pointing at a UK exit and <code>--require-country GB</code> for the real audit.</p>"
        )
    out.append("<table><tr><th>Site</th><th>Consent platform</th><th>Sending before any choice</th>"
               "<th>Sending after reject</th><th>Sending after accept</th><th>Inconclusive</th></tr>")
    for url, group in sites.items():
        by = {record.scenario: (record, facts) for record, facts in group}
        first = group[0][0]

        def cell(scenario: str, key: str) -> str:
            if scenario not in by:
                return "<span style='color:#5b6875'>not run</span>"
            record, facts = by[scenario]
            if record.status != "ok":
                return "<span style='color:#8a5a00'>inconclusive</span>"
            return _list(facts[key])

        inconclusive = [r.scenario for r, _ in group if r.status != "ok"]
        cmp_name = next((r.cmp for r, _ in group if r.cmp), "") or "none detected"
        out.append(
            f"<tr><td><a href='#{_e(slug(url))}'>{_e(_title(url))}</a></td><td>{_e(cmp_name)}</td>"
            f"<td>{before_choice(group)}</td>"
            f"<td>{cell('reject', 'trackers_sending_after_choice')}</td>"
            f"<td>{cell('accept', 'trackers_sending_after_choice')}</td>"
            f"<td>{_e(', '.join(inconclusive)) if inconclusive else '–'}</td></tr>"
        )
    out.append("</table>")

    for url, group in sites.items():
        first = group[0][0]
        cmp_name = next((r.cmp for r, _ in group if r.cmp), "") or "none detected"
        evidence = next((r.cmp_evidence for r, _ in group if r.cmp_evidence), "")
        out.append(
            f"<section class='site' id='{_e(slug(url))}'><header><h2>{_e(_title(url))}</h2>"
            f"<span>{_e(first.final_url or first.url)}</span><span>Consent platform: <strong>{_e(cmp_name)}</strong>"
            f"{' (' + _e(evidence) + ')' if evidence else ''}</span></header><div class='cols'>"
        )
        for record, facts in group:
            badge = "<span class='badge ok'>completed</span>" if record.status == "ok" else "<span class='badge inc'>inconclusive</span>"
            out.append(f"<div class='col'><h3>{_e(record.scenario)} {badge}</h3>")
            if record.status != "ok":
                out.append(f"<p class='reason'>{_e(record.inconclusive_reason)}</p>")
            cookies = facts["cookie_rows"]
            loaded = record.inconclusive_reason not in ("navigation_failed", "unexpected_error", "scenario_timeout")
            by = {"platform": "shown (recognised by the platform's own markup)",
                  "wording": "shown (recognised by its wording only: check the screenshot)"}
            rows = [
                ("Banner", by.get(record.banner_recognised_by, "shown") if record.banner_found else "not found"),
            ]
            if not loaded:
                rows = [("Page", "did not finish loading: the figures below are not a finding")]
            if record.scenario != "baseline":
                rows.append(("Pressed", _e(record.choice_method) or "nothing"))
                rows.append(("Result", _e(record.choice_confirmed) or "–"))
            rows += [
                ("Cookies", f"{len(cookies)} ({sum(1 for c in cookies if c['party'] == 'third')} third-party)"),
                ("Tracking cookies", _list(facts["tracking_cookies"])),
            ]
            rows += [
                ("Sending data", _list(facts["trackers_sending"])),
            ] if record.scenario == "baseline" else [
                ("Sent before the choice", _list(facts["trackers_sending_initial_load"])),
                (*(("Sent after the choice", _list(facts["trackers_sending_after_choice"])) if record.status == "ok"
                   else ("Sent after the press (choice not confirmed)", _list(facts["trackers_sending_after_choice"]))
                   if record.choice_method else ("Sent after the choice", "no choice was made")),),
            ]
            rows += [
                ("Loaded only", _list(facts["trackers_loaded_only"])),
                ("Third-party hosts", str(len(facts["third_party_hosts"]))),
                ("Consent Mode", _consent_mode_text(facts)),
            ]
            out.append("<dl>" + "".join(f"<dt>{label}</dt><dd>{value}</dd>" for label, value in rows) + "</dl>")
            if record.screenshot:
                out.append(f"<a href='{_e(record.screenshot)}'><img loading='lazy' src='{_e(record.screenshot)}' alt='{_e(record.site)} {_e(record.scenario)} screenshot'></a>")
            out.append("</div>")
        out.append("</div></section>")
    out.append(
        "<footer>“Sending data” means a request reached a known collection endpoint. “Loaded only” means the "
        "vendor library was fetched and no collection request was seen. <code>[gcs G100]</code> after a Google product "
        "is the Consent Mode state its requests carried: G100 is sent with advertising and analytics storage both denied, "
        "G111 with both granted, and a dash (G1--) means the state was not set. The Consent Mode line of each session shows the last value seen in each phase; every value is in the CSV files. Where only some of a product's requests "
        "carried the parameter, the count is given. In the summary table, “before any choice” gathers the untouched "
        "session and the other two up to the moment of the press; the table at the top lists, for reject and accept, only what was sent after the choice. Full detail is in <code>summary.csv</code>, "
        "<code>cookies.csv</code> and <code>tracker_requests.csv</code> next to this file.</footer></main></body></html>"
    )
    return "".join(out)
