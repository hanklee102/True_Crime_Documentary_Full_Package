import sys
from pathlib import Path
sys.path.insert(0, r"d:\True_Crime_Documentary_Full_Package\Forensic_Files_iOS27_App")
from core.adapters.portrait_identity_verifier import PortraitIdentityVerifier

verifier = PortraitIdentityVerifier()

# Test candidate exclusions for each episode
test_plan = {
    "S13E04": {"hung_thu_remove": ["s13e04_hung_thu_03_suspect_mugshot_16x9.jpg", "s13e04_hung_thu_04_suspect_mugshot_16x9.jpg"]},
    "S13E12": {"nan_nhan_remove": ["s13e12_nan_nhan_02_victim_portrait_16x9.jpg", "s13e12_nan_nhan_03_victim_portrait_16x9.jpg"],
               "hung_thu_remove": ["s13e12_hung_thu_03_suspect_mugshot_16x9.jpg"]},
    "S13E25": {"nan_nhan_remove": ["s13e25_nan_nhan_03_victim_portrait_16x9.jpg"],
               "hung_thu_remove": ["s13e25_hung_thu_03_suspect_mugshot_16x9.jpg", "s13e25_hung_thu_04_suspect_mugshot_16x9.jpg"]},
    "S13E26": {"hung_thu_remove": ["s13e26_hung_thu_03_suspect_mugshot_16x9.jpg"]},
    "S13E36": {"nan_nhan_remove": ["s13e36_nan_nhan_04_victim_portrait_16x9.jpg"]},
    "S13E48": {"nan_nhan_remove": ["s13e48_nan_nhan_01_victim_portrait_16x9.jpg", "s13e48_nan_nhan_02_victim_portrait_16x9.jpg"]},
    "S14E11": {"hung_thu_remove": ["s14e11_case_32_oba_chandler_booking_custody_portrait.jpg"]},
    "S14E15": {"nan_nhan_remove": ["s14e15_case_28_kathleen_loreck_victim_family_portrait.jpg"],
               "hung_thu_remove": ["s14e15_case_31_robert_frazier_booking_mugshot_portrait.jpg"]},
    "S14E21": {"nan_nhan_remove": ["s14e21_case_33_tammy_tatum_victim_family_portrait_16x9.jpg"]},
}

print("Testing candidate exclusions...")
for ep, removals in test_plan.items():
    ep_dir = Path(f"episodes/{ep}")
    nan_dir = ep_dir / "nan_nhan"
    hung_dir = ep_dir / "hung_thu"

    import cv2
    def load_files(folder, to_remove):
        files = sorted(folder.glob("*.jpg"))
        kept = [f for f in files if f.name not in to_remove]
        return kept

    nan_files = load_files(nan_dir, removals.get("nan_nhan_remove", []))
    hung_files = load_files(hung_dir, removals.get("hung_thu_remove", []))

    # Audit nan_nhan with kept files
    # Create temp check
    def audit_file_list(files, folder_name):
        res = verifier.audit_portrait_subfolder(files[0].parent) # dummy
        # We can simulate audit_portrait_subfolder by passing files
        valid_items = []
        violations = []
        if len(files) < 2:
            violations.append(f"{folder_name} < 2 files")
        for f in files:
            im = cv2.imread(str(f))
            feats = [x for x in verifier.detect_faces_and_features(im) if not x.get("is_stone_statue")]
            if not feats:
                violations.append(f"{f.name} no human face")
            else:
                p_tag = verifier._extract_person_tag(f.name)
                valid_items.append((f.name, p_tag, feats))
        
        # Check intra
        groups = {}
        for fname, p_tag, h_faces in valid_items:
            key = "__default__" if verifier.is_generic_person_tag(p_tag) else p_tag.strip().lower()
            groups.setdefault(key, []).append((fname, h_faces))
        pairwise = []
        for g_key, g_items in groups.items():
            if len(g_items) < 2: continue
            for i in range(len(g_items)):
                best = -1.0
                best_name = ""
                for j in range(len(g_items)):
                    if i == j: continue
                    sim = verifier.max_identity_similarity(g_items[i][1], g_items[j][1])
                    if i < j: pairwise.append((g_items[i][0], g_items[j][0], sim))
                    if sim > best:
                        best = sim
                        best_name = g_items[j][0]
                if best < 0.26:
                    violations.append(f"{g_items[i][0]} vs {best_name} sim={best:.3f} < 0.26")
        if len(valid_items) >= 2 and len(pairwise) == 0:
            violations.append("anti_bypass triggered")
        return violations, valid_items

    nan_viol, nan_valid = audit_file_list(nan_files, "nan_nhan")
    hung_viol, hung_valid = audit_file_list(hung_files, "hung_thu")

    # Check cross
    cross_viol = []
    for na, _, fa in nan_valid:
        for nb, _, fb in hung_valid:
            sim = verifier.max_identity_similarity(fa, fb)
            if sim >= 0.28:
                cross_viol.append(f"{na} vs {nb} sim={sim:.4f}")

    passed = (len(nan_viol) == 0 and len(hung_viol) == 0 and len(cross_viol) == 0)
    print(f"[{ep}] Pass: {passed}")
    if not passed:
        print(f"  nan_viol: {nan_viol}")
        print(f"  hung_viol: {hung_viol}")
        print(f"  cross_viol: {cross_viol}")
