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

public class EditActivity extends Activity {
    private EditText editTitle;
    private EditText editTime;
    private EditText editPlace;
    private EditText editNote;
    private TextView btnSave;
    private TextView btnDelete;
    private TextView btnCancel;
    private int eventId;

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

        eventId = getIntent().getIntExtra(CampWidgetProvider.EXTRA_EVENT_ID, -1);
        editTitle = findViewById(R.id.edit_title);
        editTime = findViewById(R.id.edit_time);
        editPlace = findViewById(R.id.edit_place);
        editNote = findViewById(R.id.edit_note);
        btnSave = findViewById(R.id.btn_save);
        btnDelete = findViewById(R.id.btn_delete);
        btnCancel = findViewById(R.id.btn_cancel);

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

        editTitle.requestFocus();
        editTitle.setSelection(editTitle.getText().length());
        editTitle.postDelayed(() -> {
            InputMethodManager imm = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
            if (imm != null) {
                imm.showSoftInput(editTitle, InputMethodManager.SHOW_IMPLICIT);
            }
        }, 200);

        btnCancel.setOnClickListener(v -> finish());
        btnSave.setOnClickListener(v -> saveEvent());
        btnDelete.setOnClickListener(v -> deleteEvent());
        findViewById(R.id.btn_close).setOnClickListener(v -> finish());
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
