"""
enrol_face.py - standalone face enrolment for SUNDAY
Run: python enrol_face.py
"""
import cv2, pickle, pathlib, numpy as np, time

SAVE_DIR=pathlib.Path("data"); SAVE_FILE=SAVE_DIR/"master_face.pkl"; SAMPLES=40

def enrol():
    SAVE_DIR.mkdir(exist_ok=True)
    detector=cv2.CascadeClassifier(cv2.data.haarcascades+"haarcascade_frontalface_default.xml")
    cap=cv2.VideoCapture(0)
    if not cap.isOpened(): print("[ENROL] Camera not available."); return
    print("[ENROL] Look at the camera. Press Q to quit.\n")
    faces=[]; 
    while len(faces)<SAMPLES:
        ret,frame=cap.read()
        if not ret: time.sleep(0.05); continue
        display=frame.copy(); gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
        dets=detector.detectMultiScale(gray,1.1,5,minSize=(80,80))
        if len(dets)>0:
            x,y,w,h=dets[0]; face=cv2.resize(frame[y:y+h,x:x+w],(128,128))
            faces.append(face)
            cv2.rectangle(display,(x,y),(x+w,y+h),(0,255,100),2)
            cv2.putText(display,f"Collecting {len(faces)}/{SAMPLES}",(x,y-10),cv2.FONT_HERSHEY_SIMPLEX,0.6,(0,255,100),2)
        else:
            cv2.putText(display,"No face - move closer",(20,40),cv2.FONT_HERSHEY_SIMPLEX,0.6,(0,100,255),2)
        print(f"\r[{'#'*len(faces)}{' '*(SAMPLES-len(faces))}] {len(faces)}/{SAMPLES}",end="",flush=True)
        cv2.imshow("SUNDAY Face Enrolment",display)
        if cv2.waitKey(1)&0xFF==ord("q"): break
    cap.release(); cv2.destroyAllWindows(); print()
    if len(faces)<10: print(f"[ENROL] Not enough samples. Try better lighting."); return
    data={"samples":faces,"median":np.median(faces,axis=0).astype(np.uint8),"count":len(faces),"enrolled_at":time.strftime("%Y-%m-%d %H:%M:%S")}
    pickle.dump(data,open(SAVE_FILE,"wb"))
    print(f"[ENROL] Face enrolled - {len(faces)} samples saved to {SAVE_FILE}")

if __name__=="__main__": enrol()
