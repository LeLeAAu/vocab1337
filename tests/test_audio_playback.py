import asyncio
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import tts_processor as tts
from components.audio_player import PageAudioPlayer


class AudioPlaybackTests(unittest.TestCase):
    def test_cache_distinguishes_spoken_text_case(self):
        path = tts.get_cache_path("Polish", tts.DEFAULT_VOICE, tts.DEFAULT_RATE)
        self.assertNotEqual(path, tts.get_cache_path("polish", tts.DEFAULT_VOICE, tts.DEFAULT_RATE))
        self.assertEqual(path, tts.get_cache_path(" Polish ", tts.DEFAULT_VOICE, tts.DEFAULT_RATE))

    def test_windows_fallback_passes_spoken_text_as_data(self):
        text = "‘We’re ready,’ she said."
        with patch.object(tts.os, "name", "nt"), patch.object(tts.subprocess, "Popen") as popen:
            popen.return_value.wait.return_value = 0
            self.assertTrue(tts._sapi_fallback(text, tts._native_request))
        self.assertNotIn(text, popen.call_args.args[0][-1])
        self.assertEqual(popen.call_args.kwargs["env"]["VOCAB1337_SAPI_TEXT"], text)

    def test_browser_receives_cached_audio_without_native_player(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(tts, 'CACHE_DIR', folder), patch.object(tts.threading, 'Thread') as thread, patch.object(tts, 'play_audio_file') as native:
            path = Path(tts.get_cache_path('hello', tts.DEFAULT_VOICE, tts.DEFAULT_RATE))
            path.write_bytes(b'audio' * 30)
            ready, error = Mock(), Mock()
            tts.speak('hello', on_audio_ready=ready, on_error=error)
            thread.call_args.kwargs['target']()
            ready.assert_called_once_with(str(path))
            error.assert_not_called()
            native.assert_not_called()

    def test_download_failure_reports_error_without_windows_fallback_for_web(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(tts, 'CACHE_DIR', folder), patch.object(tts, 'EDGE_TTS_AVAILABLE', False), patch.object(tts.threading, 'Thread') as thread, patch.object(tts, '_sapi_fallback') as sapi:
            ready, error = Mock(), Mock()
            tts.speak('hello', on_audio_ready=ready, on_error=error)
            thread.call_args.kwargs['target']()
            error.assert_called_once()
            ready.assert_not_called()
            sapi.assert_not_called()

    def test_old_download_cannot_replace_new_audio(self):
        page = Mock()
        player = PageAudioPlayer(page)
        with patch.object(tts, 'speak') as speak:
            player.speak('old', 'voice', '+0%', Mock())
            old = speak.call_args.kwargs
            player.speak('new', 'voice', '+0%', Mock())
            new = speak.call_args.kwargs
            old['on_audio_ready']('/old.mp3')
            old['on_error'](RuntimeError('old error'))
            page.run_task.assert_not_called()
            new['on_audio_ready']('/new.mp3')
            page.run_task.assert_called_once()

    def test_client_audio_receives_bytes_and_plays_on_loaded(self):
        page = Mock()
        player = PageAudioPlayer(page)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'clip.mp3'
            path.write_bytes(b'clip bytes')
            asyncio.run(player._play(path, 0))
            page.update.assert_called_once()
        self.assertEqual(player.audio.src, b'clip bytes')
        with patch.object(player.audio, 'play', new_callable=AsyncMock) as play:
            asyncio.run(player._loaded(SimpleNamespace(control=player.audio)))
            play.assert_awaited_once()

    def test_repeated_clip_plays_again_without_waiting_for_another_loaded_event(self):
        page = Mock()
        player = PageAudioPlayer(page)
        player.audio = Mock(src=b'clip bytes', play=AsyncMock())
        player._loaded_audio = player.audio
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'clip.mp3'
            path.write_bytes(b'clip bytes')
            asyncio.run(player._play(path, 0))
        player.audio.play.assert_awaited_once()

    def test_native_playback_failure_is_reported(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(tts, 'CACHE_DIR', folder), patch.object(tts.threading, 'Thread') as thread, patch.object(tts, 'play_audio_file', return_value=False), patch.object(tts, '_sapi_fallback', return_value=False):
            Path(tts.get_cache_path('hello', tts.DEFAULT_VOICE, tts.DEFAULT_RATE)).write_bytes(b'audio' * 30)
            error = Mock()
            tts.speak('hello', on_error=error)
            thread.call_args.kwargs['target']()
            error.assert_called_once()

    def test_new_native_request_prevents_older_audio_from_playing(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(tts, 'CACHE_DIR', folder), patch.object(tts.threading, 'Thread') as thread, patch.object(tts, 'play_audio_file', return_value=True) as play:
            old_path = Path(tts.get_cache_path('old', tts.DEFAULT_VOICE, tts.DEFAULT_RATE))
            new_path = Path(tts.get_cache_path('new', tts.DEFAULT_VOICE, tts.DEFAULT_RATE))
            for path in (old_path, new_path):
                path.write_bytes(b'audio' * 30)
            tts.speak('old')
            old_worker = thread.call_args.kwargs['target']
            tts.speak('new')
            thread.call_args.kwargs['target']()
            old_worker()
        play.assert_called_once_with(str(new_path))

    def test_stop_suppresses_pending_load_and_stale_card_click(self):
        player = PageAudioPlayer(Mock())
        with patch.object(tts, 'prefetch', return_value=[]), patch.object(tts, 'speak') as speak:
            card = player.begin_card([], 'voice', '+0%')
            player.speak('old', 'voice', '+0%', Mock(), card=card)
            ready = speak.call_args.kwargs['on_audio_ready']
            player.stop()
            player.speak('old', 'voice', '+0%', Mock(), card=card)
            ready('/old.mp3')
            player.page.run_task.assert_not_called()
            speak.assert_called_once()

    def test_loaded_event_cannot_start_audio_after_stop(self):
        player = PageAudioPlayer(Mock())
        player.audio = Mock(play=AsyncMock())
        player._audio_request = 0
        player.stop()
        asyncio.run(player._loaded(SimpleNamespace(control=player.audio)))
        player.audio.play.assert_not_awaited()

    def test_prefetch_persists_audio_and_playback_reuses_the_file(self):
        async def save(_, path, *args):
            Path(path).write_bytes(b'audio' * 30)

        ready = threading.Event()
        with tempfile.TemporaryDirectory() as folder, patch.object(tts, 'CACHE_DIR', folder), patch.object(tts, 'EDGE_TTS_AVAILABLE', True), patch.object(tts, '_download_edge_tts', side_effect=save) as download:
            (future,) = tts.prefetch(['hello'])
            path = future.result(timeout=3)
            self.assertEqual(Path(path).parent, Path(folder))
            self.assertEqual(Path(path).read_bytes(), b'audio' * 30)
            tts.speak('hello', on_audio_ready=lambda _: ready.set())
            self.assertTrue(ready.wait(timeout=3))
            download.assert_awaited_once()

    def test_clearing_cache_drops_an_inflight_download(self):
        started, finish = threading.Event(), threading.Event()

        async def save(_, path, *args):
            started.set()
            finish.wait(timeout=3)
            Path(path).write_bytes(b'audio' * 30)

        with tempfile.TemporaryDirectory() as folder, patch.object(tts, 'CACHE_DIR', folder), patch.object(tts, 'EDGE_TTS_AVAILABLE', True), patch.object(tts, '_download_edge_tts', side_effect=save):
            (future,) = tts.prefetch(['hello'])
            try:
                self.assertTrue(started.wait(timeout=3))
                (Path(folder) / 'cached.mp3').write_bytes(b'audio' * 30)
                (Path(folder) / 'keep.txt').touch()
                self.assertEqual(tts.clear_audio_cache(), (1, 0))
            finally:
                finish.set()
            with self.assertRaises(tts._CacheCleared):
                future.result(timeout=3)
            self.assertEqual([f.name for f in Path(folder).iterdir()], ['keep.txt'])


if __name__ == '__main__':
    unittest.main()
