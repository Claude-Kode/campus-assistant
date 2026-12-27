package com.camp.calendar;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.widget.RemoteViews;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

public class CampWidgetProvider extends AppWidgetProvider {
    public static final String ACTION_REFRESH = "com.camp.calendar.ACTION_REFRESH";
    public static final String ACTION_DELETE = "com.camp.calendar.ACTION_DELETE";
    public static final String EXTRA_EVENT_ID = "event_id";
    private static final int MAX_ROWS = 8;

    static class Row {
        int id;
        String time;
        String title;
        String meta;
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        String action = intent.getAction();
        if (ACTION_REFRESH.equals(action)) {
            final Context app = context.getApplicationContext();
            SyncService.start(app);
            final PendingResult pending = goAsync();
            new Thread(() -> {
                try {
                    refreshNow(app);
                } finally {
                    pending.finish();
                }
            }).start();
            return;
        }
        if (ACTION_DELETE.equals(action)) {
            final Context app = context.getApplicationContext();
            final int eventId = intent.getIntExtra(EXTRA_EVENT_ID, -1);
            final PendingResult pending = goAsync();
            new Thread(() -> {
                String message;
                try {
                    boolean online = Api.deleteOrQueue(app, eventId);
                    message = online ? "已删除" : "已离线删除, 点刷新同步";
                } catch (Exception e) {
                    message = "删除失败: " + e.getMessage();
                }
                updateAll(app);
                final String toastText = message;
                new Handler(Looper.getMainLooper()).post(
                        () -> Toast.makeText(app, toastText, Toast.LENGTH_SHORT).show());
                pending.finish();
            }).start();
            return;
        }
        if (AppWidgetManager.ACTION_APPWIDGET_UPDATE.equals(action)) {
            final Context app = context.getApplicationContext();
            int[] ids = intent.getIntArrayExtra(AppWidgetManager.EXTRA_APPWIDGET_IDS);
            if (ids != null) {
                AppWidgetManager manager = AppWidgetManager.getInstance(app);
                for (int id : ids) {
                    updateWidget(app, manager, id);
                }
            }
            final PendingResult pending = goAsync();
            new Thread(() -> {
                try {
                    refreshNow(app);
                } finally {
                    pending.finish();
                }
            }).start();
            return;
        }
        super.onReceive(context, intent);
    }

    static void refreshNow(Context context) {
        try {
            Api.sync(context);
        } catch (Exception ignored) {
        }
        updateAll(context);
    }

    static void refreshAsync(Context context) {
        final Context app = context.getApplicationContext();
        new Thread(() -> refreshNow(app)).start();
    }

    static void updateAll(Context context) {
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        ComponentName name = new ComponentName(context, CampWidgetProvider.class);
        int[] ids = manager.getAppWidgetIds(name);
        for (int id : ids) {
            updateWidget(context, manager, id);
        }
    }

    static void updateWidget(Context context, AppWidgetManager manager, int widgetId) {
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.widget);
        SharedPreferences prefs = Api.prefs(context);
        String syncAt = prefs.getString(Api.KEY_SYNC, "");
        int pending = Api.pendingCount(context);
        if (pending > 0) {
            views.setTextViewText(R.id.widget_status, "待同步 " + pending + " 条");
            views.setTextColor(R.id.widget_status, 0xFFFF9166);
        } else {
            views.setTextViewText(R.id.widget_status, syncAt.isEmpty() ? "未连接" : "已同步 " + syncAt);
            views.setTextColor(R.id.widget_status, 0xFF8FB0C9);
        }
        views.setOnClickPendingIntent(R.id.widget_refresh, refreshPendingIntent(context));
        views.setOnClickPendingIntent(R.id.widget_voice, voicePendingIntent(context));

        List<Row> rows = readRows(prefs.getString(Api.KEY_CACHE, ""));
        views.removeAllViews(R.id.widget_rows);
        if (rows.isEmpty()) {
            views.setViewVisibility(R.id.widget_empty, View.VISIBLE);
            views.setTextViewText(R.id.widget_empty, syncAt.isEmpty() ? "未连接, 点刷新重试" : "暂无日程");
        } else {
            views.setViewVisibility(R.id.widget_empty, View.GONE);
            for (Row row : rows) {
                RemoteViews item = new RemoteViews(context.getPackageName(), R.layout.widget_row);
                item.setTextViewText(R.id.row_time, row.time);
                item.setTextViewText(R.id.row_title, row.title);
                if (row.meta.isEmpty()) {
                    item.setViewVisibility(R.id.row_meta, View.GONE);
                } else {
                    item.setViewVisibility(R.id.row_meta, View.VISIBLE);
                    item.setTextViewText(R.id.row_meta, row.meta);
                }
                item.setOnClickPendingIntent(R.id.row_body, editPendingIntent(context, row.id));
                item.setOnClickPendingIntent(R.id.row_delete, deletePendingIntent(context, row.id));
                views.addView(R.id.widget_rows, item);
            }
        }
        manager.updateAppWidget(widgetId, views);
    }

    static List<Row> readRows(String raw) {
        List<Row> rows = new ArrayList<>();
        if (raw == null || raw.isEmpty()) {
            return rows;
        }
        try {
            JSONObject state = new JSONObject(raw);
            JSONArray days = state.optJSONArray("days");
            if (days == null) {
                return rows;
            }
            for (int i = 0; i < days.length() && rows.size() < MAX_ROWS; i++) {
                JSONObject day = days.getJSONObject(i);
                JSONArray events = day.optJSONArray("events");
                if (events == null) {
                    continue;
                }
                String dayLabel;
                if (day.optBoolean("is_today", false)) {
                    dayLabel = "今天";
                } else {
                    dayLabel = day.optInt("month") + "/" + day.optInt("day") + " " + day.optString("weekday");
                }
                for (int j = 0; j < events.length() && rows.size() < MAX_ROWS; j++) {
                    JSONObject ev = events.getJSONObject(j);
                    Row row = new Row();
                    row.id = ev.optInt("id", -1);
                    String start = ev.optString("start", "");
                    String end = ev.optString("end", "");
                    String span = start;
                    if (!start.isEmpty() && !end.isEmpty()) {
                        span = start + "-" + end;
                    }
                    row.time = span.isEmpty() ? dayLabel : dayLabel + " " + span;
                    row.title = ev.optString("title", "(无标题)");
                    StringBuilder meta = new StringBuilder();
                    String place = ev.optString("place", "");
                    String teacher = ev.optString("teacher", "");
                    String extra = ev.optString("extra", "");
                    String note = ev.optString("note", "");
                    if (!place.isEmpty()) {
                        meta.append(place);
                    }
                    String who = !teacher.isEmpty() ? teacher : extra;
                    if (!who.isEmpty()) {
                        if (meta.length() > 0) {
                            meta.append(" · ");
                        }
                        meta.append(who);
                    }
                    if (!note.isEmpty()) {
                        if (meta.length() > 0) {
                            meta.append(" · ");
                        }
                        meta.append(note);
                    }
                    row.meta = meta.toString();
                    rows.add(row);
                }
            }
        } catch (Exception ignored) {
        }
        return rows;
    }

    private static PendingIntent refreshPendingIntent(Context context) {
        Intent intent = new Intent(context, CampWidgetProvider.class);
        intent.setAction(ACTION_REFRESH);
        return PendingIntent.getBroadcast(
                context,
                1001,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private static PendingIntent voicePendingIntent(Context context) {
        Intent intent = new Intent(context, VoiceActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        return PendingIntent.getActivity(
                context,
                4000,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private static PendingIntent editPendingIntent(Context context, int eventId) {
        Intent intent = new Intent(context, EditActivity.class);
        intent.putExtra(EXTRA_EVENT_ID, eventId);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        return PendingIntent.getActivity(
                context,
                2000 + eventId,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private static PendingIntent deletePendingIntent(Context context, int eventId) {
        Intent intent = new Intent(context, CampWidgetProvider.class);
        intent.setAction(ACTION_DELETE);
        intent.putExtra(EXTRA_EVENT_ID, eventId);
        return PendingIntent.getBroadcast(
                context,
                3000 + eventId,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }
}
