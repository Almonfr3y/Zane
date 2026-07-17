"use strict";
const net = require("net");

function checkPort(port) {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on("error", reject);
    server.listen({ host: "127.0.0.1", port }, () => {
      const assigned = server.address().port;
      server.close(() => resolve(assigned));
    });
  });
}

// Tenta a porta preferida; se estiver ocupada, pede uma porta efêmera livre ao SO.
async function pick(preferred = 8756) {
  try {
    return await checkPort(preferred);
  } catch (_) {
    return checkPort(0);
  }
}

module.exports = { pick };
