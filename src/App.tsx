import { useMemo, useState } from "react";
import { Browser } from "@capacitor/browser";
import { Clipboard } from "@capacitor/clipboard";
import { Capacitor } from "@capacitor/core";
import { parseAiStudioShareLink } from "./link";

type Inspection = {
  access_status: "public" | "login_required" | "restricted" | "unavailable" | "unknown";
  app_name: string | null;
  source_available: false;
  source_message: string;
  apk_method: string;
  warning: string | null;
};

type BuildResponse = {
  run_id: number;
  status_url: string;
  download_url: string;
};

type BuildStatus = {
  run_id: number;
  status: "queued" | "in_progress" | "completed" | string;
  conclusion: "success" | "failure" | "cancelled" | "timed_out" | "skipped" | string | null;
  web_url: string;
  artifact: { id: number; name: string; size: number } | null;
  download_url: string | null;
};

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");
const ACTIONS_URL =
  "https://github.com/ajadgupta568-hue/ULTRA-AI-AGENT/actions/workflows/android.yml";
const ULTRA_APK_URL =
  "https://github.com/ajadgupta568-hue/ULTRA-AI-AGENT/releases/download/ultra-app-downloader-v1/app-debug.apk";
const DEFAULT_LINK = import.meta.env.VITE_DEFAULT_APP_URL ?? "";

const accessLabels: Record<Inspection["access_status"], string> = {
  public: "PUBLIC PREVIEW RESPONDS",
  login_required: "LOGIN REQUIRED",
  restricted: "OWNER AUTHORIZATION REQUIRED",
  unavailable: "LINK UNAVAILABLE",
  unknown: "ACCESS NOT VERIFIED",
};

export default function App() {
  const [link, setLink] = useState(DEFAULT_LINK);
  const [inspection, setInspection] = useState<Inspection | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [buildRequested, setBuildRequested] = useState(false);
  const [buildStatus, setBuildStatus] = useState<BuildStatus | null>(null);
  const [buildBusy, setBuildBusy] = useState(false);
  const parsed = useMemo(() => parseAiStudioShareLink(link), [link]);

  async function pasteLink() {
    try {
      const { value } = await Clipboard.read();
      if (!value) {
        setMessage("Clipboard is empty.");
        return;
      }
      setLink(value.trim());
      setInspection(null);
      setBuildRequested(false);
      setMessage(parseAiStudioShareLink(value) ? "AI Studio share link recognized." : "That clipboard text is not a supported AI Studio app link.");
    } catch {
      setMessage("Clipboard access was unavailable. Paste the link into the field.");
    }
  }

  async function checkLink() {
    setInspection(null);
    setMessage("");
    setBuildRequested(false);
    if (!parsed) {
      setMessage("Enter an HTTPS Google AI Studio app share link, such as ai.studio/apps/…");
      return;
    }
    if (!API_BASE) {
      setInspection({
        access_status: "unknown",
        app_name: null,
        source_available: false,
        source_message: "Google AI Studio share links do not provide source-code export. No source was downloaded.",
        apk_method: "A hosted preview can be opened in the signed-in browser or wrapped as a WebView/Capacitor app.",
        warning: "This build has no inspection API configured. Open the link in your browser to confirm its access requirements.",
      });
      return;
    }

    setBusy(true);
    try {
      const response = await fetch(`${API_BASE}/api/inspect`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: parsed.url }),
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
        apk_method: "Open the hosted app in a browser or create a wrapper APK.",
        warning: error instanceof Error ? error.message : "The inspection service could not be reached.",
      });
    } finally {
      setBusy(false);
    }
  }

  async function downloadUltraApp() {
    setBuildRequested(true);
    setMessage("Starting ULTRA APP DOWNLOADER APK download...");
    try {
      if (Capacitor.isNativePlatform()) {
        await Browser.open({ url: ULTRA_APK_URL });
      } else {
        const anchor = document.createElement("a");
        anchor.href = ULTRA_APK_URL;
        anchor.download = "ULTRA-APP-DOWNLOADER.apk";
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
      }
    } catch {
      setMessage("Could not start the download. Open the release link in your browser.");
    }
  }

  async function openBuildRuns() {
    try {
      if (Capacitor.isNativePlatform()) {
        await Browser.open({ url: ACTIONS_URL });
      } else {
        window.open(ACTIONS_URL, "_blank", "noopener,noreferrer");
      }
    } catch {
      setMessage("Could not open GitHub Actions. Visit the repository's Actions tab to download a completed build.");
    }
  }

  async function startBuild() {
    if (!parsed) {
      setMessage("Check a valid Google AI Studio share link first.");
      return;
    }

    if (API_BASE) {
      setBuildBusy(true);
      setBuildRequested(true);
      setBuildStatus(null);
      setMessage("Starting the server-assisted Android wrapper build...");
      try {
        const response = await fetch(`${API_BASE}/api/build`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url: parsed.url }),
        });
        const data = (await response.json()) as BuildResponse & { detail?: string };
        if (!response.ok) throw new Error(data.detail ?? "The server could not start the APK build.");

        setMessage(`APK build started (GitHub run ${data.run_id}).`);
        for (let attempt = 0; attempt < 120; attempt += 1) {
          await new Promise((resolve) => window.setTimeout(resolve, 5000));
          const statusResponse = await fetch(`${API_BASE}/api/build/${data.run_id}`);
          const status = (await statusResponse.json()) as BuildStatus & { detail?: string };
          if (!statusResponse.ok) throw new Error(status.detail ?? "Could not read build status.");
          setBuildStatus(status);
          if (status.status === "completed") {
            if (status.conclusion === "success" && status.download_url) {
              setMessage("APK build completed. Download is ready.");
            } else {
              setMessage("APK build ended without a successful APK.");
            }
            break;
          }
          setMessage(`APK build in progress (${status.status})...`);
        }
      } catch (error) {
        setMessage(error instanceof Error ? error.message : "Could not start the APK build.");
      } finally {
        setBuildBusy(false);
      }
      return;
    }

    try {
      await Clipboard.write({ string: parsed.url });
      if (Capacitor.isNativePlatform()) {
        await Browser.open({ url: ACTIONS_URL });
      } else {
        window.location.assign(ACTIONS_URL);
      }
      setBuildRequested(true);
      setMessage("Link copied. In GitHub Actions, choose Build AI Studio APK, paste it into app_url, and run the workflow. GitHub sign-in is required.");
    } catch {
      setMessage("Open the GitHub Actions page and paste the link into app_url to build the wrapper APK.");
    }
  }

  return (
    <main className="shell">
      <header className="topbar">
        <div className="brand-mark" aria-hidden="true">U</div>
        <div>
          <p className="eyebrow">ULTRA TOOLS</p>
          <h1>APP DOWNLOADER</h1>
        </div>
        <span className="secure-pill"><span /> SAFE LINK CHECK</span>
      </header>

      <section className="hero">
        <div className="hero-copy">
          <span className="kicker">SPECIAL FEATURE</span>
          <h2>GOOGLE AI STUDIO<br /><em>APP DOWNLOADER</em></h2>
          <p>Check an official shared app link, open the hosted preview, or prepare an Android wrapper.</p>
        </div>
        <div className="orb" aria-hidden="true"><span>✦</span></div>
      </section>

      <section className="panel" aria-labelledby="link-heading">
        <div className="section-title">
          <span className="step">01</span>
          <div>
            <p className="eyebrow">SHARE LINK</p>
            <h3 id="link-heading">Paste your AI Studio app URL</h3>
          </div>
        </div>
        <label className="sr-only" htmlFor="share-link">Google AI Studio share app link</label>
        <textarea
          id="share-link"
          value={link}
          onChange={(event) => {
            setLink(event.target.value);
            setInspection(null);
            setBuildRequested(false);
            setMessage("");
          }}
          placeholder="Paste your Google AI Studio Share App Link Here..."
          autoCapitalize="off"
          autoCorrect="off"
          spellCheck={false}
          rows={3}
        />
        <div className="input-meta">
          <span className={parsed ? "valid" : ""}>{parsed ? "✓ Supported AI Studio share link" : "Accepts ai.studio/apps/… and aistudio.google.com/apps/…"}</span>
          <button className="text-button" onClick={() => { setLink(""); setInspection(null); setBuildRequested(false); setMessage(""); }}>CLEAR</button>
        </div>
        <button className="button button-muted paste-button" onClick={pasteLink}>▣ <span>PASTE LINK</span></button>

        <div className="actions">
          <button className="button button-secondary" onClick={checkLink} disabled={busy}>
            {busy ? <span className="spinner" /> : "⌕"} <span>{busy ? "CHECKING…" : "CHECK LINK"}</span>
          </button>
          <button className="button button-primary" onClick={startBuild} disabled={!parsed || buildBusy}>
            ↓ <span>{buildBusy ? "STARTING DOWNLOAD…" : "DOWNLOAD APP"}</span>
          </button>
        </div>
        <button className="button button-build" onClick={startBuild} disabled={!parsed || buildBusy}>
          <span className="build-icon">▣</span>
          <span>{buildBusy ? "BUILDING ANDROID APK…" : "BUILD ANDROID APK"}</span>
          <span className="arrow">→</span>
        </button>
        <button className="button button-download" onClick={downloadUltraApp}>
          <span>↓</span>
          <span>DOWNLOAD ULTRA APP DOWNLOADER APK</span>
        </button>
        {message && <p className="notice" role="status">{message}</p>}
      </section>

      {inspection && (
        <section className="panel results" aria-live="polite">
          <div className="section-title">
            <span className="step">02</span>
            <div><p className="eyebrow">LINK REPORT</p><h3>Download options</h3></div>
          </div>
          <dl className="report">
            <div><dt>Original URL</dt><dd className="url-value">{parsed?.url}</dd></div>
            <div><dt>App name</dt><dd>{inspection.app_name ?? "Not provided by share link"}</dd></div>
            <div><dt>Access status</dt><dd><span className={`status status-${inspection.access_status}`}>{accessLabels[inspection.access_status]}</span></dd></div>
            <div><dt>Source code</dt><dd>{inspection.source_available ? "Available" : inspection.source_message}</dd></div>
            <div><dt>Source export</dt><dd>Not provided by the share URL; no GitHub/source integration was detected or accessed.</dd></div>
            <div><dt>APK method</dt><dd>{inspection.apk_method}</dd></div>
            <div><dt>Build status</dt><dd>{buildRequested ? "Workflow page opened; APK build starts after you sign in and run the workflow." : "Not built — GitHub Actions sign-in and a manual workflow run are required."}</dd></div>
            <div><dt>Download progress</dt><dd>No download in progress. The APK becomes available after the Actions build completes.</dd></div>
            <div><dt>Install</dt><dd>Download app-debug.apk from the Actions artifact, open it on Android, and approve “Install unknown apps” if prompted.</dd></div>
          </dl>
          {inspection.warning && <p className="warning">ⓘ {inspection.warning}</p>}
          <button
            className="button button-muted result-download"
            onClick={openBuildRuns}
          >
            ↓ <span>OPEN APK BUILD RUNS</span>
          </button>
          <p className="security-note">Credentials stay with Google. This app never asks for Google passwords or attempts to extract private source. A preview wrapper does not contain the original app’s source code or server-side secrets.</p>
        </section>
      )}

      {buildStatus && (
        <section className="panel results" aria-live="polite">
          <div className="section-title">
            <span className="step">04</span>
            <div><p className="eyebrow">APK BUILD</p><h3>Build result</h3></div>
          </div>
          <dl className="report">
            <div><dt>GitHub run</dt><dd>#{buildStatus.run_id}</dd></div>
            <div><dt>Status</dt><dd>{buildStatus.status}</dd></div>
            <div><dt>Conclusion</dt><dd>{buildStatus.conclusion ?? "Still running"}</dd></div>
            {buildStatus.artifact && <div><dt>Artifact</dt><dd>{buildStatus.artifact.name} ({Math.round(buildStatus.artifact.size / 1024)} KB ZIP)</dd></div>}
          </dl>
          {buildStatus.download_url ? (
            <a className="button button-primary apk-download" href={`${API_BASE}${buildStatus.download_url}`}>
              ↓ <span>DOWNLOAD APP APK</span>
            </a>
          ) : (
            <p className="notice">APK is not downloadable yet. Keep this screen open or check the build status again.</p>
          )}
        </section>
      )}

      <section className="steps">
        <div className="section-title">
          <span className="step">03</span>
          <div><p className="eyebrow">WHAT HAPPENS NEXT</p><h3>Preview, then build</h3></div>
        </div>
        <div className="step-row"><span>1</span><p><b>Check the link</b><small>Access checks are best-effort; Google may require you to sign in.</small></p></div>
        <div className="step-row"><span>2</span><p><b>Open the app</b><small>Uses the device browser so Google’s normal sign-in protections work.</small></p></div>
        <div className="step-row"><span>3</span><p><b>Build a wrapper APK</b><small>GitHub Actions builds a shell for the hosted app. It cannot export AI Studio source.</small></p></div>
      </section>

      <footer>
        <span>ULTRA APP DOWNLOADER <i>•</i> ANDROID</span>
        <span className="footer-safe">PRIVATE LINKS ARE NEVER BYPASSED</span>
      </footer>
    </main>
  );
}
