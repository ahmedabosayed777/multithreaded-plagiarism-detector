/*
 * Common.java - code shared by the sequential and the multithreaded Java versions.
 *
 * Steps that are the same in both versions:
 *   1. list the submission files (*.c) in a folder, sorted by name
 *   2. turn each file into a sequence of integer tokens
 *   3. compare two token sequences with LCS (Longest Common Subsequence)
 *
 * The C version (common.h) follows exactly the same rules, so both programs
 * must print the same results for the same input folder.
 */
import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public class Common {
    static final int THRESHOLD = 700;  // a pair is "suspicious" if similarity >= 70.0%
    static final int TOP_K = 10;       // how many of the most similar pairs to print

    // Token codes: 1..N keywords, 100 identifier, 101 number, 102 string,
    // 200 + c for any other single character (operators, brackets, ...).
    static final int TOK_IDENT = 100, TOK_NUMBER = 101, TOK_STRING = 102, TOK_CHAR_BASE = 200;

    static final String[] KEYWORDS = {
        "auto", "break", "case", "char", "const", "continue", "default", "do",
        "double", "else", "enum", "extern", "float", "for", "goto", "if", "int",
        "long", "register", "return", "short", "signed", "sizeof", "static",
        "struct", "switch", "typedef", "union", "unsigned", "void", "volatile",
        "while", "include", "printf"};

    static class Submission {
        String name;
        int[] tokens;
    }

    static class PairResult {
        int i, j;  // indices of the two files
        int lcs;   // length of their longest common subsequence
        int sim;   // similarity in per mille (0..1000)
    }

    static double nowMs() {
        return System.nanoTime() / 1e6;
    }

    // Same character classes as the C library in the "C" locale (ASCII only).
    static boolean isSpace(int c) { return c == ' ' || (c >= 9 && c <= 13); }
    static boolean isAlpha(int c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'); }
    static boolean isDigit(int c) { return c >= '0' && c <= '9'; }
    static boolean isIdentStart(int c) { return isAlpha(c) || c == '_'; }
    static boolean isIdentChar(int c) { return isAlpha(c) || isDigit(c) || c == '_'; }

    // Convert source text into tokens. Comments and whitespace are skipped and
    // every variable name becomes the same token, so renaming variables or
    // adding comments does not hide copying.
    static int[] tokenize(byte[] s) {
        int n = s.length, p = 0, count = 0;
        int[] tok = new int[256];
        while (p < n) {
            int c = s[p] & 0xFF;
            int t;
            if (isSpace(c)) { p++; continue; }
            if (c == '/' && p + 1 < n && s[p + 1] == '/') {          // line comment
                while (p < n && s[p] != '\n') p++;
                continue;
            }
            if (c == '/' && p + 1 < n && s[p + 1] == '*') {          // block comment
                p += 2;
                while (p + 1 < n && !(s[p] == '*' && s[p + 1] == '/')) p++;
                p += 2;
                continue;
            }
            if (c == '"') {                                          // string literal
                p++;
                while (p < n && s[p] != '"') { if (s[p] == '\\') p++; p++; }
                p++;
                t = TOK_STRING;
            } else if (isIdentStart(c)) {                            // keyword / identifier
                int start = p;
                while (p < n && isIdentChar(s[p] & 0xFF)) p++;
                String word = new String(s, start, p - start);
                t = TOK_IDENT;
                for (int k = 0; k < KEYWORDS.length; k++) {
                    if (KEYWORDS[k].equals(word)) { t = k + 1; break; }
                }
            } else if (isDigit(c)) {                                 // number
                while (p < n && (isIdentChar(s[p] & 0xFF) || s[p] == '.')) p++;
                t = TOK_NUMBER;
            } else {                                                 // any other character
                p++;
                t = TOK_CHAR_BASE + c;
            }
            if (count == tok.length) tok = Arrays.copyOf(tok, count * 2);
            tok[count++] = t;
        }
        return Arrays.copyOf(tok, count);
    }

    // Read every *.c file of the folder (sorted by name) and tokenize it.
    static Submission[] loadSubmissions(String dir) throws IOException {
        File[] files = new File(dir).listFiles((d, name) -> name.length() > 2 && name.endsWith(".c"));
        if (files == null) throw new IOException("Cannot open folder " + dir);
        Arrays.sort(files, (a, b) -> a.getName().compareTo(b.getName()));
        Submission[] subs = new Submission[files.length];
        for (int i = 0; i < files.length; i++) {
            subs[i] = new Submission();
            subs[i].name = files[i].getName();
            subs[i].tokens = tokenize(Files.readAllBytes(files[i].toPath()));
        }
        return subs;
    }

    // Length of the Longest Common Subsequence of two token sequences.
    // Uses two rows (prev, cur) of size m+1 given by the caller, so every
    // thread can reuse its own buffers. Time: O(n * m).
    static int lcsLength(int[] a, int[] b, int[] prev, int[] cur) {
        int n = a.length, m = b.length;
        for (int j = 0; j <= m; j++) prev[j] = 0;
        for (int i = 1; i <= n; i++) {
            cur[0] = 0;
            int ai = a[i - 1];
            for (int j = 1; j <= m; j++) {
                if (ai == b[j - 1]) cur[j] = prev[j - 1] + 1;
                else cur[j] = prev[j] > cur[j - 1] ? prev[j] : cur[j - 1];
            }
            int[] tmp = prev; prev = cur; cur = tmp;
        }
        return prev[m];
    }

    // Similarity in per mille: 2 * LCS / (len A + len B) * 1000.
    static int similarity(int lcs, int n, int m) {
        if (n + m == 0) return 0;
        return (int) ((2L * lcs * 1000) / (n + m));
    }

    // Build the list of all pairs (i < j).
    static PairResult[] makePairs(int n) {
        List<PairResult> list = new ArrayList<>();
        for (int i = 0; i < n; i++)
            for (int j = i + 1; j < n; j++) {
                PairResult r = new PairResult();
                r.i = i;
                r.j = j;
                list.add(r);
            }
        return list.toArray(new PairResult[0]);
    }

    static int maxLength(Submission[] subs) {
        int max = 0;
        for (Submission s : subs) max = Math.max(max, s.tokens.length);
        return max;
    }

    // Print the summary, the top pairs and one machine-readable RESULT line.
    static void printReport(String mode, int threads, Submission[] subs, PairResult[] pairs,
                            long checksum, long suspicious, double loadMs, double compareMs, double totalMs) {
        Arrays.sort(pairs, (x, y) -> {
            if (x.sim != y.sim) return y.sim - x.sim;  // higher similarity first
            if (x.i != y.i) return x.i - y.i;
            return x.j - y.j;
        });
        System.out.printf("=== Code Plagiarism Detector (Java, %s) ===%n", mode);
        System.out.printf("Files: %d | Pairs compared: %d | Threads: %d%n", subs.length, pairs.length, threads);
        System.out.printf("Suspicious pairs (similarity >= %d.%d%%): %d%n", THRESHOLD / 10, THRESHOLD % 10, suspicious);
        System.out.printf("Checksum (sum of all LCS lengths): %d%n", checksum);
        System.out.printf("Top %d most similar pairs:%n", TOP_K);
        for (int k = 0; k < TOP_K && k < pairs.length; k++)
            System.out.printf("%2d. %s  %s  %d.%d%%%n", k + 1, subs[pairs[k].i].name, subs[pairs[k].j].name,
                    pairs[k].sim / 10, pairs[k].sim % 10);
        System.out.printf("Time: load+tokenize %.1f ms | compare %.1f ms | total %.1f ms%n", loadMs, compareMs, totalMs);
        System.out.printf("RESULT,Java,%s,%d,%.3f,%.3f,%.3f,%d,%d%n", mode, threads, loadMs, compareMs, totalMs,
                checksum, suspicious);
    }
}
