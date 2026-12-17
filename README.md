# Multithreaded Code Plagiarism Detector (Java vs C)

```
plagiarism_project/
├── PROPOSAL.md
├── docs/     project explanation and proposal (PDF)
├── gui.py, run_gui.bat   desktop GUI (optional)
├── results/  measurements and graphs
├── c/        common.h, plag_seq.c, plag_mt.c
├── java/     Common.java, PlagSeq.java, PlagMT.java
├── scripts/  generate_submissions.py, run_benchmark.py, make_graphs.py
└── submissions/   200 generated input files + planted_pairs.txt
```

## 1. Build
Linux / WSL / MSYS2 (MinGW-w64 gcc includes Pthreads):
```bash
gcc -O2 -o c/plag_seq c/plag_seq.c
gcc -O2 -pthread -o c/plag_mt c/plag_mt.c
javac java/*.java
```

## 2. Run one version
```bash
./c/plag_seq submissions
./c/plag_mt submissions 4
java -cp java PlagSeq submissions
java -cp java PlagMT submissions 4
```

## 3. Full measurement and graphs
```bash
python3 scripts/run_benchmark.py submissions 5 2 4     # 5 runs each, 2 and 4 threads
pip install matplotlib
python3 scripts/make_graphs.py
```
Results go to `results/` (summary.csv, raw_runs.csv, execution_time.png, speedup.png).
Close other programs and keep the laptop plugged in while measuring.

## 4. New input (optional)
```bash
python3 scripts/generate_submissions.py 200 submissions 2026
```

## 5. Windows (PowerShell)
Needs gcc (MinGW-w64, for example `winget install -e --id BrechtSanders.WinLibs.POSIX.UCRT`),
JDK 17 or newer, and Python 3. Open a new PowerShell window after installing them.

Build once, from inside this folder:
```powershell
gcc -O2 -pthread -o c\plag_seq.exe c\plag_seq.c
gcc -O2 -pthread -o c\plag_mt.exe c\plag_mt.c
javac java\*.java
```
Run:
```powershell
.\c\plag_seq.exe submissions
.\c\plag_mt.exe submissions 4
java -cp java PlagSeq submissions
java -cp java PlagMT submissions 4
```
Every version must print checksum 4114602 and 11 suspicious pairs.

## 6. GUI
Build the programs first (section 5), then:
```powershell
python -m pip install matplotlib
python gui.py
```
or double-click `run_gui.bat`.

- **Results:** run one version or all four, and check that the answers match.
- **Top pairs:** the 10 most similar pairs; double-click one to see both files side by side.
- **Performance:** time and speedup charts, from your runs or from `results\summary.csv`.
- **How it works:** seven slides that explain the project.

Start with `docs/Plagiarism_Detector_Project_Explained.pdf` for the full explanation.
