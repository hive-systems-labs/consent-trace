"""Cases where a careless auditor reports a clean result that never happened.

Each page here once produced a scenario marked ``ok`` that was not what it
claimed to be. They came out of an adversarial review of the first version.
"""
from __future__ import annotations

import asyncio

import pytest

from consent_trace.audit import Options, run
from consent_trace.report import analyse
from test_end_to_end import _offline, base_url  # noqa: F401  (base_url is a fixture)

PAGES = [
    "newsletter.html",
    "promo.html",
    "preticked.html",
    "declinelink.html",
    "hiddenreject.html",
    "belowfold.html",
    "missing.html",
    "overlay.html",
]


def _run(urls, out_dir, **overrides):
    opts = Options(**{"settle": 0.6, "banner_wait": 2, "concurrency": 3, "headless": True, **overrides})
    records, _ = asyncio.run(run(urls, opts, out_dir, hook=_offline, progress=lambda _: None, check_egress=False))
    return {(r.url.rsplit("/", 1)[-1], r.scenario): r for r in records}


@pytest.fixture(scope="module")
def hard(base_url, tmp_path_factory):  # noqa: F811
    return _run([f"{base_url}/{page}" for page in PAGES], tmp_path_factory.mktemp("hard"))


@pytest.mark.parametrize("page", ["newsletter.html", "promo.html"])
def test_popups_that_are_not_about_cookies_are_left_alone(hard, page):
    assert hard[(page, "baseline")].banner_found is False
    for scenario in ("reject", "accept"):
        record = hard[(page, scenario)]
        assert record.inconclusive_reason == "no_banner_found"
        assert record.choice_method == ""
        assert {c["name"] for c in record.cookies} == set()


def test_saving_a_preticked_panel_is_not_a_reject(hard):
    reject = hard[("preticked.html", "reject")]
    assert reject.status == "inconclusive"
    assert reject.inconclusive_reason == "reject_control_not_found"
    assert "OptanonConsent" not in {c["name"] for c in reject.cookies}
    assert hard[("preticked.html", "accept")].status == "ok"


def test_a_decline_link_that_leaves_the_page_is_not_a_reject(hard):
    reject = hard[("declinelink.html", "reject")]
    assert reject.status == "inconclusive"
    assert reject.inconclusive_reason == "reject_control_left_the_page"
    assert hard[("declinelink.html", "accept")].status == "ok"


def test_a_control_nobody_can_see_is_not_pressed(hard):
    reject = hard[("hiddenreject.html", "reject")]
    assert reject.status == "inconclusive"
    assert reject.inconclusive_reason == "reject_control_not_found"
    assert "hidden_choice" not in {c["name"] for c in reject.cookies}
    accept = hard[("hiddenreject.html", "accept")]
    assert accept.status == "ok"
    assert {c["name"]: c["value"] for c in accept.cookies}["hidden_choice"] == "accept"


def test_the_page_is_never_scrolled(hard):
    for scenario in ("baseline", "reject", "accept"):
        record = hard[("belowfold.html", scenario)]
        assert "page_was_scrolled" not in {c["name"] for c in record.cookies}
        assert record.banner_found is True
    assert hard[("belowfold.html", "reject")].inconclusive_reason == "reject_control_needs_scrolling"
    assert hard[("belowfold.html", "accept")].inconclusive_reason == "accept_control_needs_scrolling"


def test_a_covered_control_is_skipped_for_the_one_on_top(hard):
    # The site's own bar comes first in the page but sits under a dialog.
    accept = hard[("overlay.html", "accept")]
    assert accept.status == "ok"
    assert accept.choice_method == 'button text "I agree" -> button text "Yes, I agree"'
    reject = hard[("overlay.html", "reject")]
    assert reject.choice_method == 'button text "I do not agree"'
    assert reject.inconclusive_reason == "further_banner_without_reject_control"


def test_an_error_page_is_not_a_clean_baseline(hard):
    baseline = hard[("missing.html", "baseline")]
    assert baseline.http_status == 404
    assert baseline.status == "inconclusive"
    assert (baseline.inconclusive_reason, baseline.inconclusive_detail) == ("http_error", "HTTP 404")


def test_a_slow_banner_that_forgets_is_caught_after_reload(base_url, tmp_path):  # noqa: F811
    by_key = _run([f"{base_url}/lateforgetful.html"], tmp_path, banner_wait=5)
    for scenario in ("reject", "accept"):
        record = by_key[("lateforgetful.html", scenario)]
        assert record.banner_after_s and record.banner_after_s >= 2
        assert record.inconclusive_reason == "choice_not_persisted_after_reload"


def test_two_pages_of_one_host_keep_separate_screenshots_and_rows(base_url, tmp_path):  # noqa: F811
    urls = [f"{base_url}/index.html?v=1", f"{base_url}/index.html?v=2"]
    opts = Options(settle=0.6, banner_wait=2, headless=True, scenarios=("baseline",))
    records, _ = asyncio.run(run(urls, opts, tmp_path, hook=_offline, progress=lambda _: None, check_egress=False))
    assert [r.url for r in records] == urls
    assert len({r.screenshot for r in records}) == 2
    assert all((tmp_path / r.screenshot).is_file() for r in records)
    assert {row["url"] for r in records for row in analyse(r)["cookie_rows"]} == set(urls)
