"""Read visible publisher articles after ordinary Google News browser navigation."""
import ipaddress
import re
import socket
from functools import lru_cache
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode


def publisher_url(url, domain):
    parts = urlsplit(url)
    host = parts.hostname or ""
    if (parts.scheme != "https" or parts.username or parts.password or parts.port not in (None, 443)
            or not (host == domain or host.endswith("." + domain))):
        return None
    params = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
              if not k.lower().startswith("utm_") and k.lower() not in ("gclid", "fbclid")]
    return urlunsplit(("https", host, parts.path, urlencode(params), ""))


@lru_cache(maxsize=512)
def public_host(host):
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        return bool(addresses) and all(ipaddress.ip_address(a[4][0]).is_global for a in addresses)
    except (OSError, ValueError):
        return False


WALL = re.compile(
    r"(?:(?:sign|log) ?in|subscribe|register|create (?:a free |an )?account|join now)"
    r".{0,55}(?:continue|keep reading|read (?:the|this|more|full)|unlock|access (?:the|this|full))"
    r"|(?:subscriber|member)s?[- ]only|exclusive (?:to|for) subscribers|subscription required"
    r"|(?:you.ve|you have) (?:reached|used)|free articles? (?:left|remaining)|already a subscriber"
    r"|(?:read|unlock) (?:the |this )?(?:full|rest of) (?:article|story)|premium content|subscribers only"
    r"|enable javascript and cookies|verify (?:that )?you are human|access denied", re.I)


def screen(view):
    if view["locked"] or WALL.search(view["text"]):
        return "Restricted"
    if len(view["paragraphs"]) < 3 or len("\n".join(view["paragraphs"]).split()) < 120:
        return "No full article"
    return None


# Never extract hidden nodes or use structured data as an alternative article body.
VISIBLE = r"""() => {
    const visible = e => e.checkVisibility({opacityProperty:true,visibilityProperty:true}) &&
        e.getBoundingClientRect().height > 0;
    const locked = [...document.querySelectorAll('script[type="application/ld+json"]')]
        .some(s=>/"isAccessibleForFree"\s*:\s*"?false/i.test(s.textContent)) ||
        [...document.querySelectorAll('[itemprop="isAccessibleForFree" i][content="false" i],'
          + '[id*="paywall" i], [class*="paywall" i], [class*="subscriber-only" i],'
          + '[class*="metered" i], dialog[open], [aria-modal="true"]')]
          .some(e=>e.hasAttribute('itemprop') || visible(e));
    if(locked) return {locked:true};
    const root = document.querySelector('[itemprop="articleBody"], .entry-content, .article-body, .story-body, .RichTextArticleBody')
        || document.querySelector('article') || document.querySelector('main');
    const paragraphs = root ? [...root.querySelectorAll('p')].filter(p=>visible(p) &&
        !p.closest('footer, nav, aside, header, form, figure, [hidden], [aria-hidden="true"], .related, .comments'))
        .map(p=>p.innerText.trim()).filter(s=>s.length>20) : [];
    return {locked:false, text:document.body.innerText, paragraphs,
        canonical:document.querySelector('link[rel="canonical"]')?.href};
}"""


def read(page, hit):
    domain = hit["source_id"]
    if not hit["url"].startswith("https://news.google.com/rss/articles/"):
        return "Invalid link", None, None

    def route(request_route):
        request = request_route.request
        try:
            target = urlsplit(request.url)
            allowed = (target.scheme == "https" and target.port in (None, 443)
                       and target.hostname and public_host(target.hostname))
            if request.is_navigation_request() and request.frame == page.main_frame:
                allowed = allowed and (target.hostname == "news.google.com" or publisher_url(request.url, domain))
            if not allowed or request.resource_type in ("image", "media", "font"):
                return request_route.abort()
        except (ValueError, AttributeError):
            return request_route.abort()
        return request_route.continue_()

    page.route("**/*", route)
    page.goto(hit["url"], wait_until="commit", timeout=12000)
    page.wait_for_url(lambda url: bool(publisher_url(url, domain)), wait_until="domcontentloaded", timeout=16000)
    # Give client-side access gates time to render before testing visibility.
    page.wait_for_timeout(3000)
    url = publisher_url(page.url, domain)
    if not url:
        return "Unavailable", None, None
    view = page.evaluate(VISIBLE)
    skip = screen(view)
    if skip:
        return skip, None, None
    canonical = publisher_url(view.get("canonical") or "", domain)
    return "Read", canonical or url, "\n".join(view["paragraphs"])
