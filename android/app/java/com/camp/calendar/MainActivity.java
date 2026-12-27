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
    private TextView themeButton;
    private boolean lightTheme;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        lightTheme = Theme.isLight(this);
        setTheme(lightTheme ? R.style.AppThemeLight : R.style.AppTheme);
        setContentView(R.layout.activity_main);
        serverInfo = findViewById(R.id.server_info);
        eventsText = findViewById(R.id.events_text);
        refreshButton = findViewById(R.id.main_refresh);
        themeButton = findViewById(R.id.main_theme);

        render();
        refreshButton.setOnClickListener(v -> syncNow());
        findViewById(R.id.main_add_widget).setOnClickListener(v -> requestPinWidget());
        themeButton.setOnClickListener(v -> {
            Theme.toggle(getApplicationContext());
            CampWidgetProvider.updateAll(getApplicationContext());
            recreate();
        });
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
            Toast.makeText(this, R.string.main_pin_unsupported, Toast.LENGTH_LONG).show();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        // 小组件里切换主题后回到主页时, 需要按新主题重建界面
        if (lightTheme != Theme.isLight(this)) {
            recreate();
            return;
        }
        render();
    }

    private void render() {
        themeButton.setText(Theme.isLight(this)
                ? R.string.theme_switch_dark : R.string.theme_switch_light);
        String url = Api.serverUrl(this);
        String syncAt = Api.prefs(this).getString(Api.KEY_SYNC, "");
        int pending = Api.pendingCount(this);
        String line = getString(R.string.main_server, url,
                syncAt.isEmpty() ? getString(R.string.main_never_synced) : syncAt);
        if (pending > 0) {
            line += getString(R.string.main_pending_suffix, pending);
        }
        serverInfo.setText(line);
        StringBuilder sb = new StringBuilder();
        List<CampWidgetProvider.Row> rows = CampWidgetProvider.readRows(
                Api.prefs(this).getString(Api.KEY_CACHE, ""));
        if (rows.isEmpty()) {
            sb.append(getString(R.string.main_no_data));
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
                    message = getString(R.string.main_toast_synced);
                } else if (pending > 0) {
                    message = getString(R.string.main_toast_offline, pending);
                } else {
                    message = getString(R.string.main_toast_sync_failed, errorText);
                }
                Toast.makeText(this, message, Toast.LENGTH_SHORT).show();
            });
        }).start();
    }
}
