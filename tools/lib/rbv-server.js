// The server/ folder of the installed rbv core (it has node_modules/playwright-core and lib/_chromium), found the way
// rbv itself runs, so a move of the core never silently skips the browser tests. RB overrides it.
const fs = require('fs'), path = require('path'), os = require('os'), cp = require('child_process');
module.exports = function () {
  if (process.env.RB) return process.env.RB;
  try {
    const bin = cp.execSync('command -v rbv', { shell: '/bin/bash' }).toString().trim();
    return path.join(path.dirname(fs.realpathSync(bin)), '..');
  } catch (e) { return path.join(os.homedir(), 'projects/remote-browser-core/server'); }
};
