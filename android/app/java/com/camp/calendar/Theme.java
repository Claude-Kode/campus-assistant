package com.camp.calendar;

import android.content.Context;

/** 界面主题设置与小组件配色: 默认深色, 可在小组件或 App 主页切换为浅色并持久化. */
final class Theme {
    static final String KEY_THEME = "theme";
    static final String DARK = "dark";
    static final String LIGHT = "light";

    private static final int DARK_TEXT_PRIMARY = 0xFFFFFFFF;
    private static final int DARK_TEXT_SECONDARY = 0xFF8FB0C9;
    private static final int DARK_ACCENT = 0xFFFF9166;
    private static final int LIGHT_TEXT_PRIMARY = 0xFF102A43;
    private static final int LIGHT_TEXT_SECONDARY = 0xFF5D7488;
    private static final int LIGHT_ACCENT = 0xFFD9480F;

    private Theme() {
    }

    static boolean isLight(Context context) {
        return LIGHT.equals(Api.prefs(context).getString(KEY_THEME, DARK));
    }

    static void toggle(Context context) {
        Api.prefs(context).edit()
                .putString(KEY_THEME, isLight(context) ? DARK : LIGHT)
                .apply();
    }

    static int textPrimary(boolean light) {
        return light ? LIGHT_TEXT_PRIMARY : DARK_TEXT_PRIMARY;
    }

    static int textSecondary(boolean light) {
        return light ? LIGHT_TEXT_SECONDARY : DARK_TEXT_SECONDARY;
    }

    static int accent(boolean light) {
        return light ? LIGHT_ACCENT : DARK_ACCENT;
    }

    static int widgetBg(boolean light) {
        return light ? R.drawable.widget_bg_light : R.drawable.widget_bg;
    }

    static int rowBg(boolean light) {
        return light ? R.drawable.row_bg_light : R.drawable.row_bg;
    }

    static int dayBg(boolean light) {
        return light ? R.drawable.day_bg_light : R.drawable.day_bg;
    }

    static int widgetBtnBg(boolean light) {
        return light ? R.drawable.btn_bg_light : R.drawable.btn_bg;
    }
}
