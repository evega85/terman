package io.github.ucslabs.terman;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Watches again after the phone was restarted. */
public final class Boot extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent i) {
        if (Intent.ACTION_BOOT_COMPLETED.equals(i.getAction())) Watch.start(c);
    }
}
