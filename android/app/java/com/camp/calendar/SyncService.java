package com.camp.calendar;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.IBinder;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/** 保持与电脑热点服务的 SSE 长连接, 收到 update 事件自动同步并刷新小组件. */
public class SyncService extends Service {
    private static final String CHANNEL_ID = "camp_sync";
    private static final int NOTIFY_ID = 1001;
    private volatile boolean running = false;
    private Thread worker;

    static void start(Context context) {
        try {
            Intent intent = new Intent(context, SyncService.class);
            if (Build.VERSION.SDK_INT >= 26) {
                context.startForegroundService(intent);
            } else {
                context.startService(intent);
            }
        } catch (Exception ignored) {
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        createChannel();
        startForeground(NOTIFY_ID, buildNotification(getString(R.string.notify_connecting)));
        running = true;
        worker = new Thread(this::loop, "camp-sse");
        worker.start();
    }

    private Notification buildNotification(String text) {
        Intent intent = new Intent(this, MainActivity.class);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= 23) {
            flags |= PendingIntent.FLAG_IMMUTABLE;
        }
        PendingIntent pending = PendingIntent.getActivity(this, 0, intent, flags);
        Notification.Builder builder = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(this, CHANNEL_ID)
                : new Notification.Builder(this);
        builder.setSmallIcon(android.R.drawable.stat_notify_sync)
                .setContentTitle(getString(R.string.app_name))
                .setContentText(text)
                .setContentIntent(pending)
                .setOngoing(true);
        return builder.build();
    }

    private void createChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationChannel channel = new NotificationChannel(
                    CHANNEL_ID, getString(R.string.notify_channel_name), NotificationManager.IMPORTANCE_LOW);
            channel.setDescription(getString(R.string.notify_channel_desc));
            channel.setShowBadge(false);
            NotificationManager manager = getSystemService(NotificationManager.class);
            if (manager != null) {
                manager.createNotificationChannel(channel);
            }
        }
    }

    private void updateNotification(String text) {
        try {
            NotificationManager manager = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            if (manager != null) {
                manager.notify(NOTIFY_ID, buildNotification(text));
            }
        } catch (Exception ignored) {
        }
    }

    private void loop() {
        while (running) {
            HttpURLConnection conn = null;
            try {
                Api.resolveBase(getApplicationContext());
                String base = Api.serverUrl(getApplicationContext());
                conn = (HttpURLConnection) new URL(base + "/api/stream").openConnection();
                conn.setConnectTimeout(3000);
                conn.setReadTimeout(30000);
                conn.setRequestProperty("Accept", "text/event-stream");
                int status = conn.getResponseCode();
                if (status != 200) {
                    throw new IllegalStateException("HTTP " + status);
                }
                updateNotification(getString(R.string.notify_connected));
                BufferedReader reader = new BufferedReader(
                        new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8));
                String line;
                boolean isUpdate = false;
                while (running && (line = reader.readLine()) != null) {
                    if (line.startsWith("event:")) {
                        isUpdate = "update".equals(line.substring(6).trim());
                    } else if (line.startsWith("data:") && isUpdate) {
                        isUpdate = false;
                        try {
                            Api.sync(getApplicationContext());
                        } catch (Exception ignored) {
                        }
                        CampWidgetProvider.updateAll(getApplicationContext());
                    } else if (line.isEmpty()) {
                        isUpdate = false;
                    }
                }
                reader.close();
            } catch (Exception ignored) {
            } finally {
                if (conn != null) {
                    conn.disconnect();
                }
            }
            if (!running) {
                break;
            }
            updateNotification(getString(R.string.notify_waiting));
            try {
                Thread.sleep(3000);
            } catch (InterruptedException e) {
                break;
            }
        }
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        running = false;
        if (worker != null) {
            worker.interrupt();
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
