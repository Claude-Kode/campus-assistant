package com.camp.calendar;

import android.content.Context;
import android.content.Intent;
import android.view.View;
import android.widget.RemoteViews;
import android.widget.RemoteViewsService;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/** 小组件按日期分组的可滚动列表: 日期标题行 + 事件行 (无行内删除按钮). */
public class CampWidgetService extends RemoteViewsService {
    /** 小组件只展示今天起 7 天内的内容, 不显示更远的日程和节日. */
    private static final int MAX_DAYS = 7;

    @Override
    public RemoteViewsFactory onGetViewFactory(Intent intent) {
        return new CampViewsFactory(getApplicationContext());
    }

    static class Item {
        static final int TYPE_DAY = 0;
        static final int TYPE_EVENT = 1;
        int type;
        String dayLabel = "";
        int count = 0;
        int eventId = -1;
        String holiday = "";
        String time = "";
        String title = "";
        String meta = "";
    }

    static class CampViewsFactory implements RemoteViewsService.RemoteViewsFactory {
        private final Context context;
        private final List<Item> items = new ArrayList<>();
        private boolean light;

        CampViewsFactory(Context context) {
            this.context = context;
            load();
        }

        @Override
        public void onCreate() {
            load();
        }

        @Override
        public void onDataSetChanged() {
            load();
        }

        private void load() {
            items.clear();
            light = Theme.isLight(context);
            String raw = Api.prefs(context).getString(Api.KEY_CACHE, "");
            if (raw == null || raw.isEmpty()) {
                return;
            }
            try {
                JSONObject state = new JSONObject(raw);
                JSONArray days = state.optJSONArray("days");
                if (days == null) {
                    return;
                }
                for (int i = 0; i < days.length() && i < MAX_DAYS; i++) {
                    JSONObject day = days.getJSONObject(i);
                    JSONArray events = day.optJSONArray("events");
                    int eventCount = events == null ? 0 : events.length();
                    boolean isToday = day.optBoolean("is_today", false);
                    String holiday = Holidays.nameOf(context, day.optString("date", ""));
                    if (eventCount == 0 && !isToday && holiday.isEmpty()) {
                        continue;
                    }
                    Item header = new Item();
                    header.type = Item.TYPE_DAY;
                    header.dayLabel = CampWidgetProvider.dayLabel(day);
                    header.holiday = holiday;
                    header.count = eventCount;
                    if (eventCount == 0 && isToday) {
                        header.dayLabel += " · " + context.getString(R.string.widget_no_events);
                    }
                    items.add(header);
                    if (events == null) {
                        continue;
                    }
                    for (int j = 0; j < eventCount; j++) {
                        JSONObject ev = events.getJSONObject(j);
                        Item row = new Item();
                        row.type = Item.TYPE_EVENT;
                        row.eventId = ev.optInt("id", -1);
                        String start = ev.optString("start", "");
                        String end = ev.optString("end", "");
                        row.time = (!start.isEmpty() && !end.isEmpty())
                                ? start + "-" + end : start;
                        row.title = ev.optString("title", context.getString(R.string.widget_untitled));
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
                        items.add(row);
                    }
                }
            } catch (Exception ignored) {
            }
        }

        @Override
        public int getCount() {
            return items.size();
        }

        @Override
        public RemoteViews getViewAt(int position) {
            if (position < 0 || position >= items.size()) {
                return null;
            }
            Item item = items.get(position);
            if (item.type == Item.TYPE_DAY) {
                RemoteViews header = new RemoteViews(context.getPackageName(), R.layout.widget_day);
                header.setInt(R.id.day_body, "setBackgroundResource", Theme.dayBg(light));
                header.setTextViewText(R.id.day_label, item.dayLabel);
                header.setTextColor(R.id.day_label, Theme.textPrimary(light));
                header.setTextViewText(R.id.day_holiday, item.holiday);
                header.setTextColor(R.id.day_holiday, Theme.accent(light));
                String countText = item.count == 0 ? ""
                        : (item.count == 1 ? "1 event" : item.count + " events");
                header.setTextViewText(R.id.day_count, countText);
                header.setTextColor(R.id.day_count, Theme.textSecondary(light));
                return header;
            }
            RemoteViews row = new RemoteViews(context.getPackageName(), R.layout.widget_event);
            row.setInt(R.id.event_body, "setBackgroundResource", Theme.rowBg(light));
            row.setTextViewText(R.id.row_time, item.time);
            row.setTextColor(R.id.row_time, Theme.accent(light));
            row.setTextViewText(R.id.row_title, item.title);
            row.setTextColor(R.id.row_title, Theme.textPrimary(light));
            row.setTextColor(R.id.row_meta, Theme.textSecondary(light));
            if (item.meta.isEmpty()) {
                row.setViewVisibility(R.id.row_meta, View.GONE);
            } else {
                row.setViewVisibility(R.id.row_meta, View.VISIBLE);
                row.setTextViewText(R.id.row_meta, item.meta);
            }
            Intent fillIn = new Intent();
            fillIn.putExtra(CampWidgetProvider.EXTRA_EVENT_ID, item.eventId);
            row.setOnClickFillInIntent(R.id.event_body, fillIn);
            return row;
        }

        @Override
        public RemoteViews getLoadingView() {
            return null;
        }

        @Override
        public int getViewTypeCount() {
            return 2;
        }

        @Override
        public long getItemId(int position) {
            return position;
        }

        @Override
        public boolean hasStableIds() {
            return false;
        }

        @Override
        public void onDestroy() {
            items.clear();
        }
    }
}
