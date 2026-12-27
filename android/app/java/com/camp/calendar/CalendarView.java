package com.camp.calendar;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.util.AttributeSet;
import android.util.TypedValue;
import android.view.MotionEvent;
import android.view.View;

import java.time.LocalDate;
import java.time.YearMonth;
import java.util.HashMap;
import java.util.Map;

/** 月历视图: 7 列 x 6 行, 选中日期为实心强调色块, 今天为描边圆环, 节日小字 + 日程圆点. */
public class CalendarView extends View {
    public interface OnDateSelectedListener {
        void onDateSelected(LocalDate date);
    }

    public interface OnMonthSwipeListener {
        /** direction: +1 左滑切到下个月, -1 右滑切到上个月. */
        void onMonthSwipe(int direction);
    }

    private static final int ROWS = 6;
    private static final String[] WEEKDAYS = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"};

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF rect = new RectF();
    private final Typeface tfMedium = Typeface.create("sans-serif-medium", Typeface.NORMAL);
    private final Typeface tfBold = Typeface.create("sans-serif", Typeface.BOLD);
    private final float dp;
    private final float headerH;
    private final float cellH;

    private YearMonth month = YearMonth.now();
    private LocalDate today = LocalDate.now();
    private LocalDate selected = today;
    private Map<String, Integer> eventCounts = new HashMap<>();
    private boolean light;
    private OnDateSelectedListener listener;
    private OnMonthSwipeListener swipeListener;

    private int textPrimary;
    private int textSecondary;
    private int accent;
    private int onAccent;
    private float downX;
    private float downY;
    private boolean moved;

    public CalendarView(Context context) {
        this(context, null);
    }

    public CalendarView(Context context, AttributeSet attrs) {
        super(context, attrs);
        dp = getResources().getDisplayMetrics().density;
        headerH = 26 * dp;
        cellH = 58 * dp;
        paint.setTextAlign(Paint.Align.CENTER);
    }

    void setOnDateSelectedListener(OnDateSelectedListener listener) {
        this.listener = listener;
    }

    void setOnMonthSwipeListener(OnMonthSwipeListener listener) {
        this.swipeListener = listener;
    }

    void setData(YearMonth month, LocalDate today, LocalDate selected,
                 Map<String, Integer> eventCounts, boolean light) {
        this.month = month;
        this.today = today;
        this.selected = selected;
        this.eventCounts = eventCounts == null ? new HashMap<>() : eventCounts;
        this.light = light;
        resolveColors();
        invalidate();
    }

    private int attrColor(int attr) {
        TypedValue tv = new TypedValue();
        if (getContext().getTheme().resolveAttribute(attr, tv, true)) {
            return tv.data;
        }
        return 0xFF888888;
    }

    private void resolveColors() {
        textPrimary = attrColor(R.attr.campTextPrimary);
        textSecondary = attrColor(R.attr.campTextSecondary);
        accent = attrColor(R.attr.campAccent);
        onAccent = light ? Color.WHITE : 0xFF1A1205;
    }

    @Override
    protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
        int width = getDefaultSize(getSuggestedMinimumWidth(), widthMeasureSpec);
        int height = (int) Math.ceil(headerH + ROWS * cellH);
        setMeasuredDimension(width, resolveSize(height, heightMeasureSpec));
    }

    private static int withAlpha(int color, int alpha) {
        return (color & 0x00FFFFFF) | ((alpha & 0xFF) << 24);
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        int width = getWidth();
        if (width <= 0) {
            return;
        }
        float colW = width / 7f;

        // 星期表头 (周一开始, 字距拉开)
        paint.setStyle(Paint.Style.FILL);
        paint.setTypeface(tfMedium);
        paint.setTextSize(10 * dp);
        paint.setLetterSpacing(0.08f);
        for (int c = 0; c < 7; c++) {
            paint.setColor(c >= 5 ? accent : textSecondary);
            float cx = colW * c + colW / 2f;
            float baseline = headerH / 2f - (paint.ascent() + paint.descent()) / 2f;
            canvas.drawText(WEEKDAYS[c], cx, baseline, paint);
        }
        paint.setLetterSpacing(0f);

        LocalDate first = month.atDay(1);
        int offset = first.getDayOfWeek().getValue() - 1;
        LocalDate gridStart = first.minusDays(offset);

        Paint.FontMetrics fm;
        for (int i = 0; i < ROWS * 7; i++) {
            LocalDate date = gridStart.plusDays(i);
            int col = i % 7;
            int row = i / 7;
            float cx = colW * col + colW / 2f;
            float rowTop = headerH + row * cellH;
            float numberCy = rowTop + 18 * dp;
            boolean inMonth = date.getMonthValue() == month.getMonthValue()
                    && date.getYear() == month.getYear();
            boolean isToday = date.equals(today);
            boolean isSelected = date.equals(selected);

            if (isSelected) {
                rect.set(colW * col + 4 * dp, rowTop + 2 * dp,
                        colW * (col + 1) - 4 * dp, rowTop + cellH - 2 * dp);
                paint.setStyle(Paint.Style.FILL);
                paint.setColor(accent);
                canvas.drawRoundRect(rect, 14 * dp, 14 * dp, paint);
            } else if (isToday) {
                paint.setStyle(Paint.Style.STROKE);
                paint.setStrokeWidth(1.5f * dp);
                paint.setColor(accent);
                canvas.drawCircle(cx, numberCy, 14f * dp, paint);
                paint.setStyle(Paint.Style.FILL);
            }

            // 日期数字
            paint.setStyle(Paint.Style.FILL);
            paint.setTypeface((isSelected || isToday) ? tfBold : tfMedium);
            paint.setTextSize(15 * dp);
            int numberColor;
            if (isSelected) {
                numberColor = onAccent;
            } else if (isToday) {
                numberColor = accent;
            } else if (!inMonth) {
                numberColor = withAlpha(textSecondary, 0x66);
            } else if (col >= 5) {
                numberColor = accent;
            } else {
                numberColor = textPrimary;
            }
            paint.setColor(numberColor);
            fm = paint.getFontMetrics();
            float numberBaseline = numberCy - (fm.ascent + fm.descent) / 2f;
            canvas.drawText(String.valueOf(date.getDayOfMonth()), cx, numberBaseline, paint);

            // 节日小字
            String holiday = Holidays.nameOf(getContext(), date);
            if (!holiday.isEmpty()) {
                paint.setTypeface(tfMedium);
                paint.setTextSize(9 * dp);
                int holidayColor;
                if (isSelected) {
                    holidayColor = withAlpha(onAccent, 0xE6);
                } else if (inMonth) {
                    holidayColor = accent;
                } else {
                    holidayColor = withAlpha(textSecondary, 0x80);
                }
                paint.setColor(holidayColor);
                canvas.drawText(holiday, cx, rowTop + 42 * dp, paint);
            }

            // 日程圆点
            int count = eventCounts.getOrDefault(date.toString(), 0);
            if (count > 0) {
                int dots = Math.min(count, 3);
                float gap = 5.5f * dp;
                float startX = cx - gap * (dots - 1) / 2f;
                float dotY = rowTop + 51.5f * dp;
                int dotColor;
                if (isSelected) {
                    dotColor = withAlpha(onAccent, 0xCC);
                } else if (inMonth) {
                    dotColor = withAlpha(accent, 0xCC);
                } else {
                    dotColor = withAlpha(textSecondary, 0x66);
                }
                paint.setColor(dotColor);
                for (int k = 0; k < dots; k++) {
                    canvas.drawCircle(startX + gap * k, dotY, 1.7f * dp, paint);
                }
            }
        }
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        int action = event.getActionMasked();
        if (action == MotionEvent.ACTION_DOWN) {
            downX = event.getX();
            downY = event.getY();
            moved = false;
            return true;
        }
        if (action == MotionEvent.ACTION_MOVE) {
            if (Math.abs(event.getX() - downX) > 12 * dp || Math.abs(event.getY() - downY) > 12 * dp) {
                moved = true;
            }
            return true;
        }
        if (action == MotionEvent.ACTION_UP) {
            float x = event.getX();
            float y = event.getY();
            float dx = x - downX;
            float dy = y - downY;
            float threshold = 44 * dp;
            if (Math.abs(dx) >= threshold && Math.abs(dx) > Math.abs(dy) * 1.4f) {
                performClick();
                if (swipeListener != null) {
                    swipeListener.onMonthSwipe(dx < 0 ? 1 : -1);
                }
                return true;
            }
            if (moved) {
                return true;
            }
            int width = getWidth();
            if (width > 0 && y >= headerH && y < headerH + ROWS * cellH) {
                float colW = width / 7f;
                int col = Math.max(0, Math.min(6, (int) (x / colW)));
                int row = Math.max(0, Math.min(ROWS - 1, (int) ((y - headerH) / cellH)));
                LocalDate first = month.atDay(1);
                int offset = first.getDayOfWeek().getValue() - 1;
                LocalDate date = first.minusDays(offset).plusDays(row * 7L + col);
                performClick();
                if (listener != null) {
                    listener.onDateSelected(date);
                }
                return true;
            }
        }
        return super.onTouchEvent(event);
    }

    @Override
    public boolean performClick() {
        return super.performClick();
    }
}
