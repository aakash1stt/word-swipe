package app.wordswipe;

import android.app.Activity;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.view.HapticFeedbackConstants;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.Collections;
import java.util.Locale;

/** Thin shell: shows the bundled screens, serves the dictionary, speaks words. */
public class MainActivity extends Activity {
    private static final String HOST = "app.wordswipe.local";
    private WebView web;
    private TextToSpeech tts;
    private File dict;      // downloaded dictionary, or null for the built-in one

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        dict = DictUpdater.current(this);

        FrameLayout root = new FrameLayout(this);
        web = new WebView(this);
        web.setBackgroundColor(getColor(R.color.sand));
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        root.addView(web);
        root.setBackgroundColor(getColor(R.color.sand));
        root.setOnApplyWindowInsetsListener((v, in) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                Insets i = in.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(i.left, i.top, i.right, i.bottom);
                return WindowInsets.CONSUMED;
            }
            return v.onApplyWindowInsets(in);
        });
        setContentView(root);
        if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
        bars();

        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setTextZoom(100);
        web.addJavascriptInterface(new Bridge(), "Native");
        web.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                return HOST.equals(r.getUrl().getHost()) ? serve(r.getUrl()) : null;
            }
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                return !HOST.equals(r.getUrl().getHost());
            }
        });
        web.loadUrl("https://" + HOST + "/www/index.html");

        tts = new TextToSpeech(this, s -> { if (s == TextToSpeech.SUCCESS) tts.setLanguage(Locale.UK); });
        DictUpdater.checkInBackground(this);
    }

    private void bars() {
        boolean night = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
        int sand = getColor(R.color.sand);
        getWindow().setStatusBarColor(sand);
        getWindow().setNavigationBarColor(sand);
        getWindow().getDecorView().setSystemUiVisibility(night ? 0
            : View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
    }

    private WebResourceResponse serve(Uri u) {
        String path = u.getPath() == null ? "" : u.getPath().substring(1);
        String type = path.endsWith(".html") ? "text/html" : path.endsWith(".css") ? "text/css" : path.endsWith(".js") ? "text/javascript"
            : path.endsWith(".json") ? "application/json" : path.endsWith(".woff2") ? "font/woff2" : "text/plain";
        try {
            InputStream in;
            if (dict != null && path.startsWith("dict/")) in = new FileInputStream(new File(dict, new File(path).getName()));
            else in = getAssets().open(path);
            return new WebResourceResponse(type, type.startsWith("font") ? null : "utf-8", in);
        } catch (IOException e) {
            return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", Collections.emptyMap(), new java.io.ByteArrayInputStream(new byte[0]));
        }
    }

    private class Bridge {
        @JavascriptInterface public void speak(String word) { tts.speak(word, TextToSpeech.QUEUE_FLUSH, null, "w"); }
        @JavascriptInterface public void tick() { runOnUiThread(() -> web.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)); }
        @JavascriptInterface public void share(String text) {
            Intent i = new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text);
            runOnUiThread(() -> startActivity(Intent.createChooser(i, null)));
        }
    }

    @Override public void onBackPressed() {
        web.evaluateJavascript("onBack()", r -> { if (!"true".equals(r)) moveTaskToBack(true); });
    }

    @Override protected void onDestroy() {
        if (tts != null) tts.shutdown();
        web.destroy();
        super.onDestroy();
    }
}
