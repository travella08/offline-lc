# offline-lc

A small online judge and web IDE that runs on your laptop, so you can practice coding problems without internet.

It uses the problems from [doocs/leetcode](https://github.com/doocs/leetcode), which has about 3,600 problems with reference solutions. You pick a problem, write a Python solution, and run it to see if it's correct.

![Light theme](docs/screenshot-light.png)

## Setup

Set it up while you still have internet. After that, it works offline.

### With Docker

```bash
git clone https://github.com/travella08/offline-lc.git
cd offline-lc
docker compose up -d --build
```

The first build takes about 5 minutes. It downloads the problems and checks the grader on each one. When it's done, open http://localhost:8080.

After the first build, you can start and stop it offline with `docker compose up -d` and `docker compose down`.

### Without Docker

You need Python 3.10 or newer.

```bash
git clone https://github.com/travella08/offline-lc.git
cd offline-lc
git clone --depth 1 https://github.com/doocs/leetcode.git leetcode
python3 server.py
```

The first run also takes about 5 minutes to build the problem index. No packages are required. Installing `sortedcontainers` is optional, since a few solutions use it.

Before you travel, turn off Wi-Fi and solve one problem to make sure everything works.

## Usage

1. Pick a problem from the list. You can search, filter by difficulty, status, or topic, or open a random unsolved problem.
2. Write your solution in the editor.
3. Press Ctrl+Enter (Cmd+Enter on Mac) to run it. You'll see your output and the expected output for each example, along with anything you printed.

You can add your own test cases in the **Your tests** tab, using the same format as the examples, such as `nums = [], target = 0`. The expected output comes from the reference solution, so your own tests are checked the same way as the examples.

| Shortcut | Action |
|---|---|
| Ctrl/Cmd + Enter | Run |
| Ctrl/Cmd + S | Save |
| Ctrl/Cmd + / | Comment or uncomment lines |
| Tab / Shift + Tab | Indent or unindent |
| / | Search |

There is also a dark theme.

![Dark theme](docs/screenshot-dark.png)

## How grading works

LeetCode's hidden test cases are not public. Instead, the grader runs your code and the reference solution on the same inputs and compares the results. This works for in-place problems like `merge` and design problems like `LRUCache`. Linked lists and trees are built from the usual array format, such as `[1,2,null,3]`.

A few things to know:

- If your answer is correct but in a different order, the result is "Accepted (order ignored)". This is correct only if the problem allows any order.
- Each run has a 10-second time limit. You can change it with the `LC_TIMEOUT` environment variable.
- Passing the examples does not mean your solution is fast enough. Add a large test case to check.
- About 220 problems can't be graded, such as randomized problems, interactive problems like `isBadVersion`, and Clone Graph. They are hidden by default, but you can still read them and view the solution.

## Your data

Your code is saved as `.py` files in `my-solutions/solutions/`, and your progress is saved in `my-solutions/progress.json`. Without Docker, these are in `user/` instead. Nothing leaves your computer, and nothing syncs to your LeetCode account. These folders are in `.gitignore`, so they won't be pushed by accident.

## Project structure

| File | Purpose |
|---|---|
| `server.py` | Local web server (Python standard library only) |
| `indexer.py` | Builds the problem index and checks the grader on each problem |
| `lcparse.py` | Reads examples from problem statements and creates starter code |
| `runner.py` | Runs your code and the reference solution and compares the results |
| `static/index.html` | The frontend, in a single file |

With Docker, `static/` is loaded from disk, so you can edit `index.html` and refresh the page to see your changes.

## Credits

Problems and reference solutions are from [doocs/leetcode](https://github.com/doocs/leetcode) (CC BY-SA 4.0). They are downloaded during setup and are not included in this repository. Problems are © LeetCode. This project is not affiliated with LeetCode and is meant for personal practice.
