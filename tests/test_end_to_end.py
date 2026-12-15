"""Runs the real auditor against synthetic pages served from localhost.

Requests to anything other than localhost are answered locally with an empty
204, so the suite never contacts a real tracker. The auditor still sees them.
"""
from __future__ import annotations

import asyncio
import csv
import functools
import http.server
import threading
from pathlib import Path

import pytest

from consent_trace.audit import Options, run
from consent_trace.report import analyse, write_outputs

SITE = Path(__file__).parent / "fixtures" / "site"


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # keep test output readable
        pass


@pytest.fixture(scope="module")
def base_url():
    handler = functools.partial(_Quiet, directory=str(SITE))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


async def _offline(context):
    async def handle(route):
        if "127.0.0.1" in route.request.url or "//localhost:" in route.request.url:
            await route.continue_()
        else:
            await route.fulfill(status=204, body="")

    await context.route("**/*", handle)


def _audit(urls, out_dir):
    opts = Options(settle=0.6, banner_wait=2, concurrency=2, headless=True)
    records, meta = asyncio.run(
        run(urls, opts, out_dir, hook=_offline, progress=lambda _: None, check_egress=False)
    )
    return {(r.url.rsplit("/", 1)[-1], r.scenario): r for r in records}, records, meta


@pytest.fixture(scope="module")
def audited(base_url, tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("run")
    pages = ["index.html", "stuck.html", "forgetful.html", "nobanner.html", "layered.html"]
    by_key, records, meta = _audit([f"{base_url}/{page}" for page in pages], out_dir)
    return by_key, records, meta, out_dir


def test_three_sessions_are_independent(audited):
    by_key = audited[0]
    baseline = by_key[("index.html", "baseline")]
    reject = by_key[("index.html", "reject")]
    accept = by_key[("index.html", "accept")]
    assert [r.status for r in (baseline, reject, accept)] == ["ok", "ok", "ok"]
    names = lambda record: {cookie["name"] for cookie in record.cookies}
    assert names(baseline) == {"session_pref"}
    assert "_ga" in names(accept) and "_ga" not in names(reject)
    # Nothing from the accept session leaked into the others.
    assert "fixture_consent" not in names(baseline)


def test_tracker_before_any_choice_is_reported(audited):
    facts = analyse(audited[0][("index.html", "baseline")])
    assert facts["trackers_sending"] == ["Meta Pixel"]
    assert facts["gcs"] == []


def test_reject_and_accept_show_different_consent_mode_signals(audited):
    by_key = audited[0]
    reject = analyse(by_key[("index.html", "reject")])
    accept = analyse(by_key[("index.html", "accept")])
    assert any(value.endswith("G100") for value in reject["gcs"])
    assert any(value.endswith("G111") for value in accept["gcs"])
    assert "_ga (Google Analytics)" in accept["tracking_cookies"]
    assert reject["tracking_cookies"] == []
    assert by_key[("index.html", "accept")].datalayer_consent[-1]["command"] == "update"
    assert by_key[("index.html", "reject")].choice_method == 'button text "Reject all"'


def test_choice_survives_reload(audited):
    accept = audited[0][("index.html", "accept")]
    assert accept.choice_confirmed == "banner dismissed"
    assert any(r["phase"] == "after_reload" and "g/collect" in r["url"] for r in accept.requests)


def test_banner_that_ignores_reject_is_inconclusive(audited):
    by_key = audited[0]
    assert by_key[("stuck.html", "accept")].status == "ok"
    stuck = by_key[("stuck.html", "reject")]
    assert stuck.status == "inconclusive"
    assert stuck.inconclusive_reason == "banner_still_visible_after_click"


def test_choice_that_is_not_stored_is_inconclusive(audited):
    forgetful = audited[0][("forgetful.html", "reject")]
    assert forgetful.status == "inconclusive"
    assert forgetful.inconclusive_reason == "choice_not_persisted_after_reload"


def test_page_without_banner_is_inconclusive_and_popup_is_not_pressed(audited):
    by_key = audited[0]
    assert by_key[("nobanner.html", "baseline")].status == "ok"
    assert by_key[("nobanner.html", "baseline")].banner_found is False
    for scenario in ("reject", "accept"):
        record = by_key[("nobanner.html", scenario)]
        assert record.status == "inconclusive"
        assert record.inconclusive_reason == "no_banner_found"
        assert record.choice_method == ""
    assert analyse(by_key[("nobanner.html", "baseline")])["trackers_sending"] == ["LinkedIn Insight Tag"]


def test_stacked_banners_are_answered_in_turn(audited):
    by_key = audited[0]
    accept = by_key[("layered.html", "accept")]
    assert accept.status == "ok"
    assert accept.choice_method == 'button text "Yes, I agree" -> button text "Accept all"'
    # The second layer only offers a link to settings, so a full reject is not possible in one pass.
    reject = by_key[("layered.html", "reject")]
    assert reject.status == "inconclusive"
    assert reject.inconclusive_reason == "further_banner_without_reject_control"
    assert reject.choice_method == 'button text "I do not agree"'


def test_session_that_misses_a_banner_seen_elsewhere_is_flagged(base_url, tmp_path):
    # The banner on this page only appears from the second visit of the test run on.
    calls = {"n": 0}

    async def late_banner(context):
        await _offline(context)
        calls["n"] += 1
        if calls["n"] == 1:
            await context.add_init_script("document.addEventListener('DOMContentLoaded', () => document.getElementById('consent-banner')?.remove())")

    opts = Options(settle=0.6, banner_wait=2, concurrency=1, headless=True)
    records, _ = asyncio.run(
        run([f"{base_url}/stuck.html"], opts, tmp_path, hook=late_banner, progress=lambda _: None, check_egress=False)
    )
    baseline = next(r for r in records if r.scenario == "baseline")
    assert baseline.banner_found is False
    assert baseline.status == "inconclusive"
    assert baseline.inconclusive_reason == "banner_seen_in_other_sessions_only"


def test_unreachable_site_does_not_stop_the_batch(base_url, tmp_path):
    by_key, records, _ = _audit(["http://127.0.0.1:9/", f"{base_url}/index.html"], tmp_path)
    assert all(r.status == "inconclusive" and r.inconclusive_reason.startswith("navigation_failed")
               for r in records if r.url.endswith(":9/"))
    assert by_key[("index.html", "baseline")].status == "ok"


def test_outputs_are_written_and_flag_inconclusive_rows(audited):
    _, records, meta, out_dir = audited
    paths = write_outputs(records, meta, out_dir)
    with paths["summary"].open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 15
    assert all(row["url"].endswith(".html") for row in rows)
    inconclusive = [row for row in rows if row["status"] == "inconclusive"]
    # stuck/reject, forgetful/reject+accept, nobanner/reject+accept, layered/reject
    assert len(inconclusive) == 6
    assert all(row["inconclusive_reason"] for row in inconclusive)
    assert all(not row["inconclusive_reason"] for row in rows if row["status"] == "ok")
    assert (out_dir / rows[0]["screenshot"]).is_file()
    assert "inconclusive" in paths["report"].read_text(encoding="utf-8")
    with paths["cookies"].open(encoding="utf-8-sig", newline="") as handle:
        assert any(row["name"] == "_ga" and row["scenario"] == "accept" for row in csv.DictReader(handle))
