"""Pages from the fourth adversarial review: notices that say the opposite of
what was pressed, prompts that are not about consent, and ordinary wordings
the stricter rules had started to refuse."""
from __future__ import annotations

import pytest

from test_end_to_end import base_url  # noqa: F401  (fixture)
from test_hard_cases import _run

PAGES = [
    "reject_says_accepted.html", "accept_says_rejected.html", "fp_wrapper_footer.html", "fp_bakery_notify.html",
    "fn_help_us.html", "fn_serve.html", "fn_are_used.html", "fn_enable.html", "tabs_nav.html", "clip_round.html",
    "switch_necessary.html",
]


@pytest.fixture(scope="module")
def fourth(base_url, tmp_path_factory):  # noqa: F811
    out = tmp_path_factory.mktemp("fourth")
    return _run([f"{base_url}/{page}" for page in PAGES], out, settle=3.5, banner_wait=3)


def _cookies(record):
    return {c["name"]: c["value"] for c in record.cookies}


@pytest.mark.parametrize("page, scenario", [("reject_says_accepted.html", "reject"), ("accept_says_rejected.html", "accept")])
def test_a_notice_that_says_the_opposite_of_the_press_is_never_ok(fourth, page, scenario):
    record = fourth[(page, scenario)]
    assert record.status == "inconclusive"
    assert "notice closed" not in record.choice_method


@pytest.mark.parametrize("page", ["fp_wrapper_footer.html", "fp_bakery_notify.html"])
def test_an_app_prompt_and_a_bakery_prompt_are_not_cookie_banners(fourth, page):
    assert fourth[(page, "baseline")].banner_found is False
    for scenario in ("reject", "accept"):
        record = fourth[(page, scenario)]
        assert (record.inconclusive_reason, record.choice_method) == ("no_banner_found", "")


@pytest.mark.parametrize(
    "page", ["fn_help_us.html", "fn_serve.html", "fn_are_used.html", "fn_enable.html", "tabs_nav.html", "clip_round.html"]
)
def test_ordinary_wordings_and_layouts_are_answered(fourth, page):
    assert fourth[(page, "baseline")].banner_found is True
    for scenario in ("reject", "accept"):
        record = fourth[(page, scenario)]
        assert (record.status, record.inconclusive_reason) == ("ok", ""), record.choice_method
        assert _cookies(record).get("choice") == scenario


def test_a_category_switch_is_not_a_reject_button(fourth):
    reject = fourth[("switch_necessary.html", "reject")]
    assert (reject.inconclusive_reason, reject.choice_method) == ("reject_control_not_found", "")
