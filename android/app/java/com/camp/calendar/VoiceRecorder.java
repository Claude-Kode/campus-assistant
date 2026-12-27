package com.camp.calendar;

import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;

/** 16kHz 单声道 16-bit PCM 录音与 WAV 封装, 供小组件 VoiceService 和 App 内按住说话共用. */
final class VoiceRecorder {
    static final int SAMPLE_RATE = 16000;
    private static final int MAX_DURATION_MS = 60000;

    private final Object lock = new Object();
    private AudioRecord recorder;
    private Thread thread;
    private volatile boolean recording;
    private byte[] pcm;

    /** 开始录音; 初始化失败返回 false. 达到 60 秒上限时自动停止并在后台线程回调 onAutoStop. */
    boolean start(final Runnable onAutoStop) {
        synchronized (lock) {
            pcm = null;
        }
        recording = true;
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
                recording = false;
                return false;
            }
            final AudioRecord rec = recorder;
            thread = new Thread(() -> {
                ByteArrayOutputStream out = new ByteArrayOutputStream();
                byte[] buffer = new byte[bufferSize];
                boolean autoStop = false;
                try {
                    rec.startRecording();
                    long started = System.currentTimeMillis();
                    while (recording) {
                        int count = rec.read(buffer, 0, buffer.length);
                        if (count > 0) {
                            out.write(buffer, 0, count);
                        }
                        if (System.currentTimeMillis() - started >= MAX_DURATION_MS) {
                            autoStop = true;
                            break;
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
                synchronized (lock) {
                    pcm = out.toByteArray();
                }
                recording = false;
                if (autoStop && onAutoStop != null) {
                    onAutoStop.run();
                }
            }, "camp-recorder");
            thread.start();
            return true;
        } catch (Exception e) {
            releaseQuietly();
            recording = false;
            return false;
        }
    }

    void stop() {
        recording = false;
        joinQuietly();
    }

    void cancel() {
        recording = false;
        joinQuietly();
        synchronized (lock) {
            pcm = null;
        }
    }

    private void joinQuietly() {
        Thread t = thread;
        if (t != null) {
            try {
                t.join(800);
            } catch (InterruptedException ignored) {
            }
        }
    }

    private void releaseQuietly() {
        AudioRecord r = recorder;
        recorder = null;
        if (r != null) {
            try {
                r.release();
            } catch (Exception ignored) {
            }
        }
    }

    byte[] pcm() {
        synchronized (lock) {
            return pcm;
        }
    }

    /** 16kHz 单声道 16-bit: 每秒 32000 字节, 即每毫秒 32 字节. */
    static int durationMs(byte[] pcm) {
        return pcm == null ? 0 : pcm.length / 32;
    }

    static byte[] buildWav(byte[] pcm) {
        int dataLen = pcm.length;
        ByteBuffer buffer = ByteBuffer.allocate(44 + dataLen).order(ByteOrder.LITTLE_ENDIAN);
        buffer.put("RIFF".getBytes(StandardCharsets.US_ASCII));
        buffer.putInt(36 + dataLen);
        buffer.put("WAVE".getBytes(StandardCharsets.US_ASCII));
        buffer.put("fmt ".getBytes(StandardCharsets.US_ASCII));
        buffer.putInt(16);
        buffer.putShort((short) 1);
        buffer.putShort((short) 1);
        buffer.putInt(SAMPLE_RATE);
        buffer.putInt(SAMPLE_RATE * 2);
        buffer.putShort((short) 2);
        buffer.putShort((short) 16);
        buffer.put("data".getBytes(StandardCharsets.US_ASCII));
        buffer.putInt(dataLen);
        buffer.put(pcm);
        return buffer.array();
    }
}
