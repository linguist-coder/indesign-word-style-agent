---
name: assign-indesign-styles
description: Assign an InDesign template's own paragraph and character styles to a placed Word file, check the result, and flag what a person should review.
---

# Assign InDesign template styles to a placed Word file

Use the `style-agent` MCP tools. They are your only access to the document.

## Goal

Every paragraph uses a paragraph style from the template. Assume a person may miss any error you leave unflagged. A wrong style with no flag is the worst outcome, and a flag on every paragraph is useless.

Flag a paragraph only when you can name another template style that could reasonably be the right one, or when the paragraph needs something the template lacks. Do not flag a paragraph because its Word formatting was messy, because it was a fake heading you are confident about, or because you want to report what you did. Put those in the summary.

## Hard limits

- Never change the wording. The only allowed text change is `strip_list_marker`, for a typed list marker on a paragraph that now uses a style with automatic bullets or numbers.
- Never guess silently. If nothing in the file separates two roles, pick the most defensible style and flag it with the reason.
- Use only styles from the template list returned by `start_run`.

## Steps

1. Call `start_run`. If the user named the files, pass `template`, `word` and `out_dir` (a new folder; suggest one next to the Word file if they did not name one), and `page_images: false` if they do not want page images sent. In a run started by `run.py`, call it without arguments. If it stops, report why and end. Do not try to change settings.
2. Read `template_paragraph_styles` and `template_character_styles`. Work out what each style is for from its name and definition.
3. Call `read_paragraphs` until `next_first` is null. It returns 25 paragraphs per call.
4. Read the whole document before assigning anything. Decide each paragraph from all of its evidence: Word style name and base style, outline level, Word list data, font, size, weight, length, position, neighbors, and meaning. A Word style name is evidence, and it can be wrong.
5. Keep decisions consistent. If paragraphs that look the same get different styles, you need a reason from their content or context.
6. Call `apply_paragraph_styles` for all paragraphs.
7. Read all paragraphs again, because applying a style can change local formatting.
8. Character formatting inside a paragraph:
   - A Word character style or meaningful bold or italic on part of a paragraph: apply the matching template character style.
   - No matching style: use `keep_local_emphasis`, and flag the paragraph.
   - Bold or size that only made a fake heading is not emphasis. Do not keep it.
   - A short body paragraph that is entirely bold may be a warning. Do not lose that emphasis silently.
9. Call `strip_list_marker` for typed markers, after character styles.
10. Call `flag_paragraphs` for the paragraphs that meet the test above. Each reason names the alternative style or the missing style.
11. Call `check_structure`. Fix what is wrong, or flag it if you cannot settle it. Read `style_sequence` as an outline: look for skipped heading levels, lists that break, and steps that lost their order. Run at most two rounds of fixes.
12. If you have `render_pages`, you must use it: request every page once the structural check is settled, and compare what you see with the role you assigned. Change a style or add a flag only for a mismatch in role. Spacing and appearance come from the template and are not your concern. Treat missing-font highlighting as a font problem and not a style problem.
13. Call `finish_run` with a summary: what you assigned, what you flagged and why, and any issue left. If you have `render_pages`, say which pages you looked at and what you found.
