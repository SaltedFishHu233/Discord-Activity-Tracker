"""Render ranked reports and split safely under Discord message limits."""
import re
from datetime import timedelta

from .scoring import ranked

LIMIT = 1900  # Conservative margin below Discord's 2000-character limit.


def safe_name(name):
    # Flatten line breaks, neutralize markdown, suppress mentions at send time too.
    name = " ".join(name.split())[:100] or "(unnamed)"
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~])", r"\\\1", name).replace("@", "@\u200b")


def split_lines(lines, limit=LIMIT):
    pages, current = [], ""
    for line in lines:
        if len(line.encode("utf-16-le")) // 2 > limit:
            raise ValueError("Report line exceeds message limit")
        candidate = f"{current}\n{line}" if current else line
        if len(candidate.encode("utf-16-le")) // 2 > limit:
            pages.append(current)
            current = line
        else:
            current = candidate
    if current:
        pages.append(current)
    return pages


def report_pages(scores, start, preview=False):
    end = start + timedelta(days=6)
    title = "Current Week Leaderboard" if preview else "Weekly Activity Report"
    lines = [f"**{title}**", f"{start:%b %d, %Y} – {end:%b %d, %Y} • Toronto time, 4 AM cutoff"]
    for heading, metric in [("🏆 Most accumulated days", "accumulated"), ("🔥 Longest consecutive streak", "streak")]:
        lines += ["", f"**{heading}**"]
        if not scores:
            lines.append("No completions recorded.")
        for rank, score in ranked(scores, metric):
            value = getattr(score, metric)
            suffix = "/7 days" if metric == "accumulated" else (" day" if value == 1 else " days")
            lines.append(f"**{rank}.** {safe_name(score.display_name)} — {value}{suffix}")
    lines += ["", f"**Participants:** {len(scores)} • **Total completed days:** {sum(s.accumulated for s in scores)}"]
    return split_lines(lines)
