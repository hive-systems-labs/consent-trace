"""Pages from the second adversarial review.

Three reviewers tried to break the corrected version. The first half of this
file are pages that were reported as completed scenarios and were not; the
second half are banners any visitor answers with one click and the tool gave
up on.
"""
from __future__ import annotations

import pytest

from test_end_to_end import base_url  # noqa: F401  (fixture)
from test_hard_cases import _run

PAGES = [
    "nl_consent.html",
    "spa_single.html",
    "offscreen.html",
    "iframe_cover.html",
    "hover_swap.html",
    "hash_decline.html",
    "qroute.html?page=home",
    "nag.html",
    "conflict.html",
    "slideout.html",
    "collapse.html",
    "toast_ok.html",
    "confirm.html",
    "interaction.html",
    "complianz_dup.html",
    "icon_label.html",
    "div_buttons.html",
    "shadow_slot.html",
]


@pytest.fixture(scope="module")
def second(base_url, tmp_path_factory):  # noqa: F811
    return _run([f"{base_url}/{page}" for page in PAGES], tmp_path_factory.mktemp("second"), settle=3.5, banner_wait=3)


def _cookies(record):
    return {c["name"]: c["value"] for c in record.cookies}


# ---------------------------------------------------- not what the row would say


@pytest.mark.parametrize("page", ["nl_consent.html", "spa_single.html", "offscreen.html"])
def test_pages_without_a_cookie_banner_are_not_given_one(second, page):
    """A newsletter form that says "you consent to receive e-mails", a promo
    on a short page whose footer links to the cookie policy, and banner markup
    parked off screen: none of them is a cookie banner a visitor answers."""
    assert second[(page, "baseline")].banner_found is False
    for scenario in ("reject", "accept"):
        record = second[(page, scenario)]
        assert record.inconclusive_reason == "no_banner_found"
        assert record.choice_method == ""
        assert _cookies(record) == {}


def test_a_frame_control_under_the_sites_own_bar_is_not_pressed_through_it(second):
    """The reject button lives in an iframe and the page's own "Accept all"
    sits on top of it. Pressing at that point would accept."""
    reject = second[("iframe_cover.html", "reject")]
    assert "own" not in _cookies(reject)
    assert reject.status == "inconclusive"


def test_buttons_that_swap_under_the_pointer_are_not_pressed(second):
    reject = second[("hover_swap.html", "reject")]
    assert _cookies(reject).get("choice") != "accept"
    assert reject.status == "inconclusive"
    assert reject.inconclusive_reason == "reject_control_not_reachable"


@pytest.mark.parametrize("page", ["hash_decline.html", "qroute.html?page=home"])
def test_a_decline_that_only_changes_the_hash_or_the_query_is_not_a_reject(second, page):
    reject = second[(page, "reject")]
    assert reject.inconclusive_reason == "reject_control_left_the_page"
    assert "choice" not in _cookies(reject)
    assert second[(page, "accept")].status == "ok"


def test_a_banner_that_comes_back_seconds_later_is_seen(second):
    reject = second[("nag.html", "reject")]
    assert reject.status == "inconclusive"
    assert reject.inconclusive_reason == "banner_still_visible_after_click"
    assert second[("nag.html", "accept")].status == "ok"


def test_the_platform_named_is_the_one_whose_banner_was_shown(second):
    """A OneTrust script in the page, a Cookiebot banner on screen."""
    for scenario in ("baseline", "reject", "accept"):
        record = second[("conflict.html", scenario)]
        assert record.cmp == "Cookiebot"
        assert "banner shown" in record.cmp_evidence and "OneTrust" in record.cmp_evidence
    assert second[("conflict.html", "reject")].choice_method.startswith("Cookiebot selector")


# ------------------------------------------- one click for a visitor, and for us


@pytest.mark.parametrize(
    "page",
    ["slideout.html", "collapse.html", "toast_ok.html", "confirm.html", "interaction.html",
     "complianz_dup.html", "icon_label.html", "div_buttons.html", "shadow_slot.html"],
)
def test_ordinary_banners_are_answered(second, page):
    """Closed by sliding away or collapsing, a "saved" notice with an OK, an
    "are you sure?" step, a banner that waits for the pointer, a hidden copy of
    the markup before the visible one, icons and screen-reader text inside the
    buttons, buttons that are plain divs, and custom elements."""
    assert second[(page, "baseline")].banner_found is True
    for scenario in ("reject", "accept"):
        record = second[(page, scenario)]
        assert (record.status, record.inconclusive_reason) == ("ok", ""), record.choice_method
        assert _cookies(record).get("choice") == scenario


def test_closing_a_saved_notice_is_recorded_as_such(second):
    assert 'notice closed with "OK"' in second[("toast_ok.html", "reject")].choice_method
    assert "pointer moved" in " ".join(second[("interaction.html", "baseline")].notes)
