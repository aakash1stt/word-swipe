package app.wordswipe;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.Log;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import org.json.JSONObject;

/** Once a day, looks for a newer dictionary on GitHub. It is used from the next app start. */
final class DictUpdater {
    private static final String BASE = "https://github.com/aakash1stt/word-swipe/releases/download/dictionary/";

    static File current(Context c) {
        SharedPreferences p = c.getSharedPreferences("dict", 0);
        int v = p.getInt("version", 0);
        File d = new File(c.getFilesDir(), "dict-" + v), use = v > builtIn(c) && new File(d, "index.txt").exists() ? d : null;
        File[] all = c.getFilesDir().listFiles((dir, n) -> n.startsWith("dict-"));
        if (all != null) for (File f : all) if (!f.equals(use)) delete(f);
        return use;
    }

    private static int builtIn(Context c) {
        try (InputStream in = c.getAssets().open("dict/version.json")) { return new JSONObject(read(in)).getInt("version"); }
        catch (Exception e) { return 0; }
    }

    static void checkInBackground(Context ctx) {
        Context c = ctx.getApplicationContext();
        SharedPreferences p = c.getSharedPreferences("dict", 0);
        if (System.currentTimeMillis() - p.getLong("checked", 0) < 86400000L) return;
        new Thread(() -> {
            try {
                int now = Math.max(builtIn(c), p.getInt("version", 0)), next;
                try (InputStream in = open("version.json")) { next = new JSONObject(read(in)).getInt("version"); }
                if (next > now) {
                    File d = new File(c.getFilesDir(), "dict-" + next);
                    d.mkdirs();
                    try (ZipInputStream z = new ZipInputStream(open("dict.zip"))) {
                        byte[] b = new byte[65536];
                        for (ZipEntry e; (e = z.getNextEntry()) != null; ) {
                            if (e.isDirectory()) continue;
                            try (FileOutputStream o = new FileOutputStream(new File(d, new File(e.getName()).getName()))) {
                                for (int n; (n = z.read(b)) > 0; ) o.write(b, 0, n);
                            }
                        }
                    }
                    if (d.list().length < 258) throw new IOException("incomplete dictionary");
                    p.edit().putInt("version", next).apply();
                }
                p.edit().putLong("checked", System.currentTimeMillis()).apply();
            } catch (Exception e) { Log.w("WordSwipe", "dictionary update skipped", e); }
        }).start();
    }

    private static InputStream open(String name) throws IOException {
        HttpURLConnection h = (HttpURLConnection) new URL(BASE + name).openConnection();
        h.setConnectTimeout(15000); h.setReadTimeout(30000);
        if (h.getResponseCode() != 200) throw new IOException(name + " " + h.getResponseCode());
        return h.getInputStream();
    }

    private static String read(InputStream in) throws IOException {
        ByteArrayOutputStream o = new ByteArrayOutputStream(); byte[] b = new byte[4096];
        for (int n; (n = in.read(b)) > 0; ) o.write(b, 0, n);
        return o.toString("UTF-8");
    }

    private static void delete(File f) {
        File[] in = f.listFiles(); if (in != null) for (File x : in) delete(x);
        f.delete();
    }
}
