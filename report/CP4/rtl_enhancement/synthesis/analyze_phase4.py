"""Rebuild and validate private Phase 4 analysis from a portable package."""
import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

ROOT=Path(__file__).resolve().parent.parent
sys.dont_write_bytecode=True
sys.path.insert(0,str(ROOT/"verification"))
sys.path.insert(0,str(ROOT/"synthesis"))

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",required=True,type=Path,help="directory for new evidence")
    p.add_argument("--suite",required=True,type=Path,help="existing OSS CAD Suite root")
    args=p.parse_args()
    if not __debug__:
        p.error("assertions required; do not use -O")
    hashes=json.loads((ROOT/"source_hashes.json").read_text())
    for name, expected in hashes.items():
        path=ROOT/name
        if path.resolve()!=path or not path.is_relative_to(ROOT) or sha(path)!=expected:
            p.error(f"source hash mismatch: {name}")
    out=args.out.resolve()/("analysis-"+uuid4().hex[:8])
    out.mkdir(parents=True)
    status={"working_directory":str(Path.cwd()),"validated_input_sha256":hashes,"passed":False}
    try:
        from synthesis import synthesize
        summary=synthesize(args.suite,out)
        with tempfile.TemporaryDirectory(dir=out,prefix="mpl-") as cache:
            os.environ["MPLCONFIGDIR"]=cache
            from figures import produce
            produce(out/"figures",out/"integrated-B/word-level.json")
            from render_svg_audit import audit_path
            audit_path(out/"figures",out/"svg-audit")
        status.update(passed=True,yosys=summary["yosys"],variants=6,figure_pairs=3)
    except Exception as e:
        status["error"]=repr(e)
        raise
    finally:
        (out/"run-status.json").write_text(json.dumps(status,indent=2))
        print(out,flush=True)
    return 0

if __name__=="__main__":
    sys.exit(main())

