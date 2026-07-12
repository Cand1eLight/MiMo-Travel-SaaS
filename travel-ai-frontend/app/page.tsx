"use client";

import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import dynamic from "next/dynamic";
import { Moon, Send, Sun } from "lucide-react";

const MapEngine = dynamic(() => import("../components/MapEngine"), { ssr: false });

type PoiInfo = { name?: string; lng?: number | string; lat?: number | string; address?: string; type?: string; website?: string; photos?: Array<{ url?: string; title?: string }>; encyclopedia?: string; summary?: string };
type RouteLeg = { mode: string; dense_path: Array<[number, number]>; points?: Array<[number, number] | { lng?: number | string; lat?: number | string }>; from_name?: string; to_name?: string; from_poi?: PoiInfo; to_poi?: PoiInfo; distance_m?: number; duration_min?: number; cost_yuan?: number | string | null; transit_lines?: string[] };
type ChatMessage = { role: "user" | "assistant"; content: string; statusLogs?: string[] };

export default function Page() {
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [routeLegs, setRouteLegs] = useState<RouteLeg[]>([]);
  const routeLegsRef = useRef<RouteLeg[]>([]);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [isLoading, setIsLoading] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => { messagesEndRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages]);

  const handleSubmit = async (event?: React.FormEvent) => {
    event?.preventDefault();
    const query = input.trim();
    if (!query || isLoading) return;
    const userMessage: ChatMessage = { role: "user", content: query };
    const assistantMessage: ChatMessage = { role: "assistant", content: "", statusLogs: [] };
    setMessages((previous) => [...previous, userMessage, assistantMessage]);
    setInput("");
    setIsLoading(true);
    let assistantContent = "";
    const updateAssistant = (content: string) => setMessages((previous) => previous.map((message, index) => index === previous.length - 1 ? { ...message, content } : message));
    try {
      const response = await fetch("http://localhost:8000/api/v1/travel/plan", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ user_query: query, messages: [...messages, userMessage] }) });
      if (!response.ok || !response.body) throw new Error(`Backend request failed: ${response.status}`);
      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      const consume = (line: string) => {
        if (!line.startsWith("data: ")) return;
        const payload = line.slice(6).trim();
        if (!payload || payload === "[DONE]") return;
        try {
          const data = JSON.parse(payload);
          if (data.type === "chunk") {
            assistantContent += String(data.content || "");
            updateAssistant(assistantContent);
          } else if (data.type === "status") {
            setMessages((previous) => previous.map((message, index) => index === previous.length - 1 ? { ...message, statusLogs: [...(message.statusLogs || []), String(data.content || "")] } : message));
          } else if (data.type === "error") {
            assistantContent += `\n\n错误：${String(data.content || "后端处理失败")}`;
            updateAssistant(assistantContent);
          } else if (data.type === "map_data" && Array.isArray(data.legs) && data.legs.length > 0) {
            routeLegsRef.current = data.legs;
            setRouteLegs(data.legs);
          }
        } catch (error) {
          console.warn("[SSE] ignored malformed frame", error);
        }
      };
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const frames = buffer.split("\n\n");
        buffer = frames.pop() || "";
        frames.forEach((frame) => frame.split(/\r?\n/).forEach(consume));
      }
      if (buffer.trim()) buffer.split(/\r?\n/).forEach(consume);
    } catch (error) {
      assistantContent += `\n\n请求失败：${error instanceof Error ? error.message : "未知错误"}`;
      updateAssistant(assistantContent);
    } finally {
      setIsLoading(false);
    }
  };

  const dark = theme === "dark";
  return <div className={`flex h-screen w-full overflow-hidden font-mono text-sm transition-colors duration-500 ${dark ? "bg-[#050714] text-slate-100" : "bg-slate-100 text-slate-900"}`}>
    <div className={`relative z-10 flex w-full max-w-[400px] flex-shrink-0 flex-col border-r backdrop-blur-xl transition-colors duration-500 ${dark ? "border-cyan-400/20 bg-slate-950/80" : "border-indigo-200/70 bg-white/80"}`}>
      <div className={`flex h-14 items-center border-b px-4 ${dark ? "border-cyan-400/20" : "border-indigo-200/70"}`}><span className={`font-bold tracking-widest ${dark ? "text-cyan-300" : "text-indigo-700"}`}>MIMO_ENGINE // HUD</span><span className="ml-auto text-xs opacity-60">ONLINE</span></div>
      <div className="flex-1 space-y-6 overflow-y-auto p-4">{messages.map((message, index) => <div key={index} className={`flex flex-col ${message.role === "user" ? "items-end" : "items-start"}`}><div className={`max-w-[92%] rounded-2xl border p-4 shadow-lg backdrop-blur ${message.role === "user" ? (dark ? "border-purple-300/20 bg-gradient-to-br from-purple-500/25 to-cyan-500/10" : "border-indigo-200 bg-gradient-to-br from-indigo-50 to-purple-50") : (dark ? "border-cyan-300/10 bg-white/5" : "border-white/80 bg-white/65")}`}>{message.role === "assistant" && message.statusLogs?.map((log, logIndex) => <div key={logIndex} className="mb-2 text-xs opacity-70">{log}</div>)}{message.role === "assistant" ? <div className="prose prose-sm max-w-none dark:prose-invert"><ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown></div> : <div className="whitespace-pre-wrap">{message.content}</div>}{isLoading && index === messages.length - 1 && <span className="ml-1 inline-block h-4 w-2 animate-pulse bg-cyan-400 align-middle" />}</div></div>)}<div ref={messagesEndRef} /></div>
      <form onSubmit={(event) => void handleSubmit(event)} className={`m-3 flex items-end gap-2 rounded-2xl border p-2 shadow-xl backdrop-blur-xl ${dark ? "border-cyan-300/20 bg-slate-900/80" : "border-indigo-200 bg-white/80"}`}><textarea value={input} onChange={(event) => setInput(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void handleSubmit(); } }} disabled={isLoading} rows={2} className="min-w-0 flex-1 resize-none bg-transparent px-2 py-2 outline-none" placeholder="输入规划需求..." /><button type="submit" disabled={isLoading || !input.trim()} className="flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-400 to-purple-500 text-white shadow-lg transition hover:scale-105 disabled:cursor-not-allowed disabled:opacity-40" aria-label="发送"><Send size={17} /></button></form>
    </div>
    <div className="relative flex-1"><MapEngine routeLegs={routeLegs} theme={theme} /><button type="button" onClick={() => setTheme((value) => value === "dark" ? "light" : "dark")} className={`absolute bottom-5 left-5 z-20 flex h-11 w-11 items-center justify-center rounded-full border shadow-xl backdrop-blur ${dark ? "border-cyan-300/30 bg-slate-950/70 text-cyan-200" : "border-indigo-300 bg-white/80 text-indigo-700"}`} aria-label="切换地图主题">{dark ? <Sun size={18} /> : <Moon size={18} />}</button></div>
  </div>;
}
