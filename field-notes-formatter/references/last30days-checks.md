# Checking names, dates and links with last30days

Read this before running the checks. They need Claude Code with the [last30days](https://github.com/mvanhorn/last30days-skill) skill installed. Run one check per news item (models, tools, policy). Skip Sentient items and podcasts.

## Run the check

1. **Pick the query:** the organization plus the product or news as the source names it, for example `n8n Nod` or `NVIDIA Nemotron Labs Sigma`. For policy news, the key phrase: `EU open-source AI code of practice`.
2. **Run last30days once, saving its results as JSON:**

   ```
   /last30days n8n Nod --agent --quick --emit=json --output /tmp/fn-checks/nod.json
   ```

   - `--agent` skips its questions and `--quick` keeps the run short. `--emit=json` asks for its machine-readable JSON instead of a written brief, and `--output` saves it, with every result's link and date. Say "machine-readable JSON" when you invoke it, because that is what switches last30days to the JSON output.
   - It searches the last 30 days. For news older than about three weeks, add `--as-of=YYYY-MM-DD`, set about a week after the item's date, so the window covers the launch.
   - If nothing was saved at that path, save the JSON it printed there yourself.
3. **Read the results against the item** with the helper script in this skill's folder:

   ```
   python3 scripts/l30_check.py /tmp/fn-checks/nod.json --date "11 NOV 2026" --links "<pasted link 1>" "<pasted link 2>" --match Nod
   ```

   - `--date`: the date found in step 3 of the workflow. Leave it out if the item has the placeholder.
   - `--links`: the pasted links, in order.
   - `--match`: one to three names a result must contain to be about this news (the product name and common variants). Without it, unrelated results can show up as early mentions.

4. **Use the same results for the name check:** look at what the most-engaged results call the release.

## What the script prints

- **Searched / Not fully checked:** the sources last30days searched, and those that failed (timeout, auth-failed, rate-limited). A failed source is not evidence that nobody posted about the news.
- **Earliest mentions:** the first dated results about the news, in US Pacific time. X dates come from the post ID, the same way `x_date.py` reads them.
- **Date:** whether the earliest mention matches the item's date, comes before it, or comes after it.
- **Your links:** each pasted link's kind (X post and its account, GitHub, Hugging Face, arXiv paper, web page), its own date where it has one, and whether last30days found it.
- **Other sources found, not pasted:** GitHub repos, Hugging Face pages, papers, X posts and web pages about the news that weren't pasted. Repos, model pages and papers are listed first. Reddit and Hacker News threads are left out because they are discussion, not sources.

The script only gathers what last30days found. Deciding what is official is your call.

## Deciding

**Official** means published by whoever made the news: the organization's X account or its founders and researchers announcing the launch, its own blog or site, its GitHub organization, its Hugging Face organization, or the paper's authors. Judge by account, domain and engagement. A news site, aggregator, newsletter, fan account or repost is never official.

### Date

| What the check shows | What to do |
| --- | --- |
| The official announcement is on the item's date | Nothing. |
| The official announcement is on a different day | Use the official announcement's date. Report it in Checks. |
| Only unofficial posts come earlier (a leak, teaser, rumor or repost) | Keep the date. Nothing to report. |
| The item has the placeholder and the official announcement is found | Fill in its date. Report it in Checks. |
| Nothing about the news turned up, or the source that would show it failed | Keep the date. Report that it couldn't be confirmed and why. |

- When the pasted text dates the event itself ("on 3 November the Commission published…") and nothing official contradicts it, keep that date.
- A result with a listed date and no time can be a day off around midnight. If that is the only difference, keep the date and report that it couldn't be confirmed.

### Links

Never add a link to the item. Suggest it in Checks instead, written the way it would appear (`[[github](url)]`), so the editor can paste it in:

- when a pasted link isn't official (a news article, aggregator or repost) and the check found the official post or page;
- when a model, tool or paper release has no GitHub, Hugging Face or paper link and the check found the official one;
- when a pasted link is about something else, such as an older version or a different product. Say so.

Don't suggest Reddit or Hacker News threads, news coverage when an official link is already pasted, or anything you can't tell is official.

## The Checks block

One line per item that has something to report, using the item's headline name:

```
Checks
- NOD: date 12 NOV → 11 NOV 2026, the day of n8n's own post (https://x.com/n8n_io/status/2120431328458076315).
- QWEN4 FAMILY: your link is a news article. The official announcement is Qwen's post: [[ref](https://x.com/Alibaba_Qwen/status/…)]. Not added.
- LIQUID AI: no Hugging Face link pasted. Official page: [[huggingface](https://huggingface.co/LiquidAI/…)]. Not added.
- CLOUD COMPUTING RESTRICTIONS: couldn't confirm the date. X wasn't searched (auth-failed) and nothing official turned up.
```

If every item checked out: `Checks: dates and links confirmed for all 5 items.`

## When it can't run

- **No last30days, or not in Claude Code** (for example the claude.ai chat): write `Checks: skipped, last30days isn't available here.`
- **last30days asks setup questions on its first run:** let it finish with the editor, then continue. To search X it needs the editor logged into x.com in the browser.
- **A run fails or times out:** report that item as not confirmed and go on with the rest.
