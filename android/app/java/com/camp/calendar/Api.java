package com.camp.calendar;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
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

final class Api {
    static final String PREFS = "camp_calendar";
    static final String KEY_SERVER = "server_url";
    static final String KEY_CACHE = "calendar_json";
    static final String KEY_SYNC = "last_sync";
    static final int DISCOVERY_PORT = 8767;
    static final String DEFAULT_SERVER = "http://192.168.175.187:8766";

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

    static void refresh(Context context) throws Exception {
        resolveBase(context);
        fetchState(context);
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
        HttpURLConnection conn = (HttpURLConnection) new URL(base + "/api/state?days=14").openConnection();
        conn.setConnectTimeout(2500);
        conn.setReadTimeout(4500);
        conn.setRequestMethod("GET");
        int status = conn.getResponseCode();
        InputStream stream = status >= 400 ? conn.getErrorStream() : conn.getInputStream();
        String text = stream != null ? readAll(stream) : "";
        conn.disconnect();
        if (status != 200) {
            throw new IllegalStateException("HTTP " + status);
        }
        new JSONObject(text);
        prefs(context).edit()
                .putString(KEY_CACHE, text)
                .putString(KEY_SYNC, new SimpleDateFormat("HH:mm", Locale.CHINA).format(new Date()))
                .apply();
        return text;
    }

    private static JSONObject request(Context context, String method, String path, JSONObject body) throws Exception {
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
            throw new IllegalStateException(obj.optString("error", "HTTP " + status));
        }
        return obj;
    }

    static JSONObject updateEvent(Context context, int id, JSONObject patch) throws Exception {
        // 安卓 HttpURLConnection 不支持 PATCH, 服务端用 POST /api/events/{id} 更新
        return request(context, "POST", "/api/events/" + id, patch);
    }

    static JSONObject deleteEvent(Context context, int id) throws Exception {
        return request(context, "DELETE", "/api/events/" + id, null);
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
}
