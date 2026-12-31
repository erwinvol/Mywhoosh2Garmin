"""Unit tests for garmin_client date parsing and formatting."""

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from src.garmin_client import GarminClient, parse_activity_datetime, format_local_datetime


class TestGarminClientDates(unittest.TestCase):
    """Test date parsing and local formatting."""

    def test_parse_iso_string(self):
        dt = parse_activity_datetime("2026-10-12T19:30:00Z")
        self.assertIsNotNone(dt)
        self.assertEqual(dt.year, 2026)
        self.assertEqual(dt.month, 10)
        self.assertEqual(dt.day, 12)
        self.assertEqual(dt.tzinfo, timezone.utc)

    def test_parse_numeric_milliseconds(self):
        # 1760297400000 ms = 2025-10-12 19:30:00 UTC
        dt = parse_activity_datetime("1760297400000")
        self.assertIsNotNone(dt)
        self.assertEqual(dt.tzinfo, timezone.utc)

    def test_parse_datetime_instance(self):
        dt_in = datetime(2026, 10, 12, 14, 0, 0, tzinfo=timezone.utc)
        dt_out = parse_activity_datetime(dt_in)
        self.assertEqual(dt_in, dt_out)

    def test_format_local_datetime(self):
        dt_str = "2026-10-12T19:30:00Z"
        formatted = format_local_datetime(dt_str)
        self.assertTrue(len(formatted) > 5)
        # Should not throw exception and should be non-empty
        self.assertIn("2026", formatted)

    def test_format_empty_and_invalid(self):
        self.assertEqual(format_local_datetime(None), "")
        self.assertEqual(format_local_datetime(""), "")
        self.assertEqual(format_local_datetime("not-a-date"), "not-a-date")


class TestGarminClientAuth(unittest.TestCase):
    """Test GarminClient token persistence for native and legacy clients."""

    def test_authenticate_dumps_tokens_native_client(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            token_dir = Path(tmp_dir)
            expected_file = str(token_dir / "garmin_tokens.json")
            cached_mock = SimpleNamespace(
                login=MagicMock(side_effect=FileNotFoundError("no cached tokens")),
            )
            cred_mock = SimpleNamespace(
                login=MagicMock(),
                client=SimpleNamespace(dump=MagicMock()),
            )
            garmin = GarminClient(
                username="test@example.com",
                password="password",
                token_dir=token_dir,
            )
            with patch("garminconnect.Garmin", side_effect=[cached_mock, cred_mock]):
                self.assertTrue(garmin.authenticate())

            cred_mock.login.assert_called_once_with()
            cred_mock.client.dump.assert_called_once_with(expected_file)

    def test_authenticate_dumps_tokens_legacy_garth(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            token_dir = Path(tmp_dir)
            cached_mock = SimpleNamespace(
                login=MagicMock(side_effect=FileNotFoundError("no cached tokens")),
            )
            cred_mock = SimpleNamespace(
                login=MagicMock(),
                garth=SimpleNamespace(dump=MagicMock()),
            )
            garmin = GarminClient(
                username="test@example.com",
                password="password",
                token_dir=token_dir,
            )
            with patch("garminconnect.Garmin", side_effect=[cached_mock, cred_mock]):
                self.assertTrue(garmin.authenticate())

            cred_mock.login.assert_called_once_with()
            cred_mock.garth.dump.assert_called_once_with(str(token_dir))

    def test_authenticate_falls_back_on_legacy_cached_token(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            token_dir = Path(tmp_dir)
            token_file = token_dir / "garmin_tokens.json"
            token_file.write_text('{"oauth1_token": "legacy"}')

            cached_mock = SimpleNamespace(
                login=MagicMock(side_effect=Exception("incompatible legacy token format")),
                client=SimpleNamespace(
                    load=MagicMock(side_effect=Exception("invalid format")),
                ),
            )
            cred_mock = SimpleNamespace(
                login=MagicMock(),
                client=SimpleNamespace(dump=MagicMock()),
            )
            garmin = GarminClient(
                username="test@example.com",
                password="password",
                token_dir=token_dir,
            )
            with patch("garminconnect.Garmin", side_effect=[cached_mock, cred_mock]):
                self.assertTrue(garmin.authenticate())

            cached_mock.login.assert_called_once_with(str(token_dir))
            cred_mock.login.assert_called_once_with()
            cred_mock.client.dump.assert_called_once_with(str(token_file))


if __name__ == "__main__":
    unittest.main()
