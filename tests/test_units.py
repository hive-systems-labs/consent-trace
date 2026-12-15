from pathlib import Path

from consent_trace.cli import normalise_url, read_sites
from consent_trace.report import _cell
from consent_trace.consent_mode import parse_gcd, parse_gcs, signals_from_url
from consent_trace.domains import is_third_party, registrable
from consent_trace.trackers import classify_cookie, classify_request


def test_registrable_domain_handles_two_level_suffixes():
    assert registrable("https://shop.example.co.uk/basket") == "example.co.uk"
    assert registrable("www.example.com") == "example.com"
    assert registrable(".tracker.example.com") == "example.com"
    assert registrable("127.0.0.1:8000") == "127.0.0.1"


def test_third_party_is_judged_on_registrable_domain():
    assert not is_third_party("https://cdn.example.co.uk/a.js", "https://www.example.co.uk/")
    assert is_third_party("https://www.google-analytics.com/g/collect", "https://www.example.co.uk/")
    assert is_third_party(".other.co.uk", "https://www.example.co.uk/")


def test_gcs_is_decoded():
    assert parse_gcs("G100") == {"ad_storage": "denied", "analytics_storage": "denied"}
    assert parse_gcs("G111") == {"ad_storage": "granted", "analytics_storage": "granted"}
    assert parse_gcs("G101") == {"ad_storage": "denied", "analytics_storage": "granted"}
    assert parse_gcs("nonsense") is None


def test_gcd_is_decoded_in_signal_order():
    decoded = parse_gcd("13r3q3l3t5")
    assert decoded["ad_storage"].startswith("granted")
    assert decoded["analytics_storage"].startswith("denied")
    assert decoded["ad_user_data"] == "not_set"
    assert parse_gcd("11") is None


def test_consent_signals_are_read_from_request_urls():
    signals = signals_from_url("https://region1.google-analytics.com/g/collect?v=2&tid=G-X&gcs=G100&gcd=13q3q3q3q5")
    assert signals == {"gcs": "G100", "gcd": "13q3q3q3q5", "google_host": "yes"}
    assert signals_from_url("https://example.com/page?x=1") is None
    # Server-side tagging keeps the parameters on the site's own host.
    assert signals_from_url("https://sst.example.com/g/collect?tid=G-X&gcs=G111")["google_host"] == "no"


def test_requests_are_classified_as_loader_or_hit():
    hit = classify_request("https://www.google-analytics.com/g/collect?v=2&tid=G-ABC")
    assert (hit.name, hit.kind) == ("Google Analytics 4", "hit")
    loader = classify_request("https://www.googletagmanager.com/gtag/js?id=G-ABC")
    assert (loader.name, loader.kind) == ("Google Analytics 4", "loader")
    assert classify_request("https://www.googletagmanager.com/gtm.js?id=GTM-1").name == "Google Tag Manager"
    assert classify_request("https://www.facebook.com/tr/?id=1&ev=PageView").kind == "hit"
    assert classify_request("https://connect.facebook.net/en_US/fbevents.js").kind == "loader"
    assert classify_request("https://www.clarity.ms/tag/abc").name == "Microsoft Clarity"
    assert classify_request("https://static.hotjar.com/c/hotjar-1.js").name == "Hotjar"
    assert classify_request("https://sst.example.com/g/collect?v=2&tid=G-ABC").name == "Google Analytics 4"
    assert classify_request("https://www.example.com/static/app.js") is None


def test_a_vendor_name_in_a_query_string_is_not_a_request_to_that_vendor():
    assert classify_request("https://example.com/search?q=facebook.com/tr?x") is None
    assert classify_request("https://example.com/out?to=https://www.google-analytics.com/g/collect") is None


def test_fetching_a_script_is_a_loader_even_from_an_advertising_host():
    for url in (
        "https://securepubads.g.doubleclick.net/tag/js/gpt.js",
        "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js",
        "https://cdn.taboola.com/libtrc/site/loader.js",
        "https://c.amazon-adsystem.com/aax2/apstag.js",
        "https://static.criteo.net/js/ld/ld.js",
        "https://mc.yandex.ru/metrika/tag.js",
    ):
        assert classify_request(url).kind == "loader", url
    assert classify_request("https://googleads.g.doubleclick.net/pagead/viewthroughconversion/1/?x=1").kind == "hit"


def test_cookies_are_classified():
    assert classify_cookie("_ga_ABC123") == ("Google Analytics", "analytics")
    assert classify_cookie("_fbp") == ("Meta Pixel", "advertising")
    assert classify_cookie("_clck")[1] == "session_replay"
    assert classify_cookie("OptanonConsent") == ("OneTrust", "consent")
    assert classify_cookie("cookieyes-consent")[1] == "consent"
    assert classify_cookie("PHPSESSID") == ("", "")
    assert classify_cookie("AMP_TOKEN") == ("Google Analytics", "analytics")
    assert classify_cookie("AMP_7041823e70")[0] == "Amplitude"


def test_generic_cookie_names_only_count_on_the_vendor_domain():
    for name in ("fr", "SM", "test_cookie", "MUID", "bcookie"):
        assert classify_cookie(name, ".example.co.uk") == ("", ""), name
    assert classify_cookie("fr", ".facebook.com") == ("Meta", "advertising")
    assert classify_cookie("test_cookie", ".doubleclick.net")[0] == "Google DoubleClick"
    assert classify_cookie("MUID", ".bing.com")[0].startswith("Microsoft")


def test_urls_are_normalised_and_non_websites_refused():
    assert normalise_url("Example.COM") == "https://example.com"
    assert normalise_url("https://example.com/") == "https://example.com"
    assert normalise_url("HTTP://Example.com/Path?") == "http://example.com/Path"
    assert normalise_url("//example.net/a") == "https://example.net/a"
    assert normalise_url("localhost:8000/x") == "https://localhost:8000/x"
    for bad in ("ftp://x.org", "javascript:alert(1)", "not a site", "web", "Website URL", "mailto:a@b.co", ""):
        assert normalise_url(bad) == "", bad


def test_sites_csv_with_header_bare_domains_and_repeats(tmp_path: Path):
    path = tmp_path / "sites.csv"
    path.write_text("name,url\nA,example.co.uk\nB,https://example.org/page\n,\nC,EXAMPLE.co.uk/\n", encoding="utf-8")
    assert read_sites(path) == (["https://example.co.uk", "https://example.org/page"], [])


def test_sites_csv_without_header(tmp_path: Path):
    path = tmp_path / "sites.csv"
    path.write_text("example.com\n# a comment\n\nhttp://example.net\n", encoding="utf-8")
    assert read_sites(path) == (["https://example.com", "http://example.net"], [])


def test_sites_csv_from_excel_with_semicolons_and_windows_encoding(tmp_path: Path):
    path = tmp_path / "sites.csv"
    path.write_bytes("Website URL;Compañía\nexample.com;Tienda Ñ\nexample.org;Otra\n".encode("cp1252"))
    assert read_sites(path) == (["https://example.com", "https://example.org"], [])


def test_unrecognised_header_and_bad_rows_are_not_audited(tmp_path: Path):
    path = tmp_path / "sites.csv"
    path.write_text("web\nexample.com\nftp://x.org\njavascript:alert(1)\n", encoding="utf-8")
    assert read_sites(path) == (["https://example.com"], ["ftp://x.org", "javascript:alert(1)"])


def test_cells_that_a_spreadsheet_would_run_are_neutralised():
    assert _cell("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert _cell("+1+1") == "'+1+1"
    assert _cell("_ga") == "_ga"
    assert _cell(-3.5) == -3.5