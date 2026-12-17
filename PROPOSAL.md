# Project Proposal: Multithreaded Code Plagiarism Detector

**Course:** Operating Systems, Chapter 4 (Threads & Concurrency)
**Languages:** Java (Java threads) and C (POSIX Pthreads)

## 1. Project Description
When a course collects programming assignments, the instructor needs to know which submissions are suspiciously similar. Our application reads a folder of student submissions (C source files), compares **every pair of files**, and reports a similarity percentage for each pair, the number of suspicious pairs (similarity ≥ 70%), and the 10 most similar pairs.

To catch students who try to hide copying, each file is first converted into a sequence of **tokens**: comments and spaces are ignored, and every variable name becomes the same token. Renaming variables or adding comments therefore does not change the result. Two token sequences are compared with the **Longest Common Subsequence (LCS)** algorithm:

  similarity = 2 × LCS(A, B) ÷ (length(A) + length(B))

The input is a reproducible test set of 200 generated submissions (a Python script with a fixed seed), with 10 hidden "copied and disguised" pairs that the program must find. Both Java and C read exactly the same files.

## 2. Why Multithreading Helps
- With *n* files there are n(n−1)/2 pairs: 200 files give **19,900 comparisons**, and each LCS costs O(len A × len B) operations, so the work is CPU-bound and large.
- **Every comparison is independent** of the others, so the pairs can be split among threads with no waiting between them (data parallelism).
- The serial part (reading and tokenizing the files, printing the report) is very small compared to the comparison phase, so by Amdahl's Law the expected speedup is close to the number of cores.

## 3. Versions
| Version | Java | C |
|---|---|---|
| Sequential (one pair at a time) | `PlagSeq.java` | `plag_seq.c` |
| Multithreaded | `PlagMT.java` (Java `Thread`) | `plag_mt.c` (`pthread_create` / `pthread_join`) |

## 4. Work Division and Shared Data
- **Work division:** the list of all pairs is divided into equal contiguous blocks, one block per thread.
- **Read-only shared data:** the token arrays of all files are read by every thread, so they need no lock.
- **Results array:** each thread writes only to the result slots of its own pairs, so there is no race condition.
- **Shared totals** (checksum and suspicious-pair count): each thread keeps local totals and adds them once to the shared totals inside a **mutex** (`pthread_mutex_lock` in C, `synchronized` in Java).
- **Private buffers:** each thread allocates its own LCS work rows.

## 5. Testing and Evaluation Plan
- Thread configurations: **2 and 4 threads** (8 if the machine has more cores), compared to the sequential version.
- Each configuration runs 5 times, and the median time is used.
- Measures: execution time, **speedup** = T_seq ÷ T_parallel, **efficiency** = speedup ÷ threads × 100%.
- **Correctness:** all versions in both languages must give the same checksum (sum of all LCS lengths), the same suspicious-pair count and the same top-10 list, and must find all 10 planted pairs.
- **Amdahl's Law:** measure the serial fraction *f* from the sequential run and compare the measured speedup with 1 ÷ (f + (1 − f) ÷ N).
- Graphs: execution time and speedup against the number of threads.
