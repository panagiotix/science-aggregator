# Science Digest – daily science-news aggregator with Greek research tracking

Every morning a GitHub Action collects:

1. **Science news** from the sites you list (RSS/Atom, found automatically from a homepage).
2. **New papers with Greek affiliations** from OpenAlex (all disciplines) and Europe PMC
   (life sciences and preprints), with flags showing whether a Greek researcher is
   *first*, *last* or *corresponding* author, the Greek institutions involved, the
   journal, open-access status and citations.
3. **Bluesky posts** from Greek researchers you choose, plus optional keyword searches.
4. **Circulation figures**: Hacker News points and comments, Bluesky posts linking to each
   story, whether a Greek paper has been mentioned in the news, and whether a story was
   shared by the researchers you follow. A combined "buzz" score lets you sort by it.

It publishes a website (GitHub Pages) with a daily page, filters, search, an archive,
a statistics page, an RSS feed, and CSV/JSON files for each day (the CSV opens in Excel
with Greek characters intact). The full history is kept in `data/` in the repository.

No server and no cost: it runs on GitHub's free Actions and Pages. It uses only Python's
standard library, so there is nothing to install.

---

## Setup (about 15 minutes)

1. **Create the repository.** On GitHub: *New repository* → name it e.g.
   `science-aggregator` → *Public* → *Create*. Then *Add file → Upload files* and drag in
   the contents of this folder (including the hidden `.github` folder; if your file
   browser hides it, use `git push` from a terminal instead — see below).

2. **Get a free OpenAlex key** (needed since February 2026): create an account at
   <https://openalex.org>, then copy the key from <https://openalex.org/settings/api>.

3. **Add secrets.** Repository → *Settings → Secrets and variables → Actions →
   New repository secret*:

   | Secret | Needed for | Value |
   |---|---|---|
   | `OPENALEX_API_KEY` | Greek papers (all fields) | the key from step 2 |
   | `CONTACT_EMAIL` | polite identification to the APIs | your e-mail (optional) |
   | `BSKY_HANDLE` | Bluesky search and link counts | e.g. `yourname.bsky.social` (optional) |
   | `BSKY_APP_PASSWORD` | same | an **app password** created in Bluesky's settings (App passwords). Never your real password. (optional) |

4. **Turn on the website.** *Settings → Pages → Build and deployment → Source:
   **GitHub Actions***.

5. **First run.** *Actions* tab → *Daily science digest* → *Run workflow*. After 1–3
   minutes the site is at `https://YOUR-USERNAME.github.io/science-aggregator/`.
   Put that address in `base_url` in `config.toml`.

From then on it runs every day at 06:17 Athens time in winter (07:17 in summer); change the `cron` line in `.github/workflows/daily.yml` for another time.

### Using a terminal instead of the upload page

```bash
cd science-aggregator
git init && git add . && git commit -m "First version"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/science-aggregator.git
git push -u origin main
```

---

## Adding a new source

**From the browser or phone (easiest):** repository → *Issues* → *New issue* →
**Add a news source** → fill in the name and website → *Submit*. Within a minute a bot
tests the site, finds its RSS feed, adds it to `config.toml`, replies on the issue with
the result (feed found, number of items, an example headline) and closes it. If no feed
can be found, nothing is added and the reply says why. Only you (the repository owner)
can add sources this way; requests opened by anyone else are ignored.

**By editing the config:** open `config.toml` on GitHub (pencil icon) and add a block:

```toml
[[sources]]
name = "Kathimerini – Science"
url  = "https://www.example.gr/science/"   # homepage or section page
lang = "el"                                 # optional: shown on the site, filterable
# feed = "https://www.example.gr/rss"       # optional
# keywords = ["κλίμα", "climate"]           # optional filter
# enabled = false                           # pause without deleting
```

**From a terminal:** `python3 -m aggregator add-source --name "X" --url https://…`

**Checking every source:** *Actions* → **Check all sources** → *Run workflow*. The run's
summary lists each source with the feed it uses, or the reason it fails. Sites that
publish no RSS feed at all cannot be followed by this tool.

If a site fails during the daily run, the page shows a ⚠ box naming it and the reason;
the other sources carry on.

**Greek researchers on Bluesky:** add their handles under `[bluesky] accounts`. This works
without any login. Keyword `searches` need the two Bluesky secrets.

**Papers:** `lookback_days`, `max_authors` (filters out large consortia where Greece is
one partner among hundreds) and an optional topic `search`/`query` are in the
`[papers.*]` sections.

---

## What each figure means

| Shown as | Meaning |
|---|---|
| Greek first / last / corresponding author | where the Greek-affiliated researcher sits in the author list (OpenAlex; Europe PMC gives first/last only) |
| 🇬🇷 line | Greek institutions on the paper |
| in the news ×N | number of collected news stories that cite this paper's DOI |
| paper: Journal… / Greek authors on cited paper | a news story cites a DOI; Crossref says which journal, and whether any author lists a Greek affiliation |
| shared by Greek researchers ×N | the Bluesky accounts you follow linked to this story |
| HN ▲points · 💬comments | Hacker News discussion of the exact link |
| 🦋 N posts | Bluesky posts linking to the exact URL in the last 7 days (needs the Bluesky secrets) |
| covered by N outlets / Also covered by… | the same story appears in N of your sources (same DOI, or closely matching headline and opening words, published within 4 days) |
| Most covered and shared | ranking of the last 7 days, one line per story (see below) |

**How "Most covered and shared" is ranked.** Points for each extra outlet covering the
story (the strongest signal that needs no login), Bluesky posts linking to any version of
it (needs the Bluesky secrets; scientists are very active there), Greek papers cited in
news, shares by the researchers you follow, and Hacker News (weak for science, so it
counts little). Large numbers are damped with logarithms so one signal cannot dominate.
Stories in different languages are not matched to each other. Treat the ranking as an
indicator, not a measurement.

Circulation is re-checked for three days after a story appears, since sharing grows
over time. Link counts only cover the *same* URL; shares via other addresses are missed.

## Updating by hand (⟳ Update now)

The **⟳ Update now** link at the top right of every page starts a new collection without
waiting for the next morning. It is safe to run several times a day: only new items are added.

- **Without setup** it opens the workflow page on GitHub: click **Run workflow** there.
- **One-click mode (optional):** in the window that opens, follow “one-click updates” to
  create a *fine-grained personal access token* limited to this repository with only
  **Actions: Read and write**, and paste it. The button then starts the run itself, shows
  its progress and reloads the page when the new digest is published (2–5 minutes). The
  token is stored only in that browser; set it up on each device. When it expires, the
  button tells you and falls back to the GitHub page.

The repository is detected from the GitHub Pages address. If you use a custom domain, add
`repo = "your-username/science-aggregator"` under `[site]` in `config.toml`.

## Saving items for later

Links to other sites always open in a new tab. Click ☆ on any item to save it; the **★ Saved** page lists everything you saved, with a
note field (angle, people to call, deadline…). Saved items keep their full reference, so
they stay after the item leaves the main page. From that page you can export to **RIS**
(Zotero, Mendeley, EndNote), **CSV** (Excel) or copy a plain list.

Saved items are stored in your browser, not on GitHub: they are private, but they are
per device. Use **Backup** (downloads a small file) and **Restore** on another device to
move them, and keep a backup before clearing your browser data.

## Story manager

The **📁 Stories** page is a small newsroom notebook:

- **General notes** at the top, for anything not tied to one story.
- **Stories**: click 📁 on any article (or on a saved item) to start a story from it, or
  “New story” for a blank one. Each story has a title, an optional **deadline** (overdue
  and imminent ones are highlighted and listed first), an **Ongoing / Done** button,
  **Documentation** (links, items from ★ Saved, **text** you write or paste, and files:
  PDF, images, text; drag and drop works) with a **preview** beside the list, **Notes**,
  and a **To do** list.
- Pasted links get their real title automatically: Crossref for DOIs, and the free
  Microlink preview service for other pages (the link is sent to it; nothing else is).
  ✎ Rename changes any title.
- Many news sites refuse to be shown inside another page; for those the preview stays
  blank and “Open in new tab” is the way. PDFs, images and text files always preview.
- Everything is saved automatically in this browser (files up to 50 MB each).
  **Backup** downloads one file with all stories, files, general notes and saved items;
  **Restore** loads it on another device without overwriting what is already there.

### Agenda

Each to-do can have an optional deadline (date field next to “Add”, or under the task
later). The **📅 Agenda** tab gathers every dated to-do and story deadline from all ongoing
stories, grouped as Overdue, Today, Tomorrow, Next 7 days and Later, each with a note such
as “due in 3 days”. Tick tasks off there, or add a task (to an existing or a new story)
straight from the Agenda. Tasks finished today are listed under “Done today”, and tasks
without a deadline are in a folded section at the bottom. The red number next to
📅 Agenda, on every page, counts what is due today or overdue.

### Adding pages from any website (“📁 Story” bookmark)

On the Stories page, open “➕ Add pages from any website to a story” and drag the
**📁 Story** button to your bookmarks bar (Ctrl+Shift+B shows the bar). Then, while reading
any article, click it: a small window opens with the page title and site already filled in.
Choose a story (or create one) and click **Add**. If you selected text on the page first, it
is added to the story as a quote, with the link to its source. You can also add the page to
★ Saved in the same step. Ctrl+Enter adds, Esc cancels.

Allow pop-ups for your digest site if the browser blocks the window. The bookmark does not
work inside Chrome's built-in PDF viewer or on the browser's own pages. If you move the site
to a new address, drag the button to the bookmarks bar again.

## Reading it occasionally

The main page keeps the last 4 weeks and opens on the last 2 weeks. The period menu
offers latest run, 3 days, and 1, 2, 3 or 4 weeks. When you come back
after some days, the page marks items added since your last visit with a red **new**
label and offers a "New since my last visit" period. This is remembered by your browser,
so it works per device.

---

## Deliberate limits

- **Google Scholar** has no official API and its terms forbid automated querying, so the
  tool uses OpenAlex instead, which indexes a comparable body of work and records
  institutional countries. Scopus/Web of Science need institutional licences.
- **X/Twitter** reading is a paid API, so it is not included. Bluesky's API is open.
- Detection of Greek affiliation in Europe PMC relies on the affiliation text
  ("Greece", Greek city and university names). OpenAlex uses country codes and is more
  reliable.
- New papers appear with a delay of a few days, as databases index them after
  publication.
- The website is public if the repository is public. It contains only titles, short
  summaries and links. (Pages for private repositories requires a paid GitHub plan.)

---

## Running on your own computer

```bash
export OPENALEX_API_KEY=...        # optional: BSKY_HANDLE, BSKY_APP_PASSWORD
python3 -m aggregator run          # collect + build site/ (Python 3.11 or newer)
python3 -m aggregator render       # rebuild site/ from data/ only
python3 -m unittest discover -s tests   # offline self-test
```

Open `site/index.html` in a browser.

## Code map

| File | Role |
|---|---|
| `aggregator/feeds.py` | RSS/Atom/RDF parsing and feed discovery |
| `aggregator/papers.py` | OpenAlex, Europe PMC, Crossref; Greek-affiliation logic |
| `aggregator/social.py` | Bluesky, Hacker News, buzz score |
| `aggregator/main.py` | the daily run: collect → cross-reference → metrics |
| `aggregator/render.py` | website, RSS, CSV/JSON |
| `aggregator/store.py` | `data/` archive and de-duplication |
| `.github/workflows/daily.yml` | the schedule |
