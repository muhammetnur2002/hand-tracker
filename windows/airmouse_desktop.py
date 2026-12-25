"""El Air Mouse Desktop — Windows 10/11, Python 3.11 x64.
Local, CPU-based hand tracking. No browser, network server or video upload.
"""
import ctypes
import math
import sys
import threading
import time
import tkinter as tk

EDGES = ((0,1),(1,2),(2,3),(3,4),(0,5),(5,6),(6,7),(7,8),
         (5,9),(9,10),(10,11),(11,12),(9,13),(13,14),(14,15),(15,16),
         (13,17),(17,18),(18,19),(19,20),(0,17))


def dist(a, b):
    return math.hypot(a[0]-b[0], a[1]-b[1])


class Gesture:
    """Screen-normalized pointer, scale-relative pinch, debounce and hysteresis."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.pointer = None
        self.last = None
        self.anchor = None
        self.candidate = None
        self.closed = False
        self.drag = False
        self.open_ready = False
        self.since = 0
        self.cooldown = 0

    def update(self, p, w, h, now, single=False):
        scale = max(dist(p[0], p[9]), dist(p[5], p[17]), 1)
        ratio = dist(p[4], p[8])/scale
        # The PIP/MCP contribution reduces movement when the fingertip bends.
        x = .65*p[8][0]+.25*p[6][0]+.10*p[5][0]
        y = .65*p[8][1]+.25*p[6][1]+.10*p[5][1]
        target = (max(0,min(1,(x/w-.12)/.76)), max(0,min(1,(y/h-.12)/.76)))
        if self.pointer is None:
            self.pointer = target
        dt = min(.1,max(.008, now-(self.last if self.last is not None else now-.03)))
        self.last = now
        dx,dy = target[0]-self.pointer[0],target[1]-self.pointer[1]
        d=math.hypot(dx,dy)
        dead=.010
        if d>dead:
            gain=1-math.exp(-dt/(.18 if d<.08 else .075))
            step=(d-dead)*gain/d
            self.pointer=(self.pointer[0]+dx*step,self.pointer[1]+dy*step)
        if ratio>.43 and not self.closed:
            self.open_ready=True
        wants_closed=ratio<(.43 if self.closed else .25)
        event="move"
        if wants_closed!=self.closed:
            if self.candidate!=wants_closed:
                self.candidate=wants_closed
                self.candidate_since=now
            elif now-self.candidate_since>=.045:
                self.candidate=None
                if wants_closed:
                    if self.open_ready and now>=self.cooldown:
                        self.closed=True
                        self.since=now
                        self.anchor=self.pointer
                        self.drag=False
                        self.open_ready=False
                else:
                    self.closed=False
                    self.open_ready=True
                    if self.anchor is not None:
                        if self.drag:
                            event="up"
                        elif now-self.since<=.65:
                            event="click" if single else "double"
                            self.cooldown=now+.30
                        self.pointer=self.pointer if self.drag else self.anchor
                        self.anchor=None
                        self.drag=False
                    return event,self.pointer
        else:
            self.candidate=None
        if self.closed and self.anchor is not None:
            if not self.drag and now-self.since>=.50 and dist(target,self.anchor)>.075:
                self.drag=True
                event="down"
            elif not self.drag:
                return "move",self.anchor
        return event,self.pointer


class Mouse:
    def __init__(self, user):
        self.user=user
        self.lock=threading.RLock()
        self.armed=False
        self.down=False
        self.last=0.0
        self.epoch=0

    def release(self):
        if self.down:
            self.user.mouse_event(4,0,0,0,0)
            self.down=False

    def arm(self, enabled):
        with self.lock:
            self.release()
            self.armed=enabled
            self.epoch+=1
            self.last=time.monotonic()

    def lose(self):
        with self.lock:
            self.release()

    def apply(self, event, point, epoch):
        with self.lock:
            if not self.armed or self.epoch!=epoch:
                return
            self.last=time.monotonic()
            w,h=self.user.GetSystemMetrics(0),self.user.GetSystemMetrics(1)
            if not self.user.SetCursorPos(round(point[0]*(w-1)),round(point[1]*(h-1))):
                self.arm(False)
                return
            if event=="down" and not self.down:
                self.user.mouse_event(2,0,0,0,0)
                self.down=True
            elif event=="up":
                self.release()
            elif event in ("click","double"):
                self.release()
                for i in range(2 if event=="double" else 1):
                    if i:
                        time.sleep(.065)
                    if self.user.GetAsyncKeyState(0x1B)&0x8000:
                        self.arm(False)
                        break
                    self.user.mouse_event(2,0,0,0,0)
                    self.down=True
                    self.release()


def main():
    if sys.platform!="win32":
        raise SystemExit("Windows 10/11 only.")
    import cv2
    import mediapipe as mp
    from PIL import Image, ImageTk
    user=ctypes.windll.user32
    try:
        user.SetProcessDPIAware()
    except Exception:
        pass
    mouse=Mouse(user)
    stop=threading.Event()
    frame_lock=threading.Lock()
    shared={"image":None,"points":None,"size":(640,480),"status":"Запуск камеры…","fps":0.0,"seen":False}
    prefs={"single":False}
    def publish(**values):
        with frame_lock:
            shared.update(values)
    def capture():
        cap=None
        gesture=Gesture()
        last_hand=None
        epoch=-1
        last_seen=0
        fps=0.0
        previous=time.monotonic()
        try:
            camera_index=int(sys.argv[1]) if len(sys.argv)>1 else 0
            cap=cv2.VideoCapture(camera_index,cv2.CAP_DSHOW)
            if not cap.isOpened():
                cap.release()
                cap=cv2.VideoCapture(camera_index)
            if not cap.isOpened():
                raise RuntimeError("Камера недоступна. Закройте Safari/браузер и другие приложения камеры.")
            cap.set(cv2.CAP_PROP_FRAME_WIDTH,640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT,480)
            with mp.solutions.hands.Hands(static_image_mode=False,max_num_hands=1,model_complexity=0,
                    min_detection_confidence=.65,min_tracking_confidence=.65) as hands:
                failures=0
                while not stop.is_set():
                    ok,frame=cap.read()
                    if not ok:
                        mouse.lose();gesture.reset()
                        failures+=1
                        if failures>=20: raise RuntimeError("Камера перестала отдавать кадры.")
                        stop.wait(.05)
                        continue
                    failures=0
                    frame=cv2.flip(frame,1)
                    rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
                    h,w=rgb.shape[:2]
                    result=hands.process(rgb)
                    now=time.monotonic()
                    fps=.9*fps+.1/(max(.001,now-previous));previous=now
                    p=None
                    if result.multi_hand_landmarks:
                        p=[(v.x*w,v.y*h) for v in result.multi_hand_landmarks[0].landmark]
                    with mouse.lock:
                        active, current_epoch=mouse.armed,mouse.epoch
                    if epoch!=current_epoch or now-last_seen>.22:
                        gesture.reset();last_hand=None;mouse.lose();epoch=current_epoch
                    if p:
                        center=p[9]
                        if last_hand and dist(center,last_hand)>.22*w:
                            gesture.reset();mouse.lose()
                        last_hand=center;last_seen=now
                        if active:
                            event,point=gesture.update(p,w,h,now,prefs["single"])
                            mouse.apply(event,point,epoch)
                    else:
                        mouse.lose();gesture.reset();last_hand=None
                    publish(image=rgb,points=p,size=(w,h),seen=p is not None,
                            fps=fps,status="Рука найдена" if p else "Покажите руку")
        except Exception as e:
            mouse.arm(False)
            publish(image=None,points=None,seen=False,status="Ошибка: "+str(e))
        finally:
            mouse.arm(False)
            if cap is not None: cap.release()

    def watchdog():
        old=False
        while not stop.wait(.025):
            pressed=bool(user.GetAsyncKeyState(0x77)&0x8000) # F8
            if pressed and not old:
                with frame_lock:
                    ready=shared["seen"]
                if mouse.armed: mouse.arm(False)
                elif ready: mouse.arm(True)
            old=pressed
            if user.GetAsyncKeyState(0x1B)&0x8000:
                if mouse.armed: mouse.arm(False)
            with mouse.lock:
                if mouse.armed and time.monotonic()-mouse.last>.4:
                    mouse.arm(False)

    root=tk.Tk()
    root.title("El Air Mouse · Desktop 1.0")
    root.geometry("480x485")
    root.configure(bg="#101820")
    root.minsize(320,270)
    title=tk.Label(root,text="El · Air Mouse",font=("Segoe UI",18,"bold"),bg="#101820",fg="#ff8c43")
    title.pack(pady=(12,3))
    status=tk.Label(root,text="Запуск камеры…",bg="#101820",fg="white",wraplength=390)
    status.pack(pady=5)
    buttons=tk.Frame(root,bg="#101820");buttons.pack(pady=4)
    mode=tk.StringVar(value="skeleton")
    for value,label in (("camera","Камера"),("skeleton","Рука"),("cursor","Курсор")):
        tk.Radiobutton(buttons,text=label,variable=mode,value=value,indicatoron=False,padx=10,pady=5).pack(side="left",padx=2)
    canvas=tk.Canvas(root,bg="#080e15",highlightthickness=0,height=220)
    canvas.pack(fill="both",expand=True,padx=12,pady=6)
    single=tk.BooleanVar(value=False)
    tk.Checkbutton(root,text="Обычный щелчок (вместо двойного)",variable=single,
                   command=lambda:prefs.update(single=single.get()),bg="#101820",fg="white",
                   selectcolor="#101820",activebackground="#101820",activeforeground="white").pack()
    top=tk.BooleanVar(value=False)
    tk.Checkbutton(root,text="Поверх окон",variable=top,command=lambda:root.attributes("-topmost",top.get()),
                   bg="#101820",fg="white",selectcolor="#101820",activebackground="#101820",activeforeground="white").pack()
    actions=tk.Frame(root,bg="#101820");actions.pack(pady=6)
    def arm_toggle():
        with frame_lock: ready=shared["seen"]
        if mouse.armed: mouse.arm(False)
        elif ready: mouse.arm(True)
    arm_button=tk.Button(actions,text="Включить · F8",command=arm_toggle,bg="#ff8c43",padx=8)
    arm_button.pack(side="left",padx=4)
    tk.Button(actions,text="Свернуть",command=root.iconify,padx=8).pack(side="left",padx=4)
    tk.Label(root,text="F8 — включить/выключить · Esc — остановить\nОдин короткий щипок — двойной клик. Удержание + движение — перетащить.",
             wraplength=430,bg="#101820",fg="#c7d5de",font=("Segoe UI",9)).pack(pady=(0,8))
    def close():
        stop.set()
        mouse.arm(False)
        root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    threading.Thread(target=capture,daemon=True).start()
    threading.Thread(target=watchdog,daemon=True).start()
    def refresh():
        with frame_lock: state=shared.copy()
        flag="Управление ВКЛ" if mouse.armed else "Управление ВЫКЛ"
        status.config(text=f"{flag} · {state['status']} · {state['fps']:.0f} FPS")
        arm_button.config(text="Выключить · F8" if mouse.armed else "Включить · F8")
        if root.state()!="iconic":
            canvas.delete("all")
            cw,ch=max(1,canvas.winfo_width()),max(1,canvas.winfo_height())
            w,h=state["size"];scale=min(cw/w,ch/h);ox=(cw-w*scale)/2;oy=(ch-h*scale)/2
            if mode.get()=="camera" and state["image"] is not None:
                image=Image.fromarray(state["image"]).resize((max(1,round(w*scale)),max(1,round(h*scale))))
                canvas.photo=ImageTk.PhotoImage(image)
                canvas.create_image(cw/2,ch/2,image=canvas.photo)
            p=state["points"]
            if p:
                pts=[(ox+x*scale,oy+y*scale) for x,y in p]
                if mode.get()!="cursor":
                    for a,b in EDGES: canvas.create_line(*pts[a],*pts[b],fill="#ff8c43",width=2)
                    for x,y in pts: canvas.create_oval(x-3,y-3,x+3,y+3,fill="white",outline="")
                x,y=pts[8];canvas.create_oval(x-10,y-10,x+10,y+10,outline="#43e2c6",width=3)
        root.after(40,refresh)
    root.after(40,refresh)
    try: root.mainloop()
    finally: stop.set();mouse.arm(False)

if __name__=="__main__":
    main()
