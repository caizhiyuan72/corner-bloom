import dev.corner.bloom.KeyboardVisibility;

public final class KeyboardVisibilityTest {
    static void check(boolean ok, String why) {
        if (!ok) throw new AssertionError(why);
    }

    public static void main(String[] args) {
        KeyboardVisibility kv = new KeyboardVisibility(140);
        check(!kv.isHidden() && !kv.isImeVisible() && kv.imeHeight() == 0, "initial visible state");
        check(!kv.overlaps(2300, 2400), "no overlap when IME hidden");

        // Docked keyboard hides immediately in keyboard-first mode.
        check(kv.update(true, true, 720, false, 100), "immediate hide on docked IME");
        check(kv.isHidden() && kv.isImeVisible() && kv.imeHeight() == 720, "tracks height and hidden state");
        check(kv.overlaps(2300, 2400) && !kv.overlaps(1500, 2400), "overlap check matches handle bottom");

        // Closing keyboard debounces restore so quick field switches do not flash.
        check(!kv.update(true, false, 0, false, 200), "waits debounce on IME close");
        check(kv.isHidden() && kv.nextRestoreDelayMs(200) == 140, "pending restore scheduled");
        check(!kv.update(true, false, 0, false, 280), "still debouncing");
        check(kv.nextRestoreDelayMs(280) == 60, "remaining delay decreases");

        // Floating keyboard reopening (imeVisible=true, imeHeight=0) cancels pending restore.
        check(!kv.update(true, true, 0, false, 300), "floating IME cancels restore without flicker");
        check(kv.isHidden() && kv.isImeVisible() && kv.imeHeight() == 0 && kv.nextRestoreDelayMs(300) == -1, "floating IME keeps hidden");

        // Full close restores after debounce.
        check(!kv.update(true, false, 0, false, 400), "starts fresh debounce");
        check(kv.update(true, false, 0, false, 540), "restores once debounce elapses");
        check(!kv.isHidden() && kv.nextRestoreDelayMs(540) == -1, "restored cleanly");

        // Busy gesture defers hide until release.
        check(!kv.update(true, true, 700, true, 600), "defers hide during active gesture");
        check(!kv.isHidden(), "stays visible while busy");
        check(kv.update(true, true, 700, false, 640), "hides immediately once idle");

        // Turning off keyboard-first immediately restores visibility while keeping imeHeight for narrowing.
        check(kv.update(false, true, 700, false, 700), "disabling keyboard-first restores immediately");
        check(!kv.isHidden() && kv.imeHeight() == 700 && kv.overlaps(2300, 2400), "retains IME height for non-keyboard-first narrowing");

        kv.reset();
        check(!kv.isHidden() && !kv.isImeVisible() && kv.imeHeight() == 0, "reset clears all state");
        System.out.println("PASS: KeyboardVisibility instant hide, floating IME, debounce anti-flicker, busy deferral and narrowing height.");
    }
}
