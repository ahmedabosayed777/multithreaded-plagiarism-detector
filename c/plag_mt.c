/*
 * plag_mt.c - MULTITHREADED version using POSIX Pthreads.
 * Build: gcc -O2 -pthread -o plag_mt plag_mt.c
 * Run:   ./plag_mt ../submissions 4
 *
 * Work division: the list of all pairs is split into equal contiguous blocks,
 * one block per thread. Thread t compares pairs [start, end).
 *
 * Shared data:
 *   - subs (the token arrays) are only READ by all threads -> no lock needed.
 *   - pairs[k] is written only by the thread that owns index k -> no lock needed.
 *   - checksum and suspicious are shared totals -> each thread adds up its own
 *     local totals and then adds them once to the shared totals inside a mutex.
 */
#include <pthread.h>
#include "common.h"

static Submission *subs;
static PairResult *pairs;
static int max_len;
static long g_checksum = 0, g_suspicious = 0;               /* shared totals */
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;

typedef struct { long start, end; } Range;

static void *worker(void *arg) {
    Range *r = arg;
    int *prev = malloc((max_len + 1) * sizeof(int));          /* private buffers */
    int *cur = malloc((max_len + 1) * sizeof(int));
    long local_checksum = 0, local_suspicious = 0;
    for (long k = r->start; k < r->end; k++) {
        Submission *a = &subs[pairs[k].i], *b = &subs[pairs[k].j];
        pairs[k].lcs = lcs_length(a->tokens, a->count, b->tokens, b->count, prev, cur);
        pairs[k].sim = similarity(pairs[k].lcs, a->count, b->count);
        local_checksum += pairs[k].lcs;
        if (pairs[k].sim >= THRESHOLD) local_suspicious++;
    }
    pthread_mutex_lock(&lock);                                /* critical section */
    g_checksum += local_checksum;
    g_suspicious += local_suspicious;
    pthread_mutex_unlock(&lock);
    free(prev);
    free(cur);
    return NULL;
}

int main(int argc, char **argv) {
    const char *dir = argc > 1 ? argv[1] : "submissions";
    int num_threads = argc > 2 ? atoi(argv[2]) : 4;
    if (num_threads < 1) num_threads = 1;
    double t0 = now_ms();

    int n;
    subs = load_submissions(dir, &n);                         /* serial part */
    long num_pairs;
    pairs = make_pairs(n, &num_pairs);
    for (int i = 0; i < n; i++) if (subs[i].count > max_len) max_len = subs[i].count;
    double t1 = now_ms();

    pthread_t *tid = malloc(num_threads * sizeof(pthread_t));
    Range *ranges = malloc(num_threads * sizeof(Range));
    for (int t = 0; t < num_threads; t++) {
        ranges[t].start = num_pairs * t / num_threads;
        ranges[t].end = num_pairs * (t + 1) / num_threads;
        pthread_create(&tid[t], NULL, worker, &ranges[t]);
    }
    for (int t = 0; t < num_threads; t++) pthread_join(tid[t], NULL);
    double t2 = now_ms();

    print_report("multithreaded", num_threads, subs, n, pairs, num_pairs, g_checksum, g_suspicious,
                 t1 - t0, t2 - t1, now_ms() - t0);
    return 0;
}
