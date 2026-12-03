import os, sys, subprocess

with open('episodes/_batch_reports/approve_map_s13_wave_21_50.txt', 'r', encoding='utf-8') as f:
    approve_map = f.read().strip()

cmd = [
    sys.executable, '-u', '-X', 'utf8',
    'scripts/forensic_brain_cli.py',
    'batch-render-approved',
    '--turbo',
    '--skip-existing-verified',
    '--continue-on-error',
    '--output', 'episodes/_batch_reports/batch_render_v65_s13_p2_30eps.json',
    '--approve-map', approve_map
]

print(f'[Launcher] Launching batch render for 30 episodes ({len(approve_map.split(","))} episodes)...')
subprocess.run(cmd, check=True)
