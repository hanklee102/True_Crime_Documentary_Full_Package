import os
import glob
import subprocess
import json

def probe_file(p):
    cmd = ['ffprobe', '-v', 'quiet', '-print_format', 'json', '-show_format', '-show_streams', p]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return None
    data = json.loads(res.stdout)
    v = next((s for s in data.get('streams', []) if s['codec_type'] == 'video'), {})
    a = next((s for s in data.get('streams', []) if s['codec_type'] == 'audio'), {})
    return {
        'path': p,
        'format': data.get('format', {}).get('format_name'),
        'duration': float(data.get('format', {}).get('duration', 0)),
        'v_codec': v.get('codec_name'),
        'v_profile': v.get('profile'),
        'v_width': v.get('width'),
        'v_height': v.get('height'),
        'v_fps': v.get('r_frame_rate'),
        'v_timebase': v.get('time_base'),
        'a_codec': a.get('codec_name'),
        'a_rate': a.get('sample_rate'),
        'a_channels': a.get('channels'),
        'a_timebase': a.get('time_base')
    }

dirs_to_check = [
    'Forensic_Files_iOS27_App/output/*.mp4',
    'Video_Doi_Chieu_Forensic_Files/*.mp4',
    'scratch/*.mp4'
]

print("Scanning Forensic Files candidates:")
candidates = []
for pattern in dirs_to_check:
    for p in glob.glob(pattern):
        if 'Paula' in p:
            continue
        info = probe_file(p)
        if info and info['duration'] > 100:  # real video
            candidates.append(info)
            print(f"- {p} ({info['duration']:.1f}s): V={info['v_codec']}/{info['v_profile']} {info['v_width']}x{info['v_height']} @ {info['v_fps']} (tb={info['v_timebase']}) | A={info['a_codec']} {info['a_rate']}Hz {info['a_channels']}ch (tb={info['a_timebase']})")

print(f"\nTotal candidates found: {len(candidates)}")
