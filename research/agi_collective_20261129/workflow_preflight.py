"""Fail-closed entrypoint validation for isolated AGI experiments."""
import argparse
import ast
from pathlib import Path
import tempfile
import unittest

def validate(root, entry):
    root=Path(root).resolve()
    p=Path(entry)
    if p.parent.resolve()!=root or p.is_symlink() or p.suffix!=".py":
        raise ValueError("entrypoint outside allowed directory or invalid type")
    if not p.is_file() or p.stat().st_size==0:
        raise ValueError("missing or empty entrypoint")
    source=p.read_bytes()
    compile(source,str(p),"exec")
    return p

class Checks(unittest.TestCase):
    def test_original_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"assistant_eval.py"
            p.write_text("print('ok')\n")
            self.assertEqual(validate(d,p),p)
            with self.assertRaises(ValueError):validate(d,Path(d)/"hybrid_eval.py")
    def test_syntax(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"assistant_eval.py";p.write_text("def broken(\n")
            with self.assertRaises(SyntaxError):validate(d,p)
    def test_empty(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"assistant_eval.py";p.touch()
            with self.assertRaises(ValueError):validate(d,p)
    def test_outside(self):
        with tempfile.TemporaryDirectory() as d,tempfile.TemporaryDirectory() as other:
            p=Path(other)/"assistant_eval.py";p.write_text("pass")
            with self.assertRaises(ValueError):validate(d,p)
    def test_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"actual.py";p.write_text("pass")
            link=Path(d)/"assistant_eval.py";link.symlink_to(p)
            with self.assertRaises(ValueError):validate(d,link)
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--root",required=True)
    parser.add_argument("--entry",required=True)
    args=parser.parse_args()
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():raise SystemExit(1)
    validate(args.root,args.entry)
    print("ENTRYPOINT_PREFLIGHT_PASSED negative_checks=5",flush=True)
