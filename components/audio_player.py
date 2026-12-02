"""Per-page playback: audio is played on the user's client, including web."""
import os
import threading
from pathlib import Path

import flet_audio as fa
import tts_processor


class PageAudioPlayer:
    def __init__(self, page):
        self.page = page
        # Flet requires a nonempty source when mounting an Audio service.
        self.audio = None
        self._lock = threading.Lock()
        self._request = 0
        self._audio_request = None
        self._pause_requested_for = None
        self._loaded_audio = None
        self._on_error = None
        self._card = 0
        self._prefetch = []
        self._native = os.name == "nt" and not page.web

    async def _loaded(self, event):
        audio = event.control
        if audio is not self.audio:
            return
        self._loaded_audio = audio
        request = self._audio_request
        if request == self._request:
            try:
                await audio.play()
            except Exception as exc:
                self._report_error(request, exc)

    async def _pause_previous(self, request):
        if self.audio is not None and self.audio is self._loaded_audio and request == self._audio_request:
            try:
                await self.audio.pause()
            except RuntimeError:
                pass  # The client may already have disposed of the audio service.

    async def _play(self, path, request):
        if request != self._request:
            return
        try:
            source = Path(path).read_bytes()
            if request != self._request:
                return
            self._audio_request = request
            if self.audio is not None and self.audio.src == source:
                if self.audio is self._loaded_audio:
                    await self.audio.play()
                return
            if self.audio is not None:
                self.page.services.remove(self.audio)
            self.audio = fa.Audio(src=source, release_mode=fa.ReleaseMode.STOP, on_loaded=self._loaded)
            self._loaded_audio = None
            self.page.services.append(self.audio)
            self.page.update()
        except Exception as exc:
            self._report_error(request, exc)

    def _report_error(self, request, error):
        on_error = self._on_error
        if request == self._request and on_error:
            on_error(error)

    def _stop_locked(self):
        self._request += 1
        if self._native:
            tts_processor.stop_audio()
        elif self._audio_request != self._pause_requested_for:
            self._pause_requested_for = self._audio_request
            self.page.run_task(self._pause_previous, self._audio_request)

    def _cancel_prefetch(self):
        for future in self._prefetch:
            future.cancel()
        self._prefetch = []

    def stop(self):
        with self._lock:
            self._card += 1
            self._stop_locked()
            self._cancel_prefetch()

    def begin_card(self, upcoming, voice, rate):
        with self._lock:
            self._card += 1
            self._stop_locked()
            self._cancel_prefetch()
            self._prefetch = tts_processor.prefetch(upcoming, voice, rate)
            return self._card

    def speak(self, text, voice, rate, on_error, card=None):
        if not text or not text.strip():
            return
        with self._lock:
            if card is not None and card != self._card:
                return
            if self._native:
                self._request += 1
            else:
                self._stop_locked()
            request = self._request
            self._on_error = on_error

            def ready(path):
                if request == self._request:
                    self.page.run_task(self._play, path, request)

            tts_processor.speak(
                text, voice=voice, rate=rate,
                on_audio_ready=None if self._native else ready,
                on_error=lambda error: self._report_error(request, error),
            )
