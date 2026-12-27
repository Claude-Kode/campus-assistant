package com.camp.calendar;

import android.app.Activity;
import android.app.Dialog;
import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.content.ComponentName;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.os.Build;
import android.os.Bundle;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.util.TypedValue;
import android.view.LayoutInflater;
import android.view.MotionEvent;
import android.view.View;
import android.view.Window;
import android.widget.LinearLayout;
import android.widget.NumberPicker;
import android.widget.PopupWindow;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.time.LocalDate;
import java.time.YearMonth;
import java.time.format.TextStyle;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

public class MainActivity extends Activity {
    static class Event {
        int id;
        String start = "";
        String end = "";
        String title = "";
        String meta = "";
    }

    private static final int MIN_VOICE_MS = 250;

    private TextView serverInfo;
    private View voiceButton;
    private TextView voicePanel;
    private TextView monthLabel;
    private TextView yearLabel;
    private TextView dayNum;
    private TextView dayTitle;
    private TextView daySub;
    private TextView dayHoliday;
    private TextView dayEmpty;
    private CalendarView calendarView;
    private LinearLayout eventsContainer;
    private boolean lightTheme;
    private boolean syncing;
    private VoiceRecorder appRecorder;
    private boolean appUploading;

    private LocalDate today = LocalDate.now();
    private LocalDate selectedDate = today;
    private YearMonth currentMonth = YearMonth.from(today);
    private boolean selectionInitialized;
    private final Map<String, List<Event>> eventsByDate = new HashMap<>();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        lightTheme = Theme.isLight(this);
        setTheme(lightTheme ? R.style.AppThemeLight : R.style.AppTheme);
        setContentView(R.layout.activity_main);

        serverInfo = findViewById(R.id.server_info);
        voiceButton = findViewById(R.id.main_voice);
        voicePanel = findViewById(R.id.voice_panel);
        monthLabel = findViewById(R.id.cal_month);
        yearLabel = findViewById(R.id.cal_year);
        dayNum = findViewById(R.id.day_num);
        dayTitle = findViewById(R.id.day_title);
        daySub = findViewById(R.id.day_sub);
        dayHoliday = findViewById(R.id.day_holiday);
        dayEmpty = findViewById(R.id.day_empty);
        calendarView = findViewById(R.id.calendar_view);
        eventsContainer = findViewById(R.id.events_container);

        calendarView.setOnDateSelectedListener(this::selectDate);
        findViewById(R.id.cal_prev).setOnClickListener(v -> shiftMonth(-1));
        findViewById(R.id.cal_next).setOnClickListener(v -> shiftMonth(1));
        findViewById(R.id.cal_today).setOnClickListener(v -> selectDate(today));
        findViewById(R.id.main_overflow).setOnClickListener(this::showOverflowMenu);
        voiceButton.setOnTouchListener((v, event) -> {
            switch (event.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    startAppVoice();
                    return true;
                case MotionEvent.ACTION_UP:
                    finishAppVoice();
                    v.performClick();
                    return true;
                case MotionEvent.ACTION_CANCEL:
                    cancelAppVoice();
                    return true;
                default:
                    return false;
            }
        });
        voiceButton.setOnClickListener(v -> {
        });
        voicePanel.setOnClickListener(v -> {
            if (appRecorder == null && !appUploading) {
                voicePanel.setVisibility(View.GONE);
            }
        });

        render();
        SyncService.start(getApplicationContext());
        refreshInBackground();
    }

    private void refreshInBackground() {
        new Thread(() -> {
            try {
                Api.sync(getApplicationContext());
            } catch (Exception ignored) {
            }
            CampWidgetProvider.updateAll(getApplicationContext());
            runOnUiThread(() -> {
                if (!isFinishing() && !isDestroyed()) {
                    render();
                }
            });
        }, "camp-main-sync").start();
    }

    private void requestPinWidget() {
        AppWidgetManager manager = AppWidgetManager.getInstance(this);
        ComponentName provider = new ComponentName(this, CampWidgetProvider.class);
        if (Build.VERSION.SDK_INT >= 26 && manager.isRequestPinAppWidgetSupported()) {
            Intent intent = new Intent(this, MainActivity.class);
            int flags = PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE;
            PendingIntent success = PendingIntent.getActivity(this, 0, intent, flags);
            manager.requestPinAppWidget(provider, null, success);
        } else {
            Toast.makeText(this, R.string.main_pin_unsupported, Toast.LENGTH_LONG).show();
        }
    }

    private float dp() {
        return getResources().getDisplayMetrics().density;
    }

    private void toggleTheme() {
        Theme.toggle(getApplicationContext());
        CampWidgetProvider.updateAll(getApplicationContext());
        recreate();
    }

    private void showOverflowMenu(View anchor) {
        View content = LayoutInflater.from(this).inflate(R.layout.popup_menu, null);
        TextView themeLabel = content.findViewById(R.id.menu_theme_label);
        TextView daysLabel = content.findViewById(R.id.menu_days_label);
        themeLabel.setText(Theme.isLight(this) ? R.string.menu_dark_mode : R.string.menu_light_mode);
        daysLabel.setText(getString(R.string.main_widget_days, Api.widgetDays(this)));
        final int width = (int) (232 * dp());
        final PopupWindow popup = new PopupWindow(
                content, width, android.view.ViewGroup.LayoutParams.WRAP_CONTENT, true);
        popup.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
        popup.setOutsideTouchable(true);
        popup.setElevation(12 * dp());
        content.findViewById(R.id.menu_sync).setOnClickListener(v -> {
            popup.dismiss();
            syncNow();
        });
        content.findViewById(R.id.menu_theme).setOnClickListener(v -> {
            popup.dismiss();
            toggleTheme();
        });
        content.findViewById(R.id.menu_days).setOnClickListener(v -> {
            popup.dismiss();
            showWidgetDaysDialog();
        });
        content.findViewById(R.id.menu_widget).setOnClickListener(v -> {
            popup.dismiss();
            requestPinWidget();
        });
        popup.showAsDropDown(anchor, -(width - anchor.getWidth()), (int) (6 * dp()));
    }

    private void showWidgetDaysDialog() {
        final Dialog dialog = new Dialog(this);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        dialog.setContentView(R.layout.dialog_widget_days);

        final NumberPicker picker = dialog.findViewById(R.id.days_picker);
        int min = Api.WIDGET_DAYS_MIN;
        int max = Api.WIDGET_DAYS_MAX;
        String[] labels = new String[max - min + 1];
        for (int i = 0; i < labels.length; i++) {
            labels[i] = getString(R.string.widget_days_item, min + i);
        }
        picker.setMinValue(min);
        picker.setMaxValue(max);
        picker.setDisplayedValues(labels);
        final int initialDays = Api.widgetDays(this);
        picker.setValue(initialDays);
        picker.setWrapSelectorWheel(false);
        picker.setDescendantFocusability(NumberPicker.FOCUS_BLOCK_DESCENDANTS);
        final TextView preset7 = dialog.findViewById(R.id.preset_7);
        final TextView preset14 = dialog.findViewById(R.id.preset_14);
        preset7.setBackgroundResource(initialDays == 7 ? R.drawable.accent_tint_bg : 0);
        preset14.setBackgroundResource(initialDays == 14 ? R.drawable.accent_tint_bg : 0);
        picker.setOnValueChangedListener((p, oldVal, newVal) -> {
            preset7.setBackgroundResource(newVal == 7 ? R.drawable.accent_tint_bg : 0);
            preset14.setBackgroundResource(newVal == 14 ? R.drawable.accent_tint_bg : 0);
        });
        preset7.setOnClickListener(v -> picker.setValue(7));
        preset14.setOnClickListener(v -> picker.setValue(14));
        dialog.findViewById(R.id.dialog_cancel).setOnClickListener(v -> dialog.dismiss());
        dialog.findViewById(R.id.dialog_save).setOnClickListener(v -> {
            int days = picker.getValue();
            Api.setWidgetDays(getApplicationContext(), days);
            CampWidgetProvider.updateAll(getApplicationContext());
            render();
            Toast.makeText(this, getString(R.string.widget_days_saved, days), Toast.LENGTH_SHORT).show();
            dialog.dismiss();
        });

        dialog.show();
        Window window = dialog.getWindow();
        if (window != null) {
            window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            int width = (int) (320 * dp());
            window.setLayout(width, android.view.WindowManager.LayoutParams.WRAP_CONTENT);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        // 小组件里切换主题后回到主页时, 需要按新主题重建界面
        if (lightTheme != Theme.isLight(this)) {
            recreate();
            return;
        }
        render();
    }

    private int themeColor(int attr) {
        TypedValue tv = new TypedValue();
        if (getTheme().resolveAttribute(attr, tv, true)) {
            return tv.data;
        }
        return 0xFF888888;
    }

    private void loadCache() {
        eventsByDate.clear();
        String raw = Api.prefs(this).getString(Api.KEY_CACHE, "");
        if (raw == null || raw.isEmpty()) {
            return;
        }
        try {
            JSONObject state = new JSONObject(raw);
            String todayStr = state.optString("today", "");
            if (!todayStr.isEmpty()) {
                try {
                    today = LocalDate.parse(todayStr);
                } catch (Exception ignored) {
                }
            }
            JSONArray days = state.optJSONArray("days");
            if (days == null) {
                return;
            }
            for (int i = 0; i < days.length(); i++) {
                JSONObject day = days.getJSONObject(i);
                String date = day.optString("date", "");
                JSONArray events = day.optJSONArray("events");
                if (date.isEmpty() || events == null || events.length() == 0) {
                    continue;
                }
                List<Event> list = new ArrayList<>();
                for (int j = 0; j < events.length(); j++) {
                    JSONObject ev = events.getJSONObject(j);
                    Event e = new Event();
                    e.id = ev.optInt("id", -1);
                    e.start = ev.optString("start", "");
                    e.end = ev.optString("end", "");
                    e.title = ev.optString("title", getString(R.string.main_untitled));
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
                    e.meta = meta.toString();
                    list.add(e);
                }
                eventsByDate.put(date, list);
            }
        } catch (Exception ignored) {
        }
    }

    private void render() {
        loadCache();
        if (!selectionInitialized) {
            selectedDate = today;
            currentMonth = YearMonth.from(today);
            selectionInitialized = true;
        }
        renderStatus();
        renderCalendar();
        renderDay();
    }

    private void renderStatus() {
        String syncAt = Api.prefs(this).getString(Api.KEY_SYNC, "");
        int pending = Api.pendingCount(this);
        String text;
        int dotColor;
        if (pending > 0) {
            text = getString(R.string.widget_pending, pending);
            dotColor = themeColor(R.attr.campAccent);
        } else if (syncAt.isEmpty()) {
            text = getString(R.string.widget_status_offline);
            dotColor = themeColor(R.attr.campTextSecondary);
        } else {
            text = getString(R.string.widget_status_synced, syncAt);
            dotColor = themeColor(R.attr.campOkText);
        }
        SpannableString line = new SpannableString("●  " + text);
        line.setSpan(new ForegroundColorSpan(dotColor), 0, 1, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        serverInfo.setText(line);
        serverInfo.setTextColor(themeColor(R.attr.campTextSecondary));
    }

    private void renderCalendar() {
        monthLabel.setText(currentMonth.getMonth().getDisplayName(TextStyle.FULL, Locale.ENGLISH));
        yearLabel.setText(String.valueOf(currentMonth.getYear()));
        Map<String, Integer> counts = new HashMap<>();
        for (Map.Entry<String, List<Event>> entry : eventsByDate.entrySet()) {
            counts.put(entry.getKey(), entry.getValue().size());
        }
        calendarView.setData(currentMonth, today, selectedDate, counts, Theme.isLight(this));
    }

    private void renderDay() {
        dayNum.setText(String.valueOf(selectedDate.getDayOfMonth()));
        dayTitle.setText(selectedDate.getDayOfWeek().getDisplayName(TextStyle.FULL, Locale.ENGLISH));
        daySub.setText(selectedDate.getMonth().getDisplayName(TextStyle.FULL, Locale.ENGLISH)
                + " " + selectedDate.getYear());
        String holiday = Holidays.nameOf(this, selectedDate);
        if (holiday.isEmpty()) {
            dayHoliday.setVisibility(View.GONE);
        } else {
            dayHoliday.setText(holiday);
            dayHoliday.setVisibility(View.VISIBLE);
        }

        eventsContainer.removeAllViews();
        List<Event> list = eventsByDate.get(selectedDate.toString());
        if (list == null || list.isEmpty()) {
            dayEmpty.setVisibility(View.VISIBLE);
            return;
        }
        dayEmpty.setVisibility(View.GONE);
        LayoutInflater inflater = LayoutInflater.from(this);
        for (Event e : list) {
            View card = inflater.inflate(R.layout.item_event, eventsContainer, false);
            TextView time = card.findViewById(R.id.item_time);
            TextView title = card.findViewById(R.id.item_title);
            TextView meta = card.findViewById(R.id.item_meta);
            String span = e.start;
            if (!e.start.isEmpty() && !e.end.isEmpty()) {
                span = e.start + "-" + e.end;
            }
            time.setText(span.isEmpty() ? "All day" : span);
            title.setText(e.title);
            if (e.meta.isEmpty()) {
                meta.setVisibility(View.GONE);
            } else {
                meta.setText(e.meta);
                meta.setVisibility(View.VISIBLE);
            }
            final int eventId = e.id;
            card.setOnClickListener(v -> {
                Intent intent = new Intent(MainActivity.this, EditActivity.class);
                intent.putExtra(CampWidgetProvider.EXTRA_EVENT_ID, eventId);
                startActivity(intent);
            });
            eventsContainer.addView(card);
        }
    }

    private void selectDate(LocalDate date) {
        selectedDate = date;
        currentMonth = YearMonth.from(date);
        renderCalendar();
        renderDay();
    }

    private void shiftMonth(int delta) {
        currentMonth = currentMonth.plusMonths(delta);
        int day = Math.min(selectedDate.getDayOfMonth(), currentMonth.lengthOfMonth());
        selectedDate = currentMonth.atDay(day);
        renderCalendar();
        renderDay();
    }

    private void startAppVoice() {
        if (appUploading || appRecorder != null) {
            return;
        }
        if (voicePanel.getVisibility() == View.VISIBLE) {
            voicePanel.setVisibility(View.GONE);
        }
        appRecorder = new VoiceRecorder();
        boolean ok = appRecorder.start(() -> runOnUiThread(() -> {
            if (appRecorder != null) {
                finishAppVoice();
            }
        }));
        if (!ok) {
            appRecorder = null;
            showVoicePanel(getString(R.string.voice_mic_failed), true);
            return;
        }
        voiceButton.setAlpha(0.65f);
        showVoicePanel(getString(R.string.app_voice_listening), true);
    }

    private void finishAppVoice() {
        if (appRecorder == null) {
            return;
        }
        appRecorder.stop();
        byte[] pcm = appRecorder.pcm();
        appRecorder = null;
        voiceButton.setAlpha(1.0f);
        if (pcm == null || VoiceRecorder.durationMs(pcm) < MIN_VOICE_MS) {
            showVoicePanel(getString(R.string.app_voice_hold_hint), false);
            return;
        }
        showVoicePanel(getString(R.string.app_voice_processing), true);
        appUploading = true;
        final byte[] wav = VoiceRecorder.buildWav(pcm);
        new Thread(() -> {
            try {
                Api.resolveBase(getApplicationContext());
                JSONObject result = Api.voice(getApplicationContext(), wav);
                try {
                    Api.sync(getApplicationContext());
                } catch (Exception ignored) {
                }
                CampWidgetProvider.updateAll(getApplicationContext());
                String transcript = result.optString("transcript", "");
                String reply = result.optString("reply", "");
                String text = transcript.isEmpty()
                        ? reply : getString(R.string.voice_you_said, transcript);
                if (!transcript.isEmpty() && !reply.isEmpty()) {
                    text = text + "\n" + reply;
                }
                final String panelText = text.trim();
                runOnUiThread(() -> {
                    appUploading = false;
                    if (isFinishing() || isDestroyed()) {
                        return;
                    }
                    render();
                    if (!panelText.isEmpty()) {
                        showVoicePanel(panelText, false);
                    } else {
                        voicePanel.setVisibility(View.GONE);
                    }
                });
            } catch (Exception e) {
                final String error = getString(R.string.voice_failed, String.valueOf(e.getMessage()));
                runOnUiThread(() -> {
                    appUploading = false;
                    if (isFinishing() || isDestroyed()) {
                        return;
                    }
                    showVoicePanel(error, true);
                });
            }
        }, "camp-voice-upload").start();
    }

    private void cancelAppVoice() {
        if (appRecorder != null) {
            appRecorder.cancel();
            appRecorder = null;
        }
        voiceButton.setAlpha(1.0f);
        if (!appUploading) {
            voicePanel.setVisibility(View.GONE);
        }
    }

    private void showVoicePanel(String text, boolean accent) {
        voicePanel.setText(text);
        voicePanel.setTextColor(themeColor(accent ? R.attr.campAccent : R.attr.campTextPrimary));
        voicePanel.setVisibility(View.VISIBLE);
    }

    private void syncNow() {
        if (syncing) {
            return;
        }
        syncing = true;
        new Thread(() -> {
            String error = null;
            try {
                Api.sync(getApplicationContext());
            } catch (Exception e) {
                error = e.getMessage();
            }
            CampWidgetProvider.updateAll(getApplicationContext());
            final String errorText = error;
            runOnUiThread(() -> {
                syncing = false;
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                render();
                int pending = Api.pendingCount(this);
                String message;
                if (errorText == null) {
                    message = getString(R.string.main_toast_synced);
                } else if (pending > 0) {
                    message = getString(R.string.main_toast_offline, pending);
                } else {
                    message = getString(R.string.main_toast_sync_failed, errorText);
                }
                Toast.makeText(this, message, Toast.LENGTH_SHORT).show();
            });
        }, "camp-main-sync").start();
    }

    @Override
    protected void onDestroy() {
        if (appRecorder != null) {
            appRecorder.cancel();
            appRecorder = null;
        }
        super.onDestroy();
    }
}
