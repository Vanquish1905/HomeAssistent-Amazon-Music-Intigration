package de.homemusic.playsearch;

import android.app.SearchManager;
import android.content.BroadcastReceiver;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.media.MediaMetadata;
import android.media.browse.MediaBrowser;
import android.media.session.MediaController;
import android.media.session.MediaSessionManager;
import android.media.session.PlaybackState;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.provider.MediaStore;
import android.util.Log;

/** Gets "query" from Home Assistant and hands it to Amazon Music as "play from search". */
public class PlayReceiver extends BroadcastReceiver {
    static final String TAG = "PlaySearchHelper";
    static final String MUSIC = "com.amazon.mp3";
    static final String MUSIC_SERVICE = "com.amazon.mp3.auto.AutoMusicService";
    /** Optional details that Home Assistant may add to the search. */
    static final String[] HINTS = {MediaStore.EXTRA_MEDIA_FOCUS, MediaStore.EXTRA_MEDIA_ARTIST,
            MediaStore.EXTRA_MEDIA_ALBUM, MediaStore.EXTRA_MEDIA_TITLE, MediaStore.EXTRA_MEDIA_PLAYLIST, SearchManager.QUERY};
    static final long GIVE_UP_MS = 9000; // Android allows a receiver about 10 seconds

    @Override
    public void onReceive(Context received, Intent intent) {
        String query = intent.getStringExtra(SearchManager.QUERY);
        if (query == null || query.trim().isEmpty()) return;
        Bundle hints = new Bundle();
        for (String key : HINTS) {
            String value = intent.getStringExtra(key);
            if (value != null) hints.putString(key, value);
        }
        new Request(received.getApplicationContext(), query.trim(), hints, goAsync()).start();
    }

    static class Request {
        final Context context;
        final String query;
        final Bundle hints;
        final PendingResult result;
        final Handler handler = new Handler(Looper.getMainLooper());
        MediaBrowser browser;
        boolean done;

        Request(Context context, String query, Bundle hints, PendingResult result) {
            this.context = context;
            this.query = query;
            this.hints = hints;
            this.result = result;
        }

        void start() {
            MediaController running = findRunning();
            if (running != null) {
                play(running, "running player");
                return;
            }
            // Amazon Music isn't running: start its player service in the background.
            handler.postDelayed(() -> finish("gave up: Amazon Music did not start a player"), GIVE_UP_MS);
            browser = new MediaBrowser(context, new ComponentName(MUSIC, MUSIC_SERVICE),
                    new MediaBrowser.ConnectionCallback() {
                        @Override
                        public void onConnected() {
                            play(new MediaController(context, browser.getSessionToken()), "started player");
                        }

                        @Override
                        public void onConnectionFailed() {
                            Log.w(TAG, "player service refused, waiting for a running player");
                            waitForPlayer();
                        }
                    }, null);
            browser.connect();
        }

        void waitForPlayer() {
            if (done) return;
            MediaController running = findRunning();
            if (running != null) play(running, "player after waiting");
            else handler.postDelayed(this::waitForPlayer, 300);
        }

        MediaController findRunning() {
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

        void play(MediaController controller, String how) {
            if (done) return;
            String before = title(controller);
            long sent = SystemClock.elapsedRealtime();
            controller.getTransportControls().playFromSearch(query, hints);
            handler.postDelayed(() -> check(controller, how, before, sent), 2500);
        }

        /** Amazon Music may find nothing for a song search, or load the song but leave it paused. */
        void check(MediaController controller, String how, String before, long sent) {
            if (done) return;
            PlaybackState state = controller.getPlaybackState();
            boolean playing = state != null && (state.getState() == PlaybackState.STATE_PLAYING
                    || state.getState() == PlaybackState.STATE_BUFFERING);
            boolean restarted = playing && state.getLastPositionUpdateTime() > sent && state.getPosition() < 3000;
            String next = "ok";
            if (title(controller).equals(before) && !restarted) {
                next = "nothing new, tried as artist";
                playArtist(controller);
            } else if (hints.containsKey(MediaStore.EXTRA_MEDIA_TITLE) && isArtistName(controller)) {
                next = "that is an artist, playing the artist";
                playArtist(controller);
            } else if (!playing) {
                next = "was paused, pressed play";
                controller.getTransportControls().play();
            }
            String message = "sent to " + how + ": " + next;
            // Keep the connection for a moment so the player isn't closed before it starts.
            handler.postDelayed(() -> finish(message), 1500);
        }

        void playArtist(MediaController controller) {
            Bundle artist = new Bundle();
            artist.putString(SearchManager.QUERY, query);
            artist.putString(MediaStore.EXTRA_MEDIA_FOCUS, MediaStore.Audio.Artists.ENTRY_CONTENT_TYPE);
            artist.putString(MediaStore.EXTRA_MEDIA_ARTIST, query);
            controller.getTransportControls().playFromSearch(query, artist);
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
            Log.i(TAG, message);
            if (browser != null) browser.disconnect();
            result.finish();
        }
    }
}
