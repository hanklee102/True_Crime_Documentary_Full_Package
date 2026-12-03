"""
Adversarial Empirical Test Suite: Container, Stream Integrity, and Concat Compatibility
Subagent: challenger_m3_batch_concat_1
Milestone: M3 (Batch Production Verification & Splice Compatibility)

Tests:
1. Container & Stream Parameters Audit across all 20 deliverables
2. Packet Integrity & Monotonic DTS/PTS Verification
3. FFmpeg Concat Demuxer Splice Test with Forensic Files Episodes (-f concat -c copy)
4. Seam Transition, Glitch, Frame Drop & Audio Drift Verification
"""

import json
import math
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT_DIR = Path(r"d:\True_Crime_Documentary_Full_Package")
TAIL_DIR = ROOT_DIR / "output_paula_zahn_tail"
SCRATCH_DIR = ROOT_DIR / "scratch" / "challenger_concat_harness"

ALL_TAIL_EPISODES = [
    "S28E01", "S28E02", "S28E03", "S28E04", "S28E05", "S28E06", "S28E07", "S28E08", "S28E09",
    "S29E01", "S29E02", "S29E03", "S29E04", "S29E05", "S29E06", "S29E07", "S29E08", "S29E09", "S29E10", "S29E11"
]

SAMPLED_TAIL_EPISODES = ["S28E01", "S29E01", "S29E08", "S29E11"]

# Forensic Files source candidate (standardized 1080p @ 30fps, 48kHz stereo AAC)
FF_STANDARDIZED = ROOT_DIR / "scratch" / "ff_s13e45_standardized_120s.mp4"


def probe_file(filepath: Path) -> dict:
    cmd = [
        "ffprobe", "-v", "quiet",
        "-print_format", "json",
        "-show_format", "-show_streams",
        str(filepath)
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)
    v_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    a_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
    return {
        "format": data.get("format", {}),
        "video": v_stream,
        "audio": a_stream
    }


class TestContainerAndStreamIntegrity(unittest.TestCase):
    """Gate A: Verify all 20 deliverables conform strictly to broadcast container and stream invariants."""

    @classmethod
    def setUpClass(cls):
        SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
        assert TAIL_DIR.exists(), f"Tail directory does not exist: {TAIL_DIR}"

    def test_01_all_20_deliverables_exist(self):
        """Verify presence of all 20 required MP4 files and non-empty sizes."""
        for ep in ALL_TAIL_EPISODES:
            p = TAIL_DIR / f"Paula_Zahn_Tail_{ep}.mp4"
            self.assertTrue(p.is_file(), f"Missing deliverable: {p.name}")
            size_mb = p.stat().st_size / (1024 * 1024)
            self.assertGreaterEqual(size_mb, 700.0, f"{p.name} below 700MB floor: {size_mb:.1f}MB")
            self.assertLessEqual(size_mb, 1100.0, f"{p.name} above 1100MB ceiling: {size_mb:.1f}MB")

    def test_02_stream_parameters_across_all_20_deliverables(self):
        """Verify video (1080p, 30fps, yuv420p, 1:1 SAR, 16:9 DAR) and audio (AAC, 48kHz, stereo) for all 20."""
        for ep in ALL_TAIL_EPISODES:
            p = TAIL_DIR / f"Paula_Zahn_Tail_{ep}.mp4"
            info = probe_file(p)
            v = info["video"]
            a = info["audio"]

            # Video properties
            self.assertEqual(v.get("codec_name"), "h264", f"{ep}: video codec not h264")
            self.assertEqual(int(v.get("width", 0)), 1920, f"{ep}: width != 1920")
            self.assertEqual(int(v.get("height", 0)), 1080, f"{ep}: height != 1080")
            self.assertEqual(v.get("pix_fmt"), "yuv420p", f"{ep}: pix_fmt != yuv420p")
            
            r_fps = v.get("r_frame_rate", "")
            fps = eval(r_fps) if "/" in r_fps else float(r_fps)
            self.assertAlmostEqual(fps, 30.0, places=2, msg=f"{ep}: fps != 30.0")

            sar = v.get("sample_aspect_ratio", "")
            self.assertIn(sar, ("1:1", "0:1", "", None), f"{ep}: SAR != 1:1")

            self.assertEqual(v.get("time_base"), "1/15360", f"{ep}: video timebase != 1/15360")

            # Audio properties
            self.assertEqual(a.get("codec_name"), "aac", f"{ep}: audio codec not aac")
            self.assertEqual(int(a.get("sample_rate", 0)), 48000, f"{ep}: sample_rate != 48000")
            self.assertEqual(int(a.get("channels", 0)), 2, f"{ep}: channels != 2")
            self.assertEqual(a.get("time_base"), "1/48000", f"{ep}: audio timebase != 1/48000")

            # AV Duration sync delta
            v_dur = float(v.get("duration", info["format"].get("duration", 0)))
            a_dur = float(a.get("duration", info["format"].get("duration", 0)))
            av_delta = abs(v_dur - a_dur)
            self.assertLessEqual(av_delta, 0.25, f"{ep}: AV delta {av_delta*1000:.1f}ms exceeds 250ms threshold")

    def test_03_faststart_moov_atom_location(self):
        """Verify faststart moov atom is placed before mdat in all sampled deliverables."""
        for ep in SAMPLED_TAIL_EPISODES:
            p = TAIL_DIR / f"Paula_Zahn_Tail_{ep}.mp4"
            with open(p, "rb") as f:
                header = f.read(16384)
            # moov should be located within first 16KB
            self.assertIn(b"moov", header, f"{ep}: 'moov' atom not found in first 16KB (missing faststart)")


class TestPacketIntegrityAndMonotonicity(unittest.TestCase):
    """Gate B: Verify zero non-monotonic timestamps, zero packet corruptions, and clean decoding across loop boundaries."""

    def test_01_packet_copy_integrity_all_20(self):
        """Run ffmpeg -v error -i <file> -c copy -f null - across all 20 deliverables."""
        for ep in ALL_TAIL_EPISODES:
            p = TAIL_DIR / f"Paula_Zahn_Tail_{ep}.mp4"
            cmd = ["ffmpeg", "-v", "error", "-i", str(p), "-c", "copy", "-f", "null", "-"]
            res = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"{ep} packet remux copy failed with code {res.returncode}: {res.stderr}")
            self.assertEqual(res.stderr.strip(), "", f"{ep} has packet remux warnings: {res.stderr}")

    def test_02_loop_boundary_decode_sampled_episodes(self):
        """Decode frames across the 48.0s cyclic master loop boundary (t=45s to 55s) with -v warning."""
        for ep in SAMPLED_TAIL_EPISODES:
            p = TAIL_DIR / f"Paula_Zahn_Tail_{ep}.mp4"
            cmd = ["ffmpeg", "-v", "warning", "-ss", "45", "-t", "10", "-i", str(p), "-f", "null", "-"]
            res = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"{ep} loop boundary decode failed: {res.stderr}")
            self.assertEqual(res.stderr.strip(), "", f"{ep} reported decode errors across 48s loop boundary: {res.stderr}")

    def test_03_packet_dts_monotonicity_probe(self):
        """Verify strict DTS monotonicity around the first 3 loop repetitions via ffprobe."""
        for ep in SAMPLED_TAIL_EPISODES:
            p = TAIL_DIR / f"Paula_Zahn_Tail_{ep}.mp4"
            # Probe video packets around 47.5s - 48.5s
            cmd = [
                "ffprobe", "-v", "error",
                "-select_streams", "v:0",
                "-show_packets",
                "-read_intervals", "47.5%48.5",
                "-print_format", "json",
                str(p)
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"{ep} ffprobe packet dump failed: {res.stderr}")
            data = json.loads(res.stdout)
            packets = data.get("packets", [])
            self.assertGreater(len(packets), 20, f"{ep} too few packets around 48s loop seam: {len(packets)}")

            prev_dts = -1.0
            non_mono = 0
            for pkt in packets:
                dts = float(pkt.get("dts_time", 0))
                if dts < prev_dts:
                    non_mono += 1
                prev_dts = dts

            self.assertEqual(non_mono, 0, f"{ep} had {non_mono} non-monotonic video DTS packets at loop seam!")


class TestConcatSpliceDemuxer(unittest.TestCase):
    """Gate C: Empirically splice Forensic Files source with Paula Zahn tail deliverables via ffmpeg -f concat -c copy."""

    @classmethod
    def setUpClass(cls):
        SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
        assert FF_STANDARDIZED.is_file(), f"Missing standardized Forensic Files reference: {FF_STANDARDIZED}"

    def test_01_concat_splice_sampled_tail_episodes(self):
        """Perform full stream-copy concatenation of Forensic Files + Paula Zahn tail for S28E01, S29E01, S29E08, S29E11."""
        for ep in SAMPLED_TAIL_EPISODES:
            tail_path = TAIL_DIR / f"Paula_Zahn_Tail_{ep}.mp4"
            list_file = SCRATCH_DIR / f"concat_list_{ep}.txt"
            out_file = SCRATCH_DIR / f"spliced_ff_{ep}.mp4"

            # Create 60s representative clip of Forensic Files (tail ends at 60s)
            ff_clip = SCRATCH_DIR / "ff_end_clip_60s.mp4"
            if not ff_clip.exists():
                clip_cmd = ["ffmpeg", "-y", "-ss", "60", "-t", "60", "-i", str(FF_STANDARDIZED), "-c", "copy", str(ff_clip)]
                subprocess.run(clip_cmd, check=True, capture_output=True)

            # Create 60s representative head clip of Paula Zahn tail
            tail_clip = SCRATCH_DIR / f"tail_{ep}_head_60s.mp4"
            clip_tail_cmd = ["ffmpeg", "-y", "-ss", "0", "-t", "60", "-i", str(tail_path), "-c", "copy", str(tail_clip)]
            subprocess.run(clip_tail_cmd, check=True, capture_output=True)

            with open(list_file, "w", encoding="utf-8") as f:
                f.write(f"file '{ff_clip.resolve().as_posix()}'\n")
                f.write(f"file '{tail_clip.resolve().as_posix()}'\n")

            # Execute ffmpeg concat demuxer
            concat_cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(out_file)]
            res = subprocess.run(concat_cmd, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"Concat failed for {ep}: {res.stderr[-500:]}")
            self.assertTrue(out_file.exists() and out_file.stat().st_size > 5_000_000, f"Output file invalid for {ep}")

    def test_02_seam_decode_and_glitch_verification(self):
        """Decode spliced output across the exact seam (t=55s to 65s, boundary at 60s) and verify 0 warnings."""
        for ep in SAMPLED_TAIL_EPISODES:
            out_file = SCRATCH_DIR / f"spliced_ff_{ep}.mp4"
            self.assertTrue(out_file.exists(), f"Missing spliced test file for {ep}")

            # Decode across seam
            dec_cmd = ["ffmpeg", "-v", "warning", "-ss", "55", "-t", "10", "-i", str(out_file), "-f", "null", "-"]
            res = subprocess.run(dec_cmd, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"Decode across seam failed for {ep}: {res.stderr}")
            self.assertEqual(res.stderr.strip(), "", f"Seam decode warnings/glitches found for {ep}:\n{res.stderr}")

    def test_03_seam_packet_monotonicity_and_keyframe_alignment(self):
        """Verify that at the exact seam point, the first tail packet is an IDR keyframe and DTS is strictly monotonic."""
        ff_clip = SCRATCH_DIR / "ff_end_clip_60s.mp4"
        ff_info = probe_file(ff_clip)
        seam_time = float(ff_info["video"].get("duration", 60.0))

        for ep in SAMPLED_TAIL_EPISODES:
            out_file = SCRATCH_DIR / f"spliced_ff_{ep}.mp4"

            # Probe video packets around the seam point
            cmd = [
                "ffprobe", "-v", "error",
                "-select_streams", "v:0",
                "-show_packets",
                "-read_intervals", f"{seam_time - 0.8}%{seam_time + 1.5}",
                "-print_format", "json",
                str(out_file)
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"ffprobe seam packet dump failed for {ep}")
            data = json.loads(res.stdout)
            packets = data.get("packets", [])
            self.assertGreater(len(packets), 10, f"Insufficient packets at seam for {ep}")

            # Identify keyframes and verify DTS progression
            prev_dts = -1.0
            keyframe_found_at_seam = False
            for pkt in packets:
                dts = float(pkt.get("dts_time", 0))
                flags = pkt.get("flags", "")
                if prev_dts > 0:
                    dts_delta = dts - prev_dts
                    self.assertGreater(dts_delta, 0.0, f"{ep}: Non-monotonic DTS at seam: prev={prev_dts}, curr={dts}")
                    # In a 30fps stream, frame duration is ~0.0333s
                    self.assertLessEqual(dts_delta, 0.040, f"{ep}: Excessive frame gap at seam: {dts_delta*1000:.1f}ms")
                if "K" in flags and abs(dts - seam_time) <= 1.2:
                    keyframe_found_at_seam = True
                prev_dts = dts

            self.assertTrue(keyframe_found_at_seam, f"{ep}: No IDR keyframe found at seam boundary around {seam_time:.2f}s")

    def test_04_seam_audio_continuity_and_no_drift(self):
        """Verify audio packets around seam have zero regressions, zero dropped packets, and duration continuity."""
        ff_clip = SCRATCH_DIR / "ff_end_clip_60s.mp4"
        ff_info = probe_file(ff_clip)
        seam_time = float(ff_info["audio"].get("duration", 60.0))

        for ep in SAMPLED_TAIL_EPISODES:
            out_file = SCRATCH_DIR / f"spliced_ff_{ep}.mp4"

            cmd = [
                "ffprobe", "-v", "error",
                "-select_streams", "a:0",
                "-show_packets",
                "-read_intervals", f"{seam_time - 0.8}%{seam_time + 1.5}",
                "-print_format", "json",
                str(out_file)
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"ffprobe seam audio dump failed for {ep}")
            data = json.loads(res.stdout)
            packets = data.get("packets", [])
            self.assertGreater(len(packets), 15, f"Insufficient audio packets at seam for {ep}")

            prev_pts = -1.0
            prev_dur = 0.0
            for pkt in packets:
                pts = float(pkt.get("pts_time", 0))
                dur = float(pkt.get("duration_time", 0))
                if prev_pts > 0:
                    gap = abs(pts - (prev_pts + prev_dur))
                    self.assertLessEqual(gap, 0.001, f"{ep}: Audio timestamp discontinuity at seam: gap={gap*1000:.2f}ms")
                # Regular 48kHz packets have 1024 samples = 0.021333s; seam boundary packet may be padded by container
                if abs(dur - 0.021333) > 0.0001:
                    # Must be at the seam boundary
                    self.assertAlmostEqual(pts, seam_time, delta=1.5, msg=f"{ep}: Non-standard audio frame duration {dur:.6f}s far from seam at pts={pts:.3f}s")
                prev_pts = pts
                prev_dur = dur


if __name__ == "__main__":
    unittest.main(verbosity=2)
