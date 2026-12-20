from collections import deque
from io import BytesIO
from ipaddress import ip_address
import socket
import ssl

from urllib.parse import urldefrag, urlsplit

import httpx
import truststore
from bs4 import BeautifulSoup
from langchain_core.documents import Document
from pypdf import PdfReader

from chatamu.config.settings import settings
from chatamu.core.url_discovery import discover_urls
from chatamu.core.url_validator import normalize_url, is_same_domain


# The OS trust store can resolve intermediate certificates missing from
# AMU's chain. Share the verified context across pages and redirects.
_TLS = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)

_LAYOUT = (
    'nav, footer, app-header, app-footer, [role="navigation"], '
    '[role="contentinfo"], .breadcrumb, .breadcrumbs, .navbar, '
    '.site-header, .site-footer, .footer-copyright-area'
)
def extract_html(data, url):
    soup = BeautifulSoup(data, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    # Keep all links for discovery before trimming the searchable text.
    html = str(soup)
    selectors = _LAYOUT
    host = (urlsplit(url).hostname or "").rstrip(".")
    if host == "amu.ac.in" or host.endswith(".amu.ac.in"):
        selectors += ", .tickers-area, app-scroll-to-top"
        # Keep non-menu panels such as the telephone directory.
        for panel in soup.select(".links-right .links-area"):
            if len(panel.select(".example-list .example-box", limit=2)) == 2:
                panel.decompose()
    for tag in reversed(soup.select(selectors)):
        tag.decompose()
    return soup.get_text("\n", strip=True), html


def fetch(url, root):
    for _ in range(6):
        target = httpx.URL(normalize_url(url))
        if not is_same_domain(str(target), root):
            raise ValueError("Off-site redirect")
        port = target.port or (443 if target.scheme == "https" else 80)
        address = socket.getaddrinfo(target.host, port, type=socket.SOCK_STREAM)[0][4][0]
        ip = ip_address(address)
        if not ip.is_global or ip.is_multicast:
            raise ValueError("Non-public address")
        # Pin the validated address while retaining the hostname for TLS.
        with httpx.Client(timeout=settings.REQUEST_TIMEOUT, trust_env=False, verify=_TLS) as client:
            with client.stream("GET", target.copy_with(host=address),
                               headers={"Host": target.netloc.decode()},
                               extensions={"sni_hostname": target.host}) as response:
                if response.has_redirect_location:
                    url = str(target.join(response.headers["location"]))
                    continue
                response.raise_for_status()
                data = bytearray()
                for block in response.iter_bytes(65536):
                    data.extend(block)
                    if len(data) > 12_000_000:
                        raise ValueError("File too large")
                return url, response.headers.get("content-type", "").lower(), bytes(data)
    raise ValueError("Too many redirects")


def extract_page(url, root):
    final, mime, data = fetch(url, root)
    html = None
    if "application/pdf" in mime or data.startswith(b"%PDF"):
        text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(data)).pages)
    elif "html" in mime:
        text, html = extract_html(data, final)
    elif "text/plain" in mime:
        text = data.decode("utf-8", errors="replace")
    else:
        raise ValueError("Unsupported content")
    return Document(page_content=text, metadata={"source": final}), html


def crawl_website(root, single=False):
    queue = deque([(root, 0)])
    seen = {root}
    documents = {}
    failed = 0
    while queue:
        url, depth = queue.popleft()
        try:
            doc, html = extract_page(url, root)
        except Exception:
            failed += 1
            continue
        source = doc.metadata["source"]
        if doc.page_content.strip():
            documents[source] = doc
        if single or not html or depth >= settings.MAX_CRAWL_DEPTH:
            continue
        for link in discover_urls(html, source):
            if len(seen) >= settings.MAX_PAGES:
                break
            child = urldefrag(link.url).url
            if child not in seen and is_same_domain(child, root):
                seen.add(child)
                queue.append((child, depth + 1))
    return list(documents.values()), failed
