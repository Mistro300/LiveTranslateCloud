"""Background GitHub Releases update checker and streaming installer downloader."""

from __future__ import annotations

import logging
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import certifi
import requests
from PyQt6.QtCore import QThread, pyqtSignal

from version import (
    APP_VERSION,
    GITHUB_RELEASES_API_URL,
    INSTALLER_ASSET_NAME,
)

logger = logging.getLogger(__name__)

try:
    from packaging.version import Version as _PackagingVersion
except ImportError:  # pragma: no cover - fallback tuple parser handles all standard semver
    _PackagingVersion = None


def _clean_version_str(ver: str) -> str:
    return (ver or "").strip().lstrip("vV")


def _fallback_version_tuple(ver: str) -> tuple[tuple[int, ...], int]:
    """Parse semver like '1.2.10' or '1.2.10-beta.1' into a comparable tuple.

    Stable releases rank above pre-releases of the same base version.
    """
    cleaned = _clean_version_str(ver)
    base, sep, _pre = cleaned.partition("-")
    nums = [int(n) for n in re.findall(r"\d+", base)] or [0]
    is_stable = 0 if sep else 1
    return (tuple(nums), is_stable)


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    """Return True if `latest` is strictly newer than `current`."""
    lat_s = _clean_version_str(latest)
    cur_s = _clean_version_str(current)
    if not lat_s or not cur_s:
        return False

    if _PackagingVersion is not None:
        try:
            return _PackagingVersion(lat_s) > _PackagingVersion(cur_s)
        except Exception:
            pass

    return _fallback_version_tuple(lat_s) > _fallback_version_tuple(cur_s)


def select_installer_asset(assets: list[dict]) -> Optional[tuple[str, str]]:
    """Find the `.exe` installer asset in a GitHub release payload.

    Prioritizes `LiveTranslateCloud_Setup.exe`, then any `.exe` asset.
    Returns `(asset_name, browser_download_url)` or `None`.
    """
    fallback_exe: Optional[tuple[str, str]] = None
    preferred_lower = INSTALLER_ASSET_NAME.lower()

    for asset in assets or []:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "").strip()
        url = str(asset.get("browser_download_url") or "").strip()
        if not name or not url:
            continue
        low = name.lower()
        if low == preferred_lower:
            return name, url
        if low.endswith(".exe") and fallback_exe is None:
            fallback_exe = (name, url)

    return fallback_exe


class UpdateChecker(QThread):
    """Non-blocking QThread checking GitHub Releases for a newer installer."""

    update_available = pyqtSignal(str, str, str)  # (version, release_notes, download_url)
    up_to_date = pyqtSignal(str)                  # (current_version,)
    check_failed = pyqtSignal(str)                # (error_message,)

    def __init__(
        self,
        current_version: str = APP_VERSION,
        api_url: str = GITHUB_RELEASES_API_URL,
        silent: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.current_version = current_version
        self.api_url = api_url
        self.silent = silent

    def run(self) -> None:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": f"LiveTranslateCloud/{self.current_version}",
        }
        try:
            resp = requests.get(
                self.api_url,
                headers=headers,
                timeout=8.0,
                verify=certifi.where(),
            )
            if resp.status_code == 404:
                # Repo has no published releases yet
                if not self.silent:
                    self.up_to_date.emit(self.current_version)
                return

            if resp.status_code == 403:
                if not self.silent:
                    self.check_failed.emit("GitHub API rate limit reached. Try again later.")
                return

            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, dict):
                if not self.silent:
                    self.check_failed.emit("Unexpected response from GitHub Releases.")
                return

            tag = _clean_version_str(str(data.get("tag_name") or data.get("name") or ""))
            notes = str(data.get("body") or "").strip()
            asset = select_installer_asset(data.get("assets") or [])

            if tag and is_newer_version(tag, self.current_version) and asset is not None:
                _asset_name, download_url = asset
                self.update_available.emit(tag, notes, download_url)
            else:
                if not self.silent:
                    self.up_to_date.emit(self.current_version)

        except Exception as exc:
            logger.debug("Update check skipped/failed: %s", exc)
            if not self.silent:
                self.check_failed.emit(f"Could not check for updates: {exc}")


class UpdateDownloader(QThread):
    """Background QThread downloading the installer .exe to %TEMP% with live progress."""

    progress_changed = pyqtSignal(int, str)  # (percent 0..100, status_text)
    download_finished = pyqtSignal(str)      # (installer_path,)
    download_failed = pyqtSignal(str)        # (error_message,)

    def __init__(
        self,
        download_url: str,
        target_version: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.download_url = download_url
        self.target_version = _clean_version_str(target_version)
        self._cancel_requested = False

    def cancel(self) -> None:
        self._cancel_requested = True

    def run(self) -> None:
        self._cancel_requested = False
        safe_ver = re.sub(r"[^0-9A-Za-z._-]", "_", self.target_version or "latest")
        dest_path = Path(tempfile.gettempdir()) / f"LiveTranslateCloud_Setup_{safe_ver}.exe"
        part_path = dest_path.with_suffix(".exe.part")

        headers = {"User-Agent": f"LiveTranslateCloud/{APP_VERSION}"}
        try:
            with requests.get(
                self.download_url,
                headers=headers,
                stream=True,
                allow_redirects=True,
                timeout=20.0,
                verify=certifi.where(),
            ) as resp:
                resp.raise_for_status()
                total_bytes = int(resp.headers.get("Content-Length") or 0)
                downloaded = 0
                last_pct = -1

                with open(part_path, "wb") as out_f:
                    for chunk in resp.iter_content(chunk_size=65536):
                        if self._cancel_requested:
                            out_f.close()
                            part_path.unlink(missing_ok=True)
                            self.download_failed.emit("Download cancelled.")
                            return
                        if not chunk:
                            continue
                        out_f.write(chunk)
                        downloaded += len(chunk)

                        if total_bytes > 0:
                            pct = min(100, int((downloaded * 100) / total_bytes))
                            if pct != last_pct:
                                last_pct = pct
                                dl_mb = downloaded / (1024 * 1024)
                                tot_mb = total_bytes / (1024 * 1024)
                                self.progress_changed.emit(pct, f"{dl_mb:.1f} / {tot_mb:.1f} MB")
                        else:
                            dl_mb = downloaded / (1024 * 1024)
                            self.progress_changed.emit(0, f"{dl_mb:.1f} MB downloaded...")

            if dest_path.exists():
                dest_path.unlink(missing_ok=True)
            part_path.replace(dest_path)

            self.progress_changed.emit(100, "Download complete — launching installer...")
            self.download_finished.emit(str(dest_path))

        except Exception as exc:
            part_path.unlink(missing_ok=True)
            logger.warning("Update download failed: %s", exc)
            self.download_failed.emit(f"Download failed: {exc}")


def launch_installer(installer_path: str) -> None:
    """Launch the Inno Setup installer silently to upgrade and restart the app."""
    subprocess.Popen(
        [
            installer_path,
            "/SILENT",
            "/CLOSEAPPLICATIONS",
            "/RESTARTAPPLICATIONS",
        ],
        close_fds=True,
    )
