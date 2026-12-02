"""
tts_processor.py — Vocab1337
Module xử lý Text-to-Speech bằng Edge-TTS (Microsoft Azure Neural Voice).
Tích hợp Smart Caching và Native Windows MCI Audio Player (không giật lag, không block UI).
"""

import os
import ctypes
import hashlib
import asyncio
import threading
import subprocess
import tempfile
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from logger import get_logger

logger = get_logger("tts")

try:
    import edge_tts
    EDGE_TTS_AVAILABLE = True
except ImportError as _e:
    EDGE_TTS_AVAILABLE = False
    logger.warning("Không thể import edge_tts: %s", _e)

from app_paths import get_app_dir

# Thư mục cache âm thanh
CACHE_DIR = str(get_app_dir() / "cache" / "audio")
_cache_lock = threading.Lock()
_cache_generation = 0
_downloads = {}
_prefetch_workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="TTS-Prefetch")


class _CacheCleared(Exception):
    pass

# Danh sách giọng đọc đề xuất (ưu tiên chuẩn Anh - Anh / British English)
AVAILABLE_VOICES = [
    ("en-GB-SoniaNeural", "Sonia (Nữ - Anh, Chuẩn British RP thanh lịch — Khuyên dùng)"),
    ("en-GB-LibbyNeural", "Libby (Nữ - Anh, Chuẩn British tự nhiên, rất rõ chữ)"),
    ("en-GB-RyanNeural", "Ryan (Nam - Anh, Chuẩn British RP trầm ấm & truyền cảm)"),
    ("en-GB-ThomasNeural", "Thomas (Nam - Anh, Rõ ràng & Dứt khoát)"),
    ("en-GB-MaisieNeural", "Maisie (Nữ - Anh, Trẻ trung & Tự nhiên)"),
    ("en-US-JennyNeural", "Jenny (Nữ - Mỹ, Tự nhiên & Rõ chữ)"),
    ("en-US-GuyNeural", "Guy (Nam - Mỹ, Trầm ấm & Truyền cảm)"),
    ("en-US-AriaNeural", "Aria (Nữ - Mỹ, Biểu cảm & Sống động)"),
]

DEFAULT_VOICE = "en-GB-SoniaNeural"
DEFAULT_RATE = "+0%"

# MCI Native Audio Player
_mci = ctypes.windll.winmm.mciSendStringW if hasattr(ctypes, "windll") else None
_audio_lock = threading.RLock()
_alias_counter = 0
_native_request = 0
_sapi_process = None


def _get_next_alias() -> str:
    global _alias_counter
    _alias_counter = (_alias_counter + 1) % 1000
    return f"v1337_tts_{_alias_counter}"


_current_alias = None


def _stop_native_playback():
    global _sapi_process, _current_alias
    if _sapi_process is not None:
        try:
            _sapi_process.terminate()
        except OSError:
            pass
        _sapi_process = None
    if _mci and _current_alias:
        _mci(f"stop {_current_alias}", None, 0, 0)
        _mci(f"close {_current_alias}", None, 0, 0)
        _current_alias = None


def stop_audio():
    """Dừng phát và vô hiệu hóa các yêu cầu phát cục bộ đang chờ."""
    global _native_request
    with _audio_lock:
        _native_request += 1
        _stop_native_playback()
        return _native_request


def _get_short_path(path: str) -> str:
    if hasattr(ctypes, "windll") and hasattr(ctypes.windll, "kernel32"):
        try:
            buf = ctypes.create_unicode_buffer(512)
            if ctypes.windll.kernel32.GetShortPathNameW(path, buf, 512):
                return buf.value
        except Exception:
            pass
    return path


def play_audio_file(file_path: str):
    """Phát file mp3 bằng Windows MCI Native không cần tiến trình ngoài."""
    global _current_alias
    if not os.path.exists(file_path) or os.path.getsize(file_path) == 0:
        logger.warning("Không thể phát âm thanh: tệp không tồn tại hoặc rỗng: %s", file_path)
        return False

    if not _mci:
        logger.warning("Windows MCI không khả dụng trên hệ thống này")
        return False

    with _audio_lock:
        _stop_native_playback()
        alias = _get_next_alias()
        abs_path = os.path.abspath(file_path)
        short_path = _get_short_path(abs_path)
        open_cmd = f'open "{short_path}" type mpegvideo alias {alias}'
        res = _mci(open_cmd, None, 0, 0)
        if res == 0:
            _current_alias = alias
            logger.debug("MCI mở thành công alias '%s'. Đang phát: %s", _current_alias, abs_path)
            if _mci(f"play {_current_alias}", None, 0, 0) == 0:
                return True
            _stop_native_playback()
            return False
        else:
            err_buf = ctypes.create_unicode_buffer(256)
            if hasattr(ctypes, "windll") and hasattr(ctypes.windll, "winmm") and hasattr(ctypes.windll.winmm, "mciGetErrorStringW"):
                ctypes.windll.winmm.mciGetErrorStringW(res, err_buf, 256)
                logger.error("Lỗi lệnh MCI open (mã %d): %s (file: %s)", res, err_buf.value, file_path)
            else:
                logger.error("Lỗi lệnh MCI open (mã %d) khi mở tệp: %s", res, file_path)


def get_cache_path(text: str, voice: str, rate: str) -> str:
    """Tạo đường dẫn file cache theo md5 hash của (voice, rate, text)."""
    norm_text = text.strip()
    raw_key = f"{voice}|{rate}|{norm_text}".encode("utf-8")
    hash_name = hashlib.md5(raw_key).hexdigest()
    return os.path.join(CACHE_DIR, f"{hash_name}.mp3")


async def _download_edge_tts(text: str, output_path: str, voice: str, rate: str):
    """Gọi Edge-TTS để tạo file mp3 chất lượng cao."""
    communicate = edge_tts.Communicate(text, voice, rate=rate, connect_timeout=5, receive_timeout=10)
    await communicate.save(output_path)


def _sapi_fallback(text: str, request: int) -> bool:
    """Fallback an toàn bằng SAPI nếu hoàn toàn không có mạng và file chưa cache."""
    if os.name != "nt":
        return False
    global _sapi_process
    process = None
    try:
        env = os.environ.copy()
        env["VOCAB1337_SAPI_TEXT"] = text
        ps_cmd = "(New-Object -ComObject SAPI.SpVoice).Speak($env:VOCAB1337_SAPI_TEXT)"
        with _audio_lock:
            if request != _native_request:
                return False
            process = _sapi_process = subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000, env=env,
            )
        return process.wait(timeout=10) == 0
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        return False
    except Exception as e:
        logger.error("Lỗi SAPI SpVoice fallback: %s", e, exc_info=True)
        return False
    finally:
        with _audio_lock:
            if _sapi_process is process:
                _sapi_process = None


def _audio_file_ready(path):
    try:
        return os.path.isfile(path) and os.path.getsize(path) > 100
    except FileNotFoundError:
        return False


def _get_or_download_audio(text, voice, rate, generation):
    path = get_cache_path(text, voice, rate)
    key = (generation, path)
    with _cache_lock:
        if generation != _cache_generation:
            raise _CacheCleared()
        if _audio_file_ready(path):
            return path
        pending = _downloads.get(key)
        if pending is None:
            download = _downloads[key] = Future()

    if pending is not None:
        return pending.result()

    try:
        if not EDGE_TTS_AVAILABLE:
            raise RuntimeError("Chưa cài edge-tts để tạo âm thanh.")
        os.makedirs(CACHE_DIR, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=CACHE_DIR, prefix=".tts-", suffix=".tmp", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            asyncio.run(_download_edge_tts(text, tmp_path, voice, rate))
            if not _audio_file_ready(tmp_path):
                raise RuntimeError("Dịch vụ đọc văn bản trả về âm thanh rỗng.")
            with _cache_lock:
                if generation != _cache_generation:
                    raise _CacheCleared()
                os.replace(tmp_path, path)
        finally:
            Path(tmp_path).unlink(missing_ok=True)
    except Exception as exc:
        download.set_exception(exc)
        raise
    else:
        download.set_result(path)
        return path
    finally:
        with _cache_lock:
            _downloads.pop(key, None)


def prefetch(words, voice=DEFAULT_VOICE, rate=DEFAULT_RATE):
    """Tải trước âm thanh cho các thẻ kế tiếp với tối đa hai tác vụ nền."""
    with _cache_lock:
        generation = _cache_generation
    return [
        _prefetch_workers.submit(_get_or_download_audio, word, voice, rate, generation)
        for word in words if word and word.strip()
    ]


def clear_audio_cache() -> tuple[int, int]:
    """Xóa bản âm thanh trên đĩa và ngăn tác vụ cũ ghi lại bộ đệm."""
    global _cache_generation
    removed = failed = 0
    stop_audio()
    with _cache_lock:
        _cache_generation += 1
        for pattern in ("*.mp3", "*.mp3.tmp_*"):
            for path in Path(CACHE_DIR).glob(pattern):
                try:
                    path.unlink()
                    removed += 1
                except FileNotFoundError:
                    pass
                except OSError:
                    failed += 1
    return removed, failed


def speak(text: str, voice: str = None, rate: str = None, on_error: callable = None, on_audio_ready: callable = None):
    """
    Phát âm thanh text trong background thread (không block UI).
    Tự động kiểm tra cache, nếu chưa có sẽ tải về qua Edge-TTS rồi phát ngay.
    """
    if not text or not text.strip():
        return

    clean_text = text.strip()
    act_voice = voice or DEFAULT_VOICE
    act_rate = rate or DEFAULT_RATE
    request = stop_audio() if on_audio_ready is None else None
    with _cache_lock:
        generation = _cache_generation

    def _worker():
        try:
            target_file = _get_or_download_audio(clean_text, act_voice, act_rate, generation)
            if on_audio_ready:
                on_audio_ready(target_file)
            else:
                with _audio_lock:
                    if request == _native_request and not play_audio_file(target_file):
                        raise RuntimeError("Không có trình phát âm thanh khả dụng.")
        except _CacheCleared:
            pass
        except Exception as exc:
            if request is not None and (request != _native_request or _sapi_fallback(clean_text, request)):
                return
            if request is None or request == _native_request:
                logger.warning("Không thể đọc văn bản: %s", exc)
            if on_error and (request is None or request == _native_request):
                on_error(exc)

    threading.Thread(target=_worker, daemon=True, name="TTS-Worker").start()
