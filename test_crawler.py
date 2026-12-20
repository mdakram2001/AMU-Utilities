import ssl
import unittest
from unittest.mock import patch

import httpx

from chatamu.core import crawler


class CrawlerTests(unittest.TestCase):
    root = "https://www.amu.ac.in/"

    def test_verified_https_with_original_hostname(self):
        with (patch.object(crawler.socket, "getaddrinfo", return_value=[(0, 0, 0, "", ("1.1.1.1", 443))]),
              patch.object(crawler.httpx, "Client") as client):
            stream = client.return_value.__enter__.return_value.stream
            stream.return_value.__enter__.return_value = httpx.Response(
                200, request=httpx.Request("GET", self.root), content=b"ok"
            )
            self.assertEqual(crawler.fetch(self.root, self.root)[2], b"ok")
            context = client.call_args.kwargs["verify"]
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            self.assertEqual(stream.call_args.kwargs["extensions"]["sni_hostname"], "www.amu.ac.in")

    def test_layout_links_remain_discoverable(self):
        markup = b"""
            <app-header><nav><a href="/history">History</a></nav></app-header>
            <div class="breadcrumbs">Home</div>
            <main><section class="tickers-area">Repeated notice</section>
            <article><header>Founder</header>Sir Syed Ahmad Khan</article>
            <div class="links-right"><div class="links-area">Side menu
              <div class="example-list"><div class="example-box">One</div>
              <div class="example-box">Two</div></div></div>
              <div class="links-area">Health services</div></div></main>
            <div role="navigation">More links</div>
            <app-footer><footer><a href="/contact">Contact</a></footer></app-footer>
        """
        text, html = crawler.extract_html(markup, self.root)
        self.assertEqual(text, "Founder\nSir Syed Ahmad Khan\nHealth services")
        self.assertEqual([link.url for link in crawler.discover_urls(html, self.root)],
                         [self.root + "history", self.root + "contact"])
        other, _ = crawler.extract_html(markup, "https://example.org/")
        self.assertIn("Repeated notice", other)

