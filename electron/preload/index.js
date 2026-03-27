const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('api', {
  sendChat: (message) => ipcRenderer.invoke('chat-message', message),
  
  // 聊天流式回复监听
  onChatStreamReply: (callback) => {
    ipcRenderer.on('chat-stream-reply', (event, data) => callback(data));
    // 允许前端手动触发回调 (用于绕过 IPC 的 fetch 调用)
    window.triggerChatReply = callback; 
  },
  // 暴露一个手动触发器，供前端 fetch 逻辑调用
  triggerChatReply: (data) => {
      if (window.triggerChatReply) window.triggerChatReply(data);
  },
  startChatStream: (message) => ipcRenderer.send('start-chat-stream', message),
});
