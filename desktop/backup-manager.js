"use strict";
const fs = require("fs");
const path = require("path");
const { ZipArchive } = require("archiver");
const extract = require("extract-zip");

function timestamp() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`;
}

// Equivalente nativo do antigo backup.sh: compacta o banco (zane.db) e a
// memória vetorial (memory/) num .zip dentro de backups/. Não inclui
// code_backups/ nem sandbox_test/ (artefatos internos regeneráveis) nem logs/.
function backupNow(backendDir) {
  const dataDir = path.join(backendDir, "data");
  const backupsDir = path.join(backendDir, "backups");
  fs.mkdirSync(backupsDir, { recursive: true });

  const dest = path.join(backupsDir, `zane-backup-${timestamp()}.zip`);

  return new Promise((resolve, reject) => {
    const output = fs.createWriteStream(dest);
    const archive = new ZipArchive({ zlib: { level: 9 } });

    output.on("close", () => resolve({ path: dest, bytes: archive.pointer() }));
    archive.on("error", reject);
    archive.pipe(output);

    const dbPath = path.join(dataDir, "zane.db");
    if (fs.existsSync(dbPath)) archive.file(dbPath, { name: "zane.db" });

    const memoryPath = path.join(dataDir, "memory");
    if (fs.existsSync(memoryPath)) archive.directory(memoryPath, "memory");

    archive.finalize();
  });
}

// Equivalente nativo do antigo restore.sh. Chame com o backend já parado
// (o chamador - menu.js - é responsável por isso) para evitar escrita
// concorrente durante a extração.
async function restoreFromZip(backendDir, zipPath) {
  const dataDir = path.join(backendDir, "data");
  fs.mkdirSync(dataDir, { recursive: true });
  await extract(zipPath, { dir: dataDir });
  return { status: "ok" };
}

module.exports = { backupNow, restoreFromZip };
