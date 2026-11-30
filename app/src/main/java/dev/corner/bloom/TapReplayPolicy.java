package dev.corner.bloom;

/** Replay timing and gesture tolerances, independent of the Android framework. */
public final class TapReplayPolicy {
    public static final int SETTLE_FRAMES = 2;
    public static final long MIN_DETACH_SETTLE_MS = 56;
    public static final long TAP_DURATION_MS = 48;
    public static final long DETACH_TIMEOUT_MS = 300;
    public static final long CALLBACK_TIMEOUT_MS = 140;
    public static final int EDGE_MARGIN_PX = 3;
    public static final int REATTACH_GRACE_FRAMES = 1;
    public static final long REATTACH_FALLBACK_MS = 64;

    private static final long[] REJECTION_DELAYS_MS = {16, 32, 56};
    private static final int LATERAL_SLOP_DP = 12;
    private static final int UPWARD_SLOP_DP = 10;
    private static final int DOWNWARD_SLOP_DP = 15;
    private static final int PATH_SLOP_DP = 20;

    private TapReplayPolicy() {}

    /** Extra wait after crossing SETTLE_FRAMES following window removal. */
    public static long settleRemainingMs(long elapsedSinceDetachMs) {
        return Math.max(0, MIN_DETACH_SETTLE_MS - Math.max(0, elapsedSinceDetachMs));
    }

    /** Delay after submission attempt explicitly returned false, numbered from zero. */
    public static long retryDelayMs(int attempt) {
        return attempt >= 0 && attempt < REJECTION_DELAYS_MS.length ? REJECTION_DELAYS_MS[attempt] : -1;
    }

    /** Maximum submissions including the initial attempt. */
    public static int maxRejectionAttempts() {
        return REJECTION_DELAYS_MS.length + 1;
    }

    public static float clampCoordinate(float value, float screenSpan) {
        if (!Float.isFinite(value) || !Float.isFinite(screenSpan) || screenSpan <= 0) {
            throw new IllegalArgumentException("Expected a finite coordinate and positive screen span");
        }
        float margin = Math.min(EDGE_MARGIN_PX, screenSpan / 2);
        return Math.max(margin, Math.min(value, screenSpan - margin));
    }

    public static float lateralSlopPx(float density, float touchSlop) {
        return slopPx(LATERAL_SLOP_DP, density, touchSlop);
    }

    public static float upwardSlopPx(float density, float touchSlop) {
        return slopPx(UPWARD_SLOP_DP, density, touchSlop);
    }

    public static float downwardSlopPx(float density, float touchSlop) {
        return slopPx(DOWNWARD_SLOP_DP, density, touchSlop);
    }

    public static float pathSlopPx(float density, float touchSlop) {
        return slopPx(PATH_SLOP_DP, density, touchSlop);
    }

    private static float slopPx(int baseDp, float density, float touchSlop) {
        if (!Float.isFinite(density) || density <= 0 || !Float.isFinite(touchSlop)) {
            throw new IllegalArgumentException("Expected positive density and finite touch slop");
        }
        float extraDp = Math.min(1, Math.max(0, (touchSlop / density - 8) * .25f));
        return (baseDp + extraDp) * density;
    }
}
