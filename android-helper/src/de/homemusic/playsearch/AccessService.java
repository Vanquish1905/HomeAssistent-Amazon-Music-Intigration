package de.homemusic.playsearch;

import android.service.notification.NotificationListenerService;

/** Only exists so Android grants access to the media player. It never reads a notification. */
public class AccessService extends NotificationListenerService {
}
