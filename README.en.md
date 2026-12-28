# Homework book (dsh-homework-book)

An unofficial DeepSeek Harness (DSH) plugin. Click the book icon in the top-right corner to see **pinned Chaoxing (学习通)** courses' assignments and exams.

![Panel preview](assets/screenshot-1.png)

> Not affiliated with Chaoxing. The plugin only reads assignment and exam information. It never submits assignments, starts an exam, or modifies any Chaoxing data.

> **Pinned-course limitation:** This version only reliably reads courses you have **pinned** in Chaoxing. Unpinned courses may be missed, misread, or mixed up; pin the courses you want to view in Chaoxing before refreshing. This limitation is planned to be improved in a future version.

## Features

- Book icon in the top-right corner with an unfinished-count badge
- Three assignment groups: **Open**, **Done · not yet due**, and **History**, each collapsible
- A separate **Exams** group below Open, showing both pending and completed exams; completed exams are dimmed, pending exams show remaining time
- Only courses you **pinned** in Chaoxing are reliably supported; unpinned courses may be missed or misread
- The refresh button in the panel header runs one read-only scrape; the icon spins until the scrape finishes
- When the login session expires, a **Log in** button appears; it opens an Edge window for you to sign in
- Double-click an assignment or exam row to open the corresponding Chaoxing page
- Data is re-read from disk every 60 seconds. Nothing is scraped automatically
- All data and login cookies stay on your machine

## Requirements

| Item | Notes |
|---|---|
| DSH | Tested on DSH Desktop **0.2.2-rc.5**; 0.1.0 also passed an isolated-profile install check on **0.4.0-rc.1** |
| OS | Windows 10/11, using the installed Microsoft Edge |
| Python | 3.10 or newer |
| Python packages | `pip install -r scraper/requirements.txt` (`playwright`, `lxml`) |
| Network | Access to Chaoxing |

The login window uses a dedicated Edge profile and does not touch your everyday browser.

## Install

1. Clone or download this repository.
2. In DSH open **Plugins → Add plugin** and select this directory.
3. Make sure **Homework book** is enabled, then open any conversation.
4. Click the book icon in the top-right corner.

If the package is published to npm:

```sh
dsh plugin --profile <profile> add dsh-homework-book
```

On DSH Desktop, install from the Plugins page instead of running the CLI while the app is open.

## First use

1. Pin the courses you want to view in Chaoxing first; this version only reliably reads pinned courses, and unpinned courses may be missed or misread.
2. Click the book icon, then the **refresh** button.
3. If the panel reports that the login session expired, click **Log in** and complete the sign-in in the Edge window.
4. The window closes by itself after a successful login, and the plugin scrapes once.
5. Data lives under `%USERPROFILE%\.chaoxing-homework` (Windows) or `~/.chaoxing-homework`:

```
.chaoxing-homework/
  data/homework.json
  data/storage_state.json   (sensitive login cookie state)
  profile/                  (dedicated Edge profile)
  logs/
```

## Configuration

No configuration is needed by default. To move the data directory or point at a specific Python, add a `config` block to the plugin row in the profile's `cordis.patch.yml`:

```yaml
- insert:
    - id: homework-book
      name: dsh-homework-book
      config:
        homeDir: 'D:/chaoxing-homework'
        # dataPath: 'D:/.../data/homework.json'
        # pythonPath: 'C:/Python313/python.exe'
        # scriptsDir: 'C:/.../scraper'
```

`CX_PYTHON` can also specify the Python executable.

## Privacy

- The scraper only performs read requests for course, assignment, detail, and exam lists; attachments are fetched with GET
- Login cookies, the browser profile, and homework data stay on the local machine; nothing is uploaded by the plugin
- The Host routes (`/homework-book/data`, `/refresh`, `/login`) are registered behind DSH's connection trust check
- Never commit `storage_state.json`, a browser profile, or exported homework data
- No telemetry

## Development

Run the scraper directly with `CX_HOME` pointing at the data directory:

```powershell
$env:CX_HOME = "$env:USERPROFILE\.chaoxing-homework"
python scraper/login.py
python scraper/scrape.py --attach
```

The plugin sets `CX_HOME` to `homeDir` automatically.

## Limitations

- Tested only on Windows with Microsoft Edge. On Linux/macOS set `CX_CHANNEL=chromium` and run `playwright install chromium`
- Chaoxing may change its pages or APIs; on failure the previous data is kept
- Only pinned courses are reliably supported; unpinned courses may be missed, misread, or mixed up. Pin the courses you want to view before refreshing. Reading only pinned courses also helps keep request volume low and avoid anti-bot triggers. This limitation is planned to be improved in a future version
- Scheduled scraping is not included; the plugin scrapes only when you click refresh
- AI summaries are not shown in the panel (`summary.py` is a separate utility)

## License

MIT. Issues and PRs are welcome.
