"""Free, keyless web search for the global tutor.

Only the student's question is sent to the search provider — never course
content or account data. Providers are tried in order and failures return an
empty list (callers surface unavailability instead of inventing results).
"""

import html
import re
from urllib.parse import parse_qs, unquote, urlparse

import requests

_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
_RECENT_TERMS = re.compile(
    r"\b(latest|newest|current|currently|recent|today|tonight|now|news|version|release|released|price|prices|weather|election|score|202[4-9]|203\d)\b"
    r"|aujourd'?hui|dernier|dernière|r[ée]cent|actuel|nouvelle version|prix|m[ée]t[ée]o|actualit[ée]s?"
    r"|أحدث|حديث|اليوم|أخبار|سعر|طقس|إصدار|جديد",
    re.IGNORECASE,
)


def _clean(value):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", value or "")).split())


def _domain(url):
    return (urlparse(url).hostname or "").removeprefix("www.")


def _boost(url):
    host = _domain(url).casefold()
    if host.endswith((".edu", ".gov")) or ".ac." in host:
        return 2
    if host.startswith(("docs.", "developer.", "learn.")) or host in {
        "python.org", "docs.python.org", "devguide.python.org", "oracle.com",
        "docs.oracle.com", "developer.mozilla.org", "wikipedia.org",
    }:
        return 1
    return 0


def _finalize(results, limit):
    seen, out = set(), []
    for item in results:
        url = (item.get("url") or "").strip()
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            continue
        if url in seen:
            continue
        seen.add(url)
        out.append({
            "title": _clean(item.get("title"))[:200] or _domain(url),
            "url": url,
            "domain": _domain(url),
            "snippet": _clean(item.get("snippet"))[:320],
        })
    out.sort(key=lambda item: -_boost(item["url"]))
    return out[:limit]


def _yahoo_results(text):
    results = []
    for match in re.finditer(r'data-matarget="algo"', text):
        segment = text[match.start():match.start() + 4200]
        url_match = re.search(r'/RU=([^/"]+)/RK=', segment)
        title_match = re.search(r"<h3[^>]*><span[^>]*>(.*?)</span></h3>", segment, re.S)
        snippet_match = re.search(
            r'<div class="compText[^"]*"><p[^>]*>(.*?)</p>', segment, re.S)
        if not (url_match and title_match):
            continue
        results.append({
            "title": title_match.group(1),
            "url": unquote(url_match.group(1)),
            "snippet": snippet_match.group(1) if snippet_match else "",
        })
    return results


def _bing_results(text):
    results = []
    pattern = re.compile(
        r'<li class="b_algo".*?<h2[^>]*>.*?<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>'
        r"(.*?)(?:<p[^>]*>(.*?)</p>)?",
        re.S,
    )
    for match in pattern.finditer(text):
        results.append({
            "url": html.unescape(match.group(1)),
            "title": match.group(2),
            "snippet": match.group(4) or "",
        })
    return results


def _duckduckgo_results(text):
    results = []
    pattern = re.compile(
        r'class="result-link"[^>]+href="([^"]+)"[^>]*>(.*?)</a>'
        r"(.*?)(?:class=\"result-snippet\"[^>]*>(.*?)</a>)?",
        re.S,
    )
    for match in pattern.finditer(text):
        href = html.unescape(match.group(1))
        parsed = parse_qs(urlparse(href).query)
        url = parsed.get("uddg", [href])[0]
        results.append({
            "url": url,
            "title": match.group(2),
            "snippet": match.group(4) or "",
        })
    return results


_PROVIDERS = [
    ("https://search.yahoo.com/search", "p", _yahoo_results),
    ("https://www.bing.com/search", "q", _bing_results),
    ("https://html.duckduckgo.com/html/", "q", _duckduckgo_results),
]


def needs_web_search(query):
    return bool(_RECENT_TERMS.search(query or ""))


def search_web(query, limit=5, session=None, timeout=10):
    """Search the public web for ``query``; returns [] when unavailable."""
    query = " ".join(str(query or "").split())[:300]
    if not query:
        return []
    session = session or requests
    headers = {"User-Agent": _USER_AGENT, "Accept-Language": "en,fr;q=0.8,ar;q=0.6"}
    for url, param, parser in _PROVIDERS:
        try:
            response = session.get(url, params={param: query}, headers=headers, timeout=timeout)
            if getattr(response, "status_code", 0) != 200:
                continue
            results = _finalize(parser(response.text or ""), limit)
            if results:
                return results
        except Exception:
            continue
    return []
