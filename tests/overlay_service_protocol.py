#!/usr/bin/env python3
"""Run the production service against deterministic window/lifecycle stand-ins.

This checks our lifecycle protocol, not Android rendering, vendor policy or IME behavior.
Requires a JDK (or BLOOM_ECJ_JAR).
"""
import os
from pathlib import Path
import shutil
import subprocess

project = Path(__file__).resolve().parents[1]
work = project / "app/build/overlay-protocol"
shutil.rmtree(work, ignore_errors=True)
sources = {
"android/content/Context.java": """
package android.content;
import android.app.*;import android.os.*;import android.view.*;import android.content.res.*;import android.content.pm.*;import java.util.*;
public class Context {
 public static final int MODE_PRIVATE=0,RECEIVER_NOT_EXPORTED=4;
 public static final String WINDOW_SERVICE="window",POWER_SERVICE="power",KEYGUARD_SERVICE="keyguard",NOTIFICATION_SERVICE="notification";
 public final WindowManager windows=new WindowManager();public final PowerManager power=new PowerManager();
 public final KeyguardManager keyguard=new KeyguardManager();public final NotificationManager notifications=new NotificationManager();
 public final SharedPreferences preferences=new SharedPreferences();
 public final PackageManager packages=new PackageManager();
 private final Map<BroadcastReceiver,IntentFilter> receivers=new HashMap<>();
 public Object getSystemService(String s){if(s.equals(WINDOW_SERVICE))return windows;if(s.equals(POWER_SERVICE))return power;if(s.equals(KEYGUARD_SERVICE))return keyguard;return notifications;}
 public SharedPreferences getSharedPreferences(String s,int m){return preferences;}
 public Resources getResources(){return new Resources();}
 public PackageManager getPackageManager(){return packages;}public String getPackageName(){return "dev.corner.bloom";}
 public void registerReceiver(BroadcastReceiver r,IntentFilter f){receivers.put(r,f);}
 public void registerReceiver(BroadcastReceiver r,IntentFilter f,int flags){registerReceiver(r,f);}
 public void unregisterReceiver(BroadcastReceiver r){receivers.remove(r);}public void startActivity(Intent i){}
 public void sendPackageEvent(String action,boolean replacing){
  for(Map.Entry<BroadcastReceiver,IntentFilter> entry:receivers.entrySet()){
   IntentFilter filter=entry.getValue();
   if(filter.actions.contains(action)&&"package".equals(filter.scheme))entry.getKey().onReceive(this,new Intent(action).setReplacing(replacing));
  }
 }
}
""",
"android/content/SharedPreferences.java": """
package android.content;public class SharedPreferences {
 public interface OnSharedPreferenceChangeListener {void onSharedPreferenceChanged(SharedPreferences p,String key);}
 private OnSharedPreferenceChangeListener listener;
 public void registerOnSharedPreferenceChangeListener(OnSharedPreferenceChangeListener l){listener=l;}
 public void unregisterOnSharedPreferenceChangeListener(OnSharedPreferenceChangeListener l){if(listener==l)listener=null;}
 public void notifyChanged(String key){if(listener!=null)listener.onSharedPreferenceChanged(this,key);}
}
""",
"android/content/Intent.java": """
package android.content;public class Intent {
 public static final String ACTION_SCREEN_OFF="off",ACTION_SCREEN_ON="on",ACTION_USER_PRESENT="present",ACTION_MAIN="main",CATEGORY_LAUNCHER="launcher";
 public static final String ACTION_PACKAGE_ADDED="added",ACTION_PACKAGE_REMOVED="removed",ACTION_PACKAGE_CHANGED="changed",EXTRA_REPLACING="replacing";
 public static final int FLAG_ACTIVITY_NEW_TASK=1,FLAG_ACTIVITY_RESET_TASK_IF_NEEDED=2;private String action;
 private boolean replacing;
 public Intent(){}public Intent(String a){action=a;}public Intent(Context c,Class<?> t){}
 public Intent setAction(String a){action=a;return this;}public String getAction(){return action;}
 public Intent setReplacing(boolean value){replacing=value;return this;}public boolean getBooleanExtra(String key,boolean fallback){return replacing;}
 public Intent addCategory(String s){return this;}public Intent setComponent(Object o){return this;}public Intent addFlags(int flags){return this;}
}
""",
"android/content/IntentFilter.java": """
package android.content;import java.util.*;public class IntentFilter {
 final Set<String> actions=new HashSet<>();String scheme;public void addAction(String s){actions.add(s);}
 public void addDataScheme(String value){scheme=value;}
}
""",
"android/content/ComponentName.java": """
package android.content;public class ComponentName {
 private final String id;public ComponentName(String pkg,String name){id=pkg+"/"+name;}public String flattenToString(){return id;}
}
""",
"android/content/pm/PackageManager.java": """
package android.content.pm;import android.content.*;import java.util.*;
public class PackageManager {
 public List<ResolveInfo> installed=new ArrayList<>();public int queries;
 public List<ResolveInfo> queryIntentActivities(Intent intent,int flags){queries++;return new ArrayList<>(installed);}
}
""",
"android/content/pm/ActivityInfo.java": "package android.content.pm;public class ActivityInfo {public String packageName,name;}",
"android/content/pm/ResolveInfo.java": """
package android.content.pm;import android.graphics.drawable.Drawable;
public class ResolveInfo {
 public final ActivityInfo activityInfo=new ActivityInfo();private final String label;
 public ResolveInfo(String pkg,String name,String label){activityInfo.packageName=pkg;activityInfo.name=name;this.label=label;}
 public Drawable loadIcon(PackageManager pm){return new Drawable();}public CharSequence loadLabel(PackageManager pm){return label;}
}
""",
"android/content/BroadcastReceiver.java": "package android.content;public abstract class BroadcastReceiver {public abstract void onReceive(Context c,Intent i);}",
"android/content/res/Configuration.java": "package android.content.res;public class Configuration {}",
"android/content/res/Resources.java": "package android.content.res;public class Resources {public android.util.DisplayMetrics getDisplayMetrics(){return new android.util.DisplayMetrics();}}",
"android/util/DisplayMetrics.java": "package android.util;public class DisplayMetrics {public float density=1;public int widthPixels=1080,heightPixels=2400;}",
"android/util/Log.java": "package android.util;public class Log {public static int w(String t,String s,Throwable e){return 0;}}",
"android/app/Service.java": """
package android.app;import android.content.*;import android.content.res.*;import android.os.*;
public class Service extends Context {
 public static final int START_NOT_STICKY=2,START_STICKY=1,STOP_FOREGROUND_REMOVE=1;public boolean stopped;
 public void onCreate(){}public int onStartCommand(Intent i,int f,int s){return 0;}public void onConfigurationChanged(Configuration c){}
 public void onDestroy(){}public IBinder onBind(Intent i){return null;}public void stopSelf(){stopped=true;}
 public void startForeground(int id,Notification n){}public void stopForeground(int flags){}
}
""",
"android/app/KeyguardManager.java": "package android.app;public class KeyguardManager {public boolean locked;public boolean isKeyguardLocked(){return locked;}}",
"android/app/NotificationManager.java": "package android.app;public class NotificationManager {public static final int IMPORTANCE_LOW=2;public void createNotificationChannel(NotificationChannel c){}public void notify(int id,Notification n){}}",
"android/app/NotificationChannel.java": "package android.app;public class NotificationChannel {public NotificationChannel(String a,String b,int c){}public void setDescription(String s){}public void setShowBadge(boolean b){}}",
"android/app/PendingIntent.java": "package android.app;import android.content.*;public class PendingIntent {public static final int FLAG_IMMUTABLE=1,FLAG_UPDATE_CURRENT=2;public static PendingIntent getActivity(Context c,int id,Intent i,int f){return new PendingIntent();}public static PendingIntent getService(Context c,int id,Intent i,int f){return new PendingIntent();}}",
"android/app/Notification.java": """
package android.app;import android.content.*;public class Notification {
 public static class Builder {public Builder(Context c,String s){}public Builder setSmallIcon(int i){return this;}
 public Builder setContentTitle(String s){return this;}public Builder setContentText(String s){return this;}
 public Builder setOnlyAlertOnce(boolean b){return this;}public Builder setContentIntent(PendingIntent p){return this;}
 public Builder setOngoing(boolean b){return this;}public Builder addAction(Action a){return this;}public Notification build(){return new Notification();}}
 public static class Action {public static class Builder {public Builder(Object o,String s,PendingIntent p){}public Action build(){return new Action();}}}
}
""",
"android/os/IBinder.java": "package android.os;public interface IBinder {}",
"android/os/Build.java": "package android.os;public class Build {public static class VERSION {public static int SDK_INT=35;}}",
"android/os/PowerManager.java": "package android.os;public class PowerManager {public boolean interactive=true;public boolean isInteractive(){return interactive;}}",
"android/os/Looper.java": "package android.os;public class Looper {public static Looper getMainLooper(){return new Looper();}}",
"android/os/SystemClock.java": "package android.os;public class SystemClock {public static long uptimeMillis(){return Handler.now;}}",
"android/os/Handler.java": """
package android.os;import java.util.*;public class Handler {
 public static long now;private static long seq;
 static class Task {Handler owner;Runnable run;long at,id;Task(Handler h,Runnable r,long t){owner=h;run=r;at=t;id=seq++;}}
 private static final List<Task> tasks=new ArrayList<>();public Handler(Looper l){}
 public boolean post(Runnable r){return postDelayed(r,0);}
 public boolean postDelayed(Runnable r,long d){synchronized(tasks){tasks.add(new Task(this,r,now+d));}return true;}
 public void removeCallbacks(Runnable r){synchronized(tasks){tasks.removeIf(t->t.owner==this&&t.run==r);}}
 public void removeCallbacksAndMessages(Object o){synchronized(tasks){tasks.removeIf(t->t.owner==this);}}
 public static void advance(long ms){long end=now+ms;for(int n=0;n<10000;n++){
  Task next=null;synchronized(tasks){for(Task t:tasks)if(t.at<=end&&(next==null||t.at<next.at||t.at==next.at&&t.id<next.id))next=t;if(next!=null)tasks.remove(next);}
  if(next==null){now=end;return;}now=next.at;next.run.run();}throw new AssertionError("runaway handler");}
 public static int pending(){synchronized(tasks){return tasks.size();}}
}
""",
"android/provider/Settings.java": "package android.provider;import android.content.*;public class Settings {public static boolean allowed=true;public static boolean canDrawOverlays(Context c){return allowed;}}",
"android/graphics/RectF.java": "package android.graphics;public class RectF {public float left,top,right,bottom;public RectF(float l,float t,float r,float b){left=l;top=t;right=r;bottom=b;}public float width(){return right-left;}public float height(){return bottom-top;}}",
"android/graphics/Rect.java": "package android.graphics;public class Rect {public int left,top,right,bottom=2400;public Rect(){}public Rect(int l,int t,int r,int b){left=l;top=t;right=r;bottom=b;}}",
"android/graphics/PixelFormat.java": "package android.graphics;public class PixelFormat {public static final int TRANSLUCENT=1;}",
"android/graphics/Bitmap.java": "package android.graphics;public class Bitmap {}",
"android/graphics/drawable/Drawable.java": "package android.graphics.drawable;public class Drawable {}",
"android/view/Choreographer.java": """
package android.view;import android.os.*;import java.util.*;public class Choreographer {
 public interface FrameCallback {void doFrame(long frameTimeNanos);}
 private static final Choreographer INSTANCE=new Choreographer();
 private final Handler handler=new Handler(Looper.getMainLooper());
 private final Map<FrameCallback,Runnable> pending=new HashMap<>();
 public static Choreographer getInstance(){return INSTANCE;}
 public void postFrameCallback(FrameCallback cb){
  if(View.omitFrames)return;
  Runnable r=()->{pending.remove(cb);cb.doFrame(Handler.now*1_000_000L);};
  pending.put(cb,r);handler.postDelayed(r,View.frameDelay);
 }
 public void removeFrameCallback(FrameCallback cb){
  Runnable r=pending.remove(cb);if(r!=null)handler.removeCallbacks(r);
 }
}
""",
"android/view/View.java": """
package android.view;import android.content.*;import java.util.*;public class View {
 public static final int VISIBLE=0,GONE=8;public static int frameDelay=16;public static boolean omitFrames;public int inputFlags;public boolean attached;private int visibility;private float alpha=1;public OnTouchListener listener;public OnApplyWindowInsetsListener insetsListener;public List<android.graphics.Rect> exclusionRects=Collections.emptyList();
 public View(Context c){}public interface OnTouchListener {boolean onTouch(View v,MotionEvent e);}
 public interface OnApplyWindowInsetsListener {WindowInsets onApplyWindowInsets(View v,WindowInsets insets);}
 public void setOnTouchListener(OnTouchListener l){listener=l;}
 public void setOnApplyWindowInsetsListener(OnApplyWindowInsetsListener l){insetsListener=l;}
 public void requestApplyInsets(){if(insetsListener!=null)insetsListener.onApplyWindowInsets(this,new WindowInsets());}
 public boolean isAttachedToWindow(){return attached;}
 public int getVisibility(){return visibility;}public void setVisibility(int v){visibility=v;}
 public float getAlpha(){return alpha;}public void setAlpha(float a){alpha=a;}
 public void postOnAnimation(Runnable r){if(!omitFrames)new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(r,frameDelay);}
 public void invalidate(){}public void setSystemGestureExclusionRects(List<android.graphics.Rect> r){exclusionRects=new ArrayList<>(r);}
}
""",
"android/view/MotionEvent.java": """
package android.view;public class MotionEvent {
 public static final int ACTION_DOWN=0,ACTION_UP=1,ACTION_MOVE=2,ACTION_CANCEL=3,ACTION_POINTER_DOWN=5;
 private int action;private long time;private float x,y;public MotionEvent(int a,long t){this(a,t,1075,2320);}public MotionEvent(int a,long t,float x,float y){action=a;time=t;this.x=x;this.y=y;}
 public int getActionMasked(){return action;}public float getRawX(){return x;}public float getRawY(){return y;}
 public int getHistorySize(){return 0;}public float getHistoricalX(int h){return 0;}public float getHistoricalY(int h){return 0;}
 public float getX(){return getRawX();}public float getY(){return getRawY();}public long getEventTime(){return time;}
}
""",
"android/view/ViewConfiguration.java": "package android.view;import android.content.*;public class ViewConfiguration {public static ViewConfiguration get(Context c){return new ViewConfiguration();}public int getScaledTouchSlop(){return 8;}public static int getLongPressTimeout(){return 500;}}",
"android/view/Gravity.java": "package android.view;public class Gravity {public static final int TOP=1,LEFT=2;}",
"android/view/Display.java": "package android.view;public class Display {public void getRealMetrics(android.util.DisplayMetrics d){}}",
"android/view/WindowInsets.java": """
package android.view;public class WindowInsets {
 public static boolean imeVisible;
 public static int imeBottom;
 public static class Type {public static int ime(){return 1;}}
 public boolean isVisible(int t){return imeVisible||imeBottom>0;}
 public Insets getInsets(int t){Insets i=new Insets();i.bottom=imeBottom;return i;}
 public static class Insets {public int bottom;}
}
""",
"android/view/WindowMetrics.java": "package android.view;public class WindowMetrics {public WindowInsets getWindowInsets(){return new WindowInsets();}public android.graphics.Rect getBounds(){return new android.graphics.Rect();}}",
"android/view/WindowManager.java": """
package android.view;import java.util.*;public class WindowManager {
 public final List<View> attached=new ArrayList<>();public int adds,removes,updates,failAdds,failUpdates,failOnAdd;
 public Object token=new Object();
 public Display getDefaultDisplay(){return new Display();}public WindowMetrics getCurrentWindowMetrics(){return new WindowMetrics();}
 public void addView(View v,LayoutParams p){adds++;if(failAdds-->0||adds==failOnAdd)throw new IllegalStateException("add failed");if(v.attached)throw new IllegalStateException("duplicate");if(p.token==null)p.token=token;if(p.token!=token)throw new IllegalStateException("stale connection token");attached.add(v);v.attached=true;v.inputFlags=p.flags;}
 public void removeViewImmediate(View v){removes++;attached.remove(v);v.attached=false;}
 public void updateViewLayout(View v,LayoutParams p){updates++;if(failUpdates-->0||!v.attached)throw new IllegalArgumentException("lost root");final int flags=p.flags;new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(()->v.inputFlags=flags,View.frameDelay);}
 public static class LayoutParams {
  public static final int TYPE_APPLICATION_OVERLAY=2038,TYPE_ACCESSIBILITY_OVERLAY=2032,FLAG_NOT_FOCUSABLE=1,FLAG_NOT_TOUCHABLE=16,FLAG_ALT_FOCUSABLE_IM=131072,FLAG_NOT_TOUCH_MODAL=8,FLAG_LAYOUT_IN_SCREEN=256,SOFT_INPUT_ADJUST_NOTHING=48,LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES=1;
  public int type,flags,x,y,width,height,gravity,windowAnimations,softInputMode,layoutInDisplayCutoutMode;public float alpha=1;public Object token;
  public LayoutParams(int w,int h,int t,int f,int p){width=w;height=h;type=t;flags=f;}
  public void setTitle(String s){}public void setFitInsetsTypes(int t){}
 }
}
""",
"android/widget/Toast.java": "package android.widget;import android.content.*;public class Toast {public static final int LENGTH_SHORT=0,LENGTH_LONG=1;public static Toast makeText(Context c,String s,int d){return new Toast();}public void show(){}}",
"dev/corner/bloom/R.java": "package dev.corner.bloom;public class R {public static class drawable {public static final int ic_bloom=1;}}",
"dev/corner/bloom/MainActivity.java": "package dev.corner.bloom;public class MainActivity {}",
"dev/corner/bloom/Prefs.java": """
package dev.corner.bloom;import android.content.*;import java.util.*;final class Prefs {
 public static final Map<String,Object> data=new HashMap<>();Prefs(Context c){}
 boolean get(String k,boolean f){return (boolean)data.getOrDefault(k,f);}int get(String k,int f){return (int)data.getOrDefault(k,f);}
 void set(String k,boolean v){data.put(k,v);}void migrateInputV3(){}void recoverTapMode(){}
 boolean hasSelection(){return data.containsKey("apps");}
 @SuppressWarnings("unchecked") List<String> selected(){return (List<String>)data.getOrDefault("apps",Collections.emptyList());}
 void selected(List<String> ids){data.put("apps",new ArrayList<>(ids));}
}
""",
"dev/corner/bloom/TapJournal.java": """
package dev.corner.bloom;import android.content.*;import java.util.*;final class TapJournal {
 private static final TapJournal INSTANCE=new TapJournal();
 static final List<String> results=new ArrayList<>();
 static TapJournal get(Context c){return INSTANCE;}
 static final class Sample {
  Sample(float x,float y,long t,int w,int h,float d,int s,int lp){}
  void travel(float x,float y){}
  void point(float x,float y,long t){}
  void deleteState(String s){}
  void replayDispatching(long delay,long stroke){}
  void entryDownDuringReplay(){}
  void replayFinished(long total){}
 }
 void save(Sample s,String result){results.add(result);}
}
""",
"dev/corner/bloom/RoundedIcons.java": "package dev.corner.bloom;import android.graphics.*;import android.graphics.drawable.*;final class RoundedIcons {static Bitmap create(Drawable d,int s){return new Bitmap();}}",
"dev/corner/bloom/BloomView.java": """
package dev.corner.bloom;import android.content.*;import android.view.*;import android.graphics.*;import java.util.*;
final class BloomView extends View {
 interface Host {void expand();void collapse();void launch(AppEntry e);}boolean busy;int resets;
 List<AppEntry> apps=Collections.emptyList();
 BloomView(Context c,Prefs p,boolean o,Host h){super(c);}void reset(){busy=false;resets++;}
 void setApps(List<AppEntry> a){apps=a;}void overlayBounds(int w,int h,RectF r){}
 boolean interactionActive(){return busy;}boolean gestureActive(){return false;}void cancelGesture(){busy=false;}
 boolean onTouchEvent(MotionEvent e){busy=e.getActionMasked()!=MotionEvent.ACTION_UP&&e.getActionMasked()!=MotionEvent.ACTION_CANCEL;return true;}
}
""",
"dev/corner/bloom/CornerHandleView.java": "package dev.corner.bloom;import android.content.*;import android.view.*;final class CornerHandleView extends View {CornerHandleView(Context c,Prefs p){super(c);}}",
"dev/corner/bloom/TapAccessibilityService.java": """
package dev.corner.bloom;import android.os.*;import android.view.*;import java.util.function.*;final class TapAccessibilityService {
 static boolean connected=true,cancelNext,omitCallback;static int attempts,clicks,rejects,swallowed;static float lastX,lastY;static long lastStrokeMs,submittedAt;static View probe;static WindowManager windows=new WindowManager();static Runnable listener;
 static boolean available(){return connected;}static WindowManager overlayWindowManager(){return connected?windows:null;}
 static void setStateListener(Runnable r){listener=r;}static DeleteHold.Source captureDelete(){return null;}
 static String lastDeleteHint(){return "长按删除：尚未触发";}
 static void deleteStatus(String s){}
 static boolean tap(float x,float y,long strokeMs,Consumer<String> done){
  attempts++;lastX=x;lastY=y;lastStrokeMs=strokeMs;submittedAt=Handler.now;if(rejects>0){rejects--;return false;}
  boolean blocked=probe!=null&&probe.attached;
  if(blocked)swallowed++;boolean cancelled=cancelNext;cancelNext=false;
  if(!omitCallback)new Handler(Looper.getMainLooper()).postDelayed(()->{
   if(!blocked&&!cancelled)clicks++;
   done.accept(cancelled?"系统取消补点":"系统已完成补点手势");
  },strokeMs);
  return true;
 }
}
""",
"dev/corner/bloom/OverlayServiceProtocolTest.java": """
package dev.corner.bloom;
import android.app.*;import android.content.*;import android.content.pm.*;import android.os.*;import android.provider.*;import android.view.*;import java.lang.reflect.*;import java.util.*;import java.util.concurrent.*;
public final class OverlayServiceProtocolTest {
 static void check(boolean v,String s){if(!v)throw new AssertionError(s);}
 static Object field(Object o,String n)throws Exception{Field f=OverlayService.class.getDeclaredField(n);f.setAccessible(true);return f.get(o);}
 static void checkNow(OverlayService s)throws Exception{Method m=OverlayService.class.getDeclaredMethod("checkWindows");m.setAccessible(true);m.invoke(s);}
 static void screen(OverlayService s,String action)throws Exception{((BroadcastReceiver)field(s,"screen")).onReceive(s,new Intent(action));}
 static OverlayService start()throws Exception{OverlayService s=new OverlayService();s.onCreate();check(s.onStartCommand(new Intent(),0,1)==Service.START_STICKY,"request normal sticky recovery");return s;}
 static void touch(OverlayService s,int a,long t)throws Exception{View h=(View)field(s,"handle");h.listener.onTouch(h,new MotionEvent(a,t));}
 static void applyIme(OverlayService s,boolean visible,int height)throws Exception{WindowInsets.imeVisible=visible;WindowInsets.imeBottom=height;((View)field(s,"view")).requestApplyInsets();}
 static void applyIme(OverlayService s,int height)throws Exception{applyIme(s,height>0,height);}
 static void finishAppLoads(OverlayService s)throws Exception{
  ((ExecutorService)field(s,"loader")).submit(()->{}).get(2,TimeUnit.SECONDS);Handler.advance(0);
 }
 static void appUpdates()throws Exception {
  OverlayService service=new OverlayService();Prefs prefs=new Prefs(service);
  List<String> selected=new ArrayList<>();
  for(int i=0;i<11;i++){
   String pkg="example.app"+i;
   service.packages.installed.add(new ResolveInfo(pkg,"Main","App "+i));selected.add(pkg+"/Main");
  }
  String dragon="dev.mobilecodex.app.zhcnv3";
  selected.add(5,dragon+"/Main");prefs.selected(selected);
  service.onCreate();service.onStartCommand(new Intent(),0,1);finishAppLoads(service);
  BloomView view=(BloomView)field(service,"view");
  check(view.apps.size()==11,"service starts with 11 available favorites");

  touch(service,MotionEvent.ACTION_DOWN,10);
  service.packages.installed.add(new ResolveInfo(dragon,"Main","大肥龙"));
  service.sendPackageEvent(Intent.ACTION_PACKAGE_ADDED,false);finishAppLoads(service);
  check(AppEntry.favorites(AppEntry.load(service),prefs).size()==12,"fresh settings preview sees all 12");
  check(view.apps.size()==11,"an in-flight gesture retains its original app positions");
  touch(service,MotionEvent.ACTION_UP,100);touch(service,MotionEvent.ACTION_DOWN,200);
  check(view.apps.size()==12&&view.apps.get(5).id().equals(dragon+"/Main"),"next gesture shows the new app in its saved slot");
  touch(service,MotionEvent.ACTION_UP,300);

  int queries=service.packages.queries;
  service.sendPackageEvent(Intent.ACTION_PACKAGE_REMOVED,true);finishAppLoads(service);
  check(service.packages.queries==queries,"replacement removal does not drop or reload favorites");
  service.packages.installed.set(11,new ResolveInfo(dragon,"Main","大肥龙新版"));
  service.sendPackageEvent(Intent.ACTION_PACKAGE_ADDED,true);finishAppLoads(service);
  check(view.apps.size()==12&&view.apps.get(5).name.equals("大肥龙新版"),"update refreshes the selected app in place");

  service.packages.installed.remove(11);
  service.sendPackageEvent(Intent.ACTION_PACKAGE_REMOVED,false);finishAppLoads(service);
  check(view.apps.size()==11&&prefs.selected().equals(selected),"uninstall hides unavailable app and retains the saved order");
  service.packages.installed.add(new ResolveInfo(dragon,"Main","大肥龙"));
  service.onStartCommand(new Intent(OverlayService.RESTORE),0,2);finishAppLoads(service);
  check(view.apps.size()==12&&view.apps.get(5).id().equals(dragon+"/Main"),"manual restore refreshes a running service");

  String newApp="example.newcomer";
  service.packages.installed.add(new ResolveInfo(newApp,"Main","New app"));
  selected.set(5,newApp+"/Main");prefs.selected(selected);service.preferences.notifyChanged("apps");
  finishAppLoads(service);
  check(view.apps.size()==12&&view.apps.get(5).id().equals(newApp+"/Main"),"saving a newly selected app also recovers a stale catalog");
  service.onDestroy();service.sendPackageEvent(Intent.ACTION_PACKAGE_CHANGED,false);
 }
 static void keyboardFirstAndNarrowing()throws Exception {
  WindowInsets.imeVisible=false;WindowInsets.imeBottom=0;Prefs.data.clear();Prefs.data.put("width",48);Prefs.data.put("tap_through",true);Prefs.data.put("tap_diagnostics",true);
  TapJournal.results.clear();
  OverlayService s=start();
  WindowManager.LayoutParams hp=(WindowManager.LayoutParams)field(s,"handleParams");
  View h=(View)field(s,"handle");
  check(hp.width==48&&hp.alpha==1f&&(hp.flags&WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE)==0,"full width handle when keyboard hidden");
  applyIme(s,700);
  check(hp.width==16&&hp.x==1064&&hp.alpha==1f&&(hp.flags&WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE)==0,"overlapping keyboard narrows handle to 16dp on right edge");
  int addsBefore=s.windows.adds;
  checkNow(s);
  check(s.windows.adds==addsBefore,"narrowed handle counts as healthy without reattaching");

  Prefs.data.put("keyboard_first",true);s.preferences.notifyChanged("keyboard_first");
  check(hp.alpha==0f&&(hp.flags&WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE)!=0,"keyboard-first hides and disables handle while keyboard overlaps");
  check(h.exclusionRects.isEmpty(),"keyboard-first releases system gesture exclusion rects");
  addsBefore=s.windows.adds;checkNow(s);
  check(s.windows.adds==addsBefore&&OverlayService.statusHint.contains("键盘输入中"),"hidden keyboard-first handle counts as healthy and reports status");

  int attempts=TapAccessibilityService.attempts;
  touch(s,MotionEvent.ACTION_DOWN,5000);touch(s,MotionEvent.ACTION_UP,5040);Handler.advance(300);
  check(TapAccessibilityService.attempts==attempts,"keyboard-first ignores touches and never replays");

  // Brief close + floating keyboard reopen within 140ms debounce must not flicker handle visible.
  applyIme(s,false,0);Handler.advance(80);
  check(hp.alpha==0f&&(hp.flags&WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE)!=0,"debounces restore during brief IME gap");
  applyIme(s,true,0);Handler.advance(200);
  check(hp.alpha==0f&&(hp.flags&WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE)!=0,"floating keyboard keeps handle hidden without flicker");

  // Even without an insets callback, WindowMetrics polling recovers once keyboard closes.
  WindowInsets.imeVisible=false;WindowInsets.imeBottom=0;Handler.advance(1200);
  check(hp.width==48&&hp.alpha==1f&&(hp.flags&WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE)==0&&!h.exclusionRects.isEmpty(),"closing keyboard restores full visible touchable handle after debounce");
  touch(s,MotionEvent.ACTION_DOWN,6000);touch(s,MotionEvent.ACTION_UP,6040);Handler.advance(200);
  check(TapAccessibilityService.attempts==attempts+1,"taps replay again once keyboard closes");
  check(TapJournal.results.contains("系统已完成补点手势"),"diagnostics records completed replay");
  s.onDestroy();WindowInsets.imeVisible=false;WindowInsets.imeBottom=0;Prefs.data.clear();
 }
 public static void main(String[] args)throws Exception{
  WindowInsets.imeBottom=0;Prefs.data.clear();OverlayService s=start();
  check(s.windows.attached.size()==2&&OverlayService.running,"initial pair attached");
  for(int i=0;i<20;i++)checkNow(s);
  check(s.windows.adds==2,"healthy checks never reorder windows");
  s.power.interactive=false;screen(s,Intent.ACTION_SCREEN_OFF);
  check(((View)field(s,"handle")).getVisibility()==View.GONE,"screen off hides handle");
  s.power.interactive=true;s.keyguard.locked=true;screen(s,Intent.ACTION_SCREEN_ON);screen(s,Intent.ACTION_USER_PRESENT);
  check(((View)field(s,"handle")).getVisibility()==View.GONE,"early USER_PRESENT cannot show lockscreen overlay");
  s.keyguard.locked=false;Handler.advance(2500);
  check(((View)field(s,"handle")).getVisibility()==View.VISIBLE,"unlock recovers without another broadcast");
  check(s.windows.adds==2,"visibility recovery does not replace healthy roots");

  View handle=(View)field(s,"handle");handle.attached=false;s.windows.attached.remove(handle);checkNow(s);
  check(s.windows.attached.size()==2&&handle.attached,"repair a lost handle even when old added flag is true");
  int before=s.windows.adds;
  touch(s,MotionEvent.ACTION_DOWN,10);int resets=((BloomView)field(s,"view")).resets;
  s.onStartCommand(new Intent().setAction(OverlayService.RESTORE),0,2);checkNow(s);
  check(s.windows.adds==before&&((BloomView)field(s,"view")).resets==resets,"manual restore defers until physical release");
  touch(s,MotionEvent.ACTION_UP,100);Handler.advance(2500);
  check(s.windows.adds==before+2&&s.windows.attached.size()==2,"deferred restore replaces exactly one pair");

  Prefs.data.put("tap_through",true);before=s.windows.adds;
  touch(s,MotionEvent.ACTION_DOWN,200);touch(s,MotionEvent.ACTION_UP,250);
  check((boolean)field(s,"replaying"),"tap replay has begun");
  s.onStartCommand(new Intent().setAction(OverlayService.RESTORE),0,3);
  check(s.windows.adds==before,"repair never reattaches during injected tap");
  Handler.advance(2500);handle=(View)field(s,"handle");
  WindowManager.LayoutParams hp=(WindowManager.LayoutParams)field(s,"handleParams");
  check(!(boolean)field(s,"replaying")&&handle.attached&&hp.alpha==1&&handle.getAlpha()==1,"tap restores attached handle opacity and touchability");
  check((hp.flags&WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE)==0&&s.windows.attached.size()==2,"deferred repair preserves tap restoration");

  s.windows.failUpdates=1;
  s.onConfigurationChanged(new android.content.res.Configuration());Handler.advance(500);
  check(!s.stopped&&OverlayService.running&&OverlayService.statusHint.contains("已挂载"),"one failed layout update does not stop the service");
  s.onDestroy();Handler.advance(1000);check(s.windows.attached.isEmpty(),"destroy removes both windows");
  check(Handler.pending()==0,"destroy cancels health and tap callbacks");
  // Simulate sticky process recreation: only persisted enabled state survives.
  OverlayService restarted=new OverlayService();restarted.onCreate();
  check(restarted.onStartCommand(null,0,4)==Service.START_STICKY&&restarted.windows.attached.size()==2,"null intent restores after process loss");
  check(restarted.onStartCommand(new Intent().setAction(OverlayService.STOP),0,5)==Service.START_NOT_STICKY,"explicit stop disables sticky recovery");
  check(!(boolean)Prefs.data.get("overlay_enabled")&&!OverlayService.running,"stop clears requested state immediately");
  restarted.onDestroy();
  OverlayService stopped=new OverlayService();stopped.onCreate();
  check(stopped.onStartCommand(null,0,6)==Service.START_NOT_STICKY&&stopped.windows.adds==0,"late null intent cannot undo explicit stop");stopped.onDestroy();
  OverlayService stale=new OverlayService();stale.onCreate();
  check(stale.onStartCommand(new Intent().setAction(OverlayService.CHECK),0,6)==Service.START_NOT_STICKY&&stale.windows.adds==0,"queued settings check cannot undo explicit stop");stale.onDestroy();

  Prefs.data.clear();OverlayService partial=new OverlayService();partial.windows.failOnAdd=2;partial.onCreate();partial.onStartCommand(new Intent(),0,7);
  check(partial.windows.attached.isEmpty()&&!OverlayService.statusHint.contains("已挂载"),"half-attached pair is cleaned and reported as retry");
  Handler.advance(1100);check(partial.windows.attached.size()==2,"partial attachment recovers without duplicate roots");partial.onDestroy();

  OverlayService failed=new OverlayService();failed.windows.failAdds=100;failed.onCreate();failed.onStartCommand(new Intent(),0,8);Handler.advance(20000);
  check(failed.windows.adds==3&&OverlayService.statusHint.contains("恢复失败"),"bounded failures are reported, not shown as enabled");
  Handler.advance(60000);check(failed.windows.adds==3,"no repeated window tug of war after failure");
  failed.windows.failAdds=0;failed.onStartCommand(new Intent().setAction(OverlayService.RESTORE),0,9);
  check(failed.windows.attached.size()==2,"manual action can retry after bounded failure");
  Settings.allowed=false;checkNow(failed);check(failed.stopped&&!OverlayService.running&&failed.windows.attached.isEmpty(),"permission revocation stops service and removes windows immediately");failed.onDestroy();Settings.allowed=true;
  // Opt-in accessibility windows must use the connected service's manager/token.
  Prefs.data.clear();Prefs.data.put("accessibility_overlay",true);Settings.allowed=false;
  OverlayService accessible=start();WindowManager a11y=TapAccessibilityService.windows;
  check(!accessible.stopped&&accessible.windows.adds==0&&a11y.attached.size()==2,"accessibility mode needs no normal overlay permission and adds no normal windows");
  hp=(WindowManager.LayoutParams)field(accessible,"handleParams");
  check(hp.type==WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY&&hp.token==a11y.token,"accessibility window uses correct type and connected token");
  touch(accessible,MotionEvent.ACTION_DOWN,1000);touch(accessible,MotionEvent.ACTION_UP,1050);Handler.advance(1000);
  check(hp.alpha==1&&(hp.flags&WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE)==0,"tap replay stays functional on accessibility manager");
  TapAccessibilityService.connected=false;TapAccessibilityService.listener.run();Handler.advance(0);
  check(a11y.attached.isEmpty()&&accessible.windows.adds==0&&OverlayService.statusHint.contains("暂停"),"disconnection removes windows without normal-overlay fallback");
  TapAccessibilityService.windows=new WindowManager();TapAccessibilityService.connected=true;TapAccessibilityService.listener.run();Handler.advance(0);
  check(TapAccessibilityService.windows.attached.size()==2&&hp.token==TapAccessibilityService.windows.token,"reconnection replaces old token and recovers");
  // The framework may reconnect the same service/manager with a new token.
  TapAccessibilityService.windows.token=new Object();TapAccessibilityService.listener.run();Handler.advance(0);
  check(TapAccessibilityService.windows.attached.size()==2&&hp.token==TapAccessibilityService.windows.token,"same manager with renewed service token is reattached");
  accessible.power.interactive=false;screen(accessible,Intent.ACTION_SCREEN_OFF);
  check(((View)field(accessible,"handle")).getVisibility()==View.GONE,"accessibility mode also hides on lockscreen");
  accessible.power.interactive=true;accessible.keyguard.locked=false;screen(accessible,Intent.ACTION_SCREEN_ON);
  check(((View)field(accessible,"handle")).getVisibility()==View.VISIBLE,"accessibility mode restores after unlock");
  Settings.allowed=true;Prefs.data.put("accessibility_overlay",false);accessible.onStartCommand(new Intent().setAction(OverlayService.RESTORE),0,10);
  check(TapAccessibilityService.windows.attached.isEmpty()&&accessible.windows.attached.size()==2&&hp.type==WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY&&hp.token==accessible.windows.token,"switch back removes accessibility windows and uses normal manager/token");
  accessible.onDestroy();
  Prefs.data.clear();OverlayService editing=start();
  OverlayService.positionEditorVisible(true);Handler.advance(0);
  check(editing.windows.attached.isEmpty()&&OverlayService.statusHint.contains("应用内"),"editor temporarily removes real windows");
  editing.onStartCommand(new Intent().setAction(OverlayService.RESTORE),0,11);
  check(editing.windows.attached.isEmpty(),"manual restore cannot interrupt in-app editing");
  Prefs.data.put("right",70);Prefs.data.put("bottom",125);
  OverlayService.positionEditorVisible(false);Handler.advance(0);
  check(editing.windows.attached.size()==2,"leaving editor restores original running service");
  WindowManager.LayoutParams placed=(WindowManager.LayoutParams)field(editing,"handleParams");
  check(placed.x==994&&placed.y==2187,"saved editor position uses the same real screen coordinates");
  editing.onDestroy();
  // Regressions for 1.2.0 detached-handle replay (post detach -> 2 frames + 56ms floor, DOWN anchor + edge clamp, 48ms stroke, 1-frame reattach grace, bounded rejection retry).
  Prefs.data.clear();Prefs.data.put("tap_through",true);View.frameDelay=80;
  OverlayService keyboard=start();View kh=(View)field(keyboard,"handle");TapAccessibilityService.probe=kh;
  Handler.advance(80);int attempts=TapAccessibilityService.attempts,clicks=TapAccessibilityService.clicks;
  long started=Handler.now;
  kh.listener.onTouch(kh,new MotionEvent(MotionEvent.ACTION_DOWN,1000,1079,2320));
  kh.listener.onTouch(kh,new MotionEvent(MotionEvent.ACTION_UP,1400,1072,2329));
  Handler.advance(40);
  check(TapAccessibilityService.attempts==attempts,"never inject before delayed frame boundaries after detach");
  Handler.advance(170);
  check(TapAccessibilityService.attempts==attempts+1&&TapAccessibilityService.clicks==clicks+1&&TapAccessibilityService.swallowed==0,"400ms press with thumb roll yields one delivered replay with detached handle");
  check(!kh.attached,"handle waits one grace frame after onCompleted before remounting");
  Handler.advance(100);
  check(TapAccessibilityService.lastX==1077&&TapAccessibilityService.lastY==2320,"1.2.0 anchors at DOWN and clamps extreme edge pixels");
  check(TapAccessibilityService.lastStrokeMs==TapReplayPolicy.TAP_DURATION_MS,"1.2.0 uses calibrated tap duration (48ms)");
  check(TapAccessibilityService.submittedAt-started>=160,"wait across both delayed frame boundaries");
  check(kh.attached,"handle reattaches after grace frame");
  // On 120Hz (8ms/frame), two frames is only 16ms: enforce MIN_DETACH_SETTLE_MS (56ms) floor.
  View.frameDelay=8;attempts=TapAccessibilityService.attempts;clicks=TapAccessibilityService.clicks;started=Handler.now;
  touch(keyboard,MotionEvent.ACTION_DOWN,1600);touch(keyboard,MotionEvent.ACTION_UP,1640);
  Handler.advance(40);
  check(TapAccessibilityService.attempts==attempts,"120Hz enforces 56ms detach settle floor before dispatch");
  Handler.advance(120);
  check(TapAccessibilityService.attempts==attempts+1&&TapAccessibilityService.clicks==clicks+1&&TapAccessibilityService.submittedAt-started>=TapReplayPolicy.MIN_DETACH_SETTLE_MS&&kh.attached,"120Hz dispatches after 56ms settle floor and reattaches after grace frame");
  View.frameDelay=16;
  attempts=TapAccessibilityService.attempts;clicks=TapAccessibilityService.clicks;TapAccessibilityService.rejects=2;
  touch(keyboard,MotionEvent.ACTION_DOWN,2000);touch(keyboard,MotionEvent.ACTION_UP,2050);Handler.advance(300);
  check(TapAccessibilityService.attempts==attempts+3&&TapAccessibilityService.clicks==clicks+1&&kh.attached,"explicitly rejected requests retry with backoff and succeed");
  attempts=TapAccessibilityService.attempts;TapAccessibilityService.rejects=10;
  touch(keyboard,MotionEvent.ACTION_DOWN,2200);touch(keyboard,MotionEvent.ACTION_UP,2250);Handler.advance(400);
  check(TapAccessibilityService.attempts==attempts+TapReplayPolicy.maxRejectionAttempts()&&!(boolean)field(keyboard,"replaying")&&kh.attached,"permanent rejection is bounded at maxRejectionAttempts and restores handle");
  TapAccessibilityService.rejects=0;TapAccessibilityService.cancelNext=true;attempts=TapAccessibilityService.attempts;clicks=TapAccessibilityService.clicks;
  touch(keyboard,MotionEvent.ACTION_DOWN,2400);touch(keyboard,MotionEvent.ACTION_UP,2450);Handler.advance(400);
  check(TapAccessibilityService.attempts==attempts+1&&TapAccessibilityService.clicks==clicks&&kh.attached,"accepted cancelled gesture is never replayed twice");
  TapAccessibilityService.omitCallback=true;attempts=TapAccessibilityService.attempts;
  touch(keyboard,MotionEvent.ACTION_DOWN,2600);touch(keyboard,MotionEvent.ACTION_UP,2650);Handler.advance(400);
  check(TapAccessibilityService.attempts==attempts+1&&!(boolean)field(keyboard,"replaying")&&kh.attached,"missing callback times out and restores handle without reinjection");
  TapAccessibilityService.omitCallback=false;View.omitFrames=true;attempts=TapAccessibilityService.attempts;
  touch(keyboard,MotionEvent.ACTION_DOWN,2800);touch(keyboard,MotionEvent.ACTION_UP,2850);Handler.advance(400);
  check(TapAccessibilityService.attempts==attempts&&!(boolean)field(keyboard,"replaying")&&kh.attached,"missing frames time out and restore handle without unsafe injection");
  View.omitFrames=false;
  touch(keyboard,MotionEvent.ACTION_DOWN,3000);touch(keyboard,MotionEvent.ACTION_UP,3050);
  screen(keyboard,Intent.ACTION_SCREEN_OFF);Handler.advance(400);
  check(TapAccessibilityService.attempts==attempts,"screen-off invalidates queued frame callbacks");
  keyboard.onDestroy();Handler.advance(1000);TapAccessibilityService.probe=null;
  check(Handler.pending()==0,"keyboard replay leaves no callbacks after destroy");
  System.out.println("Keyboard replay 1.2.0: immediate detach, 120Hz 56ms settle floor, 48ms stroke, 1-frame reattach grace, DOWN anchor + edge clamp, bounded rejection retries, no duplicate replay, timeout and screen-off passed (host fixtures).");
  TapAccessibilityService.connected=false;Prefs.data.put("accessibility_overlay",true);Settings.allowed=false;
  OverlayService waiting=start();check(waiting.windows.adds==0&&!waiting.stopped&&OverlayService.statusHint.contains("暂停"),"startup waits for accessibility without adding a normal window");
  waiting.onDestroy();TapAccessibilityService.connected=true;Settings.allowed=true;Prefs.data.clear();
  keyboardFirstAndNarrowing();
  appUpdates();
  System.out.println("Production OverlayService: delayed unlock, lost root, deferred repair, tap replay, failed relayout, sticky restart, explicit stop, partial attachment, retry limits and revoked permission passed (host fixtures).");
  System.out.println("Accessibility overlay: opt-in window type, manager/token, replay, disconnect without fallback, new/same-manager reconnect, lockscreen, normal mode switch and startup waiting passed (host fixtures).");
  System.out.println("Keyboard-first & diagnostics: narrowing, hide/restore on IME, exclusion rects, and TapJournal recording passed (host fixtures).");
  System.out.println("App updates: 11 to 12 favorites, stable active gesture, app replacement, uninstall and manual refresh passed (host fixtures).");
 }
}
""",
}
paths = []
for name, source in sources.items():
    path = work / "src" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source)
    paths.append(str(path))
for name in ["OverlayService.java", "OverlayRecovery.java", "KeyboardVisibility.java", "DeleteHold.java", "TapClassifier.java", "TapReplayPolicy.java", "EntryPlacement.java", "FanGeometry.java", "AppEntry.java"]:
    paths.append(str(project / "app/src/main/java/dev/corner/bloom" / name))
compiler = (["java", "-jar", os.environ["BLOOM_ECJ_JAR"], "-17"] if os.environ.get("BLOOM_ECJ_JAR")
            else ["java", "com.sun.tools.javac.Main"])
subprocess.run([*compiler, "-d", str(work / "classes"), *paths], check=True)
subprocess.run(["java", "-cp", str(work / "classes"), "dev.corner.bloom.OverlayServiceProtocolTest"], check=True)
