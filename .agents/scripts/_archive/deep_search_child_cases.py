import os
import json
import glob
import re

child_age_pattern = re.compile(r'\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|[1-9]|1[0-7])[- ](?:year|month)[- ]old\b', re.IGNORECASE)

episodes = sorted([d for d in os.listdir('episodes') if os.path.isdir(os.path.join('episodes', d)) and not d.startswith('_') and not d.startswith('.')])

detailed_matches = []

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
    suspect_info = dossier.get('suspect', {})
    
    # Check victim details
    v_text = json.dumps(victim_info, ensure_ascii=False) if victim_info else ""
    s_text = json.dumps(suspect_info, ensure_ascii=False) if suspect_info else ""
    d_text = json.dumps(dossier, ensure_ascii=False)
    
    # Read full transcript
    full_transcript = ""
    for t_file in glob.glob(os.path.join(ep_dir, 'ho_so_tai_lieu', '*transcript.json')):
        try:
            with open(t_file, 'r', encoding='utf-8') as tf:
                t_data = json.load(tf)
                if isinstance(t_data, list):
                    full_transcript = " ".join(seg.get('text', '') for seg in t_data)
                elif isinstance(t_data, dict):
                    full_transcript = t_data.get('text', '')
            if full_transcript:
                break
        except Exception:
            pass

    # Find all mentions of ages under 18 in victim info or full transcript
    v_ages = child_age_pattern.findall(v_text)
    t_ages = child_age_pattern.findall(full_transcript)
    
    # Specific keywords
    has_pedophile = bool(re.search(r'\b(pedophile|pedophilia|child molester|sexual abuse of a child)\b', full_transcript + d_text, re.I))
    has_child_victim_phrase = bool(re.search(r'\b(abducted child|child was abducted|kidnapped child|murder of (?:a|the) (?:child|young girl|young boy|little girl|little boy|toddler|baby|infant)|young victim)\b', full_transcript + d_text, re.I))
    
    # Filter ages that specifically refer to the victim
    is_direct_child_victim = False
    details = []
    
    if v_ages:
        is_direct_child_victim = True
        details.append(f"Victim dossier age: {v_ages}")
        
    # Check if transcript mentions child victim
    if has_child_victim_phrase or has_pedophile:
        details.append(f"Child victim / pedophile keywords found in transcript/dossier")
        
    # Look for patterns like "X-year-old [Victim Name]" or "[Victim Name], X years old"
    v_name = ""
    if isinstance(victim_info, dict):
        v_name = victim_info.get('name', '')
    elif isinstance(victim_info, list):
        v_name = ", ".join(v.get('name', '') for v in victim_info if isinstance(v, dict))

    if v_name:
        for name_part in v_name.split():
            if len(name_part) > 3 and name_part.lower() not in ['state', 'case', 'murder', 'investigation']:
                m = re.findall(rf'(\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|[1-9]|1[0-7])[- ](?:year|month)[- ]old\b[^.]{{0,40}}{name_part}|{name_part}[^.]{{0,40}}\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|[1-9]|1[0-7])[- ](?:year|month)[- ]old\b)', full_transcript, re.I)
                if m:
                    is_direct_child_victim = True
                    details.append(f"Transcript links age to name: {m[:2]}")

    if is_direct_child_victim or v_ages or has_child_victim_phrase:
        detailed_matches.append({
            'ep': ep,
            'title': broadcast_title or case_name,
            'case_name': case_name,
            'victim_name': v_name,
            'victim_info': victim_info,
            'details': details,
            'v_ages': v_ages,
            't_ages': list(set(t_ages[:10])),
            'suspect': suspect_info.get('name') if isinstance(suspect_info, dict) else str(suspect_info)[:50]
        })

print(f"Found {len(detailed_matches)} direct child victim / child crime episodes:")
for m in detailed_matches:
    print(f"\n[{m['ep']}] {m['title']}")
    print(f"  Victim: {m['victim_name']}")
    print(f"  Victim Info: {m['victim_info']}")
    print(f"  Suspect: {m['suspect']}")
    print(f"  Details: {m['details']}")
