"""Pages from the third adversarial review, which went after the rules the
second one had added: the "saved" notice, the pointer nudge, and the stricter
idea of what a cookie banner is."""
from __future__ import annotations

import pytest

from test_end_to_end import base_url  # noqa: F401  (fixture)
from test_hard_cases import _run

PAGES = [
    "ack_implied.html", "reconsent.html", "layer2_saved.html", "lazy_forget.html",
    "notify_prompt.html", "announce.html", "chat_iframe.html", "necessary_label.html",
    "footer_dialog.html", "h1_banner.html", "article_banner.html", "clip_close.html",
    "clip_close2.html", "long_banner.html", "a_b.html", "a-b.html",
]


@pytest.fixture(scope="module")
def third(base_url, tmp_path_factory):  # noqa: F811
    out = tmp_path_factory.mktemp("third")
    return _run([f"{base_url}/{page}" for page in PAGES], out, settle=3.5, banner_wait=3), out


def _cookies(record):
    return {c["name"]: c["value"] for c in record.cookies}


@pytest.mark.parametrize("page", ["ack_implied.html", "reconsent.html"])
def test_an_ok_or_a_close_that_was_already_on_the_banner_is_not_pressed_after_a_reject(third, page):
    """The site ignores "Decline"; its "OK" (or its X) accepts. Pressing that
    as if it were a confirmation would turn a reject into an accept."""
    reject = third[0][(page, "reject")]
    assert "choice" not in _cookies(reject)
    assert "notice closed" not in reject.choice_method
    assert reject.inconclusive_reason == "banner_still_visible_after_click"


def test_a_second_layer_that_asks_for_more_is_not_a_saved_notice(third):
    reject = third[0][("layer2_saved.html", "reject")]
    assert _cookies(reject) == {"ads": "reject"}
    assert reject.inconclusive_reason == "further_banner_without_reject_control"


def test_a_banner_that_waits_for_the_pointer_is_looked_for_again_after_the_reload(third):
    for scenario in ("reject", "accept"):
        assert third[0][("lazy_forget.html", scenario)].inconclusive_reason == "choice_not_persisted_after_reload"


@pytest.mark.parametrize("page", ["notify_prompt.html", "announce.html", "chat_iframe.html"])
def test_biscuits_and_chat_widgets_are_not_cookie_banners(third, page):
    assert third[0][(page, "baseline")].banner_found is False
    for scenario in ("reject", "accept"):
        record = third[0][(page, scenario)]
        assert record.inconclusive_reason == "no_banner_found"
        assert record.choice_method == "" and _cookies(record) == {}


def test_the_name_of_a_category_is_not_a_reject_button(third):
    reject = third[0][("necessary_label.html", "reject")]
    assert reject.inconclusive_reason == "reject_control_not_found"
    assert reject.choice_method == ""


@pytest.mark.parametrize(
    "page",
    ["footer_dialog.html", "h1_banner.html", "article_banner.html", "clip_close.html", "clip_close2.html",
     "long_banner.html"],
)
def test_banners_built_with_ordinary_html_are_answered(third, page):
    """A dialog with its own header and footer, one with an h1, one that is an
    article, one closed with clip-path, and one with a long legal text."""
    assert third[0][(page, "baseline")].banner_found is True
    for scenario in ("reject", "accept"):
        record = third[0][(page, scenario)]
        assert (record.status, record.inconclusive_reason) == ("ok", ""), record.choice_method
        assert _cookies(record).get("choice") == scenario


def test_two_addresses_that_look_alike_keep_their_own_screenshots(third):
    records, out = third
    first, second = records[("a_b.html", "baseline")], records[("a-b.html", "baseline")]
    assert first.screenshot != second.screenshot
    assert (out / first.screenshot).is_file() and (out / second.screenshot).is_file()
    assert first.banner_found is True and second.banner_found is False
