#!/usr/bin/env python3
"""Desktop GUI for the Multithreaded Code Plagiarism Detector.

The GUI does not do the detection itself. It runs the four real programs
(C / Java, sequential / multithreaded), reads what they print, and shows it.
Only the side-by-side window re-implements the tokenizer and the LCS in Python,
because it has to know WHICH tokens matched in order to highlight them.

Run:  python gui.py        (or double-click run_gui.bat)
"""
import csv
import ctypes
import glob
import os
import queue
import re
import shutil
import statistics
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure
except ImportError:
    Figure = None

ROOT = os.path.dirname(os.path.abspath(__file__))
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
EXE = ".exe" if os.name == "nt" else ""
BENCH_REPEATS = 3

# ---------------------------------------------------------------- colours
BG, CARD, INK, MUTED, LINE = "#f3f5f8", "#ffffff", "#191919", "#5f6672", "#d9dde3"
BLUE, ORANGE, GREEN, RED = "#257de0", "#f47230", "#008a17", "#dc3c3d"
LANG_COLOR = {"C": BLUE, "Java": ORANGE}
THREAD_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]


# ================================================================ running the programs
PROGRAMS = {
    # (language, mode): (file that must exist, build command)
    ("C", "sequential"): (os.path.join("c", "plag_seq" + EXE), r"gcc -O2 -pthread -o c\plag_seq.exe c\plag_seq.c"),
    ("C", "multithreaded"): (os.path.join("c", "plag_mt" + EXE), r"gcc -O2 -pthread -o c\plag_mt.exe c\plag_mt.c"),
    ("Java", "sequential"): (os.path.join("java", "PlagSeq.class"), r"javac java\*.java"),
    ("Java", "multithreaded"): (os.path.join("java", "PlagMT.class"), r"javac java\*.java"),
}


def program_env():
    """The C programs need libwinpthread-1.dll, which sits next to gcc. Add that
    folder to PATH in case this window was opened before gcc was installed."""
    env = os.environ.copy()
    if os.name == "nt" and not shutil.which("gcc"):
        pattern = os.path.join(env.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages",
                               "BrechtSanders.WinLibs*", "mingw64", "bin")
        for folder in glob.glob(pattern) + [r"C:\mingw64\bin", r"C:\msys64\ucrt64\bin", r"C:\msys64\mingw64\bin"]:
            if os.path.isdir(folder):
                env["PATH"] = folder + os.pathsep + env.get("PATH", "")
                break
    return env


def build_command(lang, mode, folder, threads):
    path, build = PROGRAMS[(lang, mode)]
    if not os.path.exists(os.path.join(ROOT, path)):
        raise RuntimeError(f"{path} was not found.\n\nBuild it first, from the project folder:\n\n    {build}")
    if lang == "C":
        cmd = [os.path.join(ROOT, path), folder]
    else:
        if not shutil.which("java"):
            raise RuntimeError("java was not found on PATH.\n\nInstall a JDK from https://adoptium.net")
        cmd = ["java", "-cp", "java", "PlagSeq" if mode == "sequential" else "PlagMT", folder]
    return cmd + ([str(threads)] if mode == "multithreaded" else [])


def parse_output(text):
    """Turn the printed report into a dictionary (format: print_report in common.h)."""
    result = [l for l in text.splitlines() if l.startswith("RESULT,")]
    if not result:
        raise RuntimeError("The program did not print a RESULT line. Output was:\n\n" + text[:800])
    lang, mode, threads, load, compare, total, checksum, suspicious = result[-1].split(",")[1:]
    files, pairs = re.search(r"Files: (\d+) \| Pairs compared: (\d+)", text).groups()
    top = re.findall(r"^\s*\d+\. (\S.*?)  (\S.*?)  (\d+\.\d)%", text, re.M)
    return {"lang": lang, "mode": mode, "threads": int(threads), "load": float(load), "compare": float(compare),
            "total": float(total), "checksum": int(checksum), "suspicious": int(suspicious),
            "files": int(files), "pairs": int(pairs), "top": [(a, b, float(s)) for a, b, s in top], "text": text}


# ================================================================ tokenizer + LCS (same rules as common.h)
KEYWORDS = set("""auto break case char const continue default do double else enum extern float for goto if int
long register return short signed sizeof static struct switch typedef union unsigned void volatile while
include printf""".split())
TOKEN_RE = re.compile(r"""(?P<space>[ \t\n\v\f\r]+)
  | (?P<comment>//[^\n]*|/\*.*?(?:\*/|\Z))
  | (?P<string>"(?:\\.|[^"\\])*(?:"|\Z|\\\Z))
  | (?P<word>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<number>[0-9][A-Za-z0-9_.]*)
  | (?P<other>.)""", re.X | re.S)


def tokenize(src):
    """Return (tokens, comments). A token is (code, start, end, text)."""
    tokens, comments = [], []
    for m in TOKEN_RE.finditer(src):
        kind, text = m.lastgroup, m.group()
        if kind == "space":
            continue
        if kind == "comment":
            comments.append((m.start(), m.end()))
            continue
        code = {"string": "STR", "number": "NUM"}.get(kind, text)
        if kind == "word" and text not in KEYWORDS:
            code = "ID"
        # C and Java read bytes, so one non-ASCII character counts once per byte
        for _ in range(len(text.encode("utf-8")) if kind == "other" else 1):
            tokens.append((code, m.start(), m.end(), text))
    return tokens, comments


def lcs_table(a, b):
    table = [[0] * (len(b) + 1)]
    for x in a:
        prev, row = table[-1], [0]
        for j, y in enumerate(b, 1):
            row.append(prev[j - 1] + 1 if x == y else max(prev[j], row[-1]))
        table.append(row)
    return table


def lcs_matches(a, b):
    """LCS length and the matched index pairs (i, j) of two lists of (code, text).

    Many alignments can have the same maximum length. A match is worth BIG, plus 1
    if the text is also equal, so the length is still the true LCS but the
    highlighting pairs up identical text whenever it can."""
    BIG = 1_000_000
    table = [[0] * (len(b) + 1)]
    for code, text in a:
        prev, row = table[-1], [0]
        for j, (code2, text2) in enumerate(b, 1):
            best = prev[j] if prev[j] > row[-1] else row[-1]
            if code == code2:
                best = max(best, prev[j - 1] + BIG + (text == text2))
            row.append(best)
        table.append(row)
    out, i, j = [], len(a), len(b)
    while i and j:
        if table[i][j] == table[i - 1][j]:
            i -= 1
        elif table[i][j] == table[i][j - 1]:
            j -= 1
        else:
            out.append((i - 1, j - 1))
            i, j = i - 1, j - 1
    return table[-1][-1] // BIG, out[::-1]


def per_mille(lcs, n, m):
    return 2 * lcs * 1000 // (n + m) if n + m else 0


def similarity_bar(percent, width=24):
    """Text bar for the table; the last block can be partial, e.g. ███▌"""
    eighths = round(percent / 100 * width * 8)
    return "█" * (eighths // 8) + " ▏▎▍▌▋▊▉"[eighths % 8].strip()


def read_source(path):
    with open(path, "rb") as f:
        data = f.read()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    return text.replace("\r\n", "\n")


# ================================================================ machine information
def machine_info():
    info = {"cpu": "Unknown CPU", "cores": None, "logical": os.cpu_count()}
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "$c=@(Get-CimInstance Win32_Processor);$c[0].Name;"
             "($c|Measure-Object NumberOfCores -Sum).Sum;($c|Measure-Object NumberOfLogicalProcessors -Sum).Sum"],
            capture_output=True, text=True, timeout=40, creationflags=NO_WINDOW).stdout.split("\n")
        info = {"cpu": out[0].strip(), "cores": int(out[1]), "logical": int(out[2])}
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    return info


# ================================================================ side-by-side window
class PairWindow(tk.Toplevel):
    MAX_CELLS = 4_000_000

    def __init__(self, app, folder, name_a, name_b):
        super().__init__(app)
        self.app, k = app, app.k
        self.sources = [read_source(os.path.join(folder, n)) for n in (name_a, name_b)]
        self.parsed = [tokenize(s) for s in self.sources]
        ta, tb = (p[0] for p in self.parsed)
        self.matches = None
        if len(ta) * len(tb) <= self.MAX_CELLS:
            lcs, self.matches = lcs_matches([(t[0], t[3]) for t in ta], [(t[0], t[3]) for t in tb])
            sim = per_mille(lcs, len(ta), len(tb))
            head = f"{sim // 10}.{sim % 10}% similar"
            formula = f"2 × LCS ÷ (|A| + |B|)  =  2 × {lcs} ÷ ({len(ta)} + {len(tb)})"
        else:
            sim, head, formula = 0, "Files too large to highlight", ""

        self.title(f"{name_a}  vs  {name_b}")
        self.geometry(f"{int(1120 * k)}x{int(690 * k)}")
        self.configure(bg=BG)
        top = ttk.Frame(self, padding=(14, 12, 14, 6))
        top.pack(fill="x")
        ttk.Label(top, text=head, style="Big.TLabel").pack(side="left")
        if sim >= 700:
            tk.Label(top, text=" SUSPICIOUS  ≥ 70% ", bg=RED, fg="white", font=app.f_bold).pack(side="left", padx=12)
        ttk.Label(top, text=formula, style="Muted.TLabel").pack(side="left", padx=6)
        self.as_tokens = tk.BooleanVar()
        ttk.Checkbutton(top, text="Show what the program sees (tokens)", variable=self.as_tokens,
                        command=self.render).pack(side="right")

        legend = ttk.Frame(self, padding=(14, 0, 14, 8))
        legend.pack(fill="x")
        for color, text in (("#ffe2a8", "Same token, different text (renamed variable / changed number)"),
                            ("#f9c6c6", "Only in this file (added or deleted)"),
                            ("#e4e7ec", "Comment (ignored)")):
            tk.Label(legend, bg=color, width=3).pack(side="left", padx=(0, 5))
            ttk.Label(legend, text=text).pack(side="left", padx=(0, 18))

        body = ttk.Frame(self, padding=(14, 0, 14, 14))
        body.pack(fill="both", expand=True)
        body.rowconfigure(1, weight=1)
        self.texts = []
        for col, name in enumerate((name_a, name_b)):
            body.columnconfigure(col, weight=1, uniform="half")
            ttk.Label(body, text=name, style="Head.TLabel").grid(row=0, column=col, sticky="w", padx=4, pady=(0, 4))
            frame = tk.Frame(body, bg=LINE, padx=1, pady=1)
            frame.grid(row=1, column=col, sticky="nsew", padx=(0, 6) if col == 0 else (6, 0))
            text = tk.Text(frame, wrap="none", font=app.f_code, bg=CARD, fg=INK, bd=0, padx=8, pady=6)
            bar = ttk.Scrollbar(frame, command=text.yview)
            text.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
            text.pack(fill="both", expand=True)
            text.tag_configure("num", foreground="#9aa1ac")
            text.tag_configure("renamed", background="#ffe2a8")
            text.tag_configure("only", background="#f9c6c6")
            text.tag_configure("comment", background="#e4e7ec", foreground=MUTED)
            self.texts.append(text)
        self.render()

    def render(self):
        status = [{}, {}]
        if self.matches is not None:
            for side in (0, 1):
                status[side] = dict.fromkeys(range(len(self.parsed[side][0])), "only")
            for i, j in self.matches:
                same = self.parsed[0][0][i][3] == self.parsed[1][0][j][3]
                status[0][i] = status[1][j] = "" if same else "renamed"
        for side, widget in enumerate(self.texts):
            src, (tokens, comments) = self.sources[side], self.parsed[side]
            spans = [(s, e, status[side].get(n, ""), code) for n, (code, s, e, _) in enumerate(tokens)]
            spans += [(s, e, "comment", None) for s, e in comments]
            spans.sort(key=lambda x: x[0])
            pieces, pos = [], 0                      # (text, tag) pieces covering the whole file
            for s, e, tag, code in spans:
                if s < pos:
                    continue
                pieces.append((src[pos:s], ""))
                shown = src[s:e] if not self.as_tokens.get() else ("" if code is None else code)
                pieces.append((shown, tag))
                pos = e
            pieces.append((src[pos:], ""))
            widget.configure(state="normal")
            widget.delete("1.0", "end")
            line = 1
            widget.insert("end", f"{line:>3}  ", "num")
            for text, tag in pieces:
                for n, part in enumerate(text.split("\n")):
                    if n:
                        line += 1
                        widget.insert("end", "\n")
                        widget.insert("end", f"{line:>3}  ", "num")
                    if part:
                        widget.insert("end", part, tag)
            widget.configure(state="disabled")


# ================================================================ "How it works" slides
# (title, English bullets, Arabic speaking notes, drawing method)
SLIDES = [
    ("1. The problem",
     ["An instructor has 200 submissions and wants to know who copied from whom.",
      "Every file is compared with every other file: n(n−1)/2 = 200 × 199 ÷ 2 = 19,900 comparisons.",
      "Each comparison is CPU work and does not depend on the others, so it suits threads."],
     "عندنا 200 ملف، وكل ملف لازم يتقارن بكل الملفات التانية.\n"
     "العدد كبير: 19,900 مقارنة.\n"
     "مفيش مقارنة محتاجة نتيجة مقارنة تانية، عشان كده نقدر نقسمهم.",
     "draw_pairs"),
    ("2. Tokenizing: see through the disguise",
     ["Comments and spaces are thrown away.",
      "Every variable name becomes the same token (ID), every number becomes NUM.",
      "So renaming variables or adding comments does not hide copying."],
     "الطالب اللي بينقل بيغيّر أسماء المتغيرات ويزوّد تعليقات.\n"
     "البرنامج بيشيل التعليقات، وبيحوّل أي اسم متغير لنفس الرمز.\n"
     "فالكودين اللي شكلهم مختلف بيطلعوا نفس الحاجة بالظبط.",
     "draw_tokens"),
    ("3. Similarity with LCS",
     ["LCS = Longest Common Subsequence: the longest list of tokens found in both files in the same order.",
      "similarity = 2 × LCS ÷ (|A| + |B|).   70% or more is reported as suspicious.",
      "Each cell needs only the row above it, so two rows (prev, cur) are enough memory."],
     "بندوّر على أطول تسلسل مشترك بين الملفين بنفس الترتيب.\n"
     "لو الرمزين زي بعض بناخد الخانة اللي فوق على الشمال ونزوّد واحد.\n"
     "لو مختلفين بناخد الأكبر من فوق أو من الشمال.",
     "draw_lcs"),
    ("4. Splitting the work between threads",
     ["The list of pairs is cut into equal contiguous blocks, one block per thread.",
      "Thread t compares pairs from  P × t ÷ N  up to  P × (t+1) ÷ N.",
      "This is data parallelism. Change “Threads” in the top bar and the picture changes."],
     "كل خيط بياخد جزء متساوي من قايمة المقارنات.\n"
     "ده اسمه تقسيم بيانات: نفس الشغل على بيانات مختلفة.\n"
     "غيّر عدد الخيوط من فوق قدام الدكتور والرسمة هتتغير.",
     "draw_blocks"),
    ("5. Shared data and the mutex",
     ["Token arrays are shared but only READ, so they need no lock.",
      "Each thread has its own LCS rows and its own local totals, and writes only its own result slots.",
      "Only adding to the shared totals is a critical section: once per thread, inside a lock."],
     "القراءة من كذا خيط في نفس الوقت مفيهاش مشكلة.\n"
     "المشكلة لما اتنين يكتبوا في نفس المتغير، ممكن إضافة منهم تضيع.\n"
     "كل خيط بيجمع لوحده، وفي الآخر يقفل القفل مرة واحدة ويضيف.",
     "draw_mutex"),
    ("6. Pthreads in C, Thread in Java",
     ["Same algorithm and same input in both languages; only the thread API is different.",
      "join makes main wait until every thread has finished before printing the report.",
      "All versions must print the same checksum, which shows no update was lost."],
     "نفس الفكرة في اللغتين، والفرق في الأوامر بس.\n"
     "البرنامج الأساسي بيستنى كل الخيوط تخلص قبل ما يطبع.\n"
     "لو المجموع واحد في كل النسخ يبقى مفيش حاجة ضاعت.",
     "draw_api"),
    ("7. Speedup, efficiency and Amdahl's law",
     ["Speedup = T_sequential ÷ T_parallel.     Efficiency = speedup ÷ threads.",
      "Amdahl: limit = 1 ÷ (f + (1 − f) ÷ N), where f is the serial part (reading and tokenizing files).",
      "Amdahl assumes N real cores. Hyper-threads share a core, so they add less than a full core."],
     "التسريع يعني بقينا أسرع كام مرة من النسخة العادية.\n"
     "الجزء اللي مش بيتقسم، زي قراية الملفات، بيحط حد أقصى للتسريع.\n"
     "كمان عدد الأنوية الحقيقية في الجهاز بيحدد هنوصل لفين.",
     "draw_speedup"),
]


# ================================================================ main window
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.k = max(1.0, self.winfo_fpixels("1i") / 96)      # display scaling (1.25 = 125%)
        self.title("Multithreaded Code Plagiarism Detector: Java vs C")
        w, h = int(1200 * self.k), int(750 * self.k)
        x = max(0, (self.winfo_screenwidth() - w) // 2)
        y = max(0, (self.winfo_screenheight() - h) // 2 - int(30 * self.k))
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.minsize(int(1120 * self.k), int(690 * self.k))
        self.configure(bg=BG)

        self.f_body, self.f_bold = ("Segoe UI", 10), ("Segoe UI", 10, "bold")
        self.f_code = ("Consolas", 10)
        self.queue = queue.Queue()
        self.runs, self.runs_folder = [], None
        self.csv_rows, self.perf_source = None, "runs"
        self.machine = {"cpu": "detecting…", "cores": None, "logical": os.cpu_count()}
        self.proc, self.busy, self.closing = None, False, False
        self.slide = 0

        self.make_styles()
        self.make_top_bar()
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=14, pady=(0, 6))
        self.make_results_tab()
        self.make_pairs_tab()
        self.make_performance_tab()
        self.make_explain_tab()
        self.make_status_bar()
        self.charts_old = True
        self.tabs.bind("<<NotebookTabChanged>>", lambda e: self.charts_old and self.refresh_performance())
        self.refresh_file_lists()
        self.refresh_results()
        self.refresh_performance()
        self.show_slide(0)

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        threading.Thread(target=lambda: self.queue.put(("machine", machine_info())), daemon=True).start()
        self.after(80, self.poll)

    # ------------------------------------------------------------ look
    def make_styles(self):
        s, k = ttk.Style(self), self.k
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=INK, font=self.f_body)
        s.configure("Card.TFrame", background=CARD)
        s.configure("Card.TLabel", background=CARD)
        s.configure("Muted.TLabel", foreground=MUTED)
        s.configure("CardMuted.TLabel", background=CARD, foreground=MUTED)
        s.configure("Head.TLabel", font=("Segoe UI", 11, "bold"))
        s.configure("Big.TLabel", font=("Segoe UI", 18, "bold"))
        s.configure("Slide.TLabel", background=CARD, font=("Segoe UI", 18, "bold"))
        s.configure("TButton", padding=(int(9 * k), int(5 * k)), background="#e6eaf0", bordercolor=LINE,
                    lightcolor="#e6eaf0", darkcolor="#e6eaf0", focuscolor=BLUE)
        s.map("TButton", background=[("disabled", "#eef0f3"), ("active", "#d7dde6")],
              foreground=[("disabled", "#a3a9b3")])
        s.configure("Primary.TButton", background="#1b64be", foreground="white", font=self.f_bold,
                    lightcolor="#1b64be", darkcolor="#1b64be", bordercolor="#1b64be")
        s.map("Primary.TButton", background=[("disabled", "#b9c7da"), ("active", "#1757ac")],
              foreground=[("disabled", "#f3f5f8")])
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", padding=(int(18 * k), int(8 * k)), font=("Segoe UI", 11), background="#e6eaf0")
        s.map("TNotebook.Tab", background=[("selected", CARD)], foreground=[("selected", "#1757ac")],
              padding=[("selected", (int(18 * k), int(8 * k)))])
        s.configure("Treeview", rowheight=int(29 * k), background=CARD, fieldbackground=CARD, borderwidth=0)
        s.configure("Treeview.Heading", font=self.f_bold, background="#e9edf2", padding=(4, int(6 * k)), relief="flat")
        s.map("Treeview", background=[("selected", "#cce3fd")], foreground=[("selected", INK)])
        for field in ("TEntry", "TSpinbox", "TCombobox"):
            s.configure(field, fieldbackground=CARD, bordercolor="#b9c0ca", padding=int(4 * k))
            s.map(field, fieldbackground=[("readonly", CARD)])
        s.configure("TScrollbar", background="#cdd3dc", troughcolor="#eef0f3", bordercolor="#eef0f3",
                    lightcolor="#cdd3dc", darkcolor="#cdd3dc", arrowcolor=MUTED)
        s.map("TScrollbar", background=[("disabled", "#eef0f3")])
        s.configure("Horizontal.TProgressbar", background=BLUE, troughcolor="#dfe4ea", bordercolor=BG)

    def make_top_bar(self):
        bar = ttk.Frame(self, padding=(14, 12, 14, 10))
        bar.pack(fill="x")
        row = ttk.Frame(bar)
        row.pack(fill="x")
        ttk.Label(row, text="Submissions folder").pack(side="left")
        self.folder = tk.StringVar(value="submissions")
        ttk.Entry(row, textvariable=self.folder, width=46, state="readonly").pack(side="left", padx=(8, 6))
        ttk.Button(row, text="Browse…", command=self.pick_folder).pack(side="left")
        ttk.Label(row, text="Threads").pack(side="left", padx=(26, 8))
        self.threads = tk.IntVar(value=4)
        ttk.Spinbox(row, from_=1, to=8, width=4, textvariable=self.threads, state="readonly",
                    command=self.draw_slide).pack(side="left")

        row = ttk.Frame(bar)
        row.pack(fill="x", pady=(10, 0))
        self.run_buttons = []

        def add(text, command, style="TButton", pad=6):
            b = ttk.Button(row, text=text, command=command, style=style)
            b.pack(side="left", padx=(0, pad))
            self.run_buttons.append(b)
        add("▶  Run all 4", self.run_all, "Primary.TButton", 14)
        add("Run C seq", lambda: self.start([("C", "sequential")]))
        add("Run C MT", lambda: self.start([("C", "multithreaded")]))
        add("Run Java seq", lambda: self.start([("Java", "sequential")]))
        add("Run Java MT", lambda: self.start([("Java", "multithreaded")]), pad=14)
        add("Benchmark (1/2/4 threads)", self.run_benchmark)

    def make_status_bar(self):
        bar = ttk.Frame(self, padding=(14, 2, 14, 10))
        bar.pack(fill="x", side="bottom", before=self.tabs)
        self.progress = ttk.Progressbar(bar, length=int(220 * self.k), mode="determinate")
        self.progress.pack(side="right")
        self.status = tk.StringVar(value="Ready. Press “Run all 4” to start.")
        ttk.Label(bar, textvariable=self.status).pack(side="left")

    def make_table(self, parent, columns, height):
        """columns: list of (id, heading, width, anchor)"""
        holder = ttk.Frame(parent)
        tree = ttk.Treeview(holder, columns=[c[0] for c in columns], show="headings", height=height)
        for cid, text, width, anchor in columns:
            tree.heading(cid, text=text, anchor=anchor)
            tree.column(cid, width=int(width * self.k), minwidth=int(40 * self.k), anchor=anchor)
        bar = ttk.Scrollbar(holder, command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)
        return holder, tree

    # ------------------------------------------------------------ tab: results
    def make_results_tab(self):
        tab = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(tab, text="Results")
        row = ttk.Frame(tab)
        row.pack(fill="x", pady=(0, 10))
        self.check_label = tk.Label(row, font=("Segoe UI", 12, "bold"), fg="white", padx=14, pady=6)
        self.check_label.pack(side="left")
        self.check_detail = ttk.Label(row, style="Muted.TLabel")
        self.check_detail.pack(side="left", padx=12)
        self.clear_button = ttk.Button(row, text="Clear results", command=self.clear_runs)
        self.clear_button.pack(side="right")
        holder, self.results = self.make_table(tab, [
            ("lang", "Language", 80, "w"), ("mode", "Mode", 120, "w"), ("threads", "Threads", 70, "e"),
            ("load", "Load (ms)", 90, "e"), ("compare", "Compare (ms)", 110, "e"), ("total", "Total (ms)", 100, "e"),
            ("speedup", "Speedup", 85, "e"), ("eff", "Efficiency", 90, "e"),
            ("checksum", "Checksum", 100, "e"), ("susp", "Suspicious", 90, "e")], 9)
        holder.pack(fill="both", expand=True)
        self.results.bind("<<TreeviewSelect>>", self.show_raw_output)
        ttk.Label(tab, text="Program output of the selected run", style="Head.TLabel").pack(anchor="w", pady=(10, 4))
        self.raw = tk.Text(tab, height=10, font=self.f_code, bg=CARD, fg=INK, bd=0, padx=10, pady=8,
                           highlightthickness=1, highlightbackground=LINE, state="disabled")
        self.raw.pack(fill="both", expand=True)

    def sequential_run(self, lang):
        return next((r for r in reversed(self.runs) if r["lang"] == lang and r["mode"] == "sequential"), None)

    def refresh_results(self):
        self.results.delete(*self.results.get_children())
        for n, r in enumerate(self.runs):
            seq = self.sequential_run(r["lang"])
            speed = eff = "–"
            if seq:
                value = seq["total"] / r["total"]
                speed, eff = f"{value:.2f}×", f"{value / r['threads'] * 100:.0f}%"
            self.results.insert("", "end", iid=str(n), values=(
                r["lang"], r["mode"], r["threads"], f"{r['load']:,.1f}", f"{r['compare']:,.1f}",
                f"{r['total']:,.1f}", speed, eff, r["checksum"], r["suspicious"]))
        answers = {(r["checksum"], r["suspicious"], tuple(r["top"])) for r in self.runs}
        if len(self.runs) < 2:
            self.check_label.configure(text="No comparison yet", bg="#7a828e")
            self.check_detail.configure(text="Run at least two versions to check that they give the same answer.")
        elif len(answers) == 1:
            self.check_label.configure(text="✓ All checksums match", bg=GREEN)
            self.check_detail.configure(
                text=f"{len(self.runs)} runs gave the same checksum, suspicious count and top-10 list.")
        else:
            self.check_label.configure(text="✗ Results do NOT match", bg=RED)
            self.check_detail.configure(text="At least one run gave a different answer.")
        if self.runs:
            last = str(len(self.runs) - 1)
            self.results.selection_set(last)
            self.results.see(last)
        else:
            self.show_raw_output()

    def show_raw_output(self, _event=None):
        chosen = self.results.selection()
        self.raw.configure(state="normal")
        self.raw.delete("1.0", "end")
        self.raw.insert("1.0", self.runs[int(chosen[0])]["text"] if chosen else "Nothing has been run yet.")
        self.raw.configure(state="disabled")

    def clear_runs(self):
        self.runs = []
        self.refresh_all()

    # ------------------------------------------------------------ tab: top pairs
    def make_pairs_tab(self):
        tab = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(tab, text="Top pairs")
        self.pairs_title = ttk.Label(tab, style="Head.TLabel")
        self.pairs_title.pack(anchor="w")
        self.pairs_note = ttk.Label(tab, style="Muted.TLabel")
        self.pairs_note.pack(anchor="w", pady=(2, 8))
        holder, self.pairs = self.make_table(tab, [
            ("rank", "#", 40, "e"), ("a", "File A", 150, "w"), ("b", "File B", 150, "w"),
            ("sim", "Similarity", 90, "e"), ("bar", "", 330, "w"), ("planted", "Known copy?", 130, "w")], 10)
        holder.pack(fill="both", expand=True)
        self.pairs.tag_configure("suspicious", foreground="#a31d1e")
        self.pairs.tag_configure("normal", foreground=INK)
        self.pairs.bind("<Double-1>", self.open_selected_pair)
        self.pairs.bind("<Return>", self.open_selected_pair)

        row = ttk.Frame(tab)
        row.pack(fill="x", pady=(10, 0))
        ttk.Button(row, text="Open selected pair side by side", style="Primary.TButton",
                   command=self.open_selected_pair).pack(side="left")
        ttk.Label(row, text="or compare any two files:").pack(side="left", padx=(24, 8))
        self.any_a, self.any_b = ttk.Combobox(row, width=20), ttk.Combobox(row, width=20)
        self.any_a.pack(side="left", padx=(0, 6))
        self.any_b.pack(side="left", padx=(0, 6))
        ttk.Button(row, text="Compare", command=lambda: self.open_pair(self.any_a.get(), self.any_b.get())
                   ).pack(side="left")

    def folder_path(self):
        return os.path.join(ROOT, self.folder.get())      # join keeps an absolute path as it is

    def refresh_file_lists(self):
        try:
            names = sorted(n for n in os.listdir(self.folder_path()) if n.endswith(".c"))
        except OSError:
            names = []
        for box, pos in ((self.any_a, 0), (self.any_b, 1)):
            box.configure(values=names)
            box.set(names[pos] if len(names) > pos else "")
        return names

    def planted_pairs(self):
        try:
            with open(os.path.join(self.folder_path(), "planted_pairs.txt"), encoding="utf-8") as f:
                return {frozenset(line.split()) for line in f if line.strip()}
        except OSError:
            return set()

    def refresh_pairs(self):
        self.pairs.delete(*self.pairs.get_children())
        if not self.runs:
            self.pairs_title.configure(text="Most similar pairs")
            self.pairs_note.configure(text="Run any version to fill this table.")
            return
        run, planted = self.runs[-1], self.planted_pairs()
        found = 0
        for n, (a, b, sim) in enumerate(run["top"], 1):
            known = frozenset((a, b)) in planted
            found += known
            self.pairs.insert("", "end", iid=str(n), tags=("suspicious" if sim >= 70 else "normal",), values=(
                n, a, b, f"{sim:.1f}%", similarity_bar(sim), "planted ✓" if known else ""))
        title = f"{run['suspicious']} suspicious pairs (≥ 70%) out of {run['pairs']:,} compared"
        if planted:
            title += f"   |   {found} of {len(planted)} planted copies are in this list"
        self.pairs_title.configure(text=title)
        note = "Double-click a pair to see both files side by side."
        if run["suspicious"] > len(run["top"]):
            note = f"The programs print only the top {len(run['top'])} pairs. " + note
        self.pairs_note.configure(text=note)

    def open_selected_pair(self, event=None):
        if event is not None and event.type == tk.EventType.ButtonPress and not self.pairs.identify_row(event.y):
            return
        chosen = self.pairs.selection()
        if not chosen:
            messagebox.showinfo("Choose a pair", "Run a version, then click a row in the table first.", parent=self)
            return
        a, b, _ = self.runs[-1]["top"][int(chosen[0]) - 1]
        self.open_pair(a, b)

    def open_pair(self, a, b):
        if not a or not b:
            messagebox.showinfo("Choose two files", "Choose a file in both boxes first.", parent=self)
            return None
        try:
            return PairWindow(self, self.folder_path(), a, b)
        except OSError as e:
            messagebox.showerror("Cannot read the file", str(e), parent=self)
            return None

    # ------------------------------------------------------------ tab: performance
    def make_performance_tab(self):
        tab = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(tab, text="Performance")
        row = ttk.Frame(tab)
        row.pack(fill="x", pady=(0, 8))
        ttk.Button(row, text=r"Load results\summary.csv", command=self.load_summary).pack(side="left")
        self.use_runs_button = ttk.Button(row, text="Use my runs", command=self.use_runs)
        self.use_runs_button.pack(side="left", padx=6)
        self.perf_note = ttk.Label(row, style="Muted.TLabel")
        self.perf_note.pack(side="left", padx=10)
        if Figure is None:
            ttk.Label(tab, text="The charts need matplotlib.  Install it with:   python -m pip install matplotlib",
                      style="Head.TLabel").pack(pady=40)
            self.figure = None
            return
        self.figure = Figure(figsize=(10, 4.6), dpi=96 * self.k, facecolor=CARD, layout="tight")
        self.perf_table = ttk.Label(tab, font=self.f_code, justify="left")
        self.perf_table.pack(side="bottom", anchor="w", pady=(8, 0))
        self.chart = FigureCanvasTkAgg(self.figure, master=tab)
        self.chart.get_tk_widget().pack(fill="both", expand=True)

    def performance_rows(self):
        """{language: {threads: median total}}, {language: serial fraction}, repeats"""
        times, serial, repeats = {}, {}, {}
        if self.perf_source == "csv":
            for r in self.csv_rows:
                times.setdefault(r["lang"], {})[int(r["threads"])] = float(r["total_ms"])
                if r["mode"] == "sequential":
                    serial[r["lang"]] = float(r["serial_fraction"])
            return times, serial, repeats
        groups = {}
        for r in self.runs:
            if r["mode"] == "sequential" or r["threads"] > 1:       # 1 thread = the sequential program
                groups.setdefault((r["lang"], r["threads"]), []).append(r)
        for (lang, t), rs in groups.items():
            times.setdefault(lang, {})[t] = statistics.median(r["total"] for r in rs)
            repeats[(lang, t)] = len(rs)
            if t == 1:
                total, compare = times[lang][1], statistics.median(r["compare"] for r in rs)
                serial[lang] = max(0.0, (total - compare) / total)
        return times, serial, repeats

    def refresh_performance(self):
        if self.figure is None:
            return
        self.charts_old = self.tabs.index("current") != 2
        if self.charts_old:                                 # redrawn when the tab is opened
            return
        times, serial, repeats = self.performance_rows()
        if self.perf_source == "csv":
            note = r"Showing results\summary.csv (the saved benchmark)."
        elif times:
            low, high = min(repeats.values()), max(repeats.values())
            note = "Showing your runs: " + (f"median of {low}" if low == high else f"median of {low} to {high}") + \
                   (" run" if high == 1 else " runs") + " per bar."
        else:
            note = "No data yet. Press “Benchmark”, or load the saved results."
        self.perf_note.configure(text=note)
        self.figure.clear()
        if not times:
            self.perf_table.configure(text="")
            self.chart.draw_idle()
            return
        left, right = self.figure.subplots(1, 2)
        all_threads = sorted({t for d in times.values() for t in d})
        langs = [l for l in ("C", "Java") if l in times]

        width = 0.34
        for n, lang in enumerate(langs):
            xs = [i + (n - (len(langs) - 1) / 2) * (width + 0.03) for i, t in enumerate(all_threads) if t in times[lang]]
            ys = [times[lang][t] / 1000 for t in all_threads if t in times[lang]]
            bars = left.bar(xs, ys, width, color=LANG_COLOR[lang], label=lang)
            left.bar_label(bars, fmt="%.2f", padding=2, fontsize=9, color=INK)
        left.set_xticks(range(len(all_threads)), ["1 (sequential)" if t == 1 else str(t) for t in all_threads])
        left.set(title="Execution time (lower is better)", xlabel="Threads", ylabel="Seconds")

        speed_langs = [l for l in langs if 1 in times[l]]
        axis = sorted(set(all_threads) | {1})
        if speed_langs and len(axis) > 1:
            right.plot(axis, axis, "--", color="#8a919c", lw=1.5, label="Ideal")
            for lang in speed_langs:
                f, ts = serial.get(lang, 0), sorted(times[lang])
                right.plot(axis, [1 / (f + (1 - f) / t) for t in axis], ":", lw=2, color=LANG_COLOR[lang],
                           label=f"{lang} Amdahl limit (f = {f * 100:.1f}%)")
                ys = [times[lang][1] / times[lang][t] for t in ts]
                right.plot(ts, ys, "-o", lw=2, ms=7, color=LANG_COLOR[lang], label=f"{lang} measured")
            cores = self.machine["cores"]
            if cores and 1 < cores <= max(axis):
                right.axvline(cores, color="#8a919c", lw=1)
                right.annotate(f"{cores} physical cores", (cores, 1), xytext=(5, 2), textcoords="offset points",
                               fontsize=9, color=MUTED)
            right.set_xticks(axis)
            right.legend(fontsize=9, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2)
        else:
            right.text(0.5, 0.5, "Run a sequential and a multithreaded\nversion to see the speedup",
                       ha="center", va="center", color=MUTED, transform=right.transAxes)
            right.set_xticks([])
            right.set_yticks([])
        right.set(title="Speedup (higher is better)", xlabel="Threads", ylabel="T sequential ÷ T parallel")
        for ax in (left, right):
            ax.set_facecolor(CARD)
            ax.title.set_fontweight("bold")
            ax.spines[["top", "right"]].set_visible(False)
            ax.spines[["left", "bottom"]].set_color("#c2c2c2")
            ax.tick_params(colors=MUTED, labelsize=9)
            ax.grid(axis="y", color="#e7e7e7", lw=0.8)
            ax.set_axisbelow(True)
        left.margins(y=0.16)
        if len(langs) > 1:
            left.legend(frameon=False, fontsize=9)
        self.chart.draw_idle()

        lines = [f"{'Language':<10}{'Threads':>8}{'Total ms':>12}{'Speedup':>10}{'Efficiency':>12}{'Amdahl':>9}"]
        for lang in langs:
            for t in sorted(times[lang]):
                speed = eff = amdahl = "-"
                if 1 in times[lang]:
                    value, f = times[lang][1] / times[lang][t], serial.get(lang, 0)
                    speed, eff, amdahl = f"{value:.2f}", f"{value / t * 100:.1f}%", f"{1 / (f + (1 - f) / t):.2f}"
                lines.append(f"{lang:<10}{t:>8}{times[lang][t]:>12.1f}{speed:>10}{eff:>12}{amdahl:>9}")
        self.perf_table.configure(text="\n".join(lines))

    def load_summary(self):
        try:
            with open(os.path.join(ROOT, "results", "summary.csv"), newline="") as f:
                rows = list(csv.DictReader(f))
            for r in rows:
                int(r["threads"]), float(r["total_ms"]), float(r["serial_fraction"]), r["lang"], r["mode"]
        except (OSError, KeyError, ValueError, TypeError) as e:
            messagebox.showerror("Cannot load the saved benchmark",
                                 f"{e}\n\nCreate it with:\n\n    python scripts\\run_benchmark.py submissions 5 2 4",
                                 parent=self)
            return
        self.csv_rows, self.perf_source = rows, "csv"
        self.refresh_performance()
        self.draw_slide()

    def use_runs(self):
        self.perf_source = "runs"
        self.refresh_performance()
        self.draw_slide()

    # ------------------------------------------------------------ tab: how it works
    def make_explain_tab(self):
        tab = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(tab, text="How it works")
        side = ttk.Frame(tab)
        side.pack(side="left", fill="y", padx=(0, 12))
        self.slide_buttons = []
        for n, slide in enumerate(SLIDES):
            b = tk.Button(side, text=slide[0].split(":")[0], anchor="w", relief="flat", bd=0, font=self.f_body,
                          width=34, padx=10, pady=int(6 * self.k), command=lambda n=n: self.show_slide(n))
            b.pack(fill="x", pady=1)
            self.slide_buttons.append(b)
        self.notes_on = tk.BooleanVar(value=True)
        ttk.Checkbutton(side, text="Show my Arabic notes", variable=self.notes_on,
                        command=self.toggle_notes).pack(anchor="w", pady=(16, 4), padx=6)
        ttk.Label(side, text="This machine", style="Head.TLabel").pack(anchor="w", pady=(14, 2), padx=6)
        self.machine_label = ttk.Label(side, style="Muted.TLabel", wraplength=int(240 * self.k), justify="left")
        self.machine_label.pack(anchor="w", padx=6)

        card = ttk.Frame(tab, style="Card.TFrame", padding=16)
        card.pack(side="left", fill="both", expand=True)
        self.slide_title = ttk.Label(card, style="Slide.TLabel")
        self.slide_title.pack(anchor="w")
        self.slide_text = ttk.Label(card, style="Card.TLabel", font=("Segoe UI", 12), justify="left")
        self.slide_text.pack(anchor="w", fill="x", pady=(6, 8))
        nav = ttk.Frame(card, style="Card.TFrame")
        nav.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(nav, text="◀  Previous", command=lambda: self.show_slide(self.slide - 1)).pack(side="left")
        ttk.Button(nav, text="Next  ▶", style="Primary.TButton",
                   command=lambda: self.show_slide(self.slide + 1)).pack(side="right")
        self.notes = tk.Label(card, bg="#fff6dd", fg=INK, font=("Segoe UI", 12), justify="right", anchor="e",
                              padx=14, pady=8)
        self.notes.pack(side="bottom", fill="x")
        self.canvas = tk.Canvas(card, bg=CARD, highlightthickness=0, height=int(250 * self.k))
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.draw_slide())
        card.bind("<Configure>", lambda e: self.slide_text.configure(wraplength=max(200, e.width - 40)))
        self.show_machine()

    def show_machine(self):
        m = self.machine
        self.machine_label.configure(
            text=f"{m['cpu']}\n{m['cores'] or '?'} physical cores, {m['logical']} logical processors")

    def toggle_notes(self):
        if self.notes_on.get():
            self.notes.pack(side="bottom", fill="x", before=self.canvas)
        else:
            self.notes.pack_forget()

    def show_slide(self, n):
        self.slide = max(0, min(len(SLIDES) - 1, n))
        title, bullets, notes, _ = SLIDES[self.slide]
        self.slide_title.configure(text=title)
        self.slide_text.configure(text="\n".join("•  " + b for b in bullets))
        self.notes.configure(text=notes.replace(".\n", "\n").rstrip("."))
        for i, b in enumerate(self.slide_buttons):
            on = i == self.slide
            b.configure(bg="#1b64be" if on else BG, fg="white" if on else INK,
                        activebackground="#1757ac" if on else "#e0e5ec", activeforeground="white" if on else INK)
        self.draw_slide()

    # Drawings use a 820 x 260 design area that is scaled to the real canvas.
    def draw_slide(self):
        c = self.canvas
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 50 or h < 50:
            return
        self.s = min(w / 820, h / 260)
        self.ox, self.oy = (w - 820 * self.s) / 2, (h - 260 * self.s) / 2
        getattr(self, SLIDES[self.slide][3])()

    def X(self, x):
        return self.ox + x * self.s

    def Y(self, y):
        return self.oy + y * self.s

    def box(self, x, y, w, h, fill=CARD, outline=LINE):
        self.canvas.create_rectangle(self.X(x), self.Y(y), self.X(x + w), self.Y(y + h), fill=fill, outline=outline)

    def label(self, x, y, text, size=13, color=INK, bold=False, anchor="center", font="Segoe UI", justify="left"):
        self.canvas.create_text(self.X(x), self.Y(y), text=text, fill=color, anchor=anchor, justify=justify,
                                font=(font, -max(8, round(size * self.s)), "bold" if bold else "normal"))

    def arrow(self, x1, y1, x2, y2, color=MUTED):
        self.canvas.create_line(self.X(x1), self.Y(y1), self.X(x2), self.Y(y2), fill=color, width=2, arrow="last")

    def draw_pairs(self):
        n = 12
        self.label(150, 10, "Each square is one pair of files", 13, MUTED)
        for i in range(n):
            for j in range(n):
                self.box(40 + j * 19, 26 + i * 19, 17, 17, fill=BLUE if j > i else "#eceff3", outline="")
        self.label(330, 70, "Blue: pairs we compare (A with B)", 14, anchor="w")
        self.label(330, 94, "Grey: the same pair again, or a file with itself", 14, MUTED, anchor="w")
        self.label(330, 140, "200 × 199 ÷ 2  =  19,900 pairs", 24, bold=True, anchor="w")
        self.label(330, 176, "Doubling the files makes about 4 times the work:", 14, MUTED, anchor="w")
        self.label(330, 198, "400 files  →  79,800 pairs", 14, MUTED, anchor="w")

    def draw_tokens(self):
        rows = [("Original", "int total = price + 5;", 20),
                ("Copied and disguised", "int sumX = cost + 9; // mine", 140)]
        for title, code, y in rows:
            self.label(20, y, title, 13, MUTED, anchor="w")
            self.box(20, y + 14, 300, 44, fill="#f3f5f8")
            self.label(34, y + 36, code, 15, font="Consolas", anchor="w")
            self.arrow(328, y + 36, 372, y + 36)
            x = 382
            for tok, _s, _e, _t in tokenize(code)[0]:
                w = 22 + 11 * len(tok)
                self.box(x, y + 14, w, 44, fill="#ffe2a8" if tok in ("ID", "NUM") else "#dcebfd", outline="")
                self.label(x + w / 2, y + 36, tok, 15, bold=True, font="Consolas")
                x += w + 6
        self.label(382, 100, "The two token lists are identical, so similarity = 100%", 15, "#006c10", True, "w")
        self.label(20, 240, "Open a pair in “Top pairs” and tick “Show what the program sees” to show this on a real file.",
                   13, MUTED, anchor="w")

    def draw_lcs(self):
        a, b = ["int", "ID", "=", "NUM", ";"], ["int", "ID", "=", "ID", "+", "NUM", ";"]
        table, (lcs, matches) = lcs_table(a, b), lcs_matches([(t, t) for t in a], [(t, t) for t in b])
        hits = {(i + 1, j + 1) for i, j in matches}
        cw, ch, x0, y0 = 46, 32, 70, 34
        for j, t in enumerate(b, 1):
            self.label(x0 + (j + .5) * cw, y0 - 14, t, 14, bold=True, font="Consolas")
        for i in range(len(a) + 1):
            if i:
                self.label(x0 - 10, y0 + (i + .5) * ch, a[i - 1], 14, bold=True, font="Consolas", anchor="e")
            for j in range(len(b) + 1):
                hit = (i, j) in hits
                self.box(x0 + j * cw, y0 + i * ch, cw, ch, fill=BLUE if hit else CARD)
                self.label(x0 + (j + .5) * cw, y0 + (i + .5) * ch, str(table[i][j]), 14,
                           "white" if hit else MUTED, hit)
        self.label(480, 44, "A =  int x = 5;", 15, font="Consolas", anchor="w")
        self.label(480, 68, "B =  int y = z + 5;", 15, font="Consolas", anchor="w")
        self.label(480, 106, "Same token:  diagonal + 1  (blue)", 14, MUTED, anchor="w")
        self.label(480, 128, "Different:  max(up, left)", 14, MUTED, anchor="w")
        sim = per_mille(lcs, len(a), len(b))
        self.label(480, 172, f"LCS = {lcs}", 20, bold=True, anchor="w")
        self.label(480, 204, f"2 × {lcs} ÷ ({len(a)} + {len(b)}) = {sim // 10}.{sim % 10}%", 20, bold=True, anchor="w")

    def total_pairs(self):
        return self.runs[-1]["pairs"] if self.runs else 19900

    def draw_blocks(self):
        n, total = self.threads.get(), self.total_pairs()
        self.label(20, 14, f"{total:,} pairs  ÷  {n} thread{'s' if n > 1 else ''}", 18, bold=True, anchor="w")
        width = 780 / n
        for t in range(n):
            x, start, end = 20 + t * width, total * t // n, total * (t + 1) // n
            fill = THREAD_COLORS[t]
            self.box(x, 40, width - 3, 60, fill=fill, outline="")
            self.label(x + width / 2, 70, f"T{t}" if n > 4 else f"Thread {t}", 16,
                       "#0b0b0b" if t == 3 else "white", True)
            self.label(x + width / 2, 118, f"{start:,} to" if n > 4 else f"pairs {start:,} to {end - 1:,}", 12, MUTED)
            if n > 4:
                self.label(x + width / 2, 134, f"{end - 1:,}", 12, MUTED)
            self.arrow(x + width / 2, 148, x + width / 2, 176)
            self.box(x, 182, width - 3, 40, fill="#f3f5f8")
            self.label(x + width / 2, 202, "own rows + totals" if n <= 4 else "own totals", 12)
        self.label(20, 244, "main waits for all of them with join, then prints the report", 13, MUTED, anchor="w")

    def draw_mutex(self):
        self.box(20, 6, 780, 42, fill="#e2f4e5", outline="")
        self.label(410, 27, "Shared, read only:  token arrays of all files  (no lock needed)", 15, "#006c10", True)
        for t in range(4):
            x = 20 + t * 112
            self.arrow(x + 50, 50, x + 50, 72)
            self.box(x, 76, 102, 74, fill=THREAD_COLORS[t], outline="")
            ink = "#0b0b0b" if t == 3 else "white"
            self.label(x + 51, 94, f"Thread {t}", 14, ink, True)
            self.label(x + 51, 116, "own LCS rows", 12, ink)
            self.label(x + 51, 134, "own totals", 12, ink)
            self.arrow(x + 51, 152, 235 + (t - 1.5) * 26, 186)
        self.box(110, 190, 250, 58, fill="#fdeaea", outline=RED)
        self.label(235, 208, "LOCK: one thread at a time", 14, "#a31d1e", True)
        self.label(235, 230, "checksum += local_checksum", 13, font="Consolas")
        self.label(500, 82, "Without the lock (example)", 14, bold=True, anchor="w")
        for n, text in enumerate(("T0 reads checksum = 100", "T1 reads checksum = 100",
                                  "T0 writes 100 + 5 = 105", "T1 writes 100 + 7 = 107")):
            self.label(500, 106 + n * 21, text, 14, font="Consolas", anchor="w")
        self.label(500, 198, "107 instead of 112: T0's 5 was lost.", 14, "#a31d1e", True, "w")
        self.label(500, 220, "This is a race condition.", 14, MUTED, anchor="w")

    def draw_api(self):
        rows = [("Step", "C (Pthreads)", "Java"),
                ("Start a thread", "pthread_create(...)", "worker.start()"),
                ("Thread's code", "void *worker(void *arg)", "public void run()"),
                ("Critical section", "pthread_mutex_lock / unlock", "synchronized (lock) { }"),
                ("Wait for it", "pthread_join(...)", "worker.join()")]
        for r, row in enumerate(rows):
            for (x, w), text in zip(((20, 190), (214, 310), (528, 272)), row):
                self.box(x, 8 + r * 48, w, 44, fill="#dfe5ed" if r == 0 else "#f3f5f8", outline="")
                code = r > 0 and x > 20
                self.label(x + 14, 30 + r * 48, text, 15, bold=not code, anchor="w",
                           font="Consolas" if code else "Segoe UI")

    def draw_speedup(self):
        times, serial, _ = self.performance_rows()
        rows = [(lang, t, times[lang][1] / times[lang][t], 1 / (serial[lang] + (1 - serial[lang]) / t))
                for lang in ("C", "Java") for t in sorted(times.get(lang, {})) if t > 1 and 1 in times[lang]][:6]
        if not rows:
            self.label(410, 100, "No measurements loaded yet", 20, MUTED, True)
            self.label(410, 134, "Run “Benchmark”, or load the saved results in the Performance tab.", 15, MUTED)
            return
        source = r"results\summary.csv" if self.perf_source == "csv" else "your runs"
        self.label(20, 10, f"Measured speedup on this project (from {source})", 15, bold=True, anchor="w")
        scale = 440 / max(t for _, t, _, _ in rows)
        step = min(40, 200 / len(rows))
        for n, (lang, t, value, limit) in enumerate(rows):
            y = 34 + n * step
            self.label(150, y + step / 2, f"{lang}, {t} threads", 14, anchor="e")
            self.box(160, y + 4, t * scale, step - 8, fill="#eceff3", outline="")
            self.box(160, y + 4, value * scale, step - 8, fill=LANG_COLOR[lang], outline="")
            x = self.X(160 + limit * scale)
            self.canvas.create_line(x, self.Y(y), x, self.Y(y + step), fill=INK, width=2)
            self.label(612, y + step / 2, f"{value:.2f}×   efficiency {value / t * 100:.0f}%", 14, anchor="w")
        self.label(160, 248, "Grey: ideal (= threads)      Black line: Amdahl limit      Colour: measured", 13, MUTED,
                   anchor="w")

    # ------------------------------------------------------------ running
    def pick_folder(self):
        path = filedialog.askdirectory(parent=self, initialdir=self.folder_path(), title="Folder of .c submissions")
        if not path:
            return
        path = os.path.normpath(path)
        try:
            rel = os.path.relpath(path, ROOT)
            if not rel.startswith(".."):
                path = rel
        except ValueError:                                  # another drive
            pass
        self.folder.set(path)
        names = self.refresh_file_lists()
        self.status.set(f"{len(names)} .c files in this folder.")

    def run_all(self):
        self.start([("C", "sequential"), ("C", "multithreaded"), ("Java", "sequential"), ("Java", "multithreaded")])

    def run_benchmark(self):
        jobs = []
        for lang in ("C", "Java"):
            for t in (1, 2, 4):
                jobs += [(lang, "sequential" if t == 1 else "multithreaded", t)] * BENCH_REPEATS
        if self.runs and not messagebox.askokcancel(
                "Benchmark", f"This clears the Results table and makes {len(jobs)} new runs "
                f"({BENCH_REPEATS} of each version), so the charts show only this benchmark.", parent=self):
            return
        if self.start(jobs, clear=True):
            self.tabs.select(2)

    def start(self, jobs, clear=False):
        if self.busy:
            return False
        folder, threads = self.folder.get(), self.threads.get()
        jobs = [j if len(j) == 3 else (*j, threads) for j in jobs]
        if len(self.refresh_file_lists()) < 2:
            messagebox.showerror("Not enough files", "The folder needs at least two .c files.", parent=self)
            return False
        try:
            commands = [(lang, mode, t, build_command(lang, mode, folder, t)) for lang, mode, t in jobs]
        except RuntimeError as e:
            messagebox.showerror("Cannot run", str(e), parent=self)
            return False
        if clear or folder != self.runs_folder:             # never mix results of two folders
            self.runs = []
        self.runs_folder, self.perf_source = folder, "runs"
        self.refresh_all()
        self.set_busy(True)
        self.progress.configure(maximum=len(commands), value=0)
        threading.Thread(target=self.work, args=(commands,), daemon=True).start()
        return True

    def set_busy(self, busy):
        self.busy = busy
        for b in self.run_buttons + [self.clear_button]:
            b.configure(state="disabled" if busy else "normal")

    def work(self, commands):
        """Background thread: runs the programs one after another (never two at
        once, or they would disturb each other's timing)."""
        env = program_env()
        for n, (lang, mode, threads, cmd) in enumerate(commands):
            what = f"{lang} {mode}" + (f", {threads} threads" if mode == "multithreaded" else "")
            self.queue.put(("status", f"Running {n + 1} of {len(commands)}:  {what}…"))
            try:
                self.proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                             text=True, errors="replace", creationflags=NO_WINDOW)
                if self.closing:
                    self.proc.kill()
                out, err = self.proc.communicate()
                if self.closing:
                    return
                if self.proc.returncode & 0xFFFFFFFF == 0xC0000135:
                    raise RuntimeError("Windows could not find libwinpthread-1.dll.\n\n"
                                       "Add the gcc folder (mingw64\\bin) to PATH, then open the GUI again.")
                if self.proc.returncode:
                    raise RuntimeError(f"{what} stopped with code {self.proc.returncode}.\n\n{(err or out)[:800]}")
                self.queue.put(("result", parse_output(out)))
            except (OSError, RuntimeError, ValueError, AttributeError) as e:
                self.queue.put(("error", str(e)))
                return
        self.queue.put(("done", len(commands)))

    def poll(self):
        """Tkinter is not thread-safe, so the background thread only puts messages
        in a queue and the main thread reads them here."""
        try:
            while True:
                kind, value = self.queue.get_nowait()
                if kind == "status":
                    self.status.set(value)
                elif kind == "result":
                    self.runs.append(value)
                    self.progress.step(0.999)
                    self.refresh_all()
                elif kind == "machine":
                    self.machine = value
                    self.show_machine()
                    self.refresh_performance()
                elif kind == "done":
                    self.progress.configure(value=self.progress["maximum"])
                    self.status.set(f"Done: {value} run{'s' if value > 1 else ''} finished.")
                    self.set_busy(False)
                elif kind == "error":
                    self.status.set("Stopped because of an error.")
                    self.set_busy(False)
                    messagebox.showerror("The run failed", value, parent=self)
        except queue.Empty:
            pass
        self.after(80, self.poll)

    def refresh_all(self):
        self.refresh_results()
        self.refresh_pairs()
        self.refresh_performance()
        self.draw_slide()

    def on_close(self):
        self.closing = True
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
        self.destroy()


if __name__ == "__main__":
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)    # sharp text on scaled displays
        except (AttributeError, OSError):
            pass
    App().mainloop()
