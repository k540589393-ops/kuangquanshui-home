#!/usr/bin/env python3
"""《矿泉水的家》双向语音与口型同步通道 (Privacy-First Voice Channel)

原则：
  - 语音只朗读矿泉水明确决定说给对应听众的内容（source 必须为 spoken_to_owner 或 spoken_public）。
  - 思考记录、系统日志、通知、QQ 聊天原文、文件内容与记忆默认硬拒绝，绝不朗读。
  - 私密语音优先本地离线合成（macOS `/usr/bin/say` + `afconvert` 生成 PCM WAV，零云端数据流）；
    外部云端 TTS（如 edge-tts）显式标记 external_cloud_tts，未经允许绝不发送私密内容。
  - 合成失败保留文字，绝不让备用语音打破沉默或绕过隐私遮挡。
  - 主人按住说话（PTT）默认不开麦、松开/取消立即释放、默认不保存原始录音；
    内置防回声守卫（播放中及结束后 450ms 内拒绝把自己的声音听成主人指令）。
  - 从真实合成的 PCM WAV 采样计算 20Hz 口型包络，与动画嘴型开始、停顿和结束同步。
"""
from __future__ import annotations

import array
import datetime
import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
import time
import wave
from pathlib import Path

import audience_feed
from home_storage import atomic_write_json

SPEAKABLE_SOURCES = frozenset({"spoken_to_owner", "spoken_public"})
FORBIDDEN_SOURCES = frozenset({
    "thought", "inner_thought", "log", "system_log", "notification",
    "qq_raw", "chat_raw", "file_content", "memory_raw", "debug",
})
DEFAULT_LOCAL_VOICE = "Tingting"
FALLBACK_LOCAL_VOICES = ("Tingting", "Meijia", "Sandy (中文（中國大陸）)", "Flo (中文（中國大陸）)")
ECHO_GUARD_SECONDS = 0.45
LIP_SYNC_HZ = 20.0


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _voice_state_path(data_dir: Path) -> Path:
    return data_dir / "voice_state.json"


def load_voice_state(data_dir: Path) -> dict:
    p = _voice_state_path(data_dir)
    if not p.exists():
        return {
            "enabled": True,
            "is_speaking": False,
            "mic_open": False,
            "save_raw_audio": False,
            "last_spoke_ended_ts": 0.0,
            "queue": [],
            "active_utterance": {},
        }
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {"enabled": True, "is_speaking": False, "mic_open": False, "save_raw_audio": False, "queue": []}


def save_voice_state(data_dir: Path, st: dict) -> None:
    atomic_write_json(_voice_state_path(data_dir), st)


def check_voice_capabilities() -> dict:
    say_bin = shutil.which("say") or ""
    afconvert_bin = shutil.which("afconvert") or ""
    ffmpeg_bin = shutil.which("ffmpeg") or ""
    local_voices: list[str] = []
    if say_bin:
        try:
            r = subprocess.run([say_bin, "-v", "?"], capture_output=True, text=True, timeout=5)
            for ln in r.stdout.splitlines():
                if "zh_CN" in ln or "zh_TW" in ln or "Tingting" in ln or "Meijia" in ln:
                    vname = ln.split("zh_")[0].strip()
                    if vname:
                        local_voices.append(vname)
        except Exception:
            pass
    has_edge_tts = False
    has_faster_whisper = False
    try:
        __import__("edge_tts")
        has_edge_tts = True
    except Exception:
        pass
    try:
        __import__("faster_whisper")
        has_faster_whisper = True
    except Exception:
        pass
    selected_voice = ""
    for cand in FALLBACK_LOCAL_VOICES:
        if any(cand.lower() in v.lower() for v in local_voices):
            selected_voice = next(v for v in local_voices if cand.lower() in v.lower())
            break
    if not selected_voice and local_voices:
        selected_voice = local_voices[0]
    return {
        "local_tts_available": bool(say_bin and afconvert_bin and selected_voice),
        "local_tts_backend": "macos_say_local" if (say_bin and afconvert_bin) else "none",
        "selected_local_voice": selected_voice,
        "local_chinese_voices": local_voices[:8],
        "external_edge_tts_available": has_edge_tts,
        "local_stt_faster_whisper_available": has_faster_whisper,
        "ffmpeg_available": bool(ffmpeg_bin),
        "cloud_data_flow_for_private": "none (local offline synthesis only)",
    }


def extract_lip_sync_envelope(wav_path: Path, rate_hz: float = LIP_SYNC_HZ) -> dict:
    """Compute real 20Hz normalized RMS mouth-openness timeline [0.0..1.0] from PCM WAV."""
    with wave.open(str(wav_path), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    duration_sec = round(n_frames / float(max(framerate, 1)), 3)
    if sampwidth != 2 or n_frames == 0:
        return {"duration_sec": duration_sec, "rate_hz": rate_hz, "frames": []}

    samples = array.array("h")
    samples.frombytes(raw)
    if n_channels > 1:
        samples = samples[::n_channels]

    step = max(1, int(round(framerate / rate_hz)))
    rms_vals: list[float] = []
    for start in range(0, len(samples), step):
        chunk = samples[start : start + step]
        if not chunk:
            continue
        sq = sum(s * s for s in chunk) / float(len(chunk))
        rms_vals.append(math.sqrt(sq))

    peak = max(rms_vals) if rms_vals else 1.0
    peak = max(peak, 600.0)
    envelope = []
    for v in rms_vals:
        norm = min(1.0, v / peak)
        # Gate tiny silence noise floor to 0.0 so pauses close the mouth cleanly!
        envelope.append(0.0 if norm < 0.08 else round(norm, 3))
    return {
        "duration_sec": duration_sec,
        "rate_hz": rate_hz,
        "frame_count": len(envelope),
        "active_frames": sum(1 for x in envelope if x > 0.0),
        "silent_pause_frames": sum(1 for x in envelope if x == 0.0),
        "frames": envelope,
    }


def synthesize_local_wav(
    text: str,
    out_wav: Path,
    voice: str = "",
) -> dict:
    """Synthesize offline local PCM WAV via macOS `say` + `afconvert`. Never plays to speakers!"""
    say_bin = shutil.which("say")
    afconvert_bin = shutil.which("afconvert")
    if not say_bin or not afconvert_bin:
        return {"ok": False, "error": "local_macos_say_unavailable"}
    caps = check_voice_capabilities()
    chosen_voice = voice or caps.get("selected_local_voice", "")
    if not chosen_voice:
        return {"ok": False, "error": "no_chinese_local_voice_installed"}

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        aiff_path = Path(tmp) / "speech.aiff"
        try:
            r1 = subprocess.run(
                [say_bin, "-v", chosen_voice, "-o", str(aiff_path), text],
                capture_output=True, text=True, timeout=20,
            )
            if r1.returncode != 0 or not aiff_path.exists():
                return {"ok": False, "error": f"say_failed: {r1.stderr.strip()[:160]}"}
            r2 = subprocess.run(
                [afconvert_bin, "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(aiff_path), str(out_wav)],
                capture_output=True, text=True, timeout=15,
            )
            if r2.returncode != 0 or not out_wav.exists():
                return {"ok": False, "error": f"afconvert_failed: {r2.stderr.strip()[:160]}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    env = extract_lip_sync_envelope(out_wav)
    return {
        "ok": True,
        "backend": "macos_say_local",
        "cloud_sent": False,
        "voice": chosen_voice,
        "wav_path": str(out_wav),
        "size_bytes": out_wav.stat().st_size,
        "sha256": hashlib.sha256(out_wav.read_bytes()).hexdigest()[:16],
        "lip_sync": env,
    }


def synthesize_edge_tts_wav(
    text: str,
    out_wav: Path,
    voice: str = "zh-CN-XiaoyiNeural",
) -> dict:
    """Optional cloud TTS adapter (edge-tts -> ffmpeg 16kHz PCM WAV).
    Explicitly marked `cloud_sent: True`; never used for private speech unless caller opts in."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return {"ok": False, "error": "ffmpeg_unavailable"}
    try:
        import asyncio
        import edge_tts
    except Exception as exc:
        return {"ok": False, "error": f"edge_tts_unavailable: {exc}"}

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        mp3_path = Path(tmp) / "edge.mp3"
        try:
            async def _gen():
                comm = edge_tts.Communicate(text, voice)
                await comm.save(str(mp3_path))
            asyncio.run(_gen())
            if not mp3_path.exists() or mp3_path.stat().st_size == 0:
                return {"ok": False, "error": "edge_tts_empty_output"}
            r = subprocess.run(
                [ffmpeg_bin, "-y", "-i", str(mp3_path), "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(out_wav)],
                capture_output=True, text=True, timeout=20,
            )
            if r.returncode != 0 or not out_wav.exists():
                return {"ok": False, "error": f"ffmpeg_failed: {r.stderr.strip()[:160]}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    env = extract_lip_sync_envelope(out_wav)
    return {
        "ok": True,
        "backend": "external_cloud_edge_tts",
        "cloud_sent": True,
        "voice": voice,
        "wav_path": str(out_wav),
        "size_bytes": out_wav.stat().st_size,
        "sha256": hashlib.sha256(out_wav.read_bytes()).hexdigest()[:16],
        "lip_sync": env,
    }


def prepare_speech(
    text: str,
    *,
    source: str,
    audience: str = "owner",
    silent_active: bool = False,
    privacy_veil_active: bool | None = None,
    data_dir: Path,
    out_dir: Path | None = None,
    voice: str = "",
) -> dict:
    """Privacy-first speech synthesis gateway.
    - Blocks non-speakable sources (thoughts, logs, memories, files, raw chat).
    - Respects silence & privacy veil strictly (never breaks silence with fallback audio).
    - Synthesizes offline WAV + 20Hz lip-sync envelope without playing to speakers.
    """
    clean_text = str(text or "").strip()
    src = str(source or "").strip().lower()
    if src not in SPEAKABLE_SOURCES or src in FORBIDDEN_SOURCES:
        return {
            "ok": False,
            "spoke": False,
            "execution_status": "rejected_non_speakable_source",
            "error": f"Source {src!r} is not allowed for voice synthesis",
        }
    if not clean_text:
        return {"ok": False, "spoke": False, "execution_status": "empty_text"}

    st = load_voice_state(data_dir)
    if not st.get("enabled", True):
        return {"ok": True, "spoke": False, "execution_status": "voice_disabled_text_only", "text": clean_text}
    if silent_active:
        return {"ok": True, "spoke": False, "execution_status": "silent_respected", "text": ""}

    veil_on = privacy_veil_active
    if veil_on is None:
        veil_on = audience_feed.is_privacy_veil_active(data_dir)
    if veil_on and audience == "public":
        stop_and_clear_voice(data_dir, reason="privacy_veil_active")
        return {"ok": True, "spoke": False, "execution_status": "blocked_by_privacy_veil", "text": ""}

    target_dir = out_dir or (data_dir / "voice_cache")
    uid = hashlib.sha256(f"{time.time()}:{clean_text}".encode()).hexdigest()[:10]
    wav_path = target_dir / f"utt_{uid}.wav"
    syn = synthesize_local_wav(clean_text, wav_path, voice=voice)
    if not syn.get("ok"):
        # Synthesis failure preserves text cleanly without forcing fallback audio!
        return {
            "ok": False,
            "spoke": False,
            "execution_status": "tts_failed_text_preserved",
            "text": clean_text,
            "error": syn.get("error", ""),
        }

    utt = {
        "utterance_id": f"utt_{uid}",
        "timestamp": _now_iso(),
        "source": src,
        "audience": audience,
        "text": clean_text,
        "backend": syn["backend"],
        "cloud_sent": False,
        "voice": syn["voice"],
        "wav_path": syn["wav_path"],
        "sha256": syn["sha256"],
        "duration_sec": syn["lip_sync"]["duration_sec"],
        "lip_sync": syn["lip_sync"],
    }
    st["is_speaking"] = True
    st["active_utterance"] = {k: v for k, v in utt.items() if k != "lip_sync"}
    save_voice_state(data_dir, st)
    return {
        "ok": True,
        "spoke": True,
        "execution_status": "synthesized_ready",
        "utterance": utt,
    }


def mark_playback_finished(data_dir: Path) -> dict:
    st = load_voice_state(data_dir)
    st["is_speaking"] = False
    st["last_spoke_ended_ts"] = time.time()
    st["active_utterance"] = {}
    save_voice_state(data_dir, st)
    return {"ok": True, "is_speaking": False}


def stop_and_clear_voice(data_dir: Path, reason: str = "stopped") -> dict:
    """Immediately stop playback, clear queue, and record stop reason (e.g. privacy_veil or owner interrupt)."""
    st = load_voice_state(data_dir)
    st["is_speaking"] = False
    st["last_spoke_ended_ts"] = time.time()
    st["queue"] = []
    st["active_utterance"] = {}
    st["last_stop_reason"] = reason
    save_voice_state(data_dir, st)
    return {"ok": True, "stopped": True, "reason": reason}


def ptt_press(data_dir: Path) -> dict:
    """Push-to-Talk press: opens mic indicator, interrupts current playback cleanly."""
    st = load_voice_state(data_dir)
    was_speaking = bool(st.get("is_speaking", False))
    if was_speaking:
        st["is_speaking"] = False
        st["last_spoke_ended_ts"] = time.time()
        st["queue"] = []
        st["active_utterance"] = {}
    st["mic_open"] = True
    st["mic_opened_at"] = _now_iso()
    save_voice_state(data_dir, st)
    return {"ok": True, "mic_open": True, "interrupted_playback": was_speaking}


def ptt_release_or_cancel(
    data_dir: Path,
    *,
    cancelled: bool = False,
    audio_wav_path: Path | None = None,
    stt_callable=None,
    now_ts: float | None = None,
) -> dict:
    """Release or cancel Push-to-Talk: immediately closes mic, deletes temp recording by default,
    guards against self-echo, and optionally transcribes offline WAV via local STT."""
    st = load_voice_state(data_dir)
    st["mic_open"] = False
    save_voice_state(data_dir, st)

    save_raw = bool(st.get("save_raw_audio", False))
    if cancelled:
        if audio_wav_path and not save_raw:
            audio_wav_path.unlink(missing_ok=True)
        return {"ok": True, "mic_open": False, "execution_status": "ptt_cancelled", "transcript": ""}

    t_now = now_ts if now_ts is not None else time.time()
    last_end = float(st.get("last_spoke_ended_ts", 0.0))
    if st.get("is_speaking") or (last_end > 0.0 and (t_now - last_end) < ECHO_GUARD_SECONDS):
        if audio_wav_path and not save_raw:
            audio_wav_path.unlink(missing_ok=True)
        return {
            "ok": False,
            "mic_open": False,
            "execution_status": "rejected_self_echo",
            "transcript": "",
            "error": "Ignored audio within self-echo guard window",
        }

    transcript = ""
    stt_status = "no_audio"
    try:
        if audio_wav_path and audio_wav_path.exists():
            if stt_callable is not None:
                transcript = str(stt_callable(audio_wav_path) or "").strip()
                stt_status = "transcribed" if transcript else "empty_transcript"
            else:
                caps = check_voice_capabilities()
                if not caps.get("local_stt_faster_whisper_available"):
                    stt_status = "stt_backend_unavailable"
                else:
                    from faster_whisper import WhisperModel
                    model = WhisperModel("tiny", device="cpu", compute_type="int8")
                    segs, _ = model.transcribe(str(audio_wav_path), language="zh")
                    transcript = "".join(s.text for s in segs).strip()
                    stt_status = "transcribed" if transcript else "empty_transcript"
    finally:
        if audio_wav_path and not save_raw:
            audio_wav_path.unlink(missing_ok=True)

    return {
        "ok": stt_status in ("transcribed", "empty_transcript"),
        "mic_open": False,
        "execution_status": stt_status,
        "transcript": transcript,
        "raw_audio_deleted": bool(audio_wav_path and not save_raw),
    }
