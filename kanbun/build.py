"""src/ の元データをテンプレートに埋め込み、index.html を作る。"""
from pathlib import Path

root = Path(__file__).parent
read = lambda name: (root / "src" / name).read_text(encoding="utf-8").strip()

html = (root / "src" / "template.html").read_text(encoding="utf-8")
html = html.replace("__KUKEI__", read("kukei.txt")).replace("__GOKU__", read("goku.txt"))
(root / "index.html").write_text(html, encoding="utf-8")
print("index.html:", len(read("kukei.txt").splitlines()), "句形 /", len(read("goku.txt").splitlines()), "重要語")
