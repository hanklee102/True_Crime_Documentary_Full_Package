import sys
from pathlib import Path
sys.path.insert(0, r"d:\True_Crime_Documentary_Full_Package\Forensic_Files_iOS27_App")
from core.adapters.portrait_identity_verifier import PortraitIdentityVerifier

def main():
    verifier = PortraitIdentityVerifier()
    episodes_dir = Path(r"d:\True_Crime_Documentary_Full_Package\episodes")
    episodes = sorted([p.name for p in episodes_dir.iterdir() if p.is_dir()])
    print(f"Total episode folders: {len(episodes)}")

    failures = []
    passes = []
    for ep in episodes:
        ep_dir = episodes_dir / ep
        nan_nhan_dir = ep_dir / "nan_nhan"
        hung_thu_dir = ep_dir / "hung_thu"

        # Audit nan_nhan
        nan_res = verifier.audit_portrait_subfolder(nan_nhan_dir)
        if not nan_res.get("passed", False):
            failures.append((ep, f"nan_nhan: {nan_res.get('violations')}"))
            continue

        # Audit hung_thu
        hung_res = verifier.audit_portrait_subfolder(hung_thu_dir)
        if not hung_res.get("passed", False):
            failures.append((ep, f"hung_thu: {hung_res.get('violations')}"))
            continue

        # Check cross-folder collision check
        cross_res = verifier.verify_cross_folder_non_identity(
            nan_nhan_dir,
            hung_thu_dir,
            valid_items_a=nan_res.get("_valid_face_items"),
            valid_items_b=hung_res.get("_valid_face_items")
        )
        if not cross_res.get("passed", False):
            failures.append((ep, f"cross_collision: {cross_res.get('violations')}"))
            continue

        passes.append(ep)

    print(f"\nAudit completed. Passes: {len(passes)}, Failures: {len(failures)}")
    if failures:
        print("Failures:")
        for ep, reason in failures:
            print(f"  {ep}: {reason}")

if __name__ == "__main__":
    main()
