import os
import platform
import pyautogui
import requests
import subprocess

def open_app(app_name: str):
    """打开常见应用"""
    system = platform.system()
    app_name = app_name.lower()
    
    try:
        if system == "Windows":
            # 常见应用映射
            app_map = {
                "browser": "msedge",
                "edge": "msedge",
                "chrome": "chrome",
                "calculator": "calc",
                "notepad": "notepad",
                "explorer": "explorer",
                "cmd": "cmd",
                "music": "cloudmusic.exe" # 假设是网易云，这里可能需要绝对路径，暂用通用名称
            }
            
            target = app_map.get(app_name, app_name)
            os.system(f"start {target}")
            return f"Opening {target}..."
            
        elif system == "Darwin": # macOS
            os.system(f"open -a {app_name}")
            return f"Opening {app_name}..."
            
        return "Unsupported system"
    except Exception as e:
        return f"Error opening app: {str(e)}"

def control_volume(action: str):
    """控制音量: up, down, mute"""
    try:
        if action == "up":
            for _ in range(5): # 增加幅度大一点
                pyautogui.press("volumeup")
            return "Volume increased"
        elif action == "down":
            for _ in range(5):
                pyautogui.press("volumedown")
            return "Volume decreased"
        elif action == "mute":
            pyautogui.press("volumemute")
            return "Volume muted"
        return "Unknown volume action"
    except Exception as e:
        return f"Error controlling volume: {str(e)}"

def get_weather(city: str = "Beijing"):
    """查询天气 (wttr.in)"""
    try:
        # 使用 wttr.in 的简洁格式
        url = f"https://wttr.in/{city}?format=%C+%t"
        res = requests.get(url)
        if res.status_code == 200:
            return f"Weather in {city}: {res.text.strip()}"
        return "Failed to fetch weather"
    except Exception as e:
        return f"Weather error: {str(e)}"

# 工具分发器
TOOLS = {
    "open_app": open_app,
    "volume": control_volume,
    "weather": get_weather
}

def execute_tool(tool_name: str, args: str):
    if tool_name in TOOLS:
        return TOOLS[tool_name](args)
    return f"Tool '{tool_name}' not found"
