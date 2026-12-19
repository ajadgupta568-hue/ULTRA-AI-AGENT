const AI_STUDIO_HOSTS = new Set(["ai.studio", "aistudio.google.com"]);
const APP_PATH = /^\/apps\/([a-zA-Z0-9_-]{6,128})\/?$/;

export type ParsedShareLink = {
  url: string;
  appId: string;
};

export function parseAiStudioShareLink(raw: string): ParsedShareLink | null {
  const value = raw.trim();
  if (!value || value.length > 2048) return null;

  try {
    const url = new URL(value);
    if (
      url.protocol !== "https:" ||
      !AI_STUDIO_HOSTS.has(url.hostname.toLowerCase()) ||
      url.username ||
      url.password
    ) {
      return null;
    }

    const match = APP_PATH.exec(url.pathname);
    if (!match) return null;

    url.hash = "";
    return { url: url.toString(), appId: match[1] };
  } catch {
    return null;
  }
}
