"use strict";
// Hook do electron-builder (campo "afterPack" do package.json).
// Copia o Python vendorizado certo (por SO + arquitetura) para dentro de
// resources/python do pacote final. Usado no lugar de "extraResources"
// fixo por plataforma porque o macOS precisa distinguir x64 de arm64, e o
// electron-builder não resolve isso bem só com "extraResources" estático.
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");
const { listPackage } = require("@electron/asar");
const { verificarPrivacidade } = require("./verificar-privacidade");

// Arch.ia32=0, Arch.x64=1, Arch.armv7l=2, Arch.arm64=3, Arch.universal=4
// (enum interno do electron-builder - confirme contra a versão instalada
// se o mapeamento abaixo parecer errado num build futuro).
const ARCH_NAMES = { 0: "ia32", 1: "x64", 2: "armv7l", 3: "arm64", 4: "universal" };

const TRIPLE_BY_PLATFORM_ARCH = {
  "linux-x64": "linux-x64",
  "win32-x64": "win-x64",
  "darwin-x64": "mac-x64",
  "darwin-arm64": "mac-arm64",
};

module.exports = async function afterPack(context) {
  const archName = ARCH_NAMES[context.arch] || "x64";
  const key = `${context.electronPlatformName}-${archName}`;
  const vendorFolder = TRIPLE_BY_PLATFORM_ARCH[key];

  if (!vendorFolder) {
    throw new Error(`Sem Python vendorizado mapeado para ${key}.`);
  }

  const src = path.join(__dirname, "..", "vendor", vendorFolder, "python");
  if (!fs.existsSync(src)) {
    throw new Error(
      `Python vendorizado não encontrado em ${src} - rode ` +
        `fetch-python.sh e vendor-python.sh para ${vendorFolder} antes de empacotar.`
    );
  }

  const resourcesDir =
    context.electronPlatformName === "darwin"
      ? path.join(
          context.appOutDir,
          `${context.packager.appInfo.productFilename}.app`,
          "Contents",
          "Resources"
        )
      : path.join(context.appOutDir, "resources");

  verificarPrivacidade({
    pastaSeed: path.join(resourcesDir, "app-seed"),
    arquivosAsar: listPackage(path.join(resourcesDir, "app.asar"), { isPack: false }),
    pacote: require("../package.json"),
  });
  console.log("[afterPack] Nenhum dado pessoal encontrado no pacote");

  const dest = path.join(resourcesDir, "python");
  // verbatimSymlinks: sem isso, o Node reescreve links relativos
  // (bin/python3 -> python3.12) como caminhos absolutos da máquina do build,
  // que não existem no computador de quem instala.
  fs.cpSync(src, dest, { recursive: true, verbatimSymlinks: true });
  console.log(`[afterPack] Python vendorizado (${vendorFolder}) copiado para ${dest}`);

  verificarLinks(dest);
  verificarPython(dest, context.electronPlatformName);
};

// Falha o build se algum link simbólico apontar para fora do pacote.
function verificarLinks(raiz) {
  const ruins = [];
  const visitar = (pasta) => {
    for (const item of fs.readdirSync(pasta, { withFileTypes: true })) {
      const caminho = path.join(pasta, item.name);
      if (item.isSymbolicLink()) {
        const alvo = fs.readlinkSync(caminho);
        const resolvido = path.resolve(path.dirname(caminho), alvo);
        if (path.isAbsolute(alvo) || !resolvido.startsWith(raiz + path.sep)) {
          ruins.push(`${path.relative(raiz, caminho)} -> ${alvo}`);
        }
      } else if (item.isDirectory()) {
        visitar(caminho);
      }
    }
  };
  visitar(raiz);
  if (ruins.length) {
    throw new Error(`[afterPack] Links que apontam para fora do pacote:\n  ${ruins.join("\n  ")}`);
  }
}

// Executa o mesmo binário que o main.js usa e importa as dependências do backend.
function verificarPython(raiz, plataforma) {
  const bin = plataforma === "win32" ? path.join(raiz, "python.exe") : path.join(raiz, "bin", "python3");
  const saida = execFileSync(bin, ["-c", "import fastapi, uvicorn, chromadb, fastembed, anthropic, libzim; print('ok')"], {
    encoding: "utf8",
  }).trim();
  if (saida !== "ok") throw new Error(`[afterPack] Python empacotado não respondeu como esperado: ${saida}`);
  console.log(`[afterPack] Python empacotado verificado (${bin})`);
}
