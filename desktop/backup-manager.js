"use strict";
const fs = require("fs");
const path = require("path");
const { ZipArchive } = require("archiver");
const yauzl = require("yauzl");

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
  await extrairZipSeguro(zipPath, dataDir);
  return { status: "ok" };
}

// Extrai o zip recusando o que um backup do Zane nunca contém e que um zip
// malicioso usaria para gravar fora da pasta de dados: links simbólicos e
// caminhos absolutos ou com "..". A checagem de caminhos do yauzl
// (decodeStrings) é a primeira barreira; a comparação com a raiz é a segunda.
const S_IFMT = 0o170000;
const S_IFLNK = 0o120000;

function extrairZipSeguro(zipPath, destino) {
  const raiz = path.resolve(destino);
  return new Promise((resolve, reject) => {
    yauzl.open(zipPath, { lazyEntries: true, decodeStrings: true, validateEntrySizes: true }, (err, zip) => {
      if (err) return reject(new Error(`Não foi possível ler o backup: ${err.message}`));
      let terminou = false;
      const falhar = (e) => {
        if (terminou) return;
        terminou = true;
        zip.close();
        reject(e);
      };
      zip.on("error", falhar);
      zip.on("end", () => {
        if (!terminou) { terminou = true; resolve(); }
      });
      zip.on("entry", (entry) => {
        const nome = entry.fileName;
        const alvo = path.resolve(raiz, nome);
        if (alvo !== raiz && !alvo.startsWith(raiz + path.sep)) {
          return falhar(new Error(`Backup recusado: o caminho "${nome}" sai da pasta de dados.`));
        }
        if (((entry.externalFileAttributes >>> 16) & S_IFMT) === S_IFLNK) {
          return falhar(new Error(`Backup recusado: "${nome}" é um link simbólico.`));
        }
        if (nome.endsWith("/")) {
          fs.mkdirSync(alvo, { recursive: true });
          return zip.readEntry();
        }
        fs.mkdirSync(path.dirname(alvo), { recursive: true });
        zip.openReadStream(entry, (e, leitura) => {
          if (e) return falhar(e);
          const escrita = fs.createWriteStream(alvo);
          leitura.on("error", falhar);
          escrita.on("error", falhar);
          escrita.on("close", () => zip.readEntry());
          leitura.pipe(escrita);
        });
      });
      zip.readEntry();
    });
  });
}

module.exports = { backupNow, restoreFromZip };
