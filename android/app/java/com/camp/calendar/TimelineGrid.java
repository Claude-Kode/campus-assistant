package com.camp.calendar;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.util.AttributeSet;
import android.util.TypedValue;
import android.view.View;

import java.util.Locale;

/** 时间管理页的纵向时间轴背景: 小时刻度 + 分隔线 + 今天的当前时间指示线. */
public class TimelineGrid extends View {
    static final float HOUR_HEIGHT_DP = 56f;
    private static final float LABEL_WIDTH_DP = 52f;

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Typeface tfMedium = Typeface.create("sans-serif-medium", Typeface.NORMAL);
    private final float dp;
    private final float hourHeight;
    private final float labelWidth;
    private final int labelColor;
    private final int lineColor;
    private final int nowColor;

    private int startHour = 8;
    private int endHour = 22;
    private boolean showNow;
    private int nowMinutes;

    public TimelineGrid(Context context) {
        this(context, null);
    }

    public TimelineGrid(Context context, AttributeSet attrs) {
        super(context, attrs);
        dp = getResources().getDisplayMetrics().density;
        hourHeight = HOUR_HEIGHT_DP * dp;
        labelWidth = LABEL_WIDTH_DP * dp;
        labelColor = attrColor(R.attr.campTextSecondary, 0xFF8B95A5);
        lineColor = attrColor(R.attr.campDivider, 0xFF2A303A);
        nowColor = attrColor(R.attr.campAccent, 0xFFFFB454);
        paint.setTextAlign(Paint.Align.LEFT);
    }

    private int attrColor(int attr, int fallback) {
        TypedValue tv = new TypedValue();
        if (getContext().getTheme().resolveAttribute(attr, tv, true)) {
            return tv.data;
        }
        return fallback;
    }

    void setRange(int startHour, int endHour, boolean showNow, int nowMinutes) {
        this.startHour = startHour;
        this.endHour = Math.max(startHour + 1, endHour);
        this.showNow = showNow;
        this.nowMinutes = nowMinutes;
        requestLayout();
        invalidate();
    }

    @Override
    protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
        int width = getDefaultSize(getSuggestedMinimumWidth(), widthMeasureSpec);
        int height = (int) Math.ceil((endHour - startHour) * hourHeight);
        setMeasuredDimension(width, resolveSize(height, heightMeasureSpec));
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        int width = getWidth();
        if (width <= 0) {
            return;
        }
        paint.setStyle(Paint.Style.FILL);
        paint.setTypeface(tfMedium);
        paint.setTextSize(11 * dp);
        for (int hour = startHour; hour <= endHour; hour++) {
            float y = (hour - startHour) * hourHeight;
            paint.setColor(lineColor);
            canvas.drawRect(labelWidth, y - 0.5f * dp, width - 4 * dp, y + 0.5f * dp, paint);
            if (hour < endHour) {
                paint.setColor(labelColor);
                String label = String.format(Locale.US, "%02d:00", hour);
                canvas.drawText(label, 4 * dp, y + 15 * dp, paint);
            }
        }
        if (showNow && nowMinutes >= startHour * 60 && nowMinutes <= endHour * 60) {
            float y = (nowMinutes - startHour * 60) * hourHeight / 60f;
            paint.setColor(nowColor);
            canvas.drawRect(labelWidth - 6 * dp, y - 0.75f * dp, width - 6 * dp, y + 0.75f * dp, paint);
            canvas.drawCircle(labelWidth - 6 * dp, y, 4 * dp, paint);
        }
    }
}
