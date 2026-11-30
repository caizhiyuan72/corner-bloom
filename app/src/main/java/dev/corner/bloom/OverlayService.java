package dev.corner.bloom;

import android.app.*;
import android.content.*;
import android.content.res.Configuration;
import android.graphics.*;
import android.os.*;
import android.provider.Settings;
import android.util.DisplayMetrics;
import android.view.*;
import android.widget.Toast;
import java.util.*;
import java.util.concurrent.*;

public final class OverlayService extends Service {
    static final String STOP="dev.corner.bloom.STOP";
    static final String RESTORE="dev.corner.bloom.RESTORE",CHECK="dev.corner.bloom.CHECK";
    static volatile boolean running;
    static volatile String statusHint="角落手势未开启";
    private static boolean positionEditing;
    private static Runnable editorChanged;
    static void positionEditorVisible(boolean visible){
        positionEditing=visible;if(editorChanged!=null)editorChanged.run();
    }
    private WindowManager wm;
    private WindowManager windowWm;
    private WindowManager.LayoutParams params;
    private BloomView view;
    private Prefs prefs;
    private boolean added,handleAdded;
    private CornerHandleView handle;
    private WindowManager.LayoutParams handleParams;
    private TapClassifier tapClassifier;
    private DeleteHold deleteHold;
    private boolean replaying;
    private boolean touching,screenOff,destroying,restoring,windowBroken;
    private String windowError="";
    private Notification.Builder notification;
    private String notifiedHint;
    private final OverlayRecovery recovery=new OverlayRecovery();
    private final KeyboardVisibility keyboard=new KeyboardVisibility();
    private final Runnable healthCheck=()->checkWindows();
    private final Runnable keyboardRestoreCheck=()->syncKeyboardState();
    private int replayGeneration;
    private long replayStartedAt;
    private Choreographer.FrameCallback replayFrame;
    private Runnable replayTask;
    private Runnable replayTimeout;
    private TapJournal.Sample sample;
    private int screenW,screenH;
    private RectF trigger;
    private List<AppEntry> all=new ArrayList<>();
    private BroadcastReceiver packageReceiver;
    private boolean appsPending;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final ExecutorService loader=Executors.newSingleThreadExecutor();
    private int generation;
    private final android.content.SharedPreferences.OnSharedPreferenceChangeListener changes=(sp,key)->{
        if("tap_diagnostics".equals(key)){
            if(!prefs.get(key,false))sample=null;
            return;
        }
        if("hide_recents".equals(key)||"start_on_boot".equals(key)||"boot_failed".equals(key)||"overlay_enabled".equals(key))return;
        if(view==null)return;
        if("accessibility_overlay".equals(key)){
            resetInteraction();recovery.request(true);scheduleHealth(0);return;
        }
        if(deleteHold!=null)deleteHold.cancel();
        cancelTapReplay();
        touching=false;view.reset();
        List<AppEntry> favorites=applyFavorites();
        if("apps".equals(key)&&favorites.size()<prefs.selected().size())loadApps();
        measure();
        keyboard.update(keyboardFirst(),keyboard.isImeVisible(),keyboard.imeHeight(),false,SystemClock.uptimeMillis());
        scheduleKeyboardRestore();
        layoutWindows();showExpanded(false);
        recovery.request(false);scheduleHealth(0);
    };
    private final BroadcastReceiver screen=new BroadcastReceiver(){
        @Override public void onReceive(Context c,Intent i){
            screenOff=Intent.ACTION_SCREEN_OFF.equals(i.getAction());
            if(view==null)return;
            if(screenOff){keyboard.reset();main.removeCallbacks(keyboardRestoreCheck);}
            resetInteraction();
            recovery.request(false);checkWindows();
            // Some keyguards update after USER_PRESENT, or never send it at all.
            if(!screenOff)scheduleHealth(250);
        }
    };
    @Override public void onCreate(){
        super.onCreate();prefs=new Prefs(this);prefs.migrateInputV3();prefs.recoverTapMode();wm=(WindowManager)getSystemService(WINDOW_SERVICE);
        windowWm=wm;
        editorChanged=()->main.post(this::checkWindows);
        screenOff=!((PowerManager)getSystemService(POWER_SERVICE)).isInteractive();
        float touchSlop=ViewConfiguration.get(this).getScaledTouchSlop();
        long longPressTimeout=ViewConfiguration.getLongPressTimeout();
        tapClassifier=new TapClassifier(dp(1),touchSlop,longPressTimeout);
        deleteHold=new DeleteHold((action,delay)->main.postDelayed(action,delay),
                longPressTimeout,80,Math.max(dp(8),touchSlop));
        TapAccessibilityService.setStateListener(()->main.post(()->{
            if(view==null)return;
            deleteHold.cancel();
            touching=false;cancelTapReplay();view.reset();showExpanded(false);layoutWindows();
            recovery.request(accessibilityOverlay());scheduleHealth(0);
        }));
        NotificationManager nm=(NotificationManager)getSystemService(NOTIFICATION_SERVICE);
        NotificationChannel channel=new NotificationChannel("gesture","角落手势",NotificationManager.IMPORTANCE_LOW);
        channel.setDescription("显示角落入口的运行状态，随时可以停止");channel.setShowBadge(false);nm.createNotificationChannel(channel);
        PendingIntent settings=PendingIntent.getActivity(this,1,new Intent(this,MainActivity.class),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        PendingIntent stop=PendingIntent.getService(this,2,new Intent(this,OverlayService.class).setAction(STOP),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        PendingIntent restore=PendingIntent.getService(this,3,new Intent(this,OverlayService.class).setAction(RESTORE),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        notification=new Notification.Builder(this,"gesture").setSmallIcon(dev.corner.bloom.R.drawable.ic_bloom)
                .setContentTitle("角落绽放").setContentText("正在恢复角落入口…").setOnlyAlertOnce(true)
                .setContentIntent(settings).setOngoing(true)
                .addAction(new Notification.Action.Builder(null,"恢复入口",restore).build())
                .addAction(new Notification.Action.Builder(null,"停止",stop).build());
        startForeground(7,notification.build());
        IntentFilter filter=new IntentFilter();filter.addAction(Intent.ACTION_SCREEN_OFF);filter.addAction(Intent.ACTION_SCREEN_ON);filter.addAction(Intent.ACTION_USER_PRESENT);
        if(Build.VERSION.SDK_INT>=33)registerReceiver(screen,filter,Context.RECEIVER_NOT_EXPORTED);else registerReceiver(screen,filter);
        packageReceiver=AppEntry.watchPackages(this,()->{if(view!=null)loadApps();});
        getSharedPreferences("bloom",MODE_PRIVATE).registerOnSharedPreferenceChangeListener(changes);
    }
    @Override public int onStartCommand(Intent intent,int flags,int startId){
        String action=intent==null?null:intent.getAction();
        if(STOP.equals(action)){
            prefs.set("overlay_enabled",false);running=false;statusHint="角落手势已关闭";
            stopSelf();return START_NOT_STICKY;
        }
        if((intent==null||CHECK.equals(action))&&!prefs.get("overlay_enabled",false)){
            running=false;stopSelf();return START_NOT_STICKY;
        }
        if(!accessibilityOverlay()&&!Settings.canDrawOverlays(this)){
            running=false;statusHint="悬浮窗权限已关闭，请重新授权";stopSelf();return START_NOT_STICKY;
        }
        prefs.set("overlay_enabled",true);running=true;
        screenOff=!((PowerManager)getSystemService(POWER_SERVICE)).isInteractive();
        if(view==null){
            view=new BloomView(this,prefs,true,new BloomView.Host(){
                public void expand(){showExpanded(true);}
                public void collapse(){showExpanded(false);syncKeyboardState();}
                public void launch(AppEntry app){
                    view.reset();showExpanded(false);syncKeyboardState();
                    Intent launch=new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
                            .setComponent(app.component).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED);
                    try{startActivity(launch);}catch(RuntimeException e){Toast.makeText(OverlayService.this,"暂时无法打开，请重新选择这个应用",Toast.LENGTH_SHORT).show();}
                }
            });
            // Only the permanent corner handle owns the original gesture. While the
            // launcher is visible, consume independent background taps in this canvas.
            view.setOnTouchListener((v,event)->true);
            if(Build.VERSION.SDK_INT>=30)view.setOnApplyWindowInsetsListener((v,insets)->{
                readKeyboardInsets(insets);return insets;
            });
            measure();
            params=new WindowManager.LayoutParams(1,1,WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE|WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM
                            |WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL|WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                    PixelFormat.TRANSLUCENT);
            // Combined with NOT_FOCUSABLE, ALT_FOCUSABLE_IM layers this window BELOW
            // the input method. Keyboard keys own touches even inside the handle bounds.
            params.softInputMode=WindowManager.LayoutParams.SOFT_INPUT_ADJUST_NOTHING;
            params.windowAnimations=0;
            params.gravity=Gravity.TOP|Gravity.LEFT;params.setTitle("角落绽放动画画布");
            if(Build.VERSION.SDK_INT>=28)params.layoutInDisplayCutoutMode=WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            if(Build.VERSION.SDK_INT>=30)params.setFitInsetsTypes(0);
            params.x=0;params.y=0;params.width=screenW;params.height=screenH;params.alpha=0;
            handle=new CornerHandleView(this,prefs);
            handle.setOnTouchListener((v,event)->{
                boolean consumed=forwardHandleTouch(event);
                int actionMasked=event.getActionMasked();
                if(actionMasked==MotionEvent.ACTION_UP||actionMasked==MotionEvent.ACTION_CANCEL)syncKeyboardState();
                return consumed;
            });
            handleParams=new WindowManager.LayoutParams((int)trigger.width(),(int)trigger.height(),
                    WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM
                            |WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL|WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                    PixelFormat.TRANSLUCENT);
            handleParams.gravity=Gravity.TOP|Gravity.LEFT;handleParams.windowAnimations=0;
            handleParams.x=(int)trigger.left;handleParams.y=(int)trigger.top;
            handleParams.softInputMode=WindowManager.LayoutParams.SOFT_INPUT_ADJUST_NOTHING;
            handleParams.setTitle("角落绽放固定手势入口");
            if(Build.VERSION.SDK_INT>=28)handleParams.layoutInDisplayCutoutMode=WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            if(Build.VERSION.SDK_INT>=30)handleParams.setFitInsetsTypes(0);
            loadApps();
        }else if(RESTORE.equals(action))loadApps();
        recovery.request(RESTORE.equals(action));checkWindows();
        return START_STICKY;
    }
    private final OverlayRecovery.Host recoveryHost=new OverlayRecovery.Host(){
        public boolean permitted(){return accessibilityOverlay()||Settings.canDrawOverlays(OverlayService.this);}
        public boolean unlocked(){
            return !screenOff&&((PowerManager)getSystemService(POWER_SERVICE)).isInteractive()
                    &&!((KeyguardManager)getSystemService(KEYGUARD_SERVICE)).isKeyguardLocked();
        }
        public boolean busy(){
            return added&&view.isAttachedToWindow()
                    &&(replaying||(handleAdded&&handle.isAttachedToWindow()&&(touching||view.interactionActive())));
        }
        public boolean healthy(){
            return !windowBroken&&params.type==windowType()
                    &&(!accessibilityOverlay()||windowWm==TapAccessibilityService.overlayWindowManager())
                    &&added&&handleAdded&&view.isAttachedToWindow()&&handle.isAttachedToWindow()
                    &&view.getVisibility()==View.VISIBLE&&handle.getVisibility()==View.VISIBLE
                    &&handle.getAlpha()==1f&&params.alpha==0f&&keyboardHandleMatches();
        }
        public void hide(){
            if(view.getVisibility()==View.VISIBLE||handle.getVisibility()==View.VISIBLE)resetInteraction();
            view.setVisibility(View.GONE);handle.setVisibility(View.GONE);
        }
        public boolean restore(boolean reattach){return restoreWindows(reattach);}
    };
    private boolean accessibilityOverlay(){return prefs.get("accessibility_overlay",false);}
    private int windowType(){return accessibilityOverlay()?WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY:
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY;}
    private void scheduleHealth(long delay){
        main.removeCallbacks(healthCheck);
        if(!destroying)main.postDelayed(healthCheck,delay);
    }
    private void checkWindows(){
        if(destroying||view==null||!running)return;
        if(!prefs.get("overlay_enabled",false)){
            running=false;statusHint="角落手势已关闭";stopSelf();return;
        }
        if(positionEditing){
            resetInteraction();removeWindows();publishHint("正在应用内调整位置与排列");return;
        }
        if(accessibilityOverlay()&&TapAccessibilityService.overlayWindowManager()==null){
            // A disconnected token cannot own windows. Pause instead of silently
            // falling back to a normal overlay and its system notification.
            resetInteraction();removeWindows();
            publishHint("无障碍入口暂停，请开启「角落绽放 · 点击穿透」服务");
            if(!screenOff&&((PowerManager)getSystemService(POWER_SERVICE)).isInteractive())scheduleHealth(5000);
            return;
        }
        if(recoveryHost.unlocked())pollKeyboardInsets();
        OverlayRecovery.State state=recovery.check(SystemClock.uptimeMillis(),recoveryHost);
        if(state==OverlayRecovery.State.PERMISSION){
            statusHint="悬浮窗权限已关闭，请重新授权";running=false;
            resetInteraction();removeWindows();stopSelf();return;
        }
        String hint=state==OverlayRecovery.State.HIDDEN?"锁屏或息屏中，解锁后恢复入口":
                state==OverlayRecovery.State.RETRY?"入口异常，正在重试恢复":
                state==OverlayRecovery.State.FAILED?"入口恢复失败，请点恢复入口重试（"+windowError+"）":
                state==OverlayRecovery.State.BUSY?"正在处理手势，结束后检查入口状态":
                keyboardOwnsHandle()?"服务运行 · 键盘输入中，收起键盘后恢复入口":
                "服务运行 · "+(accessibilityOverlay()?"无障碍入口":"入口")+"已挂载"+(prefs.get("guide",true)?"":" · 亮条已隐藏");
        publishHint(hint);
        // No wake lock/alarm: checks pause while the display sleeps. Healthy windows
        // are never re-added periodically just to compete with another overlay.
        if(!screenOff&&((PowerManager)getSystemService(POWER_SERVICE)).isInteractive()){
            long delay=state==OverlayRecovery.State.RETRY||keyboardOwnsHandle()?1000:
                    state==OverlayRecovery.State.HIDDEN||state==OverlayRecovery.State.BUSY?2000:5000;
            scheduleHealth(delay);
        }
    }
    private void publishHint(String hint){
        statusHint=hint;
        if(!hint.equals(notifiedHint)){
            notifiedHint=hint;
            ((NotificationManager)getSystemService(NOTIFICATION_SERVICE)).notify(7,notification.setContentText(hint).build());
        }
    }
    private void resetInteraction(){
        touching=false;
        if(deleteHold!=null)deleteHold.cancel();
        cancelTapReplay();view.reset();showExpanded(false);
    }
    private boolean restoreWindows(boolean reattach){
        restoring=true;
        try{
            resetInteraction();
            WindowManager target=accessibilityOverlay()?TapAccessibilityService.overlayWindowManager():wm;
            if(target==null)return false;
            int type=windowType();
            if(reattach||windowWm!=target||params.type!=type||windowBroken||!added||!handleAdded||!view.isAttachedToWindow()||!handle.isAttachedToWindow()){
                removeWindows();
                windowWm=target;
                // WindowManager fills the default token for this connected service.
                // Drop tokens written by a previous mode/service connection.
                params.type=type;handleParams.type=type;params.token=null;handleParams.token=null;
                // Keep canvas below its input handle; neither window moves on a gesture.
                windowWm.addView(view,params);added=true;
                windowWm.addView(handle,handleParams);handleAdded=true;
                if(Build.VERSION.SDK_INT>=30){
                    keyboard.reset();
                    pollKeyboardInsets();
                    view.requestApplyInsets();
                }
            }
            measure();
            view.setVisibility(View.VISIBLE);handle.setVisibility(View.VISIBLE);handle.setAlpha(1f);
            if(!layoutWindows())return false;
            windowBroken=false;windowError="";prefs.set("boot_failed",false);
            return true;
        }catch(RuntimeException e){
            recordWindowFailure(e);removeWindows();return false;
        }finally{restoring=false;}
    }
    private void removeWindows(){
        if(handle!=null&&(handleAdded||handle.isAttachedToWindow()))try{windowWm.removeViewImmediate(handle);}catch(RuntimeException ignored){}
        if(view!=null&&(added||view.isAttachedToWindow()))try{windowWm.removeViewImmediate(view);}catch(RuntimeException ignored){}
        handleAdded=false;added=false;
    }
    private void recordWindowFailure(RuntimeException error){
        windowBroken=true;windowError=error.getClass().getSimpleName();
        statusHint="入口窗口异常，正在恢复";
        android.util.Log.w("CornerBloom","Overlay window operation failed",error);
        if(!restoring)scheduleHealth(250);
    }
    private void loadApps(){
        final int request=++generation;
        loader.execute(()->{
            List<AppEntry> loaded=AppEntry.load(this);
            main.post(()->{
                if(request!=generation||view==null)return;
                all=loaded;
                appsPending=true;
                // The current gesture must keep the same app order until release.
                if(!touching&&!view.interactionActive())applyFavorites();
            });
        });
    }
    private List<AppEntry> applyFavorites(){
        List<AppEntry> favorites=AppEntry.favorites(all,prefs);
        view.setApps(favorites);
        appsPending=false;
        return favorites;
    }
    private float dp(float n){return n*getResources().getDisplayMetrics().density;}
    private boolean tapThroughReady(){return prefs.get("tap_through",false)&&TapAccessibilityService.available();}
    private void finishSample(String result){
        if(sample==null)return;
        if(prefs.get("tap_diagnostics",false)){
            if(replaying)sample.replayFinished(SystemClock.uptimeMillis()-replayStartedAt);
            TapJournal.get(this).save(sample,result);
        }
        sample=null;
    }
    private boolean forwardHandleTouch(MotionEvent event){
        if(event.getActionMasked()==MotionEvent.ACTION_DOWN&&!touching&&keyboardOwnsHandle())return true;
        if(replaying){
            if(sample!=null&&event.getActionMasked()==MotionEvent.ACTION_DOWN)sample.entryDownDuringReplay();
            return true;
        }
        int action=event.getActionMasked();float x=event.getRawX(),y=event.getRawY();
        if(action==MotionEvent.ACTION_DOWN){
            if(appsPending&&!view.interactionActive())applyFavorites();
            touching=true;
        }else if(action==MotionEvent.ACTION_UP||action==MotionEvent.ACTION_CANCEL)touching=false;
        if(action==MotionEvent.ACTION_DOWN){
            finishSample("新触摸开始前未收到松手");
            if(prefs.get("tap_diagnostics",false)){
                sample=new TapJournal.Sample(x,y,event.getEventTime(),screenW,screenH,dp(1),
                        ViewConfiguration.get(this).getScaledTouchSlop(),ViewConfiguration.getLongPressTimeout());
            }
        }
        if(sample!=null){
            for(int h=0;h<event.getHistorySize();h++)
                sample.travel(x+event.getHistoricalX(h)-event.getX(),y+event.getHistoricalY(h)-event.getY());
            sample.point(x,y,event.getEventTime());
        }
        if(action==MotionEvent.ACTION_CANCEL)finishSample("系统取消原始触摸");
        if(action==MotionEvent.ACTION_POINTER_DOWN)finishSample("多指触摸");
        if(action==MotionEvent.ACTION_DOWN){
            DeleteHold.Source source=deleteSource(x,y);
            if(sample!=null&&prefs.get("hold_delete",false))
                sample.deleteState(source!=null?"删除键已就绪":TapAccessibilityService.lastDeleteHint());
            deleteHold.down(x,y,source);
        }else if(action==MotionEvent.ACTION_MOVE){
            for(int h=0;h<event.getHistorySize();h++)
                deleteHold.move(x+event.getHistoricalX(h)-event.getX(),y+event.getHistoricalY(h)-event.getY());
            deleteHold.move(x,y);
        }else if(action==MotionEvent.ACTION_POINTER_DOWN||action==MotionEvent.ACTION_CANCEL)deleteHold.cancel();
        boolean deleted=deleteHold.claimed();
        DeleteHold.Source pendingDelete=action==MotionEvent.ACTION_UP?deleteHold.pendingSource():null;
        if(action==MotionEvent.ACTION_UP||action==MotionEvent.ACTION_CANCEL)deleted=deleteHold.release();
        if(deleted&&(action==MotionEvent.ACTION_UP||action==MotionEvent.ACTION_CANCEL)){
            if(sample!=null)sample.deleteState(TapAccessibilityService.lastDeleteHint());
            finishSample("长按删除已接管");
            TapAccessibilityService.deleteStatus("已停止发送删除键");
        }
        if(deleted){tapClassifier.cancel();view.cancelGesture();return true;}
        if(action==MotionEvent.ACTION_DOWN)tapClassifier.begin(x,y,event.getEventTime());
        else if(action==MotionEvent.ACTION_MOVE){
            // Include coalesced samples, including a swipe which returned to its start.
            for(int h=0;h<event.getHistorySize();h++)
                tapClassifier.move(x+event.getHistoricalX(h)-event.getX(),y+event.getHistoricalY(h)-event.getY());
            tapClassifier.move(x,y);
        }else if(action==MotionEvent.ACTION_CANCEL||action==MotionEvent.ACTION_POINTER_DOWN)tapClassifier.cancel();
        boolean gestureActive=view.gestureActive();
        boolean tap=action==MotionEvent.ACTION_UP&&tapClassifier.finish(x,y,event.getEventTime())&&!gestureActive;
        boolean consumed=view.onTouchEvent(event);
        if(view.gestureActive())deleteHold.cancel();
        if(tap&&tapThroughReady()){
            if(keyboardOwnsHandle()||(pendingDelete!=null&&!editorStillValid(pendingDelete))){
                finishSample("轻点已取消：键盘或输入框已变化");
            }else{
                // Anchor on DOWN (clamped away from dead 0..edge pixels) so release thumb roll
                // cannot move the target off edge buttons or into system edge guards.
                float targetX=TapReplayPolicy.clampCoordinate(tapClassifier.downX(),screenW);
                float targetY=TapReplayPolicy.clampCoordinate(tapClassifier.downY(),screenH);
                replayTap(targetX,targetY);
            }
        }else if(action==MotionEvent.ACTION_UP){
            if(gestureActive)finishSample("上滑展开");
            else if(!tap)finishSample(tapClassifier.reason());
            else finishSample(prefs.get("tap_through",false)?"无障碍服务未就绪":"轻点穿透已关闭");
        }
        return consumed;
    }
    private boolean editorStillValid(DeleteHold.Source source){
        try{return source.valid();}catch(RuntimeException e){return false;}
    }
    private DeleteHold.Source deleteSource(float x,float y){
        if(!deletePositionReady(x,y))return null;
        DeleteHold.Source editor=TapAccessibilityService.captureDelete();
        if(editor==null)return null;
        return new DeleteHold.Source(){
            public boolean valid(){return deletePositionReady(x,y)&&editor.valid();}
            public boolean erase(){return editor.erase();}
        };
    }
    private boolean deletePositionReady(float x,float y){
        if(Build.VERSION.SDK_INT<33||!prefs.get("hold_delete",false)||!tapThroughReady())return false;
        if(prefs.get("delete_w",0)!=screenW||prefs.get("delete_h",0)!=screenH){TapAccessibilityService.deleteStatus("请重新标记删除键");return false;}
        if(!insideDeleteMark(x,y)){
            TapAccessibilityService.deleteStatus("当前按下位置不在删除键标记范围");return false;
        }
        try{
            WindowMetrics metrics=windowWm.getCurrentWindowMetrics();
            WindowInsets insets=metrics.getWindowInsets();
            if(!insets.isVisible(WindowInsets.Type.ime())){TapAccessibilityService.deleteStatus("未检测到键盘");return false;}
            int keyboardHeight=insets.getInsets(WindowInsets.Type.ime()).bottom;
            boolean matches=keyboardHeight>0&&Math.abs(keyboardHeight-prefs.get("delete_ime_h",0))<=dp(24)
                    &&y>=metrics.getBounds().bottom-keyboardHeight;
            if(!matches)TapAccessibilityService.deleteStatus("键盘布局变化，请重新标记");
            return matches;
        }catch(RuntimeException e){TapAccessibilityService.deleteStatus("暂时无法检测键盘");return false;}
    }
    private boolean insideDeleteMark(float x,float y){
        return Math.abs(x-prefs.get("delete_x",-1000))<=dp(36)&&Math.abs(y-prefs.get("delete_y",-1000))<=dp(24);
    }
    private void replayTap(float x,float y){
        if(!handleAdded||!handle.isAttachedToWindow()||replaying){finishSample("入口不可用");return;}
        replaying=true;replayStartedAt=SystemClock.uptimeMillis();
        final int request=++replayGeneration;
        replayTimeout=()->finishReplay(request,"等待入口让出触摸超时");
        main.postDelayed(replayTimeout,TapReplayPolicy.DETACH_TIMEOUT_MS);
        // Detach immediately after onTouch returns rather than burning a full VSync frame first.
        replayTask=()->{
            replayTask=null;
            if(request!=replayGeneration||!replaying)return;
            try{
                windowWm.removeViewImmediate(handle);handleAdded=false;
                long detachedAt=SystemClock.uptimeMillis();
                awaitReplayFrames(request,x,y,detachedAt,TapReplayPolicy.SETTLE_FRAMES);
            }catch(RuntimeException e){
                finishReplay(request,"入口窗口未能让出触摸");recordWindowFailure(e);
            }
        };
        main.post(replayTask);
    }
    private void awaitReplayFrames(int request,float x,float y,long detachedAt,int remainingFrames){
        if(request!=replayGeneration||!replaying)return;
        if(remainingFrames>0){
            replayFrame=frameTimeNanos->{
                replayFrame=null;
                awaitReplayFrames(request,x,y,detachedAt,remainingFrames-1);
            };
            Choreographer.getInstance().postFrameCallback(replayFrame);
            return;
        }
        long wait=TapReplayPolicy.settleRemainingMs(SystemClock.uptimeMillis()-detachedAt);
        if(wait>0){
            replayTask=()->{replayTask=null;dispatchReplay(request,x,y,0);};
            main.postDelayed(replayTask,wait);
        }else dispatchReplay(request,x,y,0);
    }
    private void dispatchReplay(int request,float x,float y,int attempt){
        if(request!=replayGeneration||!replaying)return;
        long elapsed=SystemClock.uptimeMillis()-replayStartedAt;
        if(elapsed>=TapReplayPolicy.DETACH_TIMEOUT_MS){finishReplay(request,"等待入口让出触摸超时");return;}
        if(handle.isAttachedToWindow()){finishReplay(request,"入口窗口未能让出触摸");return;}
        if(!running||!prefs.get("overlay_enabled",false)||!recoveryHost.unlocked()||positionEditing||!recoveryHost.permitted()){
            finishReplay(request,"入口或服务状态发生变化");return;
        }
        if(keyboardOwnsHandle()){finishReplay(request,"键盘优先：已取消补点");return;}
        if(!tapThroughReady()){finishReplay(request,"派发前服务不可用");return;}
        try{
            boolean accepted=TapAccessibilityService.tap(x,y,TapReplayPolicy.TAP_DURATION_MS,result->finishReplay(request,result));
            if(accepted){
                if(sample!=null)sample.replayDispatching(elapsed,TapReplayPolicy.TAP_DURATION_MS);
                main.removeCallbacks(replayTimeout);
                replayTimeout=()->finishReplay(request,"等待系统补点回调超时");
                main.postDelayed(replayTimeout,TapReplayPolicy.TAP_DURATION_MS+TapReplayPolicy.CALLBACK_TIMEOUT_MS);
                return;
            }
        }catch(RuntimeException e){finishReplay(request,"派发补点异常");return;}
        // Retry ONLY when Android explicitly returned false (never accepted).
        // Accepted, cancelled or timed-out gestures are never replayed twice.
        long retryDelay=TapReplayPolicy.retryDelayMs(attempt);
        if(retryDelay>=0&&elapsed+retryDelay<TapReplayPolicy.DETACH_TIMEOUT_MS){
            replayTask=()->{replayTask=null;dispatchReplay(request,x,y,attempt+1);};
            main.postDelayed(replayTask,retryDelay);
        }else finishReplay(request,"系统拒绝补点");
    }
    private void finishReplay(int request,String result){
        if(request!=replayGeneration||!replaying)return;
        finishSample(result);
        clearReplayCallbacks();
        if(!running||!prefs.get("overlay_enabled",false)||!recoveryHost.unlocked()||positionEditing||!recoveryHost.permitted()
                ||(accessibilityOverlay()&&windowWm!=TapAccessibilityService.overlayWindowManager())){
            cancelTapReplay();checkWindows();return;
        }
        if(handle.isAttachedToWindow()){cancelTapReplay();handleAdded=true;syncKeyboardState();return;}
        // Give the target app one frame to consume the injected ACTION_UP before remounting handle.
        if("系统已完成补点手势".equals(result)&&TapReplayPolicy.REATTACH_GRACE_FRAMES>0){
            replayTimeout=()->completeReplayReattach(request);
            main.postDelayed(replayTimeout,TapReplayPolicy.REATTACH_FALLBACK_MS);
            awaitReattachFrames(request,TapReplayPolicy.REATTACH_GRACE_FRAMES);
            return;
        }
        completeReplayReattach(request);
    }
    private void awaitReattachFrames(int request,int remainingFrames){
        if(request!=replayGeneration||!replaying)return;
        if(remainingFrames>0){
            replayFrame=frameTimeNanos->{
                replayFrame=null;
                awaitReattachFrames(request,remainingFrames-1);
            };
            Choreographer.getInstance().postFrameCallback(replayFrame);
            return;
        }
        completeReplayReattach(request);
    }
    private void completeReplayReattach(int request){
        if(request!=replayGeneration||!replaying)return;
        cancelTapReplay();
        if(!running||!prefs.get("overlay_enabled",false)||!recoveryHost.unlocked()||positionEditing||!recoveryHost.permitted()
                ||(accessibilityOverlay()&&windowWm!=TapAccessibilityService.overlayWindowManager())){
            checkWindows();return;
        }
        if(handle.isAttachedToWindow()){handleAdded=true;syncKeyboardState();return;}
        keyboard.update(keyboardFirst(),keyboard.isImeVisible(),keyboard.imeHeight(),false,SystemClock.uptimeMillis());
        scheduleKeyboardRestore();
        configureHandle();
        try{
            windowWm.addView(handle,handleParams);handleAdded=true;
            updateHandleExclusion();
        }catch(RuntimeException e){recordWindowFailure(e);}
    }
    private void clearReplayCallbacks(){
        if(replayFrame!=null){Choreographer.getInstance().removeFrameCallback(replayFrame);replayFrame=null;}
        if(replayTask!=null){main.removeCallbacks(replayTask);replayTask=null;}
        if(replayTimeout!=null){main.removeCallbacks(replayTimeout);replayTimeout=null;}
    }
    private void cancelTapReplay(){
        finishSample("入口或服务状态发生变化");
        replayGeneration++;replaying=false;clearReplayCallbacks();
        if(tapClassifier!=null)tapClassifier.cancel();
    }
    private void measure(){
        DisplayMetrics metrics=new DisplayMetrics();wm.getDefaultDisplay().getRealMetrics(metrics);
        screenW=metrics.widthPixels;screenH=metrics.heightPixels;
        float density=getResources().getDisplayMetrics().density;
        EntryPlacement p=EntryPlacement.resolve(screenW/density,screenH/density,prefs.get("width",16),prefs.get("height",88),
                prefs.get("right",0),prefs.get("bottom",36));
        trigger=new RectF(dp(p.left),dp(p.top),dp(p.right),dp(p.bottom));
        view.overlayBounds(screenW,screenH,trigger);
    }
    private void readKeyboardInsets(WindowInsets insets){
        if(Build.VERSION.SDK_INT<30||insets==null)return;
        int ime=WindowInsets.Type.ime();
        boolean visible=insets.isVisible(ime);
        int height=visible?insets.getInsets(ime).bottom:0;
        applyKeyboardState(visible,height);
    }
    private void pollKeyboardInsets(){
        if(Build.VERSION.SDK_INT<30||windowWm==null)return;
        try{
            WindowInsets insets=windowWm.getCurrentWindowMetrics().getWindowInsets();
            if(insets!=null)readKeyboardInsets(insets);
        }catch(RuntimeException e){android.util.Log.w("CornerBloom","Keyboard bounds unavailable",e);}
    }
    private void applyKeyboardState(boolean visible,int height){
        boolean busy=touching||replaying||(view!=null&&view.interactionActive());
        keyboard.update(keyboardFirst(),visible,height,busy,SystemClock.uptimeMillis());
        scheduleKeyboardRestore();
        syncKeyboardHandle();
    }
    private void scheduleKeyboardRestore(){
        main.removeCallbacks(keyboardRestoreCheck);
        long delay=keyboard.nextRestoreDelayMs(SystemClock.uptimeMillis());
        if(delay>=0&&!destroying)main.postDelayed(keyboardRestoreCheck,delay);
    }
    private void syncKeyboardState(){
        if(destroying||view==null||!running)return;
        applyKeyboardState(keyboard.isImeVisible(),keyboard.imeHeight());
    }
    private int handleWidth(){
        int width=(int)trigger.width();
        return keyboardOverlapsHandle()?Math.min(width,Math.round(dp(16))):width;
    }
    private boolean keyboardOverlapsHandle(){return keyboard.overlaps(trigger.bottom,screenH);}
    private boolean keyboardFirst(){return prefs.get("keyboard_first",false);}
    private boolean keyboardOwnsHandle(){return keyboard.isHidden();}
    private boolean keyboardHandleMatches(){
        boolean owned=keyboardOwnsHandle();
        return handleParams.width==handleWidth()
                &&handleParams.alpha==(owned?0f:1f)
                &&((handleParams.flags&WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE)!=0)==owned;
    }
    private void syncKeyboardHandle(){
        if(!handleAdded||restoring||destroying||touching||replaying||view.interactionActive()||keyboardHandleMatches())return;
        layoutWindows();
    }
    private void configureHandle(){
        if(!tapThroughReady()||keyboardFirst())handleParams.flags|=WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM;
        else handleParams.flags&=~WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM;
        if(keyboardOwnsHandle()){
            handleParams.alpha=0f;handleParams.flags|=WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE;
        }else{
            handleParams.alpha=1f;handleParams.flags&=~WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE;
        }
        handleParams.width=handleWidth();
        handleParams.height=(int)trigger.height();
        handleParams.x=(int)trigger.left+(int)trigger.width()-handleParams.width;
        handleParams.y=(int)trigger.top;
    }
    private void updateHandleExclusion(){
        handle.invalidate();
        if(Build.VERSION.SDK_INT>=29)handle.setSystemGestureExclusionRects(keyboardOwnsHandle()?Collections.emptyList():
                Collections.singletonList(new Rect(0,0,handleParams.width,handleParams.height)));
    }
    // Called only for configuration/preferences. Gesture callbacks NEVER resize or move
    // either window: the input handle and the rendering surface have independent bounds.
    private boolean layoutWindows(){
        if(view==null||params==null)return false;
        // Above the IME only when replaying taps is actually available and keyboard-first is off.
        if(!tapThroughReady()||keyboardFirst())params.flags|=WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM;
        else params.flags&=~WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM;
        params.x=0;params.y=0;params.width=screenW;params.height=screenH;
        if(handleParams!=null)configureHandle();
        try{
            if(added)windowWm.updateViewLayout(view,params);
            if(handleAdded)windowWm.updateViewLayout(handle,handleParams);
        }catch(RuntimeException e){recordWindowFailure(e);return false;}
        if(handle!=null)updateHandleExclusion();
        return true;
    }
    private void showExpanded(boolean expanded){
        if(view==null||params==null)return;
        // Active launcher is a touchable panel, so it can render at full opacity.
        // Idle canvas is transparent AND non-touchable. Bounds remain unchanged.
        params.alpha=expanded?1f:0f;
        if(expanded)params.flags&=~WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE;
        else params.flags|=WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE;
        if(handle!=null)handle.setAlpha(expanded?0f:1f);
        if(added){try{windowWm.updateViewLayout(view,params);}catch(RuntimeException e){recordWindowFailure(e);}}
    }
    @Override public void onConfigurationChanged(Configuration c){
        super.onConfigurationChanged(c);if(view==null)return;resetInteraction();measure();layoutWindows();
        recovery.request(false);scheduleHealth(0);
    }
    @Override public void onDestroy(){
        finishSample("服务已停止");clearReplayCallbacks();
        destroying=true;
        editorChanged=null;
        if(deleteHold!=null)deleteHold.cancel();
        if(running)statusHint="服务已停止，可点恢复入口重新开启";
        running=false;generation++;replayGeneration++;TapAccessibilityService.setStateListener(null);loader.shutdownNow();main.removeCallbacksAndMessages(null);
        getSharedPreferences("bloom",MODE_PRIVATE).unregisterOnSharedPreferenceChangeListener(changes);
        unregisterReceiver(packageReceiver);
        try{unregisterReceiver(screen);}catch(IllegalArgumentException ignored){}
        if(view!=null)view.reset();removeWindows();
        handleAdded=false;handle=null;added=false;view=null;stopForeground(STOP_FOREGROUND_REMOVE);super.onDestroy();
    }
    @Override public IBinder onBind(Intent i){return null;}
}
