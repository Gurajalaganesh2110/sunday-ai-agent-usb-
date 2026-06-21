"""
vision/gesture_control.py - SUNDAY hand gesture recognition
"""
import threading, time, cv2
import mediapipe as mp

mp_hands = mp.solutions.hands

def _fingers_up(lm):
    tips=[4,8,12,16,20]; bases=[3,6,10,14,18]; up=[]
    up.append(lm[tips[0]].x < lm[bases[0]].x)
    for i in range(1,5): up.append(lm[tips[i]].y < lm[bases[i]].y)
    return up

def classify(lm):
    f=_fingers_up(lm); total=sum(f)
    if total==0: return "FIST"
    if total==5: return "OPEN HAND"
    if f[1] and not f[2] and not f[3] and not f[4]: return "POINT"
    if f[1] and f[2] and not f[3] and not f[4]: return "PEACE"
    if f[0] and not f[1] and not f[2] and not f[3] and not f[4]: return "THUMBS UP"
    if not f[0] and not f[1] and not f[2] and not f[3] and f[4]: return "PINKY"
    return f"CUSTOM-{total}"

GESTURE_ACTIONS={"FIST":"stop","OPEN HAND":"listen","POINT":"select",
    "PEACE":"screenshot","THUMBS UP":"confirm","PINKY":"cancel"}

class GestureController:
    def __init__(self,on_gesture=None,camera_index=0,fps=12):
        self.on_gesture=on_gesture; self.camera_index=camera_index
        self.fps=fps; self._running=False; self._thread=None
        self._last_gesture=""; self._last_time=0; self._cooldown=1.2

    def start(self):
        if self._running: return
        self._running=True
        self._thread=threading.Thread(target=self._loop,daemon=True,name="SUNDAY-Gesture")
        self._thread.start(); print("[Gesture] Controller started")

    def stop(self): self._running=False

    def _loop(self):
        cap=cv2.VideoCapture(self.camera_index)
        if not cap.isOpened(): print("[Gesture] Camera not available"); return
        interval=1.0/self.fps
        with mp_hands.Hands(model_complexity=0,max_num_hands=1,
            min_detection_confidence=0.65,min_tracking_confidence=0.55) as hands:
            while self._running:
                t0=time.time(); ret,frame=cap.read()
                if not ret: time.sleep(0.1); continue
                frame=cv2.flip(frame,1); rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
                rgb.flags.writeable=False; result=hands.process(rgb)
                if result.multi_hand_landmarks:
                    lm=result.multi_hand_landmarks[0].landmark
                    gesture=classify(lm); action=GESTURE_ACTIONS.get(gesture,"none")
                    now=time.time()
                    if gesture!=self._last_gesture or (now-self._last_time)>self._cooldown:
                        self._last_gesture=gesture; self._last_time=now
                        if self.on_gesture:
                            try: self.on_gesture(gesture,action)
                            except Exception as e: print(f"[Gesture] {e}")
                else:
                    if self._last_gesture!="":
                        self._last_gesture=""
                        if self.on_gesture:
                            try: self.on_gesture("--","none")
                            except: pass
                elapsed=time.time()-t0
                if interval-elapsed>0: time.sleep(interval-elapsed)
        cap.release()
