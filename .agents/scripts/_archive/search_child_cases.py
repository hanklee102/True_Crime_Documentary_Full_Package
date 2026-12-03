import os
import json
import glob
import re

child_age_pattern = re.compile(r'\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|[1-9]|1[0-7])[- ](?:year|month|day)[- ]old\b', re.IGNORECASE)
child_keywords = re.compile(r'\b(child|children|infant|infants|baby|babies|toddler|toddlers|kindergarten|elementary school|pedophile|pedophilia|schoolgirl|schoolboy|kidnapped child|abducted child|little girl|little boy|young boy|young girl|daycare|daughter|son)\b', re.IGNORECASE)

episodes = sorted([d for d in os.listdir('episodes') if os.path.isdir(os.path.join('episodes', d)) and not d.startswith('_') and not d.startswith('.')])

candidates = []

for ep in episodes:
    ep_dir = os.path.join('episodes', ep)
    dossier_path = os.path.join(ep_dir, 'ho_so_tai_lieu', 'case_dossier.json')
    dossier = {}
    if os.path.exists(dossier_path):
        try:
            with open(dossier_path, 'r', encoding='utf-8') as f:
                dossier = json.load(f)
        except Exception:
            pass
            
    if not dossier:
        for f in glob.glob(os.path.join(ep_dir, 'ho_so_tai_lieu', '*case_dossier.json')):
            try:
                with open(f, 'r', encoding='utf-8') as fp:
                    dossier = json.load(fp)
                    break
            except Exception:
                pass

    case_name = dossier.get('case_name', '')
    broadcast_title = dossier.get('broadcast_episode_title', '')
    victim_info = dossier.get('victim', {})
    
    # Check victim string
    v_desc = ""
    v_name = ""
    if isinstance(victim_info, dict):
        v_name = victim_info.get('name', '')
        v_desc = f"{victim_info.get('name', '')} {victim_info.get('role', '')} {victim_info.get('description', '')}"
    elif isinstance(victim_info, list):
        v_names = [v.get('name', '') for v in victim_info if isinstance(v, dict)]
        v_name = ", ".join(v_names)
        v_desc = " ".join(f"{v.get('name', '')} {v.get('role', '')} {v.get('description', '')}" for v in victim_info if isinstance(v, dict))

    # Also check transcript if available
    transcript_text = ""
    for t_file in glob.glob(os.path.join(ep_dir, 'ho_so_tai_lieu', '*transcript.json')):
        try:
            with open(t_file, 'r', encoding='utf-8') as tf:
                t_data = json.load(tf)
                if isinstance(t_data, list):
                    # list of segments
                    transcript_text = " ".join(seg.get('text', '') for seg in t_data[:40]) # first 40 segments (cold open + intro)
                elif isinstance(t_data, dict):
                    transcript_text = t_data.get('text', '')[:2000]
            if transcript_text:
                break
        except Exception:
            pass

    # Check packaging
    pkg_path = os.path.join(ep_dir, 'ho_so_tai_lieu', 'youtube_packaging.json')
    pkg_title = ""
    pkg_desc = ""
    if os.path.exists(pkg_path):
        try:
            with open(pkg_path, 'r', encoding='utf-8') as f:
                pkg_data = json.load(f)
                pkg_title = pkg_data.get('title', '')
                pkg_desc = pkg_data.get('description', '')
        except Exception:
            pass

    full_context = f"{case_name} {broadcast_title} {v_desc} {pkg_title} {pkg_desc} {transcript_text[:1500]}"
    
    # Check victim-specific signals first
    v_age_match = child_age_pattern.findall(v_desc)
    v_kw_match = child_keywords.findall(v_desc)
    
    # Context signals
    ctx_ages = child_age_pattern.findall(full_context)
    ctx_kws = child_keywords.findall(full_context)
    
    is_child_case = False
    reasons = []
    
    if v_age_match:
        is_child_case = True
        reasons.append(f"Victim age: {v_age_match}")
    if v_kw_match:
        is_child_case = True
        reasons.append(f"Victim keyword: {v_kw_match}")
    if ctx_ages:
        # Check if age is under 18
        for a in ctx_ages:
            # Check number or word
            is_child_case = True
            reasons.append(f"Context age: {a}")
    if any(k.lower() in ['pedophile', 'pedophilia', 'elementary school', 'kindergarten', 'daycare', 'abducted child', 'kidnapped child', 'schoolgirl', 'schoolboy', 'little girl', 'little boy'] for k in ctx_kws):
        is_child_case = True
        reasons.append(f"Strong child keywords: {ctx_kws}")

    if is_child_case:
        # Check if rendered
        is_rendered = os.path.exists(os.path.join(ep_dir, 'video_xuat', f'Forensic_Files_{ep}_Remotion_NVENC.mp4')) or \
                      any('Full16x9' in f for f in os.listdir(os.path.join(ep_dir, 'video_xuat')) if os.path.exists(os.path.join(ep_dir, 'video_xuat')))
        
        candidates.append({
            'episode': ep,
            'broadcast_title': broadcast_title or case_name,
            'victim_name': v_name,
            'victim_desc': v_desc,
            'rendered': is_rendered,
            'reasons': list(set(reasons)),
            'context_sample': transcript_text[:300] if transcript_text else pkg_desc[:300]
        })

print(f"Total child-related candidate cases found: {len(candidates)}")
with open('episodes/_batch_reports/child_cases_detected.json', 'w', encoding='utf-8') as f:
    json.dump(candidates, f, ensure_ascii=False, indent=2)

for c in candidates:
    print(f"[{c['episode']}] {c['broadcast_title']} | Victim: {c['victim_name']} | Rendered: {c['rendered']} | Reasons: {c['reasons']}")
