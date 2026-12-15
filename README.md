# Consent Trace

**What a site does before you choose, after you reject, and after you accept.**

A Python and Playwright tool for cookie consent and tracking audits. Give it a CSV of websites. It opens each one in three independent browser sessions, records what happens in each, and writes the result to CSV with every test it could not complete clearly marked.

It is an open source demo built by our studio and was not made for a client. The sample run in this repository was made against public pages; the test suite uses synthetic pages only.

## What it records

For each website, in each of three fresh browser sessions (`baseline` untouched, `reject`, `accept`):

- **Cookies** set, with domain, first or third party, lifetime, flags and, where the name is known, the vendor and purpose. Cookie values are not stored, only their length.
- **Tracker requests**, labelled by vendor and split into two kinds: `loader` (the vendor's library was fetched) and `hit` (a request reached a collection endpoint). GA4, Google Ads, Meta Pixel, Microsoft Clarity, Hotjar, LinkedIn, TikTok, Microsoft Advertising and around forty more.
- **The consent platform**, with the evidence it was identified by (banner shown, script URL, JavaScript global, DOM). CookieYes, Cookiebot, OneTrust, Complianz, Usercentrics, Didomi, Sourcepoint, TrustArc, iubenda, Osano and others. Home-made banners are handled by their wording, and every row says which of the two ways the banner was recognised (`banner_recognised_by`: `platform` or `wording`).
- **Which control was pressed** and whether the banner went away and stayed away when the page was loaded again.
- **Google Consent Mode signals**: the `gcs` and `gcd` parameters seen on the wire in each phase, plus `consent` commands found in `dataLayer`.
- **A screenshot** of the page as first shown, banner included, and of the page after the choice.

The output states what was observed. It makes no compliance judgement.

## Run it

You need Python 3.10 or newer installed first ([python.org](https://www.python.org/downloads/)). It was tested on Python 3.14 on Windows; older versions, macOS and Linux have not been tried.

Open a terminal in this folder, then on Windows (PowerShell or Command Prompt):

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m playwright install chromium

.venv\Scripts\python -m consent_trace sites.sample.csv --out runs\first
```

On macOS or Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium

.venv/bin/python -m consent_trace sites.sample.csv --out runs/first
```

On Linux, use `playwright install --with-deps chromium` in the third line so the browser's system libraries are installed too. On Debian or Ubuntu the first line may need `sudo apt install python3-venv` beforehand.

The list needs one website per row. If there are several columns, call the right one `url`. Without that, a header that says `website`, `site`, `web`, `domain` or `link` is used, or else the column that holds the most addresses; when more than one column could be meant, the tool says which it took. Files saved from Excel, Google Sheets or Numbers can be comma, semicolon or tab separated, in UTF-8, UTF-16 or a Windows encoding. Bare domains are accepted; e-mail addresses are not read as websites. A page written several ways (`example.com`, `www.example.com`, `http://example.com/`) is audited once, in the first spelling given, and the tool says how many rows it left out. Rows that are not websites are skipped with a warning.

Results are written after every site, so stopping a long run with Ctrl+C keeps what it had, and the report says how many sites it covers. If one of the CSV files is open in Excel while the run is going, the run carries on and tells you; at the end the fresh version is written next to it as `summary.new.csv`. Running again into a folder that already has results replaces them, after a note saying so.

Options:

| Option | What it does |
|---|---|
| `--out folder` | Where to write the results. Default `runs/<timestamp>`. |
| `--proxy http://user:password@host:port` | Send all traffic through a proxy. Use one with a UK exit for a UK audit. |
| `--require-country GB` | Check where traffic leaves from before starting and stop if it is not that country. `UK` is accepted. |
| `--concurrency 3` | Sites audited in parallel. Default 2. |
| `--scenarios baseline,reject` | Run a subset of the three scenarios. |
| `--limit 10` | Only the first N sites. |
| `--settle 6` | Seconds to keep listening after each step. |
| `--banner-wait 12` | Seconds to wait for a banner to appear, and to come back after the choice. |
| `--scenario-timeout 240` | Seconds allowed for one scenario on one site before it is marked inconclusive. |
| `--nav-timeout 45` | Seconds allowed for a page to start loading. |
| `--locale en-GB`, `--timezone Europe/London` | Browser language and time zone. These are the defaults. |
| `--headless` | Run without a window. Faster, but see the note below. |

A site takes between one and three minutes with the defaults, so a hundred sites at `--concurrency 2` is a matter of a couple of hours. We have not run a batch of that size.

## What you get

In the output folder:

| File | Contents |
|---|---|
| `summary.csv` | One row per site and scenario: status, reason if inconclusive, consent platform, control pressed, cookie counts, trackers sending data, third-party hosts, Consent Mode signals, screenshot path, and the country the traffic left from. |
| `cookies.csv` | One row per cookie per scenario. |
| `tracker_requests.csv` | One row per tracker request: the audited page in `url`, the request in `request_url` (cut at 2,000 characters), and the phase it happened in (`initial_load`, `after_choice`, `after_reload`). |
| `report.html` | The same facts as a page, three columns per site, with screenshots. |
| `run.json` | Scenarios, waiting times, locale, browser version, exit country, and whether the run was stopped early. |
| `screenshots/` | One folder per audited URL, named after host and path. A short code is added whenever that name is not the exact address (a path with `/` or `_`, capitals, a port, a query string), so two addresses never share a folder. |

[`sample-run/`](sample-run/) holds an unedited run over the ten sites in `sites.sample.csv`, made on 15 December 2026 from Spain, without a UK proxy, with the browser window visible (`--concurrency 1 --banner-wait 15`). Of its 30 scenarios, 26 completed and 4 are inconclusive, each with its reason: on bbc.co.uk, pressing "I do not agree" brings up a second bar whose only choices are "Yes, I agree" and "No, take me to settings"; on theguardian.com the first layer offers "Accept all" and "Reject all and subscribe", a paid option the tool does not treat as a reject control; and on johnlewis.com the banner was still showing after "Reject all" and after "Allow all", each pressed three times. Real sites change from day to day, so a new run will not match it line for line.

Three things in these files are worth reading closely:

- A Google product in a "sending" column can be followed by the Consent Mode state its requests carried, as in `Google Analytics 4 [gcs G100]`. G100 means the request was sent with advertising and analytics storage both denied, G111 with both granted, and a dash (`G1--`) that the state was not set. When only some of the product's requests carried the parameter the count is given, as in `[gcs G111 on 1 of 11 requests]`: the others did not carry `gcs`. Some of those carry only `gcd`, which is in its own column. A ping after a reject that says G100 and one that says G111 are different findings, so the state is kept next to the name.
- A row in `tracker_requests.csv` with `kind` = `signal` is a request to a Google host that none of the tool's rules name and that carried a Consent Mode value. It is listed so that every `gcs` or `gcd` value in `summary.csv` has a row behind it; what the request is for is left to the reader.
- In the table at the top of `report.html`, "before any choice" gathers what was seen in the untouched session and in the other two up to the moment of the press. The columns in `summary.csv` are per session.

## Inconclusive results

A scenario is marked `inconclusive` when the tool can tell it did not happen as described. `inconclusive_reason` holds one of the codes below, so the column can be filtered; any specifics (an HTTP status, an error message) are in `inconclusive_detail`. The checks behind each reason are listed so you can judge them; what they cannot catch is under Limits.

| Reason | Meaning |
|---|---|
| `navigation_failed` | The page did not load. |
| `blocked_or_challenge` | The site answered 403 or 429, or showed a bot challenge. |
| `http_error` | The page answered with another error status (404, 500...). |
| `no_banner_found` | No banner appeared, so no choice could be made. |
| `reject_control_not_found` | A banner appeared and offers no way to reject that the tool could find. Common on "consent or pay" sites. Also `accept_...`. |
| `reject_control_needs_scrolling` | The control exists further down the page. The tool does not scroll. Also `accept_...`. |
| `reject_control_not_reachable` | The control exists but is transparent, covered by something else, or moves away when the pointer arrives. Also `accept_...`. |
| `reject_click_missed_the_control` | A press was made and something other than the control received it. Also `accept_...`. |
| `reject_control_left_the_page` | Pressing the control went to another page, and the banner was back when the audited page was opened again. Also `accept_...`. |
| `banner_still_visible_after_click` | The control was pressed up to three times and a banner was still there, or came back within seconds. |
| `further_banner_without_reject_control` | One banner was answered, then another appeared that has no matching control. Also `..._accept_control`. |
| `choice_not_persisted_after_reload` | The banner went away and came back when the page was loaded again. |
| `reload_failed` | The page could not be loaded again after the choice. |
| `native_dialog_during_choice` | After the press the site opened a native `confirm()` or `alert()`. An unattended browser dismisses it, so what the site did next is not the result of the choice. |
| `banner_seen_in_other_sessions_only` | This session saw no banner and another session of the same site did. |
| `scenario_timeout` | The scenario ran out of time. Requests seen up to then are kept. |
| `unexpected_error` | Something went wrong inside the tool. The detail column has the error; the rest of the batch continues. |

## Decisions worth knowing about

**A browser window by default.** Several consent platforms hide their banner when the user agent says `HeadlessChrome`, and at least one site in our tests sent "consent granted" signals to a headless browser that never saw a banner. A headless run can therefore describe something no visitor gets. The default is the full browser with a window. On a server without a display it needs a virtual one such as Xvfb; we have not tested that setup.

**No fingerprint spoofing.** The tool does not disguise itself. Sites that refuse automated browsers are reported as `blocked_or_challenge`, not worked around. `navigator.webdriver` is visible to the page.

**Three separate contexts.** Each scenario starts with no cookies, storage or cache. Nothing carries over between them, which the test suite checks.

**No scrolling, one real press, and a check of where it landed.** Some banners treat scrolling as consent, so the page is never scrolled. A control is pressed with the pointer at its position on screen, only after checking that it is drawn, on screen and not covered, including by something in the page around an iframe. The pointer is moved there first, and if the control is no longer under it nothing is pressed. After the press the tool asks the page which element received it. There is no scripted click to fall back on: if the pointer cannot reach a control, a visitor could not either.

**The pointer moves only if no banner shows up.** Some sites hold their scripts, banner included, until the first sign of a visitor. When no banner has appeared in the waiting time, the pointer is moved a few pixels and the page is given three more seconds. If that is what brought the banner out, the row says so in `notes`. The same is done after the page is loaded again, before concluding that the banner stayed away.

**A dismissed banner has to stay dismissed.** After the press the tool stays on the page for the settle time and looks again, so a banner that hides and returns is not counted as answered. It then loads the audited page again and gives the banner as long to reappear as it was given the first time. If pressing the control took the browser to another address, it is the audited address that is opened again.

**Stacked banners.** Some sites show an advertising consent layer and then their own. The tool answers the same way up to three times and records each press. A short notice that only says the choice was saved, appeared after the press and has nothing else to press is closed with its OK, and that is recorded too. An OK or a close button that was already on the banner is never pressed in its place, and neither is the OK of a notice that reports the opposite answer ("You've accepted all cookies" after a reject): that scenario ends as inconclusive.

**Cautious about what counts as a banner.** Known platforms are recognised by their own markup. Anything else needs a button with a consent-style label inside a block that itself talks about using, accepting or managing cookies. The word alone is not enough ("new cookie recipes", "our holiday cookies are back in stock"), nor is a link to the cookie policy, nor the word "consent" ("you consent to receive our emails"). For a floating bar or dialog only its own text counts, not the rest of the page. A block with an e-mail field is a sign-up form, the name of a category next to a tick box is not a button, and the block can never be the whole page. Markup that is collapsed, clipped away, transparent or parked off screen is not a banner.

**The platform named is the one whose banner was shown.** A page can carry one platform's script and show another's banner. A banner recognised only by its wording is reported as `Unidentified (custom banner)`, whatever scripts the page also loads; those are listed in `cmp_evidence`. When no banner is shown, the name rests on scripts and markup in the page itself.

**A banner inside an embedded player is not the site's banner.** An iframe counts only when it floats over the page (fixed, sticky, a dialog) or fills most of the window, which is how consent platforms that use iframes show theirs. A video or a map set in the content with its own cookie notice is left alone.

**Recognised by wording is a weaker claim, and the output says so.** A label that could close anything ("OK", "Got it", "Allow", "No thanks", "I agree") counts only when the text around it says outright that the site uses cookies. A label that names the act ("Accept all", "Reject all") is accepted with looser text. Either way the row carries `banner_recognised_by` = `wording` and the report asks you to check the screenshot.

**Nothing is pressed on another site.** If the press leads to a different domain, the tool stops there and opens the audited page again to see what it remembered.

**Loaded is not the same as sending.** A tag manager that fetches a pixel library and holds the event is different from one that fires it. Requests for a script are counted as loaded; requests to a collection endpoint as sending. A vendor's name in a path, a query string or inside a longer host name is not a request to that vendor, and neither is a visit to the vendor's own website.

**Where you browse from matters.** Banners and tags vary by visitor country. The tool reads the exit country through the browser itself (one request to `https://www.cloudflare.com/cdn-cgi/trace` per run), writes it into every row of `summary.csv`, and can refuse to run from the wrong one.

## Limits

- It reports observations. Deciding whether they comply with any law is for the person running the audit.
- The list of trackers and cookies was written from vendors' public documentation and from traffic seen while building the tool. It has not been checked vendor by vendor against live traffic, and it is not complete. For the vendors that matter in an audit, look at the raw rows in `tracker_requests.csv` and `cookies.csv`, and expect to add rules.
- A reject that needs a second layer is only followed for OneTrust, and only when the panel has an explicit "reject all". The tool never unticks boxes or saves a panel as it stands. Everything else with no first-layer reject is reported as `reject_control_not_found`.
- It cannot tell what a control really does. If a site labels a button "Reject all" and then sets everything anyway, the scenario completes and the cookies and requests show it: that is the finding, not a tool error.
- Home-made banners are found by English labels. A banner in another language, one that labels its buttons unusually, one that never talks about cookies, or one built inside a closed shadow root is reported as not found.
- A choice kept only for the browser session (session storage, a session cookie) survives the reload and counts as remembered, although a later visit would show the banner again.
- A cookie is attributed to a vendor by its name, and for short generic names also by its domain. A site can still name its own cookie `_ga`.
- `gcs` is documented by Google. `gcd` is not; its decoding here follows community reverse engineering, and the raw value is always kept. Consent Mode values are read from request addresses, not from request bodies.
- First and third party are judged on the registrable domain using a built-in list of common suffixes (`co.uk`, `com.au`, `github.io` and similar), not the full Public Suffix List. When the audited address redirects to another domain, both count as the site's own.
- The CSV files start with a byte-order mark so that Excel reads accents correctly; in Python open them with `encoding="utf-8-sig"`. A cell that begins with `=`, `+`, `-` or `@` is written with a leading apostrophe so that a spreadsheet does not run it as a formula.
- The proxy option was checked by hand against a local test proxy that asks for a user name and password; the test suite only covers how the address is split. It has not been run through a commercial UK proxy.
- Two runs should not write to the same output folder at the same time, and `http://` and `https://` spellings of one address are treated as the same page.
- Local storage keys are counted, not analysed.
- Only the page you list is visited. Tags that fire on later pages are not seen.
- After the choice the page is loaded again and watched for about as long as the banner took to appear the first time (at least the `--banner-wait` time). A banner that comes back later than that is not seen.
- In a scenario that ends inconclusive after a press, `trackers_sending_after_choice` lists what was sent after the press, not after a completed choice. Read it together with `status`.
- `trackers_sending_after_choice` covers both the time after the press and after the reload; `tracker_requests.csv` separates them by `phase`. Cookies are read once, at the end of the session.
- `third_party_hosts` counts every other registrable domain, including a site's own content domains (`bbci.co.uk` for the BBC).
- `consent_cookies` only knows cookies. A platform that keeps the choice in local storage shows none.
- Running again into a folder that has results replaces the files as sites finish; screenshots of sites that are no longer in the list stay where they were. Use a new folder per run to keep both.
- Results reflect one visit at one moment. Sites change, and A/B tests can serve different pages to different sessions.

## Tests

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

The suite takes about twenty minutes. The end-to-end tests run the real auditor against synthetic pages served from localhost, and requests to anything other than localhost are answered locally, so no real tracker is ever contacted.

Each page is a way to get a wrong answer. The first set: a pixel that fires before any choice, a banner that ignores reject, one that forgets the choice, stacked banners, and a page with a newsletter pop-up and no banner.

The rest came from five rounds of adversarial review, in which separate reviewers were asked to break the tool and it gave way each time. From the first round: a reject hidden in an invisible panel, a decline that is a link to another page, a preferences panel with pre-ticked boxes, a banner below the fold, a slow banner that forgets, a dialog covering the site's own bar, and an error page. From the second: a newsletter form that talks about consent, a promotion on a short single-page app, banner markup parked off screen, a reject button in an iframe underneath the site's own "Accept all", buttons that swap places under the pointer, a decline that only changes the `#` or the query string, a banner that returns three seconds after being dismissed, and a page with one platform's script and another's banner. That round also found ordinary banners the tool gave up on, now covered too: ones that close by sliding away or collapsing, a "saved" notice with an OK, an "are you sure?" step, a banner that waits for the pointer, a hidden copy of the markup before the visible one, icons and screen-reader text inside buttons, buttons that are plain `div`s, and custom elements.

The third round went after the rules the second had added. A banner whose "Decline" does nothing and whose "OK" accepts, which the tool had closed as a "saved" notice; a banner that waits for the pointer and then forgets the choice; a notification prompt on a recipe site and a bakery's announcement bar, both about the other kind of cookie; a chat widget asking for consent; and tick-box labels taken for buttons. It also found plain banners the new rules had started to refuse: a dialog with its own header and footer, one with a heading, one closed with `clip-path`, one with a long legal text.

The fourth round found a "Reject all" that accepts and then says "You've accepted all cookies", which the tool had closed as a confirmation of the reject; an app-download prompt taken for a banner because the page footer mentioned cookies; and ordinary wordings ("Cookies help us deliver our services") that were no longer recognised. On the data side it found Floodlight named on sites that do not use it and a Consent Mode `gcd` value read one position off.

The fifth round, with five reviewers, found a shop's restock prompt, an age gate and a free-delivery bar taken for banners; notices that contradict the press in other words ("Thanks for accepting cookies" after a reject); a cookie notice inside an embedded video player taken for the site's own; a native `confirm()` answered by the browser without a trace; ad-serving requests named as Google Ads on a site with no advertiser ID; and, in the command line, a Ctrl+C that deleted the screenshots of an earlier run in the same folder.

## Licence

MIT. See [LICENSE](LICENSE).
