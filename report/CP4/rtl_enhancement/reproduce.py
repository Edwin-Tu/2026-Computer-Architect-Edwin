"""Source-build the CP4 RTL verification and synthesis evidence."""
import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parent

def one(path, prefix):
    items = list(path.glob(prefix + "*"))
    if len(items) != 1:
        raise RuntimeError(f"Expected a unique {prefix} output")
    return items[0]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", type=Path, required=True)
    parser.add_argument("--gxx", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("assertions required; do not use -O")
    output = args.out.resolve()
    if output.is_relative_to(ROOT.parent):
        parser.error("choose an output directory outside the formal package")
    session = output / ("cp4-" + uuid4().hex[:8])
    session.mkdir(parents=True)
    common = ["--suite", str(args.suite.resolve()), "--out", str(session)]
    commands = [
        (ROOT/"verification/verify_phase3.py", common + ["--gxx", str(args.gxx.resolve())]),
        (ROOT/"synthesis/analyze_phase4.py", common),
    ]
    start = time.perf_counter()
    for source, flags in commands:
        command = [sys.executable, "-I", "-B", str(source), *flags]
        print(source.name, flush=True)
        subprocess.run(command, cwd=session, check=True)
    rtl = one(session, "rtl-")
    analysis = one(session, "analysis-")
    read = lambda p: json.loads(p.read_text(encoding="utf8"))
    report = read(rtl/"summary.json")
    approved = read(ROOT/"results/verification_summary.json")
    assert report["pass"] and read(analysis/"run-status.json")["passed"]
    for key in ("suites", "observed_unique_inputs", "corpus_simulator_executions",
                "packed_comparisons", "simulator_cross_comparisons", "formal", "four_state"):
        assert report[key] == approved[key], key
    assert {k:v["verification_exit"] for k,v in report["mutations"].items()} == {
        k:v["verification_exit"] for k,v in approved["mutations"].items()}
    validated = read(ROOT/"results/waveform-verified.json")
    assert read(rtl/"waveform-verified.json") == validated
    assert read(analysis/"figures/figure-validation.json")["waveform"] == validated
    def cells(path):
        with path.open(encoding="utf-8-sig",newline="") as fp:
            return {(r["scope"],r["variant"]):int(r["cells"]) for r in csv.DictReader(fp)}
    assert cells(analysis/"CP4_SYNTHESIS_COMPARISON.csv") == cells(ROOT/"results/synthesis_comparison.csv")
    result = dict(passed=True, rtl_run=rtl.name, analysis_run=analysis.name,
                  elapsed_seconds=round(time.perf_counter()-start,3),
                  unique_transactions=report["observed_unique_inputs"],
                  simulator_executions=report["corpus_simulator_executions"],
                  detected_mutations=len(report["mutations"]),
                  waveform_cases=len(validated["samples"]))
    (session/"release_reproduction.json").write_text(json.dumps(result, indent=2)+"\n",encoding="utf8")
    print(session)
    return 0

if __name__ == "__main__":
    sys.exit(main())

