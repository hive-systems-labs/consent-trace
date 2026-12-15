"""Runs each site through independent browser sessions, one per scenario.

Scenarios:

* ``baseline``: load the page and touch nothing.
* ``reject``: load, press the banner's reject control, wait, reload.
* ``accept``: load, press the banner's accept control, wait, reload.

Every scenario gets a brand-new browser context (no shared cookies, storage or
cache). The page is never scrolled: a control is pressed with one pointer click
at its on-screen position, and only if a visitor could press it there.

A scenario that could not be completed as described is marked ``inconclusive``
with a reason instead of being reported as a clean result.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sys
import time
import weakref
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import unquote, urlsplit

from playwright.async_api import Browser, BrowserContext, Frame, Page, async_playwright

from .cmps import ARM_HIT_JS, BY_NAME, CMPS, FIND_BY_TEXT_JS, REACHABLE_JS, READ_HIT_JS, TOP_TAG_JS
from .domains import host_of, registrable

SCENARIOS = ("baseline", "reject", "accept")
VIEWPORT = {"width": 1366, "height": 900}
_CHALLENGE_TITLE = re.compile(
    r"just a moment|attention required|access denied|are you a robot|verify you are human|captcha|pardon our interruption",
    re.I,
)
_PRESENT_JS = """
(map) => Object.entries(map)
  .filter(([, sels]) => sels.some((s) => { try { return !!document.querySelector(s); } catch (e) { return false; } }))
  .map(([name]) => name)
"""
_GLOBALS_JS = """
(map) => Object.entries(map)
  .filter(([, names]) => names.some((n) => typeof window[n] !== 'undefined'))
  .map(([name]) => name)
"""
_DATALAYER_JS = """
() => {
  const out = [];
  for (const entry of (window.dataLayer || [])) {
    try {
      const args = Array.isArray(entry) ? entry
        : (entry && typeof entry === 'object' && typeof entry.length === 'number') ? Array.from(entry) : null;
      if (args && args[0] === 'consent') out.push({ command: String(args[1]), state: args[2] || {} });
    } catch (e) {}
  }
  return JSON.stringify(out);
}
"""


@dataclass
class Options:
    scenarios: tuple[str, ...] = SCENARIOS
    locale: str = "en-GB"
    timezone: str = "Europe/London"
    # Headless is off by default on purpose: several consent platforms hide the
    # banner (and some grant consent) when the user agent says HeadlessChrome,
    # so a headless run does not show what a visitor gets.
    headless: bool = False
    proxy: str | None = None
    concurrency: int = 2
    nav_timeout: float = 45.0
    banner_wait: float = 12.0
    settle: float = 6.0
    scenario_timeout: float = 240.0


@dataclass
class Record:
    site: str
    url: str
    scenario: str
    status: str = "ok"
    inconclusive_reason: str = ""
    inconclusive_detail: str = ""
    final_url: str = ""
    http_status: int | None = None
    banner_found: bool = False
    banner_selector: str = ""
    banner_after_s: float | None = None
    banner_recognised_by: str = ""  # "platform" (its own markup) or "wording" (button labels and text)
    cmp: str = ""
    cmp_evidence: str = ""
    choice_method: str = ""
    choice_confirmed: str = ""
    cookies: list[dict[str, Any]] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)
    datalayer_consent: list[dict[str, Any]] = field(default_factory=list)
    local_storage_keys: list[str] = field(default_factory=list)
    screenshot: str = ""
    notes: list[str] = field(default_factory=list)
    duration_s: float = 0.0
    captured_at: float = 0.0

    def inconclusive(self, reason: str, detail: str = "") -> None:
        """Mark the scenario inconclusive. The first reason given is kept: it
        is a fixed code that can be filtered on, with any specifics in detail."""
        self.status = "inconclusive"
        if not self.inconclusive_reason:
            self.inconclusive_reason = reason
            self.inconclusive_detail = detail


ContextHook = Callable[[BrowserContext], Awaitable[None]]


def site_label(url: str) -> str:
    """Host, plus the port when it is not the default one."""
    return urlsplit(url).netloc.lower() or host_of(url)


def slug(url: str) -> str:
    """Folder-safe name that is unique per audited URL: host, port and path,
    plus a short hash whenever that readable part is not the whole address
    (a query string, capitals, characters that had to be replaced, a long path)."""
    parts = urlsplit(url)
    exact = parts.netloc + (parts.path if parts.path not in ("", "/") else "")
    name = re.sub(r"[^a-z0-9.-]+", "-", exact.lower()).strip("-.")[:80] or "site"
    if parts.query or name != exact:
        name += "-" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:6]
    return name


def proxy_settings(value: str) -> dict[str, str]:
    """Split ``scheme://user:pass@host:port`` into what the browser expects.
    Credentials left inside the server URL are silently ignored by Chromium."""
    parts = urlsplit(value)
    settings = {"server": f"{parts.scheme}://{parts.hostname}" + (f":{parts.port}" if parts.port else "")}
    if parts.username:
        settings["username"] = unquote(parts.username)
        settings["password"] = unquote(parts.password or "")
    return settings


def _line(error: Exception, limit: int = 140) -> str:
    text = str(error).strip()
    return (text.splitlines()[0] if text else type(error).__name__)[:limit]


async def _within(awaitable: Awaitable[Any], seconds: float = 3.0, default: Any = None) -> Any:
    """Bound a call into the page: a frame that is stuck loading must not hang the run."""
    try:
        return await asyncio.wait_for(awaitable, seconds)
    except Exception:
        return default


# Frames that did not answer in time once (typically ad iframes stuck loading)
# are skipped by the routine polling so one dead frame cannot slow every check.
# The checks that decide a result ("is the banner gone?") ask them again.
_SLOW_FRAMES: "weakref.WeakSet[Frame]" = weakref.WeakSet()
_TIMED_OUT = object()


# An iframe counts as part of the page's own consent layer only when it floats
# over the page (fixed, sticky, a dialog, a high stacking layer) or fills most
# of the window. A video player or a map embedded in the content is somebody
# else's document, and a banner inside it is not the audited site's banner.
_OVERLAY_FRAME_JS = """(el) => {
  for (let n = el; n && n !== document.documentElement; n = n.parentElement) {
    const s = getComputedStyle(n);
    if (s.position === 'fixed' || s.position === 'sticky') return true;
    if (s.position === 'absolute' && parseInt(s.zIndex, 10) >= 1000) return true;
    if (n.matches('dialog, [role="dialog"], [role="alertdialog"], [aria-modal="true"]')) return true;
  }
  const r = el.getBoundingClientRect(), vw = innerWidth, vh = innerHeight;
  const w = Math.max(0, Math.min(r.right, vw) - Math.max(r.left, 0));
  const h = Math.max(0, Math.min(r.bottom, vh) - Math.max(r.top, 0));
  return w * h >= 0.5 * vw * vh;
}"""
_EMBEDS: "weakref.WeakSet[Frame]" = weakref.WeakSet()


async def _frames(page: Page, thorough: bool = False) -> list[Frame]:
    frames: list[Frame] = []
    for frame in page.frames[:80]:
        if frame.is_detached() or (not thorough and (frame in _SLOW_FRAMES or frame in _EMBEDS)):
            continue
        if frame != page.main_frame:
            top = frame
            while top.parent_frame and top.parent_frame != page.main_frame:
                top = top.parent_frame
            try:
                element = await _within(top.frame_element(), 2.0)
                floating = await _within(element.evaluate(_OVERLAY_FRAME_JS), 2.0) if element else None
            except Exception:
                floating = None
            if floating is not True:
                if floating is False:
                    _EMBEDS.add(frame)
                continue
            _EMBEDS.discard(frame)
        frames.append(frame)
    return frames


async def _in_frame(frame: Frame, awaitable: Awaitable[Any], default: Any = None) -> Any:
    # The main document gets more patience: on a heavy page it can be busy for
    # seconds, and giving up on it means missing the banner altogether.
    is_main = frame == frame.page.main_frame
    # A frame that has already failed to answer gets a short second chance,
    # or a page full of stuck ad slots would eat the whole time limit.
    patience = 8.0 if is_main else 0.5 if frame in _SLOW_FRAMES else 2.0
    result = await _within(awaitable, patience, _TIMED_OUT)
    if result is _TIMED_OUT:
        if not is_main:
            _SLOW_FRAMES.add(frame)
        return default
    return result


async def _candidates(page: Page, selectors: tuple[str, ...], thorough: bool = False) -> list[tuple[Any, str]]:
    """Every visible element matching any selector, in any frame."""
    found: list[tuple[Any, str]] = []
    for frame in await _frames(page, thorough):
        for selector in selectors:
            try:
                matches = frame.locator(selector)
                # A page can carry a hidden copy of the markup before the one
                # it shows, so look past the first match.
                for index in range(min(await _in_frame(frame, matches.count(), 0), 4)):
                    locator = matches.nth(index)
                    if await _in_frame(frame, locator.is_visible(), False):
                        found.append((locator, selector))
            except Exception:
                continue
    return found


async def _cmps_in_dom(page: Page, attr: str, thorough: bool = False) -> list[str]:
    """Names of CMPs with at least one selector of the given kind in any frame."""
    selector_map = {
        cmp.name: list(cmp.banner + cmp.hints + getattr(cmp, attr))
        for cmp in CMPS
        if cmp.banner or cmp.hints or getattr(cmp, attr)
    }
    names: list[str] = []
    for frame in await _frames(page, thorough):
        for name in await _in_frame(frame, frame.evaluate(_PRESENT_JS, selector_map), []):
            if name not in names:
                names.append(name)
    return names


async def _all_by_text(page: Page, kind: str, thorough: bool = False, per_frame: int = 1) -> list[tuple[Any, str]]:
    """Controls found by their label, in every frame, in document order."""
    found: list[tuple[Any, str]] = []
    for frame in await _frames(page, thorough):
        for skip in range(per_frame):
            try:
                handle = await _in_frame(frame, frame.evaluate_handle(FIND_BY_TEXT_JS, [kind, skip]))
                element = handle.as_element() if handle else None
                if not element:
                    break
                found.append((element, await element.get_attribute("data-consent-trace-text") or ""))
            except Exception:
                break
    return found


async def _find_by_text(page: Page, kind: str, thorough: bool = False) -> tuple[Any, str] | None:
    found = await _all_by_text(page, kind, thorough)
    return found[0] if found else None


async def _reachable(target: Any, page: Page | None = None) -> str:
    """'ok' if a visitor could press this control where it is now, otherwise
    'hidden', 'outside' (it would need scrolling) or 'covered'."""
    state = "hidden"
    for attempt in range(3):
        # A banner that is still sliding in, or a page too busy to answer,
        # gets two more looks before the control is written off.
        state = await _within(target.evaluate(REACHABLE_JS), 6.0, "busy")
        if state in ("ok", "outside"):
            break
        await asyncio.sleep(0.7)
    if state == "busy":
        state = "hidden"
    if state != "ok":
        return state
    box = await _within(target.bounding_box(), 4.0)
    if not box:
        return "hidden"
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    if not (0 <= x <= VIEWPORT["width"] and 0 <= y <= VIEWPORT["height"]):
        return "outside"
    if page is not None and await _in_child_frame(target):
        # The frame only knows about itself. Seen from the page around it,
        # the point has to belong to a frame, not to something laid over it.
        top = await _within(page.main_frame.evaluate(TOP_TAG_JS, [x, y]), 6.0, "")
        if top not in ("IFRAME", "FRAME"):
            return "covered"
    return "ok"


async def _in_child_frame(target: Any) -> bool:
    try:
        handle = target if hasattr(target, "owner_frame") else await target.element_handle(timeout=2000)
        frame = await handle.owner_frame()
        return bool(frame and frame.parent_frame)
    except Exception:
        return False


async def find_banner(page: Page, thorough: bool = False) -> dict[str, str] | None:
    for name in await _cmps_in_dom(page, "accept", thorough):
        cmp = BY_NAME[name]
        for target, selector in await _candidates(page, cmp.banner + cmp.accept + cmp.reject, thorough):
            # Playwright's visibility ignores a transparent ancestor; a banner
            # nobody can see is not a banner.
            if await _reachable(target) not in ("hidden",):
                return {"cmp": name, "selector": selector}
    text_hit = await _find_by_text(page, "accept", thorough) or await _find_by_text(page, "reject", thorough)
    if text_hit:
        return {"cmp": "", "selector": f"text:{text_hit[1]}"}
    return None


async def wait_for_banner(page: Page, seconds: float, thorough: bool = False) -> dict[str, str] | None:
    deadline = time.monotonic() + seconds
    while True:
        hit = await find_banner(page, thorough)
        if hit or time.monotonic() >= deadline:
            return hit
        await page.wait_for_timeout(500)


async def _nudge_for_banner(page: Page) -> dict[str, str] | None:
    """Some sites hold their scripts, banner included, until the first sign of
    a visitor. A small pointer movement is that sign; the page is still not
    scrolled, clicked or typed into."""
    try:
        await page.mouse.move(300, 200)
        await page.mouse.move(360, 260, steps=4)
    except Exception:
        pass
    return await wait_for_banner(page, 3.0, thorough=True)


async def detect_cmp(page: Page, requests: list[dict[str, Any]], banner: dict[str, str] | None) -> tuple[str, str]:
    """Name the consent platform and say what the name rests on.

    The banner that was actually on screen decides. Without one, the platform
    with the most kinds of evidence in the page itself is named; scripts and
    markup inside iframes are someone else's and do not count.
    """
    evidence: dict[str, list[str]] = {}
    if banner and banner.get("cmp"):
        evidence[banner["cmp"]] = ["banner shown"]
    # Match on host and path only, so a word in a query string is not evidence.
    bare_urls = [r["url"].split("?", 1)[0] for r in requests if r.get("main_frame", True)]
    for cmp in CMPS:
        if any(cmp.script_re.search(url) for url in bare_urls):
            evidence.setdefault(cmp.name, []).append("script")
    globals_map = {cmp.name: list(cmp.js_globals) for cmp in CMPS if cmp.js_globals}
    for name in await _within(page.main_frame.evaluate(_GLOBALS_JS, globals_map), 8.0, []):
        evidence.setdefault(name, []).append("js_global")
    dom_map = {cmp.name: list(cmp.banner + cmp.hints) for cmp in CMPS if cmp.banner or cmp.hints}
    for name in await _within(page.main_frame.evaluate(_PRESENT_JS, dom_map), 8.0, []):
        evidence.setdefault(name, []).append("dom")
    seen = ", ".join(f"{name} ({'+'.join(kinds)})" for name, kinds in evidence.items())
    if banner and not banner.get("cmp"):
        # The banner on screen was recognised by its wording, so no platform
        # is named for it, whatever scripts the page also loads.
        return "Unidentified (custom banner)", banner["selector"] + (f"; also seen: {seen}" if seen else "")
    if not evidence:
        return "", ""
    order = [cmp.name for cmp in CMPS]
    shown = banner.get("cmp") if banner else ""
    best = shown or max(evidence, key=lambda name: (len(evidence[name]), -order.index(name)))
    others = [name for name in evidence if name != best]
    detail = "+".join(evidence[best])
    if others:
        detail += "; also seen: " + ", ".join(f"{name} ({'+'.join(evidence[name])})" for name in others)
    return best, detail


async def _press(page: Page, target: Any) -> str:
    """One real pointer press at the control's position. No scrolling, and no
    scripted click: if the pointer cannot reach it, a visitor could not either.

    Returns 'ok', 'moved' (the control was no longer under the pointer once
    the pointer got there, so nothing was pressed), 'missed' (the press landed
    on something else) or 'failed'.
    """
    box = await _within(target.bounding_box(), 4.0)
    if not box:
        return "failed"
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    try:
        await page.mouse.move(x, y)
        await page.wait_for_timeout(250)
        # Some banners rearrange their buttons when the pointer arrives.
        after = await _within(target.bounding_box(), 4.0)
        if not after or not (
            after["x"] <= x <= after["x"] + after["width"] and after["y"] <= y <= after["y"] + after["height"]
        ):
            return "moved"
        if await _reachable(target, page) != "ok":
            return "moved"
        armed = await _within(target.evaluate(ARM_HIT_JS), 4.0, _TIMED_OUT) is not _TIMED_OUT
        await page.mouse.down()
        await page.mouse.up()
    except Exception:
        return "failed"
    if armed:
        # If the page is already navigating or the frame is gone there is
        # nothing left to ask, and the checks that follow decide.
        landed = await _within(target.evaluate(READ_HIT_JS), 2.0, "gone")
        if landed in ("miss", "none"):
            return "missed"
    return "ok"


async def make_choice(page: Page, kind: str, detected: str) -> tuple[str, str]:
    """Press the accept or reject control.

    Returns (how it was pressed, ''), or ('', problem) where problem is
    'outside', 'covered', 'hidden' or '' when no control was found at all.
    (what was aimed at, 'missed') means a press was made and landed elsewhere.
    """
    attr = "accept" if kind == "accept" else "reject"
    problem = ""

    async def attempt(target: Any, description: str) -> tuple[str, str] | None:
        nonlocal problem
        state = await _reachable(target, page)
        if state == "ok":
            pressed = await _press(page, target)
            if pressed == "ok":
                return description, ""
            if pressed == "missed":
                return description, "missed"
            state = "covered"
        problem = problem or state
        return None

    present = await _cmps_in_dom(page, attr, thorough=True)
    ordered = ([detected] if detected in BY_NAME else []) + [name for name in present if name != detected]
    for name in ordered:
        selectors = getattr(BY_NAME[name], attr)
        for target, selector in await _candidates(page, selectors, thorough=True) if selectors else []:
            done = await attempt(target, f"{name} selector {selector}")
            if done:
                return done
    # Several controls can carry the same kind of label at once (a site's own
    # bar underneath an ad-consent dialog): press the first one a visitor could.
    by_text = "press_accept" if kind == "accept" else kind
    for target, label in await _all_by_text(page, by_text, thorough=True, per_frame=4):
        done = await attempt(target, f'button text "{label}"')
        if done:
            return done
    if kind == "reject" and detected in BY_NAME and BY_NAME[detected].reject_via_settings:
        openers, confirmers = BY_NAME[detected].reject_via_settings
        for opener, opener_selector in await _candidates(page, openers, thorough=True):
            if await _reachable(opener, page) != "ok" or await _press(page, opener) != "ok":
                continue
            await page.wait_for_timeout(1500)
            for confirm, confirm_selector in await _candidates(page, confirmers, thorough=True):
                if await _reachable(confirm, page) == "ok" and await _press(page, confirm) == "ok":
                    return f"{detected} two-step: {opener_selector} then {confirm_selector}", ""
            break
    return "", ("" if problem == "ok" else problem)


async def _acknowledge(page: Page, scenario: str) -> str:
    """Press the "OK" of a notice that only confirms the choice was saved. A
    notice that says the opposite ("You've accepted" after a reject) is left
    alone, so the scenario ends as inconclusive with the notice on screen."""
    for target, label in await _all_by_text(page, f"ack_{scenario}", thorough=True, per_frame=2):
        if await _reachable(target, page) == "ok" and await _press(page, target) == "ok":
            return f'notice closed with "{label}"'
    return ""


async def _quiet(page: Page, seconds: float) -> None:
    try:
        await page.wait_for_load_state("load", timeout=15000)
    except Exception:
        pass
    await page.wait_for_timeout(int(seconds * 1000))


async def _run_scenario(
    browser: Browser, record: Record, opts: Options, out_dir: Path, hook: ContextHook | None
) -> Record:
    url, scenario = record.url, record.scenario
    started = time.monotonic()
    phase: dict[str, Any] = {"name": "initial_load"}
    context = await browser.new_context(locale=opts.locale, timezone_id=opts.timezone, viewport=VIEWPORT)
    try:
        if hook:
            await hook(context)

        def on_request(request: Any) -> None:
            if request.url.startswith(("data:", "blob:", "about:")):
                return
            try:
                main_frame = request.frame.parent_frame is None
            except Exception:  # a service worker's request has no frame
                main_frame = False
            record.requests.append(
                {
                    "url": request.url,
                    "method": request.method,
                    "resource_type": request.resource_type,
                    "phase": phase["name"],
                    "main_frame": main_frame,
                }
            )

        def on_websocket(socket: Any) -> None:
            record.requests.append(
                {"url": socket.url, "method": "GET", "resource_type": "websocket", "phase": phase["name"],
                 "main_frame": True}
            )

        context.on("request", on_request)
        page = await context.new_page()
        page.on("websocket", on_websocket)
        phase["dialogs"] = []

        def on_dialog(dialog: Any) -> None:
            # Answered the way an unattended browser does (dismissed), and
            # written down: a confirm() behind a consent button changes what
            # the press meant.
            phase["dialogs"].append(f"{dialog.type}: {dialog.message[:80]}")
            record.notes.append(f"native {dialog.type}() dialog dismissed: {dialog.message[:80]!r}")
            asyncio.ensure_future(dialog.dismiss())

        page.on("dialog", on_dialog)
        try:
            response = await page.goto(url, wait_until="domcontentloaded", timeout=int(opts.nav_timeout * 1000))
        except Exception as error:
            record.inconclusive("navigation_failed", _line(error, 160))
            return record
        loaded_at = time.monotonic()
        record.http_status = response.status if response else None
        record.final_url = page.url
        try:
            await page.wait_for_load_state("load", timeout=15000)
        except Exception:
            record.notes.append("load event not reached in 15 s")

        banner = await wait_for_banner(page, opts.banner_wait)
        if not banner:
            banner = await _nudge_for_banner(page)
            if banner:
                record.notes.append("banner appeared only after the pointer moved")
        if banner:
            record.banner_after_s = round(time.monotonic() - loaded_at, 1)
        await page.wait_for_timeout(800)
        shot_dir = out_dir / "screenshots" / slug(url)
        try:
            shot_dir.mkdir(parents=True, exist_ok=True)
        except OSError as error:  # e.g. the path is too long for Windows
            record.notes.append(f"screenshot folder could not be created: {_line(error, 80)}")

        async def shoot(name: str, keep: bool = True) -> None:
            path = shot_dir / f"{name}.jpg"
            for attempt in (1, 2):
                try:
                    await page.screenshot(path=str(path), type="jpeg", quality=70, timeout=15000)
                    if keep:
                        record.screenshot = path.relative_to(out_dir).as_posix()
                    return
                except Exception as error:
                    if attempt == 2:
                        record.notes.append(f"screenshot failed: {_line(error, 80)}")

        if scenario == "baseline":
            await shoot("baseline")
        elif "baseline" not in opts.scenarios:
            # Without a baseline session this is the only picture of the banner.
            await shoot(f"{scenario}-banner", keep=False)
        await page.wait_for_timeout(int(opts.settle * 1000))

        title = await _within(page.title(), 4.0, "") or ""
        status = record.http_status
        if status in (403, 429) or _CHALLENGE_TITLE.search(title):
            record.inconclusive("blocked_or_challenge", f"HTTP {status}, title: {title[:60]!r}")
        elif status is not None and status >= 400:
            record.inconclusive("http_error", f"HTTP {status}")

        if not banner:
            banner = await find_banner(page, thorough=True)
            if banner:
                record.banner_after_s = round(time.monotonic() - loaded_at, 1)
        record.banner_found = bool(banner)
        record.banner_selector = banner["selector"] if banner else ""
        record.banner_recognised_by = ("platform" if banner.get("cmp") else "wording") if banner else ""
        record.cmp, record.cmp_evidence = await detect_cmp(page, record.requests, banner)

        if scenario != "baseline" and record.status == "ok":
            if not banner:
                record.inconclusive("no_banner_found")
                await shoot(f"{scenario}-no-banner")
            else:
                await _choose(page, record, scenario, opts, phase, shoot)

        try:
            record.cookies = await context.cookies()
            record.captured_at = time.time()
        except Exception as error:
            record.notes.append(f"cookie read failed: {_line(error, 80)}")
        try:
            record.datalayer_consent = json.loads(await _within(page.evaluate(_DATALAYER_JS), 8.0, "[]"))
        except Exception:
            pass
        record.local_storage_keys = await _within(
            page.evaluate("() => Object.keys(window.localStorage || {})"), 8.0, []
        ) or []
        record.final_url = page.url
        return record
    finally:
        record.duration_s = round(time.monotonic() - started, 1)
        try:
            await context.close()
        except Exception:
            pass


async def _choose(page: Page, record: Record, scenario: str, opts: Options, phase: dict[str, Any], shoot: Any) -> None:
    phase["name"] = "after_choice"
    start_url = page.url
    # Some sites stack banners (an ad-consent layer, then their own), so keep
    # answering the same way until none is left, up to three presses.
    methods: list[str] = []
    problem = ""
    banner_left = True
    out_of_controls = False
    settled = False
    # An "OK" that was already on the banner before anything was pressed is
    # part of the question, not a confirmation of the answer.
    dialogs_before = len(phase.get("dialogs", []))
    ok_before = {label for _, label in await _all_by_text(page, "ack", thorough=True, per_frame=2)}
    for _ in range(3):
        method, problem = await make_choice(page, scenario, record.cmp)
        if not method:
            out_of_controls = True
            break
        methods.append(method)
        if problem == "missed":
            break
        await page.wait_for_timeout(2000)
        if registrable(page.url) != registrable(start_url) and not page.url.startswith("about:"):
            # The press led to another site. Nothing there is pressed: the
            # audited page is opened again below to see what it remembered.
            banner_left = False
            break
        banner_left = bool(await find_banner(page, thorough=True))
        if not banner_left:
            # Stay on the page for the settle period and look again: a banner
            # that hides and comes back seconds later has not been answered.
            await _quiet(page, opts.settle)
            settled = True
            banner_left = bool(await find_banner(page, thorough=True))
        if banner_left:
            closed = "" if ok_before else await _acknowledge(page, scenario)
            if closed:
                methods.append(closed)
                await page.wait_for_timeout(1500)
                banner_left = bool(await find_banner(page, thorough=True))
        if not banner_left:
            break
    record.choice_method = " -> ".join(methods)
    if methods and len(phase.get("dialogs", [])) > dialogs_before:
        # The site asked a native question after the press and got the
        # browser's automatic "cancel" for an answer. What it did with that is
        # not this scenario's choice.
        record.choice_confirmed = "no"
        record.inconclusive("native_dialog_during_choice", phase["dialogs"][-1])
        await shoot(f"{scenario}-dialog")
        return
    if problem == "missed":
        # Something was pressed, and it was not the control aimed at. Whatever
        # the page did next is not the result of this scenario's choice.
        record.choice_confirmed = "no"
        record.inconclusive(f"{scenario}_click_missed_the_control", f"aimed at: {methods[-1]}")
        await shoot(f"{scenario}-missed")
        return
    if not methods:
        reasons = {
            "outside": f"{scenario}_control_needs_scrolling",
            "covered": f"{scenario}_control_not_reachable",
            "hidden": f"{scenario}_control_not_reachable",
        }
        record.inconclusive(reasons.get(problem, f"{scenario}_control_not_found"))
        await shoot(f"{scenario}-no-control")
        return
    if not settled:
        await _quiet(page, opts.settle)
    await shoot(f"{scenario}-after")
    if banner_left and await find_banner(page, thorough=True):
        record.choice_confirmed = "no"
        record.inconclusive(
            f"further_banner_without_{scenario}_control" if out_of_controls else "banner_still_visible_after_click"
        )
        return
    record.choice_confirmed = "banner dismissed"
    # Has the choice been remembered? Load the audited page again and give the
    # banner as long to show up as on the first visit. If pressing the control
    # took the browser somewhere else (a "Decline" that is a link, a form
    # post), go back to the page that was being audited rather than reloading
    # wherever it ended up.
    moved = page.url != start_url
    phase["name"] = "after_reload"
    try:
        if moved:
            record.notes.append(f"pressing the control led to {page.url[:160]}; the audited page was opened again")
            await page.goto("about:blank")
            await page.goto(start_url, wait_until="domcontentloaded", timeout=int(opts.nav_timeout * 1000))
        else:
            await page.reload(wait_until="domcontentloaded", timeout=int(opts.nav_timeout * 1000))
        reloaded_at = time.monotonic()
        await _quiet(page, opts.settle)
        patience = max(opts.banner_wait, (record.banner_after_s or 0) + 4) - (time.monotonic() - reloaded_at)
        if await wait_for_banner(page, max(3.0, patience), thorough=True) or await _nudge_for_banner(page):
            if moved:
                record.choice_confirmed = "no: the control led to another page and the banner is back on the audited one"
                record.inconclusive(f"{scenario}_control_left_the_page")
            else:
                record.choice_confirmed = "banner dismissed, but shown again after reload"
                record.inconclusive("choice_not_persisted_after_reload")
            await shoot(f"{scenario}-banner-again")
    except Exception as error:
        record.inconclusive("reload_failed", _line(error, 120))


async def audit_site(
    browser: Browser, url: str, opts: Options, out_dir: Path, hook: ContextHook | None = None
) -> list[Record]:
    records: list[Record] = []
    for scenario in opts.scenarios:
        # The record is created here so that whatever a scenario had collected
        # is kept if it runs out of time.
        record = Record(site=site_label(url), url=url, scenario=scenario)
        try:
            await asyncio.wait_for(_run_scenario(browser, record, opts, out_dir, hook), timeout=opts.scenario_timeout)
        except asyncio.TimeoutError:
            record.inconclusive("scenario_timeout", f"{int(opts.scenario_timeout)} s")
            record.notes.append("stopped by the time limit: requests up to that point are kept, cookies were not read")
            record.duration_s = record.duration_s or float(opts.scenario_timeout)
        except Exception as error:  # a crashed scenario must not stop the batch
            record.inconclusive("unexpected_error", f"{type(error).__name__}: {_line(error)}")
        records.append(record)
    # Cross-check the sessions against each other: if a banner showed up in one
    # session and not in another, the quiet one was served a different page
    # (slow load, bot defence) and its result should not be read as "no banner".
    if any(r.banner_found for r in records):
        for record in records:
            if record.status == "ok" and not record.banner_found:
                record.inconclusive("banner_seen_in_other_sessions_only")
    return records


async def egress_country(browser: Browser) -> str:
    """Two-letter country the sites see us coming from, read through the browser
    itself so that a configured proxy is taken into account. '' if unknown."""
    context = await browser.new_context()
    try:
        page = await context.new_page()
        await page.goto("https://www.cloudflare.com/cdn-cgi/trace", timeout=15000)
        match = re.search(r"^loc=([A-Z]{2})$", await page.inner_text("body"), re.M)
        return match.group(1) if match else ""
    except Exception:
        return ""
    finally:
        await context.close()


async def run(
    urls: list[str],
    opts: Options,
    out_dir: Path,
    hook: ContextHook | None = None,
    progress: Callable[[str], None] = print,
    check_egress: bool = True,
    require_country: str | None = None,
    on_site_done: Callable[[list[Record], dict[str, Any]], None] | None = None,
) -> tuple[list[Record], dict[str, Any]]:
    meta: dict[str, Any] = {
        "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "locale": opts.locale,
        "timezone": opts.timezone,
        "proxy_used": bool(opts.proxy),
        "headless": opts.headless,
        "scenarios": list(opts.scenarios),
        "sites": len(urls),
        "sites_done": 0,
        "interrupted": False,
        "settings": {
            "concurrency": opts.concurrency, "settle_s": opts.settle, "banner_wait_s": opts.banner_wait,
            "scenario_timeout_s": opts.scenario_timeout, "nav_timeout_s": opts.nav_timeout,
        },
    }
    collected: list[Record] = []
    async with async_playwright() as playwright:
        # channel="chromium" runs the full browser in its headless mode rather
        # than the stripped-down headless shell, so pages behave as they do for
        # a visitor. No fingerprint spoofing is applied.
        launch: dict[str, Any] = {"headless": opts.headless, "channel": "chromium"}
        if opts.proxy:
            launch["proxy"] = proxy_settings(opts.proxy)
        try:
            browser = await playwright.chromium.launch(**launch)
        except Exception as error:
            if "Executable doesn't exist" in str(error) or "playwright install" in str(error):
                raise RuntimeError(
                    "Chromium for Playwright is not installed. Run this once and try again: "
                    f'"{sys.executable}" -m playwright install chromium'
                ) from None
            raise RuntimeError(f"the browser could not be started: {_line(error, 200)}") from None
        try:
            meta["browser_version"] = browser.version
            try:
                probe = await browser.new_context(locale=opts.locale, timezone_id=opts.timezone)
                await (await probe.new_page()).goto("about:blank")
                await probe.close()
            except Exception as error:
                raise RuntimeError(
                    f"the browser did not accept --locale {opts.locale} / --timezone {opts.timezone} "
                    f"({_line(error, 100)}). Examples: en-GB, Europe/London."
                ) from None
            meta["egress_country"] = await egress_country(browser) if check_egress else ""
            if check_egress and opts.proxy and not meta["egress_country"]:
                raise RuntimeError("no connection through the proxy; nothing was audited. Check --proxy.")
            if require_country and meta["egress_country"] != require_country.upper():
                raise RuntimeError(
                    f"traffic leaves from {meta['egress_country'] or 'an unknown country'}, not {require_country.upper()}; "
                    "nothing was audited. Check --proxy."
                )
            out_dir.mkdir(parents=True, exist_ok=True)
            semaphore = asyncio.Semaphore(max(1, opts.concurrency))
            done = 0

            async def one(url: str) -> None:
                nonlocal done
                async with semaphore:
                    records = await audit_site(browser, url, opts, out_dir, hook)
                    collected.extend(records)
                    done += 1
                    meta["sites_done"] = done
                    states = ", ".join(
                        f"{r.scenario}={'ok' if r.status == 'ok' else r.inconclusive_reason}"
                        for r in records
                    )
                    progress(f"[{done}/{len(urls)}] {_short(url)}: {states}")
                    if on_site_done:
                        try:
                            on_site_done(_in_input_order(collected, urls), meta)
                        except Exception as error:  # saving must never stop the batch
                            progress(f"warning: results could not be saved after this site ({_line(error)})")

            await asyncio.gather(*(one(url) for url in urls))
        finally:
            await browser.close()
    meta["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return _in_input_order(collected, urls), meta


def _short(url: str) -> str:
    parts = urlsplit(url)
    return parts.netloc + (parts.path if parts.path not in ("", "/") else "")


def _in_input_order(records: list[Record], urls: list[str]) -> list[Record]:
    position = {url: index for index, url in enumerate(urls)}
    return sorted(records, key=lambda r: (position.get(r.url, len(urls)), SCENARIOS.index(r.scenario)))


__all__ = ["Options", "Record", "SCENARIOS", "run", "audit_site", "slug", "site_label", "registrable", "proxy_settings"]
