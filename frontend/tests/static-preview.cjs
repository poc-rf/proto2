const { spawn } = require("node:child_process");
const { resolve } = require("node:path");

async function startPreview(t) {
  const server = spawn(
    "python3",
    ["-u", "-m", "http.server", "0", "--bind", "127.0.0.1", "--directory", resolve(__dirname, "../dist")],
    { stdio: ["ignore", "pipe", "ignore"] },
  );
  t.after(() => server.kill());
  const port = await new Promise((resolvePort, reject) => {
    server.once("error", reject);
    server.once("exit", (code) => reject(new Error("Static preview stopped: " + code)));
    server.stdout.once("data", (chunk) => {
      const port = /port (\d+)/.exec(chunk.toString())?.[1];
      if (port) resolvePort(port);
      else reject(new Error(chunk.toString()));
    });
  });
  return `http://127.0.0.1:${port}`;
}

module.exports = { startPreview };
