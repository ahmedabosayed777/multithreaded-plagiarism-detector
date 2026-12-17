/*
 * PlagSeq.java - SEQUENTIAL version: compares every pair of files one after another.
 * Build: javac *.java
 * Run:   java PlagSeq ../submissions
 */
public class PlagSeq {
    public static void main(String[] args) throws Exception {
        String dir = args.length > 0 ? args[0] : "submissions";
        double t0 = Common.nowMs();

        Common.Submission[] subs = Common.loadSubmissions(dir);    // serial part
        Common.PairResult[] pairs = Common.makePairs(subs.length);
        int maxLen = Common.maxLength(subs);
        double t1 = Common.nowMs();

        int[] prev = new int[maxLen + 1], cur = new int[maxLen + 1];
        long checksum = 0, suspicious = 0;
        for (Common.PairResult r : pairs) {                         // one pair at a time
            int[] a = subs[r.i].tokens, b = subs[r.j].tokens;
            r.lcs = Common.lcsLength(a, b, prev, cur);
            r.sim = Common.similarity(r.lcs, a.length, b.length);
            checksum += r.lcs;
            if (r.sim >= Common.THRESHOLD) suspicious++;
        }
        double t2 = Common.nowMs();

        Common.printReport("sequential", 1, subs, pairs, checksum, suspicious,
                t1 - t0, t2 - t1, Common.nowMs() - t0);
    }
}
