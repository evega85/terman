package io.github.ucslabs.terman;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.os.Build;
import android.os.IBinder;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Waits for word from the computer that a chat is done or needs you. One quiet connection, only on Wi-Fi; away from
 * home it waits for the next Wi-Fi and asks only the computer it knows.
 */
public final class Watch extends Service {
    private static final String QUIET = "watching", LOUD = "chats", OFF = "off";
    private final Object bell = new Object();
    private volatile boolean stop, wifi;
    private int rang; // counts new networks, so none is missed between two waits
    private Thread worker;
    private ConnectivityManager net;
    private final ConnectivityManager.NetworkCallback seen = new ConnectivityManager.NetworkCallback() {
        @Override public void onAvailable(Network n) { ring(true); }
        @Override public void onLost(Network n) { ring(false); }
    };

    static void start(Context c) {
        if (new Link(c).key().isEmpty()) return;
        if (Build.VERSION.SDK_INT >= 33 && c.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return;
        try {
            c.startForegroundService(new Intent(c, Watch.class));
        } catch (IllegalStateException e) {
            android.util.Log.w("TerMan", "watching could not start now", e); // Android said no; opening the app starts it
        }
    }

    private void ring(boolean on) {
        synchronized (bell) { wifi = on; rang++; bell.notifyAll(); }
    }

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public int onStartCommand(Intent i, int flags, int id) {
        if (i != null && OFF.equals(i.getAction())) {
            stopSelf();
            return START_NOT_STICKY;
        }
        NotificationManager m = getSystemService(NotificationManager.class);
        m.createNotificationChannel(new NotificationChannel(QUIET, "Connected to your computer", NotificationManager.IMPORTANCE_MIN));
        m.createNotificationChannel(new NotificationChannel(LOUD, "A chat is done or needs you", NotificationManager.IMPORTANCE_HIGH));
        PendingIntent off = PendingIntent.getService(this, 0, new Intent(this, Watch.class).setAction(OFF), PendingIntent.FLAG_IMMUTABLE);
        startForeground(1, new Notification.Builder(this, QUIET).setSmallIcon(R.drawable.bar).setContentTitle("Tells you when a chat needs you")
                .setContentIntent(open("")).setOngoing(true)
                .addAction(new Notification.Action.Builder(null, "Off until I open TerMan", off).build()).build());
        if (worker == null) {
            net = getSystemService(ConnectivityManager.class);
            net.registerNetworkCallback(new NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_WIFI)
                    .removeCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).build(), seen);
            worker = new Thread(this::watch, "watch");
            worker.start();
        }
        return START_STICKY;
    }

    @Override public void onDestroy() {
        stop = true;
        if (net != null) net.unregisterNetworkCallback(seen);
        ring(false);
        if (worker != null) worker.interrupt();
        super.onDestroy();
    }

    private void watch() {
        Link link = new Link(this);
        String seq = "";
        long pause = 5000;
        while (!stop) {
            int before = 0;
            try {
                synchronized (bell) {
                    while (!wifi && !stop) bell.wait();
                    before = rang;
                }
                if (stop) return;
                JSONObject d = link.post("/news", new JSONObject().put("seq", seq).toString().getBytes("UTF-8"), "application/json", 330_000);
                seq = d.getString("seq");
                pause = 5000;
                JSONArray all = d.getJSONArray("events");
                for (int i = 0; i < all.length(); i++) tell(all.getJSONObject(i));
            } catch (InterruptedException e) {
                return;
            } catch (Link.Refused e) { // forgotten at the computer: nothing to wait for until it is paired again
                link.key("");
                stopSelf();
                return;
            } catch (Exception e) { // the computer sleeps or is not here: ask less and less often, at once on a new network
                try {
                    synchronized (bell) { if (rang == before && !stop) bell.wait(pause); }
                } catch (InterruptedException x) {
                    return;
                }
                pause = Math.min(pause * 2, 300_000);
            }
        }
    }

    private void tell(JSONObject e) throws org.json.JSONException {
        if (MainActivity.inFront) return;
        String pane = e.getString("pane"), title = e.getString("title"), what = "is done".equals(e.getString("what")) ? "Done" : "Needs you";
        Notification hidden = new Notification.Builder(this, LOUD).setSmallIcon(R.drawable.bar).setContentTitle("A chat: " + what.toLowerCase()).build();
        getSystemService(NotificationManager.class).notify(pane, 2, new Notification.Builder(this, LOUD).setSmallIcon(R.drawable.bar)
                .setContentTitle(what).setContentText(title).setAutoCancel(true).setContentIntent(open(pane))
                .setVisibility(Notification.VISIBILITY_PRIVATE).setPublicVersion(hidden).build());
    }

    private PendingIntent open(String pane) {
        return PendingIntent.getActivity(this, pane.hashCode(), new Intent(this, MainActivity.class).setAction("chat" + pane).putExtra("pane", pane),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }
}
