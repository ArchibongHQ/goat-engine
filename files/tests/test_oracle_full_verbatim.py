import pathlib, py_compile, tempfile, unittest
from oracle_full_plumbing import FULL, verify_hashes, import_roots

class OracleFullVerbatimTest(unittest.TestCase):
    def test_409_hashes(self):
        result = verify_hashes()
        self.assertEqual(result["count"], 409)
        self.assertEqual(result["bad"], [])
    def test_python_compiles(self):
        with tempfile.TemporaryDirectory() as td:
            for path in FULL.rglob("*.py"):
                py_compile.compile(str(path), cfile=str(pathlib.Path(td) / (path.name + "c")), doraise=True)
    def test_roots_exist(self):
        for root in import_roots():
            self.assertTrue(pathlib.Path(root).exists(), root)
if __name__ == "__main__":
    unittest.main()
