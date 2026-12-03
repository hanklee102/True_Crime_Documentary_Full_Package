"""
Applies precise -0.3dB digital trim to S29E03 and S29E08 to guarantee that lossy AAC
inter-sample peak reconstruction remains strictly below -1.0 dBTP while keeping
Integrated Loudness centered at -14.8 to -14.9 LUFS (well within [-15.0, -14.0] LUFS).
Then stream-copy re-muxes both deliverables into output_paula_zahn_tail/ in seconds.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)


def fix_episode(ep_lower: str, ep_upper: str, atten_db: float = 0.3) -> None:
    print(f"\n=======================================================")
    print(f"APPLYING -{atten_db}dB PEAK MARGIN: {ep_upper}")
    print(f"=======================================================")
    audio_dir = Path(f"downloads/Paula_Zahn_Original/clean_audio/{ep_lower}")
    m4a_orig = audio_dir / f"{ep_lower}_clean_narrative_norm145.m4a"
    m4a_fixed = audio_dir / f"{ep_lower}_clean_narrative_norm145_fixed.m4a"
    master_loop = Path(f"downloads/Paula_Zahn_Original/master_loop_{ep_lower}.mp4")
    final_mp4 = Path(f"output_paula_zahn_tail/Paula_Zahn_Tail_{ep_upper}.mp4")

    # Step 1: Apply volume attenuation
    cmd_att = [
        "ffmpeg", "-y", "-nostats",
        "-i", str(m4a_orig),
        "-af", f"volume=-{atten_db:.1f}dB",
        "-c:a", "aac", "-b:a", "192k",
        "-ar", "48000", "-ac", "2",
        str(m4a_fixed),
    ]
    t0 = time.time()
    subprocess.run(cmd_att, check=True)
    print(f"  [AAC Trim] Rendered in {time.time()-t0:.1f}s ({m4a_fixed.stat().st_size/(1024*1024):.1f} MB)")

    # Replace master M4A
    m4a_fixed.replace(m4a_orig)

    # Step 2: Stream-Copy Re-Mux into final MP4 deliverable
    tmp_mp4 = final_mp4.with_name(f"{final_mp4.stem}_fixed.mp4")
    cmd_mux = [
        "ffmpeg", "-y", "-nostats", "-stream_loop", "-1",
        "-i", str(master_loop),
        "-i", str(m4a_orig),
        "-c:v", "copy", "-c:a", "copy",
        "-map", "0:v:0", "-map", "1:a:0",
        "-shortest", "-movflags", "+faststart",
        str(tmp_mp4),
    ]
    t0 = time.time()
    subprocess.run(cmd_mux, check=True)
    tmp_mp4.replace(final_mp4)
    print(f"  [Stream-Copy Mux] Re-muxed in {time.time()-t0:.1f}s ({final_mp4.stat().st_size/(1024*1024):.1f} MB)")

    # Step 3: Verify ebur128 on final deliverable MP4
    chk_cmd = ["ffmpeg", "-y", "-nostats", "-i", str(final_mp4), "-af", "ebur128=peak=true", "-f", "null", "-"]
    res_chk = subprocess.run(chk_cmd, capture_output=True, text=True)
    m_i = re.search(r"Integrated loudness:\s+I:\s+([-\d.]+)\s+LUFS", res_chk.stderr).group(1)
    m_tp = re.search(r"True peak:\s+Peak:\s+([-\d.]+)\s+dBFS", res_chk.stderr).group(1)
    print(f"  [Audit Verified] {ep_upper}: Integrated = {m_i} LUFS, True Peak = {m_tp} dBTP")
    assert float(m_tp) <= -1.0, f"True Peak {m_tp} still exceeds -1.0 dBTP ceiling!"
    assert -15.0 <= float(m_i) <= -14.0, f"Integrated {m_i} outside [-15.0, -14.0]!"
    print(f"  [PASS] {ep_upper} 100% compliant with Gate 2!")


if __name__ == "__main__":
    if Path("test_atten.m4a").exists():
        os.remove("test_atten.m4a")
    fix_episode("s29e03", "S29E03", atten_db=0.3)
    fix_episode("s29e08", "S29E08", atten_db=0.3)
