"""Consent management platforms: how to recognise them and which controls to press.

Selectors are tried in order. ``reject_via_settings`` describes a two-step
path (open the preferences panel, then confirm) used only when the first layer
offers no reject control; the result records which path was taken so a reader
can judge it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Cmp:
    name: str
    scripts: str  # regex over request URLs
    js_globals: tuple[str, ...] = ()
    banner: tuple[str, ...] = ()
    accept: tuple[str, ...] = ()
    reject: tuple[str, ...] = ()
    reject_via_settings: tuple[tuple[str, ...], tuple[str, ...]] | None = None
    # Present in the page while the CMP is loaded, shown or not. Only used to
    # decide whether the (slower) visibility checks are worth running.
    hints: tuple[str, ...] = ()
    script_re: re.Pattern[str] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "script_re", re.compile(self.scripts, re.I))


CMPS: list[Cmp] = [
    Cmp(
        "OneTrust",
        r"cdn\.cookielaw\.org|optanon\.blob\.core|onetrust\.com/(consent|scripttemplates)|otSDKStub",
        ("OneTrust", "Optanon"),
        banner=("#onetrust-banner-sdk",),
        accept=("#onetrust-accept-btn-handler", "#accept-recommended-btn-handler"),
        reject=("#onetrust-reject-all-handler",),
        reject_via_settings=(
            ("#onetrust-pc-btn-handler", ".ot-sdk-show-settings"),
            # Only an explicit "reject all" counts. Saving the panel as it stands
            # would keep whatever boxes the site pre-ticked.
            (".ot-pc-refuse-all-handler",),
        ),
    ),
    Cmp(
        "Cookiebot",
        r"consent\.cookiebot\.(com|eu)|consentcdn\.cookiebot\.(com|eu)",
        ("Cookiebot",),
        banner=("#CybotCookiebotDialog",),
        accept=(
            "#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll",
            "#CybotCookiebotDialogBodyButtonAccept",
        ),
        reject=(
            "#CybotCookiebotDialogBodyButtonDecline",
            "#CybotCookiebotDialogBodyLevelButtonLevelOptinDeclineAll",
        ),
    ),
    Cmp(
        "CookieYes",
        r"cdn-cookieyes\.com|app\.cookieyes\.com|cookie-law-info",
        ("getCkyConsent",),
        banner=(".cky-consent-container", ".cky-consent-bar", "#cookie-law-info-bar"),
        accept=(".cky-btn-accept", "#wt-cli-accept-all-btn", "#cookie_action_close_header"),
        reject=(".cky-btn-reject", "#wt-cli-reject-btn", "#cookie_action_close_header_reject"),
    ),
    Cmp(
        "Complianz",
        r"complianz-gdpr|cmplz-cookiebanner",
        ("complianz", "cmplz_all_scripts_hook_fired"),
        banner=(".cmplz-cookiebanner",),
        accept=(".cmplz-cookiebanner .cmplz-btn.cmplz-accept",),
        reject=(".cmplz-cookiebanner .cmplz-btn.cmplz-deny",),
    ),
    Cmp(
        "Didomi",
        r"sdk\.privacy-center\.org|\.didomi\.io/",
        ("Didomi",),
        banner=("#didomi-notice", "#didomi-popup"),
        accept=("#didomi-notice-agree-button",),
        reject=("#didomi-notice-disagree-button", ".didomi-continue-without-agreeing"),
    ),
    Cmp(
        "Usercentrics",
        r"usercentrics\.eu|app\.usercentrics",
        ("UC_UI", "usercentrics"),
        banner=("#usercentrics-cmp-ui",),
        hints=("#usercentrics-root",),
        accept=('[data-testid="uc-accept-all-button"]', "#usercentrics-cmp-ui button#accept"),
        reject=('[data-testid="uc-deny-all-button"]', "#usercentrics-cmp-ui button#deny"),
    ),
    Cmp(
        "TrustArc",
        r"consent\.trustarc\.com|consent\.truste\.com",
        ("truste",),
        banner=("#truste-consent-track", "#consent_blackbar"),
        accept=("#truste-consent-button",),
        reject=("#truste-consent-required",),
    ),
    Cmp(
        "iubenda",
        r"cdn\.iubenda\.com|iubenda\.com/cookie-solution|cs\.iubenda\.com",
        ("_iub",),
        banner=("#iubenda-cs-banner",),
        accept=(".iubenda-cs-accept-btn",),
        reject=(".iubenda-cs-reject-btn",),
    ),
    Cmp(
        "Osano",
        r"cmp\.osano\.com",
        ("Osano",),
        banner=(".osano-cm-window__dialog", ".osano-cm-dialog"),
        accept=(".osano-cm-accept-all",),
        reject=(".osano-cm-denyAll", ".osano-cm-deny"),
    ),
    Cmp(
        "Civic Cookie Control",
        r"civiccomputing\.com",
        (),
        banner=("#ccc-notify", "#ccc-content"),
        accept=("#ccc-notify-accept", "#ccc-recommended-settings"),
        reject=("#ccc-notify-reject", "#ccc-reject-settings"),
    ),
    Cmp(
        "Cookie Script",
        r"cdn\.cookie-script\.com",
        ("CookieScript",),
        banner=("#cookiescript_injected",),
        accept=("#cookiescript_accept",),
        reject=("#cookiescript_reject",),
    ),
    Cmp(
        "HubSpot banner",
        r"js(-[a-z0-9]+)?\.hs-banner\.com",
        (),
        banner=("#hs-eu-cookie-confirmation",),
        accept=("#hs-eu-confirmation-button",),
        reject=("#hs-eu-decline-button",),
    ),
    Cmp(
        "Sourcepoint",
        r"\.sourcepoint\.com/|sp-prod\.net/|privacy-mgmt\.com/|sourcepoint\.mgr\.consensu\.org",
        ("_sp_",),
        banner=('div[id^="sp_message_container"]',),
    ),
    Cmp(
        "Quantcast / InMobi Choice",
        r"quantcast\.mgr\.consensu\.org|cmp\.inmobi\.com|cmp\.quantcast\.com",
        ("__tcfapi_inmobi",),
        banner=(".qc-cmp2-container",),
    ),
    Cmp("Termly", r"app\.termly\.io", (), hints=("#termly-code-snippet-support",)),
    Cmp("Klaro", r"klaro(\.min)?\.js|kiprotect\.com/klaro", ("klaro",), banner=(".klaro .cookie-notice",),
        accept=(".klaro .cm-btn-success",), reject=(".klaro .cn-decline", ".klaro .cm-btn-decline")),
    Cmp("Borlabs Cookie", r"borlabs-cookie", ("BorlabsCookie",), banner=("#BorlabsCookieBox",)),
]

BY_NAME = {cmp.name: cmp for cmp in CMPS}

# Shared by the scripts below: is this element drawn where a visitor could ever
# see it? Opacity and display are checked up the tree (through shadow hosts).
# An element clipped away by a collapsed ancestor, parked off screen, or slid
# out of view in a fixed layer is not shown: that is how many banners "close"
# while staying in the DOM. An element further down a scrollable page is shown.
_SHOWN_JS = r"""
  const shown = (el) => {
    const box = el.getBoundingClientRect();
    if (box.width < 2 || box.height < 2) return false;
    if (getComputedStyle(el).visibility === 'hidden') return false;
    let l = box.left, t = box.top, r = box.right, b = box.bottom, fixed = false;
    for (let n = el; n; n = n.parentElement || (n.getRootNode && n.getRootNode().host) || null) {
      const s = getComputedStyle(n);
      if (s.display === 'none' || parseFloat(s.opacity) < 0.05) return false;
      if (/inset\([^)]*(100|50)%|circle\(\s*0(px|%)?[\s)]/.test((s.clipPath || '').replace(/round[^)]*/, ''))) return false;
      if (n !== el && !fixed && n !== document.body && n !== document.documentElement
          && (s.overflowX !== 'visible' || s.overflowY !== 'visible')) {
        const c = n.getBoundingClientRect();
        l = Math.max(l, c.left); t = Math.max(t, c.top); r = Math.min(r, c.right); b = Math.min(b, c.bottom);
        if (r - l < 2 || b - t < 2) return false;
      }
      if (s.position === 'fixed') fixed = true;
    }
    const off = r <= 0 || b <= 0 || l >= window.innerWidth || t >= window.innerHeight;
    if (off && (fixed || r + window.scrollX <= 0 || b + window.scrollY <= 0)) return false;
    return true;
  };
  const deepAt = (x, y) => {
    let e = document.elementFromPoint(x, y);
    while (e && e.shadowRoot) {
      const inner = e.shadowRoot.elementFromPoint(x, y);
      if (!inner || inner === e) break;
      e = inner;
    }
    return e;
  };
  const within = (node, el) => {
    for (let n = node; n; n = n.parentNode || n.host || null) if (n === el) return true;
    return false;
  };
"""

# Could a visitor press this control where it is right now, without scrolling?
# Returns 'ok', 'hidden', 'outside' (off screen) or 'covered' (something else
# would receive the click).
REACHABLE_JS = "(el) => {" + _SHOWN_JS + r"""
  if (!shown(el)) return 'hidden';
  if (getComputedStyle(el).pointerEvents === 'none') return 'hidden';
  const r = el.getBoundingClientRect();
  const x = r.left + r.width / 2, y = r.top + r.height / 2;
  if (x < 0 || y < 0 || x > window.innerWidth || y > window.innerHeight) return 'outside';
  const top = deepAt(x, y);
  if (!top) return 'covered';
  return within(top, el) ? 'ok' : 'covered';
}
"""

# Run in the top document: what kind of element is on top at this point? Used
# to make sure a control inside an iframe is not underneath something that
# belongs to the page around it.
TOP_TAG_JS = "([x, y]) => {" + _SHOWN_JS + r"""
  const top = deepAt(x, y);
  return top ? top.tagName : '';
}
"""

# Arms a one-shot check of where the next press lands, and reads it back.
ARM_HIT_JS = r"""
(el) => {
  const w = el.ownerDocument.defaultView;
  w.__consentTraceHit = 'none';
  w.addEventListener('pointerdown', (e) => {
    w.__consentTraceHit = e.composedPath().includes(el) ? 'hit' : 'miss';
  }, { capture: true, once: true });
}
"""
READ_HIT_JS = "(el) => el.ownerDocument.defaultView.__consentTraceHit || 'none'"

# Text fallback for banners that are home-made or not in the list above. It runs
# inside every frame and walks open shadow roots.
#
# A control only counts when its own block talks about using, accepting or
# managing cookies. The block is never the whole page (it stops at anything
# holding a main or a nav), a link such as "Cookie policy" is not a mention,
# the word "consent" on its own is not enough ("you consent to receive our
# emails"), and a block with an e-mail field is a sign-up form. "Privacy" and "tracking" never
# counted: newsletter pop-ups say "we respect your privacy", and Tailwind
# sites carry "tracking-wide" in their class names.
#
# kind is 'accept', 'reject' or 'ack' (the "OK" on a "your preferences have
# been saved" notice).
FIND_BY_TEXT_JS = "([kind, skip]) => {" + _SHOWN_JS + r"""
  const ACCEPT = new RegExp('^(' + [
    "(accept|allow|agree to|i accept|i agree to|yes,? i accept)( all| all the| the)?( (additional |analytics |optional |all |recommended )?cookies)?( (&|and) (close|continue|proceed))?",
    "agree( to all)?|i agree|yes,? i agree|ok(ay)?|got it|i understand|yes,? that.?s fine|agree (&|and) (close|continue|proceed)",
    "ok(ay)?,? (got it|i understand|i agree)|that.?s (fine|ok(ay)?)|yes,? i.?m happy",
  ].join('|') + ')$', 'i');
  const REJECT = new RegExp('^(' + [
    "(reject|decline|deny|refuse|i reject|i decline|disagree|i disagree)( all| all the| the)?( (additional |analytics |optional |non-essential |unnecessary |all non-essential |all optional )?cookies| non-essential| optional)?( (&|and) (close|continue|proceed))?",
    "no,? thank(s| you)",
    // "Strictly necessary cookies" on its own is the name of a category, not a button.
    "(only )?(use|accept|allow) (only )?(strictly )?(necessary|essential|required)( cookies)?( only)?",
    "(strictly )?(necessary|essential|required)( cookies)? only|only (strictly )?(necessary|essential|required)( cookies)?|functional only",
    "no,? i (don.?t|do not) (accept|agree)|opt out|disable all",
    "continue without (accepting|agreeing|consent)",
    "(i )?(don.?t|do not) (accept|consent|agree)",
    "yes,? (turn them off|reject( all)?)",
  ].join('|') + ')$', 'i');
  const ACK = /^(ok(ay)?|got it|close|done|dismiss)$/i;
  const SAVED = /(preferences?|settings|choices?) (have|has) been (saved|updated)|(preferences?|settings|choices?) (saved|updated)|you.?(ve| have) (accepted|rejected|declined)/i;
  // A notice that goes on to say what else the site does is asking, not confirming.
  const MORE = /\balso\b|\bwe use\b|\buses\b|\bplease\b|\breview\b|by continuing/i;
  // Two levels of evidence that a block is about consent to cookies.
  // STRICT: it says so outright. LOOSE: it mentions cookies next to a word
  // from the privacy vocabulary. A label that could close anything ("OK",
  // "Got it", "Allow", "No thanks", "I agree") needs STRICT: "our holiday
  // cookies are back in stock on this site [Allow] [No thanks]" is a shop
  // talking about biscuits. A label that names the act ("Accept all",
  // "Reject all cookies") is evidence in itself and LOOSE is enough.
  const COOKIE_WORD = /\bcookies?\b/i;
  const CONTEXT = /\b(web\s?site|site|browser|device|privacy|analytics|advertis\w*|personali[sz]\w*|traffic|preferences|consent|essential|necessary|optional|third[- ]part\w+|partners|tracking|measur\w*|services|technolog\w*|experience|gov\.uk)\b/i;
  const STRICT = new RegExp([
    "\\b(use|uses|using)\\s+((our|own|these|such|some|first[- ]party|third[- ]party)\\s+)?cookies\\b",
    "\\bwe(.?d| would) like to\\s+(use|set|place|store)\\s+(\\w+\\s+){0,2}cookies\\b",
    "\\bcookies\\s+(are|is)\\s+used\\b|\\buse of cookies\\b|\\bcookies\\s+(help|allow|enable|let)\\s+us\\b",
    "\\b(optional|essential|necessary|functional|analytics|advertising|marketing|performance|third[- ]party|additional|non-essential)\\s+cookies\\b",
    "\\b(accept|reject|declin|refus|manag)\\w*\\s+((all|the|our|optional|additional|your)\\s+){0,2}cookies\\b",
    "\\bcookies?\\s+(policy|settings|preferences|consent|notice|choices)\\b",
    "\\b(agree|consent)(s|ing)?\\s+to\\s+((the|our|all|these)\\s+){0,2}(use of\\s+)?cookies\\b",
    "(store|access)\\w*\\s+(and\\/or\\s+access\\s+|and\\s+access\\s+|or\\s+access\\s+)?information on (your|a) device",
    "similar technolog|tracking technolog",
  ].join('|'), 'i');
  const WEAK_LABEL = /^(ok(ay)?|got it|i understand|yes,? that.?s fine|that.?s (fine|ok(ay)?)|ok(ay)?,? (got it|i understand|i agree)|allow|agree|i agree|yes,? i agree|yes,? i.?m happy|no,? thank(s| you)|close|done|dismiss)$/i;
  const COOKIE = { test: (text, pressed) => STRICT.test(text)
    || (!(pressed && WEAK_LABEL.test(pressed)) && COOKIE_WORD.test(text) && CONTEXT.test(text)) };
  // A notice that names the opposite of what was pressed is not a confirmation.
  const OPPOSITE = kind === 'ack_reject' ? /accept|allow|agree|enabl|opt(ed)? in|said yes|all cookies|cookies are (on|active|enabled)/i
    : kind === 'ack_accept' ? /reject|declin|refus|den(y|ied)|disabl|opt(ed)? out|said no|only (the )?(strictly )?(essential|necessary)|\boff\b/i : null;
  const isAck = kind.startsWith('ack');
  // When it comes to pressing "accept", an "OK" inside a block that reports
  // the other answer ("You declined optional cookies. [OK]") is not it.
  // (It still counts as a banner on screen.)
  const CONTRA = kind === 'press_accept' ? /\byou(.?ve| have)?\s+(\w+\s+)?(rejected|declined|refused|opted out|said no)|cookies\s+(were |are |have been )?(declined|rejected|disabled|off)\b|only (the )?(strictly )?(essential|necessary) cookies are/i : null;
  const WEAK = WEAK_LABEL;
  const ADS = /\b(advertis\w*|personali\w*|partners|vendors|tracking)\b/i;
  const POLICY_LINK = /polic|notice|statement|settings|preferences/i;
  const FORM = 'input[type="email"], input[type="password"], input[name*="email" i]';
  const BUTTONS = 'button, a, [role="button"], input[type="button"], input[type="submit"]';
  const REAL_BUTTONS = 'button, [role="button"], input[type="button"], input[type="submit"]';
  const LIKELY = BUTTONS + ', [onclick], [class*="btn" i], [class*="button" i]';
  const re = kind === 'accept' || kind === 'press_accept' ? ACCEPT : kind === 'reject' ? REJECT : ACK;
  const saved = (text) => SAVED.test(text) && !MORE.test(text) && text.length <= 200 && !(OPPOSITE && OPPOSITE.test(text));
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim().replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, '');

  // The label a visitor reads: the whole text, or what is left of it once an
  // icon or a screen-reader-only span is set aside.
  const label = (el, real) => {
    const tries = [el.innerText, el.value, el.getAttribute('aria-label')];
    let own = '';
    for (const n of el.childNodes) if (n.nodeType === 3) own += n.textContent;
    tries.push(own);
    if (real) {
      for (const child of el.children) tries.push(child.innerText);
      for (const slot of el.querySelectorAll('slot')) {
        tries.push(slot.assignedNodes({ flatten: true }).map((n) => n.textContent).join(' '));
      }
    }
    for (const raw of tries) {
      const text = clean(typeof raw === 'string' ? raw : '');
      if (text && text.length <= 60 && re.test(text)) return text;
    }
    return '';
  };

  const blockText = (node) => {
    let text = node.innerText || node.textContent || '';
    for (const a of node.querySelectorAll('a')) {
      const linked = (a.innerText || a.textContent || '').trim();
      if (linked && POLICY_LINK.test(linked)) text = text.split(linked).join(' ');
    }
    return text;
  };

  const up = (n) => n.parentElement || (n.getRootNode && n.getRootNode().host) || null;
  // The outermost floating layer the control sits in (a fixed bar, a dialog).
  // A fixed box that fills the window and holds the page's own content is the
  // page (an app shell), not a layer over it.
  const overlayOf = (el) => {
    let found = null;
    for (let n = el; n && n !== document.body && n !== document.documentElement; n = up(n)) {
      const dialog = n.matches('dialog, [role="dialog"], [role="alertdialog"], [aria-modal="true"]');
      const position = getComputedStyle(n).position;
      if (!dialog && position !== 'fixed' && position !== 'sticky') continue;
      if (!dialog) {
        const r = n.getBoundingClientRect();
        if (r.width >= innerWidth * 0.9 && r.height >= innerHeight * 0.9 && n.querySelector('main, nav, footer, h1')) continue;
      }
      found = n;
    }
    return found;
  };

  const aboutCookies = (el, pressed) => {
    let overlay = overlayOf(el);
    // A floating row that holds only the buttons says nothing by itself: the
    // text is in the block around it.
    if (overlay && blockText(overlay).replace(/\s+/g, ' ').length < 80 && !COOKIE_WORD.test(blockText(overlay))) overlay = null;
    let node = el;
    for (let depth = 0; depth < 12 && node && node !== overlay; depth++) {
      const parent = up(node);
      if (!parent || parent === document.body || parent === document.documentElement) break;
      node = parent;
      // A floating layer is judged by its own text and nothing outside it: a
      // line about cookies in the page footer does not make an app prompt a
      // banner. Anything else is judged by its block, and a block that holds
      // the page's content, navigation, heading or footer is the page.
      if (!overlay && (node.matches('main, article') || node.querySelector('main, nav, footer, h1'))) break;
      const text = blockText(node);
      if (text.length > 4000) break;
      if (COOKIE.test(text, pressed)) {
        if (node.querySelector(FORM)) return false;
        if (!isAck) return !(CONTRA && WEAK.test(pressed) && CONTRA.test(text));
        // "Saved" notices only: nothing else to press, nothing else being said.
        return saved(text) && node.querySelectorAll(REAL_BUTTONS).length <= 1;
      }
    }
    // Inside a dedicated consent iframe the whole document is the banner.
    if (window.top !== window && document.body && !document.body.querySelector(FORM)) {
      const body = blockText(document.body);
      if (body.length <= 4000 && (COOKIE.test(body, pressed) || (/\bconsent\b/i.test(body) && ADS.test(body)))) {
        return !isAck || (saved(body) && document.body.querySelectorAll(REAL_BUTTONS).length <= 1);
      }
    }
    return false;
  };

  const all = [];
  const walk = (root) => {
    for (const el of root.querySelectorAll('*')) {
      all.push(el);
      if (el.shadowRoot) walk(el.shadowRoot);
    }
  };
  walk(document);
  const matched = [];
  for (const el of all) {
    const likely = el.matches(LIKELY);
    if (!likely) {
      // A plain element can be a button too, if it is small and shows a hand.
      if (!/^(DIV|SPAN|LI|P)$/.test(el.tagName) && !el.tagName.includes('-')) continue;
      if (el.childElementCount > 2 || (el.textContent || '').length > 80) continue;
    }
    // The name of a category next to its tick box ("Strictly necessary") is
    // not a button.
    if (el.closest('label') || el.matches('[role="switch"], [role="checkbox"], [role="tab"], [aria-checked], [aria-expanded]')
        || el.querySelector('input[type="checkbox"], input[type="radio"]')) continue;
    const text = label(el, el.matches(BUTTONS) || el.tagName.includes('-'));
    if (!text) continue;
    // (A custom element such as <x-button> is taken as one without the hand.)
    if (!likely && !el.tagName.includes('-') && getComputedStyle(el).cursor !== 'pointer') continue;
    if (matched.some((m) => within(el, m))) continue;
    if (!shown(el) || !aboutCookies(el, text)) continue;
    matched.push(el);
    if (skip-- <= 0) { el.setAttribute('data-consent-trace-text', text); return el; }
  }
  return null;
}
"""
