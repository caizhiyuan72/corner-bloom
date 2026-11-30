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
        t.begin(100,200,1200);t.move(114,200);check(t.finish(108,200,1350),"path and release boundaries are inclusive");
        t.begin(100,200,1400);check(t.finish(100,200,1899),"slower press below system long-press timeout lost");
        t.begin(100,200,1400);t.move(100,191);rejected(t,100,200,1500,"向上移动超过轻点容差");
        t.begin(100,200,1500);t.move(110,193);rejected(t,100,200,1550,"向上移动超过轻点容差");
        t.begin(100,200,1550);t.move(110,194);check(t.finish(100,200,1580),"mostly lateral arc rejected as upward");
        t.begin(100,200,1600);t.move(115,200);rejected(t,100,200,1650,"中途偏移过大");
        t.begin(100,200,1650);rejected(t,109,200,1675,"松手偏移过大");
        t.begin(100,200,1675);rejected(t,100,191,1690,"向上移动超过轻点容差");
        t.begin(100,200,1700);rejected(t,100,200,2200,"达到长按时间");
        t.begin(100,200,2300);t.cancel();rejected(t,100,200,2400,"手势已取消");
        t.begin(100,200,2500);check(t.finish(100,200,2550),"next independent tap rejected");
        t.begin(100,200,2700);rejected(t,100,200,2600,"触摸时间异常");

        TapClassifier scaled=new TapClassifier(2,12,500);
        scaled.begin(0,0,0);scaled.move(28,0);check(scaled.finish(16,0,50),"density scales both limits");
        scaled.begin(0,0,0);rejected(scaled,17,0,50,"松手偏移过大");
        TapClassifier system=new TapClassifier(1,20,500);
        system.begin(0,0,0);system.move(20,0);check(system.finish(20,0,50),"system slop can set both limits");
        system.begin(0,0,0);system.move(21,0);rejected(system,0,0,50,"中途偏移过大");

        TapClassifier extended=new TapClassifier(1,8,800);
        extended.begin(10,20,1000);check(extended.finish(10,20,1799),"system long-press preference ignored");
        extended.begin(10,20,2000);rejected(extended,10,20,2800,"达到长按时间");
        System.out.println("PASS: 1.1.8 tap limits, upward movement, long-press timing and diagnostic reasons");
    }
}
