package io.github.ucslabs.terman;

import android.content.Context;
import android.content.SharedPreferences;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.NetworkInterface;
import java.net.Socket;
import java.net.URL;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;
import org.json.JSONObject;

/**
 * The way to the computer. Its certificate is remembered at the first contact, and from then on only that one is
 * accepted, wherever it is found: the phone's key never goes to another machine that took over the address.
 */
final class Link {
    static final class Refused extends IOException { // the computer forgot this phone
        Refused() { super("not paired"); }
    }

    final int port;
    private final SharedPreferences p;

    Link(Context c) {
        p = c.getSharedPreferences("link", Context.MODE_PRIVATE);
        port = c.getResources().getInteger(R.integer.port);
    }

    String ip() { return p.getString("ip", ""); }
    String pin() { return p.getString("pin", ""); }
    String key() { return p.getString("key", ""); }
    void key(String k) { p.edit().putString("key", k).apply(); }
    void forget() { p.edit().clear().apply(); }
    String base() { return "https://" + ip() + ":" + port; }

    static String print(X509Certificate c) throws CertificateException {
        try {
            StringBuilder s = new StringBuilder();
            for (byte b : MessageDigest.getInstance("SHA-256").digest(c.getEncoded())) s.append(String.format("%02x", b));
            return s.toString();
        } catch (java.security.NoSuchAlgorithmException e) {
            throw new CertificateException(e);
        }
    }

    /** A connection that accepts only the certificate with this fingerprint; with an empty one it notes what it sees in seen. */
    private HttpsURLConnection open(String ip, String path, String pin, String[] seen, int patience) throws IOException {
        X509TrustManager only = new X509TrustManager() {
            @Override public void checkClientTrusted(X509Certificate[] c, String t) throws CertificateException { throw new CertificateException(); }
            @Override public void checkServerTrusted(X509Certificate[] c, String t) throws CertificateException {
                String is = print(c[0]);
                if (pin.isEmpty() && seen != null) seen[0] = is;
                else if (!is.equals(pin)) throw new CertificateException("another computer");
            }
            @Override public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
        };
        HttpsURLConnection h = (HttpsURLConnection) new URL("https://" + ip + ":" + port + path).openConnection();
        try {
            SSLContext tls = SSLContext.getInstance("TLS");
            tls.init(null, new TrustManager[]{only}, new SecureRandom());
            h.setSSLSocketFactory(tls.getSocketFactory());
        } catch (java.security.GeneralSecurityException e) {
            throw new IOException(e);
        }
        h.setHostnameVerifier((name, session) -> name.equals(ip)); // the fingerprint says who it is, not the name
        h.setConnectTimeout(3000);
        h.setReadTimeout(patience);
        h.setInstanceFollowRedirects(false);
        return h;
    }

    private static byte[] all(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] b = new byte[16384];
        for (int n; (n = in.read(b)) > 0; ) out.write(b, 0, n);
        return out.toByteArray();
    }

    /** Asks the paired computer. The key is sent only after its certificate was checked. */
    JSONObject post(String path, byte[] body, String kind, int patience) throws Exception {
        if (pin().isEmpty() || ip().isEmpty()) throw new IOException("no computer yet");
        HttpsURLConnection h = open(ip(), path, pin(), null, patience);
        try {
            h.setRequestMethod("POST");
            h.setRequestProperty("Content-Type", kind);
            h.setRequestProperty("Cookie", "terman=" + key());
            h.setDoOutput(true);
            h.setFixedLengthStreamingMode(body.length);
            try (OutputStream o = h.getOutputStream()) { o.write(body); }
            if (h.getResponseCode() == 401) throw new Refused();
            if (h.getResponseCode() != 200) throw new IOException("answer " + h.getResponseCode());
            return new JSONObject(new String(all(h.getInputStream()), "UTF-8"));
        } finally {
            h.disconnect();
        }
    }

    /** Is TerMan at this address, and is it ours (or, the first time, any)? Its fingerprint, or null. */
    private String at(String ip) {
        String[] seen = {pin()};
        try {
            HttpsURLConnection h = open(ip, "/", pin(), seen, 3000);
            try {
                return h.getResponseCode() == 200 && new String(all(h.getInputStream()), "UTF-8").contains("<title>TerMan</title>") ? seen[0] : null;
            } finally {
                h.disconnect();
            }
        } catch (Exception e) {
            return null;
        }
    }

    boolean reachable() { return !pin().isEmpty() && !ip().isEmpty() && at(ip()) != null; }

    /** Looks at the addresses next to this phone's own, on home networks only. True when the computer was found and noted. */
    boolean find() throws InterruptedException {
        List<String> open = Collections.synchronizedList(new ArrayList<>());
        ExecutorService many = Executors.newFixedThreadPool(64);
        try {
            for (NetworkInterface n : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!n.isUp() || n.isLoopback() || n.isPointToPoint() || n.getName().startsWith("rmnet") || n.getName().startsWith("ccmni")) continue;
                for (InetAddress a : Collections.list(n.getInetAddresses())) {
                    if (!(a instanceof Inet4Address) || !a.isSiteLocalAddress()) continue;
                    String own = a.getHostAddress(), net = own.substring(0, own.lastIndexOf('.') + 1);
                    for (int i = 1; i < 255; i++) {
                        String ip = net + i;
                        if (!ip.equals(own)) many.execute(() -> {
                            try (Socket s = new Socket()) {
                                s.connect(new InetSocketAddress(ip, port), 700);
                                open.add(ip);
                            } catch (IOException ignored) { /* nobody there */ }
                        });
                    }
                }
            }
        } catch (IOException e) {
            return false;
        } finally {
            many.shutdown();
        }
        many.awaitTermination(12, TimeUnit.SECONDS);
        for (String ip : new ArrayList<>(open)) {
            String is = at(ip);
            if (is != null) {
                p.edit().putString("ip", ip).putString("pin", is).commit();
                return true;
            }
        }
        return false;
    }
}
