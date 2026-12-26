"""Generate the all-in-one Pythonista distribution from modular lab sources."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / 'AI_Hardware_Lab.py'

def build():
    chunks = ['"""AI Hardware Lab v1.2 — standalone Pythonista edition.\nGenerated from lab_core.py, lab_ble.py and hardware_lab.py.\nNo sibling files required. Vendor writes disabled.\n"""\n']
    for name in ('lab_core.py', 'lab_ble.py', 'hardware_lab.py'):
        source = (ROOT / name).read_text(encoding='utf-8')
        lines = [line for line in source.splitlines()
                 if not line.startswith(('from lab_core import ', 'from lab_ble import '))]
        chunks.append('# --- ' + name + ' ---\n' + '\n'.join(lines) + '\n')
    content = '\n'.join(chunks)
    compile(content, str(OUTPUT), 'exec')
    OUTPUT.write_text(content, encoding='utf-8')

if __name__ == '__main__':
    build()
