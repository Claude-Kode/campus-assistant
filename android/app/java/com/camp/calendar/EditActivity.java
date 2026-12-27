package com.camp.calendar;

import android.app.Activity;
import android.os.Bundle;
import android.view.View;
import android.view.WindowManager;
import android.view.inputmethod.InputMethodManager;
import android.widget.EditText;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.Locale;

public class EditActivity extends Activity {
    private EditText editTitle;
    private EditText editTime;
    private EditText editPlace;
    private EditText editNote;
    private TextView btnSave;
    private TextView btnDelete;
    private TextView btnCancel;
    private int eventId;
    private boolean creating;
    private String createDate = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setTheme(Theme.isLight(this) ? R.style.EditThemeLight : R.style.EditTheme);
        setContentView(R.layout.activity_edit);

        if (getWindow() != null) {
            int width = (int) (340 * getResources().getDisplayMetrics().density);
            getWindow().setLayout(width, WindowManager.LayoutParams.WRAP_CONTENT);
            getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE
                    | WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        }

        // 离线新建的本地日程暂用负数临时 id, 所以不能用 id<0 判断是否为新建
        creating = !getIntent().hasExtra(CampWidgetProvider.EXTRA_EVENT_ID);
        eventId = getIntent().getIntExtra(CampWidgetProvider.EXTRA_EVENT_ID, -1);
        editTitle = findViewById(R.id.edit_title);
        editTime = findViewById(R.id.edit_time);
        editPlace = findViewById(R.id.edit_place);
        editNote = findViewById(R.id.edit_note);
        btnSave = findViewById(R.id.btn_save);
        btnDelete = findViewById(R.id.btn_delete);
        btnCancel = findViewById(R.id.btn_cancel);

        btnCancel.setOnClickListener(v -> finish());
        btnSave.setOnClickListener(v -> saveEvent());
        btnDelete.setOnClickListener(v -> deleteEvent());
        findViewById(R.id.btn_close).setOnClickListener(v -> finish());

        if (creating) {
            createDate = getIntent().getStringExtra(CampWidgetProvider.EXTRA_EVENT_DATE);
            if (createDate == null || createDate.isEmpty()) {
                createDate = LocalDate.now().toString();
            }
            ((TextView) findViewById(R.id.edit_heading)).setText(R.string.edit_title_new);
            btnDelete.setVisibility(View.GONE);
            TextView dateInfo = findViewById(R.id.edit_date_info);
            dateInfo.setVisibility(View.VISIBLE);
            dateInfo.setText(formatCreateDate(createDate));
        } else {
            JSONObject event = Api.findEvent(this, eventId);
            if (event == null) {
                Toast.makeText(this, R.string.edit_event_missing, Toast.LENGTH_SHORT).show();
                finish();
                return;
            }
            String start = event.optString("start", "");
            String end = event.optString("end", "");
            String timeText = start;
            if (!start.isEmpty() && !end.isEmpty()) {
                timeText = start + "-" + end;
            }
            editTitle.setText(event.optString("title", ""));
            editTime.setText(timeText);
            editPlace.setText(event.optString("place", ""));
            editNote.setText(event.optString("note", ""));
        }

        editTitle.requestFocus();
        editTitle.setSelection(editTitle.getText().length());
        editTitle.postDelayed(() -> {
            InputMethodManager imm = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
            if (imm != null) {
                imm.showSoftInput(editTitle, InputMethodManager.SHOW_IMPLICIT);
            }
        }, 200);
    }

    private static String formatCreateDate(String isoDate) {
        try {
            LocalDate d = LocalDate.parse(isoDate);
            return d.format(DateTimeFormatter.ofPattern("EEEE, MMMM d, yyyy", Locale.ENGLISH));
        } catch (Exception e) {
            return isoDate;
        }
    }

    private void setBusy(boolean busy) {
        btnSave.setEnabled(!busy);
        btnDelete.setEnabled(!busy);
        btnCancel.setEnabled(!busy);
        btnSave.setAlpha(busy ? 0.5f : 1.0f);
        btnDelete.setAlpha(busy ? 0.5f : 1.0f);
    }

    private void saveEvent() {
        final String title = editTitle.getText().toString().trim();
        final String time = editTime.getText().toString().trim();
        final String place = editPlace.getText().toString().trim();
        final String note = editNote.getText().toString().trim();
        if (title.isEmpty()) {
            Toast.makeText(this, R.string.toast_title_required, Toast.LENGTH_SHORT).show();
            return;
        }
        if (time.isEmpty()) {
            Toast.makeText(this, R.string.toast_time_required, Toast.LENGTH_SHORT).show();
            return;
        }
        if (creating) {
            final JSONObject body = new JSONObject();
            try {
                body.put("title", title);
                body.put("date", createDate);
                body.put("time", time);
                body.put("place", place);
                body.put("note", note);
            } catch (Exception e) {
                Toast.makeText(this, R.string.toast_bad_params, Toast.LENGTH_SHORT).show();
                return;
            }
            setBusy(true);
            new Thread(() -> {
                String error = null;
                Boolean online = null;
                try {
                    online = Api.createOrQueue(getApplicationContext(), body);
                } catch (Exception e) {
                    error = e.getMessage();
                }
                CampWidgetProvider.updateAll(getApplicationContext());
                final String errorText = error;
                final Boolean onlineFlag = online;
                runOnUiThread(() -> {
                    if (errorText != null) {
                        setBusy(false);
                        Toast.makeText(this, getString(R.string.toast_save_failed, errorText),
                                Toast.LENGTH_SHORT).show();
                    } else {
                        Toast.makeText(this,
                                Boolean.TRUE.equals(onlineFlag)
                                        ? R.string.edit_added : R.string.toast_saved_offline,
                                Toast.LENGTH_SHORT).show();
                        finish();
                    }
                });
            }, "camp-create").start();
            return;
        }
        final JSONObject patch = new JSONObject();
        try {
            patch.put("title", title);
            patch.put("time", time);
            patch.put("place", place);
            patch.put("note", note);
        } catch (Exception e) {
            Toast.makeText(this, R.string.toast_bad_params, Toast.LENGTH_SHORT).show();
            return;
        }
        setBusy(true);
        new Thread(() -> {
            String error = null;
            Boolean online = null;
            try {
                online = Api.updateOrQueue(getApplicationContext(), eventId, patch);
            } catch (Exception e) {
                error = e.getMessage();
            }
            CampWidgetProvider.updateAll(getApplicationContext());
            final String errorText = error;
            final Boolean onlineFlag = online;
            runOnUiThread(() -> {
                if (errorText != null) {
                    setBusy(false);
                    Toast.makeText(this, getString(R.string.toast_save_failed, errorText),
                            Toast.LENGTH_SHORT).show();
                } else {
                    Toast.makeText(this,
                            Boolean.TRUE.equals(onlineFlag)
                                    ? R.string.toast_saved : R.string.toast_saved_offline,
                            Toast.LENGTH_SHORT).show();
                    finish();
                }
            });
        }).start();
    }

    private void deleteEvent() {
        if (creating) {
            return;
        }
        setBusy(true);
        new Thread(() -> {
            String error = null;
            Boolean online = null;
            try {
                online = Api.deleteOrQueue(getApplicationContext(), eventId);
            } catch (Exception e) {
                error = e.getMessage();
            }
            CampWidgetProvider.updateAll(getApplicationContext());
            final String errorText = error;
            final Boolean onlineFlag = online;
            runOnUiThread(() -> {
                if (errorText != null) {
                    setBusy(false);
                    Toast.makeText(this, getString(R.string.toast_delete_failed, errorText),
                            Toast.LENGTH_SHORT).show();
                } else {
                    Toast.makeText(this,
                            Boolean.TRUE.equals(onlineFlag)
                                    ? R.string.toast_deleted : R.string.toast_deleted_offline,
                            Toast.LENGTH_SHORT).show();
                    finish();
                }
            });
        }).start();
    }
}
