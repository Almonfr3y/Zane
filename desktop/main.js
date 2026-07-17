"use strict";
const { app, BrowserWindow, ipcMain, dialog, shell } = require("electron");
const path = require("path");
const fs = require("fs");
const { spawn } = require("child_process");

const { ensureSeeded } = require("./first-run-copy");
const { pick: pickPort } = require("./find-free-port");
const { BackendManager } = require("./backend-manager");
const { buildMenu } = require("./menu");
const { backupNow } = require("./backup-manager");

// Por padrão o Electron deriva a pasta de dados do campo "name" do
// package.json ("zane-desktop"), não do "productName" - forçamos aqui
// para que a pasta de dados seja "Zane" (documentado no README) em vez
// de "zane-desktop".
app.setName("Zane");

// Evita duas instâncias do Zane rodando ao mesmo tempo (duas escritas
// concorrentes no mesmo SQLite não é algo que precisemos arriscar).
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
}

let mainWindow = null;
let backend = null;
let backendDir = null;

app.on("second-instance", () => {
  if (mainWindow) {
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.focus();
  }
});

function resolvePythonBin() {
  const relBin = process.platform === "win32" ? "python.exe" : path.join("bin", "python3");
  if (app.isPackaged) {
    return path.join(process.resourcesPath, "python", relBin);
  }
  // Modo desenvolvimento (`npm start`): usa o Python vendorizado localmente
  // via build-scripts/fetch-python.sh + vendor-python.sh, para o triple
  // indicado em ZANE_DEV_PYTHON_TRIPLE (default: linux-x64).
  const devTriple = process.env.ZANE_DEV_PYTHON_TRIPLE || "linux-x64";
  return path.join(__dirname, "vendor", devTriple, "python", relBin);
}

function resolveSeedPaths() {
  if (app.isPackaged) {
    return {
      seedAppDir: path.join(process.resourcesPath, "app-seed", "app"),
      seedEnvExample: path.join(process.resourcesPath, "app-seed", ".env.example"),
    };
  }
  const repoRoot = path.join(__dirname, "..");
  return {
    seedAppDir: path.join(repoRoot, "app"),
    seedEnvExample: path.join(repoRoot, ".env.example"),
  };
}

function resolveRequirementsVoicePath() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, "app-seed", "requirements-voice.txt");
  }
  return path.join(__dirname, "..", "requirements-voice.txt");
}

async function startBackend() {
  backendDir = path.join(app.getPath("userData"), "ZaneBackend");
  const { seedAppDir, seedEnvExample } = resolveSeedPaths();

  ensureSeeded({ seedAppDir, seedEnvExample, backendDir });

  const port = await pickPort(8756);
  const pythonBin = resolvePythonBin();

  if (!fs.existsSync(pythonBin)) {
    dialog.showErrorBox(
      "Zane não conseguiu iniciar",
      `Python não encontrado em:\n${pythonBin}\n\n` +
        "Se você está rodando em modo desenvolvimento, rode antes:\n" +
        "  desktop/build-scripts/fetch-python.sh <triple>\n" +
        "  desktop/build-scripts/vendor-python.sh <triple>"
    );
    app.quit();
    return null;
  }

  backend = new BackendManager({
    pythonBin,
    cwd: backendDir,
    port,
    logFile: path.join(backendDir, "data", "logs", "electron-backend.log"),
  });

  backend.start();

  try {
    await backend.waitForHealth({ timeoutMs: 30000 });
  } catch (err) {
    dialog.showErrorBox(
      "Zane não iniciou a tempo",
      `${err.message}\n\nVeja o log em:\n${backend.logFile}`
    );
    app.quit();
    return null;
  }

  return port;
}

async function createWindow(port) {
  mainWindow = new BrowserWindow({
    width: 1200,
    height: 800,
    title: "Zane",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
  });

  await mainWindow.loadURL(`http://127.0.0.1:${port}`);
}

app.whenReady().then(async () => {
  const port = await startBackend();
  if (!port) return;

  await createWindow(port);
  buildMenu({ backend, backendDir, mainWindow: () => mainWindow });

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow(port);
  });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});

app.on("before-quit", (event) => {
  if (backend && backend.isRunning()) {
    event.preventDefault();
    backend.shutdown().then(() => {
      backend = null;
      app.quit();
    });
  }
});

ipcMain.handle("zane:restart-backend", async () => {
  if (!backend) return { status: "erro", motivo: "backend não iniciado" };
  await backend.restart();
  if (mainWindow) mainWindow.reload();
  return { status: "ok" };
});

ipcMain.handle("zane:open-data-folder", async () => {
  if (backendDir) await shell.openPath(backendDir);
});

ipcMain.handle("zane:backup-now", async () => {
  if (!backendDir) return { status: "erro", motivo: "backend não iniciado" };
  return backupNow(backendDir);
});

// Instala openai-whisper (+ torch) sob demanda, no Python vendorizado do
// próprio app - mantém o instalador base pequeno (ver requirements-voice.txt).
ipcMain.handle("zane:install-voice", async () => {
  if (!backend) return { status: "erro", motivo: "backend não iniciado" };
  const pythonBin = resolvePythonBin();
  const reqPath = resolveRequirementsVoicePath();

  return new Promise((resolve) => {
    const proc = spawn(pythonBin, ["-m", "pip", "install", "--no-cache-dir", "-r", reqPath], {
      cwd: backendDir,
    });
    let stderr = "";
    proc.stderr.on("data", (d) => {
      stderr += d.toString();
    });
    proc.on("error", (err) => resolve({ status: "erro", motivo: err.message }));
    proc.on("exit", async (code) => {
      if (code !== 0) {
        resolve({ status: "erro", motivo: stderr.slice(-2000) || `pip saiu com código ${code}` });
        return;
      }
      try {
        await backend.restart();
        if (mainWindow) mainWindow.reload();
        resolve({ status: "ok" });
      } catch (err) {
        resolve({ status: "erro", motivo: err.message });
      }
    });
  });
});
