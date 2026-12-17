/*
 * common.h - code shared by the sequential and the multithreaded C versions.
 *
 * Steps that are the same in both versions:
 *   1. list the submission files (*.c) in a folder, sorted by name
 *   2. turn each file into a sequence of integer tokens
 *   3. compare two token sequences with LCS (Longest Common Subsequence)
 *
 * The Java version (Common.java) follows exactly the same rules, so both
 * programs must print the same results for the same input folder.
 */
#ifndef COMMON_H
#define COMMON_H

#define _POSIX_C_SOURCE 200809L
#include <ctype.h>
#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define THRESHOLD 700   /* a pair is "suspicious" if similarity >= 70.0% */
#define TOP_K 10        /* how many of the most similar pairs to print   */

/* Token codes: 1..N keywords, 100 identifier, 101 number, 102 string,
 * 200 + c for any other single character (operators, brackets, ...). */
#define TOK_IDENT 100
#define TOK_NUMBER 101
#define TOK_STRING 102
#define TOK_CHAR_BASE 200

static const char *KEYWORDS[] = {
    "auto", "break", "case", "char", "const", "continue", "default", "do",
    "double", "else", "enum", "extern", "float", "for", "goto", "if", "int",
    "long", "register", "return", "short", "signed", "sizeof", "static",
    "struct", "switch", "typedef", "union", "unsigned", "void", "volatile",
    "while", "include", "printf"};
#define NUM_KEYWORDS (int)(sizeof(KEYWORDS) / sizeof(KEYWORDS[0]))

typedef struct {
    char name[256];
    int *tokens;
    int count;
} Submission;

typedef struct {
    int i, j;   /* indices of the two files                   */
    int lcs;    /* length of their longest common subsequence */
    int sim;    /* similarity in per mille (0..1000)          */
} PairResult;

static double now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000.0 + ts.tv_nsec / 1e6;
}

static int is_ident_start(int c) { return isalpha(c) || c == '_'; }
static int is_ident_char(int c) { return isalnum(c) || c == '_'; }

/* Convert source text into tokens. Comments and whitespace are skipped and
 * every variable name becomes the same token, so renaming variables or
 * adding comments does not hide copying. */
static int *tokenize(const char *s, long n, int *out_count) {
    int cap = 256, count = 0;
    int *tok = malloc(cap * sizeof(int));
    long p = 0;
    while (p < n) {
        unsigned char c = (unsigned char)s[p];
        int t;
        if (isspace(c)) { p++; continue; }
        if (c == '/' && p + 1 < n && s[p + 1] == '/') {          /* // comment */
            while (p < n && s[p] != '\n') p++;
            continue;
        }
        if (c == '/' && p + 1 < n && s[p + 1] == '*') {          /* block comment */
            p += 2;
            while (p + 1 < n && !(s[p] == '*' && s[p + 1] == '/')) p++;
            p += 2;
            continue;
        }
        if (c == '"') {                                          /* string literal */
            p++;
            while (p < n && s[p] != '"') { if (s[p] == '\\') p++; p++; }
            p++;
            t = TOK_STRING;
        } else if (is_ident_start(c)) {                          /* keyword / identifier */
            long start = p;
            while (p < n && is_ident_char((unsigned char)s[p])) p++;
            long len = p - start;
            t = TOK_IDENT;
            for (int k = 0; k < NUM_KEYWORDS; k++) {
                if ((long)strlen(KEYWORDS[k]) == len && strncmp(s + start, KEYWORDS[k], len) == 0) {
                    t = k + 1;
                    break;
                }
            }
        } else if (isdigit(c)) {                                 /* number */
            while (p < n && (is_ident_char((unsigned char)s[p]) || s[p] == '.')) p++;
            t = TOK_NUMBER;
        } else {                                                 /* any other character */
            p++;
            t = TOK_CHAR_BASE + c;
        }
        if (count == cap) { cap *= 2; tok = realloc(tok, cap * sizeof(int)); }
        tok[count++] = t;
    }
    *out_count = count;
    return tok;
}

static int cmp_names(const void *a, const void *b) {
    return strcmp((const char *)a, (const char *)b);
}

/* Read every *.c file of the folder (sorted by name) and tokenize it. */
static Submission *load_submissions(const char *dir, int *out_n) {
    DIR *d = opendir(dir);
    if (!d) { fprintf(stderr, "Cannot open folder %s\n", dir); exit(1); }
    int cap = 64, n = 0;
    char (*names)[256] = malloc(cap * sizeof(*names));
    struct dirent *e;
    while ((e = readdir(d)) != NULL) {
        size_t len = strlen(e->d_name);
        if (len > 2 && len < 255 && strcmp(e->d_name + len - 2, ".c") == 0) {
            if (n == cap) { cap *= 2; names = realloc(names, cap * sizeof(*names)); }
            strcpy(names[n++], e->d_name);
        }
    }
    closedir(d);
    qsort(names, n, sizeof(*names), cmp_names);

    Submission *subs = malloc(n * sizeof(Submission));
    for (int i = 0; i < n; i++) {
        char path[1024];
        snprintf(path, sizeof(path), "%s/%s", dir, names[i]);
        FILE *f = fopen(path, "rb");
        if (!f) { fprintf(stderr, "Cannot read %s\n", path); exit(1); }
        fseek(f, 0, SEEK_END);
        long size = ftell(f);
        fseek(f, 0, SEEK_SET);
        char *buf = malloc(size + 1);
        size_t got = fread(buf, 1, size, f);
        fclose(f);
        strcpy(subs[i].name, names[i]);
        subs[i].tokens = tokenize(buf, (long)got, &subs[i].count);
        free(buf);
    }
    free(names);
    *out_n = n;
    return subs;
}

/* Length of the Longest Common Subsequence of two token sequences.
 * Uses two rows (prev, cur) of size m+1 given by the caller, so every
 * thread can reuse its own buffers. Time: O(n * m). */
static int lcs_length(const int *a, int n, const int *b, int m, int *prev, int *cur) {
    for (int j = 0; j <= m; j++) prev[j] = 0;
    for (int i = 1; i <= n; i++) {
        cur[0] = 0;
        int ai = a[i - 1];
        for (int j = 1; j <= m; j++) {
            if (ai == b[j - 1]) cur[j] = prev[j - 1] + 1;
            else cur[j] = prev[j] > cur[j - 1] ? prev[j] : cur[j - 1];
        }
        int *tmp = prev; prev = cur; cur = tmp;
    }
    return prev[m];
}

/* Similarity in per mille: 2 * LCS / (len A + len B) * 1000. */
static int similarity(int lcs, int n, int m) {
    if (n + m == 0) return 0;
    return (int)((2L * lcs * 1000) / (n + m));
}

/* Build the list of all pairs (i < j). */
static PairResult *make_pairs(int n, long *out_pairs) {
    long total = (long)n * (n - 1) / 2, k = 0;
    PairResult *pairs = malloc(total * sizeof(PairResult));
    for (int i = 0; i < n; i++)
        for (int j = i + 1; j < n; j++) {
            pairs[k].i = i; pairs[k].j = j; pairs[k].lcs = 0; pairs[k].sim = 0;
            k++;
        }
    *out_pairs = total;
    return pairs;
}

static int cmp_pairs(const void *a, const void *b) {
    const PairResult *x = a, *y = b;
    if (x->sim != y->sim) return y->sim - x->sim;  /* higher similarity first */
    if (x->i != y->i) return x->i - y->i;
    return x->j - y->j;
}

/* Print the summary, the top pairs and one machine-readable RESULT line. */
static void print_report(const char *mode, int threads, Submission *subs, int n,
                         PairResult *pairs, long num_pairs, long checksum, long suspicious,
                         double load_ms, double compare_ms, double total_ms) {
    qsort(pairs, num_pairs, sizeof(PairResult), cmp_pairs);
    printf("=== Code Plagiarism Detector (C, %s) ===\n", mode);
    printf("Files: %d | Pairs compared: %ld | Threads: %d\n", n, num_pairs, threads);
    printf("Suspicious pairs (similarity >= %d.%d%%): %ld\n", THRESHOLD / 10, THRESHOLD % 10, suspicious);
    printf("Checksum (sum of all LCS lengths): %ld\n", checksum);
    printf("Top %d most similar pairs:\n", TOP_K);
    for (int k = 0; k < TOP_K && k < num_pairs; k++)
        printf("%2d. %s  %s  %d.%d%%\n", k + 1, subs[pairs[k].i].name, subs[pairs[k].j].name,
               pairs[k].sim / 10, pairs[k].sim % 10);
    printf("Time: load+tokenize %.1f ms | compare %.1f ms | total %.1f ms\n", load_ms, compare_ms, total_ms);
    printf("RESULT,C,%s,%d,%.3f,%.3f,%.3f,%ld,%ld\n", mode, threads, load_ms, compare_ms, total_ms,
           checksum, suspicious);
}

#endif
