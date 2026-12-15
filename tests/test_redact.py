from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from rua_lite.redact import env_secrets, redact


class RedactTests(unittest.TestCase):
    def test_deepseek_key_is_an_env_secret(self):
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-deepseek-test-123456"}, clear=True):
            self.assertIn("sk-deepseek-test-123456", env_secrets())
            self.assertEqual(redact("key=sk-deepseek-test-123456", env_secrets()), "key=[REDACTED]")

    def test_known_key_shape_is_redacted_without_env(self):
        self.assertEqual(redact("token sk-abcdefgh12345678"), "token [REDACTED]")


if __name__ == "__main__":
    unittest.main()
