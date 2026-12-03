import json

transcript_path = r'C:\Users\hanh\.gemini\antigravity\brain\4f9fa5f9-e494-486b-83b0-dd01fec24b86\.system_generated\logs\transcript.jsonl'
with open(transcript_path, 'r', encoding='utf-8') as f:
    for idx, line in enumerate(f):
        if idx == 5121:
            data = json.loads(line)
            tc = data['tool_calls'][0]
            cmd = tc['args']['CommandLine']
            with open('scripts/extracted_cmd_5121.py', 'w', encoding='utf-8') as out:
                out.write(cmd)
            print('Saved scripts/extracted_cmd_5121.py')
