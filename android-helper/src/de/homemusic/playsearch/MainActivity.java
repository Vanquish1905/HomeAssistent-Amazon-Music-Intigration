package de.homemusic.playsearch;

import android.app.Activity;
import android.app.NotificationManager;
import android.content.ComponentName;
import android.content.Intent;
import android.os.Bundle;
import android.provider.Settings;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

/** One page: shows whether the permission is there, and opens the setting. */
public class MainActivity extends Activity {
    private TextView status;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(60, 250, 60, 60);
        status = new TextView(this);
        status.setTextSize(18);
        Button open = new Button(this);
        open.setText("Open notification access");
        open.setOnClickListener(v -> startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)));
        page.addView(status);
        page.addView(open);
        setContentView(page);
    }

    @Override
    protected void onResume() {
        super.onResume();
        boolean ok = getSystemService(NotificationManager.class)
                .isNotificationListenerAccessGranted(new ComponentName(this, AccessService.class));
        status.setText(ok
                ? "Ready. Home Assistant can now start songs in Amazon Music.\n"
                : "One step is missing: allow notification access for Play Search Helper. "
                + "Android needs it to control the music player. This app doesn't read your notifications.\n");
    }
}
