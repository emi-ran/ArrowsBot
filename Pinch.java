import android.os.SystemClock;
import android.view.*;
import java.lang.reflect.Method;

public class Pinch {
    public static void main(String[] args) throws Exception {
        Class<?> cls = Class.forName("android.hardware.input.InputManagerGlobal");
        Object manager = cls.getMethod("getInstance").invoke(null);
        Method inject = cls.getMethod("injectInputEvent", InputEvent.class, int.class);
        MotionEvent.PointerProperties[] pp = new MotionEvent.PointerProperties[2];
        MotionEvent.PointerCoords[] pc = new MotionEvent.PointerCoords[2];
        for(int i=0;i<2;i++){
            pp[i]=new MotionEvent.PointerProperties();
            pp[i].id=i;
            pp[i].toolType=MotionEvent.TOOL_TYPE_FINGER;
            pc[i]=new MotionEvent.PointerCoords();
            pc[i].x=640;
            pc[i].pressure=1;
            pc[i].size=1;
        }
        long start=SystemClock.uptimeMillis();
        for(int i=-1;i<=32;i++){
            int action=i==-1?0:i==0?261:i==31?262:i==32?1:2;
            float r=800-25*Math.min(30,Math.max(0,i));
            pc[0].y=1500-r;
            pc[1].y=1500+r;
            MotionEvent ev=MotionEvent.obtain(start,SystemClock.uptimeMillis(),action,
                i==-1||i==32?1:2,pp,pc,0,0,1,1,0,0,InputDevice.SOURCE_TOUCHSCREEN,0);
            if (!(Boolean)inject.invoke(manager,ev,0)) throw new Exception("Gesture rejected");
            ev.recycle();
            SystemClock.sleep(16);
        }
    }
}
