"""Unit-level cases from the second adversarial review: what the tool claims
to have seen, and how it copes with the files and options people give it."""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest

from consent_trace import cli
from consent_trace.audit import Record, proxy_settings
from consent_trace.cli import normalise_url, read_sites
from consent_trace.domains import host_of, is_third_party, registrable
from consent_trace.report import TRACKER_COLUMNS, OutputLocked, analyse, render_html, write_outputs
from consent_trace.trackers import classify_cookie, classify_request


def _kind(url):
    signature = classify_request(url)
    return (signature.name, signature.kind) if signature else None


# ------------------------------------------------------------------ requests


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://js-eu1.hs-scripts.com/123.js", ("HubSpot", "loader")),
        ("https://analytics.example.org/matomo.php", ("Matomo", "hit")),  # POST or beacon: no query string
        ("https://www.facebook.com/tr", ("Meta Pixel", "hit")),
        ("https://c.clarity.ms/c.gif", ("Microsoft Clarity", "hit")),
        ("https://a.klaviyo.com/client/events/?company_id=X", ("Klaviyo", "hit")),
        ("https://logx.optimizely.com/v1/events", ("Optimizely", "hit")),
        ("https://dpm.demdex.net/id?d_visid_ver=5", ("Adobe Audience Manager", "hit")),
        ("https://edge.adobedc.net/ee/v1/interact?configId=1", ("Adobe Experience Platform", "hit")),
        ("https://cdn.example.com/collect?v=2&tid=G-ABC1234&gcs=G111", ("Google Analytics 4", "hit")),
        ("https://sgtm.example.com/gtm.js?id=GTM-ABC", ("Google Tag Manager", "loader")),
        ("https://alb.reddit.com/rp.gif?id=1", ("Reddit Pixel", "hit")),
        ("https://eu.i.posthog.com/e/", ("PostHog", "hit")),
        ("https://sb.scorecardresearch.com/p?c1=2", ("comScore", "hit")),
        ("https://pixel.wp.com/g.gif?v=ext", ("Jetpack / WordPress.com Stats", "hit")),
    ],
)
def test_requests_that_used_to_slip_through(url, expected):
    assert _kind(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/search/facebook.com/tr/",
        "https://example.com/blog/how-we-use-hotjar.com/",
        "https://myhotjar.com/",
        "https://notdoubleclick.net/x",
        "https://shop.example.com/products/clarity.ms/",
        "https://example.com/collect?foo=1",
    ],
)
def test_a_vendor_name_in_a_path_or_inside_another_host_is_not_that_vendor(url):
    assert classify_request(url) is None


def test_recommendation_thumbnails_are_not_data_being_sent():
    assert _kind("https://cdn.taboola.com/libtrc/static/thumbnails/abc.jpg") == ("Taboola", "loader")
    assert _kind("https://images.outbrain.com/transform/v3/abc.jpg") == ("Outbrain", "loader")


def test_google_products_are_not_lumped_together():
    assert _kind("https://stats.g.doubleclick.net/j/collect?v=1")[0] == "Google Analytics (Universal)"
    assert _kind("https://securepubads.g.doubleclick.net/gampad/ads?x=1")[0] == "Google Ad Manager"
    assert _kind("https://connect.facebook.net/en_US/sdk.js") == ("Facebook SDK", "loader")
    assert _kind("https://connect.facebook.net/en_US/fbevents.js") == ("Meta Pixel", "loader")
    assert _kind("https://www.googletagmanager.com/gtag/js?id=DC-123")[0] == "Google Floodlight"


# ------------------------------------------------------------------- cookies


@pytest.mark.parametrize("name", ["s_visit", "s_video_pref", "S_VIEW", "_gathering", "_hjson"])
def test_a_sites_own_cookie_is_not_a_vendors(name):
    assert classify_cookie(name) == ("", "")


@pytest.mark.parametrize(
    "name, domain, vendor",
    [
        ("__gads", "example.com", "Google AdSense / Ad Manager"),
        ("FPID", "example.com", "Google Analytics (server-side)"),
        ("YSC", ".youtube.com", "YouTube"),
        ("cto_bundle", "example.com", "Criteo"),
        ("_rdt_uuid", "example.com", "Reddit"),
        ("uuid2", ".adnxs.com", "Xandr (AppNexus)"),
        ("_hjSessionUser_123", "example.com", "Hotjar"),
    ],
)
def test_tracking_cookies_that_used_to_go_unrecognised(name, domain, vendor):
    assert classify_cookie(name, domain)[0] == vendor


# ------------------------------------------------------------------- domains


def test_customers_of_one_hosting_platform_are_different_parties():
    assert is_third_party("https://tracker.github.io/x.js", "https://victim.github.io/")
    assert is_third_party("https://a.herokuapp.com/", "https://b.herokuapp.com/")
    assert registrable("https://www.ayuntamiento.gob.es/") == "ayuntamiento.gob.es"
    assert host_of("https://[2001:db8::1]:8080/x") == "2001:db8::1"
    assert registrable("[::1]:8080") == "::1"


# -------------------------------------------------------------------- report


def _record(**overrides):
    record = Record(site="shop.test", url="https://shop.test/a", scenario="reject", final_url="https://shop.test/a")
    for key, value in overrides.items():
        setattr(record, key, value)
    return record


def _request(url, phase="after_choice"):
    return {"url": url, "method": "GET", "resource_type": "image", "phase": phase, "main_frame": True}


def test_tracker_rows_keep_the_audited_url_and_the_request_url_apart(tmp_path):
    hit = "https://www.google-analytics.com/g/collect?v=2&tid=G-1&gcs=G100"
    record = _record(requests=[_request(hit)])
    write_outputs([record], {"sites": 1}, tmp_path)
    assert len(TRACKER_COLUMNS) == len(set(TRACKER_COLUMNS))
    with (tmp_path / "tracker_requests.csv").open(encoding="utf-8-sig", newline="") as handle:
        (row,) = list(csv.DictReader(handle))
    assert row["url"] == "https://shop.test/a"
    assert row["request_url"] == hit


def test_a_ping_sent_with_consent_denied_says_so_next_to_the_name():
    record = _record(requests=[_request("https://www.google-analytics.com/g/collect?v=2&tid=G-1&gcs=G100&gcd=13p3p3p2p5l1")])
    assert analyse(record)["trackers_sending_after_choice"] == ["Google Analytics 4 [gcs G100]"]


def test_a_gcs_parameter_on_an_unrelated_request_is_not_a_consent_signal():
    record = _record(requests=[_request("https://example.com/search?gcs=G111")])
    facts = analyse(record)
    assert facts["gcs"] == [] and facts["tracker_rows"] == []


def test_every_consent_signal_has_a_row_behind_it():
    record = _record(requests=[_request("https://www.googletagmanager.com/td?id=GTM-1&gcs=G101&gcd=13r3p3p2p5l1")])
    facts = analyse(record)
    assert facts["gcs"] == ["after_choice:G101"]
    assert [(row["kind"], row["gcs"]) for row in facts["tracker_rows"]] == [("signal", "G101")]
    assert facts["trackers_sending"] == []


def test_a_consent_state_that_changes_and_changes_back_is_shown_in_order():
    base = "https://www.google-analytics.com/g/collect?v=2&tid=G-1&gcd="
    values = ["13p3p3p2p5l1", "13v3v3v2v5l1", "13p3p3p2p5l1"]
    record = _record(requests=[_request(base + value, "initial_load") for value in values])
    facts = analyse(record)
    assert facts["gcd"] == [f"initial_load:{value}" for value in values]
    page = render_html([(record, facts)], {"sites": 1})
    assert "gcd 13p3p3p2p5l1" in page and "gcd 13v3v3v2v5l1" not in page  # the last value, not the last new one


def test_cookie_lifetime_is_measured_from_when_it_was_read():
    cookie = {"name": "_gid", "domain": "shop.test", "value": "x", "expires": 1_000_000 + 86400}
    record = _record(cookies=[cookie], captured_at=1_000_000.0)
    assert analyse(record)["cookie_rows"][0]["expires_days"] == 1.0


def test_a_results_file_open_in_excel_does_not_lose_the_others(tmp_path, monkeypatch):
    record = _record()
    write_outputs([record], {"sites": 1}, tmp_path)
    real_replace = __import__("os").replace

    def locked(source, target):
        if Path(target).name == "summary.csv":
            raise PermissionError(13, "Permission denied")
        return real_replace(source, target)

    monkeypatch.setattr("consent_trace.report.os.replace", locked)
    with pytest.raises(OutputLocked):
        write_outputs([record], {"sites": 1}, tmp_path)
    assert (tmp_path / "report.html").is_file() and not list(tmp_path.glob("*.tmp"))
    paths = write_outputs([record], {"sites": 1}, tmp_path, fallback=True)
    assert paths["summary"].name == "summary.new.csv" and paths["summary"].is_file()


def test_a_stopped_run_says_how_many_sites_it_covers(tmp_path):
    write_outputs([_record()], {"sites": 8, "interrupted": True}, tmp_path)
    page = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "1 of 8 sites" in page and "Partial results" in page
    assert json.loads((tmp_path / "run.json").read_text(encoding="utf-8"))["sites_in_results"] == 1


# ----------------------------------------------------------------------- CLI


def test_proxy_credentials_are_handed_to_the_browser_separately():
    assert proxy_settings("http://user:p%40ss@proxy.example:8080") == {
        "server": "http://proxy.example:8080", "username": "user", "password": "p@ss"}
    assert proxy_settings("http://proxy.example:8080") == {"server": "http://proxy.example:8080"}


def _sites(tmp_path, data: bytes, name="sites.csv"):
    path = tmp_path / name
    path.write_bytes(data)
    return path


def test_lists_saved_by_excel_in_other_formats_are_read(tmp_path):
    expected = ["https://example.com", "https://example.org"]
    text = "url\r\nexample.com\r\nexample.org\r\n"
    assert read_sites(_sites(tmp_path, text.encode("utf-16")))[0] == expected  # "Unicode Text"
    assert read_sites(_sites(tmp_path, text.replace("\r\n", "\r").encode("utf-8")))[0] == expected  # CSV (Macintosh)


def test_a_workbook_renamed_to_csv_is_explained(tmp_path):
    with pytest.raises(cli.InputError, match="Excel workbook"):
        read_sites(_sites(tmp_path, b"PK\x03\x04" + b"\x00" * 50))


def test_one_site_spelled_several_ways_is_audited_once(tmp_path):
    text = "example.com\nwww.example.com\nhttp://example.com/\nhttps://example.com/About/\nexample.com/About\n"
    assert read_sites(_sites(tmp_path, text.encode()))[0] == ["https://example.com", "https://example.com/About/"]


def test_more_headers_and_international_domains_are_understood(tmp_path):
    assert read_sites(_sites(tmp_path, "Client,Site\nAcme,acme.example\n".encode()))[0] == ["https://acme.example"]
    assert normalise_url("https://bücher.de") == "https://xn--bcher-kva.de"
    assert normalise_url("пример.рф") == "https://xn--e1afmkfd.xn--p1ai"
    assert normalise_url("https://example.com.") == "https://example.com"


def test_a_semicolon_inside_an_address_does_not_split_it(tmp_path):
    urls, skipped = read_sites(_sites(tmp_path, b"https://example.com/?a=1;b=2\nhttps://example.org\n"))
    assert urls == ["https://example.com?a=1;b=2", "https://example.org"] and skipped == []


@pytest.mark.parametrize(
    "option",
    [["--settle", "-1"], ["--settle", "nan"], ["--scenario-timeout", "0"], ["--concurrency", "abc"],
     ["--require-country", "Britain"], ["--proxy", "proxy.example:8080"],
     ["--proxy", "socks5://user:pass@proxy.example:1080"]],
)
def test_options_that_make_no_sense_are_refused_before_anything_runs(option, capsys):
    with pytest.raises(SystemExit) as stop:
        cli.build_parser().parse_args(["sites.csv", *option])
    assert stop.value.code == 2
    assert "_" not in capsys.readouterr().err.split("error:")[-1].split(":")[-1]  # no internal names


def test_uk_is_accepted_for_gb():
    assert cli.build_parser().parse_args(["sites.csv", "--require-country", "uk"]).require_country == "GB"


def test_an_output_path_that_is_a_file_is_refused_up_front(tmp_path, capsys):
    sites = _sites(tmp_path, b"example.com\n")
    blocker = tmp_path / "out.txt"
    blocker.write_text("x")
    assert cli.main([str(sites), "--out", str(blocker)]) == 2
    assert "is a file" in capsys.readouterr().err


# ------------------------------------------------- third review: data and use


@pytest.mark.parametrize(
    "url",
    ["https://www.hotjar.com/", "https://mouseflow.com/", "https://www.taboola.com/logo.png",
     "https://www.criteo.com/", "https://www.outbrain.com/", "https://heapanalytics.com/",
     "https://px.ads.linkedin.com.example.org/x", "https://ws12.hotjar.community/",
     "https://cdn.example.com/b/ss/fonts.woff", "https://example.com/blog/matomo.js-vs-ga",
     "https://example.com/out?to=https://www.google-analytics.com/g/collect"],
)
def test_a_vendors_own_website_or_a_lookalike_is_not_its_tracker(url):
    assert classify_request(url) is None


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://connect.facebook.net/signals/config/123?v=2.9", ("Meta Pixel", "loader")),
        ("https://www.google.es/ads/ga-audiences?tid=G-S5RQ7FTGVR", ("Google Analytics 4 (advertising features)", "hit")),
        ("https://pagead2.googlesyndication.com/ccm/collect?tid=DC-123", ("Google Floodlight", "hit")),
        ("https://www.googleadservices.com/ccm/conversion/1/", ("Google Ads", "hit")),
        ("https://pagead2.googlesyndication.com/ccm/collect?en=page_view&tid=AW-123&gcs=G100", ("Google Ads", "hit")),
        ("https://tpc.googlesyndication.com/simgad/123", ("Google ad serving (AdSense / Ad Manager)", "loader")),
        ("https://analytics.google.com/g/s/collect?dma=1", ("Google Analytics 4", "hit")),
        ("https://sst.shop.test/g/s/collect?dma=1&gcs=G111", ("Google Analytics 4", "hit")),
        ("https://acme.tt.omtrdc.net/rest/v1/delivery", ("Adobe Target", "hit")),
        ("https://config.aps.amazon-adsystem.com/configs/1", ("Amazon Ads", "loader")),
    ],
)
def test_products_named_for_what_they_are(url, expected):
    assert _kind(url) == expected


def test_more_cookies_of_vendors_the_tool_says_it_knows():
    assert classify_cookie("MUID", ".clarity.ms")[0].startswith("Microsoft (set by Clarity")
    for name, vendor in [("pa_vid", "Piano"), ("_pcid", "Piano"), ("_hp5_id.123", "Heap"), ("ttcsid_ABC", "TikTok"),
                         ("optimizelyEndUserId", "Optimizely"), ("intercom-id-abc", "Intercom")]:
        assert classify_cookie(name, "example.com")[0] == vendor


def test_gcd_is_read_by_position_even_with_letters_it_does_not_know():
    from consent_trace.consent_mode import parse_gcd
    decoded = parse_gcd("13r3r3X2r5l1")
    assert decoded["ad_user_data"] == "unknown (X)"
    assert decoded["ad_personalization"].startswith("granted")


def test_the_page_itself_is_not_a_tracker_and_a_redirect_does_not_make_the_site_third_party():
    record = Record(site="www.hotjar.test", url="https://www.bbc.co.uk", scenario="baseline", final_url="https://www.bbc.com/")
    record.requests = [
        {"url": "https://static.hotjar.com/", "method": "GET", "resource_type": "document", "phase": "initial_load", "main_frame": False},
        {"url": "https://www.bbc.co.uk/x.js", "method": "GET", "resource_type": "script", "phase": "initial_load", "main_frame": True},
    ]
    record.cookies = [{"name": "ckns_mvt", "domain": ".bbc.co.uk", "value": "1", "expires": -1}]
    facts = analyse(record)
    assert facts["cookie_rows"][0]["party"] == "first"
    assert "www.bbc.co.uk" not in facts["third_party_hosts"]
    own = Record(site="static.hotjar.com", url="https://static.hotjar.com/", scenario="baseline", final_url="https://static.hotjar.com/")
    own.requests = [{"url": "https://static.hotjar.com/", "method": "GET", "resource_type": "document", "phase": "initial_load", "main_frame": True}]
    assert analyse(own)["tracker_rows"] == []


def test_the_consent_state_says_how_many_requests_carried_it():
    ads = "https://www.google.com/pagead/1p-user-list/1/?"
    record = _record(requests=[_request(ads + "x=1"), _request(ads + "x=2"), _request(ads + "gcs=G100")])
    assert analyse(record)["trackers_sending_after_choice"] == ["Google Ads [gcs G100 on 1 of 3 requests]"]


def test_before_any_choice_in_the_summary_table_looks_at_every_session():
    hit = "https://www.google-analytics.com/g/collect?v=2&tid=G-ABCDEF1&gcs=G100"
    baseline = Record(site="s.test", url="https://s.test/", scenario="baseline", final_url="https://s.test/")
    reject = Record(site="s.test", url="https://s.test/", scenario="reject", final_url="https://s.test/")
    reject.requests = [_request(hit, "initial_load")]
    reject.inconclusive("no_banner_found")
    page = render_html([(baseline, analyse(baseline)), (reject, analyse(reject))], {"sites": 1})
    row = page.split("<table>")[1].split("</table>")[0]
    assert "Google Analytics 4 [gcs G100]" in row


def test_email_addresses_and_two_columns_of_addresses(tmp_path):
    assert normalise_url("info@acme.co.uk") == ""
    crm = _sites(tmp_path, b"Company,Email,Web\nAcme Ltd,info@acme.co.uk,acme-shop.co.uk\nBeta,beta@example.org,beta.co.uk\n")
    assert read_sites(crm)[0] == ["https://acme-shop.co.uk", "https://beta.co.uk"]
    two = _sites(tmp_path, b"https://client.co.uk/,https://competitor.co.uk/\nhttps://client2.co.uk/,https://other.co.uk/\n")
    assert read_sites(two)[0] == ["https://client.co.uk", "https://client2.co.uk"]
    assert any("more than one column" in notice for notice in cli.NOTICES)
    named = _sites(tmp_path, b"Client,Competitor site,Our website\nA,rival.co.uk,ours.co.uk\n")
    assert read_sites(named)[0] == ["https://ours.co.uk"]
    assert any("several columns" in notice for notice in cli.NOTICES)


def test_a_second_locked_fallback_gets_another_name(tmp_path, monkeypatch):
    record = _record()
    real_replace = __import__("os").replace

    def locked(source, target):
        if Path(target).name in ("summary.csv", "summary.new.csv"):
            raise PermissionError(13, "Permission denied")
        return real_replace(source, target)

    monkeypatch.setattr("consent_trace.report.os.replace", locked)
    assert write_outputs([record], {"sites": 1}, tmp_path, fallback=True)["summary"].name == "summary.new2.csv"


# ------------------------------------------------------ fourth review: data


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://ad.doubleclick.net/ccm/s/collect?auid=1&gtm=45be6&fmt=8", ("Google Ads", "hit")),
        ("https://ad.doubleclick.net/ccm/s/collect?tid=DC-123", ("Google Floodlight", "hit")),
        ("https://123.fls.doubleclick.net/activityi;src=1", ("Google Floodlight", "hit")),
        ("https://securepubads.g.doubleclick.net/pagead/managed/dict/m1/gpt", ("Google Ad Manager", "loader")),
        ("https://pagead2.googlesyndication.com/gampad/ads?x=1", ("Google Ad Manager", "hit")),
        ("https://analytics.ahrefs.com/api/event", ("Ahrefs Web Analytics", "hit")),
        ("https://c.bing.com/c.gif?ctsa=mr", ("Microsoft Clarity", "hit")),
    ],
)
def test_fourth_review_products(url, expected):
    assert _kind(url) == expected


def test_a_shop_path_that_looks_like_ga4_is_not_ga4():
    assert classify_request("https://www.example.com/shop/g/collect?page=2") is None


def test_gcd_with_a_letter_as_separator():
    from consent_trace.consent_mode import parse_gcd
    decoded = parse_gcd("13r3rPr2r5l1")
    assert all(value.startswith("granted") for value in decoded.values())
    assert parse_gcd("13r3rPX2r5l1")["ad_user_data"] == "unknown (X)"


def test_before_any_choice_shows_every_consent_state_seen():
    def session(scenario, gcs):
        record = Record(site="s.test", url="https://s.test/", scenario=scenario, final_url="https://s.test/")
        record.requests = [_request(f"https://www.google-analytics.com/g/collect?v=2&tid=G-ABCDEF1&gcs={gcs}", "initial_load")]
        return record, analyse(record)
    page = render_html([session("baseline", "G100"), session("reject", "G100"), session("accept", "G111")], {"sites": 1})
    assert "Google Analytics 4 [gcs G100/G111]" in page.split("<table>")[1].split("</table>")[0]


def test_fourth_review_cookies():
    for name, domain, vendor in [("mbox", "x.org.uk", "Adobe Target"), ("__pat", "bbc.com", "Piano"),
                                 ("_hp5_meta.123", "x.com", "Heap"), ("ad-id", ".amazon-adsystem.com", "Amazon Ads"),
                                 ("mc", ".quantserve.com", "Quantcast")]:
        assert classify_cookie(name, domain)[0] == vendor
    assert classify_cookie("mc", "example.com") == ("", "")


# ------------------------------------------------------- fifth review: units


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://www.google.com/pagead/drt/ui", ("Google ad serving (AdSense / Ad Manager)", "hit")),
        ("https://googleads.g.doubleclick.net/pagead/ads?client=ca-pub-1", ("Google ad serving (AdSense / Ad Manager)", "hit")),
        ("https://googleads.g.doubleclick.net/pagead/viewthroughconversion/123/?x=1", ("Google Ads", "hit")),
        ("https://www.google.co.uk/pagead/1p-user-list/123/?x=1", ("Google Ads", "hit")),
        ("https://tags.srv.stackadapt.com/sa.css", ("StackAdapt", "loader")),
    ],
)
def test_fifth_review_products(url, expected):
    assert _kind(url) == expected


def test_generic_microsoft_cookies_are_clarity_only_on_claritys_own_hosts():
    assert classify_cookie("MR", ".bing.com") == ("Microsoft", "advertising")
    assert classify_cookie("MR", "c.bing.com")[0] == "Microsoft Clarity"
    assert classify_cookie("CLID", "www.clarity.ms")[0] == "Microsoft Clarity"


def test_before_any_choice_says_how_many_requests_carried_the_state():
    ads = "https://www.google.com/pagead/1p-user-list/1/?"
    record = Record(site="s.test", url="https://s.test/", scenario="baseline", final_url="https://s.test/")
    record.requests = [_request(ads + "x=1", "initial_load"), _request(ads + "gcs=G100", "initial_load")]
    page = render_html([(record, analyse(record))], {"sites": 1})
    assert "Google Ads [gcs G100 on 1 of 2 requests]" in page.split("<table>")[1].split("</table>")[0]


def test_an_inconclusive_card_does_not_speak_of_a_choice_that_was_not_made():
    record = Record(site="s.test", url="https://s.test/", scenario="reject", final_url="https://s.test/")
    record.inconclusive("no_banner_found")
    assert "no choice was made" in render_html([(record, analyse(record))], {"sites": 1})


def test_columns_that_only_look_like_the_website_column(tmp_path):
    linkedin = _sites(tmp_path, b"Company,LinkedIn URL,Website URL\nAcme,https://linkedin.com/company/acme,acme.co.uk\n")
    assert read_sites(linkedin)[0] == ["https://acme.co.uk"]
    names = _sites(tmp_path, b"Site name,Address\nAcme Ltd,acme.co.uk\nBeta Ltd,beta.co.uk\n")
    assert read_sites(names)[0] == ["https://acme.co.uk", "https://beta.co.uk"]
    social = _sites(tmp_path, b"https://facebook.com/acme,https://acme.co.uk\nhttps://facebook.com/beta,https://beta.co.uk\n")
    assert read_sites(social)[0] == ["https://acme.co.uk", "https://beta.co.uk"]


@pytest.mark.skipif(__import__("sys").platform != "win32" or __import__("os").path.exists("Q:\\"), reason="needs a missing Windows drive")
def test_an_output_folder_on_a_drive_that_does_not_exist_is_refused_at_once(capsys, tmp_path):
    sites = _sites(tmp_path, b"example.com\n")
    assert cli.main([str(sites), "--out", "Q:\\nope\\x"]) == 2
    assert "cannot write to --out" in capsys.readouterr().err
