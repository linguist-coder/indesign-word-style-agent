# indesign-word-style-agent

Claude applies your InDesign template's styles to a Word manuscript and flags paragraphs for review.

This is a working sample: a set of instructions for Claude (`skills/assign-indesign-styles/SKILL.md`) and a small local MCP server that drives InDesign on Windows. It is not a finished product. In my test on 208 paragraphs, neither version met all the limits I had set, so check the output before you use it.

Step-by-step guide: https://www.linguist-coder.com/2026/12/connect-claude-to-indesign-word-styles.html

## What you need

- Windows with InDesign. The example was run in InDesign 2027 (22.0). The 208-paragraph test was run in 2026 (21.6).
- Python 3.12. If you use the [Python install manager](https://docs.python.org/3/using/windows.html), run `pymanager install 3.12` in PowerShell.
- [Claude Code](https://code.claude.com/docs/en/overview), installed and signed in (`claude auth login`), on a plan that includes it or with API credit

**Claude receives the manuscript text and information about your template's styles. By default it also receives images of the InDesign pages, including anything else visible on them.** Add `--no-images` to leave out the images. The text still goes to Claude.

The output folder contains the manuscript text, a transcript and, by default, the page images. Keep it private. Use this only with material you may share with your AI provider.

## Try it

Choose **Code > Download ZIP** above and extract the file. Open the folder that contains `run.py`, click the address bar in File Explorer, type `powershell` and press Enter. Run these one at a time:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py --template examples\lamp-guide\template.idml --word examples\lamp-guide\lamp_guide_messy.docx --out runs\lamp
```

The example took 27 seconds on my PC and about $0.15 at API prices (InDesign 22.0, Claude Sonnet 5.5, one run). All 25 paragraphs got the right style and three were flagged. I used this file while building the agent, so do not read it as a test result.

With your own files:

- Pass a `.docx` and an `.indd` or `.idml` template with an empty first page. The text is placed at its top left margin, and pages are added if needed. It does not fill an existing layout.
- Put quotation marks around paths that contain spaces.
- Use a new output folder every time, also after a failed run.

InDesign works in a copy of the template. Leave that window alone until the run ends. Your template and Word file are not changed.

| In the output folder | Contents |
|---|---|
| `run.indd` | The document. Flagged paragraphs carry a condition named Style Review. |
| `review.txt` | The flagged paragraphs with style and reason, and what the structural check left open |
| `result.json` | The style of every paragraph, and the structural check |
| `log.jsonl` | Tool calls and requested changes |
| `pages/` | The page images sent to Claude |
| `transcript.jsonl` | The whole session |
| `INCOMPLETE.txt` | Only there if the run failed. Do not use that `run.indd`. |

`environment.json`, `job.json`, `mcp.json` and `instructions.md` record the settings of the run.

## Use it as a Claude Code plugin

You can also install it as a plugin and ask for a run in a normal Claude Code session. You need [uv](https://docs.astral.sh/uv/) as well (`winget install astral-sh.uv`). The first start installs the Python packages, which takes a few seconds. In Claude Code, type:

```
/plugin install indesign-word-style-agent --marketplace linguist-coder/idml-precheck
```

Then ask, for example: "Apply the styles of C:\Jobs\template.indd to C:\Jobs\manuscript.docx and put the result in C:\Jobs\styled." Name a folder that does not exist yet. You get the same output folder as with `run.py`. The same privacy note applies. Ask for no page images if you do not want them sent.

In a plugin session, Claude also has your other tools and settings. `run.py` starts Claude with this server only, so use `run.py` when you want runs that are easy to compare.

## Word import settings

The agent reads InDesign's Word import settings, stops if they would get in the way, and never changes them. If it stops, open a blank document, choose **File > Place** with **Show Import Options** on, pick the example Word file, and select:

- **Preserve Styles and Formatting from Text and Tables**
- Clear **Convert Bullets & Numbers to Text**
- **Import Styles Automatically**, with both Paragraph and Character Style Conflicts set to **Use InDesign Style Definition**

Complete the placement and close that document without saving.

If the agent reports that your template links Word files, open a copy of the template, choose **Edit > Preferences > File Handling**, clear **Create Links When Placing Text and Spreadsheet Files**, and save the copy. Use that copy for the next run.

## Test results

Three synthetic Word files, 208 paragraphs, three runs of each version, Claude Sonnet 5.5, InDesign 21.6. An unflagged mistake is easy to miss if you work through the review list alone.

| | Wrong style, no flag | Flags | Correct style |
|---|---|---|---|
| Name mapping (the table that came with the test files) | 126 | 0 | 82 |
| Agent, structural check only (median) | 12 | 37 | 188 |
| Agent, check and page images (median) | 3 | 37 | 202 |

I required unchanged wording, at most 4 wrong styles without a flag and at most 30 flags. One of the three runs with images left 14 wrong styles without a flag. Twelve passages needed a character style. In the three runs with page images, the agent got 10, 6 and 6 right. The medians are taken separately for each column, and the name table mapped only Normal in two of the three files. [The article](https://www.linguist-coder.com/2026/11/ai-agent-word-styles-indesign-template.html) has the method, the limits of the test, and the test files, answer keys and run results.

The code here has changed since that test: one more way to start it (`run.py`), IDML templates, more checks that stop a run, stricter rules for removing list markers, correct formatting ranges for each paragraph, and one reworded instruction. I have not repeated the 208-paragraph test with it.

## What it does not do

- **Anything but simple Word text.** Use a simple Word manuscript. The agent checks the main document for tables, footnotes, endnotes, text boxes, images, symbols from fonts such as Wingdings, and tracked changes, and stops if it finds any. It ignores headers, footers and comments. Accept or reject tracked changes in a copy first.

  After placing the file, it compares the text it read from Word with InDesign's text. It allows straight quotes to become typographic quotes. Other differences stop the run. For example, InDesign 22.0 dropped Word's nonbreaking hyphen in my test.
- **Restart a numbered list.** A list can continue from the one before it. The agent may flag this.
- **Page layout.** A heading can end up alone at the bottom of a page.
- **Mac.** The server talks to InDesign through Windows COM.

## Change it for your template

Edit `skills/assign-indesign-styles/SKILL.md`. It holds the rules for choosing a style and for when to flag. If your template has styles that are easy to mix up, say in plain words what each one is for.

To score a run, write an answer key like the one in `examples/lamp-guide` and run:

```powershell
.\.venv\Scripts\python.exe score.py --key examples\lamp-guide\answer_key.json --result runs\lamp\result.json --details
```

## License

MIT
