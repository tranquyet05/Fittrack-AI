const { app, BrowserWindow, dialog, shell, session } = require("electron");
const { spawn, execFile } = require("child_process");
const path = require("path");

let server;
let window;
let serverUrl;
let stopping = false;

function stopServer() {
  if (stopping || !server || !server.pid) return;
  stopping = true;
  if (process.platform === "win32") {
    execFile("taskkill", ["/pid", String(server.pid), "/T", "/F"], { windowsHide: true });
  } else {
    server.kill();
  }
}

function startServer() {
  return new Promise((resolve, reject) => {
    const backend = path.join(process.resourcesPath, "FitTrackBackend.exe");
    const env = { ...process.env, FITTRACK_NO_DOWNLOAD: "1" };
    for (const name of ["AI_API_KEY", "AI_MODEL", "AI_BASE_URL", "AI_PROVIDER", "FITTRACK_ENV_FILE"]) {
      delete env[name];
    }
    env.FITTRACK_CACHE_DIR = path.join(app.getPath("userData"), "backend");
    server = spawn(backend, ["--no-browser"], {
      cwd: path.dirname(backend),
      windowsHide: true,
      env,
      stdio: ["ignore", "pipe", "pipe"],
    });
    let buffer = "";
    let settled = false;
    const timer = setTimeout(() => {
      if (!settled) {
        settled = true;
        reject(new Error("The local server did not start in time."));
      }
    }, 120000);
    server.stdout.on("data", (chunk) => {
      buffer = (buffer + chunk.toString()).slice(-8192);
      const match = buffer.match(/FitTrack: (http:\/\/127\.0\.0\.1:\d+\/)/);
      if (match && !settled) {
        settled = true;
        clearTimeout(timer);
        resolve(match[1]);
      }
    });
    server.stderr.resume();
    server.on("error", () => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        reject(new Error("Unable to start the local FitTrack server."));
      }
    });
    server.on("exit", () => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        reject(new Error("The local FitTrack server stopped during startup."));
      } else if (!stopping && window && !window.isDestroyed()) {
        dialog.showErrorBox("FitTrack", "The local server stopped. Please reopen FitTrack.");
        app.quit();
      }
    });
  });
}

app.whenReady().then(async () => {
  if (!app.requestSingleInstanceLock()) return app.quit();
  app.on("second-instance", () => {
    if (window) { if (window.isMinimized()) window.restore(); window.focus(); }
  });
  try {
    serverUrl = await startServer();
    session.defaultSession.setPermissionRequestHandler((contents, permission, callback) => {
      const trusted = contents && contents.getURL().startsWith(serverUrl);
      callback(Boolean(trusted && permission === "media"));
    });
    window = new BrowserWindow({
      width: 1280,
      height: 860,
      minWidth: 360,
      minHeight: 600,
      title: "FitTrack AI",
      autoHideMenuBar: true,
      webPreferences: { nodeIntegration: false, contextIsolation: true, sandbox: true },
    });
    window.webContents.setWindowOpenHandler(({ url }) => {
      if (url.startsWith("https://")) shell.openExternal(url);
      return { action: "deny" };
    });
    window.webContents.on("will-navigate", (event, url) => {
      if (!url.startsWith(serverUrl)) event.preventDefault();
    });
    await window.loadURL(serverUrl);
  } catch (error) {
    dialog.showErrorBox("FitTrack could not start", error.message);
    app.quit();
  }
});

app.on("window-all-closed", () => app.quit());
app.on("before-quit", stopServer);
