package dev.corner.bloom;

/** Classifies a tap from its travel, release position and duration. */
public final class TapClassifier {
    private final float pathSlop;
    private final float releaseSlop;
    private final long longPressTimeout;
    private float x, y, maxDistance;
    private long start;
    private boolean eligible;
    private String reason;

    public TapClassifier(float density, float touchSlop, long longPressTimeout) {
        pathSlop = Math.max(14f * density, touchSlop);
        releaseSlop = Math.max(8f * density, touchSlop);
        this.longPressTimeout = longPressTimeout;
    }

    public void begin(float x, float y, long time) {
        this.x = x;
        this.y = y;
        start = time;
        maxDistance = 0;
        eligible = true;
        reason = null;
    }

    public void move(float x, float y) {
        float horizontal = x - this.x;
        float upward = this.y - y;
        float distance = (float) Math.hypot(horizontal, upward);
        maxDistance = Math.max(maxDistance, distance);
        if (!eligible || distance <= releaseSlop || upward < Math.abs(horizontal) * .7f) return;
        eligible = false;
        reason = "向上移动超过轻点容差";
    }

    public void cancel() {
        eligible = false;
        reason = "手势已取消";
    }

    String reason() { return reason; }

    public boolean finish(float x, float y, long time) {
        move(x, y);
        if (!eligible) return false;
        eligible = false;
        if (time < start) {
            reason = "触摸时间异常";
        } else if (time - start >= longPressTimeout) {
            reason = "达到长按时间";
        } else if (maxDistance > pathSlop) {
            reason = "中途偏移过大";
        } else if (Math.hypot(x - this.x, y - this.y) > releaseSlop) {
            reason = "松手偏移过大";
        }
        return reason == null;
    }
}
