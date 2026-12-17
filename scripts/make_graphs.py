#!/usr/bin/env python3
"""Draw the performance graphs from results/summary.csv.
Needs matplotlib:  pip install matplotlib
Output: results/execution_time.png and results/speedup.png
"""
import csv
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

rows = list(csv.DictReader(open(os.path.join("results", "summary.csv"))))
for r in rows:
    r["threads"] = int(r["threads"])
    for k in ("total_ms", "speedup", "amdahl_speedup"):
        r[k] = float(r[k])

colors = {"C": "#2a6fdb", "Java": "#e0702b"}

# 1) Execution time vs number of threads (sequential shown as 1 thread)
plt.figure(figsize=(7, 4.5))
for lang in ("C", "Java"):
    data = sorted((r for r in rows if r["lang"] == lang), key=lambda r: r["threads"])
    plt.plot([r["threads"] for r in data], [r["total_ms"] / 1000 for r in data],
             marker="o", label=lang, color=colors[lang])
plt.xlabel("Number of threads (1 = sequential)")
plt.ylabel("Execution time (s)")
plt.title("Execution time vs number of threads")
plt.xticks(sorted({r["threads"] for r in rows}))
plt.grid(alpha=0.3)
plt.legend()
plt.tight_layout()
plt.savefig(os.path.join("results", "execution_time.png"), dpi=150)

# 2) Speedup vs number of threads, with the ideal line and Amdahl's limit
plt.figure(figsize=(7, 4.5))
threads = sorted({r["threads"] for r in rows})
plt.plot(threads, threads, linestyle="--", color="gray", label="Ideal (linear)")
for lang in ("C", "Java"):
    data = sorted((r for r in rows if r["lang"] == lang), key=lambda r: r["threads"])
    plt.plot([r["threads"] for r in data], [r["speedup"] for r in data],
             marker="o", label=f"{lang} measured", color=colors[lang])
    plt.plot([r["threads"] for r in data], [r["amdahl_speedup"] for r in data],
             linestyle=":", color=colors[lang], label=f"{lang} Amdahl limit")
plt.xlabel("Number of threads")
plt.ylabel("Speedup (sequential time / parallel time)")
plt.title("Speedup vs number of threads")
plt.xticks(threads)
plt.grid(alpha=0.3)
plt.legend()
plt.tight_layout()
plt.savefig(os.path.join("results", "speedup.png"), dpi=150)
print("Saved results/execution_time.png and results/speedup.png")
