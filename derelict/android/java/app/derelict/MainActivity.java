package app.derelict;

import android.app.Activity;
import android.os.Bundle;
import android.view.View;
import android.view.WindowManager;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import java.io.ByteArrayInputStream;
import java.io.IOException;

/** Full-screen WebView that serves the game from the APK. Nothing is loaded from the network. */
public class MainActivity extends Activity {
    private static final String HOST = "derelict.local";
    private WebView web;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                String path = request.getUrl().getPath();
                if (!HOST.equals(request.getUrl().getHost()) || path == null) return missing();
                if (path.equals("/")) path = "/index.html";
                try {
                    return new WebResourceResponse(mime(path), "utf-8", getAssets().open(path.substring(1)));
                } catch (IOException e) {
                    return missing();
                }
            }
        });
        setContentView(web);
        boostPerformance();
        web.loadUrl("https://" + HOST + "/index.html?touch=1");
    }

    /** Steady clocks instead of a fast start followed by thermal throttling, and keep the renderer process alive.
     *  Both are newer than the SDK jar this is compiled against, hence reflection. */
    private void boostPerformance() {
        try {
            android.view.Window.class.getMethod("setSustainedPerformanceMode", boolean.class).invoke(getWindow(), true);
        } catch (Exception ignored) {
            // not available on this Android version
        }
        try {
            WebView.class.getMethod("setRendererPriorityPolicy", int.class, boolean.class).invoke(web, 2, true);
        } catch (Exception ignored) {
            // not available on this Android version
        }
    }

    private static WebResourceResponse missing() {
        WebResourceResponse r = new WebResourceResponse("text/plain", "utf-8", new ByteArrayInputStream(new byte[0]));
        r.setStatusCodeAndReasonPhrase(404, "Not Found");
        return r;
    }

    private static String mime(String p) {
        if (p.endsWith(".html")) return "text/html";
        if (p.endsWith(".js")) return "text/javascript";
        if (p.endsWith(".json")) return "application/json";
        if (p.endsWith(".webp")) return "image/webp";
        return "application/octet-stream";
    }

    @Override
    public void onWindowFocusChanged(boolean focus) {
        super.onWindowFocusChanged(focus);
        if (focus) web.setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }

    @Override protected void onPause() { web.onPause(); super.onPause(); }
    @Override protected void onResume() { super.onResume(); web.onResume(); }
    @Override protected void onDestroy() { web.destroy(); super.onDestroy(); }
}
