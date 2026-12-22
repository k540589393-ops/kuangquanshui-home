import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))

import voice_channel


class TestRound45VoiceChannel(unittest.TestCase):
    def test_blocks_non_speakable_sources_thoughts_logs_chat_files_memories(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for forbidden in ("thought", "system_log", "notification", "qq_raw", "file_content", "memory_raw"):
                res = voice_channel.prepare_speech(
                    "内部测试文本",
                    source=forbidden,
                    data_dir=base,
                )
                self.assertFalse(res["ok"])
                self.assertFalse(res["spoke"])
                self.assertEqual(res["execution_status"], "rejected_non_speakable_source")

    def test_local_offline_wav_synthesis_and_lip_sync_envelope(self):
        caps = voice_channel.check_voice_capabilities()
        if not caps.get("local_tts_available"):
            self.skipTest("macOS local say/afconvert unavailable in this environment")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            res = voice_channel.prepare_speech(
                "你好呀，我在小屋里画画呢。",
                source="spoken_to_owner",
                audience="owner",
                data_dir=base,
            )
            self.assertTrue(res["ok"], res)
            self.assertTrue(res["spoke"])
            utt = res["utterance"]
            self.assertFalse(utt["cloud_sent"])
            self.assertEqual(utt["backend"], "macos_say_local")
            wav_p = Path(utt["wav_path"])
            self.assertTrue(wav_p.exists())
            self.assertGreater(wav_p.stat().st_size, 4000)
            lip = utt["lip_sync"]
            self.assertGreater(lip["duration_sec"], 0.5)
            self.assertGreater(lip["active_frames"], 5)

    def test_respects_silence_and_privacy_veil_without_breaking_silence(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            r_sil = voice_channel.prepare_speech(
                "不应该说出",
                source="spoken_to_owner",
                silent_active=True,
                data_dir=base,
            )
            self.assertFalse(r_sil["spoke"])
            self.assertEqual(r_sil["execution_status"], "silent_respected")

            r_veil = voice_channel.prepare_speech(
                "公开短句",
                source="spoken_public",
                audience="public",
                privacy_veil_active=True,
                data_dir=base,
            )
            self.assertFalse(r_veil["spoke"])
            self.assertEqual(r_veil["execution_status"], "blocked_by_privacy_veil")

    def test_ptt_interrupt_raw_audio_deletion_and_echo_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            st = voice_channel.load_voice_state(base)
            st["is_speaking"] = True
            voice_channel.save_voice_state(base, st)

            pr = voice_channel.ptt_press(base)
            self.assertTrue(pr["mic_open"])
            self.assertTrue(pr["interrupted_playback"])

            # Immediately releasing within 450ms echo guard must reject self-echo AND delete temp WAV!
            wav_tmp = base / "temp_rec.wav"
            wav_tmp.write_bytes(b"RIFF0000WAVEfmt ")
            rel_echo = voice_channel.ptt_release_or_cancel(
                base,
                audio_wav_path=wav_tmp,
                stt_callable=lambda _p: "不应被听成指令",
                now_ts=time.time(),
            )
            self.assertEqual(rel_echo["execution_status"], "rejected_self_echo")
            self.assertFalse(wav_tmp.exists())

            # After echo guard window, offline WAV transcribes cleanly and still deletes raw audio!
            wav_tmp2 = base / "temp_rec2.wav"
            wav_tmp2.write_bytes(b"RIFF0000WAVEfmt ")
            rel_ok = voice_channel.ptt_release_or_cancel(
                base,
                audio_wav_path=wav_tmp2,
                stt_callable=lambda _p: "你在哪儿忙呢",
                now_ts=time.time() + 2.0,
            )
            self.assertTrue(rel_ok["ok"])
            self.assertEqual(rel_ok["transcript"], "你在哪儿忙呢")
            self.assertTrue(rel_ok["raw_audio_deleted"])
            self.assertFalse(wav_tmp2.exists())


if __name__ == "__main__":
    unittest.main()
