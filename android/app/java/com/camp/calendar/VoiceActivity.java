package com.camp.calendar;

import android.Manifest;
import android.app.Activity;
import android.content.pm.PackageManager;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.os.Bundle;
import android.view.View;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;

/** 小组件 "Voice" 按钮: 录音 WAV -> 上传电脑 -> 显示电脑返回的 AI 结果. */
public class VoiceActivity extends Activity {
    private static final int SAMPLE_RATE = 16000;
    private static final int REQ_AUDIO = 21;
    private static final int STATE_INIT = 0;
    private static final int STATE_RECORDING = 1;
    private static final int STATE_PROCESSING = 2;
    private static final int STATE_RESULT = 3;
    private static final int STATE_ERROR = 4;

    private TextView statusText;
    private TextView transcriptText;
    private TextView replyText;
    private TextView actionButton;
    private TextView cancelButton;

    private volatile int state = STATE_INIT;
    private volatile boolean recording = false;
    private AudioRecord recorder;
    private Thread recordThread;
    private final Object pcmLock = new Object();
    private byte[] pcmBytes;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setTheme(Theme.isLight(this) ? R.style.EditThemeLight : R.style.EditTheme);
        setContentView(R.layout.activity_voice);
        if (getWindow() != null) {
            int width = (int) (340 * getResources().getDisplayMetrics().density);
            getWindow().setLayout(width, android.view.WindowManager.LayoutParams.WRAP_CONTENT);
        }
        statusText = findViewById(R.id.voice_status);
        transcriptText = findViewById(R.id.voice_transcript);
        replyText = findViewById(R.id.voice_reply);
        actionButton = findViewById(R.id.voice_action);
        cancelButton = findViewById(R.id.voice_cancel);

        actionButton.setOnClickListener(v -> onAction());
        cancelButton.setOnClickListener(v -> {
            recording = false;
            finish();
        });

        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            statusText.setText(R.string.voice_need_permission);
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_AUDIO);
        } else {
            startRecording();
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != REQ_AUDIO) {
            return;
        }
        if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
            startRecording();
        } else {
            showError(getString(R.string.voice_no_permission));
        }
    }

    private void onAction() {
        if (state == STATE_RECORDING) {
            stopAndSend();
        } else if (state == STATE_RESULT || state == STATE_ERROR) {
            finish();
        }
    }

    private void startRecording() {
        state = STATE_RECORDING;
        recording = true;
        pcmBytes = null;
        transcriptText.setVisibility(View.GONE);
        replyText.setVisibility(View.GONE);
        statusText.setText(R.string.voice_listening);
        actionButton.setVisibility(View.VISIBLE);
        actionButton.setEnabled(true);
        actionButton.setAlpha(1.0f);
        actionButton.setText(R.string.voice_action);
        cancelButton.setVisibility(View.VISIBLE);
        cancelButton.setText(R.string.action_cancel);

        try {
            int minBuffer = AudioRecord.getMinBufferSize(
                    SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            final int bufferSize = Math.max(minBuffer, 3200);
            recorder = new AudioRecord(
                    MediaRecorder.AudioSource.MIC,
                    SAMPLE_RATE,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,
                    bufferSize * 2);
            if (recorder.getState() != AudioRecord.STATE_INITIALIZED) {
                recorder.release();
                recorder = null;
                showError(getString(R.string.voice_mic_failed));
                return;
            }
            final AudioRecord rec = recorder;
            recordThread = new Thread(() -> {
                ByteArrayOutputStream pcm = new ByteArrayOutputStream();
                byte[] buffer = new byte[bufferSize];
                long started = System.currentTimeMillis();
                try {
                    rec.startRecording();
                    while (recording && System.currentTimeMillis() - started < 60000) {
                        int count = rec.read(buffer, 0, buffer.length);
                        if (count > 0) {
                            pcm.write(buffer, 0, count);
                        }
                    }
                } catch (Exception ignored) {
                }
                try {
                    rec.stop();
                } catch (Exception ignored) {
                }
                try {
                    rec.release();
                } catch (Exception ignored) {
                }
                synchronized (pcmLock) {
                    pcmBytes = pcm.toByteArray();
                }
                if (recording) {
                    recording = false;
                    runOnUiThread(() -> {
                        if (state == STATE_RECORDING) {
                            stopAndSend();
                        }
                    });
                }
            }, "camp-record");
            recordThread.start();
        } catch (Exception e) {
            showError(getString(R.string.voice_record_failed, e.getMessage()));
        }
    }

    private void stopAndSend() {
        if (state != STATE_RECORDING) {
            return;
        }
        state = STATE_PROCESSING;
        recording = false;
        try {
            if (recordThread != null) {
                recordThread.join(800);
            }
        } catch (InterruptedException ignored) {
        }
        byte[] pcm;
        synchronized (pcmLock) {
            pcm = pcmBytes;
        }
        if (pcm == null || pcm.length < 3200) {
            showError(getString(R.string.voice_too_short));
            return;
        }
        final byte[] wav = buildWav(pcm, SAMPLE_RATE);
        statusText.setText(R.string.voice_processing);
        actionButton.setEnabled(false);
        actionButton.setAlpha(0.5f);
        actionButton.setText(R.string.voice_action_busy);
        cancelButton.setVisibility(View.GONE);

        new Thread(() -> {
            try {
                Api.resolveBase(getApplicationContext());
                JSONObject result = Api.voice(getApplicationContext(), wav);
                try {
                    Api.sync(getApplicationContext());
                } catch (Exception ignored) {
                }
                CampWidgetProvider.updateAll(getApplicationContext());
                runOnUiThread(() -> showResult(result));
            } catch (Exception e) {
                runOnUiThread(() -> showError(getString(R.string.voice_failed, e.getMessage())));
            }
        }, "camp-voice").start();
    }

    private void showResult(JSONObject result) {
        state = STATE_RESULT;
        statusText.setText(R.string.voice_done);
        String transcript = result.optString("transcript", "");
        String reply = result.optString("reply", "");
        transcriptText.setText(getString(R.string.voice_you_said, transcript));
        transcriptText.setVisibility(View.VISIBLE);
        replyText.setText(reply);
        replyText.setVisibility(View.VISIBLE);
        actionButton.setVisibility(View.VISIBLE);
        actionButton.setEnabled(true);
        actionButton.setAlpha(1.0f);
        actionButton.setText(R.string.voice_action_done);
        cancelButton.setVisibility(View.GONE);
    }

    private void showError(String message) {
        state = STATE_ERROR;
        statusText.setText(message);
        transcriptText.setVisibility(View.GONE);
        replyText.setVisibility(View.GONE);
        actionButton.setVisibility(View.VISIBLE);
        actionButton.setEnabled(true);
        actionButton.setAlpha(1.0f);
        actionButton.setText(R.string.voice_action_close);
        cancelButton.setVisibility(View.GONE);
    }

    private static byte[] buildWav(byte[] pcm, int sampleRate) {
        int dataLen = pcm.length;
        ByteBuffer buffer = ByteBuffer.allocate(44 + dataLen).order(ByteOrder.LITTLE_ENDIAN);
        buffer.put("RIFF".getBytes(StandardCharsets.US_ASCII));
        buffer.putInt(36 + dataLen);
        buffer.put("WAVE".getBytes(StandardCharsets.US_ASCII));
        buffer.put("fmt ".getBytes(StandardCharsets.US_ASCII));
        buffer.putInt(16);
        buffer.putShort((short) 1);
        buffer.putShort((short) 1);
        buffer.putInt(sampleRate);
        buffer.putInt(sampleRate * 2);
        buffer.putShort((short) 2);
        buffer.putShort((short) 16);
        buffer.put("data".getBytes(StandardCharsets.US_ASCII));
        buffer.putInt(dataLen);
        buffer.put(pcm);
        return buffer.array();
    }

    @Override
    protected void onDestroy() {
        recording = false;
        if (recorder != null) {
            try {
                recorder.stop();
            } catch (Exception ignored) {
            }
            try {
                recorder.release();
            } catch (Exception ignored) {
            }
            recorder = null;
        }
        super.onDestroy();
    }
}
