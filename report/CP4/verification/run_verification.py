
"""Run the distributed CP4 model and structural verification suites."""
import os
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
suites = ("verify_design.py", "verify_formal.py", "verify_revision.py", "test_pipeline.py",
          "test_targeted.py", "test_learning_examples.py", "check_svg.py")
if sys.flags.optimize:
    raise SystemExit("Run without -O so assertions remain active.")
for suite in suites:
    print(f"== {suite} ==", flush=True)
    code = subprocess.run([sys.executable, "-E", "-s", "-B", str(here/suite)], cwd=here,
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}).returncode
    print(f"{suite}: exit {code}",flush=True)
    if code:
        raise SystemExit(1)
print(f"PASS: {len(suites)} suites")
