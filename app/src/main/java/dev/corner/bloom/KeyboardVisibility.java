package dev.corner.bloom;

/**
 * Pure state controller for keyboard-aware handle visibility and anti-flicker restoration.
 * Hides immediately when the soft keyboard appears (deferring if a gesture/replay is active)
 * and debounces restoration after the keyboard closes so field/panel switches never flash.
 */
public final class KeyboardVisibility {
    public static final long SHOW_DEBOUNCE_MS = 140;

    private final long showDebounceMs;
    private boolean hidden;
    private boolean imeVisible;
    private int imeHeight;
    private long restoreAtMs = -1;

    public KeyboardVisibility() {
        this(SHOW_DEBOUNCE_MS);
    }

    public KeyboardVisibility(long showDebounceMs) {
        this.showDebounceMs = Math.max(0, showDebounceMs);
    }

    public boolean isHidden() {
        return hidden;
    }

    public boolean isImeVisible() {
        return imeVisible;
    }

    public int imeHeight() {
        return imeHeight;
    }

    public boolean overlaps(float triggerBottom, int screenHeight) {
        return imeHeight > 0 && triggerBottom > screenHeight - imeHeight;
    }

    public void reset() {
        hidden = false;
        imeVisible = false;
        imeHeight = 0;
        restoreAtMs = -1;
    }

    /**
     * Updates IME state and returns true if {@link #isHidden()} changed.
     * In keyboard-first mode, any visible keyboard (docked or floating) hides the handle.
     */
    public boolean update(boolean keyboardFirst, boolean imeVisible, int imeHeight, boolean busy, long nowMs) {
        boolean visibleNow = imeVisible || imeHeight > 0;
        this.imeVisible = visibleNow;
        this.imeHeight = visibleNow ? Math.max(0, imeHeight) : 0;

        if (!keyboardFirst) {
            restoreAtMs = -1;
            if (hidden) {
                hidden = false;
                return true;
            }
            return false;
        }
        if (visibleNow) {
            restoreAtMs = -1;
            if (!hidden && !busy) {
                hidden = true;
                return true;
            }
            return false;
        }
        if (!hidden) {
            restoreAtMs = -1;
            return false;
        }
        if (showDebounceMs == 0) {
            hidden = false;
            restoreAtMs = -1;
            return true;
        }
        if (restoreAtMs < 0) {
            restoreAtMs = nowMs + showDebounceMs;
            return false;
        }
        if (nowMs >= restoreAtMs) {
            hidden = false;
            restoreAtMs = -1;
            return true;
        }
        return false;
    }

    /** Remaining ms until a debounced restore completes, or -1 if none is pending. */
    public long nextRestoreDelayMs(long nowMs) {
        if (!hidden || imeVisible || restoreAtMs < 0) return -1;
        return Math.max(0, restoreAtMs - nowMs);
    }
}
