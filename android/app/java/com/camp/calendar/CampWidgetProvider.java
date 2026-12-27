package com.camp.calendar;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.widget.RemoteViews;

import org.json.JSONArray;
import org.json.JSONObject;

import java.time.LocalDate;
import java.time.format.TextStyle;
import java.util.Locale;

public class CampWidgetProvider extends AppWidgetProvider {
    public static final String ACTION_REFRESH = "com.camp.calendar.ACTION_REFRESH";
    public static final String ACTION_TOGGLE_THEME = "com.camp.calendar.ACTION_TOGGLE_THEME";
    public static final String ACTION_VOICE = "com.camp.calendar.ACTION_VOICE";
    public static final String EXTRA_EVENT_ID = "event_id";
    public static final String EXTRA_EVENT_DATE = "event_date";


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
        if (ACTION_TOGGLE_THEME.equals(action)) {
            Context app = context.getApplicationContext();
            Theme.toggle(app);
            updateAll(app);
            return;
        }
        if (ACTION_VOICE.equals(action)) {
            Context app = context.getApplicationContext();
            VoiceService.onWidgetTap(app);
            updateAll(app);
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
        if (ids == null || ids.length == 0) {
            return;
        }
        for (int id : ids) {
            updateWidget(context, manager, id);
        }
        manager.notifyAppWidgetViewDataChanged(ids, R.id.widget_list);
    }

    static void updateWidget(Context context, AppWidgetManager manager, int widgetId) {
        boolean light = Theme.isLight(context);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.widget);
        views.setInt(R.id.widget_root, "setBackgroundResource", Theme.widgetBg(light));
        views.setTextColor(R.id.widget_title, Theme.textPrimary(light));
        views.setTextColor(R.id.widget_empty, Theme.textSecondary(light));
        SharedPreferences prefs = Api.prefs(context);
        String syncAt = prefs.getString(Api.KEY_SYNC, "");
        int pending = Api.pendingCount(context);
        int voiceState = VoiceService.getState();
        if (voiceState == VoiceService.STATE_RECORDING) {
            views.setTextViewText(R.id.widget_voice, context.getString(R.string.widget_voice_send));
            views.setTextViewText(R.id.widget_status, context.getString(R.string.voice_listening_short));
            views.setTextColor(R.id.widget_status, Theme.accent(light));
        } else if (voiceState == VoiceService.STATE_PROCESSING) {
            views.setTextViewText(R.id.widget_voice, context.getString(R.string.widget_voice_wait));
            views.setTextViewText(R.id.widget_status, context.getString(R.string.voice_thinking_short));
            views.setTextColor(R.id.widget_status, Theme.accent(light));
        } else {
            views.setTextViewText(R.id.widget_voice, context.getString(R.string.widget_voice));
            if (pending > 0) {
                views.setTextViewText(R.id.widget_status, context.getString(R.string.widget_pending, pending));
                views.setTextColor(R.id.widget_status, Theme.accent(light));
            } else {
                views.setTextViewText(R.id.widget_status, syncAt.isEmpty()
                        ? context.getString(R.string.widget_status_offline)
                        : context.getString(R.string.widget_status_synced, syncAt));
                views.setTextColor(R.id.widget_status, Theme.textSecondary(light));
            }
        }
        views.setTextViewText(R.id.widget_theme, context.getString(
                light ? R.string.theme_dark_short : R.string.theme_light_short));
        views.setTextColor(R.id.widget_theme, Theme.textPrimary(light));
        views.setInt(R.id.widget_theme, "setBackgroundResource", Theme.widgetBtnBg(light));
        views.setOnClickPendingIntent(R.id.widget_theme, toggleThemePendingIntent(context));
        views.setTextColor(R.id.widget_refresh, Theme.textPrimary(light));
        views.setInt(R.id.widget_refresh, "setBackgroundResource", Theme.widgetBtnBg(light));
        views.setOnClickPendingIntent(R.id.widget_refresh, refreshPendingIntent(context));
        views.setOnClickPendingIntent(R.id.widget_voice, voicePendingIntent(context));
        // 除按钮外点小组件任意位置都进入 App 主页: 标题区/空白区/列表空白/日期标题行;
        // 事件行仍打开编辑面板
        PendingIntent openApp = mainPendingIntent(context);
        views.setOnClickPendingIntent(R.id.widget_header, openApp);
        views.setOnClickPendingIntent(R.id.widget_empty, openApp);
        views.setOnClickPendingIntent(R.id.widget_root, openApp);
        views.setTextViewText(R.id.widget_empty, syncAt.isEmpty()
                ? context.getString(R.string.widget_empty_offline)
                : context.getString(R.string.widget_empty_no_events));
        views.setEmptyView(R.id.widget_list, R.id.widget_empty);
        Intent serviceIntent = new Intent(context, CampWidgetService.class);
        serviceIntent.putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, widgetId);
        views.setRemoteAdapter(R.id.widget_list, serviceIntent);
        // 列表项统一走中转 Activity: 事件行 -> 编辑面板, 日期标题行/底部空白 -> 主页
        views.setPendingIntentTemplate(R.id.widget_list, clickTemplatePendingIntent(context));
        manager.updateAppWidget(widgetId, views);
    }

    /** 日期标题: 今天显示 Today, 星期由日期本地换算成英文缩写, 不依赖服务端中文 weekday. */
    static String dayLabel(JSONObject day) {
        int month = day.optInt("month");
        int dom = day.optInt("day");
        String weekday = englishWeekday(day.optString("date", ""), day.optString("weekday", ""));
        String label = month + "/" + dom + (weekday.isEmpty() ? "" : " " + weekday);
        if (day.optBoolean("is_today", false)) {
            return "Today · " + label;
        }
        return label;
    }

    private static String englishWeekday(String date, String fallback) {
        try {
            return LocalDate.parse(date).getDayOfWeek().getDisplayName(TextStyle.SHORT, Locale.ENGLISH);
        } catch (Exception e) {
            return fallback == null ? "" : fallback;
        }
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

    private static PendingIntent toggleThemePendingIntent(Context context) {
        Intent intent = new Intent(context, CampWidgetProvider.class);
        intent.setAction(ACTION_TOGGLE_THEME);
        return PendingIntent.getBroadcast(
                context,
                3001,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    static PendingIntent mainPendingIntent(Context context) {
        Intent intent = new Intent(context, MainActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        return PendingIntent.getActivity(
                context,
                5000,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private static PendingIntent voicePendingIntent(Context context) {
        Intent intent = new Intent(context, CampWidgetProvider.class);
        intent.setAction(ACTION_VOICE);
        return PendingIntent.getBroadcast(
                context,
                4000,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private static PendingIntent clickTemplatePendingIntent(Context context) {
        Intent intent = new Intent(context, WidgetClickActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        return PendingIntent.getActivity(
                context,
                2000,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_MUTABLE);
    }
}
