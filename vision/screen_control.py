"""
vision/screen_control.py - SUNDAY screen and system control
"""
import os, subprocess, time, webbrowser
from pathlib import Path
from datetime import datetime
import pyautogui, pyperclip
from PIL import ImageGrab

pyautogui.FAILSAFE=True; pyautogui.PAUSE=0.05

def take_screenshot(save_dir="logs"):
    Path(save_dir).mkdir(parents=True,exist_ok=True)
    ts=datetime.now().strftime("%Y%m%d_%H%M%S")
    path=str(Path(save_dir)/f"screenshot_{ts}.png")
    ImageGrab.grab().save(path); print(f"[Screen] Screenshot -> {path}"); return path

def move_to(x,y,duration=0.3): pyautogui.moveTo(x,y,duration=duration)
def click(x=None,y=None,button="left"):
    if x is not None: pyautogui.click(x,y,button=button)
    else: pyautogui.click(button=button)
def double_click(x=None,y=None):
    if x is not None: pyautogui.doubleClick(x,y)
    else: pyautogui.doubleClick()
def scroll(direction="down",amount=3):
    pyautogui.scroll(-amount if direction=="down" else amount)
def type_text(text,interval=0.03): pyautogui.write(text,interval=interval)
def press_key(*keys):
    if len(keys)==1: pyautogui.press(keys[0])
    else: pyautogui.hotkey(*keys)
def copy_to_clipboard(text): pyperclip.copy(text)
def get_clipboard(): return pyperclip.paste()
def open_url(url): webbrowser.open(url)
def run_command(cmd): subprocess.Popen(cmd,shell=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def lock_screen(): run_command("rundll32.exe user32.dll,LockWorkStation")
def get_screen_size(): return pyautogui.size()
def get_cursor_pos(): return pyautogui.position()

def handle_gesture_action(action,context=None):
    if action=="screenshot": return take_screenshot()
    elif action=="scroll_up": scroll("up",5)
    elif action=="scroll_down": scroll("down",5)
    elif action=="confirm": press_key("enter")
    elif action=="cancel": press_key("escape")

if __name__=="__main__":
    print(f"Screen: {get_screen_size()}, Cursor: {get_cursor_pos()}")
    take_screenshot(); print("Screen control OK")
