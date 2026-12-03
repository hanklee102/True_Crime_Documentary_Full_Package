import json
import os
import hashlib
import cv2
import numpy as np
import glob

def verify_all():
    summary_path = 'output_paula_zahn_tail/batch_verification_summary.json'
    data = json.load(open(summary_path))
    sum_mtime = os.path.getmtime(summary_path)
    print(f"Checking {len(data)} deliverables in summary...")
    assert len(data) == 20, f"Expected 20 deliverables, got {len(data)}"

    for ep, v in sorted(data.items()):
        vpath = v['video_path']
        st = os.stat(vpath)
        expected_size = v['gate1_ffprobe']['file_size_bytes']
        assert st.st_size == expected_size, f"{ep}: stat size {st.st_size} != summary {expected_size}"
        assert sum_mtime > st.st_mtime, f"{ep}: summary mtime {sum_mtime} <= video mtime {st.st_mtime}"
        assert v['status'] == 'ALL_GATES_PASSED', f"{ep} status not ALL_GATES_PASSED"
        tp = v['gate2_ebur128']['true_peak_dbfs']
        assert tp <= -1.50, f"{ep} True Peak {tp} > -1.50 dBTP"
        t1_violations = v['gate4_contact_sheet'].get('tier1_violations', [])
        t2_violations = v['gate4_contact_sheet'].get('tier2_violations', [])
        assert len(t1_violations) == 0, f"{ep} tier1 violations: {t1_violations}"
        assert len(t2_violations) == 0, f"{ep} tier2 violations: {t2_violations}"
        print(f"  [OK] {ep}: size={st.st_size} bytes ({st.st_size/(1024*1024):.1f} MB), TP={tp:.2f} dBTP, status={v['status']}")

    print("\nALL 20 DELIVERABLES PASSED ALL GATES, EXACT STAT BYTES, AND OLDER THAN SUMMARY!")

    # Check 2: Contact sheets pairwise min_dHash > 10
    sheets = sorted(glob.glob('output_paula_zahn_tail/*_Visual_Audit.jpg'))
    print(f"\nChecking {len(sheets)} visual audit contact sheets...")
    assert len(sheets) == 20, f"Expected 20 sheets, got {len(sheets)}"
    hashes = [(cv2.resize(cv2.imread(s, 0), (9, 8))[:, 1:] > cv2.resize(cv2.imread(s, 0), (9, 8))[:, :-1]).flatten() for s in sheets]
    for i in range(20):
        for j in range(i+1, 20):
            dh = int(np.sum(hashes[i] != hashes[j]))
            assert dh > 10, f"{sheets[i]} vs {sheets[j]} dHash={dh}"
    print("ALL 20 CONTACT SHEETS PAIRWISE min_dHash > 10 VERIFIED!")

    # Check 3: Golden S29E09 bit-exact SHA-256 match
    s29e09_hash = hashlib.sha256(open('output_paula_zahn_tail/Paula_Zahn_Tail_S29E09.mp4', 'rb').read()).hexdigest().upper()
    print(f"\nChecking Golden S29E09 SHA-256: {s29e09_hash}")
    assert s29e09_hash == '901EE55768D91E6D2FBF8526FD420B0A9DAB9899EBD227B9270805F90F182AA7', f"Golden SHA-256 mismatch: {s29e09_hash}"
    print("GOLDEN S29E09 BIT-EXACT SHA-256 MATCH VERIFIED!")

    print("\n=======================================================")
    print("SUCCESS: ALL 4 EMPIRICAL VERIFICATION GATES PASSED 100%")
    print("=======================================================")

if __name__ == '__main__':
    verify_all()
