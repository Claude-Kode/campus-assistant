package com.camp.calendar;

import android.app.Activity;
import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.content.ComponentName;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.widget.TextView;
import android.widget.Toast;

import java.util.List;

public class MainActivity extends Activity {
    private TextView serverInfo;
    private TextView eventsText;
    private TextView refreshButton;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);
        serverInfo = findViewById(R.id.server_info);
        eventsText = findViewById(R.id.events_text);
        refreshButton = findViewById(R.id.main_refresh);

        render();
        refreshButton.setOnClickListener(v -> syncNow());
        findViewById(R.id.main_add_widget).setOnClickListener(v -> requestPinWidget());
        SyncService.start(getApplicationContext());
        CampWidgetProvider.refreshAsync(getApplicationContext());
    }

    private void requestPinWidget() {
        AppWidgetManager manager = AppWidgetManager.getInstance(this);
        ComponentName provider = new ComponentName(this, CampWidgetProvider.class);
        if (Build.VERSION.SDK_INT >= 26 && manager.isRequestPinAppWidgetSupported()) {
            Intent intent = new Intent(this, MainActivity.class);
            int flags = PendingIntent.FLAG_UPDATE_CURRENT;
            if (Build.VERSION.SDK_INT >= 23) {
                flags |= PendingIntent.FLAG_IMMUTABLE;
            }
            PendingIntent success = PendingIntent.getActivity(this, 0, intent, flags);
            manager.requestPinAppWidget(provider, null, success);
        } else {
            Toast.makeText(this, "桌面不支持一键添加, 请手动长按桌面 -> 小组件 -> 沟通日程",
                    Toast.LENGTH_LONG).show();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        render();
    }

    private void render() {
        String url = Api.serverUrl(this);
        String syncAt = Api.prefs(this).getString(Api.KEY_SYNC, "未同步");
        int pending = Api.pendingCount(this);
        serverInfo.setText("服务器: " + url + "  ·  上次同步: " + syncAt
                + (pending > 0 ? "  ·  待同步 " + pending + " 条" : ""));
        StringBuilder sb = new StringBuilder();
        List<CampWidgetProvider.Row> rows = CampWidgetProvider.readRows(
                Api.prefs(this).getString(Api.KEY_CACHE, ""));
        if (rows.isEmpty()) {
            sb.append("还没有日程数据, 点上方 立即同步.");
        } else {
            for (CampWidgetProvider.Row row : rows) {
                sb.append(row.time).append("\n");
                sb.append(row.title).append("\n");
                if (!row.meta.isEmpty()) {
                    sb.append(row.meta).append("\n");
                }
                sb.append("\n");
            }
        }
        eventsText.setText(sb.toString());
    }

    private void syncNow() {
        refreshButton.setEnabled(false);
        refreshButton.setAlpha(0.5f);
        new Thread(() -> {
            String error = null;
            try {
                Api.sync(getApplicationContext());
            } catch (Exception e) {
                error = e.getMessage();
            }
            CampWidgetProvider.updateAll(getApplicationContext());
            final String errorText = error;
            runOnUiThread(() -> {
                refreshButton.setEnabled(true);
                refreshButton.setAlpha(1.0f);
                render();
                int pending = Api.pendingCount(this);
                String message;
                if (errorText == null) {
                    message = "已同步";
                } else if (pending > 0) {
                    message = "离线, 还有 " + pending + " 条待同步";
                } else {
                    message = "同步失败: " + errorText;
                }
                Toast.makeText(this, message, Toast.LENGTH_SHORT).show();
            });
        }).start();
    }
}
