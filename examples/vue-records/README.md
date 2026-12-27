# Vue3 + Moraine REST local development
## 真实 Vue3 前端连接中文 Moraine 后端

This optional example intentionally keeps two processes: Vue/Vite owns the
browser UI, Moraine owns HTTP routing and the SQLite database. Neither is a
production service; only synthetic test records should be used.

### Backend in terminal 1

From the SDK root, choose a new standalone project directory:

```sh
SDK="$PWD"
python3 "$SDK/tools/quickstart.py" create zh-crud-dev "$HOME/dev/projects/vue-records-api"
cd "$HOME/dev/projects/vue-records-api"
```

In `main.zh`, change `记录.serve_dev(8765, 100000, 允许修改)` to
`记录.serve_rest_dev(8765, 100000, 允许修改)`. Then:

```sh
"$SDK/moraine" zh lower --project . main.zh > main.mor
"$SDK/moraine" project lock --project .
"$SDK/moraine" project build --project . --locked
./.moraine/zhcruddev
```

Wait for `port=8765`. If the directory or port already exists, make a fresh
project or choose free ports and update both configurations consistently;
do not overwrite or stop somebody else's service. The database is the
project's own items.db.

### Frontend in terminal 2

Node.js ^20.19 or >=22.12, npm, and network access to the npm package registry
are required for this optional frontend. Vue, Vite and their transitive
dependencies are pinned by package-lock.json and installed separately;
the SDK does not vendor their code or binary artifacts.

```sh
SDK="$HOME/dev/moraine-0.99.2" # adjust to your actual SDK directory
cd "$SDK/examples/vue-records"
npm ci --ignore-scripts
npm run dev
```

Open exactly http://127.0.0.1:5173 (not a different hostname). Create, edit,
browse and delete records; browser requests use the same-origin `/api/records`
path. The small development-only bridge verifies local peer, exact Host,
Origin for mutations, fetch-site, path, method and body size; it forwards
only a fixed loopback endpoint, removing browser headers and credentials.
Direct requests with Origin to Moraine remain rejected. It does not provide
authentication, production deployment, public TLS, a general proxy, or
CORS. The browser UI has a small four-record pagination contract.

The Vite build checks component compilation only; `npm run build` does not
produce a deployable backend or proxy. The bridge is mounted in the development
server only, not in the static build or preview server.

### Reproducible checks

From this directory after `npm ci`, first run `npm run build`, then:

```sh
python3 test_e2e.py --transport-only
```

For real Chromium checks, install Python Playwright and provision Chromium
in your environment, or point `MORAINE_CHROMIUM` at an installed Chromium
executable, then run `python3 test_e2e.py`. The script builds a fresh native
Moraine app in a temporary directory, runs the actual Vite server and checks
the guarded local transport, CRUD UI, reload/persistence and SQLite state.
It refuses to run if either fixed port is in use and cleans up its own
processes/temporary database. No remote service or credentials are required
after dependencies are installed.
