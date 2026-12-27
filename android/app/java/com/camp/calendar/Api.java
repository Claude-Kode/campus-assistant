package com.camp.calendar;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Date;
import java.util.Enumeration;
import java.util.List;
import java.util.Locale;
import java.util.UUID;

final class Api {
    static final String PREFS = "camp_calendar";
    static final String KEY_SERVER = "server_url";
    static final String KEY_CACHE = "calendar_json";
    static final String KEY_SYNC = "last_sync";
    static final String KEY_OUTBOX = "outbox";
    static final String KEY_WIDGET_DAYS = "widget_days";
    static final int WIDGET_DAYS_MIN = 7;
    static final int WIDGET_DAYS_MAX = 14;
    static final int WIDGET_DAYS_DEFAULT = 7;
    static final int DISCOVERY_PORT = 8767;
    static final String DEFAULT_SERVER = "http://192.168.175.187:8766";

    static class ApiException extends Exception {
        final int status;

        ApiException(int status, String message) {
            super(message);
            this.status = status;
        }
    }

    private Api() {
    }

    static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    static String serverUrl(Context context) {
        String saved = prefs(context).getString(KEY_SERVER, "");
        return saved.isEmpty() ? DEFAULT_SERVER : saved;
    }

    static void saveServer(Context context, String url) {
        prefs(context).edit().putString(KEY_SERVER, url).apply();
    }

    /** 小组件从今天起固定显示的天数 (含空日期), 可用设置里的滚轮在 7-14 之间调整. */
    static int widgetDays(Context context) {
        int days = prefs(context).getInt(KEY_WIDGET_DAYS, WIDGET_DAYS_DEFAULT);
        return Math.max(WIDGET_DAYS_MIN, Math.min(WIDGET_DAYS_MAX, days));
    }

    static void setWidgetDays(Context context, int days) {
        int clamped = Math.max(WIDGET_DAYS_MIN, Math.min(WIDGET_DAYS_MAX, days));
        prefs(context).edit().putInt(KEY_WIDGET_DAYS, clamped).apply();
    }

    static String discoverServer(Context context, int timeoutMs) {
        DatagramSocket socket = null;
        try {
            socket = new DatagramSocket();
            socket.setBroadcast(true);
            socket.setSoTimeout(timeoutMs);
            byte[] request = "CAMP_DISCOVER".getBytes(StandardCharsets.US_ASCII);
            List<InetAddress> targets = new ArrayList<>();
            targets.add(InetAddress.getByName("255.255.255.255"));
            Enumeration<NetworkInterface> ifaces = NetworkInterface.getNetworkInterfaces();
            while (ifaces != null && ifaces.hasMoreElements()) {
                NetworkInterface ni = ifaces.nextElement();
                if (!ni.isUp() || ni.isLoopback()) {
                    continue;
                }
                for (InterfaceAddress addr : ni.getInterfaceAddresses()) {
                    InetAddress broadcast = addr.getBroadcast();
                    if (broadcast != null && !targets.contains(broadcast)) {
                        targets.add(broadcast);
                    }
                }
            }
            for (InetAddress target : targets) {
                socket.send(new DatagramPacket(request, request.length, target, DISCOVERY_PORT));
            }
            long deadline = System.currentTimeMillis() + timeoutMs + 250L;
            byte[] buffer = new byte[512];
            while (System.currentTimeMillis() < deadline) {
                DatagramPacket packet = new DatagramPacket(buffer, buffer.length);
                socket.receive(packet);
                String text = new String(packet.getData(), 0, packet.getLength(), StandardCharsets.UTF_8);
                try {
                    JSONObject obj = new JSONObject(text);
                    if (obj.optBoolean("ok", false)) {
                        String ip = obj.optString("ip", "");
                        int port = obj.optInt("port", 8766);
                        if (!ip.isEmpty()) {
                            String url = "http://" + ip + ":" + port;
                            saveServer(context, url);
                            return url;
                        }
                    }
                } catch (Exception ignored) {
                }
            }
        } catch (Exception ignored) {
        } finally {
            if (socket != null) {
                socket.close();
            }
        }
        return null;
    }

    static String resolveBase(Context context) {
        String discovered = discoverServer(context, 700);
        return discovered != null ? discovered : serverUrl(context);
    }

    private static String readAll(InputStream in) throws Exception {
        BufferedReader reader = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8));
        StringBuilder sb = new StringBuilder();
        String line;
        while ((line = reader.readLine()) != null) {
            sb.append(line);
        }
        reader.close();
        return sb.toString();
    }

    static String fetchState(Context context) throws Exception {
        String base = serverUrl(context);
        HttpURLConnection conn = (HttpURLConnection) new URL(base + "/api/state?days=60").openConnection();
        conn.setConnectTimeout(2500);
        conn.setReadTimeout(4500);
        conn.setRequestMethod("GET");
        int status = conn.getResponseCode();
        InputStream stream = status >= 400 ? conn.getErrorStream() : conn.getInputStream();
        String text = stream != null ? readAll(stream) : "";
        conn.disconnect();
        if (status != 200) {
            throw new ApiException(status, "HTTP " + status);
        }
        new JSONObject(text);
        prefs(context).edit()
                .putString(KEY_CACHE, text)
                .putString(KEY_SYNC, new SimpleDateFormat("HH:mm", Locale.CHINA).format(new Date()))
                .apply();
        return text;
    }

    private static JSONObject request(Context context, String method, String path, JSONObject body)
            throws Exception {
        String base = serverUrl(context);
        HttpURLConnection conn = (HttpURLConnection) new URL(base + path).openConnection();
        conn.setConnectTimeout(3500);
        conn.setReadTimeout(5000);
        conn.setRequestMethod(method);
        conn.setRequestProperty("Accept", "application/json");
        if (body != null) {
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            byte[] data = body.toString().getBytes(StandardCharsets.UTF_8);
            conn.setFixedLengthStreamingMode(data.length);
            OutputStream out = conn.getOutputStream();
            try {
                out.write(data);
            } finally {
                out.close();
            }
        }
        int status = conn.getResponseCode();
        InputStream stream = status >= 400 ? conn.getErrorStream() : conn.getInputStream();
        String text = stream != null ? readAll(stream) : "";
        conn.disconnect();
        JSONObject obj;
        try {
            obj = new JSONObject(text);
        } catch (Exception e) {
            obj = new JSONObject();
            obj.put("ok", false);
            obj.put("error", "HTTP " + status);
        }
        if (status >= 400 || !obj.optBoolean("ok", false)) {
            throw new ApiException(status, obj.optString("error", "HTTP " + status));
        }
        return obj;
    }

    static JSONObject updateEvent(Context context, int id, JSONObject patch) throws Exception {
        // 安卓 HttpURLConnection 不支持 PATCH, 服务端用 POST /api/events/{id} 更新
        return request(context, "POST", "/api/events/" + id, patch);
    }

    /** 新建一次性日程 (title/date/time/place/note). */
    static JSONObject createEvent(Context context, JSONObject body) throws Exception {
        return request(context, "POST", "/api/events", body);
    }

    static JSONObject deleteEvent(Context context, int id) throws Exception {
        return request(context, "DELETE", "/api/events/" + id, null);
    }

    /** 上传 WAV 到电脑端 /api/agent/voice, 电脑完成识别 + AI 改日程并返回文本. */
    static JSONObject voice(Context context, byte[] wav) throws Exception {
        String base = serverUrl(context);
        HttpURLConnection conn = (HttpURLConnection) new URL(base + "/api/agent/voice").openConnection();
        conn.setConnectTimeout(4000);
        conn.setReadTimeout(90000);
        conn.setRequestMethod("POST");
        conn.setDoOutput(true);
        conn.setRequestProperty("Content-Type", "audio/wav");
        conn.setFixedLengthStreamingMode(wav.length);
        OutputStream out = conn.getOutputStream();
        try {
            out.write(wav);
        } finally {
            out.close();
        }
        int status = conn.getResponseCode();
        InputStream stream = status >= 400 ? conn.getErrorStream() : conn.getInputStream();
        String text = stream != null ? readAll(stream) : "";
        conn.disconnect();
        JSONObject obj;
        try {
            obj = new JSONObject(text);
        } catch (Exception e) {
            obj = new JSONObject();
            obj.put("ok", false);
            obj.put("error", "HTTP " + status);
        }
        if (status >= 400 || !obj.optBoolean("ok", false)) {
            throw new ApiException(status, obj.optString("error", "HTTP " + status));
        }
        return obj;
    }

    static JSONObject findEvent(Context context, int id) {
        try {
            String raw = prefs(context).getString(KEY_CACHE, "");
            if (raw.isEmpty()) {
                return null;
            }
            JSONObject state = new JSONObject(raw);
            JSONArray days = state.optJSONArray("days");
            if (days == null) {
                return null;
            }
            for (int i = 0; i < days.length(); i++) {
                JSONObject day = days.getJSONObject(i);
                JSONArray events = day.optJSONArray("events");
                if (events == null) {
                    continue;
                }
                for (int j = 0; j < events.length(); j++) {
                    JSONObject ev = events.getJSONObject(j);
                    if (ev.optInt("id", -1) == id) {
                        ev.put("_date", day.optString("date"));
                        return ev;
                    }
                }
            }
        } catch (Exception ignored) {
        }
        return null;
    }

    // ---------------- 离线 outbox 与本地缓存 ----------------

    static JSONArray loadOutbox(Context context) {
        String raw = prefs(context).getString(KEY_OUTBOX, "");
        if (raw == null || raw.isEmpty()) {
            return new JSONArray();
        }
        try {
            return new JSONArray(raw);
        } catch (Exception e) {
            return new JSONArray();
        }
    }

    static void saveOutbox(Context context, JSONArray outbox) {
        prefs(context).edit().putString(KEY_OUTBOX, outbox.toString()).apply();
    }

    static int pendingCount(Context context) {
        return loadOutbox(context).length();
    }

    private static String[] splitTime(String timeText) {
        String text = timeText == null ? "" : timeText.trim();
        text = text.replace("~", "-").replace("～", "-").replace("－", "-");
        String start = text;
        String end = null;
        int dash = text.indexOf('-');
        if (dash >= 0) {
            start = text.substring(0, dash).trim();
            end = text.substring(dash + 1).trim();
        }
        return new String[]{start, end};
    }

    static void applyLocalUpdate(Context context, int id, JSONObject patch) {
        try {
            String raw = prefs(context).getString(KEY_CACHE, "");
            if (raw.isEmpty()) {
                return;
            }
            JSONObject state = new JSONObject(raw);
            JSONArray days = state.optJSONArray("days");
            if (days == null) {
                return;
            }
            for (int i = 0; i < days.length(); i++) {
                JSONArray events = days.getJSONObject(i).optJSONArray("events");
                if (events == null) {
                    continue;
                }
                for (int j = 0; j < events.length(); j++) {
                    JSONObject ev = events.getJSONObject(j);
                    if (ev.optInt("id", -1) != id) {
                        continue;
                    }
                    if (patch.has("title")) {
                        ev.put("title", patch.optString("title"));
                    }
                    if (patch.has("time")) {
                        String[] span = splitTime(patch.optString("time"));
                        ev.put("start", span[0]);
                        if (span[1] != null && !span[1].isEmpty()) {
                            ev.put("end", span[1]);
                        } else {
                            ev.remove("end");
                        }
                    }
                    if (patch.has("place")) {
                        ev.put("place", patch.optString("place"));
                    }
                    if (patch.has("note")) {
                        ev.put("note", patch.optString("note"));
                    }
                }
            }
            prefs(context).edit().putString(KEY_CACHE, state.toString()).apply();
        } catch (Exception ignored) {
        }
    }

    static void applyLocalDelete(Context context, int id) {
        try {
            String raw = prefs(context).getString(KEY_CACHE, "");
            if (raw.isEmpty()) {
                return;
            }
            JSONObject state = new JSONObject(raw);
            JSONArray days = state.optJSONArray("days");
            if (days == null) {
                return;
            }
            for (int i = 0; i < days.length(); i++) {
                JSONObject day = days.getJSONObject(i);
                JSONArray events = day.optJSONArray("events");
                if (events == null) {
                    continue;
                }
                JSONArray kept = new JSONArray();
                for (int j = 0; j < events.length(); j++) {
                    JSONObject ev = events.getJSONObject(j);
                    if (ev.optInt("id", -1) != id) {
                        kept.put(ev);
                    }
                }
                day.put("events", kept);
            }
            prefs(context).edit().putString(KEY_CACHE, state.toString()).apply();
        } catch (Exception ignored) {
        }
    }

    private static void enqueue(Context context, String type, int id, JSONObject patch) {
        try {
            JSONArray outbox = loadOutbox(context);
            JSONObject op = new JSONObject();
            op.put("op_id", UUID.randomUUID().toString());
            op.put("type", type);
            op.put("event_id", id);
            op.put("created_at", System.currentTimeMillis());
            if (patch != null) {
                op.put("patch", patch);
            }
            outbox.put(op);
            saveOutbox(context, outbox);
        } catch (Exception ignored) {
        }
    }

    static void queueOfflineUpdate(Context context, int id, JSONObject patch) {
        applyLocalUpdate(context, id, patch);
        enqueue(context, "update", id, patch);
    }

    static void queueOfflineDelete(Context context, int id) {
        applyLocalDelete(context, id);
        enqueue(context, "delete", id, null);
    }

    // ---------------- 离线新建 (本地临时负数 id) ----------------

    private static JSONObject newLocalDay(LocalDate date, boolean isToday) throws Exception {
        JSONObject day = new JSONObject();
        day.put("date", date.toString());
        day.put("month", date.getMonthValue());
        day.put("day", date.getDayOfMonth());
        day.put("is_today", isToday);
        day.put("events", new JSONArray());
        return day;
    }

    /** 没有服务端缓存时用今天起 60 天搭一个空本地日历, 让离线也能新增/查看日程. */
    static JSONObject ensureLocalState(Context context) {
        JSONObject state = null;
        try {
            String raw = prefs(context).getString(KEY_CACHE, "");
            if (raw != null && !raw.isEmpty()) {
                state = new JSONObject(raw);
            }
        } catch (Exception ignored) {
        }
        if (state != null && state.optJSONArray("days") != null) {
            return state;
        }
        state = new JSONObject();
        try {
            LocalDate start = LocalDate.now();
            state.put("ok", true);
            state.put("today", start.toString());
            JSONArray days = new JSONArray();
            for (int i = 0; i < 60; i++) {
                days.put(newLocalDay(start.plusDays(i), i == 0));
            }
            state.put("days", days);
        } catch (Exception ignored) {
        }
        return state;
    }

    private static JSONObject findDay(JSONObject state, String date) {
        JSONArray days = state.optJSONArray("days");
        if (days == null) {
            return null;
        }
        for (int i = 0; i < days.length(); i++) {
            JSONObject day = days.optJSONObject(i);
            if (day != null && date.equals(day.optString("date", ""))) {
                return day;
            }
        }
        return null;
    }

    private static JSONArray dayEvents(JSONObject state, String date) throws Exception {
        JSONObject day = findDay(state, date);
        if (day == null) {
            LocalDate d = LocalDate.parse(date);
            day = newLocalDay(d, d.equals(LocalDate.now()));
            JSONArray days = state.optJSONArray("days");
            if (days == null) {
                days = new JSONArray();
                state.put("days", days);
            }
            days.put(day);
            List<JSONObject> list = new ArrayList<>();
            for (int i = 0; i < days.length(); i++) {
                JSONObject item = days.optJSONObject(i);
                if (item != null) {
                    list.add(item);
                }
            }
            list.sort((a, b) -> a.optString("date", "").compareTo(b.optString("date", "")));
            JSONArray sorted = new JSONArray();
            for (JSONObject item : list) {
                sorted.put(item);
            }
            state.put("days", sorted);
        }
        JSONArray events = day.optJSONArray("events");
        if (events == null) {
            events = new JSONArray();
            day.put("events", events);
        }
        return events;
    }

    private static void saveLocalState(Context context, JSONObject state) {
        prefs(context).edit().putString(KEY_CACHE, state.toString()).apply();
    }

    private static int nextTempId(JSONObject state) {
        int id = -(int) (System.currentTimeMillis() % 1000000L) - 1;
        JSONArray days = state.optJSONArray("days");
        if (days != null) {
            for (int i = 0; i < days.length(); i++) {
                JSONObject day = days.optJSONObject(i);
                JSONArray events = day == null ? null : day.optJSONArray("events");
                if (events == null) {
                    continue;
                }
                for (int j = 0; j < events.length(); j++) {
                    JSONObject ev = events.optJSONObject(j);
                    if (ev != null && ev.optInt("id", 0) == id) {
                        id--;
                    }
                }
            }
        }
        return id;
    }

    /** 离线新增: 写入本地缓存 (负数临时 id) 并压入 outbox 的 create 操作. */
    private static void queueOfflineCreate(Context context, JSONObject body) {
        try {
            JSONObject state = ensureLocalState(context);
            int tempId = nextTempId(state);
            String date = body.optString("date", "");
            String[] span = splitTime(body.optString("time", ""));
            JSONObject ev = new JSONObject();
            ev.put("id", tempId);
            ev.put("title", body.optString("title", ""));
            ev.put("start", span[0]);
            if (span[1] != null && !span[1].isEmpty()) {
                ev.put("end", span[1]);
            }
            ev.put("place", body.optString("place", ""));
            ev.put("note", body.optString("note", ""));
            ev.put("kind", "event");
            JSONArray events = dayEvents(state, date);
            events.put(ev);
            JSONObject day = findDay(state, date);
            if (day != null) {
                List<JSONObject> list = new ArrayList<>();
                for (int i = 0; i < events.length(); i++) {
                    JSONObject item = events.optJSONObject(i);
                    if (item != null) {
                        list.add(item);
                    }
                }
                list.sort((a, b) -> a.optString("start", "").compareTo(b.optString("start", "")));
                JSONArray sorted = new JSONArray();
                for (JSONObject item : list) {
                    sorted.put(item);
                }
                day.put("events", sorted);
            }
            saveLocalState(context, state);

            JSONArray outbox = loadOutbox(context);
            JSONObject op = new JSONObject();
            op.put("op_id", UUID.randomUUID().toString());
            op.put("type", "create");
            op.put("temp_id", tempId);
            op.put("event", body);
            op.put("created_at", System.currentTimeMillis());
            outbox.put(op);
            saveOutbox(context, outbox);
        } catch (Exception ignored) {
        }
    }

    /** 本地临时日程被编辑时, 直接改 outbox 里待上传的 create 内容. */
    private static void updatePendingCreate(Context context, int tempId, JSONObject patch) {
        try {
            JSONArray outbox = loadOutbox(context);
            for (int i = 0; i < outbox.length(); i++) {
                JSONObject op = outbox.optJSONObject(i);
                if (op == null || !"create".equals(op.optString("type"))
                        || op.optInt("temp_id", 0) != tempId) {
                    continue;
                }
                JSONObject ev = op.optJSONObject("event");
                if (ev == null) {
                    ev = new JSONObject();
                    op.put("event", ev);
                }
                for (String key : new String[]{"title", "time", "place", "note"}) {
                    if (patch.has(key)) {
                        ev.put(key, patch.optString(key));
                    }
                }
                saveOutbox(context, outbox);
                return;
            }
        } catch (Exception ignored) {
        }
    }

    /** 本地临时日程被删除时, 移除对应的待上传 create 操作. */
    private static void removePendingCreate(Context context, int tempId) {
        try {
            JSONArray outbox = loadOutbox(context);
            JSONArray kept = new JSONArray();
            for (int i = 0; i < outbox.length(); i++) {
                JSONObject op = outbox.optJSONObject(i);
                if (op == null) {
                    continue;
                }
                boolean isTempCreate = "create".equals(op.optString("type"))
                        && op.optInt("temp_id", 0) == tempId;
                if (!isTempCreate && op.optInt("event_id", 0) != tempId) {
                    kept.put(op);
                }
            }
            saveOutbox(context, kept);
        } catch (Exception ignored) {
        }
    }

    /** 离线新建的临时 id 上传成功后, 把本地缓存里的 id 换成服务端真实 id. */
    private static void replaceTempId(Context context, int tempId, int newId) {
        try {
            String raw = prefs(context).getString(KEY_CACHE, "");
            if (raw == null || raw.isEmpty()) {
                return;
            }
            JSONObject state = new JSONObject(raw);
            JSONArray days = state.optJSONArray("days");
            if (days != null) {
                for (int i = 0; i < days.length(); i++) {
                    JSONArray events = days.getJSONObject(i).optJSONArray("events");
                    if (events == null) {
                        continue;
                    }
                    for (int j = 0; j < events.length(); j++) {
                        JSONObject ev = events.getJSONObject(j);
                        if (ev.optInt("id", 0) == tempId) {
                            ev.put("id", newId);
                        }
                    }
                }
            }
            saveLocalState(context, state);
        } catch (Exception ignored) {
        }
    }

    static boolean isOfflineError(Exception e) {
        if (e instanceof ApiException) {
            return false;
        }
        return e instanceof IOException || e.getMessage() == null
                || e.getMessage().toLowerCase(Locale.ROOT).contains("timeout")
                || e.getMessage().toLowerCase(Locale.ROOT).contains("connect")
                || e.getMessage().toLowerCase(Locale.ROOT).contains("host");
    }

    /** 上传 outbox -> 拉取最新 state; 离线时抛异常并保留未同步操作. */
    static void sync(Context context) throws Exception {
        resolveBase(context);
        JSONArray outbox = loadOutbox(context);
        int done = 0;
        try {
            while (done < outbox.length()) {
                JSONObject op = outbox.getJSONObject(done);
                String type = op.optString("type");
                if ("create".equals(type)) {
                    int tempId = op.optInt("temp_id", 0);
                    JSONObject body = op.optJSONObject("event");
                    if (body == null) {
                        body = new JSONObject();
                    }
                    JSONObject resp = createEvent(context, body);
                    JSONObject created = resp.optJSONObject("event");
                    int newId = created == null ? 0 : created.optInt("id", 0);
                    if (newId > 0 && tempId != 0) {
                        replaceTempId(context, tempId, newId);
                        for (int k = done + 1; k < outbox.length(); k++) {
                            JSONObject later = outbox.optJSONObject(k);
                            if (later == null) {
                                continue;
                            }
                            if (later.optInt("event_id", 0) == tempId) {
                                later.put("event_id", newId);
                            }
                            if ("create".equals(later.optString("type"))
                                    && later.optInt("temp_id", 0) == tempId) {
                                later.put("temp_id", newId);
                            }
                        }
                    }
                    done++;
                    continue;
                }
                int id = op.optInt("event_id", -1);
                if (id < 0) {
                    done++;
                    continue;
                }
                if ("delete".equals(type)) {
                    try {
                        deleteEvent(context, id);
                    } catch (ApiException e) {
                        if (e.status != 404) {
                            throw e;
                        }
                    }
                } else {
                    try {
                        updateEvent(context, id, op.optJSONObject("patch"));
                    } catch (ApiException e) {
                        if (e.status == 404) {
                            // 服务端已无此事件, 放弃这条离线更新避免队列卡死
                            done++;
                            continue;
                        }
                        throw e;
                    }
                }
                done++;
            }
        } catch (Exception e) {
            JSONArray rest = new JSONArray();
            for (int i = done; i < outbox.length(); i++) {
                rest.put(outbox.get(i));
            }
            saveOutbox(context, rest);
            throw e;
        }
        if (outbox.length() > 0) {
            saveOutbox(context, new JSONArray());
        }
        fetchState(context);
    }

    /** 新建日程: 在线成功返回 true; 离线时写入本地临时日程和 outbox 返回 false. */
    static boolean createOrQueue(Context context, JSONObject body) throws Exception {
        try {
            resolveBase(context);
            createEvent(context, body);
            try {
                sync(context);
            } catch (Exception ignored) {
                try {
                    fetchState(context);
                } catch (Exception ignoredToo) {
                }
            }
            return true;
        } catch (Exception e) {
            if (!isOfflineError(e)) {
                throw e;
            }
            queueOfflineCreate(context, body);
            return false;
        }
    }

    /** 在线编辑: 成功返回 true; 网络不可达时写本地缓存和 outbox 返回 false. */
    static boolean updateOrQueue(Context context, int id, JSONObject patch) throws Exception {
        if (id < 0) {
            // 还没上传过的本地临时日程: 改本地缓存和待上传 create 的内容即可
            applyLocalUpdate(context, id, patch);
            updatePendingCreate(context, id, patch);
            return true;
        }
        try {
            resolveBase(context);
            updateEvent(context, id, patch);
            try {
                sync(context);
            } catch (Exception ignored) {
                try {
                    fetchState(context);
                } catch (Exception ignoredToo) {
                }
            }
            return true;
        } catch (Exception e) {
            if (!isOfflineError(e)) {
                throw e;
            }
            queueOfflineUpdate(context, id, patch);
            return false;
        }
    }

    /** 在线删除: 成功返回 true; 网络不可达时写本地缓存和 outbox 返回 false. */
    static boolean deleteOrQueue(Context context, int id) throws Exception {
        if (id < 0) {
            applyLocalDelete(context, id);
            removePendingCreate(context, id);
            return true;
        }
        try {
            resolveBase(context);
            try {
                deleteEvent(context, id);
            } catch (ApiException e) {
                if (e.status != 404) {
                    throw e;
                }
            }
            try {
                sync(context);
            } catch (Exception ignored) {
                try {
                    fetchState(context);
                } catch (Exception ignoredToo) {
                }
            }
            return true;
        } catch (Exception e) {
            if (!isOfflineError(e)) {
                throw e;
            }
            queueOfflineDelete(context, id);
            return false;
        }
    }
}
