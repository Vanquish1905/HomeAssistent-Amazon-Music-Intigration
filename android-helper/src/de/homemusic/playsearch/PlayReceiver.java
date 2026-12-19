package de.homemusic.playsearch;

import android.app.SearchManager;
import android.content.BroadcastReceiver;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.media.MediaMetadata;
import android.media.session.MediaController;
import android.media.session.MediaSessionManager;
import android.media.session.PlaybackState;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.SystemClock;
import android.provider.MediaStore;
import android.util.Log;

/** Gets "query" or "command" from Home Assistant and hands it to Amazon Music's player. */
public class PlayReceiver extends BroadcastReceiver {
    static final String TAG = "PlaySearchHelper";
    static final String MUSIC = "com.amazon.mp3";
    static final String MUSIC_SERVICE = "com.amazon.mp3.auto.AutoMusicService";
    static final String ACTION_CONTROL = "de.homemusic.playsearch.CONTROL";
    /** Optional details that Home Assistant may add to the search. */
    static final String[] HINTS = {MediaStore.EXTRA_MEDIA_FOCUS, MediaStore.EXTRA_MEDIA_ARTIST,
            MediaStore.EXTRA_MEDIA_ALBUM, MediaStore.EXTRA_MEDIA_TITLE, MediaStore.EXTRA_MEDIA_PLAYLIST,
            SearchManager.QUERY};
    static final long RECEIVER_MS = 8000;  // Android allows a receiver about 10 seconds
    static final long GIVE_UP_MS = 30000;
    static final long HOLD_MS = 5000;      // keep holding the player after the music started

    static Request current;

    @Override
    public void onReceive(Context received, Intent intent) {
        Context context = received.getApplicationContext();
        if (ACTION_CONTROL.equals(intent.getAction())) {
            control(context, intent.getStringExtra("command"));
            return;
        }
        String query = intent.getStringExtra(SearchManager.QUERY);
        if (query == null || query.trim().isEmpty()) return;
        Bundle hints = new Bundle();
        for (String key : HINTS) {
            String value = intent.getStringExtra(key);
            if (value != null) hints.putString(key, value);
        }
        if (current != null) current.finish("replaced by a new request");
        current = new Request(context, query.trim(), hints);
        current.start();
        PendingResult result = goAsync();
        new Handler(Looper.getMainLooper()).postDelayed(result::finish, RECEIVER_MS);
    }

    static void control(Context context, String command) {
        if (current != null) current.finish("stopped by a command");
        MediaController player = findPlayer(context);
        if (player == null || command == null) {
            Log.w(TAG, "command " + command + ": Amazon Music isn't running");
            return;
        }
        MediaController.TransportControls controls = player.getTransportControls();
        switch (command) {
            case "play": controls.play(); break;
            case "pause": controls.pause(); break;
            case "next": controls.skipToNext(); break;
            case "previous": controls.skipToPrevious(); break;
            default: Log.w(TAG, "unknown command"); return;
        }
        Log.i(TAG, "command " + command);
    }

    static MediaController findPlayer(Context context) {
        try {
            for (MediaController c : context.getSystemService(MediaSessionManager.class)
                    .getActiveSessions(new ComponentName(context, AccessService.class))) {
                if (MUSIC.equals(c.getPackageName())) return c;
            }
        } catch (SecurityException e) {
            Log.w(TAG, "notification access is missing");
        }
        return null;
    }

    static class Request implements ServiceConnection {
        final Context context;
        final String query;
        final Bundle hints;
        final Handler handler = new Handler(Looper.getMainLooper());
        final long deadline = SystemClock.elapsedRealtime() + GIVE_UP_MS;
        boolean bound;
        boolean triedArtist;
        boolean done;

        Request(Context context, String query, Bundle hints) {
            this.context = context;
            this.query = query;
            this.hints = hints;
        }

        void start() {
            // Amazon Music refuses a normal media connection from unknown apps. Without any
            // connection it counts as an unused background app, and Android closes it within
            // seconds when memory is low. A plain binding starts it and keeps it alive.
            bound = context.bindService(new Intent("android.media.browse.MediaBrowserService")
                            .setComponent(new ComponentName(MUSIC, MUSIC_SERVICE)),
                    this, Context.BIND_AUTO_CREATE | Context.BIND_IMPORTANT);
            if (!bound) Log.w(TAG, "could not hold Amazon Music");
            search(hints);
        }

        /** Sends the search as soon as there is a player. */
        void search(Bundle extras) {
            if (done) return;
            MediaController player = findPlayer(context);
            if (player == null) {
                later(() -> search(extras), 300);
                return;
            }
            String before = title(player);
            long sent = SystemClock.elapsedRealtime();
            player.getTransportControls().playFromSearch(query, extras);
            later(() -> check(before, sent), 2500);
        }

        /** Amazon Music may still be starting, find nothing, or leave the song paused. */
        void check(String before, long sent) {
            if (done) return;
            MediaController player = findPlayer(context);
            PlaybackState state = player == null ? null : player.getPlaybackState();
            if (state == null || state.getState() == PlaybackState.STATE_NONE) {
                Log.i(TAG, "player wasn't ready, trying again");
                search(triedArtist ? artist() : hints);
                return;
            }
            boolean playing = state.getState() == PlaybackState.STATE_PLAYING
                    || state.getState() == PlaybackState.STATE_BUFFERING;
            boolean restarted = playing && state.getLastPositionUpdateTime() > sent && state.getPosition() < 3000;
            if (title(player).equals(before) && !restarted) {
                if (triedArtist) {
                    finish("gave up: Amazon Music found nothing new");
                } else {
                    Log.i(TAG, "nothing new, trying it as an artist");
                    triedArtist = true;
                    search(artist());
                }
            } else if (!triedArtist && hints.containsKey(MediaStore.EXTRA_MEDIA_TITLE) && isArtistName(player)) {
                Log.i(TAG, "that is an artist, playing the artist");
                triedArtist = true;
                search(artist());
            } else if (!playing) {
                Log.i(TAG, "was paused, pressing play");
                player.getTransportControls().play();
                later(() -> check("", sent), 1500);
            } else {
                Log.i(TAG, "playing");
                handler.postDelayed(() -> finish("done"), HOLD_MS);
            }
        }

        void later(Runnable step, long delay) {
            if (SystemClock.elapsedRealtime() > deadline) finish("gave up: Amazon Music didn't play");
            else handler.postDelayed(step, delay);
        }

        Bundle artist() {
            Bundle artist = new Bundle();
            artist.putString(SearchManager.QUERY, query);
            artist.putString(MediaStore.EXTRA_MEDIA_FOCUS, MediaStore.Audio.Artists.ENTRY_CONTENT_TYPE);
            artist.putString(MediaStore.EXTRA_MEDIA_ARTIST, query);
            return artist;
        }

        /** "Linkin Park" as a song search plays one single song. True if only the artist matches. */
        boolean isArtistName(MediaController controller) {
            MediaMetadata data = controller.getMetadata();
            return data != null && similar(query, data.getString(MediaMetadata.METADATA_KEY_ARTIST))
                    && !similar(query, data.getString(MediaMetadata.METADATA_KEY_TITLE));
        }

        /** Same name, allowing about one wrong letter in five ("linking park"). */
        static boolean similar(String a, String b) {
            if (a == null || b == null) return false;
            a = a.toLowerCase().replaceAll("[^\\p{L}\\p{N}]", "");
            b = b.toLowerCase().replaceAll("[^\\p{L}\\p{N}]", "");
            int[] row = new int[b.length() + 1];
            for (int j = 0; j <= b.length(); j++) row[j] = j;
            for (int i = 1; i <= a.length(); i++) {
                int diagonal = row[0];
                row[0] = i;
                for (int j = 1; j <= b.length(); j++) {
                    int above = row[j];
                    row[j] = Math.min(Math.min(above, row[j - 1]) + 1,
                            diagonal + (a.charAt(i - 1) == b.charAt(j - 1) ? 0 : 1));
                    diagonal = above;
                }
            }
            return row[b.length()] <= Math.max(a.length(), b.length()) / 5;
        }

        static String title(MediaController controller) {
            MediaMetadata data = controller.getMetadata();
            return data == null ? "" : data.getString(MediaMetadata.METADATA_KEY_TITLE) + "|"
                    + data.getString(MediaMetadata.METADATA_KEY_ARTIST);
        }

        void finish(String message) {
            if (done) return;
            done = true;
            handler.removeCallbacksAndMessages(null);
            Log.i(TAG, message);
            if (bound) context.unbindService(this);
            if (current == this) current = null;
        }

        @Override
        public void onServiceConnected(ComponentName name, IBinder service) {}

        @Override
        public void onServiceDisconnected(ComponentName name) {}
    }
}
