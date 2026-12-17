# Offline LeetCode

Practice LeetCode problems with no internet: on a plane, a train, or anywhere the Wi-Fi is bad.

It's a small local website built on the [doocs/leetcode](https://github.com/doocs/leetcode) problem collection. It has about 3,600 problem statements, a Python editor with syntax highlighting, and a grader that checks your solution the way LeetCode's Run button does.

![Solving a problem in the light theme](docs/screenshot-light.png)

## Quick start

**Do the setup while you have internet.** After that, everything runs offline.

### With Docker

```bash
git clone https://github.com/travella08/offline-lc.git
cd offline-lc
docker compose up -d --build     # first build downloads the problems and checks the grader (~5 min)
```

Open http://localhost:8080. To be sure it works offline, turn off Wi-Fi and run one problem.

- Stop: `docker compose down`
- Start again (works offline): `docker compose up -d`

### Without Docker

Needs Python 3.10 or newer. Nothing else is required; `pip install sortedcontainers` is optional, since a few solutions use it, as on LeetCode.

```bash
git clone https://github.com/travella08/offline-lc.git
cd offline-lc
git clone --depth 1 https://github.com/doocs/leetcode.git leetcode
python3 server.py                # first run builds data/index.json (~3–5 min), then serves on :8080
```

## Using it

1. **Pick a problem** from the list. Search by number, title or topic, filter by difficulty and status, or open a random unsolved one.
2. **Write your solution** in the editor. Common imports (`collections`, `heapq`, `bisect`, `math`, `functools`, `itertools`) and `ListNode` / `TreeNode` are already available, as on LeetCode.
3. **Run it** with <kbd>Ctrl</kbd>/<kbd>⌘</kbd> + <kbd>Enter</kbd>. Each example shows your output next to the expected one. Anything you `print()` appears under "Printed".
4. **Add your own tests** in the *Your tests* tab, in the same format as the examples (`nums = [5,5,1], target = 10`). The expected output comes from the reference solution, so these are real checks.

| Key | Action |
|---|---|
| <kbd>Ctrl</kbd>/<kbd>⌘</kbd> + <kbd>Enter</kbd> | Run |
| <kbd>Ctrl</kbd>/<kbd>⌘</kbd> + <kbd>S</kbd> | Save |
| <kbd>Ctrl</kbd>/<kbd>⌘</kbd> + <kbd>/</kbd> | Comment or uncomment lines |
| <kbd>Tab</kbd> / <kbd>Shift</kbd> + <kbd>Tab</kbd> | Indent / dedent (works on selections) |
| <kbd>/</kbd> | Jump to search |

There's a light and a dark theme. The app follows your system setting, and the button at the top of the list switches it.

![The dark theme](docs/screenshot-dark.png)

## How grading works

LeetCode's hidden test cases aren't public, so the grader does the next best thing:

- **It runs your code on every example** from the problem statement.
- **It runs the repo's reference `Solution.py` on the same inputs** and compares the two. That handles in-place problems (`merge`, `removeDuplicates` and its "first k elements" rule) and design problems (`LRUCache`, etc.).
- **It converts linked lists and trees** from LeetCode's array notation (`[1,2,3]`, `[3,9,20,null,null,15,7]`), even if you don't write type hints.
- **If only the order differs**, the result is *Accepted (order ignored)*. That's correct for problems that say "return in any order"; for any other problem, treat it as wrong.
- **There's a 10-second limit per run**, so infinite loops show up as *Time Limit Exceeded*. Change the limit with `LC_TIMEOUT`.

When the index is built, every problem is checked: the reference solution must pass its own examples, and blank starter code must fail. About 3,380 problems pass that check and can be graded. The rest are hidden by default but still readable: randomized problems, interactive APIs (`read4`, `isBadVersion`), and special node types (Clone Graph, random pointers). For those, compare your answer using **Show solution**.

Passing the examples doesn't prove your solution is fast enough. Add a large input under *Your tests* when it matters.

## Where your data goes

Everything stays on your machine. The site only listens on `localhost`.

| What | Where |
|---|---|
| Your code, one `.py` file per problem | `my-solutions/solutions/` (Docker) or `user/solutions/` |
| Solved / attempted status | `my-solutions/progress.json` (Docker) or `user/progress.json` |
| Your tests and filter settings | Your browser's local storage |

These folders are in `.gitignore`, so your solutions aren't pushed by accident. To publish them, remove `my-solutions/` from `.gitignore`.

## Project layout

```
server.py        local web server (Python standard library only) and the HTTP API
indexer.py       parses doocs/leetcode into data/index.json and checks the grader on each problem
lcparse.py       reads examples from problem statements and makes starter code
runner.py        runs your code and the reference solution in a subprocess and compares results
static/          the whole frontend: one HTML file, no build step, no CDN
Dockerfile       clones the problems, trims them to English statements + Python solutions, builds the index
```

### Changing the frontend

Edit `static/index.html` and refresh the page. With Docker, `docker-compose.yml` loads `static/` from your disk, so no rebuild is needed. Colors are CSS variables at the top of the file. Keep it free of CDN links so it still works offline.

### Settings

| Variable | Default | Purpose |
|---|---|---|
| `LC_PORT` | `8080` | Port |
| `LC_TIMEOUT` | `10` | Seconds allowed per run |
| `LC_REPO` | `./leetcode` | Path to the doocs/leetcode clone |
| `LC_USER` | `./user` | Where your code and progress are saved |

## Credits

Problem statements and reference solutions come from [doocs/leetcode](https://github.com/doocs/leetcode) (CC BY-SA 4.0). They're downloaded when you build and aren't stored in this repository. Problems are © LeetCode. This project is meant for personal, offline practice and isn't affiliated with LeetCode.
