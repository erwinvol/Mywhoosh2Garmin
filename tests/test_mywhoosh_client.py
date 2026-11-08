"""Unit tests for MyWhooshClient response parsing, caching, and retry logic."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.mywhoosh_client import MyWhooshClient


class TestMyWhooshClient(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.token_dir = Path(self.tmp_dir)
        self.client = MyWhooshClient(
            email="user@test.com",
            password="pass",
            token_dir=self.token_dir,
        )
        self.client.access_token = "mock_token"
        self.client.whoosh_id = "whoosh_123"

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_extract_activity_items_formats(self):
        # Format 1: Direct list
        data_list = [{"id": 1, "name": "Ride 1"}]
        self.assertEqual(len(self.client._extract_activity_items(data_list)), 1)

        # Format 2: Dict with results
        data_dict = {"data": {"results": [{"id": 2, "name": "Ride 2"}]}}
        self.assertEqual(len(self.client._extract_activity_items(data_dict)), 1)

        # Format 3: Dict with activities
        data_act = {"activities": [{"id": 3, "name": "Ride 3"}]}
        self.assertEqual(len(self.client._extract_activity_items(data_act)), 1)

    def test_normalize_activity(self):
        raw_item = {
            "id": 99,
            "activityFileId": "file_xyz",
            "name": "AlUla Time Trial",
            "startTime": "2026-10-10T14:00:00Z",
            "totalDistanceMeters": 25000,
            "movingTime": 2400,
        }
        normalized = self.client._normalize_activity(raw_item)
        self.assertEqual(normalized["id"], "99")
        self.assertEqual(normalized["activity_file_id"], "file_xyz")
        self.assertEqual(normalized["name"], "AlUla Time Trial")
        self.assertEqual(normalized["date"], "2026-10-10T14:00:00Z")
        self.assertEqual(normalized["distance_m"], 25000)
        self.assertEqual(normalized["duration_s"], 2400)

    def test_deterministic_device_id(self):
        # Initial device ID is deterministic for user@test.com
        dev_id1 = self.client.device_id
        self.assertTrue(len(dev_id1) > 10)
        self.assertTrue((self.token_dir / "mywhoosh_device_id.txt").exists())

        # Second client instance with same email and token_dir gets same ID from disk or derivation
        client2 = MyWhooshClient(
            email="user@test.com",
            password="pass",
            token_dir=self.token_dir,
        )
        self.assertEqual(client2.device_id, dev_id1)

    def test_explicit_device_id(self):
        client = MyWhooshClient(
            email="user@test.com",
            password="pass",
            token_dir=self.token_dir,
            device_id="custom-uuid-explicit",
        )
        self.assertEqual(client.device_id, "custom-uuid-explicit")

    def test_token_save_and_load(self):
        self.client.access_token = "access_xyz"
        self.client.refresh_token = "refresh_xyz"
        self.client.whoosh_id = "whoosh_888"
        self.client._save_cached_tokens()

        token_file = self.token_dir / "mywhoosh_tokens.json"
        self.assertTrue(token_file.exists())

        # Create new client and verify tokens loaded automatically from disk
        new_client = MyWhooshClient(
            email="user@test.com",
            password="pass",
            token_dir=self.token_dir,
        )
        self.assertEqual(new_client.access_token, "access_xyz")
        self.assertEqual(new_client.refresh_token, "refresh_xyz")
        self.assertEqual(new_client.whoosh_id, "whoosh_888")

    def test_token_cache_ignored_if_email_mismatch(self):
        self.client.access_token = "access_xyz"
        self.client.refresh_token = "refresh_xyz"
        self.client.whoosh_id = "whoosh_888"
        self.client._save_cached_tokens()

        other_client = MyWhooshClient(
            email="different@test.com",
            password="pass",
            token_dir=self.token_dir,
        )
        self.assertIsNone(other_client.access_token)
        self.assertIsNone(other_client.whoosh_id)

    @patch("time.sleep", return_value=None)
    @patch("requests.post")
    def test_login_retries_on_already_logged_in_conflict(self, mock_post, mock_sleep):
        # First attempt: conflict error "You are already logged in from another device."
        # Second attempt: success
        resp1 = MagicMock()
        resp1.raise_for_status.return_value = None
        resp1.json.return_value = {
            "Success": False,
            "Message": "You are already logged in from another device.",
        }

        resp2 = MagicMock()
        resp2.raise_for_status.return_value = None
        resp2.json.return_value = {
            "Success": True,
            "AccessToken": "recovered_token",
            "RefreshToken": "recovered_refresh",
            "WhooshId": "recovered_whoosh",
        }

        mock_post.side_effect = [resp1, resp2]

        fresh_client = MyWhooshClient(
            email="user@test.com",
            password="pass",
            token_dir=self.token_dir,
        )
        success = fresh_client.login(max_retries=2, retry_delay=0.1)

        self.assertTrue(success)
        self.assertEqual(fresh_client.access_token, "recovered_token")
        self.assertEqual(fresh_client.whoosh_id, "recovered_whoosh")
        self.assertEqual(mock_post.call_count, 2)
        mock_sleep.assert_called_once()

    @patch("time.sleep", return_value=None)
    @patch("requests.post")
    def test_login_raises_after_max_retries_on_conflict(self, mock_post, mock_sleep):
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {
            "Success": False,
            "Message": "You are already logged in from another device.",
        }
        mock_post.return_value = resp

        fresh_client = MyWhooshClient(
            email="user@test.com",
            password="pass",
            token_dir=self.token_dir,
        )
        with self.assertRaises(RuntimeError) as cm:
            fresh_client.login(max_retries=2, retry_delay=0.1)

        self.assertIn("already logged in", str(cm.exception))
        self.assertEqual(mock_post.call_count, 2)


if __name__ == "__main__":
    unittest.main()
