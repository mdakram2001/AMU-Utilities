import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

import chromadb
from fastapi.testclient import TestClient
from main import app
from chatamu import routes
from chatamu.core import vector_store


class Integration(unittest.TestCase):
    def test_chat(self):
        db = chromadb.EphemeralClient()
        api = TestClient(app)
        headers = {"X-Admin-Password": "test"}
        with (TemporaryDirectory() as tmp,
              patch.object(routes, "manifest", Path(tmp)/"active.json"),
              patch.object(routes.settings, "CHATAMU_ADMIN_PASSWORD", "test"),
              patch.object(routes.settings, "OPENROUTER_API_KEY", "fake"),
              patch.object(vector_store, "client", return_value=db),
              patch("chatamu.core.crawler.fetch") as fetch,
              patch("chatamu.core.rag.httpx.post") as llm):
            self.assertEqual(api.get("/chat").status_code, 200)
            self.assertEqual(api.get("/admin/test").status_code, 200)
            self.assertEqual(api.get("/admin/bad").status_code, 404)
            self.assertEqual(api.get("/chat/manage").status_code, 404)
            def submit(mode, url):
                return api.post("/chat/manage", headers=headers, json=dict(mode=mode,url=url))
            fetch.side_effect = lambda url, root: (url, "text/html", b'Admissions open <a href="/child">Details</a>')
            self.assertEqual(submit("additional","https://example.org/").status_code,409)
            submit("main","https://example.com/")
            self.assertEqual(fetch.call_count,2)
            self.assertTrue(routes.active(), routes.status)
            submit("additional","https://example.org/")
            self.assertEqual(fetch.call_count,3)
            store = db.get_collection(routes.active()["name"])
            self.assertEqual(store.count(),3)
            submit("additional","https://example.org/")
            self.assertEqual(store.count(),3)
            llm.return_value.json.return_value = {"choices":[{"message":{"content":"Open"}}]}
            response = api.post("/chat/ask",json={"question":"Admissions?"})
            self.assertEqual(response.json()["answer"],"Open")
            self.assertIn("https://example.org/",response.json()["sources"])
            db.delete_collection(store.name)

