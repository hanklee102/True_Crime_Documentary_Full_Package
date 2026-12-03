"""
Adversarial Audio Fuzzing Test Suite for Paula Zahn Tail Sample Video (S29E09)
Challenger Subagent: challenger_m3_audio_fuzzer
Milestone: M3 (Adversarial Quality Fuzzing)

Evaluates:
- output_paula_zahn_tail/Paula_Zahn_Tail_Sample_S29E09.mp4
- Full audio stream (40.2 minutes, 115,765,248+ samples per channel)
- FFmpeg astats, raw float32 PCM sample fuzzing, EBU R128 True Peak, silencedetect
"""

import json
import math
import os
import re
import subprocess
import sys
import unittest
import numpy as np

VIDEO_PATH = r"d:\True_Crime_Documentary_Full_Package\output_paula_zahn_tail\Paula_Zahn_Tail_Sample_S29E09.mp4"
SOURCE_WAV_PATH = r"d:\True_Crime_Documentary_Full_Package\downloads\Paula_Zahn_Original\s29e09_clean_narrative_norm145.wav"


class TestAudioAdversarialFuzzer(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        assert os.path.isfile(VIDEO_PATH), f"Deliverable video missing: {VIDEO_PATH}"
        assert os.path.isfile(SOURCE_WAV_PATH), f"Source WAV missing: {SOURCE_WAV_PATH}"

    def test_01_ffmpeg_cumulative_astats(self):
        """Run FFmpeg astats across full 2411.83s and verify waveform statistics."""
        cmd = [
            "ffmpeg", "-vn", "-i", VIDEO_PATH,
            "-af", "astats",
            "-f", "null", "-"
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(res.returncode, 0, f"FFmpeg astats failed: {res.stderr[-500:]}")

        stderr = res.stderr
        
        # Parse astats blocks
        # Extract channels and overall
        ch1_match = re.search(r"Channel: 1\s*(.*?)(?=Channel: 2)", stderr, re.DOTALL)
        ch2_match = re.search(r"Channel: 2\s*(.*?)(?=Overall)", stderr, re.DOTALL)
        overall_match = re.search(r"Overall\s*(.*?)(?=\[out#0)", stderr, re.DOTALL)

        self.assertIsNotNone(ch1_match, "Failed to parse Channel 1 astats")
        self.assertIsNotNone(ch2_match, "Failed to parse Channel 2 astats")
        self.assertIsNotNone(overall_match, "Failed to parse Overall astats")

        def parse_block(text):
            data = {}
            for line in text.strip().splitlines():
                if ":" in line:
                    parts = line.split(":", 1)
                    key = parts[0].strip().replace("[Parsed_astats_0 @ ", "").split("] ")[-1].strip()
                    val = parts[1].strip()
                    data[key] = val
            return data

        ch1_data = parse_block(ch1_match.group(1))
        ch2_data = parse_block(ch2_match.group(1))
        ov_data = parse_block(overall_match.group(1))

        print("\n--- FFmpeg Cumulative astats ---")
        print(f"Channel 1 Peak: {ch1_data.get('Peak level dB')} dBFS | Flat factor: {ch1_data.get('Flat factor')} | DC offset: {ch1_data.get('DC offset')}")
        print(f"Channel 2 Peak: {ch2_data.get('Peak level dB')} dBFS | Flat factor: {ch2_data.get('Flat factor')} | DC offset: {ch2_data.get('DC offset')}")
        print(f"Overall Peak: {ov_data.get('Peak level dB')} dBFS | Flat factor: {ov_data.get('Flat factor')} | Samples: {ov_data.get('Number of samples')}")

        # Verification 1: Flat factor must be exactly 0.000000
        ch1_flat = float(ch1_data.get("Flat factor", "1.0"))
        ch2_flat = float(ch2_data.get("Flat factor", "1.0"))
        ov_flat = float(ov_data.get("Flat factor", "1.0"))

        self.assertEqual(ch1_flat, 0.0, f"Channel 1 Flat factor is not 0: {ch1_flat}")
        self.assertEqual(ch2_flat, 0.0, f"Channel 2 Flat factor is not 0: {ch2_flat}")
        self.assertEqual(ov_flat, 0.0, f"Overall Flat factor is not 0: {ov_flat}")

        # Verification 2: Peak level dB must not exceed -1.0 dBFS
        ch1_peak = float(ch1_data.get("Peak level dB", "0.0"))
        ch2_peak = float(ch2_data.get("Peak level dB", "0.0"))
        ov_peak = float(ov_data.get("Peak level dB", "0.0"))

        self.assertLessEqual(ch1_peak, -1.0, f"Channel 1 Peak level exceeds -1.0 dBFS: {ch1_peak} dBFS")
        self.assertLessEqual(ch2_peak, -1.0, f"Channel 2 Peak level exceeds -1.0 dBFS: {ch2_peak} dBFS")
        self.assertLessEqual(ov_peak, -1.0, f"Overall Peak level exceeds -1.0 dBFS: {ov_peak} dBFS")

        # Verification 3: Total samples > 115,000,000
        samples_count = int(float(ov_data.get("Number of samples", "0")))
        self.assertGreater(samples_count, 115000000, f"Sample count unexpectedly low: {samples_count}")

        # Verification 4: Zero NaNs, Infs, denormals
        self.assertEqual(float(ov_data.get("Number of NaNs", "1")), 0.0)
        self.assertEqual(float(ov_data.get("Number of Infs", "1")), 0.0)
        self.assertEqual(float(ov_data.get("Number of denormals", "1")), 0.0)

    def test_02_numpy_full_stream_adversarial_sample_fuzzing(self):
        """Stream raw 32-bit float PCM audio from FFmpeg pipe and inspect every sample directly."""
        cmd = [
            "ffmpeg", "-vn", "-i", VIDEO_PATH,
            "-f", "f32le", "-acodec", "pcm_f32le", "-ar", "48000", "-ac", "2",
            "-"
        ]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

        bytes_per_sample = 4  # float32
        channels = 2
        chunk_frames = 48000 * 10  # 10 seconds per chunk
        chunk_bytes = chunk_frames * channels * bytes_per_sample

        total_frames = 0
        global_max_abs = 0.0
        global_max_time_sec = 0.0
        clipped_samples_count = 0  # abs >= 1.0 (0 dBFS)
        exceeded_minus1db_count = 0  # abs > 10^(-1.0/20) = 0.891250938
        flat_top_glitch_count = 0
        nan_count = 0
        inf_count = 0

        minus_1db_threshold = 10.0 ** (-1.0 / 20.0)  # ~0.8912509381337456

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

            # Check NaNs and Infs
            nans = np.isnan(arr).sum()
            infs = np.isinf(arr).sum()
            nan_count += int(nans)
            inf_count += int(infs)

            # Check Peaks
            abs_arr = np.abs(arr)
            chunk_max = float(abs_arr.max())
            if chunk_max > global_max_abs:
                global_max_abs = chunk_max
                # Find frame offset of max
                max_idx = int(np.unravel_index(abs_arr.argmax(), abs_arr.shape)[0])
                global_max_time_sec = (total_frames + max_idx) / 48000.0

            # Clipped samples (>= 1.0)
            clipped = int((abs_arr >= 1.0).sum())
            clipped_samples_count += clipped

            # Samples exceeding -1.0 dBFS
            exceeded = int((abs_arr > minus_1db_threshold).sum())
            exceeded_minus1db_count += exceeded

            # Flat-top check: consecutive runs of identical samples at amplitude > 0.5
            # For each channel, check if 4 consecutive samples have identical values
            for c in range(channels):
                ch_data = arr[:, c]
                diffs = np.diff(ch_data)
                # identify where difference is exactly 0 and amplitude > 0.5
                flat_idx = np.where((diffs == 0.0) & (np.abs(ch_data[:-1]) > 0.5))[0]
                if len(flat_idx) > 2:
                    # check if any consecutive sequence of flat_idx exists (length >= 3 consecutive zeros)
                    diff_flat = np.diff(flat_idx)
                    runs_of_2_diffs = np.where(diff_flat == 1)[0]
                    if len(runs_of_2_diffs) > 0:
                        # At least 3 consecutive identical samples at amplitude > 0.5
                        flat_top_glitch_count += len(runs_of_2_diffs)

            total_frames += n_frames

        proc.wait()
        self.assertEqual(proc.returncode, 0, f"FFmpeg streaming process failed with code {proc.returncode}")

        max_peak_dbfs = 20.0 * math.log10(global_max_abs) if global_max_abs > 0 else -100.0

        print("\n--- Direct NumPy PCM Sample Fuzzing Results ---")
        print(f"Total Audio Frames Scanned: {total_frames:,} ({total_frames / 48000.0:.3f}s)")
        print(f"Total Channel Samples Scanned: {total_frames * channels:,}")
        print(f"Global Peak Amplitude: {global_max_abs:.6f} ({max_peak_dbfs:.3f} dBFS) at t={global_max_time_sec:.3f}s")
        print(f"Clipped Samples (>= 0 dBFS / abs >= 1.0): {clipped_samples_count}")
        print(f"Samples Exceeding -1.0 dBFS (abs > {minus_1db_threshold:.6f}): {exceeded_minus1db_count}")
        print(f"Flat-Top High Amplitude Waveform Runs: {flat_top_glitch_count}")
        print(f"NaN Count: {nan_count} | Inf Count: {inf_count}")

        # Assertions
        self.assertEqual(clipped_samples_count, 0, f"Found {clipped_samples_count} clipped samples at 0 dBFS!")
        self.assertEqual(exceeded_minus1db_count, 0, f"Found {exceeded_minus1db_count} samples exceeding -1.0 dBFS!")
        self.assertLessEqual(max_peak_dbfs, -1.0, f"Peak amplitude {max_peak_dbfs:.3f} dBFS exceeds -1.0 dBFS!")
        self.assertEqual(flat_top_glitch_count, 0, f"Found {flat_top_glitch_count} flat-top waveform runs!")
        self.assertEqual(nan_count, 0, f"Found {nan_count} NaN values!")
        self.assertEqual(inf_count, 0, f"Found {inf_count} Inf values!")

    def test_03_ffmpeg_ebur128_true_peak_and_loudness(self):
        """Run FFmpeg ebur128=peak=true across full timeline and verify True Peak and Integrated Loudness."""
        cmd = [
            "ffmpeg", "-vn", "-i", VIDEO_PATH,
            "-af", "ebur128=peak=true",
            "-f", "null", "-"
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(res.returncode, 0, f"FFmpeg ebur128 failed: {res.stderr[-500:]}")

        stderr = res.stderr

        # Extract Summary
        summary_match = re.search(r"Summary:\s*(.*)", stderr, re.DOTALL)
        self.assertIsNotNone(summary_match, "Failed to parse ebur128 Summary block")
        summary_text = summary_match.group(1)

        i_match = re.search(r"Integrated loudness:\s*I:\s*([-\d\.]+)\s*LUFS", summary_text)
        tp_match = re.search(r"True peak:\s*Peak:\s*([-\d\.]+)\s*dBFS", summary_text)
        lra_match = re.search(r"Loudness range:\s*LRA:\s*([-\d\.]+)\s*LU", summary_text)

        self.assertIsNotNone(i_match, "Failed to parse Integrated loudness")
        self.assertIsNotNone(tp_match, "Failed to parse True Peak")
        self.assertIsNotNone(lra_match, "Failed to parse Loudness Range")

        int_lufs = float(i_match.group(1))
        true_peak_dbtp = float(tp_match.group(1))
        lra_lu = float(lra_match.group(1))

        print("\n--- EBU R128 Broadcast Loudness ---")
        print(f"Integrated Loudness: {int_lufs:.2f} LUFS (Target: [-15.0, -14.0] LUFS)")
        print(f"True Peak: {true_peak_dbtp:.2f} dBTP (Target: <= -1.0 dBTP)")
        print(f"Loudness Range: {lra_lu:.2f} LU")

        # Invariants
        self.assertGreaterEqual(int_lufs, -15.0, f"Integrated loudness {int_lufs} is too quiet (< -15.0 LUFS)")
        self.assertLessEqual(int_lufs, -14.0, f"Integrated loudness {int_lufs} is too loud (> -14.0 LUFS)")
        self.assertLessEqual(true_peak_dbtp, -1.0, f"True Peak {true_peak_dbtp} exceeds -1.0 dBTP limit!")

    def test_04_silencedetect_dropouts_and_mutes(self):
        """Check for unwanted dropouts, sudden mutes, or digital silence > 3.0s."""
        cmd = [
            "ffmpeg", "-vn", "-i", VIDEO_PATH,
            "-af", "silencedetect=noise=-50dB:d=3.0",
            "-f", "null", "-"
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(res.returncode, 0, f"FFmpeg silencedetect failed: {res.stderr[-500:]}")

        stderr = res.stderr
        silence_starts = re.findall(r"silence_start:\s*([-\d\.]+)", stderr)
        silence_ends = re.findall(r"silence_end:\s*([-\d\.]+)\s*\|\s*silence_duration:\s*([-\d\.]+)", stderr)

        print("\n--- Audio Silence & Dropout Audit (Noise <= -50dB, Duration >= 3.0s) ---")
        print(f"Detected Silence Events (>= 3.0s): {len(silence_ends)}")
        for start, (end, dur) in zip(silence_starts, silence_ends):
            print(f"  Silence event from {float(start):.2f}s to {float(end):.2f}s (duration: {float(dur):.2f}s)")

        # Any silence longer than 8.0s is suspicious in a true crime documentary soundtrack
        for end, dur in silence_ends:
            self.assertLessEqual(float(dur), 8.0, f"Suspicious long silence dropout detected: {dur}s at {end}s")

    def test_05_source_vs_deliverable_audio_integrity(self):
        """Compare deliverable audio duration with source normalized WAV."""
        # Probe WAV
        cmd_wav = [
            "ffprobe", "-v", "error", "-show_entries", "stream=duration,sample_rate,channels",
            "-of", "json", SOURCE_WAV_PATH
        ]
        res_wav = subprocess.run(cmd_wav, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        wav_meta = json.loads(res_wav.stdout)["streams"][0]

        # Probe MP4
        cmd_mp4 = [
            "ffprobe", "-v", "error", "-select_streams", "a:0",
            "-show_entries", "stream=duration,sample_rate,channels",
            "-of", "json", VIDEO_PATH
        ]
        res_mp4 = subprocess.run(cmd_mp4, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        mp4_meta = json.loads(res_mp4.stdout)["streams"][0]

        wav_dur = float(wav_meta["duration"])
        mp4_dur = float(mp4_meta["duration"])
        delta_dur = abs(wav_dur - mp4_dur)

        print("\n--- Source WAV vs Deliverable MP4 Audio Alignment ---")
        print(f"Source WAV Duration: {wav_dur:.3f}s | Sample Rate: {wav_meta['sample_rate']} | Channels: {wav_meta['channels']}")
        print(f"Deliverable MP4 Audio Duration: {mp4_dur:.3f}s | Sample Rate: {mp4_meta['sample_rate']} | Channels: {mp4_meta['channels']}")
        print(f"Delta: {delta_dur * 1000.0:.2f} ms")

        self.assertEqual(int(mp4_meta["sample_rate"]), 48000)
        self.assertEqual(int(mp4_meta["channels"]), 2)
        # Delta must be less than 1.0 second
        self.assertLess(delta_dur, 1.0, f"Audio duration delta too large: {delta_dur:.3f}s")


if __name__ == "__main__":
    unittest.main()
