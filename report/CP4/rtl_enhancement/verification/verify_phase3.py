"""Run comprehensive CP4 verification from any working directory."""
import argparse
import collections
import csv
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "verification"))
from reference import (BOUNDARIES, MASK32, OUTPUTS, RANDOM_PER_SEED, SEEDS,
                       boundary_cases, decoder_cases, expected, fields, mutation_cases,
                       operation, pack, randomized_cases, register_cases, signed32,
                       unpack, waveform_cases)

MUTATIONS = {
    "M1_min_mux": ("signed_lt ? operand_a : operand_b",
                   "signed_lt ? operand_b : operand_a"),
    "M2_unsigned": ("difference[31] ^ subtraction_overflow",
                    "(operand_a < operand_b)"),
    "M3_decode": ("HISTORICAL_MIN = 32'h0000_000b",
                  "HISTORICAL_MIN = 32'h0000_200b"),
    "M4_x0": ("valid && reg_write && (rd != 5'd0)", "valid && reg_write"),
    "M5_valid": ("valid && reg_write && (rd != 5'd0)",
                 "reg_write && (rd != 5'd0)"),
}
REPORTS = {
    "decoder": "CP4_DECODER_EXHAUSTIVE_RESULTS.csv",
    "register": "CP4_REGISTER_FIELD_VERIFICATION.csv",
    "boundary": "CP4_BOUNDARY_TEST_RESULTS.csv",
    "random": "CP4_DIFFERENTIAL_TEST_RESULTS.csv",
}

def digest(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()

def save_json(path, data):
    path.write_text(json.dumps(data, indent=2), encoding="utf8")

def write_inputs(path, cases):
    with path.open("w", encoding="ascii", newline="\n") as fp:
        for case in cases:
            fp.write(" ".join(f"{v:x}" for v in case.inputs()) + "\n")

def records(path, size):
    data = path.read_text(encoding="ascii", errors="replace")
    rows = re.findall(r"^ROW (\d+) ([0-9a-fxz]+)\s*$", data, re.M | re.I)
    totals = re.findall(r"^COUNT (\d+)\s*$", data, re.M)
    if totals != [str(size)] or len(rows) != size:
        raise ValueError(f"{path}: expected {size} complete simulator records, got {len(rows)}; {totals=}")
    for index, (row, word) in enumerate(rows, start=1):
        if int(row) != index or len(word) != 24:
            raise ValueError(f"{path}: invalid simulator record {index}")
    return [word.lower() for _, word in rows]

def difference(case, observed):
    target = pack(expected(case))
    return {
        "case": case.name, "inputs": [f"{x:08x}" for x in case.inputs()],
        "expected_word": target, "observed_word": observed,
        "expected": unpack(target), "observed": unpack(observed),
        "different_fields": [key for key, value in unpack(target).items()
                             if unpack(observed).get(key) != value],
    }

def compare_mutation(log, result):
    try:
        cases = mutation_cases()
        actual = records(log, len(cases))
    except (OSError, ValueError) as error:
        save_json(result, {"infrastructure_error": str(error)})
        return 2
    for index, (case, observation) in enumerate(zip(cases, actual, strict=True), 1):
        if observation != pack(expected(case)):
            save_json(result, {"verification_exit": 1, "first_transaction": index,
                               **difference(case, observation)})
            return 1
    save_json(result, {"verification_exit": 0, "transactions": len(cases)})
    return 0

class ToolRun:
    def __init__(self, out, suite, gxx):
        self.out = out
        self.suite = suite
        self.gxx = gxx
        self.runtime = suite / "share/verilator"
        self.commands = []
        self.env = dict(os.environ)
        self.env.update(PATH=os.pathsep.join(map(str, [suite / "bin", suite / "lib",
                                                        gxx.parent, os.environ.get("PATH", "")])),
                        VERILATOR_ROOT=str(self.runtime), TEMP=str(out), TMP=str(out))

    def tool(self, name):
        return self.suite / "bin" / (name + (".exe" if os.name == "nt" else ""))

    def run(self, label, argv, limit=90, native=False, allowed=(0,)):
        argv = list(map(str, argv))
        env = self.env
        if native:
            env = {**env, "PATH": str(self.gxx.parent) + os.pathsep + env["PATH"]}
        path = self.out / (label + ".log")
        start = time.perf_counter()
        with path.open("wb") as log:
            try:
                result = subprocess.run(argv, cwd=self.out, env=env, stdout=log,
                                        stderr=subprocess.STDOUT, timeout=limit)
                code = result.returncode
            except subprocess.TimeoutExpired:
                log.write(b"\nTIMEOUT\n")
                code = "timeout"
            except OSError as error:
                log.write(str(error).encode())
                code = "launch_error"
        self.commands.append(dict(label=label, argv=argv, cwd=str(self.out),
                                  exit_code=code, seconds=round(time.perf_counter()-start, 4),
                                  timeout_seconds=limit, native_dll_priority=native))
        save_json(self.out / "commands.json", self.commands)
        print(label, code, flush=True)
        if code not in allowed:
            raise RuntimeError(f"{label}: exit {code}; see {path}")
        return path, code

    def build_icarus(self, label, rtl):
        image = self.out / (label + ".vvp")
        self.run(label + "-build", [self.tool("iverilog"), "-g2012", "-Wall",
                                   "-s", "tb_phase3", "-o", image, rtl, ROOT / "verification/tb_phase3.sv"])
        return [self.tool("vvp"), image]

    def build_verilator(self):
        obj = self.out / "obj"
        self.run("verilator-translate", [self.tool("verilator_bin"), "--cc", "--exe", "--main",
                 "--timing", "--top-module", "tb_phase3", "--Mdir", obj,
                 ROOT / "rtl/cp4_min_execute.sv", ROOT / "verification/tb_phase3.sv"])
        include = self.runtime / "include"
        program = self.out / ("tb_verilator.exe" if os.name == "nt" else "tb_verilator")
        generated = sorted(obj.glob("Vtb_phase3*.cpp"))
        if not generated:
            raise RuntimeError("No freshly generated Verilator C++ sources")
        self.run("verilator-native-build", [self.gxx, "-std=c++20", "-O1", "-pthread",
                 "-I" + str(obj), "-I" + str(include), "-I" + str(include / "vltstd"),
                 "-DVM_TIMING=1", "-DVL_TIME_CONTEXT", *generated,
                 *(include / n for n in ("verilated.cpp", "verilated_threads.cpp", "verilated_timing.cpp")),
                 "-o", program], limit=180, native=True)
        return [program]

def coverage(cases):
    by_op = {}
    for case in cases:
        valid, word, a, b, pc = case.inputs()
        k = operation(word)
        counts = by_op.setdefault(k, collections.Counter())
        rd = expected(case)[3]
        tags = [case.mode, "valid" if valid else "invalid", "x0_dest" if not rd else "nonzero_dest"]
        if a == b:
            tags.append("equal_operands")
        if (signed32(a) < 0) != (signed32(b) < 0):
            tags.append("mixed_sign_operands")
        if pc + 4 > MASK32:
            tags.append("pc_wrap")
        if expected(case)[16]:
            tags.append("write_enabled")
        counts.update(["total", *tags])
    return by_op

def compare_corpus(groups, first, second, csv_dir):
    start = 0
    results = {}
    failures = []
    full_keys = set()
    for group, cases in groups.items():
        mismatch = cross_mismatch = 0
        recognition = collections.Counter()
        overlaps = collections.Counter()
        with (csv_dir / REPORTS[group]).open("w", encoding="utf-8-sig", newline="") as fp:
            writer = csv.writer(fp)
            writer.writerow(["row", "label", "seed", "category", "operation", "valid", "word",
                             "opcode", "funct3", "funct7", "rs1", "rs2", "rd", "a", "b", "pc",
                             "expected_packed", "icarus_packed", "verilator_packed", "pass"])
            for pos, case in enumerate(cases):
                actual_a, actual_b = first[start+pos], second[start+pos]
                target_fields = expected(case)
                target = pack(target_fields)
                passed = target == actual_a == actual_b
                mismatch += int(not passed)
                cross_mismatch += int(actual_a != actual_b)
                if not passed and len(failures) < 12:
                    failures.append({"suite": group, "row": pos+1, "verilator_word": actual_b,
                                     **difference(case, actual_a if actual_a != target else actual_b)})
                v, w, a, b, pc = case.inputs()
                r1, r2, rd = target_fields[1:4]
                recognition[operation(w)] += 1
                full_keys.add(case.inputs())
                if group == "register":
                    flags = {"rd_x0": rd == 0, "rs1_x0": r1 == 0, "rs2_x0": r2 == 0,
                             "rd_eq_rs1": rd == r1, "rd_eq_rs2": rd == r2,
                             "rs1_eq_rs2": r1 == r2, "all_equal": rd == r1 == r2}
                    overlaps.update(k for k, hit in flags.items() if hit)
                writer.writerow([pos+1, case.name, "" if case.seed is None else f"{case.seed:08x}",
                                 case.mode, operation(w), v, f"{w:08x}", *fields(w), r1, r2, rd,
                                 f"{a:08x}", f"{b:08x}", f"{pc:08x}", target, actual_a, actual_b, passed])
        results[group] = {"cases": len(cases), "passed": len(cases)-mismatch,
                          "mismatches": mismatch, "simulator_disagreements": cross_mismatch,
                          "operation_counts": dict(recognition)}
        if overlaps:
            results[group]["overlap_counts"] = dict(overlaps)
        start += len(cases)
    return results, failures, len(full_keys)

def vcd_check(path, wave):
    scope = []
    signal_ids = {}
    trace = {}
    data = {}
    timestamp = 0
    timescale = ""
    for raw in path.read_text(encoding="ascii").splitlines():
        line = raw.strip()
        if line.startswith("$scope "):
            scope.append(line.split()[2])
        elif line.startswith("$upscope"):
            scope.pop()
        elif line.startswith("$var "):
            tokens = line.split()
            signal_ids[".".join([*scope, tokens[4]])] = tokens[3]
        elif line == "1ps":
            timescale = line
        elif line.startswith("#"):
            trace[timestamp] = data.copy()
            timestamp = int(line[1:])
        elif re.fullmatch(r"[01xXzZ]\S+", line):
            data[line[1:]] = line[0]
        elif re.fullmatch(r"b[01xXzZ]+ \S+", line):
            value, id_code = line[1:].split()
            data[id_code] = value
    trace[timestamp] = data.copy()
    assert timescale == "1ps"
    required = ("instr", "valid", "operand_a", "operand_b", "signed_lt", "min_value",
                "wb_data", "alu_control", "rd", "reg_write", "wb_enable", "pc", "pc_plus4")
    ids = {key: signal_ids["tb_phase3." + ("dut." if key == "min_value" else "") + key]
           for key in required}
    snapshots = []
    for pos, case in enumerate(wave):
        signal_values = {key: int(trace[pos*1000][code], 2) for key, code in ids.items()}
        outputs = dict(zip((n for n, _ in OUTPUTS), expected(case), strict=True))
        valid, word, a, b, pc = case.inputs()
        want = dict(instr=word, valid=valid, operand_a=a, operand_b=b, pc=pc,
                    min_value=min(signed32(a), signed32(b)) & MASK32)
        want.update({key: outputs[key] for key in required if key not in want})
        if signal_values != want:
            raise ValueError(f"VCD {case.name} at {pos}ns: got {signal_values}, wanted {want}")
        snapshots.append({"case": case.name, "time_ps": pos*1000, "signals": signal_values})
    transitions = {key: sum(x["signals"][key] != y["signals"][key]
                            for x, y in zip(snapshots, snapshots[1:])) for key in required}
    assert all(transitions.values()), transitions
    return {"timescale": timescale, "samples": snapshots, "transitions": transitions}

def replay_proof(tools):
    proof = (ROOT / "verification/prove.ys").read_text().replace("@ROOT@", ROOT.as_posix())
    path = tools.out / "prove.ys"
    path.write_text(proof, encoding="ascii")
    log, _ = tools.run("yosys-proof", [tools.tool("yosys"), "-s", path])
    assert "SAT proof finished - no model found: SUCCESS!" in log.read_text()
    header = f'read_verilog -sv "{(ROOT/"rtl/cp4_min_execute.sv").as_posix()}" '
    header += f'"{(ROOT/"verification/cp4_execute_miter.sv").as_posix()}"\n'
    checks = [("MIN", "00b5050b", 1, 1), ("ADD", "00b50533", 1, 1),
              ("SLT", "00b52533", 1, 1), ("official_min", "00b5250b", 1, 0),
              ("invalid_slot", "00b5050b", 0, 0), ("x0", "00b5000b", 1, 0)]
    witness = tools.out / "witness.ys"
    lines = [header, "prep -top cp4_execute_miter -flatten\n"]
    for _, word, valid, enable in checks:
        lines.append(f"sat -set instr 32'h{word} -set valid {valid} -set correct 1 "
                     f"-set dut.wb_enable {enable} -show instr -show valid "
                     "-show dut.supported -show dut.wb_enable -show correct\n")
    witness.write_text("".join(lines), encoding="ascii")
    log, _ = tools.run("yosys-witness", [tools.tool("yosys"), "-s", witness])
    assert log.read_text().count("SAT solving finished - model found:") == len(checks)
    return {"proof": True, "input_bits": 129, "witnesses": [label for label, *_ in checks]}

def execute(args):
    seeds_manifest = json.loads((ROOT / "source_hashes.json").read_text())
    for name, expected_hash in seeds_manifest.items():
        path = ROOT / name
        assert path.resolve() == path and path.is_relative_to(ROOT)
        if digest(path) != expected_hash:
            raise ValueError(f"Source hash mismatch: {name}")
    out = args.out.resolve() / ("rtl-" + uuid4().hex[:8])
    out.mkdir(parents=True)
    tools = ToolRun(out, args.suite.resolve(), args.gxx.resolve())
    total_start = time.perf_counter()
    summary = {"launch_directory": str(Path.cwd()), "source_sha256": seeds_manifest,
               "seeds": list(SEEDS), "random_per_seed": RANDOM_PER_SEED}
    try:
        for name, opts in (("iverilog", ["-V"]), ("vvp", ["-V"]),
                           ("verilator_bin", ["--version"]), ("yosys", ["-V"])):
            tools.run(name + "-version", [tools.tool(name), *opts])
        tools.run("gxx-version", [tools.gxx, "--version"], native=True)
        groups = {"decoder": decoder_cases(), "register": register_cases(),
                  "boundary": boundary_cases(), "random": randomized_cases()}
        full = [case for cases in groups.values() for case in cases]
        assert [len(group) for group in groups.values()] == [131072, 32768, 507, 12288]
        assert len(BOUNDARIES) == 13
        icarus = tools.build_icarus("iverilog", ROOT / "rtl/cp4_min_execute.sv")
        verilator = tools.build_verilator()
        write_inputs(out / "corpus.hex", full)
        one, _ = tools.run("iverilog-corpus", [*icarus, "+INPUT=corpus.hex"])
        two, _ = tools.run("verilator-corpus", [*verilator, "+INPUT=corpus.hex"], native=True)
        data = records(one, len(full)), records(two, len(full))
        stats, failures, unique = compare_corpus(groups, *data, out)
        summary.update(suites=stats, observed_unique_inputs=unique, corpus_transactions=len(full),
                       corpus_simulator_executions=2*len(full),
                       packed_comparisons=2*len(full), field_values_compared=2*len(full)*len(OUTPUTS),
                       simulator_cross_comparisons=len(full), random_coverage=coverage(groups["random"]),
                       failures=failures)
        if failures:
            first = failures[0]["inputs"]
            (out / "minimal_failure.hex").write_text(" ".join(first) + "\n", encoding="ascii")
            raise RuntimeError("Corpus mismatch; minimal_failure.hex reproduces first mismatch")
        if any(item["mismatches"] for item in stats.values()):
            raise RuntimeError("Unexpected differential mismatch")
        corpus_hash = digest(out / "corpus.hex")
        repeated = [*decoder_cases(), *register_cases(), *boundary_cases(), *randomized_cases()]
        write_inputs(out / "corpus-regenerated.hex", repeated)
        assert digest(out / "corpus-regenerated.hex") == corpus_hash
        summary["corpus_sha256"] = corpus_hash
        wave = waveform_cases()
        write_inputs(out / "wave.hex", wave)
        snapshots = []
        for suffix in ("a", "b"):
            log, _ = tools.run("wave-" + suffix, [*icarus, "+INPUT=wave.hex", "+VCD=wave-" + suffix + ".vcd"])
            assert records(log, len(wave)) == [pack(expected(case)) for case in wave]
            snapshots.append(vcd_check(out / ("wave-" + suffix + ".vcd"), wave))
        assert snapshots[0] == snapshots[1]
        save_json(out / "waveform-verified.json", snapshots[0])
        summary["waveform"] = {"matched_replays": 2, "cases_per_replay": len(wave),
                               "canonical_sha256": digest(out / "waveform-verified.json"),
                               "signals": list(snapshots[0]["transitions"])}
        log, _ = tools.run("four-state", [*icarus, "+FOUR_STATE"])
        assert "FOUR_COUNT 7" in log.read_text()
        summary["four_state"] = 7
        cases = mutation_cases()
        write_inputs(out / "mutation.hex", cases)
        log, _ = tools.run("mutation-baseline", [*icarus, "+INPUT=mutation.hex"])
        assert records(log, len(cases)) == [pack(expected(case)) for case in cases]
        summary["mutations"] = {}
        source = (ROOT / "rtl/cp4_min_execute.sv").read_text()
        for name, (before, after) in MUTATIONS.items():
            assert source.count(before) == 1
            patched = source.replace(before, after)
            subdir = out / name
            subdir.mkdir()
            rtl = subdir / "cp4_min_execute.sv"
            rtl.write_text(patched, encoding="ascii")
            diff = difflib.unified_diff(source.splitlines(True), patched.splitlines(True),
                                        fromfile="baseline", tofile=name)
            (subdir / "change.diff").write_text("".join(diff), encoding="ascii")
            image = tools.build_icarus(name, rtl)
            log, _ = tools.run(name + "-simulate", [*image, "+INPUT=mutation.hex"])
            report = subdir / "first-failure.json"
            _, code = tools.run(name + "-check", [sys.executable, "-I", "-B",
                                ROOT / "verification/verify_phase3.py", "--compare-mutation", log, report],
                                allowed=(0, 1))
            if code != 1:
                raise RuntimeError(f"{name} survived")
            failure = json.loads(report.read_text())
            summary["mutations"][name] = {"source_sha256": digest(rtl), "from": before, "to": after,
                                          "compile_exit": 0, "simulation_exit": 0,
                                          "verification_exit": code, **failure}
        summary["formal"] = replay_proof(tools)
        summary["pass"] = True
    except (AssertionError, OSError, ValueError, RuntimeError) as error:
        summary.update({"pass": False, "error": repr(error)})
        print(repr(error), file=sys.stderr)
    finally:
        summary["runtime_seconds"] = round(time.perf_counter() - total_start, 4)
        save_json(out / "summary.json", summary)
        print(out)
    return 0 if summary["pass"] else 1

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="directory for new evidence")
    parser.add_argument("--suite", type=Path, help="existing OSS CAD Suite root")
    parser.add_argument("--gxx", type=Path, help="existing C++20 compiler")
    parser.add_argument("--compare-mutation", nargs=2, type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.compare_mutation:
        return compare_mutation(*args.compare_mutation)
    if not args.suite or not args.gxx or not args.out:
        parser.error("provide --suite, --gxx, and --out")
    if not __debug__:
        parser.error("assertions required; do not use -O")
    return execute(args)

if __name__ == "__main__":
    sys.exit(main())

