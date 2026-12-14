import re
from pathlib import Path

root = Path(r"E:\AI PROJECT\NASA")
text = (root / "ASTRA_Implementation_Architecture.md").read_text(encoding="utf-8")
blocks = re.findall(r"^```mermaid\n(.*?)^```\s*$", text, re.M | re.S)
out = root / ".architecture-work" / "mermaid"
out.mkdir(exist_ok=True)
for index, body in enumerate(blocks, 1):
    (out / f"diagram-{index:02d}.mmd").write_text(body, encoding="utf-8")
print(f"extracted {len(blocks)} Mermaid diagrams")
