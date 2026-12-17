/*
 * PlagMT.java - MULTITHREADED version using Java threads.
 * Build: javac *.java
 * Run:   java PlagMT ../submissions 4
 *
 * Work division: the list of all pairs is split into equal contiguous blocks,
 * one block per thread. Thread t compares pairs [start, end).
 *
 * Shared data:
 *   - subs (the token arrays) are only READ by all threads -> no lock needed.
 *   - pairs[k] is written only by the thread that owns index k -> no lock needed.
 *   - checksum and suspicious are shared totals -> each thread adds up its own
 *     local totals and then adds them once to the shared totals inside a
 *     synchronized block (the Java equivalent of a mutex).
 */
public class PlagMT {
    static Common.Submission[] subs;
    static Common.PairResult[] pairs;
    static int maxLen;
    static long checksum = 0, suspicious = 0;                 // shared totals
    static final Object lock = new Object();

    static class Worker extends Thread {
        final int start, end;

        Worker(int start, int end) {
            this.start = start;
            this.end = end;
        }

        @Override
        public void run() {
            int[] prev = new int[maxLen + 1], cur = new int[maxLen + 1];   // private buffers
            long localChecksum = 0, localSuspicious = 0;
            for (int k = start; k < end; k++) {
                Common.PairResult r = pairs[k];
                int[] a = subs[r.i].tokens, b = subs[r.j].tokens;
                r.lcs = Common.lcsLength(a, b, prev, cur);
                r.sim = Common.similarity(r.lcs, a.length, b.length);
                localChecksum += r.lcs;
                if (r.sim >= Common.THRESHOLD) localSuspicious++;
            }
            synchronized (lock) {                                          // critical section
                checksum += localChecksum;
                suspicious += localSuspicious;
            }
        }
    }

    public static void main(String[] args) throws Exception {
        String dir = args.length > 0 ? args[0] : "submissions";
        int numThreads = args.length > 1 ? Math.max(1, Integer.parseInt(args[1])) : 4;
        double t0 = Common.nowMs();

        subs = Common.loadSubmissions(dir);                     // serial part
        pairs = Common.makePairs(subs.length);
        maxLen = Common.maxLength(subs);
        double t1 = Common.nowMs();

        Worker[] workers = new Worker[numThreads];
        long numPairs = pairs.length;
        for (int t = 0; t < numThreads; t++) {
            workers[t] = new Worker((int) (numPairs * t / numThreads), (int) (numPairs * (t + 1) / numThreads));
            workers[t].start();
        }
        for (Worker w : workers) w.join();
        double t2 = Common.nowMs();

        Common.printReport("multithreaded", numThreads, subs, pairs, checksum, suspicious,
                t1 - t0, t2 - t1, Common.nowMs() - t0);
    }
}
