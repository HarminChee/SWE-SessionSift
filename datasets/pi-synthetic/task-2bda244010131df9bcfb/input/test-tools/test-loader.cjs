"use strict";

const path = require("node:path");
const {pathToFileURL} = require("node:url");

// The declared modules share one process; node:test still owns its assertions and exit status.
(async () => {
  for (const name of process.argv.slice(2)) {
    await import(pathToFileURL(path.resolve(name)).href);
  }
})().catch(error => {
  process.stderr.write(String(error.stack || error) + "\n");
  process.exitCode = 1;
});
