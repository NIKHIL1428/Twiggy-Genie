import unittest
from scripts.deployment_smoke import validated_base

class DeploymentSmokeTests(unittest.TestCase):
    def test_local_and_tls_origins(self):
        self.assertEqual(validated_base("http://127.0.0.1:8000/"),"http://127.0.0.1:8000")
        self.assertEqual(validated_base("https://twiggy.example.invalid"),"https://twiggy.example.invalid")

    def test_no_insecure_remote_or_credential_urls(self):
        for url in ("http://example.invalid","https://user:pass@example.invalid","https://example.invalid/api",
                    "https://example.invalid?token=secret","file:///tmp/something"):
            with self.subTest(url=url),self.assertRaises(ValueError):
                validated_base(url)
