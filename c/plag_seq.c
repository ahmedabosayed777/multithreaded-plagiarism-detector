/*
 * plag_seq.c - SEQUENTIAL version: compares every pair of files one after another.
 * Build: gcc -O2 -o plag_seq plag_seq.c
 * Run:   ./plag_seq ../submissions
 */
#include "common.h"

int main(int argc, char **argv) {
    const char *dir = argc > 1 ? argv[1] : "submissions";
    double t0 = now_ms();

    int n;
    Submission *subs = load_submissions(dir, &n);           /* serial part */
    long num_pairs;
    PairResult *pairs = make_pairs(n, &num_pairs);
    int max_len = 0;
    for (int i = 0; i < n; i++) if (subs[i].count > max_len) max_len = subs[i].count;
    double t1 = now_ms();

    int *prev = malloc((max_len + 1) * sizeof(int));
    int *cur = malloc((max_len + 1) * sizeof(int));
    long checksum = 0, suspicious = 0;
    for (long k = 0; k < num_pairs; k++) {                  /* one pair at a time */
        Submission *a = &subs[pairs[k].i], *b = &subs[pairs[k].j];
        pairs[k].lcs = lcs_length(a->tokens, a->count, b->tokens, b->count, prev, cur);
        pairs[k].sim = similarity(pairs[k].lcs, a->count, b->count);
        checksum += pairs[k].lcs;
        if (pairs[k].sim >= THRESHOLD) suspicious++;
    }
    double t2 = now_ms();

    print_report("sequential", 1, subs, n, pairs, num_pairs, checksum, suspicious,
                 t1 - t0, t2 - t1, now_ms() - t0);
    return 0;
}
