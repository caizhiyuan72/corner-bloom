package dev.corner.bloom;

public final class TapClassifierTest {
    static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}

    static void rejected(TapClassifier tap, float x, float y, long time, String reason) {
        check(!tap.finish(x,y,time),"accepted gesture expected to be rejected: " + reason);
        check(reason.equals(tap.reason()),"expected " + reason + ", got " + tap.reason());
    }

    public static void main(String[] args){
        TapClassifier t=new TapClassifier(1,8,500);
        t.begin(100,200,1000);check(t.finish(100,200,1080),"short tap rejected");
        check(t.reason()==null,"accepted tap has no failure reason");
        check(!t.finish(100,200,1090),"same tap replayed twice");
        t.begin(100,200,1200);t.move(120,200);check(t.finish(112,200,1350),"path and release boundaries are inclusive");
        check(t.downX()==100&&t.downY()==200,"replay anchor remains the original DOWN");
        t.begin(100,200,1200);t.move(90,205);check(t.finish(90,207,1350),"lateral and downward roll fits the release ellipse");
        t.begin(100,200,1200);t.move(100,221);check(t.finish(100,215,1350),"downward path permits a larger peak than release");
        t.begin(100,200,1400);check(t.finish(100,200,1899),"slower press below system long-press timeout lost");
        t.begin(100,200,1400);check(t.finish(100,190,1450),"upward release boundary is inclusive");
        t.begin(100,200,1400);t.move(100,189);rejected(t,100,200,1500,"向上移动超过轻点容差");
        t.begin(100,200,1500);t.move(110,193);rejected(t,100,200,1550,"向上移动超过轻点容差");
        t.begin(100,200,1550);t.move(110,194);check(t.finish(107,198,1580),"mostly lateral arc rejected as upward");
        t.begin(100,200,1600);t.move(121,200);rejected(t,112,200,1650,"中途偏移过大");
        t.begin(100,200,1600);t.move(110,200);rejected(t,102,200,1650,"中途偏移过大");
        t.begin(100,200,1600);t.move(113,200);t.move(102,200);rejected(t,110,200,1650,"中途偏移过大");
        t.begin(100,200,1650);rejected(t,113,200,1675,"松手偏移过大");
        t.begin(100,200,1650);rejected(t,111,210,1675,"松手偏移过大");
        t.begin(100,200,1650);rejected(t,100,216,1675,"松手偏移过大");
        t.begin(100,200,1675);rejected(t,100,189,1690,"向上移动超过轻点容差");
        t.begin(100,200,1700);rejected(t,100,200,2200,"达到长按时间");
        t.begin(100,200,2300);t.cancel();rejected(t,100,200,2400,"手势已取消");
        t.begin(100,200,2500);check(t.finish(100,200,2550),"next independent tap rejected");
        t.begin(100,200,2700);rejected(t,100,200,2600,"触摸时间异常");

        TapClassifier scaled=new TapClassifier(2,12,500);
        scaled.begin(0,0,0);scaled.move(40,0);check(scaled.finish(24,0,50),"density scales both limits");
        scaled.begin(0,0,0);rejected(scaled,25,0,50,"松手偏移过大");
        TapClassifier system=new TapClassifier(1,20,500);
        system.begin(0,0,0);system.move(21,0);check(system.finish(13,0,50),"system slop adds a bounded allowance");
        system.begin(0,0,0);rejected(system,0,-12,50,"向上移动超过轻点容差");

        TapClassifier extended=new TapClassifier(1,8,800);
        extended.begin(10,20,1000);check(extended.finish(10,20,1799),"system long-press preference ignored");
        extended.begin(10,20,2000);rejected(extended,10,20,2800,"达到长按时间");
        System.out.println("PASS: DOWN anchor, directional path and release, folded swipes and diagnostic reasons");
    }
}
