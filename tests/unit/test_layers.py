"""The package layering in docs/architecture.md, enforced: a package may only
import from packages in lower layers (or its own)."""
import ast
import unittest
from pathlib import Path

LAYERS = [
    {"core"},
    {"platform", "state", "manifest", "sources"},
    {"ops"},
    {"modules"},
    {"engine", "inspect"},
    {"doctor", "ui"},
    {"commands"},
    {"cli"},
    {"__main__"},
]
LEVEL = {pkg: n for n, layer in enumerate(LAYERS) for pkg in layer}
ROOT = Path(__file__).resolve().parents[2] / "themer"


class LayersTest(unittest.TestCase):
    def test_imports_only_go_down(self):
        bad = []
        for f in sorted(ROOT.rglob("*.py")):
            rel = f.relative_to(ROOT)
            if rel.name == "__init__.py" and len(rel.parts) == 1:
                continue
            pkg = rel.parts[0].removesuffix(".py")
            self.assertIn(pkg, LEVEL, f"{rel}: package {pkg!r} has no layer in this test")
            for node in ast.walk(ast.parse(f.read_text())):
                names = [node.module] if isinstance(node, ast.ImportFrom) and node.module else \
                    [a.name for a in node.names] if isinstance(node, ast.Import) else []
                for name in names:
                    parts = name.split(".")
                    if parts[0] != "themer" or len(parts) < 2 or parts[1] == pkg:
                        continue
                    if LEVEL.get(parts[1], -1) >= LEVEL[pkg]:
                        bad.append(f"{rel}: {pkg} imports {name}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
