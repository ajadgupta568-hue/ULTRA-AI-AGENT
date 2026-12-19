import { useEffect, useMemo, useState } from "react";
import { Browser } from "@capacitor/browser";
import { Clipboard } from "@capacitor/clipboard";
import { Capacitor } from "@capacitor/core";
import { parseAiStudioShareLink } from "./link";

type Tab = "assistant" | "downloader" | "settings";
type ChatMessage = { id: string; role: "user" | "assistant"; content: string };
type Inspection = {
  access_status: "public" | "login_required" | "restricted" | "unavailable" | "unknown";
  app_name: string | null;
  source_available: false;
  source_message: string;
  apk_method: string;
  warning: string | null;
};
type BuildResponse = { run_id: number; status_url: string; download_url: string };
type BuildStatus = {
  run_id: number;
  status: "queued" | "in_progress" | "completed" | string;
  conclusion: string | null;
  web_url: string;
  artifact: { id: number; name: string; size: number } | null;
  download_url: string | null;
};
type AssistantStatus = { configured: boolean; model: string };

const ACTIONS_URL =
  "https://github.com/ajadgupta568-hue/ULTRA-AI-AGENT/actions/workflows/android.yml";
const ULTRA_APK_URL =
  "https://github.com/ajadgupta568-hue/ULTRA-AI-AGENT/releases/download/ultra-app-downloader-v1/app-debug.apk";
const DEFAULT_LINK = import.meta.env.VITE_DEFAULT_APP_URL ?? "";
const API_STORAGE_KEY = "ultra.api.base";
const CHAT_STORAGE_KEY = "ultra.assistant.history.v1";
const accessLabels: Record<Inspection["access_status"], string> = {
  public: "Public preview responds",
  login_required: "Login required",
  restricted: "Owner authorization required",
  unavailable: "Link unavailable",
  unknown: "Access not verified",
};
const suggestions = ["मुझे आज के काम plan करने में मदद करो", "Explain artificial intelligence simply", "Write a polite email for a meeting"];

function getStoredMessages(): ChatMessage[] {
  try {
    const stored = localStorage.getItem(CHAT_STORAGE_KEY);
    if (!stored) return [];
    const messages = JSON.parse(stored) as ChatMessage[];
    return Array.isArray(messages)
      ? messages.filter(
          (item) =>
            (item.role === "user" || item.role === "assistant") &&
            typeof item.content === "string",
        ).slice(-40)
      : [];
  } catch {
    return [];
  }
}

function newMessage(role: ChatMessage["role"], content: string): ChatMessage {
  return { id: `${Date.now()}-${Math.random()}`, role, content };
}

function cleanApiBase(value: string): string {
  return value.trim().replace(/\/+$/, "");
}

export default function App() {
  const [tab, setTab] = useState<Tab>("assistant");
  const [apiBase, setApiBase] = useState(
    () => cleanApiBase(localStorage.getItem(API_STORAGE_KEY) ?? import.meta.env.VITE_API_BASE_URL ?? ""),
  );
  const [apiInput, setApiInput] = useState(apiBase);
  const [assistantStatus, setAssistantStatus] = useState<AssistantStatus | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>(getStoredMessages);
  const [prompt, setPrompt] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [voiceBusy, setVoiceBusy] = useState(false);
  const [link, setLink] = useState(DEFAULT_LINK);
  const [inspection, setInspection] = useState<Inspection | null>(null);
  const [notice, setNotice] = useState("");
  const [checking, setChecking] = useState(false);
  const [buildStatus, setBuildStatus] = useState<BuildStatus | null>(null);
  const [buildBusy, setBuildBusy] = useState(false);
  const [settingsNotice, setSettingsNotice] = useState("");
  const parsed = useMemo(() => parseAiStudioShareLink(link), [link]);

  useEffect(() => {
    localStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify(messages.slice(-40)));
  }, [messages]);

  useEffect(() => {
    if (!apiBase) {
      setAssistantStatus(null);
      return;
    }
    const controller = new AbortController();
    fetch(`${apiBase}/api/assistant/status`, { signal: controller.signal })
      .then(async (response) => {
        const data = (await response.json()) as AssistantStatus & { detail?: string };
        if (!response.ok) throw new Error(data.detail ?? "Assistant status unavailable.");
        setAssistantStatus(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setAssistantStatus(null);
      });
    return () => controller.abort();
  }, [apiBase]);

  function saveApiBase() {
    const cleaned = cleanApiBase(apiInput);
    if (cleaned) {
      try {
        const url = new URL(cleaned);
        if (url.protocol !== "https:" && url.hostname !== "localhost" && url.hostname !== "127.0.0.1") {
          setSettingsNotice("Use an HTTPS backend URL.");
          return;
        }
      } catch {
        setSettingsNotice("Enter a valid backend URL.");
        return;
      }
    }
    localStorage.setItem(API_STORAGE_KEY, cleaned);
    setApiBase(cleaned);
    setApiInput(cleaned);
    setSettingsNotice(cleaned ? "Backend URL saved on this device." : "Backend URL cleared.");
  }

  async function sendMessage(messageText = prompt) {
    const content = messageText.trim();
    if (!content || chatBusy) return;
    if (!apiBase) {
      setNotice("");
      setTab("settings");
      setSettingsNotice("Set your deployed backend URL to enable the AI assistant.");
      return;
    }
    const history = messages.slice(-16);
    setMessages((current) => [...current, newMessage("user", content)]);
    setPrompt("");
    setChatBusy(true);
    setNotice("");
    try {
      const response = await fetch(`${apiBase}/api/assistant/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: content,
          history: history.map(({ role, content: text }) => ({ role, content: text })),
        }),
        signal: AbortSignal.timeout(50_000),
      });
      const data = (await response.json()) as { reply?: string; detail?: string };
      if (!response.ok) throw new Error(data.detail ?? "Assistant request failed.");
      if (!data.reply) throw new Error("Assistant returned an empty reply.");
      setMessages((current) => [...current, newMessage("assistant", data.reply!)]);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not reach the assistant.");
    } finally {
      setChatBusy(false);
    }
  }

  function startVoiceInput() {
    const Recognition = window.SpeechRecognition ?? window.webkitSpeechRecognition;
    if (!Recognition) {
      setNotice("Voice input is not supported on this device. You can still type your message.");
      return;
    }
    const recognition = new Recognition();
    recognition.lang = navigator.language || "hi-IN";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    recognition.onresult = (event) => {
      const transcript = event.results[0]?.[0]?.transcript?.trim();
      if (transcript) setPrompt((current) => (current ? `${current} ${transcript}` : transcript));
    };
    recognition.onerror = () => {
      setNotice("Microphone input failed. Check microphone permission and try again.");
      setVoiceBusy(false);
    };
    recognition.onend = () => setVoiceBusy(false);
    setNotice("");
    setVoiceBusy(true);
    try {
      recognition.start();
    } catch {
      setVoiceBusy(false);
      setNotice("Voice input could not start. Try again or type your message.");
    }
  }

  function speakMessage(content: string) {
    if (!("speechSynthesis" in window)) {
      setNotice("Text-to-speech is not supported on this device.");
      return;
    }
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(new SpeechSynthesisUtterance(content));
  }

  async function pasteLink() {
    try {
      const { value } = await Clipboard.read();
      if (!value) {
        setNotice("Clipboard is empty.");
        return;
      }
      setLink(value.trim());
      setInspection(null);
      setBuildStatus(null);
      setNotice(parseAiStudioShareLink(value) ? "AI Studio share link recognized." : "That clipboard text is not a supported AI Studio app link.");
    } catch {
      setNotice("Clipboard access was unavailable. Paste the link into the field.");
    }
  }

  async function checkLink() {
    setInspection(null);
    setNotice("");
    if (!parsed) {
      setNotice("Enter an HTTPS Google AI Studio app share link.");
      return;
    }
    if (!apiBase) {
      setInspection({
        access_status: "unknown",
        app_name: null,
        source_available: false,
        source_message: "Google AI Studio share links do not provide source-code export. No source was downloaded.",
        apk_method: "Open the hosted preview or create a wrapper APK.",
        warning: "Set a backend URL in Settings to verify public access. Open the link in your browser to check sign-in requirements.",
      });
      return;
    }
    setChecking(true);
    try {
      const response = await fetch(`${apiBase}/api/inspect`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: parsed.url }),
        signal: AbortSignal.timeout(25_000),
      });
      const data = (await response.json()) as Inspection & { detail?: string };
      if (!response.ok) throw new Error(data.detail ?? "Link inspection failed.");
      setInspection(data);
    } catch (error) {
      setInspection({
        access_status: "unknown",
        app_name: null,
        source_available: false,
        source_message: "A public share URL does not expose downloadable source code.",
        apk_method: "Open the hosted app in your browser or create a wrapper APK.",
        warning: error instanceof Error ? error.message : "The inspection service could not be reached.",
      });
    } finally {
      setChecking(false);
    }
  }

  async function startBuild() {
    if (!parsed) {
      setNotice("Enter a valid AI Studio share link first.");
      return;
    }
    if (!apiBase) {
      setTab("settings");
      setSettingsNotice("Set the backend URL and GitHub Actions credentials on the server to build an APK directly.");
      return;
    }

    setBuildBusy(true);
    setBuildStatus(null);
    setNotice("Starting the Android APK build...");
    try {
      const response = await fetch(`${apiBase}/api/build`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: parsed.url }),
        signal: AbortSignal.timeout(45_000),
      });
      const data = (await response.json()) as BuildResponse & { detail?: string };
      if (!response.ok) throw new Error(data.detail ?? "The server could not start the APK build.");
      setNotice(`APK build started (GitHub run ${data.run_id}).`);

      for (let attempt = 0; attempt < 120; attempt += 1) {
        await new Promise((resolve) => window.setTimeout(resolve, 5000));
        const statusResponse = await fetch(`${apiBase}/api/build/${data.run_id}`, {
          signal: AbortSignal.timeout(20_000),
        });
        const status = (await statusResponse.json()) as BuildStatus & { detail?: string };
        if (!statusResponse.ok) throw new Error(status.detail ?? "Could not read build status.");
        setBuildStatus(status);
        if (status.status === "completed") {
          setNotice(
            status.conclusion === "success" && status.download_url
              ? "APK build completed. The download button is ready."
              : "APK build finished without a successful APK.",
          );
          break;
        }
        setNotice(`APK build in progress: ${status.status}...`);
      }
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not start the APK build.");
    } finally {
      setBuildBusy(false);
    }
  }

  async function downloadDownloaderApk() {
    try {
      if (Capacitor.isNativePlatform()) {
        await Browser.open({ url: ULTRA_APK_URL });
      } else {
        window.location.assign(ULTRA_APK_URL);
      }
    } catch {
      setNotice("Could not open the APK download. Try the release link in your browser.");
    }
  }

  async function openHostedPreview() {
    if (!parsed) return;
    try {
      if (Capacitor.isNativePlatform()) await Browser.open({ url: parsed.url });
      else window.open(parsed.url, "_blank", "noopener,noreferrer");
    } catch {
      setNotice("Could not open the link. Copy it and open it in your browser.");
    }
  }

  async function openActions() {
    try {
      if (Capacitor.isNativePlatform()) await Browser.open({ url: ACTIONS_URL });
      else window.open(ACTIONS_URL, "_blank", "noopener,noreferrer");
    } catch {
      setNotice("Could not open GitHub Actions.");
    }
  }

  return (
    <main className="app-shell">
      <header className="app-header">
        <div className="brand-lockup">
          <div className="brand-icon">U</div>
          <div><span className="brand-kicker">ULTRA AI</span><strong>AGENT</strong></div>
        </div>
        <div className="header-status">
          <span className={`status-dot ${assistantStatus?.configured ? "online" : ""}`} />
          {assistantStatus?.configured ? "AI READY" : "SETUP NEEDED"}
        </div>
      </header>

      <nav className="main-nav" aria-label="Main navigation">
        <button className={tab === "assistant" ? "nav-item active" : "nav-item"} onClick={() => { setTab("assistant"); setNotice(""); }}>
          <span>✦</span> Assistant
        </button>
        <button className={tab === "downloader" ? "nav-item active" : "nav-item"} onClick={() => { setTab("downloader"); setNotice(""); }}>
          <span>↓</span> AI Studio APK
        </button>
        <button className={tab === "settings" ? "nav-item active" : "nav-item"} onClick={() => { setTab("settings"); setNotice(""); }}>
          <span>⚙</span> Settings
        </button>
      </nav>

      {tab === "assistant" && (
        <section className="assistant-view">
          <div className="assistant-heading">
            <div>
              <p className="eyebrow">YOUR PERSONAL AI</p>
              <h1>How can I help?</h1>
              <p className="subheading">Ask anything. Speak or type in Hindi, Hinglish, or English.</p>
            </div>
            <div className="assistant-orb" aria-hidden="true">✦</div>
          </div>

          {!apiBase && (
            <button className="setup-callout" onClick={() => setTab("settings")}>
              <span className="callout-icon">⚙</span>
              <span><strong>Connect your AI backend</strong><small>Set the server URL in Settings. Gemini keys stay on the server.</small></span>
              <span className="callout-arrow">→</span>
            </button>
          )}
          {apiBase && !assistantStatus?.configured && (
            <div className="setup-callout warning-callout">
              <span className="callout-icon">!</span>
              <span><strong>Assistant backend unavailable</strong><small>Check the server URL and add GEMINI_API_KEY on the backend.</small></span>
              <button className="link-button" onClick={() => setTab("settings")}>SETTINGS</button>
            </div>
          )}

          <div className="chat-panel">
            <div className="chat-toolbar">
              <div><span className="assistant-avatar">✦</span><span><strong>ULTRA Assistant</strong><small>{assistantStatus?.configured ? `Connected · ${assistantStatus.model}` : "Private server connection"}</small></span></div>
              <button className="icon-button" title="Clear chat history" aria-label="Clear chat history" onClick={() => { setMessages([]); localStorage.removeItem(CHAT_STORAGE_KEY); setNotice(""); }}>⌫</button>
            </div>
            <div className="messages" aria-live="polite">
              {messages.length === 0 && (
                <div className="welcome-message">
                  <span className="welcome-spark">✦</span>
                  <h2>Namaste! I’m your ULTRA AI Agent.</h2>
                  <p>I can help you think, write, plan, and learn. What’s on your mind?</p>
                </div>
              )}
              {messages.map((item) => (
                <article className={`chat-message ${item.role}`} key={item.id}>
                  {item.role === "assistant" && <span className="message-avatar">✦</span>}
                  <div className="message-body">
                    <p>{item.content}</p>
                    {item.role === "assistant" && <button className="speak-button" onClick={() => speakMessage(item.content)}>▶ Listen</button>}
                  </div>
                </article>
              ))}
              {chatBusy && <div className="chat-message assistant"><span className="message-avatar">✦</span><div className="message-body typing"><i /><i /><i /></div></div>}
            </div>
            {messages.length === 0 && (
              <div className="suggestions">
                {suggestions.map((item) => <button key={item} onClick={() => void sendMessage(item)} disabled={chatBusy}>{item}</button>)}
              </div>
            )}
            {notice && <p className="notice" role="status">{notice}</p>}
            <form className="composer" onSubmit={(event) => { event.preventDefault(); void sendMessage(); }}>
              <button className={voiceBusy ? "mic-button recording" : "mic-button"} type="button" onClick={startVoiceInput} aria-label="Speak message">{voiceBusy ? "●" : "♩"}</button>
              <textarea value={prompt} onChange={(event) => setPrompt(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void sendMessage(); } }} placeholder="Message ULTRA AI..." rows={1} maxLength={4000} />
              <button className="send-button" type="submit" disabled={!prompt.trim() || chatBusy} aria-label="Send message">↑</button>
            </form>
            <p className="privacy-caption">Chat history is stored on this device. Don’t share passwords or sensitive information.</p>
          </div>
        </section>
      )}

      {tab === "downloader" && (
        <section className="downloader-view">
          <div className="page-heading">
            <p className="eyebrow">SPECIAL FEATURE</p>
            <h1>AI Studio App Downloader</h1>
            <p>Paste a Google AI Studio share link to inspect it and build an Android wrapper.</p>
          </div>
          <div className="feature-card">
            <label htmlFor="share-link">GOOGLE AI STUDIO SHARE LINK</label>
            <textarea id="share-link" value={link} onChange={(event) => { setLink(event.target.value); setInspection(null); setBuildStatus(null); setNotice(""); }} placeholder="Paste your Google AI Studio Share App Link Here..." rows={3} autoCapitalize="off" autoCorrect="off" spellCheck={false} />
            <div className="link-validity">
              <span className={parsed ? "valid" : ""}>{parsed ? "✓ Supported AI Studio share link" : "Accepts ai.studio/apps/… and aistudio.google.com/apps/…"}</span>
              <button onClick={() => { setLink(""); setInspection(null); setBuildStatus(null); setNotice(""); }}>CLEAR</button>
            </div>
            <div className="action-row">
              <button className="secondary-button" onClick={() => void pasteLink()}>▣ PASTE LINK</button>
              <button className="secondary-button" onClick={() => void checkLink()} disabled={checking || !parsed}>{checking ? "CHECKING..." : "CHECK LINK"}</button>
            </div>
            <button className="primary-button wide-button" onClick={() => void startBuild()} disabled={!parsed || buildBusy}>
              {buildBusy ? <><span className="spinner" /> BUILDING APK...</> : "↓  BUILD & DOWNLOAD ANDROID APP"}
            </button>
            {notice && <p className="notice" role="status">{notice}</p>}
          </div>

          {inspection && (
            <div className="feature-card report-card" aria-live="polite">
              <div className="card-title"><span className={`access-dot access-${inspection.access_status}`} /><div><p className="eyebrow">LINK CHECK</p><h2>{accessLabels[inspection.access_status]}</h2></div></div>
              <dl className="detail-list">
                <div><dt>App</dt><dd>{inspection.app_name ?? "Name unavailable from share page"}</dd></div>
                <div><dt>Source code</dt><dd>{inspection.source_message}</dd></div>
                <div><dt>APK type</dt><dd>{inspection.apk_method}</dd></div>
              </dl>
              {inspection.warning && <p className="warning-note">{inspection.warning}</p>}
              <button className="secondary-button wide-button" onClick={() => void openHostedPreview()}>↗ OPEN HOSTED PREVIEW</button>
              <p className="privacy-caption">Google sign-in is never bypassed. A wrapper is not the original app source.</p>
            </div>
          )}

          {buildStatus && (
            <div className="feature-card report-card" aria-live="polite">
              <div className="card-title"><span className={`access-dot ${buildStatus.status === "completed" && buildStatus.conclusion === "success" ? "access-public" : "access-unknown"}`} /><div><p className="eyebrow">ANDROID BUILD</p><h2>{buildStatus.status === "completed" ? buildStatus.conclusion ?? "Finished" : "Build in progress"}</h2></div></div>
              <dl className="detail-list">
                <div><dt>Workflow run</dt><dd>#{buildStatus.run_id}</dd></div>
                {buildStatus.artifact && <div><dt>Artifact</dt><dd>{buildStatus.artifact.name}</dd></div>}
              </dl>
              {buildStatus.download_url ? (
                <a className="primary-button wide-button download-link" href={`${apiBase}${buildStatus.download_url}`}>↓  DOWNLOAD APP APK</a>
              ) : (
                <button className="secondary-button wide-button" onClick={() => void openActions()}>OPEN BUILD STATUS</button>
              )}
              <p className="privacy-caption">Install the downloaded APK on Android. Google sign-in and the hosted app’s online features still depend on Google.</p>
            </div>
          )}
          <div className="info-card"><span>ⓘ</span><p>A public AI Studio link is a hosted preview, not a source-code download. The APK wraps the hosted app; it does not extract the project or package server-side secrets.</p></div>
          <button className="text-download" onClick={() => void downloadDownloaderApk()}>↓ Download ULTRA APP DOWNLOADER APK</button>
        </section>
      )}

      {tab === "settings" && (
        <section className="settings-view">
          <div className="page-heading">
            <p className="eyebrow">PREFERENCES</p>
            <h1>Settings</h1>
            <p>Connect your private backend to enable AI chat, link checks, and direct APK builds.</p>
          </div>
          <div className="feature-card settings-card">
            <div className="card-title"><span className="settings-icon">⌘</span><div><p className="eyebrow">SERVER CONNECTION</p><h2>Backend URL</h2></div></div>
            <label htmlFor="api-url">FASTAPI SERVER</label>
            <input id="api-url" type="url" inputMode="url" autoCapitalize="off" autoCorrect="off" value={apiInput} onChange={(event) => setApiInput(event.target.value)} placeholder="https://your-service.onrender.com" />
            <button className="primary-button wide-button" onClick={saveApiBase}>SAVE CONNECTION</button>
            {settingsNotice && <p className="notice" role="status">{settingsNotice}</p>}
            <div className="connection-status"><span className={`status-dot ${assistantStatus?.configured ? "online" : ""}`} /><span>{assistantStatus?.configured ? `Connected · ${assistantStatus.model}` : apiBase ? "Not connected or Gemini is not configured" : "No backend configured"}</span></div>
          </div>
          <div className="info-card"><span>🔐</span><p>Set GEMINI_API_KEY and (for APK builds) GITHUB_TOKEN on the backend server. Keys are never saved in this app or included in its APK.</p></div>
          <div className="feature-card about-card">
            <p className="eyebrow">ABOUT ULTRA</p>
            <h2>One app. Two tools.</h2>
            <p>Use ULTRA AI Agent for text and voice chat, or create an Android wrapper from an official AI Studio share link.</p>
            <button className="secondary-button" onClick={() => { setMessages([]); localStorage.removeItem(CHAT_STORAGE_KEY); setSettingsNotice("On-device chat history cleared."); }}>CLEAR ON-DEVICE CHAT HISTORY</button>
          </div>
        </section>
      )}

      <footer className="app-footer"><span>ULTRA AI AGENT</span><span>AI &nbsp;·&nbsp; CREATE &nbsp;·&nbsp; BUILD</span></footer>
    </main>
  );
}
