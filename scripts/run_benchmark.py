#!/usr/bin/env python3
"""Run the sequential and multithreaded versions in C and Java, several times
each, and save the median times plus speedup, efficiency and Amdahl's limit.

Usage (from the project folder, after building):
    python3 scripts/run_benchmark.py [submissions_dir] [repeats] [threads...]
Example:
    python3 scripts/run_benchmark.py submissions 5 2 4 8

Output: results/raw_runs.csv (every run) and results/summary.csv (medians).
"""
import csv
import os
import statistics
import subprocess
import sys

DIR = sys.argv[1] if len(sys.argv) > 1 else "submissions"
REPEATS = int(sys.argv[2]) if len(sys.argv) > 2 else 5
THREADS = [int(t) for t in sys.argv[3:]] or [2, 4]

EXE = ".exe" if os.name == "nt" else ""
PROGRAMS = {
    ("C", "sequential"): lambda t: [os.path.join("c", "plag_seq" + EXE), DIR],
    ("C", "multithreaded"): lambda t: [os.path.join("c", "plag_mt" + EXE), DIR, str(t)],
    ("Java", "sequential"): lambda t: ["java", "-cp", "java", "PlagSeq", DIR],
    ("Java", "multithreaded"): lambda t: ["java", "-cp", "java", "PlagMT", DIR, str(t)],
}


def run(cmd):
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    line = [l for l in out.splitlines() if l.startswith("RESULT,")][-1]
    lang, mode, threads, load, compare, total, checksum, suspicious = line.split(",")[1:]
    return {"lang": lang, "mode": mode, "threads": int(threads), "load_ms": float(load),
            "compare_ms": float(compare), "total_ms": float(total),
            "checksum": int(checksum), "suspicious": int(suspicious)}


def main():
    os.makedirs("results", exist_ok=True)
    configs = [(lang, "sequential", 1) for lang in ("C", "Java")]
    configs += [(lang, "multithreaded", t) for lang in ("C", "Java") for t in THREADS]

    raw, summary = [], []
    for lang, mode, t in configs:
        cmd = PROGRAMS[(lang, mode)](t)
        runs = []
        for r in range(REPEATS):
            res = run(cmd)
            res["run"] = r + 1
            runs.append(res)
            print(f"{lang:4} {mode:13} threads={t}  run {r + 1}: total {res['total_ms']:.1f} ms")
        raw += runs
        summary.append({
            "lang": lang, "mode": mode, "threads": t,
            "load_ms": statistics.median(x["load_ms"] for x in runs),
            "compare_ms": statistics.median(x["compare_ms"] for x in runs),
            "total_ms": statistics.median(x["total_ms"] for x in runs),
            "checksum": runs[0]["checksum"], "suspicious": runs[0]["suspicious"],
        })

    # Correctness: every configuration must produce the same checksum and count.
    checks = {(s["checksum"], s["suspicious"]) for s in summary}
    print("\nCorrectness check:", "PASSED (all outputs match)" if len(checks) == 1 else f"FAILED {checks}")

    # Speedup, efficiency and Amdahl's law, per language, against its own sequential time.
    for lang in ("C", "Java"):
        seq = next(s for s in summary if s["lang"] == lang and s["mode"] == "sequential")
        serial_fraction = (seq["total_ms"] - seq["compare_ms"]) / seq["total_ms"]
        for s in summary:
            if s["lang"] != lang:
                continue
            n = s["threads"]
            s["speedup"] = seq["total_ms"] / s["total_ms"]
            s["efficiency_pct"] = s["speedup"] / n * 100
            s["serial_fraction"] = serial_fraction
            s["amdahl_speedup"] = 1 / (serial_fraction + (1 - serial_fraction) / n)

    fields = ["lang", "mode", "threads", "run", "load_ms", "compare_ms", "total_ms", "checksum", "suspicious"]
    with open(os.path.join("results", "raw_runs.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(raw)
    fields = ["lang", "mode", "threads", "load_ms", "compare_ms", "total_ms", "speedup", "efficiency_pct",
              "serial_fraction", "amdahl_speedup", "checksum", "suspicious"]
    with open(os.path.join("results", "summary.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(summary)

    print(f"\n{'Lang':5}{'Mode':14}{'Thr':>4}{'Total ms':>11}{'Speedup':>9}{'Eff %':>8}{'Amdahl':>8}")
    for s in summary:
        print(f"{s['lang']:5}{s['mode']:14}{s['threads']:>4}{s['total_ms']:>11.1f}"
              f"{s['speedup']:>9.2f}{s['efficiency_pct']:>8.1f}{s['amdahl_speedup']:>8.2f}")
    print("\nSaved results/raw_runs.csv and results/summary.csv")


if __name__ == "__main__":
    main()
