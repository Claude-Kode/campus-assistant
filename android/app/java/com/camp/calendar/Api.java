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
                int id = op.optInt("event_id", -1);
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

    /** 在线编辑: 成功返回 true; 网络不可达时写本地缓存和 outbox 返回 false. */
    static boolean updateOrQueue(Context context, int id, JSONObject patch) throws Exception {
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
