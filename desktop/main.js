"use strict";
const { app, BrowserWindow, ipcMain, dialog, shell, Tray, Menu, Notification, nativeImage, screen } = require("electron");
const http = require("http");
const path = require("path");
const fs = require("fs");
const { spawn } = require("child_process");

const { ensureSeeded } = require("./first-run-copy");
const { pick: pickPort } = require("./find-free-port");
const { BackendManager } = require("./backend-manager");
const { buildMenu } = require("./menu");
const { backupNow } = require("./backup-manager");
const autostart = require("./autostart");
const preferencias = require("./preferencias");
const { Caixa, abrirSoquete, caminhoDoSoquete, pediuCaixa } = require("./caixa");
const { avisosDeCompromissos, textoDoResumo, avisosDeConvites, avisosDeLembretes, deveNotificar, lerApiKey, ehPaginaDoPainel } = require("./aviso-resumo");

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
let tray = null;
let trayOk = false;
let saindo = false;
let avisoTimer = null;
let lembretesTimer = null;
let ultimoNotificadoId = null;
let atualizacao = null;
const iniciadoEm = new Date();
// Aberto pelo atalho da caixa rápida: a janela completa fica escondida.
const iniciarEscondido = process.argv.includes("--hidden") || pediuCaixa(process.argv);
let soqueteCaixa = null;

const caixa = new Caixa({
  BrowserWindow,
  alturaDaTela: () => screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workAreaSize.height,
  abrirLink: (url) => shell.openExternal(url),
  preload: path.join(__dirname, "preload.js"),
  saindo: () => saindo,
});

function pastaPreferencias() {
  return app.getPath("userData");
}

function segundoPlanoAtivo() {
  return preferencias.ler(pastaPreferencias()).segundoPlano;
}

function mostrarJanela() {
  if (!mainWindow) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

function sairDeVez() {
  saindo = true;
  app.quit();
}

function definirSegundoPlano(ativo) {
  preferencias.gravar(pastaPreferencias(), { segundoPlano: Boolean(ativo) });
  atualizarMenuBandeja();
  // O painel aberto atualiza a caixa de Configurações (se estiver na tela).
  if (mainWindow) mainWindow.webContents.send("zane:segundo-plano-mudou");
}

function atualizarMenuBandeja() {
  if (!tray || tray.isDestroyed()) return;
  tray.setContextMenu(
    Menu.buildFromTemplate(
      preferencias.menuBandeja(segundoPlanoAtivo(), {
        abrir: mostrarJanela,
        alternar: (item) => definirSegundoPlano(item.checked),
        sair: sairDeVez,
      })
    )
  );
}

// Sem bandeja (ex.: ambiente sem StatusNotifier) o app se comporta como antes:
// fechar a janela encerra o Zane.
function criarBandeja() {
  try {
    const icone = nativeImage.createFromPath(path.join(__dirname, "icons", "icon.png"));
    tray = new Tray(icone.resize({ width: 22, height: 22 }));
    tray.setToolTip("Zane");
    atualizarMenuBandeja();
    tray.on("click", mostrarJanela);
    trayOk = !tray.isDestroyed();
  } catch (err) {
    console.error("[zane-desktop] bandeja indisponível:", err.message);
    trayOk = false;
  }
}

function buscarNoBackend(port, apiKey, rota) {
  return new Promise((resolve) => {
    const req = http.get(
      { host: "127.0.0.1", port, path: rota, headers: { "X-API-Key": apiKey }, timeout: 5000 },
      (res) => {
        let corpo = "";
        res.on("data", (d) => (corpo += d));
        res.on("end", () => {
          try {
            resolve(res.statusCode === 200 ? JSON.parse(corpo) : null);
          } catch {
            resolve(null);
          }
        });
      }
    );
    req.on("error", () => resolve(null));
    req.on("timeout", () => req.destroy());
  });
}

// Os textos do desktop ficam em pt-BR: o app não tem mecanismo de i18n
// (o idioma do painel vive no navegador embutido, não no processo principal).
function verificarResumo(port) {
  const apiKey = lerApiKey(path.join(backendDir, ".env"));
  if (!apiKey) return;
  buscarNoBackend(port, apiKey, "/resumo-email/ultimo").then((resumo) => {
    if (!deveNotificar(resumo, ultimoNotificadoId, iniciadoEm)) return;
    ultimoNotificadoId = resumo.id;
    if (!Notification.isSupported()) return;
    Promise.all(["/agenda/hoje", "/lembretes"].map((rota) => buscarNoBackend(port, apiKey, rota))).then(
      ([agenda, lembretes]) => mostrarAviso(textoDoResumo(resumo, agenda, lembretes))
    );
  });
}

function mostrarAviso(texto) {
  const n = new Notification(texto);
  n.on("click", () => {
    mostrarJanela();
    if (mainWindow) mainWindow.webContents.executeJavaScript('location.hash = "#resumo"').catch(() => {});
  });
  n.show();
}

const convitesAvisados = new Set();

function verificarConvites(port) {
  const apiKey = lerApiKey(path.join(backendDir, ".env"));
  if (!apiKey) return;
  buscarNoBackend(port, apiKey, "/convites").then((convites) => {
    const avisos = avisosDeConvites(convites, convitesAvisados, iniciadoEm);
    if (Notification.isSupported()) avisos.forEach(mostrarAviso);
  });
}

function enviarAoBackend(port, apiKey, rota, dados) {
  const corpo = JSON.stringify(dados);
  const req = http.request({
    host: "127.0.0.1", port, path: rota, method: "POST", timeout: 5000,
    headers: { "X-API-Key": apiKey, "Content-Type": "application/json", "Content-Length": Buffer.byteLength(corpo) },
  }, (res) => res.resume());
  req.on("error", () => {});
  req.on("timeout", () => req.destroy());
  req.end(corpo);
}

const lembretesAvisados = new Set();

function verificarLembretes(port) {
  const apiKey = lerApiKey(path.join(backendDir, ".env"));
  // Sem notificação no sistema, não confirma: o painel mostra como atrasado.
  if (!apiKey || !Notification.isSupported()) return;
  buscarNoBackend(port, apiKey, "/lembretes/avisos").then((lembretes) => {
    if (!Array.isArray(lembretes)) return;
    avisosDeLembretes(lembretes, lembretesAvisados).forEach(mostrarAviso);
    lembretes.forEach((l) => enviarAoBackend(port, apiKey, `/lembretes/${l.id}/avisado`, { quando: l.quando }));
  });
}

const compromissosAvisados = new Set();

function verificarCompromissos(port) {
  const apiKey = lerApiKey(path.join(backendDir, ".env"));
  if (!apiKey || !Notification.isSupported()) return;
  buscarNoBackend(port, apiKey, "/agenda/avisos").then((compromissos) => {
    if (!Array.isArray(compromissos)) return;
    avisosDeCompromissos(compromissos, compromissosAvisados).forEach(mostrarAviso);
    compromissos.forEach((c) => enviarAoBackend(port, apiKey, "/agenda/avisos/avisado", { id: c.id, inicio: c.inicio }));
  });
}

function iniciarAvisoDoResumo(port) {
  // Resumos anteriores ao início do app não geram aviso (ver deveNotificar).
  avisoTimer = setInterval(() => {
    verificarResumo(port);
    verificarConvites(port);
  }, 60000);
  verificarLembretes(port);
  lembretesTimer = setInterval(() => {
    verificarLembretes(port);
    verificarCompromissos(port);
  }, 15000);
}

// Só avisa quando há algo para a pessoa fazer: mudanças de código aprovadas
// que ficaram na versão anterior, ou uma atualização que falhou.
function avisarAtualizacao() {
  if (!atualizacao || !mainWindow) return;
  if (atualizacao.erro) {
    dialog.showMessageBox(mainWindow, {
      type: "warning",
      title: "Zane",
      message: "Não foi possível atualizar o Zane",
      detail: `Ele continua funcionando na versão anterior e tenta de novo na próxima vez que abrir.\n\n${atualizacao.erro}`,
    });
  } else if (atualizacao.tinhaMudancas) {
    dialog.showMessageBox(mainWindow, {
      type: "info",
      title: "Zane",
      message: `Zane atualizado para a versão ${atualizacao.para}`,
      detail: `As mudanças de código que você tinha aprovado não valem nesta versão. O código anterior está guardado em:\n${atualizacao.backup}`,
    });
  }
}

app.on("second-instance", (_e, argv) => {
  if (pediuCaixa(argv)) caixa.alternar();
  else mostrarJanela();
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

  ({ atualizacao } = ensureSeeded({ seedAppDir, seedEnvExample, backendDir }));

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
    backgroundColor: "#0B0A0D", // sem clarão branco enquanto o painel carrega
    show: !preferencias.comecarEscondido({ hidden: iniciarEscondido, trayOk, segundoPlano: segundoPlanoAtivo() }),
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  // Google recusa login em janelas embutidas: links externos vão para o navegador do sistema.
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//i.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });

  mainWindow.on("close", (event) => {
    if (preferencias.fecharEsconde({ trayOk, saindo, segundoPlano: segundoPlanoAtivo() })) {
      event.preventDefault();
      mainWindow.hide();
    }
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
    caixa.destruir(); // escondida, ela impediria o app de encerrar
  });

  // O painel vem do backend local: limpar o cache HTTP garante que uma
  // atualização apareça na hora, mesmo com uma cópia antiga guardada sem
  // Cache-Control (o Chromium a reusava por horas sem perguntar ao servidor).
  await mainWindow.webContents.session.clearCache().catch(() => {});
  await mainWindow.loadURL(`http://127.0.0.1:${port}`);
}

app.whenReady().then(async () => {
  // app.quit() não interrompe este código: sem isto, a segunda instância
  // ainda ligava um backend, que ficava órfão depois de ela sair.
  if (!gotLock) return;

  const port = await startBackend();
  if (!port) return;

  criarBandeja();
  await createWindow(port);
  avisarAtualizacao();
  iniciarAvisoDoResumo(port);
  buildMenu({ backend, backendDir, mainWindow: () => mainWindow });

  if (pediuCaixa(process.argv)) caixa.mostrar();
  soqueteCaixa = await abrirSoquete({ caminho: caminhoDoSoquete(), aoAlternar: () => caixa.alternar() });
  // A caixa é um extra: se não carregar, o Zane segue funcionando.
  const criarCaixa = () => caixa.criar(port).catch((err) => console.error("[zane-desktop] caixa rápida indisponível:", err.message));
  await criarCaixa();

  app.on("activate", () => {
    if (!mainWindow) createWindow(port).then(criarCaixa);
  });
});

app.on("window-all-closed", () => {
  if (trayOk && segundoPlanoAtivo() && !saindo) return;
  if (process.platform !== "darwin") app.quit();
});

app.on("before-quit", (event) => {
  saindo = true;
  if (soqueteCaixa) soqueteCaixa.close(); // também apaga o arquivo do soquete
  soqueteCaixa = null;
  if (avisoTimer) clearInterval(avisoTimer);
  if (lembretesTimer) clearInterval(lembretesTimer);
  if (backend && backend.isRunning()) {
    event.preventDefault();
    backend.shutdown().then(() => {
      backend = null;
      app.quit();
    });
  }
});

// Síncrono de propósito: a chave precisa estar pronta antes dos scripts do painel.
ipcMain.on("zane:chave-de-acesso", (event) => {
  const quadro = event.senderFrame;
  const permitido = quadro && !quadro.parent && backend && ehPaginaDoPainel(quadro.url, backend.port);
  event.returnValue = permitido ? lerApiKey(path.join(backendDir, ".env")) : null;
});

ipcMain.handle("zane:restart-backend", async () => {
  if (!backend) return { status: "erro", motivo: "backend não iniciado" };
  await backend.restart();
  if (mainWindow) mainWindow.reload();
  caixa.recarregar();
  return { status: "ok" };
});

ipcMain.handle("zane:set-autostart", (_e, ativo) => {
  autostart.ativar(Boolean(ativo), { app });
  return autostart.estaAtivo({ app });
});

// Pedidos da caixa rápida: só valem vindos da janela dela.
function daCaixa(canal, funcao) {
  ipcMain.on(canal, (event, ...dados) => {
    if (caixa.eDaCaixa(event.sender)) funcao(...dados);
  });
}
daCaixa("zane:caixa-esconder", () => caixa.esconder());
daCaixa("zane:caixa-mudou", () => {
  if (mainWindow) mainWindow.webContents.send("zane:algo-mudou");
});
daCaixa("zane:caixa-abrir-no-zane", (conversa) => {
  caixa.esconder();
  mostrarJanela();
  if (mainWindow && conversa) mainWindow.webContents.send("zane:continuar-conversa", conversa);
});

ipcMain.handle("zane:get-autostart", () => autostart.estaAtivo({ app }));

// Segundo plano: com a opção ligada, fechar a janela deixa o Zane na bandeja.
// `bandeja` diz se há bandeja neste sistema (sem ela, fechar sempre encerra).
function estadoSegundoPlano() {
  return { ativo: segundoPlanoAtivo(), bandeja: trayOk };
}

ipcMain.handle("zane:get-segundo-plano", () => estadoSegundoPlano());

ipcMain.handle("zane:set-segundo-plano", (_e, ativo) => {
  definirSegundoPlano(ativo);
  return estadoSegundoPlano();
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
  caixa.recarregar();
        resolve({ status: "ok" });
      } catch (err) {
        resolve({ status: "erro", motivo: err.message });
      }
    });
  });
});
