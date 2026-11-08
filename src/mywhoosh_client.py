"""Client for communicating with MyWhoosh services."""

import json
import logging
import os
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
try:
    import requests
    RequestException = requests.RequestException
except ImportError:
    requests = None  # type: ignore

    class RequestException(Exception):  # type: ignore
        pass

logger = logging.getLogger(__name__)


class MyWhooshClient:
    """Handles authentication and activity downloading from MyWhoosh."""

    LOGIN_URL = "https://services.mywhoosh.com/http-service/api/login"
    ACTIVITIES_URL = "https://service14.mywhoosh.com/v2/rider/profile/activities"
    DOWNLOAD_URL = "https://service14.mywhoosh.com/v2/rider/profile/download-activity-file"

    def __init__(
        self,
        email: str,
        password: str,
        token_dir: Optional[Path] = None,
        device_id: Optional[str] = None,
    ):
        self.email = email
        self.password = password
        self.token_dir = token_dir or Path("data/mywhoosh_tokens")
        self.device_id = device_id or self._resolve_device_id()
        self.access_token: Optional[str] = None
        self.refresh_token: Optional[str] = None
        self.whoosh_id: Optional[str] = None

        self._load_cached_tokens()

    def _token_file_path(self) -> Path:
        return self.token_dir / "mywhoosh_tokens.json"

    def _device_id_file_path(self) -> Path:
        return self.token_dir / "mywhoosh_device_id.txt"

    def _resolve_device_id(self) -> str:
        """Resolve a persistent, deterministic device ID."""
        try:
            dev_file = self._device_id_file_path()
            if dev_file.exists():
                saved_id = dev_file.read_text(encoding="utf-8").strip()
                if saved_id:
                    return saved_id
        except Exception as e:
            logger.debug("Could not read device ID file: %s", e)

        # Generate a deterministic UUIDv5 based on email to stay stable across rebuilds
        ns = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")
        stable_id = str(uuid.uuid5(ns, f"mywhoosh2garmin:{self.email.lower().strip()}"))

        try:
            self.token_dir.mkdir(parents=True, exist_ok=True)
            self._device_id_file_path().write_text(stable_id, encoding="utf-8")
        except Exception as e:
            logger.debug("Could not save device ID file: %s", e)

        return stable_id

    def _load_cached_tokens(self) -> bool:
        """Load session tokens from disk if available."""
        token_file = self._token_file_path()
        if not token_file.exists():
            return False

        try:
            with open(token_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            if data.get("email") and data.get("email").lower().strip() != self.email.lower().strip():
                logger.debug("Cached token email does not match configured email. Ignoring cache.")
                return False

            self.access_token = data.get("access_token")
            self.refresh_token = data.get("refresh_token")
            self.whoosh_id = data.get("whoosh_id")
            if data.get("device_id") and not getattr(self, "_explicit_device_id", False):
                self.device_id = data.get("device_id")

            if self.access_token and self.whoosh_id:
                logger.info("Loaded cached MyWhoosh session tokens (WhooshId: %s)", self.whoosh_id)
                return True
        except Exception as exc:
            logger.warning("Error reading cached MyWhoosh tokens: %s", exc)

        return False

    def _save_cached_tokens(self) -> None:
        """Save active session tokens to disk."""
        try:
            self.token_dir.mkdir(parents=True, exist_ok=True)
            token_file = self._token_file_path()
            payload = {
                "email": self.email,
                "access_token": self.access_token,
                "refresh_token": self.refresh_token,
                "whoosh_id": self.whoosh_id,
                "device_id": self.device_id,
                "updated_at": time.time(),
            }
            with open(token_file, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            logger.debug("Saved MyWhoosh tokens to %s", token_file)
        except Exception as exc:
            logger.warning("Failed saving MyWhoosh tokens to disk: %s", exc)

    def login(self, max_retries: int = 3, retry_delay: float = 10.0) -> bool:
        """Authenticate with MyWhoosh with retry handling for concurrent session conflicts."""
        logger.info("Logging into MyWhoosh as %s (DeviceId: %s)...", self.email, self.device_id)
        payload = {
            "Username": self.email,
            "Password": self.password,
            "Platform": "Android",
            "Action": 1001,
            "CorrelationId": str(uuid.uuid4()),
            "DeviceId": self.device_id,
            "Authorization": "",
        }

        last_error = None
        for attempt in range(1, max_retries + 1):
            try:
                response = requests.post(self.LOGIN_URL, json=payload, timeout=30)
                response.raise_for_status()
                data = response.json()

                if not data.get("Success"):
                    msg = data.get("Message", "Unknown login failure")
                    # Check for session conflict: "You are already logged in from another device."
                    if "already logged in" in msg.lower() and attempt < max_retries:
                        logger.warning(
                            "MyWhoosh session conflict ('%s') on attempt %d/%d. Waiting %.1fs for server session timeout...",
                            msg,
                            attempt,
                            max_retries,
                            retry_delay * attempt,
                        )
                        time.sleep(retry_delay * attempt)
                        continue

                    logger.error("MyWhoosh login failed: %s", msg)
                    raise RuntimeError(f"MyWhoosh authentication failed: {msg}")

                self.access_token = data.get("AccessToken")
                self.refresh_token = data.get("RefreshToken")
                self.whoosh_id = data.get("WhooshId")
                self._save_cached_tokens()

                logger.info("Successfully authenticated with MyWhoosh (WhooshId: %s)", self.whoosh_id)
                return True

            except RequestException as exc:
                last_error = exc
                logger.warning("Network error during MyWhoosh authentication (attempt %d/%d): %s", attempt, max_retries, exc)
                if attempt < max_retries:
                    time.sleep(retry_delay)

        raise RuntimeError(f"Network error during MyWhoosh login: {last_error}")

    def ensure_authenticated(self) -> None:
        """Ensure an active access token is present."""
        if not self.access_token or not self.whoosh_id:
            self.login()

    def get_activities(self, limit: int = 10, page: int = 1) -> List[Dict[str, Any]]:
        """Fetch list of user activities from MyWhoosh.

        Returns:
            List of standardized activity dictionaries.
        """
        self.ensure_authenticated()

        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "MyWhoosh2Garmin/1.0",
        }

        payloads = [
            {"page": page, "limit": limit, "sortDate": "DESC"},
            {"page": page, "limit": limit, "sortDate": "ASC"},
        ]

        last_error = None
        for attempt, payload in enumerate(payloads, 1):
            try:
                logger.debug("Requesting activities attempt %d with payload %s", attempt, payload)
                response = requests.post(self.ACTIVITIES_URL, headers=headers, json=payload, timeout=30)

                if response.status_code == 401:
                    logger.warning("MyWhoosh token expired. Re-authenticating...")
                    self.login()
                    headers["Authorization"] = f"Bearer {self.access_token}"
                    continue

                if response.status_code == 200:
                    data = response.json()
                    raw_items = self._extract_activity_items(data)
                    logger.info("Found %d activities on MyWhoosh", len(raw_items))
                    normalized = [self._normalize_activity(item) for item in raw_items]
                    try:
                        from datetime import datetime, timezone
                        from src.garmin_client import parse_activity_datetime
                        normalized.sort(
                            key=lambda a: parse_activity_datetime(a.get("date")) or datetime.min.replace(tzinfo=timezone.utc),
                            reverse=True,
                        )
                    except Exception as sort_exc:
                        logger.debug("Activity sort by date failed: %s", sort_exc)

                    if limit and limit > 0:
                        normalized = normalized[:limit]
                    return normalized

                last_error = f"HTTP {response.status_code}: {response.text}"
                logger.warning("Activities fetch attempt failed: %s", last_error)

            except RequestException as exc:
                last_error = str(exc)
                logger.warning("Network error fetching activities: %s", exc)

        raise RuntimeError(f"Failed to fetch MyWhoosh activities: {last_error}")

    def _extract_activity_items(self, data: Any) -> List[Dict[str, Any]]:
        """Extract activities array from response JSON supporting multiple schema versions."""
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            if "data" in data:
                inner = data["data"]
                if isinstance(inner, dict):
                    return inner.get("results") or inner.get("activities") or []
                if isinstance(inner, list):
                    return inner
            for key in ("activities", "results", "rides", "rideHistory"):
                if key in data and isinstance(data[key], list):
                    return data[key]
        return []

    def _normalize_activity(self, item: Dict[str, Any]) -> Dict[str, Any]:
        """Convert varying API activity properties into consistent dictionary fields."""
        activity_id = str(item.get("id") or item.get("_id") or item.get("activityId") or "")
        file_id = str(item.get("activityFileId") or item.get("fileId") or "")
        name = item.get("name") or item.get("title") or "MyWhoosh Ride"
        date_val = (
            item.get("date")
            or item.get("startTime")
            or item.get("createdAt")
            or item.get("timestamp")
        )

        return {
            "id": activity_id,
            "activity_file_id": file_id,
            "name": name,
            "date": str(date_val) if date_val else None,
            "distance_m": item.get("distance") or item.get("totalDistanceMeters"),
            "duration_s": item.get("duration") or item.get("movingTime") or item.get("elapsedTime"),
            "calories": item.get("calories") or item.get("totalCaloriesBurn"),
            "elevation_gain_m": item.get("elevation") or item.get("totalElevation"),
            "raw": item,
        }

    def download_activity_fit(self, activity: Dict[str, Any], output_dir: Optional[str] = None) -> str:
        """Request pre-signed S3 URL and download the raw activity .fit file.

        Args:
            activity: Normalized activity dictionary.
            output_dir: Optional directory to store the downloaded file.

        Returns:
            Absolute file path to the downloaded .fit file.
        """
        self.ensure_authenticated()

        activity_id = activity["id"]
        file_id = activity["activity_file_id"]

        if not file_id:
            raise ValueError(f"Activity {activity_id} has no valid activity_file_id")

        logger.info("Requesting S3 download URL for activity %s (fileId: %s)...", activity_id, file_id)

        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
            "User-Agent": "MyWhoosh2Garmin/1.0",
        }
        payload = {
            "key": self.whoosh_id,
            "fileId": file_id,
        }

        try:
            resp = requests.post(self.DOWNLOAD_URL, headers=headers, json=payload, timeout=30)
            resp.raise_for_status()
            data = resp.json()

            if data.get("error"):
                raise RuntimeError(f"MyWhoosh API returned error: {data.get('message')}")

            download_url = data.get("data")
            if not isinstance(download_url, str) or not download_url.startswith("http"):
                raise RuntimeError(f"Invalid download URL in MyWhoosh response: {data}")

        except RequestException as exc:
            raise RuntimeError(f"Failed to obtain S3 download URL: {exc}") from exc

        # Download binary content
        logger.info("Downloading .fit binary from S3...")
        try:
            s3_resp = requests.get(download_url, timeout=90)
            s3_resp.raise_for_status()
            content = s3_resp.content

            target_dir = output_dir or tempfile.gettempdir()
            os.makedirs(target_dir, exist_ok=True)
            out_path = os.path.join(target_dir, f"mywhoosh_{activity_id}.fit")

            with open(out_path, "wb") as f:
                f.write(content)

            # Validate FIT header magic bytes
            with open(out_path, "rb") as f:
                header = f.read(14)
                if len(header) >= 12 and header[8:12] == b".FIT":
                    logger.info("Downloaded valid FIT file (%d bytes) to %s", len(content), out_path)
                else:
                    logger.warning(
                        "File downloaded (%d bytes) but missing standard .FIT header magic bytes.",
                        len(content),
                    )

            return out_path

        except RequestException as exc:
            raise RuntimeError(f"Failed downloading FIT file from S3: {exc}") from exc
