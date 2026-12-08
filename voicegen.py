#!/usr/bin/env python3
"""VOICEVOX 남녀 음원 생성기.

사용법: python3 voicegen.py bucket.json dist/audio
bucket.json = {"<audio_id>": "<읽을 텍스트>", ...}
dist/audio/f/<id>.mp3 (여성: 冥鳴ひまり), dist/audio/m/<id>.mp3 (남성: 玄野武宏) 를 만든다.
이미 있는 파일은 건너뛰므로 중간에 멈춰도 다시 실행하면 이어서 만든다.
"""
import json
import os
import subprocess
import sys
import time

VOICES = {"f": 14, "m": 11}         # 冥鳴ひまり ノーマル / 玄野武宏 ノーマル
MODELS = ["1.vvm", "4.vvm"]        # 14 → 1.vvm, 11 → 4.vvm
SPEED = 0.95
VV = os.environ.get("VOICEVOX_DIR", "/tmp/vv/")


def main(bucket_path, out_dir, only=None):
    from voicevox_core.blocking import Onnxruntime, OpenJtalk, Synthesizer, VoiceModelFile
    import pyopenjtalk
    ort = Onnxruntime.load_once(filename=VV + "voicevox_onnxruntime-linux-x64-1.17.3/lib/libvoicevox_onnxruntime.so")
    oj = OpenJtalk(os.path.join(os.path.dirname(pyopenjtalk.__file__), "open_jtalk_dic_utf_8-1.11"))
    syn = Synthesizer(ort, oj, cpu_num_threads=os.cpu_count() or 2)
    for m in MODELS:
        with VoiceModelFile.open(VV + m) as f:
            syn.load_voice_model(f)
    bucket = json.load(open(bucket_path, encoding="utf-8"))
    failed = {}
    voices = [only] if only else list(VOICES)
    for v in voices:
        os.makedirs(os.path.join(out_dir, v), exist_ok=True)
    todo = [(k, t, v) for v in voices for k, t in sorted(bucket.items())
            if not os.path.exists(os.path.join(out_dir, v, k + ".mp3"))]
    print(f"VOICEVOX: 만들 음원 {len(todo)}개", flush=True)
    t0 = time.time()
    for i, (k, t, v) in enumerate(todo):
        try:
            q = syn.create_audio_query(t, VOICES[v])
            q.speed_scale = SPEED
            q.pre_phoneme_length = 0.08
            q.post_phoneme_length = 0.12
            wav = syn.synthesis(q, VOICES[v])
        except Exception as e:  # noqa
            failed[f"{v}/{k}"] = f"{t}: {e}"
            continue
        out = os.path.join(out_dir, v, k + ".mp3")
        tmp = out + ".part"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "wav", "-i", "pipe:0",
                        "-ac", "1", "-ar", "24000", "-af", "loudnorm=I=-18:TP=-2",
                        "-c:a", "libmp3lame", "-b:a", "48k", "-f", "mp3", tmp],
                       input=wav, check=True)
        os.replace(tmp, out)
        if i % 200 == 0:
            el = time.time() - t0
            print(f"  {i}/{len(todo)}  {el/60:.1f}분 경과", flush=True)
    if failed:
        json.dump(failed, open(os.path.join(out_dir, "failed.json"), "w"), ensure_ascii=False, indent=0)
        print("실패:", len(failed), flush=True)
    print("완료", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
