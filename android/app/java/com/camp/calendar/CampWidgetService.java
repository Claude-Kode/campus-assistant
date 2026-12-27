package com.camp.calendar;

import android.appwidget.AppWidgetManager;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.os.Build;
import android.os.Bundle;
import android.util.DisplayMetrics;
import android.util.TypedValue;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.RemoteViews;
import android.widget.RemoteViewsService;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/** 小组件按日期分组的可滚动列表: 日期标题行 + 事件行 + 底部自适应空白项 (无行内删除按钮). */
public class CampWidgetService extends RemoteViewsService {
    @Override
    public RemoteViewsFactory onGetViewFactory(Intent intent) {
        int widgetId = intent.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID,
                AppWidgetManager.INVALID_APPWIDGET_ID);
        return new CampViewsFactory(getApplicationContext(), widgetId);
    }

    static class Item {
        static final int TYPE_DAY = 0;
        static final int TYPE_EVENT = 1;
        static final int TYPE_FOOTER = 2;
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
        private final int widgetId;
        private final List<Item> items = new ArrayList<>();
        private boolean light;
        private int footerHeightPx;

        CampViewsFactory(Context context, int widgetId) {
            this.context = context;
            this.widgetId = widgetId;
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
            footerHeightPx = 0;
            light = Theme.isLight(context);
            int maxDays = Api.widgetDays(context);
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
                // 始终为窗口内的每一天显示日期标题行, 即使没有日程
                for (int i = 0; i < days.length() && i < maxDays; i++) {
                    JSONObject day = days.getJSONObject(i);
                    JSONArray events = day.optJSONArray("events");
                    int eventCount = events == null ? 0 : events.length();
                    String holiday = Holidays.nameOf(context, day.optString("date", ""));
                    Item header = new Item();
                    header.type = Item.TYPE_DAY;
                    header.dayLabel = CampWidgetProvider.dayLabel(day);
                    header.holiday = holiday;
                    header.count = eventCount;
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
            addFooter();
        }

        /**
         * 列表数据不足一屏时, 在末尾追加一个透明的空白项铺满剩余高度, 点击该空白区进入 App 主页.
         * 高度通过实际测量表头/各条目和小组件尺寸计算, 内容超出屏幕时不追加, 避免多余滚动.
         */
        private void addFooter() {
            if (items.isEmpty()) {
                return;
            }
            try {
                DisplayMetrics dm = context.getResources().getDisplayMetrics();
                boolean landscape = context.getResources().getConfiguration().orientation
                        == Configuration.ORIENTATION_LANDSCAPE;
                int widthDp = 0;
                int heightDp = 0;
                if (widgetId != AppWidgetManager.INVALID_APPWIDGET_ID) {
                    Bundle options = AppWidgetManager.getInstance(context).getAppWidgetOptions(widgetId);
                    int minW = options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 0);
                    int maxW = options.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_WIDTH, 0);
                    int minH = options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT, 0);
                    int maxH = options.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 0);
                    widthDp = landscape ? maxW : minW;
                    heightDp = landscape ? minH : maxH;
                    if (widthDp <= 0) {
                        widthDp = landscape ? minW : maxW;
                    }
                    if (heightDp <= 0) {
                        heightDp = landscape ? maxH : minH;
                    }
                }
                if (widthDp <= 0) {
                    widthDp = 318;
                }
                if (heightDp <= 0) {
                    heightDp = 384;
                }
                int widgetWidthPx = Math.round(widthDp * dm.density);
                int widgetHeightPx = Math.round(heightDp * dm.density);
                int paddingPx = Math.round(14 * dm.density);
                int listMarginTopPx = Math.round(6 * dm.density);
                int listWidthPx = widgetWidthPx - paddingPx * 2;
                int headerPx = measureHeaderHeight(widgetWidthPx);
                int viewportPx = widgetHeightPx - paddingPx * 2 - listMarginTopPx - headerPx;
                int dayPx = measureItemHeight(R.layout.widget_day, listWidthPx, false);
                int eventMetaPx = measureItemHeight(R.layout.widget_event, listWidthPx, false);
                int eventPlainPx = measureItemHeight(R.layout.widget_event, listWidthPx, true);
                long contentPx = 0;
                for (Item item : items) {
                    if (item.type == Item.TYPE_DAY) {
                        contentPx += dayPx;
                    } else {
                        contentPx += item.meta.isEmpty() ? eventPlainPx : eventMetaPx;
                    }
                }
                int blankPx = (int) (viewportPx - contentPx);
                if (blankPx > Math.round(6 * dm.density)) {
                    footerHeightPx = blankPx;
                    Item footer = new Item();
                    footer.type = Item.TYPE_FOOTER;
                    items.add(footer);
                }
            } catch (Exception ignored) {
            }
        }

        private int measureHeaderHeight(int widgetWidthPx) {
            FrameLayout dummy = new FrameLayout(context);
            View root = LayoutInflater.from(context).inflate(R.layout.widget, dummy, false);
            root.measure(
                    View.MeasureSpec.makeMeasureSpec(widgetWidthPx, View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
            if (root instanceof ViewGroup && ((ViewGroup) root).getChildCount() > 0) {
                return ((ViewGroup) root).getChildAt(0).getMeasuredHeight();
            }
            return 0;
        }

        private int measureItemHeight(int layoutId, int widthPx, boolean hideMeta) {
            FrameLayout dummy = new FrameLayout(context);
            View view = LayoutInflater.from(context).inflate(layoutId, dummy, false);
            if (hideMeta) {
                View meta = view.findViewById(R.id.row_meta);
                if (meta != null) {
                    meta.setVisibility(View.GONE);
                }
            }
            view.measure(
                    View.MeasureSpec.makeMeasureSpec(Math.max(0, widthPx), View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
            int height = view.getMeasuredHeight();
            ViewGroup.LayoutParams lp = view.getLayoutParams();
            if (lp instanceof ViewGroup.MarginLayoutParams) {
                ViewGroup.MarginLayoutParams mlp = (ViewGroup.MarginLayoutParams) lp;
                height += mlp.topMargin + mlp.bottomMargin;
            }
            return height;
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
                // 日期标题行 (包括空日期) 点击进入 App 主页: 列表项不能直接设 PendingIntent,
                // 走 fill-in + 列表模板 -> WidgetClickActivity
                header.setOnClickFillInIntent(R.id.day_body, new Intent());
                header.setTextViewText(R.id.day_label, item.dayLabel);
                header.setTextColor(R.id.day_label, Theme.textPrimary(light));
                header.setTextViewText(R.id.day_holiday, item.holiday);
                header.setTextColor(R.id.day_holiday, Theme.accent(light));
                String countText = item.count == 0
                        ? context.getString(R.string.widget_no_events)
                        : (item.count == 1 ? "1 event" : item.count + " events");
                header.setTextViewText(R.id.day_count, countText);
                header.setTextColor(R.id.day_count, Theme.textSecondary(light));
                return header;
            }
            if (item.type == Item.TYPE_FOOTER) {
                RemoteViews footer = new RemoteViews(context.getPackageName(), R.layout.widget_footer);
                if (Build.VERSION.SDK_INT >= 31) {
                    footer.setViewLayoutHeight(R.id.footer_body, footerHeightPx, TypedValue.COMPLEX_UNIT_PX);
                } else {
                    footer.setInt(R.id.footer_body, "setMinimumHeight", footerHeightPx);
                }
                // 底部空白区域点击也进入 App 主页
                footer.setOnClickFillInIntent(R.id.footer_body, new Intent());
                return footer;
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
            return 3;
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
