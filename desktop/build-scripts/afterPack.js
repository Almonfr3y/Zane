"use strict";
// Hook do electron-builder (campo "afterPack" do package.json).
// Copia o Python vendorizado certo (por SO + arquitetura) para dentro de
// resources/python do pacote final. Usado no lugar de "extraResources"
// fixo por plataforma porque o macOS precisa distinguir x64 de arm64, e o
// electron-builder não resolve isso bem só com "extraResources" estático.
const fs = require("fs");
const path = require("path");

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

  const dest = path.join(resourcesDir, "python");
  fs.cpSync(src, dest, { recursive: true });
  console.log(`[afterPack] Python vendorizado (${vendorFolder}) copiado para ${dest}`);
};
