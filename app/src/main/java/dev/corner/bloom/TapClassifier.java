package dev.corner.bloom;

/** Classifies a tap from its travel, release position and duration. */
public final class TapClassifier {
    private static final double FOLD_PEAK_SQUARED = .5625;
    private static final double FOLD_RETURN_SQUARED = .1225;

    private final float pathSlop;
    private final float lateralSlop;
    private final float upwardSlop;
    private final float downwardSlop;
    private final float downwardPathSlop;
    private final long longPressTimeout;
    private float x, y;
    private double peakReleaseScore, releaseScore;
    private long start;
    private boolean eligible;
    private boolean outsidePath;
    private String reason;

    public TapClassifier(float density, float touchSlop, long longPressTimeout) {
        pathSlop = TapReplayPolicy.pathSlopPx(density, touchSlop);
        lateralSlop = TapReplayPolicy.lateralSlopPx(density, touchSlop);
        upwardSlop = TapReplayPolicy.upwardSlopPx(density, touchSlop);
        downwardSlop = TapReplayPolicy.downwardSlopPx(density, touchSlop);
        downwardPathSlop = downwardSlop + pathSlop - lateralSlop;
        this.longPressTimeout = longPressTimeout;
    }

    public void begin(float x, float y, long time) {
        this.x = x;
        this.y = y;
        start = time;
        peakReleaseScore = 0;
        releaseScore = 0;
        outsidePath = false;
        eligible = true;
        reason = null;
    }

    public float downX() { return x; }

    public float downY() { return y; }

    public void move(float x, float y) {
        if (!eligible) return;
        float horizontal = x - this.x;
        float upward = this.y - y;
        if (upward >= Math.abs(horizontal) * .7f && Math.hypot(horizontal, upward) > upwardSlop) {
            eligible = false;
            reason = "向上移动超过轻点容差";
            return;
        }

        releaseScore = ellipseScore(horizontal, upward, lateralSlop, upward >= 0 ? upwardSlop : downwardSlop);
        peakReleaseScore = Math.max(peakReleaseScore, releaseScore);
        double pathScore = ellipseScore(horizontal, upward, pathSlop, upward >= 0 ? upwardSlop : downwardPathSlop);
        // Returning near DOWN after a sizable excursion is a folded swipe, even if UP drifts again.
        if (!(pathScore <= 1) || (peakReleaseScore > FOLD_PEAK_SQUARED
                && releaseScore < FOLD_RETURN_SQUARED * peakReleaseScore)) {
            outsidePath = true;
        }
    }

    private static double ellipseScore(float x, float y, float horizontalSlop, float verticalSlop) {
        double horizontal = x / (double) horizontalSlop;
        double vertical = y / (double) verticalSlop;
        return horizontal * horizontal + vertical * vertical;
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
        } else if (outsidePath) {
            reason = "中途偏移过大";
        } else if (releaseScore > 1) {
            reason = "松手偏移过大";
        }
        return reason == null;
    }
}
