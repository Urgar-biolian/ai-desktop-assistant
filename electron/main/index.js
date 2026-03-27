const { app, BrowserWindow, ipcMain, Tray, Menu, nativeImage } = require('electron');
const path = require('path');
const { spawn } = require('child_process');
const axios = require('axios');
const fs = require('fs');

let mainWindow;
let tray;
let pythonProcess;

const PYTHON_API_URL = 'http://127.0.0.1:11435';

function startPythonBackend() {
  const scriptPath = path.join(__dirname, '../../python/main.py');
  
  // 使用 conda 虚拟环境 'my_ai' 的 python 解释器
  // 注意：Windows 下通常是 envs/name/python.exe
  const pythonExecutable = 'D:\\anaconda3\\envs\\my_ai\\python.exe';

  // 检查 Python 路径是否存在 (可选，但在开发中很有用)
  const fs = require('fs');
  if (!fs.existsSync(pythonExecutable)) {
    console.error(`Python executable not found at: ${pythonExecutable}`);
    // Fallback 到系统 python，或者直接抛错
    return;
  }

  pythonProcess = spawn(pythonExecutable, [scriptPath]);

  pythonProcess.stdout.on('data', (data) => {
    // 过滤掉普通的访问日志，避免终端刷屏卡顿
    const output = data.toString();
    if (output.includes('ERROR') || output.includes('Uvicorn running')) {
      console.log(`[Python]: ${output.trim()}`);
    }
    // 其他 info 日志忽略，或者可以写入文件而不是终端
  });

  pythonProcess.stderr.on('data', (data) => {
    const output = data.toString();
    // Uvicorn 的 INFO 日志也走 stderr，需要区分处理
    if (output.includes('Error') || output.includes('Exception') || output.includes('Traceback')) {
        console.error(`[Python Error]: ${output.trim()}`);
    } else {
        // 普通日志，可以选择不打印，或者作为 Log 打印
        // console.log(`[Python Log]: ${output.trim()}`);
    }
  });
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 350,
    height: 600,
    frame: false, // 无边框
    transparent: true, // 透明
    alwaysOnTop: true, // 置顶
    skipTaskbar: true, // 不显示在任务栏
    webPreferences: {
      preload: path.join(__dirname, '../preload/index.js'),
      nodeIntegration: false,
      contextIsolation: true,
    },
  });

  // 加载 React 开发服务或构建文件
  // 暂时直接加载本地 HTML 做 MVP
  mainWindow.loadFile(path.join(__dirname, '../renderer/index.html'));
  
  // 默认打开 DevTools 方便调试
  mainWindow.webContents.openDevTools({ mode: 'detach' });

  // 托盘
  // 尝试加载图标，如果路径乱码导致失败，则降级处理
  try {
    const iconPath = path.join(__dirname, '../../assets/icon.png');
    // 使用 fs 读取 Buffer 创建图标，规避 Electron 原生路径解析的潜在编码问题
    const iconBuffer = fs.readFileSync(iconPath);
    const icon = nativeImage.createFromBuffer(iconBuffer);
    
    tray = new Tray(icon); 
    const contextMenu = Menu.buildFromTemplate([
      { label: '打开调试', click: () => mainWindow.webContents.openDevTools({ mode: 'detach' }) },
      { label: '退出', click: () => app.quit() },
    ]);
    tray.setToolTip('AI 桌宠助手');
    tray.setContextMenu(contextMenu);
  } catch (err) {
    console.warn("Failed to create tray icon:", err.message);
  }
}

app.whenReady().then(() => {
  startPythonBackend();
  createWindow();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

app.on('will-quit', () => {
  if (pythonProcess) pythonProcess.kill();
});

// IPC 监听：前端请求对话 (支持流式)
ipcMain.handle('chat-stream', async (event, message) => {
  try {
    const response = await axios.post(`${PYTHON_API_URL}/v1/chat/stream`, 
      { message }, 
      { responseType: 'stream' }
    );

    const stream = response.data;
    stream.on('data', (chunk) => {
      // 这里的 chunk 可能是多个 SSE 消息的粘包，需要简单处理
      const lines = chunk.toString().split('\n\n');
      for (const line of lines) {
        if (line.startsWith('data: ')) {
          const dataStr = line.replace('data: ', '').trim();
          if (dataStr === '[DONE]') {
            event.sender.send('chat-stream-reply', { done: true });
          } else {
            try {
              const data = JSON.parse(dataStr);
              if (data.token) {
                event.sender.send('chat-stream-reply', { token: data.token });
              }
            } catch (e) {
              // 忽略解析错误
            }
          }
        }
      }
    });

    stream.on('end', () => {
      event.sender.send('chat-stream-reply', { done: true });
    });

  } catch (error) {
    console.error('API Error:', error);
    event.sender.send('chat-stream-reply', { error: '无法连接到 AI 服务' });
  }
});
