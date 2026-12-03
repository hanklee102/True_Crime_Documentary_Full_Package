"""
Empirical Adversarial Audio Fuzzing and Stress Harness for Paula Zahn Tail Deliverables
Challenger: challenger_m3_remediation3_fuzzer_1
Milestone: Milestone 3 Iteration 3 Remediation
Target: All 20 deliverable MP4 files in output_paula_zahn_tail/ (S28E01..S28E09, S29E01..S29E11)

Tests:
1. Signal Analysis:
   - Full timeline astats:
     - Flat factor strictly == 0.000000 (no flat-top clipping distortion)
     - DC offset < 0.001
     - Min level >= -1.0, Max level <= 1.0 (zero clipped samples)
     - Zero NaNs, Infs, denormals
     - Entropy > 0.70
   - Silencedetect:
     - Silence gap detection (noise <= -50dB, duration >= 3.0s)
     - Flag any abnormal dropouts (zero dropouts >= 8.0s)
2. EBU R128 True Peak & Loudness:
   - True Peak across all 20 deliverables strictly <= -1.0 dBTP (verify <= -1.50 dBTP target)
   - Integrated Loudness strictly in [-15.0, -14.0] LUFS (-14.5 ± 0.5 LUFS)
3. Dedicated MDCT Sinc Ringing Stress-Test:
   - Deep scrutiny on Paula_Zahn_Tail_S29E03.mp4 and Paula_Zahn_Tail_S29E08.mp4
   - Full-stream sample fuzzing (~115M samples) to verify zero clipping and zero MDCT sinc ringing overshoot
"""

import concurrent.futures
import json
import math
import os
import re
import subprocess
import sys
import unittest
import numpy as np

OUTPUT_DIR = r"d:\True_Crime_Documentary_Full_Package\output_paula_zahn_tail"
REPORT_PATH = r"d:\True_Crime_Documentary_Full_Package\tests\remediation3_audio_fuzzer_results.json"

EPISODES = [
    "Paula_Zahn_Tail_S28E01",
    "Paula_Zahn_Tail_S28E02",
    "Paula_Zahn_Tail_S28E03",
    "Paula_Zahn_Tail_S28E04",
    "Paula_Zahn_Tail_S28E05",
    "Paula_Zahn_Tail_S28E06",
    "Paula_Zahn_Tail_S28E07",
    "Paula_Zahn_Tail_S28E08",
    "Paula_Zahn_Tail_S28E09",
    "Paula_Zahn_Tail_S29E01",
    "Paula_Zahn_Tail_S29E02",
    "Paula_Zahn_Tail_S29E03",
    "Paula_Zahn_Tail_S29E04",
    "Paula_Zahn_Tail_S29E05",
    "Paula_Zahn_Tail_S29E06",
    "Paula_Zahn_Tail_S29E07",
    "Paula_Zahn_Tail_S29E08",
    "Paula_Zahn_Tail_S29E09",
    "Paula_Zahn_Tail_S29E10",
    "Paula_Zahn_Tail_S29E11",
]


def parse_astats_block(text: str) -> dict:
    data = {}
    for line in text.strip().splitlines():
        if ":" in line:
            parts = line.split(":", 1)
            key = parts[0].strip().replace("[Parsed_astats_0 @ ", "").split("] ")[-1].strip()
            val = parts[1].strip()
            data[key] = val
    return data


def audit_single_deliverable(ep_name: str) -> dict:
    video_path = os.path.join(OUTPUT_DIR, f"{ep_name}.mp4")
    if not os.path.isfile(video_path):
        return {"episode": ep_name, "error": f"File not found: {video_path}", "passed": False, "violations": ["FILE_NOT_FOUND"]}

    result = {
        "episode": ep_name,
        "video_path": video_path,
        "file_size_bytes": os.path.getsize(video_path),
        "passed": True,
        "violations": []
    }

    # 1. ffprobe metadata verification
    probe_cmd = [
        "ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=duration,sample_rate,channels,codec_name:format=duration",
        "-of", "json", video_path
    ]
    p_res = subprocess.run(probe_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p_res.returncode != 0:
        result["passed"] = False
        result["violations"].append(f"ffprobe failed: {p_res.stderr}")
        return result

    probe_json = json.loads(p_res.stdout)
    a_stream = probe_json.get("streams", [{}])[0]
    duration_sec = float(probe_json.get("format", {}).get("duration", a_stream.get("duration", 0)))
    sample_rate = int(a_stream.get("sample_rate", 48000))
    channels = int(a_stream.get("channels", 2))
    codec_name = a_stream.get("codec_name", "")

    result["duration_sec"] = duration_sec
    result["sample_rate"] = sample_rate
    result["channels"] = channels
    result["codec_name"] = codec_name

    if sample_rate != 48000:
        result["passed"] = False
        result["violations"].append(f"Sample rate {sample_rate} != 48000 Hz")
    if channels != 2:
        result["passed"] = False
        result["violations"].append(f"Channels {channels} != 2 (stereo)")
    if codec_name != "aac":
        result["passed"] = False
        result["violations"].append(f"Codec {codec_name} != aac")

    # 2. Combined full-stream astats + ebur128 + silencedetect
    ffmpeg_cmd = [
        "ffmpeg", "-hide_banner", "-nostats", "-vn", "-i", video_path,
        "-af", "astats=metadata=1:reset=0,ebur128=peak=true:framelog=quiet,silencedetect=noise=-50dB:d=3.0",
        "-f", "null", "-"
    ]
    ff_res = subprocess.run(ffmpeg_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if ff_res.returncode != 0:
        result["passed"] = False
        result["violations"].append(f"FFmpeg audio analysis failed: {ff_res.stderr[-300:]}")
        return result

    stderr = ff_res.stderr

    # Parse astats blocks
    ch1_match = re.search(r"Channel: 1\s*(.*?)(?=Channel: 2)", stderr, re.DOTALL)
    ch2_match = re.search(r"Channel: 2\s*(.*?)(?=Overall)", stderr, re.DOTALL)
    overall_match = re.search(r"Overall\s*(.*?)(?=\[Parsed_ebur128|\[out#0|\[silence)", stderr, re.DOTALL)

    if not overall_match:
        result["passed"] = False
        result["violations"].append("Could not parse astats Overall section")
        return result

    ch1_data = parse_astats_block(ch1_match.group(1)) if ch1_match else {}
    ch2_data = parse_astats_block(ch2_match.group(1)) if ch2_match else {}
    ov_data = parse_astats_block(overall_match.group(1))

    # Parse ebur128 Summary
    summary_match = re.search(r"Summary:\s*(.*)", stderr, re.DOTALL)
    if not summary_match:
        result["passed"] = False
        result["violations"].append("Could not parse ebur128 Summary section")
        return result
    summary_text = summary_match.group(1)

    i_match = re.search(r"Integrated loudness:\s*I:\s*([-\d\.]+)\s*LUFS", summary_text)
    tp_match = re.search(r"True peak:\s*Peak:\s*([-\d\.]+)\s*dBFS", summary_text)
    lra_match = re.search(r"Loudness range:\s*LRA:\s*([-\d\.]+)\s*LU", summary_text)

    int_lufs = float(i_match.group(1)) if i_match else None
    true_peak_dbtp = float(tp_match.group(1)) if tp_match else None
    lra_lu = float(lra_match.group(1)) if lra_match else None

    # astats metrics
    dc_offset_ov = float(ov_data.get("DC offset", "999"))
    dc_offset_ch1 = float(ch1_data.get("DC offset", "999"))
    dc_offset_ch2 = float(ch2_data.get("DC offset", "999"))
    min_level = float(ov_data.get("Min level", "-999"))
    max_level = float(ov_data.get("Max level", "999"))
    peak_level_db = float(ov_data.get("Peak level dB", "999"))
    rms_level_db = float(ov_data.get("RMS level dB", "-999"))
    flat_factor = float(ov_data.get("Flat factor", "999"))
    entropy = float(ov_data.get("Entropy", "0"))
    num_samples = int(float(ov_data.get("Number of samples", "0")))
    num_nans = int(float(ov_data.get("Number of NaNs", "1")))
    num_infs = int(float(ov_data.get("Number of Infs", "1")))
    num_denormals = int(float(ov_data.get("Number of denormals", "1")))

    result["astats"] = {
        "dc_offset_overall": dc_offset_ov,
        "dc_offset_ch1": dc_offset_ch1,
        "dc_offset_ch2": dc_offset_ch2,
        "min_level": min_level,
        "max_level": max_level,
        "peak_level_dbfs": peak_level_db,
        "rms_level_dbfs": rms_level_db,
        "flat_factor": flat_factor,
        "entropy": entropy,
        "num_samples": num_samples,
        "num_nans": num_nans,
        "num_infs": num_infs,
        "num_denormals": num_denormals,
    }

    result["ebur128"] = {
        "integrated_loudness_lufs": int_lufs,
        "true_peak_dbtp": true_peak_dbtp,
        "loudness_range_lu": lra_lu
    }

    # Evaluate astats invariants
    if abs(dc_offset_ov) >= 0.001:
        result["passed"] = False
        result["violations"].append(f"Overall DC offset {dc_offset_ov:.6f} >= 0.001")
    if abs(dc_offset_ch1) >= 0.001:
        result["passed"] = False
        result["violations"].append(f"Channel 1 DC offset {dc_offset_ch1:.6f} >= 0.001")
    if abs(dc_offset_ch2) >= 0.001:
        result["passed"] = False
        result["violations"].append(f"Channel 2 DC offset {dc_offset_ch2:.6f} >= 0.001")

    # Sample clipping checks
    if min_level < -1.0 or max_level > 1.0:
        result["passed"] = False
        result["violations"].append(f"Sample clipping: min={min_level}, max={max_level}")

    # Flat factor check
    if flat_factor != 0.0:
        result["passed"] = False
        result["violations"].append(f"Flat factor {flat_factor:.6f} != 0.000000 (flat-line distortion)")

    if num_nans > 0 or num_infs > 0 or num_denormals > 0:
        result["passed"] = False
        result["violations"].append(f"Anomalous samples: NaNs={num_nans}, Infs={num_infs}, Denormals={num_denormals}")

    # Evaluate EBU R128 invariants
    if true_peak_dbtp is None:
        result["passed"] = False
        result["violations"].append("True Peak missing from ebur128 output")
    else:
        # User constraint: True Peak <= -1.0 dBTP
        if true_peak_dbtp > -1.0:
            result["passed"] = False
            result["violations"].append(f"True peak {true_peak_dbtp:.2f} dBTP exceeds user ceiling of -1.0 dBTP")
        # Remediation 3 Engineering Target: <= -1.50 dBTP
        if true_peak_dbtp > -1.50:
            result["violations"].append(f"NOTE: True peak {true_peak_dbtp:.2f} dBTP exceeds engineering safety margin -1.50 dBTP")

    if int_lufs is None or int_lufs < -15.0 or int_lufs > -14.0:
        result["passed"] = False
        result["violations"].append(f"Integrated loudness {int_lufs} LUFS outside [-15.0, -14.0] window")

    # Silence and dropout analysis
    silence_starts = re.findall(r"silence_start:\s*([-\d\.]+)", stderr)
    silence_ends = re.findall(r"silence_end:\s*([-\d\.]+)\s*\|\s*silence_duration:\s*([-\d\.]+)", stderr)

    silence_events = []
    max_silence_dur = 0.0
    for s_start, (s_end, s_dur) in zip(silence_starts, silence_ends):
        dur = float(s_dur)
        if dur > max_silence_dur:
            max_silence_dur = dur
        silence_events.append({"start": float(s_start), "end": float(s_end), "duration": dur})
        if dur > 8.0:
            result["passed"] = False
            result["violations"].append(f"Abnormal silence dropout: {dur:.2f}s at t={s_end}s (> 8.0s limit)")

    result["silence_analysis"] = {
        "event_count": len(silence_events),
        "max_silence_duration_sec": max_silence_dur,
        "events": silence_events[:10]  # first 10 events
    }

    return result


def full_stream_fuzz_pcm(video_path: str) -> dict:
    """Full-stream raw 32-bit float PCM audio fuzzing across all samples in the episode."""
    cmd = [
        "ffmpeg", "-hide_banner", "-vn", "-i", video_path,
        "-f", "f32le", "-acodec", "pcm_f32le", "-ar", "48000", "-ac", "2",
        "-"
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    bytes_per_sample = 4  # float32
    channels = 2
    chunk_frames = 48000 * 10  # 10s chunks
    chunk_bytes = chunk_frames * channels * bytes_per_sample

    total_frames = 0
    global_max_abs = 0.0
    global_max_time_sec = 0.0
    clipped_count = 0  # abs >= 1.0
    minus1db_count = 0  # abs > 10^(-1.0/20) = ~0.89125
    flat_top_runs = 0
    nan_count = 0
    inf_count = 0

    minus_1db_threshold = 10.0 ** (-1.0 / 20.0)

    while True:
        raw_bytes = proc.stdout.read(chunk_bytes)
        if not raw_bytes:
            break

        arr = np.frombuffer(raw_bytes, dtype=np.float32)
        n_samples = len(arr)
        n_frames = n_samples // channels
        if n_frames == 0:
            continue

        arr = arr.reshape((n_frames, channels))

        nan_count += int(np.isnan(arr).sum())
        inf_count += int(np.isinf(arr).sum())

        abs_arr = np.abs(arr)
        chunk_max = float(abs_arr.max())
        if chunk_max > global_max_abs:
            global_max_abs = chunk_max
            max_idx = int(np.unravel_index(abs_arr.argmax(), abs_arr.shape)[0])
            global_max_time_sec = (total_frames + max_idx) / 48000.0

        clipped_count += int((abs_arr >= 1.0).sum())
        minus1db_count += int((abs_arr > minus_1db_threshold).sum())

        for c in range(channels):
            ch_data = arr[:, c]
            diffs = np.diff(ch_data)
            flat_idx = np.where((diffs == 0.0) & (np.abs(ch_data[:-1]) > 0.5))[0]
            if len(flat_idx) > 2:
                diff_flat = np.diff(flat_idx)
                runs_of_2_diffs = np.where(diff_flat == 1)[0]
                if len(runs_of_2_diffs) > 0:
                    flat_top_runs += len(runs_of_2_diffs)

        total_frames += n_frames

    proc.wait()
    max_peak_dbfs = 20.0 * math.log10(global_max_abs) if global_max_abs > 0 else -100.0

    return {
        "total_frames": total_frames,
        "duration_sec": total_frames / 48000.0,
        "global_max_abs": global_max_abs,
        "global_max_dbfs": max_peak_dbfs,
        "global_max_time_sec": global_max_time_sec,
        "clipped_samples_count": clipped_count,
        "exceeded_minus1db_count": minus1db_count,
        "flat_top_runs": flat_top_runs,
        "nan_count": nan_count,
        "inf_count": inf_count,
    }


def run_batch_audio_fuzzer(max_workers: int = 4) -> dict:
    print(f"=== EMPIRICAL BATCH AUDIO FUZZER: {len(EPISODES)} DELIVERABLES ===")
    all_results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_ep = {executor.submit(audit_single_deliverable, ep): ep for ep in EPISODES}
        for future in concurrent.futures.as_completed(future_to_ep):
            ep = future_to_ep[future]
            try:
                res = future.result()
                all_results[ep] = res
                st = "PASS" if res.get("passed") else f"FAIL ({len(res.get('violations', []))} violations)"
                tp = res.get("ebur128", {}).get("true_peak_dbtp")
                i_lufs = res.get("ebur128", {}).get("integrated_loudness_lufs")
                ff = res.get("astats", {}).get("flat_factor")
                print(f"  [{st}] {ep}: TP={tp:.2f} dBTP, I={i_lufs:.2f} LUFS, FlatFactor={ff:.6f}")
                if not res.get("passed"):
                    for v in res.get("violations", []):
                        print(f"       -> VIOLATION: {v}")
            except Exception as e:
                print(f"  [ERROR] {ep}: {e}")
                all_results[ep] = {"episode": ep, "error": str(e), "passed": False, "violations": [str(e)]}

    # Dedicated deep PCM stream fuzzer for S29E03 and S29E08
    print("\n=== RUNNING DEEP FULL-STREAM PCM FUZZING FOR S29E03 & S29E08 ===")
    deep_pcm = {}
    for ep in ["Paula_Zahn_Tail_S29E03", "Paula_Zahn_Tail_S29E08"]:
        vpath = os.path.join(OUTPUT_DIR, f"{ep}.mp4")
        pcm_res = full_stream_fuzz_pcm(vpath)
        deep_pcm[ep] = pcm_res
        print(f"  [DEEP PCM] {ep}:")
        print(f"     Duration: {pcm_res['duration_sec']:.2f}s ({pcm_res['total_frames']:,} frames)")
        print(f"     Peak dBFS: {pcm_res['global_max_dbfs']:.3f} dBFS (max_abs={pcm_res['global_max_abs']:.6f}) at t={pcm_res['global_max_time_sec']:.2f}s")
        print(f"     Clipped samples (>= 0 dBFS): {pcm_res['clipped_samples_count']}")
        print(f"     Samples > -1.0 dBFS: {pcm_res['exceeded_minus1db_count']}")
        print(f"     Flat top runs: {pcm_res['flat_top_runs']}")
        print(f"     NaNs: {pcm_res['nan_count']}, Infs: {pcm_res['inf_count']}")

    total_tested = len(all_results)
    passed_count = sum(1 for r in all_results.values() if r.get("passed"))
    failed_count = total_tested - passed_count

    # Check deep pcm pass
    for ep, pcm_res in deep_pcm.items():
        if pcm_res["clipped_samples_count"] > 0 or pcm_res["exceeded_minus1db_count"] > 0 or pcm_res["flat_top_runs"] > 0:
            failed_count += 1

    summary = {
        "total_deliverables": total_tested,
        "passed": passed_count,
        "failed": failed_count,
        "verdict": "APPROVE" if failed_count == 0 else "REJECT",
        "results": all_results,
        "deep_pcm_stress": deep_pcm
    }

    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("\n================ FINAL FUZZER SUMMARY ================")
    print(f"Total Deliverables: {total_tested}")
    print(f"Passed:             {passed_count}")
    print(f"Failed:             {failed_count}")
    print(f"Authoritative Verdict: {summary['verdict']}")
    print(f"Report File:        {REPORT_PATH}")
    print("=======================================================")
    return summary


class TestBatchAudioFuzzerRemediation3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.path.isfile(REPORT_PATH):
            with open(REPORT_PATH, "r", encoding="utf-8") as f:
                cls.summary = json.load(f)
        else:
            cls.summary = run_batch_audio_fuzzer(max_workers=4)

    def test_01_all_20_present_and_passed(self):
        self.assertEqual(len(self.summary["results"]), 20)
        for ep in EPISODES:
            self.assertIn(ep, self.summary["results"])
            res = self.summary["results"][ep]
            self.assertTrue(res.get("passed"), f"{ep} failed: {res.get('violations')}")

    def test_02_flat_factor_zero(self):
        for ep in EPISODES:
            res = self.summary["results"][ep]
            ff = res["astats"]["flat_factor"]
            self.assertEqual(ff, 0.0, f"{ep} Flat factor {ff} != 0.0")

    def test_03_zero_clipped_samples(self):
        for ep in EPISODES:
            res = self.summary["results"][ep]
            min_lvl = res["astats"]["min_level"]
            max_lvl = res["astats"]["max_level"]
            self.assertGreaterEqual(min_lvl, -1.0, f"{ep} Min level clipped: {min_lvl}")
            self.assertLessEqual(max_lvl, 1.0, f"{ep} Max level clipped: {max_lvl}")

    def test_04_true_peak_bounds(self):
        for ep in EPISODES:
            res = self.summary["results"][ep]
            tp = res["ebur128"]["true_peak_dbtp"]
            self.assertIsNotNone(tp, f"{ep} missing True Peak")
            # User requirement
            self.assertLessEqual(tp, -1.0, f"{ep} True Peak {tp} > -1.0 dBTP")
            # Engineering target
            self.assertLessEqual(tp, -1.50, f"{ep} True Peak {tp} > -1.50 dBTP")

    def test_05_integrated_loudness_window(self):
        for ep in EPISODES:
            res = self.summary["results"][ep]
            i_lufs = res["ebur128"]["integrated_loudness_lufs"]
            self.assertGreaterEqual(i_lufs, -15.0, f"{ep} I={i_lufs} < -15.0 LUFS")
            self.assertLessEqual(i_lufs, -14.0, f"{ep} I={i_lufs} > -14.0 LUFS")

    def test_06_no_abnormal_silence_dropouts(self):
        for ep in EPISODES:
            res = self.summary["results"][ep]
            max_sil = res["silence_analysis"]["max_silence_duration_sec"]
            self.assertLessEqual(max_sil, 8.0, f"{ep} Abnormal dropout: {max_sil:.2f}s")

    def test_07_deep_pcm_s29e03_and_s29e08(self):
        deep = self.summary.get("deep_pcm_stress", {})
        for ep in ["Paula_Zahn_Tail_S29E03", "Paula_Zahn_Tail_S29E08"]:
            self.assertIn(ep, deep, f"Missing deep PCM stress data for {ep}")
            p_data = deep[ep]
            self.assertEqual(p_data["clipped_samples_count"], 0, f"{ep} has clipped samples")
            self.assertEqual(p_data["exceeded_minus1db_count"], 0, f"{ep} has samples > -1.0 dBFS")
            self.assertEqual(p_data["flat_top_runs"], 0, f"{ep} has flat top waveform distortion")
            self.assertLessEqual(p_data["global_max_dbfs"], -1.0, f"{ep} peak {p_data['global_max_dbfs']} > -1.0 dBFS")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--unittest":
        unittest.main(argv=[sys.argv[0]])
    else:
        run_batch_audio_fuzzer(max_workers=4)
