package dev.corner.bloom;

public final class TapReplayPolicyTest {
    private static void check(boolean ok, String message) {
        if (!ok) throw new AssertionError(message);
    }

    public static void main(String[] args) {
        check(TapReplayPolicy.SETTLE_FRAMES == 2, "cross two frames after detaching the handle");
        long minimum = TapReplayPolicy.MIN_DETACH_SETTLE_MS;
        check(minimum == 56 && TapReplayPolicy.settleRemainingMs(0) == minimum, "full delay at detach");
        check(TapReplayPolicy.settleRemainingMs(14) == 42, "144 Hz still needs a minimum delay");
        check(TapReplayPolicy.settleRemainingMs(17) == 39, "120 Hz still needs a minimum delay");
        check(TapReplayPolicy.settleRemainingMs(minimum) == 0, "no delay at the settle boundary");
        check(TapReplayPolicy.settleRemainingMs(Long.MAX_VALUE) == 0, "already settled");
        check(TapReplayPolicy.settleRemainingMs(Long.MIN_VALUE) == minimum, "negative elapsed time cannot overflow");

        int[] retryDelays = {16, 32, 56};
        long lastDispatch = minimum;
        for (int attempt = 0; attempt < retryDelays.length; attempt++) {
            long delay = TapReplayPolicy.retryDelayMs(attempt);
            check(delay == retryDelays[attempt], "incorrect backoff at attempt " + attempt);
            lastDispatch += delay;
        }
        check(TapReplayPolicy.maxRejectionAttempts() == retryDelays.length + 1, "include the initial dispatch");
        check(TapReplayPolicy.retryDelayMs(retryDelays.length) == -1, "stop after exhaustion");
        check(TapReplayPolicy.retryDelayMs(-1) == -1, "invalid negative attempt");
        check(TapReplayPolicy.retryDelayMs(Integer.MAX_VALUE) == -1, "invalid large attempt");
        check(TapReplayPolicy.DETACH_TIMEOUT_MS == 300 && lastDispatch < TapReplayPolicy.DETACH_TIMEOUT_MS,
                "detach watchdog covers ordinary retries");
        check(TapReplayPolicy.CALLBACK_TIMEOUT_MS == 140 && TapReplayPolicy.TAP_DURATION_MS == 48
                && TapReplayPolicy.TAP_DURATION_MS < TapReplayPolicy.CALLBACK_TIMEOUT_MS,
                "callback watchdog covers the accepted stroke");
        check(TapReplayPolicy.REATTACH_GRACE_FRAMES == 1, "wait one frame before restoring the handle");
        check(TapReplayPolicy.REATTACH_FALLBACK_MS == 64, "restore within 64ms if the frame never arrives");

        check(TapReplayPolicy.EDGE_MARGIN_PX == 3, "edge margin is in physical pixels");
        check(TapReplayPolicy.clampCoordinate(-1, 1080) == 3, "clamp near or past the origin");
        check(TapReplayPolicy.clampCoordinate(2, 1080) == 3, "inset pixel 2");
        check(TapReplayPolicy.clampCoordinate(1078, 1080) == 1077, "inset far edge");
        check(TapReplayPolicy.clampCoordinate(1081, 1080) == 1077, "clamp past the far edge");
        check(TapReplayPolicy.clampCoordinate(543.25f, 1080) == 543.25f, "preserve interior pixel coordinates");
        check(TapReplayPolicy.clampCoordinate(0, 5) == 2.5f, "small span uses its midpoint");

        check(TapReplayPolicy.lateralSlopPx(2, 16) == 24, "scale lateral by density");
        check(TapReplayPolicy.upwardSlopPx(2, 16) == 20, "scale upward by density");
        check(TapReplayPolicy.downwardSlopPx(2, 16) == 30, "scale downward by density");
        check(TapReplayPolicy.pathSlopPx(2, 16) == 40, "scale lateral path by density");
        check(TapReplayPolicy.upwardSlopPx(2, 20) == 21, "scaled system slop adds a small allowance");
        check(TapReplayPolicy.upwardSlopPx(2, 80) == 22, "allowance is capped at 1dp");
        System.out.println("PASS: replay settling, bounded rejection, watchdogs, coordinates and slop");
    }
}
