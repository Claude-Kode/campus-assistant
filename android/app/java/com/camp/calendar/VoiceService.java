package com.camp.calendar;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.widget.Toast;

import org.json.JSONObject;

/**
 * 小组件 Voice 按钮的静默录音服务: 不弹窗也不跳 App.
 * 第一次点 Voice 开始录音 (按钮变成 Send, 标题栏显示 Listening...),
 * 再点 Send 停止并上传电脑, 结果用 Toast 提示并自动刷新小组件.
 */
public class VoiceService extends Service {
    static final int STATE_IDLE = 0;
    static final int STATE_RECORDING = 1;
    static final int STATE_PROCESSING = 2;

    private static final String ACTION_START = "com.camp.calendar.voice.START";
    private static final String ACTION_SEND = "com.camp.calendar.voice.SEND";
    private static final String CHANNEL_ID = "camp_voice";
    private static final int NOTIFY_ID = 1002;
    private static final int MIN_DURATION_MS = 250;

    private static volatile int state = STATE_IDLE;

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private VoiceRecorder recorder;

    static int getState() {
        return state;
    }

    /** 小组件 Voice/Send 按钮点击入口: idle -> 开始录音; recording -> 停止并发送; processing -> 忽略. */
    static void onWidgetTap(Context context) {
        Context app = context.getApplicationContext();
        try {
            if (state == STATE_IDLE) {
                state = STATE_RECORDING;
                Intent intent = new Intent(app, VoiceService.class).setAction(ACTION_START);
                if (Build.VERSION.SDK_INT >= 26) {
                    app.startForegroundService(intent);
                } else {
                    app.startService(intent);
                }
            } else if (state == STATE_RECORDING) {
                state = STATE_PROCESSING;
                app.startService(new Intent(app, VoiceService.class).setAction(ACTION_SEND));
            }
        } catch (Exception e) {
            state = STATE_IDLE;
            Toast.makeText(app, app.getString(R.string.voice_failed, String.valueOf(e.getMessage())),
                    Toast.LENGTH_LONG).show();
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        createChannel();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent == null ? null : intent.getAction();
        if (ACTION_START.equals(action)) {
            begin();
        } else if (ACTION_SEND.equals(action)) {
            send();
        }
        return START_NOT_STICKY;
    }

    private void begin() {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            state = STATE_IDLE;
            Toast.makeText(getApplicationContext(), R.string.voice_need_permission, Toast.LENGTH_LONG).show();
            CampWidgetProvider.updateAll(getApplicationContext());
            stopSelf();
            return;
        }
        try {
            startForegroundCompat(buildNotification(getString(R.string.notify_voice_listening)));
        } catch (Exception e) {
            state = STATE_IDLE;
            Toast.makeText(getApplicationContext(),
                    getString(R.string.voice_failed, String.valueOf(e.getMessage())), Toast.LENGTH_LONG).show();
            CampWidgetProvider.updateAll(getApplicationContext());
            stopSelf();
            return;
        }
        recorder = new VoiceRecorder();
        boolean ok = recorder.start(() -> mainHandler.post(this::send));
        if (!ok) {
            recorder = null;
            Toast.makeText(getApplicationContext(), R.string.voice_mic_failed, Toast.LENGTH_LONG).show();
            finishIdle();
        }
    }

    private void send() {
        if (state == STATE_IDLE) {
            return;
        }
        state = STATE_PROCESSING;
        final VoiceRecorder r = recorder;
        recorder = null;
        if (r == null) {
            finishIdle();
            return;
        }
        r.stop();
        byte[] pcm = r.pcm();
        if (pcm == null || VoiceRecorder.durationMs(pcm) < MIN_DURATION_MS) {
            Toast.makeText(getApplicationContext(), R.string.voice_too_short, Toast.LENGTH_SHORT).show();
            finishIdle();
            return;
        }
        updateNotification(getString(R.string.notify_voice_thinking));
        CampWidgetProvider.updateAll(this);
        final byte[] wav = VoiceRecorder.buildWav(pcm);
        new Thread(() -> {
            try {
                Api.resolveBase(getApplicationContext());
                JSONObject result = Api.voice(getApplicationContext(), wav);
                try {
                    Api.sync(getApplicationContext());
                } catch (Exception ignored) {
                }
                String transcript = result.optString("transcript", "");
                String reply = result.optString("reply", "");
                String message = transcript.isEmpty()
                        ? reply : getString(R.string.voice_you_said, transcript);
                if (!transcript.isEmpty() && !reply.isEmpty()) {
                    message = message + "\n" + reply;
                }
                final String toastText = message.trim();
                mainHandler.post(() -> {
                    if (!toastText.isEmpty()) {
                        Toast.makeText(getApplicationContext(), toastText, Toast.LENGTH_LONG).show();
                    }
                    finishIdle();
                });
            } catch (Exception e) {
                final String error = getString(R.string.voice_failed, String.valueOf(e.getMessage()));
                mainHandler.post(() -> {
                    Toast.makeText(getApplicationContext(), error, Toast.LENGTH_LONG).show();
                    finishIdle();
                });
            }
        }, "camp-voice-upload").start();
    }

    private void finishIdle() {
        state = STATE_IDLE;
        CampWidgetProvider.updateAll(getApplicationContext());
        try {
            stopForeground(STOP_FOREGROUND_REMOVE);
        } catch (Exception ignored) {
        }
        stopSelf();
    }

    private void startForegroundCompat(Notification notification) {
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(NOTIFY_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
        } else {
            startForeground(NOTIFY_ID, notification);
        }
    }

    private Notification buildNotification(String text) {
        Intent intent = new Intent(this, MainActivity.class);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE;
        PendingIntent pending = PendingIntent.getActivity(this, 0, intent, flags);
        Notification.Builder builder = new Notification.Builder(this, CHANNEL_ID);
        builder.setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setContentTitle(getString(R.string.app_name))
                .setContentText(text)
                .setContentIntent(pending)
                .setOngoing(true);
        return builder.build();
    }

    private void createChannel() {
        NotificationChannel channel = new NotificationChannel(
                CHANNEL_ID, getString(R.string.notify_voice_channel_name), NotificationManager.IMPORTANCE_LOW);
        channel.setDescription(getString(R.string.notify_voice_channel_desc));
        channel.setShowBadge(false);
        NotificationManager manager = getSystemService(NotificationManager.class);
        if (manager != null) {
            manager.createNotificationChannel(channel);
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

    @Override
    public void onDestroy() {
        if (recorder != null) {
            recorder.cancel();
            recorder = null;
        }
        if (state != STATE_IDLE) {
            state = STATE_IDLE;
            CampWidgetProvider.updateAll(getApplicationContext());
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
