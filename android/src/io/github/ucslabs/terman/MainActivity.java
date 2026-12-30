package io.github.ucslabs.terman;

import android.Manifest;
import android.app.Activity;
import android.content.ClipData;
import android.content.ContentValues;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.ImageDecoder;
import android.graphics.Insets;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.MediaStore;
import android.provider.Settings;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.window.OnBackInvokedDispatcher;
import java.io.ByteArrayOutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONObject;

/** The computer's own page, without a browser around it: this finds the computer, knows its certificate and passes on shared photos. */
public final class MainActivity extends Activity {
    private static final int PICK = 1, ASK = 2, MOST = 3000;
    static volatile boolean inFront;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService work = Executors.newSingleThreadExecutor();
    private final List<String> later = new ArrayList<>(); // for the page, once it is there
    private Link link;
    private WebView web;
    private View panel;
    private TextView words;
    private Button again, other;
    private boolean ready, looking;
    private String loaded = "";
    private ValueCallback<Uri[]> chosen;
    private Uri camera;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        link = new Link(this);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(getColor(R.color.back));
        web = new WebView(this);
        web.setBackgroundColor(getColor(R.color.back));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true); // chosen photos
        s.setTextZoom(100);
        web.setWebViewClient(new Page());
        web.setWebChromeClient(new Chooser());
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));

        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.setBackgroundColor(getColor(R.color.back));
        int pad = dp(28);
        box.setPadding(pad, pad, pad, pad);
        words = new TextView(this);
        words.setTextSize(17);
        words.setTextColor(Color.WHITE);
        words.setGravity(Gravity.CENTER);
        words.setPadding(0, 0, 0, dp(20));
        again = button("Try again", v -> connect());
        other = button("Connect to another computer", v -> { link.forget(); CookieManager.getInstance().removeAllCookies(null); connect(); });
        box.addView(words);
        box.addView(again);
        box.addView(other);
        panel = box;
        root.addView(box, new FrameLayout.LayoutParams(-1, -1));
        root.setOnApplyWindowInsetsListener((v, in) -> {
            Insets i = in.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
            v.setPadding(i.left, i.top, i.right, i.bottom);
            return WindowInsets.CONSUMED;
        });
        setContentView(root);
        if (Build.VERSION.SDK_INT >= 33) getOnBackInvokedDispatcher().registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::back);
        if (b == null) take(getIntent());
    }

    private Button button(String text, View.OnClickListener l) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setOnClickListener(l);
        return b;
    }

    private int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private void back() {
        if (panel.getVisibility() != View.VISIBLE && web.canGoBack()) web.goBack(); else finish();
    }

    @Override public void onBackPressed() { back(); }

    @Override protected void onStart() {
        super.onStart();
        inFront = true;
        web.onResume();
        connect();
        ui.postDelayed(paired, 2000);
    }

    @Override protected void onStop() {
        super.onStop();
        inFront = false;
        ui.removeCallbacks(paired);
        CookieManager.getInstance().flush();
        web.onPause();
    }

    @Override protected void onDestroy() {
        work.shutdown();
        web.destroy();
        super.onDestroy();
    }

    // --- the computer
    private void show(String text, boolean failed) {
        words.setText(text);
        again.setVisibility(failed ? View.VISIBLE : View.GONE);
        other.setVisibility(failed && !link.pin().isEmpty() ? View.VISIBLE : View.GONE);
        panel.setVisibility(View.VISIBLE);
    }

    /** Still where it was? Then the page stays as it is. Otherwise look for it on this network. */
    private void connect() {
        if (looking) return;
        looking = true;
        if (!ready) show("Looking for your computer…", false);
        work.execute(() -> {
            boolean ok = false;
            try {
                ok = link.reachable();
                if (!ok) {
                    ui.post(() -> show("Looking for your computer…", false));
                    ok = link.find();
                }
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
            final boolean found = ok;
            ui.post(() -> {
                looking = false;
                if (isDestroyed()) return;
                if (!found) show("Your computer was not found.\n\nIs this phone on your home Wi-Fi, and is Phone mirror turned on in TerMan?", true);
                else if (ready && loaded.equals(link.base())) panel.setVisibility(View.GONE);
                else load();
            });
        });
    }

    private void load() {
        ready = false;
        loaded = link.base();
        if (!link.key().isEmpty())
            CookieManager.getInstance().setCookie(loaded, "terman=" + link.key() + "; Path=/; Max-Age=31536000; Secure; HttpOnly; SameSite=Strict");
        web.clearHistory();
        web.loadUrl(loaded + "/");
    }

    /** The page gets the key when you press Allow; notice it, so the notifications and shared photos can use it too. */
    private final Runnable paired = new Runnable() {
        @Override public void run() {
            ui.postDelayed(this, 2000);
            if (!ready) return;
            String all = CookieManager.getInstance().getCookie(loaded), key = "";
            if (all != null) for (String c : all.split(";\\s*")) if (c.startsWith("terman=")) key = c.substring(7);
            if (key.isEmpty() || key.equals(link.key()) && asked) return;
            boolean fresh = !key.equals(link.key());
            link.key(key);
            asked = true;
            if (Build.VERSION.SDK_INT >= 33 && fresh) requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, ASK);
            else Watch.start(MainActivity.this);
        }
    };
    private boolean asked;

    @Override public void onRequestPermissionsResult(int code, String[] what, int[] got) {
        if (code != ASK) return;
        Watch.start(this);
        // without this Android cuts the connection while the phone sleeps
        if (got.length > 0 && got[0] == 0 && !getSystemService(PowerManager.class).isIgnoringBatteryOptimizations(getPackageName()))
            startActivity(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + getPackageName())));
    }

    private final class Page extends WebViewClient {
        @Override public void onReceivedSslError(WebView v, SslErrorHandler h, SslError e) {
            boolean ours = false;
            try {
                java.security.cert.X509Certificate c = e.getCertificate().getX509Certificate();
                ours = c != null && !link.pin().isEmpty() && Link.print(c).equals(link.pin()) && Uri.parse(e.getUrl()).getHost().equals(link.ip());
            } catch (java.security.cert.CertificateException x) {
                android.util.Log.w("TerMan", "certificate", x);
            }
            if (ours) h.proceed(); else h.cancel();
        }
        @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
            if (r.getUrl().toString().equals(loaded + "/")) return false;
            String kind = r.getUrl().getScheme();
            if (r.hasGesture() && ("https".equals(kind) || "http".equals(kind))) // a link in a chat, tapped: to the browser
                try { startActivity(new Intent(Intent.ACTION_VIEW, r.getUrl()).addCategory(Intent.CATEGORY_BROWSABLE)); }
                catch (android.content.ActivityNotFoundException e) { android.util.Log.w("TerMan", "no browser", e); }
            return true;
        }
        @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
            if (r.isForMainFrame()) { ready = false; loaded = ""; show("The connection to your computer was lost.", true); }
        }
        @Override public void onPageFinished(WebView v, String url) {
            if (!url.equals(loaded + "/")) return;
            ready = true;
            panel.setVisibility(View.GONE);
            for (String js : later) web.evaluateJavascript(js, null);
            later.clear();
        }
    }

    private void page(String js) {
        if (ready) web.evaluateJavascript(js, null); else later.add(js);
    }

    // --- from other apps and notifications
    @Override protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        setIntent(i);
        take(i);
    }

    private void take(Intent i) {
        String pane = i.getStringExtra("pane"), action = i.getAction();
        if (pane != null && pane.matches("%\\d+")) page("goPane('" + pane + "')");
        if (!Intent.ACTION_SEND.equals(action) && !Intent.ACTION_SEND_MULTIPLE.equals(action)) return;
        String text = i.getStringExtra(Intent.EXTRA_TEXT);
        List<Uri> all = new ArrayList<>();
        ClipData clip = i.getClipData();
        if (i.getType() != null && i.getType().startsWith("image/") && clip != null)
            for (int n = 0; n < Math.min(clip.getItemCount(), 10); n++)
                if (clip.getItemAt(n).getUri() != null && "content".equals(clip.getItemAt(n).getUri().getScheme())) all.add(clip.getItemAt(n).getUri());
        if (all.isEmpty() && i.getType() != null && i.getType().startsWith("image/") && i.getExtras() != null
                && i.getExtras().get(Intent.EXTRA_STREAM) instanceof Uri && "content".equals(((Uri) i.getExtras().get(Intent.EXTRA_STREAM)).getScheme()))
            all.add((Uri) i.getExtras().get(Intent.EXTRA_STREAM));
        if (all.isEmpty() && (text == null || text.isEmpty())) return;
        ui.postDelayed(() -> work.execute(() -> pass(all, text)), 100); // after connect() has found the computer
    }

    private void pass(List<Uri> all, String text) {
        JSONArray names = new JSONArray();
        int lost = 0;
        for (Uri u : all) {
            try {
                Bitmap m = ImageDecoder.decodeBitmap(ImageDecoder.createSource(getContentResolver(), u), (d, info, src) -> {
                    int w = info.getSize().getWidth(), h = info.getSize().getHeight();
                    float k = Math.min(1f, (float) MOST / Math.max(w, h));
                    d.setTargetSize(Math.max(1, Math.round(w * k)), Math.max(1, Math.round(h * k)));
                    d.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE);
                });
                ByteArrayOutputStream out = new ByteArrayOutputStream();
                m.compress(Bitmap.CompressFormat.JPEG, 90, out); // a new file: where it was taken is not in it
                m.recycle();
                names.put(link.post("/photo", out.toByteArray(), "application/octet-stream", 40_000).getString("name"));
            } catch (Exception e) {
                android.util.Log.w("TerMan", "shared photo", e);
                lost++;
            }
        }
        final int gone = lost;
        ui.post(() -> {
            if (isDestroyed()) return;
            if (gone > 0) android.widget.Toast.makeText(this, link.key().isEmpty() ? "Connect to your computer first, then share again." : gone + " of " + all.size() + " photos did not arrive.", android.widget.Toast.LENGTH_LONG).show();
            if (names.length() > 0 || text != null) page("shared(" + names + "," + (text == null ? "''" : JSONObject.quote(text)) + ")");
        });
    }

    // --- the photo button: gallery or camera
    private final class Chooser extends WebChromeClient {
        @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> done, FileChooserParams params) {
            if (chosen != null) chosen.onReceiveValue(null);
            chosen = done;
            Intent pick = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("image/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
            Intent choose = Intent.createChooser(pick, "Add a photo");
            ContentValues c = new ContentValues();
            c.put(MediaStore.Images.Media.DISPLAY_NAME, "TerMan-" + System.currentTimeMillis() + ".jpg");
            c.put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg");
            c.put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/TerMan");
            camera = getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, c);
            if (camera != null) {
                Intent shoot = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, camera)
                        .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                shoot.setClipData(ClipData.newRawUri("", camera));
                choose.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{shoot});
            }
            startActivityForResult(choose, PICK);
            return true;
        }
    }

    private boolean filled(Uri u) {
        try (android.content.res.AssetFileDescriptor f = getContentResolver().openAssetFileDescriptor(u, "r")) {
            return f != null && f.getLength() != 0;
        } catch (java.io.IOException e) {
            return false;
        }
    }

    @Override protected void onActivityResult(int code, int result, Intent d) {
        if (code != PICK) return;
        List<Uri> got = new ArrayList<>();
        if (result == RESULT_OK && d != null && d.getClipData() != null)
            for (int i = 0; i < d.getClipData().getItemCount(); i++) got.add(d.getClipData().getItemAt(i).getUri());
        else if (result == RESULT_OK && d != null && d.getData() != null) got.add(d.getData());
        if (camera != null) {
            if (filled(camera)) { if (got.isEmpty()) got.add(camera); }
            else getContentResolver().delete(camera, null, null); // the empty place made for a picture that was not taken
        }
        camera = null;
        if (chosen != null) chosen.onReceiveValue(got.isEmpty() ? null : got.toArray(new Uri[0]));
        chosen = null;
    }
}
