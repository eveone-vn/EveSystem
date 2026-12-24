import ast
import sys
from pathlib import Path
from unittest import TestCase


class AloneTests(TestCase):
    def test_uses_only_the_standard_library(self):
        """Phần này có giấy phép riêng, không được dùng code của EveSystem hay thư viện ngoài."""
        allowed = sys.stdlib_module_names | {"scanner"}
        for path in Path(__file__).parents[1].rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Import):
                    names = [item.name for item in node.names]
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    names = [node.module]
                else:
                    continue
                for name in names:
                    self.assertIn(name.split(".")[0], allowed, path)
