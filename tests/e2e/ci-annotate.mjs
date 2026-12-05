// CI only (ci.yml sets NODE_OPTIONS=--import ./tests/e2e/ci-annotate.mjs): when a browser test fails, also print the
// error as a GitHub Actions "::error::" line. Those annotations can be read without signing in to GitHub, unlike the logs.
const script = (process.argv[1] || '').split('\\').join('/').replace(/^.*\/tests\/e2e\//, 'tests/e2e/');
const esc = s => String(s).replace(/%/g, '%25').replace(/\r/g, '%0D').replace(/\n/g, '%0A');
function report(err) {
  const text = (err && (err.stack || err.message)) || String(err);
  const game = process.env.GAME ? ` (GAME=${process.env.GAME})` : '';
  process.stdout.write(`::error title=${esc(script + game)}::${esc(text.replace(/\x1b\[[0-9;]*m/g, '').slice(0, 6000))}\n`);
}
process.on('uncaughtException', err => { report(err); process.exit(1); });
process.on('unhandledRejection', err => { report(err); process.exit(1); });
