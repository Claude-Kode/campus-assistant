package com.camp.calendar;

import android.content.Context;
import android.util.AttributeSet;
import android.view.MotionEvent;
import android.widget.ScrollView;

/**
 * 滚到边缘后继续滑动会回调监听器:
 * 日历页底部继续上滑 -> 打开全屏时间管理; 时间管理顶部下滑 -> 收起回日历.
 */
public class SwipeScrollView extends ScrollView {
    private final float threshold;
    private Runnable onSwipeUp;
    private Runnable onSwipeDown;
    private float downX;
    private float downY;
    private boolean consumed;

    public SwipeScrollView(Context context) {
        this(context, null);
    }

    public SwipeScrollView(Context context, AttributeSet attrs) {
        super(context, attrs);
        threshold = 56 * getResources().getDisplayMetrics().density;
    }

    public void setOnEdgeSwipeListener(Runnable onSwipeUpAtBottom, Runnable onSwipeDownAtTop) {
        this.onSwipeUp = onSwipeUpAtBottom;
        this.onSwipeDown = onSwipeDownAtTop;
    }

    @Override
    public boolean dispatchTouchEvent(MotionEvent event) {
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                downX = event.getX();
                downY = event.getY();
                consumed = false;
                break;
            case MotionEvent.ACTION_MOVE:
                if (!consumed) {
                    float dx = event.getX() - downX;
                    float dy = event.getY() - downY;
                    if (Math.abs(dy) >= threshold && Math.abs(dy) > Math.abs(dx) * 1.3f) {
                        if (dy < 0 && isAtBottom() && onSwipeUp != null) {
                            consumed = true;
                            onSwipeUp.run();
                        } else if (dy > 0 && getScrollY() <= 0 && onSwipeDown != null) {
                            consumed = true;
                            onSwipeDown.run();
                        }
                    }
                }
                break;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:
                consumed = false;
                break;
            default:
                break;
        }
        return super.dispatchTouchEvent(event);
    }

    private boolean isAtBottom() {
        if (getChildCount() == 0) {
            return true;
        }
        int viewport = getHeight() - getPaddingTop() - getPaddingBottom();
        int max = Math.max(0, getChildAt(0).getMeasuredHeight() - viewport);
        return getScrollY() >= max - 2;
    }
}
