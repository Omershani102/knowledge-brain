"""The job that checks the channel for new changes (maintenance/spec.md T-6, M-2, M-3).

It reads the channel over HTTP, as it would read a real channel, and saves every change
it hasn't seen. Saving is safe to repeat: a change already recorded is skipped.
Processing a saved change (search, model, proposals) is added in stage 3.
"""

import logging
import threading
from collections.abc import Callable
from typing import Any

import httpx
from pydantic import ValidationError

from knowledge_brain.db import connect
from knowledge_brain.maintenance.receive_changes import ProductChange, record_change

log = logging.getLogger("knowledge_brain.channel")

FetchReleaseNotes = Callable[[], list[dict[str, Any]]]


def check_channel_once(database_url: str | None, fetch: FetchReleaseNotes) -> list[str]:
    """One check: fetch the published release notes, save the new changes. Returns the IDs that were new."""
    new_ids: list[str] = []
    with connect(database_url) as conn:
        for item in fetch():
            try:
                change = ProductChange.model_validate(item)
            except ValidationError:
                # One bad post must not block the rest of the channel.
                log.warning("Skipped a release note that doesn't match the change format.")
                continue
            if record_change(conn, change):
                new_ids.append(change.id)
    return new_ids


def fetch_from_url(release_notes_url: str) -> FetchReleaseNotes:
    def fetch() -> list[dict[str, Any]]:
        response = httpx.get(release_notes_url, timeout=10)
        response.raise_for_status()
        return response.json()

    return fetch


class ChannelListener:
    """Runs check_channel_once every few seconds on a background thread until stopped."""

    def __init__(self, database_url: str | None, fetch: FetchReleaseNotes, check_seconds: int) -> None:
        self._database_url = database_url
        self._fetch = fetch
        self._check_seconds = check_seconds
        # An Event instead of time.sleep: stop() wakes the thread at once instead of
        # waiting out the rest of the interval.
        self._stop = threading.Event()
        # daemon: the thread never keeps the process alive on its own.
        self._thread = threading.Thread(target=self._run, name="channel-listener", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                new_ids = check_channel_once(self._database_url, self._fetch)
                if new_ids:
                    log.info("New changes from the channel: %s", ", ".join(new_ids))
            except Exception as exc:
                # A failed check is a result, not a crash: log it and try again next time.
                log.warning("Channel check failed (%s); will retry.", type(exc).__name__)
            self._stop.wait(self._check_seconds)
