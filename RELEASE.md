Release type: patch

Fix `SUMMARY_MAX_PARAGRAPHS` summaries dropping paragraphs whose `<p>` tag carries attributes (or uses uppercase tag names), which could produce an empty summary.
