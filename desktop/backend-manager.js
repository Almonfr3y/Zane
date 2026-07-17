"use strict";
const { spawn } = require("child_process");
const http = require("http");
const fs = require("fs");
const path = require("path");

// Orquestra o processo Python (uvicorn) do backend do Zane: sobe, espera
// ficar saudável (/health), reinicia e encerra de forma controlada.
class BackendManager {
  constructor({ pythonBin, cwd, port, logFile }) {
    this.pythonBin = pythonBin;
    this.cwd = cwd;
    this.port = port;
    this.logFile = logFile;
    this.child = null;
  }

  start() {
    fs.mkdirSync(path.dirname(this.logFile), { recursive: true });
    const logStream = fs.createWriteStream(this.logFile, { flags: "a" });

    this.child = spawn(
      this.pythonBin,
      ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(this.port)],
      { cwd: this.cwd, stdio: ["ignore", "pipe", "pipe"] }
    );

    this.child.stdout.pipe(logStream);
    this.child.stderr.pipe(logStream);

    this.child.on("exit", (code, signal) => {
      logStream.write(`\n[zane-desktop] backend saiu (code=${code} signal=${signal})\n`);
      this.child = null;
    });

    return this.child;
  }

  isRunning() {
    return this.child !== null && this.child.exitCode === null;
  }

  waitForHealth({ timeoutMs = 30000, intervalMs = 400 } = {}) {
    const url = `http://127.0.0.1:${this.port}/health`;
    const deadline = Date.now() + timeoutMs;

    const attempt = () =>
      new Promise((resolve, reject) => {
        const req = http.get(url, { timeout: 1500 }, (res) => {
          res.resume();
          if (res.statusCode === 200) resolve(true);
          else reject(new Error(`status ${res.statusCode}`));
        });
        req.on("error", reject);
        req.on("timeout", () => {
          req.destroy();
          reject(new Error("timeout"));
        });
      });

    const loop = async () => {
      while (Date.now() < deadline) {
        if (!this.isRunning()) {
          throw new Error("processo do backend encerrou antes de responder /health - veja o log");
        }
        try {
          await attempt();
          return true;
        } catch (_) {
          await new Promise((r) => setTimeout(r, intervalMs));
        }
      }
      throw new Error("backend não respondeu em /health a tempo");
    };

    return loop();
  }

  // Encerramento gracioso: SIGTERM, aguarda gracefulTimeoutMs, senão força SIGKILL.
  // Nota: no Windows não existe SIGTERM real - o Node emula com TerminateProcess
  // (equivalente a um kill duro). O SQLite roda em modo WAL, que tolera bem isso.
  shutdown({ gracefulTimeoutMs = 5000 } = {}) {
    if (!this.isRunning()) return Promise.resolve();
    const child = this.child;
    return new Promise((resolve) => {
      const timer = setTimeout(() => {
        if (child.exitCode === null) child.kill("SIGKILL");
      }, gracefulTimeoutMs);

      child.once("exit", () => {
        clearTimeout(timer);
        resolve();
      });

      child.kill("SIGTERM");
    });
  }

  async restart() {
    await this.shutdown();
    this.start();
    await this.waitForHealth();
  }
}

module.exports = { BackendManager };
