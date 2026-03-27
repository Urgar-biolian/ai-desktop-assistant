import os
import sys

# 修复 OpenMP 冲突问题
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
# 配置 Hugging Face 镜像源 (解决国内下载失败问题)
os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn
import os
import sys
import requests
import json
import edge_tts
import uuid
from faster_whisper import WhisperModel
from fastapi import UploadFile, File

# 添加当前目录到 path 以便导入
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from core.database import get_core_memory, set_core_memory, get_recent_history, add_history, clear_history
from core.tools import execute_tool

app = FastAPI(title="AI Assistant Backend")

# 允许跨域 (解决前端 fetch 报错)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 音频缓存目录
AUDIO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio_cache")
if not os.path.exists(AUDIO_DIR):
    os.makedirs(AUDIO_DIR)

# 初始化 Whisper 模型 (lazy load，或者启动时加载)
# 使用 tiny 模型以保证极致速度，或者 base
# device="cuda" if available, else "cpu"
# 为了稳定性，我们可以在第一次调用时加载，或者现在加载
stt_model = None

def get_stt_model():
    global stt_model
    if stt_model is None:
        # 使用 tiny 模型，速度最快，显存占用极低
        # 如果需要更高精度，可改为 "base" 或 "small"
        try:
            print("Loading Whisper model (tiny)...")
            stt_model = WhisperModel("tiny", device="cuda", compute_type="float16")
        except Exception as e:
            print(f"Failed to load Whisper on GPU, falling back to CPU: {e}")
            stt_model = WhisperModel("tiny", device="cpu", compute_type="int8")
    return stt_model

class ChatRequest(BaseModel):
    message: str
    role: str = "user" # 默认为 user，但允许传入 tool
    model: str = "deepseek-r1:1.5b"

class TTSRequest(BaseModel):
    text: str
    voice: str = "zh-CN-XiaoxiaoNeural" # 默认女声

class ToolRequest(BaseModel):
    tool: str
    args: str

@app.post("/v1/tools/execute")
async def run_tool(request: ToolRequest):
    result = execute_tool(request.tool, request.args)
    return {"result": result}

@app.get("/healthz")
async def health_check():
    return {"status": "ok", "service": "python-backend"}

@app.post("/v1/chat/stream")
async def chat_stream(request: ChatRequest):
    # 1. 保存消息 (如果是工具结果，role 为 tool)
    add_history(request.role, request.message)

    # 2. 构建 Prompt (System + History + User)
    # 获取记忆（例如用户称呼）
    user_name = get_core_memory("user_name") or "主人"
    
    system_prompt = f"""你是一个运行在本地的AI桌宠助手。
你的名字叫“小助理”。用户叫你“{user_name}”。
请用简短、可爱、有情感的语气回复。
不要长篇大论，尽量像朋友聊天一样。

# 动作控制协议
你有一个 Live2D 虚拟形象。当你想要表达情感或动作时，请在回复的末尾加上 XML 动作标签：<action>动作名</action>。
支持的动作名：
- TapBody: 害羞 / 互动 / 开心
- FlickHead: 点头 / 同意 / 思考
- Shake: 摇头 / 拒绝 / 生气
- Idle: 恢复默认状态

# 系统控制协议
你可以通过输出 XML 命令标签来控制用户的电脑：<cmd>工具名:参数</cmd>。
支持的工具：
- open_app:arg  (例如: <cmd>open_app:chrome</cmd>, <cmd>open_app:music</cmd>, <cmd>open_app:notepad</cmd>)
- volume:arg    (例如: <cmd>volume:up</cmd>, <cmd>volume:down</cmd>, <cmd>volume:mute</cmd>)
- weather:arg   (例如: <cmd>weather:Shanghai</cmd>)

示例：
用户：打开浏览器。
你：好的，正在为你打开浏览器！ <action>FlickHead</action> <cmd>open_app:browser</cmd>
用户：把声音调大点。
你：没问题，音量已调大。 <cmd>volume:up</cmd>
用户：今天上海天气怎么样？
你：我来查查上海的天气... <cmd>weather:Shanghai</cmd>
"""
    
    # 获取最近历史 (比如最近 6 条，保留上下文)
    history = get_recent_history(limit=6)
    
    # 拼接 Ollama 格式的消息列表
    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(history)
    # 注意：history里已经包含了本次 user message (如果 add_history 包含它)
    # 但为了防止重复或顺序问题，通常我们只取历史里的前 N-1 条，或者干脆只把 history 当 context
    # 这里简单起见：history 已经包含最新一条 user message

    def generate():
        full_response = ""
        try:
            ollama_url = "http://127.0.0.1:11434/api/chat" # 注意这里改用了 /api/chat 接口以支持 messages 格式
            payload = {
                "model": request.model,
                "messages": messages, # 使用 chat 接口
                "stream": True,
                "keep_alive": 0
            }
            
            with requests.post(ollama_url, json=payload, stream=True) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if line:
                        try:
                            json_data = json.loads(line.decode('utf-8'))
                            # Chat 接口返回的是 message.content
                            if "message" in json_data and "content" in json_data["message"]:
                                token = json_data["message"]["content"]
                                full_response += token
                                yield f"data: {json.dumps({'token': token})}\n\n"
                            
                            if json_data.get("done"):
                                # 对话结束，保存 AI 回复到历史
                                add_history("assistant", full_response)
                                yield "data: [DONE]\n\n"
                        except json.JSONDecodeError:
                            continue
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")

@app.post("/v1/memory/set_name")
async def set_name(name: str):
    set_core_memory("user_name", name)
    return {"status": "ok", "name": name}

@app.post("/v1/memory/clear")
async def clear_memory():
    clear_history()
    return {"status": "ok", "message": "History cleared"}

@app.post("/v1/audio/tts")
async def generate_tts(request: TTSRequest):
    try:
        if not request.text.strip():
            raise HTTPException(status_code=400, detail="Text cannot be empty")

        # 生成唯一文件名
        filename = f"{uuid.uuid4()}.mp3"
        file_path = os.path.join(AUDIO_DIR, filename)
        
        communicate = edge_tts.Communicate(request.text, request.voice)
        await communicate.save(file_path)
        
        # 返回音频文件 URL (这里直接返回文件内容流，或者文件路径)
        # 为了简单，我们提供一个 get 接口来获取文件，这里返回文件名
        return {"audio_url": f"http://127.0.0.1:11435/v1/audio/file/{filename}"}
    except Exception as e:
        print(f"TTS Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/v1/audio/file/{filename}")
async def get_audio_file(filename: str):
    file_path = os.path.join(AUDIO_DIR, filename)
    if os.path.exists(file_path):
        return FileResponse(file_path)
    raise HTTPException(status_code=404, detail="File not found")

@app.post("/v1/audio/transcribe")
async def transcribe_audio(file: UploadFile = File(...)):
    try:
        # 保存上传的临时文件
        filename = f"{uuid.uuid4()}.wav" # 假设是 wav 或 webm，whisper 都能处理
        file_path = os.path.join(AUDIO_DIR, filename)
        
        print(f"Receiving audio file: {filename}, size: {file.size} bytes (approx)")

        with open(file_path, "wb") as buffer:
            content = await file.read()
            buffer.write(content)
            print(f"Saved audio file to: {file_path}, bytes: {len(content)}")
            
        # 调用模型识别
        print("Loading/Getting Whisper model...")
        model = get_stt_model()
        
        print("Starting transcription...")
        segments, info = model.transcribe(file_path, beam_size=5, language="zh")
        
        text = ""
        for segment in segments:
            text += segment.text
        
        print(f"Transcription result: {text}")

        # 清理临时文件 (可选)
        # os.remove(file_path)
        
        return {"text": text.strip()}
    except Exception as e:
        print(f"STT Error: {e}")
        # 打印完整的 traceback 以便排查
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

# 废弃旧接口，保留占位
@app.post("/v1/chat")
async def chat(request: ChatRequest):
    return {"error": "Please use /v1/chat/stream"}

if __name__ == "__main__":
    # 监听本地 127.0.0.1:11435 (避开 Ollama 默认端口 11434)
    uvicorn.run(app, host="127.0.0.1", port=11435)
