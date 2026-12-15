"""Pages from the fifth adversarial review (five reviewers): prompts that are
not about consent, notices that contradict the press in other words, banners
inside embedded players, native dialogs, and presses that leave the site."""
from __future__ import annotations

import pytest

from test_end_to_end import base_url  # noqa: F401  (fixture)
from test_hard_cases import _run

NOT_BANNERS = ["fp_restock_site.html", "fp_promo_serve.html", "fp_age_gate.html", "fp_sticky_nav.html",
               "fp_app_shell.html", "embed_only.html"]
ANSWERED = ["fn_blog_uses.html", "fn_store_uses.html", "fn_wed_like.html", "sticky_buttons.html",
            "sticky_header_banner.html", "static_top.html", "accordion.html"]
OTHER = ["ack_thanks_accepting.html", "ack_only_essential.html", "contra_declined.html", "embed_plus_cky.html",
         "tp_script.html", "tp_hidden_ot.html", "m_confirm_cancel_accepts.html", "m_offsite.html", "frames30.html"]


@pytest.fixture(scope="module")
def fifth(base_url, tmp_path_factory):  # noqa: F811
    out = tmp_path_factory.mktemp("fifth")
    return _run([f"{base_url}/{page}" for page in NOT_BANNERS + ANSWERED + OTHER], out, settle=3.5, banner_wait=3)


def _cookies(record):
    return {c["name"]: c["value"] for c in record.cookies}


@pytest.mark.parametrize("page", NOT_BANNERS)
def test_shop_prompts_age_gates_and_embedded_players_are_not_the_sites_banner(fifth, page):
    assert fifth[(page, "baseline")].banner_found is False
    for scenario in ("reject", "accept"):
        record = fifth[(page, scenario)]
        assert (record.inconclusive_reason, record.choice_method) == ("no_banner_found", "")


@pytest.mark.parametrize("page", ANSWERED)
def test_more_ordinary_banners_are_answered(fifth, page):
    assert fifth[(page, "baseline")].banner_recognised_by == "wording"
    for scenario in ("reject", "accept"):
        record = fifth[(page, scenario)]
        assert (record.status, record.inconclusive_reason) == ("ok", ""), record.choice_method
        assert _cookies(record).get("choice") == scenario[0]


@pytest.mark.parametrize(
    "page, scenario",
    [("ack_thanks_accepting.html", "reject"), ("ack_only_essential.html", "accept"), ("contra_declined.html", "accept")],
)
def test_a_notice_that_contradicts_the_press_in_other_words_is_never_ok(fifth, page, scenario):
    record = fifth[(page, scenario)]
    assert record.status == "inconclusive"
    assert "notice closed" not in record.choice_method


def test_the_sites_own_platform_is_named_not_the_one_inside_an_embed(fifth):
    for scenario in ("baseline", "reject", "accept"):
        assert fifth[("embed_plus_cky.html", scenario)].cmp == "CookieYes"
    assert fifth[("embed_plus_cky.html", "reject")].status == "ok"
    assert fifth[("embed_plus_cky.html", "baseline")].banner_recognised_by == "platform"


@pytest.mark.parametrize("page", ["tp_script.html", "tp_hidden_ot.html"])
def test_a_banner_recognised_by_its_wording_is_not_given_a_platforms_name(fifth, page):
    baseline = fifth[(page, "baseline")]
    assert baseline.cmp == "Unidentified (custom banner)"
    assert "also seen" in baseline.cmp_evidence


def test_a_native_confirm_after_the_press_makes_the_scenario_inconclusive(fifth):
    reject = fifth[("m_confirm_cancel_accepts.html", "reject")]
    assert reject.inconclusive_reason == "native_dialog_during_choice"
    assert any("confirm()" in note for note in reject.notes)


def test_nothing_is_pressed_on_another_site(fifth):
    reject = fifth[("m_offsite.html", "reject")]
    assert reject.choice_method.count("->") == 0
    assert reject.status == "ok" and _cookies(reject).get("cky") == "reject"
    assert any("the audited page was opened again" in note for note in reject.notes)


def test_a_consent_iframe_after_thirty_ad_iframes_is_still_seen(fifth):
    assert fifth[("frames30.html", "baseline")].banner_found is True
    assert fifth[("frames30.html", "reject")].status == "ok"
