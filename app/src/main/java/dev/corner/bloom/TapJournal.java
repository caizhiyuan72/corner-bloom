package dev.corner.bloom;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import java.io.BufferedWriter;
import java.io.IOException;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.Consumer;
import org.json.JSONObject;

final class TapJournal extends SQLiteOpenHelper {
    private static TapJournal instance;
    private final Context app;
    private final ExecutorService writer = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());

    static synchronized TapJournal get(Context context) {
        if (instance == null) instance = new TapJournal(context.getApplicationContext());
        return instance;
    }

    private TapJournal(Context app) {
        super(app, "tap-diagnostics.db", null, 3);
        this.app = app;
    }

    @Override public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE gestures(id INTEGER PRIMARY KEY, time_ms INTEGER, "
                + "start_x INTEGER, start_y INTEGER, last_x INTEGER, last_y INTEGER, "
                + "duration_ms INTEGER, max_move_px REAL, width_px INTEGER, height_px INTEGER, "
                + "density REAL, system_slop_px INTEGER, long_press_ms INTEGER, result TEXT, "
                + "delete_state TEXT, replay_delay_ms INTEGER, replay_total_ms INTEGER, "
                + "replay_stroke_ms INTEGER, replay_entry_down INTEGER)");
    }

    @Override public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
        if (oldVersion < 2) {
            db.execSQL("ALTER TABLE gestures ADD COLUMN replay_delay_ms INTEGER");
            db.execSQL("ALTER TABLE gestures ADD COLUMN replay_total_ms INTEGER");
        }
        if (oldVersion < 3) {
            db.execSQL("ALTER TABLE gestures ADD COLUMN replay_stroke_ms INTEGER");
            db.execSQL("ALTER TABLE gestures ADD COLUMN replay_entry_down INTEGER");
        }
    }

    static final class Sample {
        final float startX, startY;
        final long startTime;
        final ContentValues values = new ContentValues();
        float maxMove;

        Sample(float x, float y, long time, int width, int height, float density,
               int touchSlop, int longPressTimeout) {
            startX = x;
            startY = y;
            startTime = time;
            values.put("time_ms", System.currentTimeMillis());
            values.put("start_x", Math.round(x));
            values.put("start_y", Math.round(y));
            values.put("width_px", width);
            values.put("height_px", height);
            values.put("density", density);
            values.put("system_slop_px", touchSlop);
            values.put("long_press_ms", longPressTimeout);
            point(x, y, time);
        }

        void travel(float x, float y) {
            maxMove = Math.max(maxMove, (float) Math.hypot(x - startX, y - startY));
        }

        void point(float x, float y, long time) {
            travel(x, y);
            values.put("last_x", Math.round(x));
            values.put("last_y", Math.round(y));
            values.put("duration_ms", Math.max(0L, time - startTime));
        }

        void deleteState(String state) {
            values.put("delete_state", state);
        }

        void replayDispatching(long delayMs, long strokeMs) {
            values.put("replay_delay_ms", delayMs);
            values.put("replay_stroke_ms", strokeMs);
        }

        void entryDownDuringReplay() {
            values.put("replay_entry_down", 1);
        }

        void replayFinished(long totalMs) {
            values.put("replay_total_ms", totalMs);
            if (!values.containsKey("replay_entry_down")) values.put("replay_entry_down", 0);
        }
    }

    void save(Sample sample, String result) {
        sample.values.put("max_move_px", sample.maxMove);
        sample.values.put("result", result);
        writer.execute(() -> {
            try {
                SQLiteDatabase db = getWritableDatabase();
                db.beginTransaction();
                try {
                    long id = db.insertOrThrow("gestures", null, sample.values);
                    db.delete("gestures", "id <= ?", new String[]{Long.toString(id - 3000)});
                    db.setTransactionSuccessful();
                } finally {
                    db.endTransaction();
                }
            } catch (RuntimeException e) {
                Log.w("CornerBloom", "Cannot store tap diagnostics", e);
            }
        });
    }

    static final class Recent {
        final String label;

        Recent(Cursor cursor) {
            String time = new SimpleDateFormat("HH:mm:ss.SSS", Locale.ROOT).format(new Date(cursor.getLong(0)));
            label = time + "  (" + cursor.getInt(1) + ", " + cursor.getInt(2) + ")\n" + cursor.getString(3);
        }
    }

    void recent(Consumer<ArrayList<Recent>> finished, Consumer<String> failed) {
        writer.execute(() -> {
            ArrayList<Recent> rows = new ArrayList<>();
            try (Cursor cursor = getReadableDatabase().rawQuery(
                    "SELECT time_ms,last_x,last_y,result FROM gestures ORDER BY id DESC LIMIT 30", null)) {
                while (cursor.moveToNext()) rows.add(new Recent(cursor));
                main.post(() -> finished.accept(rows));
            } catch (RuntimeException e) {
                main.post(() -> failed.accept("读取记录失败"));
            }
        });
    }

    void clear(Consumer<String> finished) {
        writer.execute(() -> {
            try {
                getWritableDatabase().delete("gestures", null, null);
                main.post(() -> finished.accept("本机诊断记录已清空"));
            } catch (RuntimeException e) {
                main.post(() -> finished.accept("清空失败"));
            }
        });
    }

    void export(Uri uri, Consumer<String> finished) {
        writer.execute(() -> {
            try (Cursor cursor = getReadableDatabase().rawQuery("SELECT * FROM gestures ORDER BY id", null);
                 OutputStream stream = app.getContentResolver().openOutputStream(uri, "wt")) {
                if (stream == null) throw new IOException("Document unavailable");
                try (BufferedWriter output = new BufferedWriter(new OutputStreamWriter(stream, StandardCharsets.UTF_8))) {
                    while (cursor.moveToNext()) {
                        JSONObject row = new JSONObject();
                        for (int i = 0; i < cursor.getColumnCount(); i++) {
                            String column = cursor.getColumnName(i);
                            switch (cursor.getType(i)) {
                                case Cursor.FIELD_TYPE_INTEGER:
                                    row.put(column, cursor.getLong(i));
                                    break;
                                case Cursor.FIELD_TYPE_FLOAT:
                                    row.put(column, cursor.getDouble(i));
                                    break;
                                case Cursor.FIELD_TYPE_STRING:
                                    row.put(column, cursor.getString(i));
                                    break;
                                default:
                                    row.put(column, JSONObject.NULL);
                                    break;
                            }
                        }
                        output.write(row.toString());
                        output.newLine();
                    }
                }
                int count = cursor.getCount();
                main.post(() -> finished.accept("已导出 " + count + " 条记录"));
            } catch (Exception e) {
                main.post(() -> finished.accept("导出失败，请重新选择保存位置"));
            }
        });
    }
}
