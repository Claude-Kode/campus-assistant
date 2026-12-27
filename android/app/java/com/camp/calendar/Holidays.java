package com.camp.calendar;

import android.content.Context;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.HashMap;
import java.util.Iterator;
import java.util.Locale;
import java.util.Map;

/** App 内置节日表 (res/raw/holidays.json): 公历固定节日 + 逐年农历节日/清明/冬至. */
final class Holidays {
    private static Map<String, String> fixed;
    private static Map<String, String> dates;

    private Holidays() {
    }

    private static synchronized void ensure(Context context) {
        if (fixed != null) {
            return;
        }
        Map<String, String> f = new HashMap<>();
        Map<String, String> d = new HashMap<>();
        try (InputStream in = context.getResources().openRawResource(R.raw.holidays)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            int n;
            while ((n = in.read(buf)) > 0) {
                out.write(buf, 0, n);
            }
            JSONObject root = new JSONObject(new String(out.toByteArray(), StandardCharsets.UTF_8));
            readMap(root.optJSONObject("fixed"), f);
            readMap(root.optJSONObject("dates"), d);
        } catch (Exception ignored) {
        }
        fixed = f;
        dates = d;
    }

    private static void readMap(JSONObject obj, Map<String, String> target) {
        if (obj == null) {
            return;
        }
        Iterator<String> keys = obj.keys();
        while (keys.hasNext()) {
            String key = keys.next();
            String value = obj.optString(key, "").trim();
            if (!value.isEmpty()) {
                target.put(key, value);
            }
        }
    }

    /** 返回某天的节日名, 没有节日时返回空字符串. */
    static String nameOf(Context context, LocalDate date) {
        ensure(context);
        String explicit = dates.get(date.toString());
        if (explicit != null) {
            return explicit;
        }
        String fixedName = fixed.get(String.format(Locale.US, "%02d-%02d",
                date.getMonthValue(), date.getDayOfMonth()));
        return fixedName == null ? "" : fixedName;
    }

    static String nameOf(Context context, String isoDate) {
        try {
            return nameOf(context, LocalDate.parse(isoDate));
        } catch (Exception e) {
            return "";
        }
    }
}
