"""API-Key-Auswahl: Platzhalter duerfen im Dashboard gespeicherte Keys nie blockieren."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import binance_trader as bt  # noqa: E402

KEYS = ("BINANCE_TESTNET_API_KEY", "BINANCE_TESTNET_API_SECRET", "BINANCE_API_KEY", "BINANCE_API_SECRET",
        "BINANCE_USE_TESTNET", "TRADING_MODE")


class CredentialTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg_path = os.path.join(self.tmp.name, "bot_config.json")
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        for k in KEYS:
            os.environ.pop(k, None)
        self.env_file_values = {}
        patches = [
            mock.patch.object(bt, "_data_cfg_path", return_value=self.cfg_path),
            mock.patch.object(bt, "get_env_config", side_effect=lambda: dict(self.env_file_values)),
            mock.patch.object(bt, "invalidate_balance_cache"),
            env,
        ]
        for p in patches[:3]:
            p.start()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(env.stop)
        for p in patches[:3]:
            self.addCleanup(p.stop)

    def write_saved(self, **values):
        data = {"is_testnet": True, **values}
        with open(self.cfg_path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_placeholder_in_env_does_not_block_saved_keys(self):
        os.environ["BINANCE_TESTNET_API_KEY"] = "DEIN_API_KEY_HIER_EINTRAGEN"
        os.environ["BINANCE_TESTNET_API_SECRET"] = "DEIN_SECRET_KEY_HIER_EINTRAGEN"
        self.write_saved(binance_testnet_api_key="saved-key", binance_testnet_api_secret="saved-secret")
        creds = bt.get_api_credentials()
        self.assertTrue(creds["is_configured"])
        self.assertEqual(creds["api_key"], "saved-key")
        self.assertEqual(creds["api_secret"], "saved-secret")

    def test_placeholder_from_env_file_is_ignored(self):
        self.env_file_values = {"BINANCE_TESTNET_API_KEY": "DEIN_API_KEY_HIER_EINTRAGEN",
                                "BINANCE_TESTNET_API_SECRET": "DEIN_SECRET_KEY_HIER_EINTRAGEN"}
        self.assertFalse(bt.get_api_credentials()["is_configured"])

    def test_real_env_keys_are_used(self):
        os.environ["BINANCE_TESTNET_API_KEY"] = "env-key"
        os.environ["BINANCE_TESTNET_API_SECRET"] = "env-secret"
        self.write_saved(binance_testnet_api_key="saved-key", binance_testnet_api_secret="saved-secret")
        self.assertEqual(bt.get_api_credentials()["api_key"], "env-key")

    def test_never_mixes_key_and_secret_from_different_sources(self):
        os.environ["BINANCE_TESTNET_API_KEY"] = "env-key"
        os.environ["BINANCE_TESTNET_API_SECRET"] = "DEIN_SECRET_KEY_HIER_EINTRAGEN"
        self.write_saved(binance_testnet_api_key="saved-key", binance_testnet_api_secret="saved-secret")
        creds = bt.get_api_credentials()
        self.assertEqual((creds["api_key"], creds["api_secret"]), ("saved-key", "saved-secret"))

    def test_nothing_configured(self):
        self.assertFalse(bt.get_api_credentials()["is_configured"])

    def test_keys_saved_in_dashboard_survive_a_restart(self):
        bt.save_api_credentials("new-key", "new-secret", is_testnet=True, trading_mode="SPOT")
        # "Neustart": Prozess-Umgebung wird neu aus env_file aufgebaut -> nur noch Platzhalter, Datei bleibt
        for k in KEYS:
            os.environ.pop(k, None)
        os.environ["BINANCE_TESTNET_API_KEY"] = "DEIN_API_KEY_HIER_EINTRAGEN"
        os.environ["BINANCE_TESTNET_API_SECRET"] = "DEIN_SECRET_KEY_HIER_EINTRAGEN"
        creds = bt.get_api_credentials()
        self.assertTrue(creds["is_configured"])
        self.assertEqual(creds["api_key"], "new-key")

    def test_live_keys_use_live_slots(self):
        self.write_saved(is_testnet=False, binance_api_key="live-key", binance_api_secret="live-secret",
                         binance_testnet_api_key="t-key", binance_testnet_api_secret="t-secret")
        creds = bt.get_api_credentials()
        self.assertEqual(creds["api_key"], "live-key")
        self.assertFalse(creds["is_testnet"])


if __name__ == "__main__":
    unittest.main()
