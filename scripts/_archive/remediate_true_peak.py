"""
Targeted True Peak Remediation Script for S29E03 and S29E08.
Applies alimiter=limit=-2.5dB safety headroom to ensure AAC inter-sample peak reconstruction
does not exceed -1.0 dBTP on the final deliverable MP4.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import time


import sys

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)


def remediate_episode(ep_lower: str, ep_upper: str) -> None:
    print(f"\n=======================================================")
    print(f"REMEDIATING TRUE PEAK: {ep_upper}")
    print(f"=======================================================")
    audio_dir = Path(f"downloads/Paula_Zahn_Original/clean_audio/{ep_lower}")
    unnorm_wav = audio_dir / f"{ep_lower}_clean_narrative.wav"
    norm_wav = audio_dir / f"{ep_lower}_clean_narrative_norm145.wav"
    norm_m4a = audio_dir / f"{ep_lower}_clean_narrative_norm145.m4a"
    master_loop = Path(f"downloads/Paula_Zahn_Original/master_loop_{ep_lower}.mp4")
    final_mp4 = Path(f"output_paula_zahn_tail/Paula_Zahn_Tail_{ep_upper}.mp4")

    # Pass 1 measurement
    meas_cmd = [
        "ffmpeg", "-y", "-nostats", "-i", str(unnorm_wav), "-vn",
        "-af", "loudnorm=I=-14.5:TP=-2.7:LRA=11:print_format=json",
        "-f", "null", "-"
    ]
    res_meas = subprocess.run(meas_cmd, capture_output=True, text=True)
    m = json.loads(re.search(r"\{[\s\S]*\"input_i\"[\s\S]*\}", res_meas.stderr).group(0))

    # Pass 2 with clean loudnorm targeting TP=-2.7 (no alimiter distortion)
    pass2_filter = (
        f"loudnorm=I=-14.5:TP=-2.7:LRA=11:"
        f"measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
        f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=false,"
        f"aformat=sample_rates=48000:channel_layouts=stereo"
    )
    cmd_wav = ["ffmpeg", "-y", "-nostats", "-i", str(unnorm_wav), "-af", pass2_filter, "-c:a", "pcm_s16le", str(norm_wav)]
    t0 = time.time()
    subprocess.run(cmd_wav, check=True)
    print(f"  [Pass 2 WAV] Rendered in {time.time()-t0:.1f}s")

    # Encode to AAC M4A
    cmd_m4a = ["ffmpeg", "-y", "-nostats", "-i", str(norm_wav), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(norm_m4a)]
    t0 = time.time()
    subprocess.run(cmd_m4a, check=True)
    print(f"  [Pass 2 M4A] Rendered in {time.time()-t0:.1f}s ({norm_m4a.stat().st_size/(1024*1024):.1f} MB)")

    # Re-mux MP4 deliverable
    tmp_mp4 = final_mp4.with_name(f"{final_mp4.stem}_tmp.mp4")
    cmd_mux = [
        "ffmpeg", "-y", "-nostats", "-stream_loop", "-1",
        "-i", str(master_loop),
        "-i", str(norm_m4a),
        "-c:v", "copy", "-c:a", "copy",
        "-map", "0:v:0", "-map", "1:a:0",
        "-shortest", "-movflags", "+faststart",
        str(tmp_mp4)
    ]
    t0 = time.time()
    subprocess.run(cmd_mux, check=True)
    tmp_mp4.replace(final_mp4)
    print(f"  [Stream-Copy Mux] Completed in {time.time()-t0:.1f}s ({final_mp4.stat().st_size/(1024*1024):.1f} MB)")

    # Verify ebur128 on final MP4
    chk_cmd = ["ffmpeg", "-y", "-nostats", "-i", str(final_mp4), "-af", "ebur128=peak=true", "-f", "null", "-"]
    res_chk = subprocess.run(chk_cmd, capture_output=True, text=True)
    m_i = re.search(r"Integrated loudness:\s+I:\s+([-\d\.]+)\s+LUFS", res_chk.stderr).group(1)
    m_tp = re.search(r"True peak:\s+Peak:\s+([-\d\.]+)\s+dBFS", res_chk.stderr).group(1)
    print(f"  [Audit Verified] {ep_upper}: Integrated = {m_i} LUFS, True Peak = {m_tp} dBTP")
    assert float(m_tp) <= -1.0, f"True Peak {m_tp} still exceeds -1.0 dBTP ceiling!"
    assert -15.0 <= float(m_i) <= -14.0, f"Integrated {m_i} outside [-15.0, -14.0]!"
    print(f"  [PASS] {ep_upper} True Peak strictly conforming!")


if __name__ == "__main__":
    remediate_episode("s29e03", "S29E03")
    remediate_episode("s29e08", "S29E08")
