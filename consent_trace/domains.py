"""Registrable-domain helpers used to tell first-party from third-party.

This is a deliberate approximation: it knows the common two-level public
suffixes (co.uk, com.au, ...) instead of shipping the full Public Suffix List.
Hosts under a suffix that is not listed here are grouped by their last two
labels, which is right for the vast majority of commercial sites.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

_TWO_LEVEL_SUFFIXES = {
    "co.uk", "org.uk", "gov.uk", "ac.uk", "me.uk", "ltd.uk", "plc.uk", "net.uk",
    "sch.uk", "nhs.uk", "police.uk", "com.au", "net.au", "org.au", "gov.au", "edu.au",
    "co.nz", "org.nz", "govt.nz", "co.jp", "ac.jp", "or.jp", "ne.jp", "go.jp",
    "com.br", "com.mx", "co.za", "com.es", "org.es", "gob.es", "nom.es", "edu.es",
    "com.pt", "com.gr", "co.at", "or.at", "com.pl", "com.ua", "com.tr", "com.cn",
    "com.hk", "co.kr", "com.ar", "com.co", "co.il", "co.in", "com.sg", "co.id",
    "com.my", "com.ph", "com.tw", "co.th", "com.vn", "com.sa", "com.eg", "co.ke",
    "com.ng", "com.pe", "com.ve", "com.uy", "com.ec", "com.cy", "com.mt",
    # Hosting platforms where every customer gets a name under a shared domain:
    # two sites on github.io are not the same party.
    "github.io", "gitlab.io", "herokuapp.com", "blogspot.com", "myshopify.com",
    "cloudfront.net", "amazonaws.com", "vercel.app", "netlify.app", "pages.dev",
    "web.app", "firebaseapp.com", "azurewebsites.net", "wordpress.com", "wixsite.com",
    "appspot.com", "workers.dev", "onrender.com", "fly.dev",
}
_IP = re.compile(r"^(\d{1,3}(\.\d{1,3}){3}|[0-9a-f:]*:[0-9a-f:.]*)$", re.I)


def host_of(url_or_host: str) -> str:
    value = url_or_host.strip()
    if "://" in value:
        try:
            value = urlsplit(value).hostname or ""
        except ValueError:
            return ""
        return value.lower().rstrip(".")
    value = value.lower().lstrip(".")
    if value.startswith("["):  # [::1]:8080
        return value[1:].split("]")[0]
    if value.count(":") == 1:  # host:port
        value = value.split(":")[0]
    return value.rstrip(".")


def registrable(url_or_host: str) -> str:
    host = host_of(url_or_host)
    if not host or _IP.match(host) or "." not in host:
        return host
    labels = host.split(".")
    if len(labels) >= 3 and ".".join(labels[-2:]) in _TWO_LEVEL_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def is_third_party(url_or_host: str, site_url: str) -> bool:
    return registrable(url_or_host) != registrable(site_url)
