#!/usr/bin/env python3
"""Generate a synthetic set of student submissions (C-like source files).

Most files are independent random programs. A few groups are "plagiarized":
they copy another submission and then rename variables, change numbers,
or insert/delete a few lines, the way students usually hide copying.

The output is fully deterministic for a given seed, so the Java and C
programs always read exactly the same input.

Usage: python3 generate_submissions.py [num_files] [out_dir] [seed]
"""
import os
import random
import re
import sys

NUM_FILES = int(sys.argv[1]) if len(sys.argv) > 1 else 200
OUT_DIR = sys.argv[2] if len(sys.argv) > 2 else "submissions"
SEED = int(sys.argv[3]) if len(sys.argv) > 3 else 2026

rng = random.Random(SEED)

NAMES = ["sum", "total", "count", "idx", "num", "val", "res", "tmp", "arr",
         "data", "n", "m", "k", "x", "y", "z", "acc", "best", "cur", "prev",
         "left", "right", "mid", "key", "size", "len", "avg", "maxv", "minv",
         "score", "grade", "item", "node", "head", "tail", "flag", "step"]
TYPES = ["int", "long", "double", "float", "char"]


def name():
    return rng.choice(NAMES) + rng.choice(["", "1", "2", "_a", "_b", "Val", "Num"])


def expr(depth=0):
    if depth > 1 or rng.random() < 0.4:
        return rng.choice([name(), str(rng.randint(0, 100))])
    return f"{expr(depth + 1)} {rng.choice(['+', '-', '*', '/', '%'])} {expr(depth + 1)}"


def cond():
    return f"{name()} {rng.choice(['<', '>', '<=', '>=', '==', '!='])} {expr(1)}"


def stmt(depth):
    r = rng.random()
    pad = "    " * depth
    if depth < 3 and r < 0.15:
        body = [stmt(depth + 1) for _ in range(rng.randint(1, 3))]
        v = name()
        return (f"{pad}for (int {v} = 0; {v} < {expr(1)}; {v}++) {{\n"
                + "".join(body) + f"{pad}}}\n")
    if depth < 3 and r < 0.30:
        body = [stmt(depth + 1) for _ in range(rng.randint(1, 3))]
        return f"{pad}if ({cond()}) {{\n" + "".join(body) + f"{pad}}}\n"
    if depth < 3 and r < 0.38:
        body = [stmt(depth + 1) for _ in range(rng.randint(1, 2))]
        return f"{pad}while ({cond()}) {{\n" + "".join(body) + f"{pad}}}\n"
    if r < 0.55:
        return f"{pad}{rng.choice(TYPES)} {name()} = {expr()};\n"
    if r < 0.65:
        return f'{pad}printf("%d\\n", {name()});\n'
    return f"{pad}{name()} {rng.choice(['=', '+=', '-=', '*='])} {expr()};\n"


def function():
    fname = rng.choice(["solve", "compute", "process", "helper", "calc",
                        "check", "find", "update", "sortArr", "readInput"])
    fname += str(rng.randint(1, 99))
    params = ", ".join(f"{rng.choice(TYPES)} {name()}" for _ in range(rng.randint(0, 3)))
    body = "".join(stmt(1) for _ in range(rng.randint(3, 6)))
    ret = rng.choice(TYPES)
    return f"{ret} {fname}({params}) {{\n{body}    return {expr()};\n}}\n\n"


def program():
    src = "#include <stdio.h>\n\n"
    src += "".join(function() for _ in range(rng.randint(2, 3)))
    src += "int main() {\n" + "".join(stmt(1) for _ in range(rng.randint(3, 6)))
    src += "    return 0;\n}\n"
    return src


def disguise(src):
    """Copy a program but try to hide it: rename variables, change numbers,
    and insert or delete a few lines."""
    rename = {n: n + rng.choice(["X", "Tmp", "_v", "Q"]) for n in rng.sample(NAMES, 10)}
    lines = src.split("\n")
    out = []
    for line in lines:
        for old, new in rename.items():
            line = re.sub(rf"\b{old}\b", new, line)
        if rng.random() < 0.08 and "{" not in line and "}" not in line and line.strip():
            continue  # delete a line
        out.append(line)
        if rng.random() < 0.08 and line.endswith(";"):
            out.append(f"    int {name()} = {rng.randint(0, 9)}; // extra")
    return "\n".join(out)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    files = [program() for _ in range(NUM_FILES)]
    # Plant plagiarism: about 5% of the files are disguised copies of another file.
    planted = []
    for _ in range(max(1, NUM_FILES // 20)):
        src_i, dst_i = rng.sample(range(NUM_FILES), 2)
        files[dst_i] = disguise(files[src_i])
        planted.append((min(src_i, dst_i), max(src_i, dst_i)))
    for i, src in enumerate(files):
        with open(os.path.join(OUT_DIR, f"sub_{i:03d}.c"), "w", newline="\n") as f:
            f.write(src)
    with open(os.path.join(OUT_DIR, "planted_pairs.txt"), "w", newline="\n") as f:
        for a, b in sorted(planted):
            f.write(f"sub_{a:03d}.c sub_{b:03d}.c\n")
    print(f"Generated {NUM_FILES} files in {OUT_DIR}/ ({len(planted)} planted copies)")


if __name__ == "__main__":
    main()
