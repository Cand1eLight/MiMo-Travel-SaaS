"use client";

import { useEffect, useRef, useState } from "react";
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import dynamic from "next/dynamic";

// 强制切断 SSR，并在地图加载期间显示赛博占位符
const MapEngine = dynamic(() => import("../components/MapEngine"), {
  ssr: false,
  loading: () => (
    <div className="w-full h-full flex items-center justify-center bg-[#0a0a0c] text-cyan-500 animate-pulse font-bold tracking-widest">
      [ SYSTEM: INITIATING GIS SATELLITE LINK... ]
    </div>
  ),
});

export default function Page() {
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<any[]>([]);
  const [routeLegs, setRouteLegs] = useState<{ mode: string; dense_path: number[][] }[]>([]);
  const routeLegsRef = useRef<{ mode: string; dense_path: number[][]; from_name?: string; to_name?: string; distance_m?: number; duration_min?: number }[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  // 自动滚动到最新消息
  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };
  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  // 发送请求与 SSE 流式解析
  const handleSubmit = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!input.trim() || isLoading) return;

    const newUserMsg = { role: "user", content: input };
    setMessages((prev) => [...prev, newUserMsg]);
    setInput("");
    setIsLoading(true);

    try {
      const res = await fetch("http://localhost:8000/api/v1/travel/plan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ user_query: input, messages: [...messages, newUserMsg] }),
      });

      if (!res.body) throw new Error("No response body");
      const reader = res.body.getReader();
      const decoder = new TextDecoder("utf-8");

      // 添加一个空的 AI 回复气泡，准备接收流式数据
      setMessages((prev) => [...prev, { role: "assistant", content: "", statusLogs: [] }]);

      let assistantContent = "";
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        // 只处理已经完整接收的行（以换行符结尾），最后一段不完整的残片
        // 留在 buffer 里等待下一次 read() 补全，防止大体积 map_data 帧被
        // TCP 分片截断导致 JSON.parse 静默失败。
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";

        for (const line of lines) {
          if (line.startsWith("data: ")) {
            const dataStr = line.slice(6).trim();
            if (!dataStr || dataStr === "[DONE]") continue;

            try {
              const data = JSON.parse(dataStr);

              if (data.type === "chunk") {
                assistantContent += data.content;
                setMessages((prev) => {
                  const newMsgs = [...prev];
                  newMsgs[newMsgs.length - 1].content = assistantContent;
                  return newMsgs;
                });
              } else if (data.type === "status") {
                setMessages((prev) => {
                  const newMsgs = [...prev];
                  const currentMsg = newMsgs[newMsgs.length - 1];
                  if (!currentMsg.statusLogs) currentMsg.statusLogs = [];
                  currentMsg.statusLogs.push(data.content);
                  return newMsgs;
                });
              } else if (data.type === "map_data") {
                console.log("[SSE] map_data received:", data.legs?.length, "legs");
                // 只在明确收到 map_data 时更新 routeLegs，且仅当 legs 非空
                if (data.legs && data.legs.length > 0) {
                  routeLegsRef.current = data.legs;
                  setRouteLegs(data.legs);
                }
              }
            } catch (err) {
              // 只忽略真正截断的 JSON，其他错误打印出来
              if (dataStr.length > 100) {
                console.warn("[SSE] JSON parse failed (possibly truncated):", (err as Error).message);
              }
            }
          }
        }
      }
    } catch (error) {
      console.error("请求失败:", error);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="flex w-full h-screen bg-neutral-950 overflow-hidden font-mono text-sm">

      {/* 左舷 (Left Terminal): 极客终端 */}
      <div className="w-[400px] flex-shrink-0 flex flex-col border-r border-purple-900/50 bg-[#0a0a0a] z-10 shadow-[4px_0_24px_rgba(0,0,0,0.8)] relative">

        {/* 顶部标题栏 */}
        <div className="h-12 border-b border-purple-900/50 flex items-center px-4 bg-[#050505]">
          <span className="font-bold tracking-widest bg-gradient-to-r from-cyan-400 to-purple-500 text-transparent bg-clip-text">MIMO_ENGINE // HUD</span>
          <span className="ml-auto text-xs text-cyan-600 animate-pulse">ONLINE</span>
        </div>

        {/* 消息滚动区 */}
        <div className="flex-1 overflow-y-auto p-4 space-y-6">
          {messages.map((msg, idx) => (
            <div key={idx} className={`flex flex-col ${msg.role === "user" ? "items-end" : "items-start"}`}>
              {/* AI 状态帧渲染 (⚙️ 正在调用...) */}
              {msg.role === "assistant" && msg.statusLogs && msg.statusLogs.map((log: string, i: number) => (
                <div key={i} className="text-cyan-400 text-xs mb-2 bg-purple-900/20 px-2 py-1 rounded border border-purple-800/40">
                  {log}
                </div>
              ))}

              {/* 聊天气泡 (已修复 Markdown 渲染) */}
              <div className={`max-w-[90%] p-4 rounded-md ${
                msg.role === "user"
                  ? "bg-neutral-800 text-cyan-100 border border-purple-900/50 shadow-md"
                  : "bg-transparent text-neutral-300"
              }`}>
                {msg.role === "assistant" ? (
                  <div className="prose prose-invert prose-sm max-w-none prose-p:leading-relaxed prose-strong:text-cyan-400 prose-ul:list-disc prose-ol:list-decimal prose-li:marker:text-purple-500">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>
                      {msg.content}
                    </ReactMarkdown>
                  </div>
                ) : (
                  <div className="whitespace-pre-wrap">{msg.content}</div>
                )}

                {/* 模拟打字机光标 */}
                {msg.role === "assistant" && isLoading && idx === messages.length - 1 && (
                  <span className="inline-block w-2 h-4 bg-gradient-to-r from-cyan-400 to-purple-500 animate-pulse ml-1 align-middle"></span>
                )}
              </div>
            </div>
          ))}
          <div ref={messagesEndRef} />
        </div>

        {/* 底部输入框 (已修复对比度与刺眼问题) */}
        <div className="p-4 border-t border-purple-900/50 bg-[#0a0a0c]">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onInput={(e) => {
              e.currentTarget.style.height = 'auto';
              e.currentTarget.style.height = `${Math.min(e.currentTarget.scrollHeight, 120)}px`;
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                handleSubmit();
              }
            }}
            rows={1}
            disabled={isLoading}
            className="w-full bg-[#13131a] text-cyan-300 placeholder-neutral-500 focus:outline-none resize-none overflow-y-auto py-3 px-4 rounded-md border border-purple-900/50 focus:border-cyan-500/50 transition-colors shadow-inner scrollbar-thin"
            placeholder="输入指令 (如: 我从上海出发，带了行李箱)..."
          />
        </div>
      </div>

      {/* 右舷 (Right GIS View): 动态地图 */}
      <div className="flex-1 relative bg-neutral-900">
        <MapEngine routeLegs={routeLegs} />
      </div>

    </div>
  );
}
