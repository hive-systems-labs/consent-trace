"""Signatures for tracking technologies and for the cookies they set.

Each request signature has a ``kind``:

* ``loader``: the vendor's library was fetched. On its own this does not
  prove that data about the visit was sent.
* ``hit``: a request to the vendor's collection endpoint.

Keeping the two apart matters for a consent audit: a tag manager that loads a
library but holds the event until consent looks very different from one that
sends the page view straight away.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Signature:
    name: str
    category: str
    kind: str
    pattern: re.Pattern[str]


def _sig(name: str, category: str, kind: str, pattern: str) -> Signature:
    return Signature(name, category, kind, re.compile(pattern, re.I))


# Order matters: the first match wins, so specific rules come before broad ones.
#
# A rule that starts with a host name only matches at the start of the host or
# right after a dot (so "myhotjar.com" is not Hotjar), and never inside the
# path. A rule that starts with "/" is a path rule and works on any host: that
# is how self-hosted Matomo and server-side Google tagging are recognised.
#
# The rules come from vendors' public documentation and from traffic seen while
# building the tool. They are a starting list, not a complete one: check the
# vendors that matter for an audit against tracker_requests.csv.
SIGNATURES: list[Signature] = [
    _sig("Google Analytics 4", "analytics", "hit", r"(google-analytics\.com|analytics\.google\.com)/((.*/)?g/(s/)?collect|measurement/)"),
    _sig("Google Analytics 4", "analytics", "hit", r"/g/(s/)?collect\?(.*&)?(v=2|tid=G-[A-Z0-9]{6,}|gcs=G1)|/collect\?(.*&)?tid=G-[A-Z0-9]{6,}"),
    _sig("Google Analytics 4 (advertising features)", "advertising", "hit", r"google\.[a-z.]{2,6}/ads/ga-audiences"),
    _sig("Google Floodlight", "advertising", "hit", r"/ccm/(s/)?collect\?(.*&)?tid=DC-"),
    _sig("Google Analytics (Universal)", "analytics", "hit", r"google-analytics\.com/(r/|j/)?collect|stats\.g\.doubleclick\.net/(r/|j/)?collect"),
    _sig("Google Analytics 4", "analytics", "loader", r"/gtag/js\?(.*&)?id=G-"),
    _sig("Google Ads", "advertising", "loader", r"/gtag/js\?(.*&)?id=AW-"),
    _sig("Google Floodlight", "advertising", "loader", r"/gtag/js\?(.*&)?id=DC-"),
    _sig("Google tag (gtag.js)", "tag_manager", "loader", r"googletagmanager\.com/gtag/"),
    _sig("Google Tag Manager", "tag_manager", "loader", r"googletagmanager\.com/(gtm\.js|ns\.html)|/gtm\.js\?(.*&)?id=GTM-"),
    _sig("Google Analytics", "analytics", "loader", r"google-analytics\.com/(analytics|ga)\.js"),
    _sig("Google Ad Manager", "advertising", "loader", r"(securepubads|pubads)\.g\.doubleclick\.net/(tag/js/|pagead/managed/)"),
    _sig("Google Ad Manager", "advertising", "hit", r"(securepubads|pubads)\.g\.doubleclick\.net/|(doubleclick\.net|googlesyndication\.com)/gampad/"),
    _sig("Google Floodlight", "advertising", "hit", r"fls\.doubleclick\.net/|ad\.doubleclick\.net/(ddm/)?activity|adservice\.google\.[a-z.]{2,6}/ddm/"),
    _sig("Google Campaign Manager 360", "advertising", "hit", r"ad\.doubleclick\.net/ddm/"),
    _sig("Google Ads", "advertising", "hit", r"googleadservices\.com/(pagead|ccm)/|googleads\.g\.doubleclick\.net/pagead/(viewthroughconversion|conversion|landing|form-data)|google\.[a-z.]{2,6}/(pagead/(1p-conversion|1p-user-list|conversion|landing|form-data)|ccm/collect|rmkt/collect)|googlesyndication\.com/(ccm/collect|pagead/conversion/)|ad\.doubleclick\.net/ccm/"),
    _sig("Google ad serving (AdSense / Ad Manager)", "advertising", "loader", r"googlesyndication\.com/(safeframe/|simgad/|pagead/images/)"),
    _sig("Google ad serving (AdSense / Ad Manager)", "advertising", "hit", r"googlesyndication\.com/|googleads\.g\.doubleclick\.net/pagead/|google\.[a-z.]{2,6}/pagead/"),
    _sig("Google DoubleClick", "advertising", "hit", r"doubleclick\.net/"),
    _sig("Meta Pixel", "advertising", "hit", r"facebook\.com/tr($|/|\?)"),
    _sig("Meta Pixel", "advertising", "loader", r"connect\.facebook\.net/(.*/)?(fbevents|signals/)"),
    _sig("Facebook SDK", "social", "loader", r"connect\.facebook\.net/"),
    _sig("Microsoft Clarity", "session_replay", "hit", r"clarity\.ms/(collect|c\.gif)|c\.bing\.com/c\.gif"),
    _sig("Microsoft Clarity", "session_replay", "loader", r"clarity\.ms/"),
    _sig("Hotjar", "session_replay", "hit", r"hotjar\.io/|hotjar\.com/api/|ws\d*\.hotjar\.com"),
    _sig("Hotjar", "session_replay", "loader", r"(?!www\.)[a-z0-9-]+\.hotjar\.com/"),
    _sig("Microsoft Advertising (UET)", "advertising", "hit", r"bat\.bing\.(com|net)/action"),
    _sig("Microsoft Advertising (UET)", "advertising", "loader", r"bat\.bing\.(com|net)/"),
    _sig("LinkedIn Insight Tag", "advertising", "hit", r"px\.ads\.linkedin\.com|linkedin\.com/(li/track|px/)|dc\.ads\.linkedin\.com"),
    _sig("LinkedIn Insight Tag", "advertising", "loader", r"snap\.licdn\.com/"),
    _sig("TikTok Pixel", "advertising", "hit", r"analytics\.tiktok\.com/api/|analytics(-ipv6)?\.tiktokw\.us/"),
    _sig("TikTok Pixel", "advertising", "loader", r"analytics\.tiktok\.com/"),
    _sig("X (Twitter) Pixel", "advertising", "hit", r"analytics\.twitter\.com|t\.co/(i/adsct|1/i/adsct)"),
    _sig("X (Twitter) Pixel", "advertising", "loader", r"static\.ads-twitter\.com/"),
    _sig("Pinterest Tag", "advertising", "hit", r"ct\.pinterest\.com/"),
    _sig("Pinterest Tag", "advertising", "loader", r"s\.pinimg\.com/ct/"),
    _sig("Snap Pixel", "advertising", "hit", r"tr\.snapchat\.com/"),
    _sig("Snap Pixel", "advertising", "loader", r"sc-static\.net/scevent"),
    _sig("Reddit Pixel", "advertising", "loader", r"pixel-config\.reddit\.com/"),
    _sig("Reddit Pixel", "advertising", "hit", r"alb\.reddit\.com/"),
    _sig("Reddit Pixel", "advertising", "loader", r"redditstatic\.com/ads/"),
    _sig("Quora Pixel", "advertising", "hit", r"q\.quora\.com/"),
    _sig("Quora Pixel", "advertising", "loader", r"a\.quora\.com/"),
    _sig("HubSpot", "analytics", "hit", r"track(-[a-z0-9]+)?\.hubspot\.com/|hubspot\.com/__ptq\.gif|hsforms\.com/emailcheck"),
    _sig("HubSpot", "analytics", "loader", r"js(-[a-z0-9]+)?\.(hs-scripts\.com|hs-analytics\.net|hs-banner\.com|hsadspixel\.net|hscollectedforms\.net)/"),
    _sig("Segment", "analytics", "hit", r"api\.segment\.io/"),
    _sig("Segment", "analytics", "loader", r"cdn\.segment\.com/"),
    _sig("Mixpanel", "analytics", "hit", r"api(-eu|-js)?\.mixpanel\.com/"),
    _sig("Mixpanel", "analytics", "loader", r"cdn\.mxpnl\.com/"),
    _sig("Amplitude", "analytics", "hit", r"api2?(\.eu)?\.amplitude\.com/"),
    _sig("Amplitude", "analytics", "loader", r"cdn\.(eu\.)?amplitude\.com/"),
    _sig("PostHog", "analytics", "hit", r"(us|eu|app)(\.i)?\.posthog\.com/"),
    _sig("PostHog", "analytics", "loader", r"(us|eu)-assets\.i\.posthog\.com/"),
    _sig("Heap", "analytics", "hit", r"heapanalytics\.com/(h|api)\b|(?!www\.)[a-z0-9-]+\.heapanalytics\.com/|heap-api\.com/"),
    _sig("Matomo", "analytics", "hit", r"/(matomo|piwik)\.php"),
    _sig("Matomo", "analytics", "loader", r"/(matomo|piwik)\.js($|\?)"),
    _sig("Plausible", "analytics", "hit", r"plausible\.io/api/event"),
    _sig("Plausible", "analytics", "loader", r"plausible\.io/js/"),
    _sig("Adobe Target", "experimentation", "hit", r"[a-z0-9-]+\.tt\.omtrdc\.net/"),
    _sig("Adobe Analytics", "analytics", "hit", r"[a-z0-9-]+\.omtrdc\.net/|[a-z0-9-]+\.2o7\.net/|/b/ss/[^/]+/\d"),
    _sig("Adobe Experience Platform", "analytics", "hit", r"adobedc\.net/ee/"),
    _sig("Adobe Audience Manager", "advertising", "hit", r"dpm\.demdex\.net/|[a-z0-9-]+\.demdex\.net/(id|event|ibs)"),
    _sig("Adobe Experience Cloud", "analytics", "loader", r"assets\.adobedtm\.com/|[a-z0-9-]+\.demdex\.net/"),
    _sig("comScore", "analytics", "hit", r"scorecardresearch\.com/"),
    _sig("Quantcast", "advertising", "hit", r"quantserve\.com/"),
    _sig("Xandr (AppNexus)", "advertising", "hit", r"adnxs\.com/"),
    _sig("Criteo", "advertising", "hit", r"(?!www\.)[a-z0-9-]+\.criteo\.(com|net)/"),
    _sig("Taboola", "advertising", "loader", r"cdn\.taboola\.com/"),
    _sig("Taboola", "advertising", "hit", r"(?!www\.)[a-z0-9-]+\.taboola\.com/"),
    _sig("Outbrain", "advertising", "loader", r"(images|widgets)\.outbrain\.com/"),
    _sig("Outbrain", "advertising", "hit", r"(?!www\.)[a-z0-9-]+\.outbrain\.com/"),
    _sig("Amazon Ads", "advertising", "loader", r"config\.aps\.amazon-adsystem\.com/|amazon-adsystem\.com/aat/allowlist"),
    _sig("Amazon Ads", "advertising", "hit", r"amazon-adsystem\.com/"),
    _sig("Yandex Metrica", "analytics", "hit", r"mc\.yandex\.(ru|com)/"),
    _sig("Optimizely", "experimentation", "hit", r"logx\.optimizely\.com/"),
    _sig("Optimizely", "experimentation", "loader", r"cdn\.optimizely\.com/"),
    _sig("VWO", "experimentation", "hit", r"dev\.visualwebsiteoptimizer\.com/.*\.gif"),
    _sig("VWO", "experimentation", "loader", r"visualwebsiteoptimizer\.com/"),
    _sig("Crazy Egg", "session_replay", "loader", r"script\.crazyegg\.com/"),
    _sig("FullStory", "session_replay", "hit", r"rs\.fullstory\.com/"),
    _sig("FullStory", "session_replay", "loader", r"edge\.fullstory\.com/|fullstory\.com/s/fs\.js"),
    _sig("Mouseflow", "session_replay", "loader", r"cdn\.mouseflow\.com/"),
    _sig("Mouseflow", "session_replay", "hit", r"(?!www\.)[a-z0-9-]+\.mouseflow\.com/"),
    _sig("Contentsquare", "session_replay", "hit", r"(?!www\.)[a-z0-9-]+\.contentsquare\.net/"),
    _sig("LogRocket", "session_replay", "loader", r"cdn\.(logrocket\.(io|com)|lr-ingest\.(io|com)|lr-in(-prod)?\.com)/"),
    _sig("LogRocket", "session_replay", "hit", r"(?!www\.)[a-z0-9-]+\.logrocket\.(io|com)/|(?!www\.)[a-z0-9-]+\.lr-ingest\.(io|com)/|(?!www\.)[a-z0-9-]+\.lr-in(-prod)?\.com/"),
    _sig("Datadog RUM", "monitoring", "hit", r"browser-intake-[a-z0-9-]*datadoghq\.(com|eu)/"),
    _sig("Klaviyo", "marketing", "loader", r"static(-tracking)?\.klaviyo\.com/"),
    _sig("Klaviyo", "marketing", "hit", r"a\.klaviyo\.com/"),
    _sig("Intercom", "marketing", "hit", r"api-iam\.(eu\.|au\.)?intercom\.io/"),
    _sig("Intercom", "marketing", "loader", r"widget\.intercom\.io/|js\.intercomcdn\.com/"),
    _sig("Marketo", "marketing", "loader", r"munchkin\.marketo\.net/"),
    _sig("Marketo", "marketing", "hit", r"[a-z0-9-]+\.mktoresp\.com/"),
    _sig("Pardot", "marketing", "hit", r"pi\.pardot\.com/|[a-z0-9-]+\.pardot\.com/analytics"),
    _sig("Piano", "analytics", "hit", r"/hit\.xiti(\?|$)|[a-z0-9-]+\.piano\.io/|[a-z0-9-]+\.cxense\.com/"),
    _sig("Piano", "analytics", "loader", r"cdn\.tinypass\.com/|cdn\.cxense\.com/"),
    _sig("Chartbeat", "analytics", "hit", r"ping\.chartbeat\.net/"),
    _sig("Chartbeat", "analytics", "loader", r"static\.chartbeat\.com/"),
    _sig("Permutive", "advertising", "hit", r"api\.permutive\.(com|app)/"),
    _sig("Permutive", "advertising", "loader", r"[a-z0-9-]+\.(edge|cdn)\.permutive\.(com|app)/|cdn\.permutive\.(com|app)/"),
    _sig("Ahrefs Web Analytics", "analytics", "hit", r"analytics\.ahrefs\.com/"),
    _sig("AdRoll", "advertising", "hit", r"d\.adroll\.com/"),
    _sig("AdRoll", "advertising", "loader", r"s\.adroll\.com/"),
    _sig("The Trade Desk", "advertising", "hit", r"[a-z0-9-]+\.adsrvr\.org/"),
    _sig("StackAdapt", "advertising", "hit", r"tags\.srv\.stackadapt\.com/"),
    _sig("Yahoo", "advertising", "hit", r"sp\.analytics\.yahoo\.com/"),
    _sig("Jetpack / WordPress.com Stats", "analytics", "hit", r"pixel\.wp\.com/"),
    _sig("Jetpack / WordPress.com Stats", "analytics", "loader", r"stats\.wp\.com/"),
    _sig("Cloudflare Web Analytics", "analytics", "hit", r"cloudflareinsights\.com/cdn-cgi/rum"),
    _sig("Cloudflare Web Analytics", "analytics", "loader", r"static\.cloudflareinsights\.com/"),
]


def classify_request(url: str) -> Signature | None:
    """Label a request by vendor, or None.

    A vendor name that merely appears in a path or a query string (a search
    for "facebook.com/tr", a blog post about Hotjar, a redirect parameter) is
    not a request to that vendor. And a request for a ``.js`` file is a library
    being fetched, so it is a loader even when the vendor's rule is a hit.
    """
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    target = host + parts.path + ("?" + parts.query if parts.query else "")
    for signature in SIGNATURES:
        for match in signature.pattern.finditer(target):
            start = match.start()
            if target[start] == "/":
                if start < len(host) or start >= len(host) + len(parts.path):
                    continue  # a path rule has to begin in the path, not in the query
            elif start >= len(host) or (start > 0 and target[start - 1] != ".") or match.end() < len(host):
                # Not at the start of a host label, or the host goes on after
                # the match ("px.ads.linkedin.com.example.org").
                continue
            if signature.kind == "hit" and parts.path.lower().endswith((".js", ".css", ".woff", ".woff2")):
                return replace(signature, kind="loader")
            return signature
    return None


# (cookie-name pattern, vendor, purpose, domain pattern or None).
#
# Names are matched exactly as written, capitals included. Short generic names
# (fr, SM, test_cookie, MUID...) only count when the cookie also sits on the
# vendor's own domain; a site is free to call its own cookie "fr". Names that
# a vendor's script writes on the visited site's domain (_ga, _fbp, _clck...)
# are distinctive enough to stand on their own, though nothing stops a site
# from using one of them for something else.
# "consent" marks the CMP's own record of the visitor's choice.
_GOOGLE = r"(^|\.)(google\.[a-z.]{2,6}|doubleclick\.net|googleadservices\.com)$"
_MICROSOFT = r"(^|\.)(clarity\.ms|bing\.com|microsoft\.com|live\.com)$"
_LINKEDIN = r"(^|\.)linkedin\.com$"
_COOKIES: list[tuple[re.Pattern[str], str, str, re.Pattern[str] | None]] = [
    (re.compile(p), vendor, purpose, re.compile(domain, re.I) if domain else None)
    for p, vendor, purpose, domain in [
        (r"^_ga($|_)", "Google Analytics", "analytics", None),
        (r"^_gid$", "Google Analytics", "analytics", None),
        (r"^_gat($|_)", "Google Analytics", "analytics", None),
        (r"^AMP_TOKEN$", "Google Analytics", "analytics", None),
        (r"^(FPID|FPLC)$", "Google Analytics (server-side)", "analytics", None),
        (r"^_gcl_", "Google Ads", "advertising", None),
        (r"^_gac_", "Google Ads", "advertising", None),
        (r"^FPAU$", "Google Ads (server-side)", "advertising", None),
        (r"^(__gads|__gpi|__eoi)$", "Google AdSense / Ad Manager", "advertising", None),
        (r"^(IDE|DSID|test_cookie)$", "Google DoubleClick", "advertising", r"(^|\.)doubleclick\.net$"),
        (r"^(NID|ANID|AID)$", "Google", "advertising", _GOOGLE),
        (r"^(YSC|VISITOR_INFO1_LIVE|VISITOR_PRIVACY_METADATA)$", "YouTube", "advertising", r"(^|\.)youtube(-nocookie)?\.com$"),
        (r"^_fb[pc]$", "Meta Pixel", "advertising", None),
        (r"^fr$", "Meta", "advertising", r"(^|\.)facebook\.com$"),
        (r"^_cl(ck|sk)$", "Microsoft Clarity", "session_replay", None),
        (r"^(CLID|ANONCHK|SM|MR)$", "Microsoft Clarity", "session_replay", r"(^|\.)clarity\.ms$|^c\.bing\.com$"),
        (r"^(CLID|ANONCHK|SM|MR)$", "Microsoft", "advertising", _MICROSOFT),
        (r"^MUID$", "Microsoft (set by Clarity and by Advertising)", "advertising", _MICROSOFT),
        (r"^_uet(sid|vid|msclkid)$", "Microsoft Advertising", "advertising", None),
        (r"^_hj(id$|[A-Z])", "Hotjar", "session_replay", None),
        (r"^(li_sugr|bcookie|lidc|UserMatchHistory|AnalyticsSyncHistory|li_gc)$", "LinkedIn", "advertising", _LINKEDIN),
        (r"^ln_or$", "LinkedIn", "advertising", None),
        (r"^_tt(p|_enable_cookie)$", "TikTok", "advertising", None),
        (r"^(personalization_id|muc_ads|guest_id.*)$", "X (Twitter)", "advertising", r"(^|\.)(twitter\.com|x\.com|t\.co)$"),
        (r"^_pin(terest)?_", "Pinterest", "advertising", None),
        (r"^_rdt_uuid$", "Reddit", "advertising", None),
        (r"^cto_(bundle|bidid)$", "Criteo", "advertising", None),
        (r"^(uuid2|anj)$", "Xandr (AppNexus)", "advertising", r"(^|\.)adnxs\.com$"),
        (r"^demdex$", "Adobe Audience Manager", "advertising", r"(^|\.)demdex\.net$"),
        (r"^__qca$", "Quantcast", "advertising", None),
        (r"^(__hstc|__hssc|__hssrc|hubspotutk)$", "HubSpot", "analytics", None),
        (r"^ajs_(anonymous|user)_id$", "Segment", "analytics", None),
        (r"^mp_.*_mixpanel$", "Mixpanel", "analytics", None),
        (r"^(amp_[0-9a-f]{6}|AMP_(MKTG_)?[0-9a-f]{6,})", "Amplitude", "analytics", None),
        (r"^ph_.+_posthog$", "PostHog", "analytics", None),
        (r"^_hp[25]_[a-z_]+\.", "Heap", "analytics", None),
        (r"^(_pcid|_pctx|_pcus|pa_vid|pa_user|pa_privacy)$", "Piano", "analytics", None),
        (r"^ttcsid($|_)", "TikTok", "advertising", None),
        (r"^optimizelyEndUserId$", "Optimizely", "experimentation", None),
        (r"^_vwo_uuid", "VWO", "experimentation", None),
        (r"^intercom-(id|session|device-id)-", "Intercom", "marketing", None),
        (r"^__kla_id$", "Klaviyo", "marketing", None),
        (r"^_mkto_trk$", "Marketo", "marketing", None),
        (r"^fs_uid$", "FullStory", "session_replay", None),
        (r"^_lr_(uf|tabs|hb)_", "LogRocket", "session_replay", None),
        (r"^_ce\.(s|clock)", "Crazy Egg", "session_replay", None),
        (r"^t_gid$", "Taboola", "advertising", r"(^|\.)taboola\.com$"),
        (r"^uid$", "Criteo", "advertising", r"(^|\.)criteo\.com$"),
        (r"^(UID|UIDR|XID)$", "comScore", "analytics", r"(^|\.)scorecardresearch\.com$"),
        (r"^XANDR_PANID$", "Xandr (AppNexus)", "advertising", r"(^|\.)adnxs\.com$"),
        (r"^_pk_(id|ses|ref)", "Matomo", "analytics", None),
        (r"^(s_cc|s_sq|s_vi|s_fid|s_ecid)$|^AMCVS?_", "Adobe Analytics", "analytics", None),
        (r"^_cs_(id|s|c|cvars|s_ctx)$", "Contentsquare", "session_replay", None),
        (r"^(mbox|mboxEdgeCluster|at_check)$", "Adobe Target", "experimentation", None),
        (r"^s_(ppn|evpthpg|ppv|ppvl)$", "Adobe Analytics", "analytics", None),
        (r"^(__pat|__pvi|__tbc|xbc|cX_P|cX_G|cX_S)$", "Piano", "analytics", None),
        (r"^(ad-id|ad-privacy)$", "Amazon Ads", "advertising", r"(^|\.)amazon-adsystem\.com$"),
        (r"^(taboola_session_id|t_pt_gid)$", "Taboola", "advertising", None),
        (r"^(mc|sp)$", "Quantcast", "advertising", r"(^|\.)quantserve\.com$"),
        (r"^FPGSID$", "Google Analytics (server-side)", "analytics", None),
        (r"^_scor_uid$", "comScore", "analytics", None),
        (r"^optimizelySession$", "Optimizely", "experimentation", None),
        (r"^mf_user$", "Mouseflow", "session_replay", None),
        (r"^_scid", "Snap", "advertising", None),
        (r"^(OptanonConsent|OptanonAlertBoxClosed|eupubconsent-v2)$", "OneTrust", "consent", None),
        (r"^CookieConsent$", "Cookiebot (or a library using the same name)", "consent", None),
        (r"^(cookieyes-consent|cky-consent|cky-action)$", "CookieYes", "consent", None),
        (r"^(viewed_cookie_policy|cookielawinfo-checkbox-.*|CookieLawInfoConsent)$", "CookieYes (WordPress plugin)", "consent", None),
        (r"^cmplz_", "Complianz", "consent", None),
        (r"^(didomi_token|euconsent-v2)$", "IAB TCF consent string (Didomi and others)", "consent", None),
        (r"^_iub_cs", "iubenda", "consent", None),
        (r"^(osano_consentmanager|osano_consentmanager_uuid)$", "Osano", "consent", None),
        (r"^(notice_preferences|notice_gdpr_prefs|cmapi_cookie_privacy|notice_behavior|TAconsentID)$", "TrustArc", "consent", None),
        (r"^(uc_settings|uc_user_interaction)$", "Usercentrics", "consent", None),
        (r"^CookieControl$", "Civic Cookie Control", "consent", None),
        (r"^CookieScriptConsent$", "Cookie Script", "consent", None),
        (r"^(__hs_cookie_cat_pref|__hs_opt_out|__hs_initial_opt_in)$", "HubSpot banner", "consent", None),
        (r"^(cookies_policy|cookies_preferences_set)$", "GOV.UK banner", "consent", None),
        (r"^(__cf_bm|cf_clearance|_cfuvid|__cflb)$", "Cloudflare", "security", None),
    ]
]


def classify_cookie(name: str, domain: str = "") -> tuple[str, str]:
    """Return (vendor, purpose); both empty when the cookie is not recognised."""
    host = domain.lower().lstrip(".")
    for pattern, vendor, purpose, domain_pattern in _COOKIES:
        if pattern.search(name) and (domain_pattern is None or domain_pattern.search(host)):
            return vendor, purpose
    return "", ""