import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import model_router
import provider_store as store
import roster
import test_archive


class Catalog(unittest.TestCase):
    def test_public_endpoint_only(self):
        for base in (
            "https://127.0.0.1/v1",
            "https://169.254.169.254",
            "https://private.local",
            "https://localhost",
            "https://a:b@site.test/v1",
            "http://example.com",
            "https://example.org/api?k=x",
        ):
            with self.assertRaises(ValueError):
                store.clean_base(base, "openai-completions")
        for address in (
            "::1",
            "10.0.0.1",
            "0.0.0.0",
            "::ffff:192.168.1.1",
            "fe80::1",
            "224.0.0.1",
            "100.64.12.1",
        ):
            self.assertFalse(store.public_ip(address))
        self.assertEqual(
            store.clean_base("https://example.org/v1/responses", "openai-responses"), "https://example.org/v1"
        )

    def test_pin_destination(self):
        with patch.object(store, "addresses", return_value=["1.1.1.1"]), patch("httpx.Client.post") as post:
            store.post("https://www.example.org:8443/test", {}, {})
            self.assertEqual(str(post.call_args.args[0]), "https://1.1.1.1:8443/test")
            self.assertEqual(post.call_args.kwargs["extensions"]["sni_hostname"], "www.example.org")
            self.assertEqual(post.call_args.kwargs["headers"]["Host"], "www.example.org:8443")

    def test_fake_dns_only_trusted_dsh_endpoint(self):
        src = {"routes": {"d1/a": {"url": "https://vendor.example/v1/responses"}}}

        def resolve(*ips):
            return patch.object(
                store.socket, "getaddrinfo", return_value=[(0, 0, 0, "", (a, 443)) for a in ips]
            )

        with patch.object(roster, "original_bundle", return_value=src):
            with resolve("fc00::20", "198.18.0.32"):
                self.assertEqual(store.addresses("vendor.example", 443), ["198.18.0.32"])
                for host, port in [("other.example", 443), ("vendor.example", 8443)]:
                    with self.assertRaises(ValueError):
                        store.addresses(host, port)
            for ip in ["127.0.0.1", "192.168.1.125", "fd00::1", "169.254.169.254"]:
                with resolve("198.18.0.32", ip), self.assertRaises(ValueError):
                    store.addresses("vendor.example", 443)

    def test_catalog_filters_remote_data(self):
        data = {
            "data": [
                {"id": "x", "key": "not-public", "context_length": 128000, "max_output_tokens": 4096},
                {"id": "x"},
                "abc/test:42",
                "dropped key",
                "private-secret",
                {"id": "demo-private-secret"},
                {"id": "<script>"},
                None,
            ]
        }
        got = store.public_models(data, "private-secret")
        self.assertEqual([r["model"] for r in got["models"]], ["abc/test:42", "x"])
        self.assertEqual(got["models"][1]["context"], 128000)
        self.assertNotIn("not-public", str(got))
        with self.assertRaises(ValueError):
            store.public_models({"error": "raw"}, "private-secret")


@unittest.skipUnless(os.getenv("FORGE_TEST_DSN"), "disposable PostgreSQL only")
class Edits(unittest.TestCase):
    setUp = test_archive.NetworkTests.setUp
    post = test_archive.NetworkTests.post

    def test_create_edit_revert(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ, FORGE_PROVIDER_HOME=folder, FORGE_NATIVE_ROUTES=str(Path(folder, "models.json"))
            )
        )
        self.enterContext(patch.object(store, "addresses", return_value=["1.1.1.1"]))

        def save(op, doc, status=200, key="cloud"):
            return self.post("provider_edit", key=key, op=op, fact=doc, status=status)

        params = dict(
            name="云一",
            base="https://provider.example/v1",
            api="openai-completions",
            secret="test-only-secret",
            models=[dict(model="v1", label="测试", context=8192, output=4096, efforts=["high"])],
        )
        ver = lambda: self.post("providers")["revision"]
        params["version"] = ver()
        save("add", params)
        self.assertNotIn(params["secret"], str(self.post("providers")) + str(self.post("models")))
        save("replace", params, 422)
        params.update(name="新名称", secret="", version=ver())
        save("replace", params)
        self.assertEqual(model_router.native_routes()["cloud/v1"]["key"], "test-only-secret")
        self.assertEqual(self.post("models")["catalog"]["cloud/v1"]["display"], "新名称")
        params.update(base="https://second.example/v1", version=ver())
        save("replace", params, 422)
        params.update(secret="second-test-value")
        save("replace", params)
        self.assertEqual(model_router.native_routes()["cloud/v1"]["key"], "second-test-value")
        self.post("configure", routes={"WRITE": "cloud/v1"})
        save("remove", dict(version=ver()), 422)
        self.post("configure", routes={"WRITE": "alpha"})
        save("remove", dict(version=ver()))
        self.assertNotIn("cloud/v1", self.post("models")["catalog"])
        src = dict(
            catalog={"demo/x": dict(provider="demo", protocol="openai-completions", display="托管")},
            routes={
                "demo/x": dict(url="https://api.example/v1/chat/completions", model="x", key="test-original")
            },
        )
        with patch.object(roster, "original_bundle", return_value=src):
            public = self.post("providers")["items"][0]
            save("replace", dict(**public, version=ver()), key="demo")
            self.assertNotIn("test-original", store.location().read_text(encoding="utf8"))
            self.assertEqual(model_router.native_routes()["demo/x"]["key"], "test-original")
            save("replace", dict(**public, secret="edited-test-value", version=ver()), key="demo")
            self.assertEqual(model_router.native_routes()["demo/x"]["key"], "edited-test-value")
            save("undo", dict(version=ver()), key="demo")
            self.assertEqual(model_router.native_routes()["demo/x"]["key"], "test-original")

    def test_discover_and_remove_dsh(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(folder, "models.json")
        self.enterContext(
            patch.dict(
                os.environ,
                FORGE_PROVIDER_HOME=folder,
                FORGE_NATIVE_ROUTES=str(path),
                FORGE_DSH_MODELS="demo/x",
                EXTRACT_MODEL="demo/x",
            )
        )
        src = dict(
            catalog={"demo/x": dict(provider="demo", protocol="openai-completions", display="目录")},
            routes={
                "demo/x": dict(
                    url="https://vendor.example/v1/chat/completions", model="x", key="private-credential"
                )
            },
        )
        self.enterContext(patch.object(roster, "original_bundle", return_value=src))
        getlist = self.enterContext(patch.object(store, "remote_list", return_value={"data": [{"id": "v4"}]}))

        def info():
            return self.post("providers")

        def action(op):
            return self.post("provider_edit", key="demo", op=op, fact={"version": info()["revision"]})

        doc = {**info()["items"][0], "version": info()["revision"]}
        got = self.post("provider_models", key="demo", fact=doc)
        self.assertEqual(got["models"][0]["model"], "v4")
        self.assertNotIn("private-credential", str(got))
        getlist.assert_called_once_with("https://vendor.example/v1", "private-credential")
        doc["base"] = "https://other.example/v1"
        self.post("provider_models", key="demo", fact=doc, status=422)
        self.assertEqual(getlist.call_count, 1)
        doc["secret"] = "new-local-secret"
        self.post("provider_models", key="", fact=doc)
        self.assertEqual(getlist.call_args.args[1], "new-local-secret")
        self.assertFalse(store.location().exists())
        doc.update(base="https://vendor.example/v1")
        self.post("provider_edit", key="demo", op="replace", fact=doc)
        action("remove")
        self.assertNotIn("new-local-secret", store.location().read_text(encoding="utf8"))
        self.assertEqual(info()["removed"], [dict(id="demo", name="目录")])
        self.assertNotIn("demo/x", model_router.server_models() + model_router.bridge_models())
        self.assertFalse(model_router.defaults()["EXTRACT"])
        self.post("provider_models", key="demo", fact={**doc, "version": info()["revision"]}, status=422)
        action("undo")
        self.assertEqual(model_router.native_routes()["demo/x"]["key"], "private-credential")
        self.assertEqual(model_router.defaults()["EXTRACT"], "demo/x")
