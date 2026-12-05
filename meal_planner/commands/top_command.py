# meal_planner/commands/top_command.py
"""
Top command - which logged food items contributed most to a nutrient.
"""
import re
import shlex
from datetime import date as date_type, timedelta
from typing import Dict, List, Optional

from .base import Command, register_command
from meal_planner.reports.report_builder import ReportBuilder
from meal_planner.reports.contributors import (
    NUTRIENT_KEYS, resolve_nutrient, resolve_meal,
    period_contributions, group_by_section, daily_rankings,
    DAY_RANKED, DAY_NO_MATCH, DAY_NO_ITEMS, DAY_NOT_LOGGED,
)
from meal_planner.utils.search import CodeMatcher
from meal_planner.utils.time_utils import MEAL_NAMES


_USAGE = ("Usage: top <nutrient> [N] [--history DAYS | start [end]] "
          "[--meal NAME] [--match EXPR] [--by section|day|grid] [--stage]")

_ITEM_WIDTH = 50  # max characters of item description per row


@register_command
class TopCommand(Command):
    """Rank logged food items by total contribution to a nutrient."""

    name = "top"
    category = "Analysis"
    help_text = "Top food items contributing to a nutrient over logged days"
    overview_help = (
        "top  —  Which food items contributed most to a nutrient over a period\n"
        "\n"
        f"{_USAGE}\n"
        "\n"
        "Sums each food code's actual logged amount (portion multipliers\n"
        "applied) across the period. Default: top 10 over the last 90 days.\n"
        "\n"
        "Examples:\n"
        "  top carbs              Top 10 carb contributors, last 90 days\n"
        "  top prot_g 15 --history 30\n"
        "  top cal --meal lunch\n"
        "  top sugar --by section\n"
        "  top prot 1 --meal breakfast --history 30 --by day --match \"mt. bfast\"\n"
        "  top prot --meal breakfast --history 30 --by grid --match \"mt. bfast\"\n"
        "\n"
        "For per-day rankings as a CSV, see 'export --top'."
    )
    detailed_help = (
        "top  —  Which food items contributed most to a nutrient over a period\n"
        "\n"
        f"{_USAGE}\n"
        "\n"
        "  nutrient       " + ", ".join(NUTRIENT_KEYS) + "\n"
        "                 (aliases: calories, protein, carbs, fat, sugar, fiber,\n"
        "                 sodium, potassium, vita, vitc, iron)\n"
        "  N              How many items to show (default 10; per day with\n"
        "                 --by day)\n"
        "  --history D    Last D days (default 90), as in 'plan search'\n"
        "  start [end]    Explicit YYYY-MM-DD range (end defaults to today)\n"
        "  --meal NAME    Only count items eaten in that meal\n"
        "  --match EXPR   Only count items matching a find-style expression:\n"
        "                 'mt.' code prefix, 'mt.*' glob, plain words match the\n"
        "                 item name/section; and/or/not, parentheses, \"quotes\"\n"
        "  --by section   Group items by master section instead of per code\n"
        "  --by day       One block per calendar day, in date order, with the\n"
        "                 day's top N items and a summary at the end\n"
        "  --by grid      Rotation grid: one row per day, one column per item,\n"
        "                 X where the item was eaten (all matching items unless\n"
        "                 N is given); headers drop a shared code prefix\n"
        "                 (MT.20 -> 20); legend and per-column counts below\n"
        "  --stage        Add the output to the staging buffer (re-running the\n"
        "                 same query replaces the staged copy)\n"
        "\n"
        "Columns: amount = total over the period; % = share of the period\n"
        "total; /day = amount averaged over logged days; days = days the item\n"
        "was eaten; servings = sum of portion multipliers. Subtractions\n"
        "(e.g. D.10-VE.T1) reduce the subtracted item's amount. With --match,\n"
        "totals and % cover matching items only.\n"
        "\n"
        "--by day lists every date in the range, marking days with nothing\n"
        "logged, nothing in the meal, or nothing matching. Without --match,\n"
        "items contributing none of the nutrient are not ranked. The summary\n"
        "counts days each item ranked #1 and days it appeared in the top N.\n"
        "\n"
        "Examples:\n"
        "  top carbs\n"
        "  top prot_g 15 --history 30\n"
        "  top cal 20 2025-01-01 2025-03-31\n"
        "  top sugar --meal \"afternoon snack\"\n"
        "  top carbs --by section\n"
        "  top prot 3 --meal breakfast --history 7 --by day\n"
        "  top prot 1 --meal breakfast --history 30 --by day --match \"mt. bfast\"\n"
        "  top prot --meal breakfast --history 30 --by grid --match \"mt. bfast\"\n"
        "  top prot --match \"chicken or turkey\" --history 60 --stage"
    )

    def execute(self, args: str) -> None:
        try:
            tokens = shlex.split(args) if args.strip() else []
        except ValueError:
            tokens = args.split()

        if not tokens:
            print(f"\n{_USAGE}\n")
            return

        nutrient = resolve_nutrient(tokens[0])
        if nutrient is None:
            print(f"\nError: Unknown nutrient '{tokens[0]}'")
            print(f"Valid: {', '.join(NUTRIENT_KEYS)}\n")
            return

        limit = None
        history_days = None
        date_tokens = []
        meal = None
        by_mode = None   # None | "section" | "day"
        match_expr = None
        stage = False

        i = 1
        while i < len(tokens):
            tok = tokens[i]
            low = tok.lower()
            if low == "--history":
                if i + 1 >= len(tokens):
                    print("\nError: --history requires a number of days\n")
                    return
                try:
                    history_days = max(1, int(tokens[i + 1]))
                except ValueError:
                    print(f"\nError: --history requires an integer, got '{tokens[i + 1]}'\n")
                    return
                i += 2
                continue
            if low == "--meal":
                if i + 1 >= len(tokens):
                    print("\nError: --meal requires a meal name\n")
                    return
                meal = resolve_meal(tokens[i + 1])
                if meal is None:
                    print(f"\nError: Invalid meal name '{tokens[i + 1]}'")
                    print(f"Valid meal names: {', '.join(MEAL_NAMES)}\n")
                    return
                i += 2
                continue
            if low == "--by":
                if i + 1 >= len(tokens) or tokens[i + 1].lower() not in ("section", "day", "grid"):
                    print("\nError: --by supports 'section', 'day' or 'grid'\n")
                    return
                by_mode = tokens[i + 1].lower()
                i += 2
                continue
            if low == "--match":
                if i + 1 >= len(tokens) or not tokens[i + 1].strip():
                    print("\nError: --match requires an expression, e.g. --match \"mt. bfast\"\n")
                    return
                match_expr = tokens[i + 1].strip()
                i += 2
                continue
            if low == "--stage":
                stage = True
                i += 1
                continue
            if re.match(r"^\d{4}-\d{2}-\d{2}$", tok):
                date_tokens.append(tok)
            elif tok.isdigit():
                limit = max(1, int(tok))
            else:
                print(f"\nError: Unrecognized argument '{tok}'")
                print(f"{_USAGE}\n")
                return
            i += 1

        if history_days is not None and date_tokens:
            print("\nError: --history cannot be combined with explicit dates\n")
            return

        if date_tokens:
            start_date = date_tokens[0]
            end_date = date_tokens[1] if len(date_tokens) >= 2 else str(date_type.today())
            range_key = f"{start_date}..{end_date}"
        else:
            lookback = history_days if history_days is not None else 90
            start_date = str(date_type.today() - timedelta(days=lookback))
            end_date = str(date_type.today())
            range_key = f"h{lookback}"

        if limit is None and by_mode != "grid":   # grid: None = every item
            limit = 1 if by_mode == "day" else 10

        log_df = self.ctx.log.get_date_range(start_date, end_date)
        if log_df.empty:
            print(f"\nNo log data found between {start_date} and {end_date}.\n")
            return

        matcher = CodeMatcher(self.ctx.master, match_expr) if match_expr else None
        item_filter = matcher.matches if matcher else None
        builder = ReportBuilder(self.ctx.master, self.ctx.report_columns)

        if by_mode in ("day", "grid"):
            # In --history mode, today is normally still in pending (not the
            # log); drop a trailing unlogged today rather than show it empty.
            if not date_tokens:
                logged = {str(d)[:10] for d in log_df[self.ctx.log.cols.date]}
                if end_date not in logged:
                    end_date = str(date_type.today() - timedelta(days=1))
            if by_mode == "day":
                lines = self._by_day_lines(
                    builder, log_df, nutrient, limit, start_date, end_date,
                    meal, match_expr, item_filter,
                )
            else:
                lines = self._grid_lines(
                    builder, log_df, nutrient, limit, start_date, end_date,
                    meal, match_expr, item_filter,
                )
        else:
            lines = self._period_lines(
                builder, log_df, nutrient, limit, start_date, end_date,
                meal, match_expr, item_filter, by_mode == "section",
            )

        if lines is None:
            return

        print()
        print("\n".join(lines))
        print()

        if stage:
            self._stage(lines, nutrient, limit, meal, by_mode, match_expr,
                        range_key, start_date, end_date)

    # ------------------------------------------------------------------
    # Period mode (default and --by section)
    # ------------------------------------------------------------------

    def _period_lines(self, builder, log_df, nutrient, limit, start_date, end_date,
                      meal, match_expr, item_filter, by_section) -> Optional[List[str]]:
        items, period_total, logged_days = period_contributions(
            builder, log_df, self.ctx.log.cols.date, self.ctx.log.cols.codes,
            nutrient, meal, item_filter,
        )

        if not items:
            scope = f" in {meal}" if meal else ""
            matching = f" matching '{match_expr}'" if match_expr else ""
            print(f"\nNo food items{matching} found{scope} between {start_date} and {end_date}.\n")
            return None

        if by_section:
            items = group_by_section(items)

        shown = items[:limit]
        scope = f", {meal}" if meal else ""
        unit_label = "sections" if by_section else "items"
        out = [f"=== Top {len(shown)} {unit_label} by {nutrient} "
               f"({start_date} to {end_date}{scope}) ==="]
        if match_expr:
            out.append(f"Match: {match_expr}")
        # items is non-empty, so logged_days >= 1
        total_label = "Matching total" if match_expr else "Period total"
        out.append(f"{total_label}: {period_total:,.1f}  over {logged_days} logged days  "
                   f"(avg {period_total / logged_days:,.1f}/day)")
        out.append("")

        if by_section:
            out.append(f"{'Rank':>4}  {'Section':<12} {'Amount':>10} {'%':>6} {'/day':>8} "
                       f"{'Days':>5} {'Servings':>9}  Items")
        else:
            out.append(f"{'Rank':>4}  {'Code':<10} {'Amount':>10} {'%':>6} {'/day':>8} "
                       f"{'Days':>5} {'Servings':>9}  Item")

        for rank, item in enumerate(shown, 1):
            pct = (item.amount / period_total * 100) if period_total else 0.0
            per_day = item.amount / logged_days if logged_days else 0.0
            if by_section:
                lead, tail = item.section[:12], item.code
                out.append(f"{rank:>4}  {lead:<12} {item.amount:>10,.1f} {pct:>5.1f}% {per_day:>8,.1f} "
                           f"{len(item.days):>5} {item.servings:>9.1f}  {tail}")
            else:
                out.append(f"{rank:>4}  {item.code:<10} {item.amount:>10,.1f} {pct:>5.1f}% {per_day:>8,.1f} "
                           f"{len(item.days):>5} {item.servings:>9.1f}  {item.option}")

        shown_total = sum(item.amount for item in shown)
        shown_pct = (shown_total / period_total * 100) if period_total else 0.0
        out.append("")
        out.append(f"Top {len(shown)} account for {shown_pct:.1f}% of {nutrient} "
                   f"({len(items)} {unit_label} contributed in total).")
        return out

    # ------------------------------------------------------------------
    # --by day
    # ------------------------------------------------------------------

    def _by_day_lines(self, builder, log_df, nutrient, limit, start_date, end_date,
                      meal, match_expr, item_filter) -> Optional[List[str]]:
        if end_date < start_date:
            print(f"\nNo days to show between {start_date} and {end_date}.\n")
            return None

        days = daily_rankings(
            builder, log_df, self.ctx.log.cols.date, self.ctx.log.cols.codes,
            nutrient, start_date, end_date, meal, item_filter,
        )

        scope = f", {meal}" if meal else ""
        noun = "item" if limit == 1 else "items"
        out = [f"=== Top {limit} {noun} by {nutrient} per day "
               f"({start_date} to {end_date}{scope}) ==="]
        if match_expr:
            out.append(f"Match: {match_expr}")
        out.append("")

        if limit == 1:
            out.append(f"{'Date':<10}  {'Day':<3}  {'Code':<8} {'Amount':>8}  Item")
        else:
            out.append(f"{'Date':<10}  {'Day':<3}  {'Rank':>4}  {'Code':<8} {'Amount':>8}  Item")

        where = meal.lower() if meal else "day"
        empty_text = {
            DAY_NOT_LOGGED: "(not logged)",
            DAY_NO_ITEMS: f"(no {where} logged)",
            DAY_NO_MATCH: "(no match)" if match_expr else f"(no {nutrient})",
        }

        # code -> [rank-1 days, top-N days, option]
        tally: Dict[str, list] = {}
        status_counts: Dict[str, int] = {}

        for day in days:
            weekday = date_type.fromisoformat(day.date).strftime("%a")
            if day.status != DAY_RANKED:
                status_counts[day.status] = status_counts.get(day.status, 0) + 1
                text = empty_text[day.status]
                if limit == 1:
                    out.append(f"{day.date:<10}  {weekday:<3}  {'—':<8} {'—':>8}  {text}")
                else:
                    out.append(f"{day.date:<10}  {weekday:<3}  {'—':>4}  {'—':<8} {'—':>8}  {text}")
                continue

            for rank, item in enumerate(day.items[:limit], 1):
                entry = tally.setdefault(item.code, [0, 0, item.option])
                entry[1] += 1
                if rank == 1:
                    entry[0] += 1
                desc = self._item_text(item)
                lead_date = day.date if rank == 1 else ""
                lead_day = weekday if rank == 1 else ""
                if limit == 1:
                    out.append(f"{lead_date:<10}  {lead_day:<3}  {item.code:<8} "
                               f"{item.amount:>8,.1f}  {desc}")
                else:
                    out.append(f"{lead_date:<10}  {lead_day:<3}  {rank:>4}  {item.code:<8} "
                               f"{item.amount:>8,.1f}  {desc}")

        ranked_days = sum(1 for d in days if d.status == DAY_RANKED)
        out.append("")
        out.append(f"Summary ({len(days)} days, {ranked_days} with a ranked item):")
        if tally:
            ordered = sorted(tally.items(), key=lambda kv: (-kv[1][0], -kv[1][1], kv[0]))
            if limit == 1:
                out.append(f"  {'Code':<8} {'Days':>4}  Item")
                for code, (first, _, option) in ordered:
                    out.append(f"  {code:<8} {first:>4}  {self._trim(option)}")
            else:
                out.append(f"  {'Code':<8} {'#1':>4} {f'Top{limit}':>5}  Item")
                for code, (first, top_n, option) in ordered:
                    out.append(f"  {code:<8} {first:>4} {top_n:>5}  {self._trim(option)}")
        for status in (DAY_NO_MATCH, DAY_NO_ITEMS, DAY_NOT_LOGGED):
            if status_counts.get(status):
                out.append(f"  {empty_text[status]:<24} {status_counts[status]:>3}")
        return out

    # ------------------------------------------------------------------
    # --by grid
    # ------------------------------------------------------------------

    def _grid_lines(self, builder, log_df, nutrient, limit, start_date, end_date,
                    meal, match_expr, item_filter) -> Optional[List[str]]:
        if end_date < start_date:
            print(f"\nNo days to show between {start_date} and {end_date}.\n")
            return None

        days = daily_rankings(
            builder, log_df, self.ctx.log.cols.date, self.ctx.log.cols.codes,
            nutrient, start_date, end_date, meal, item_filter,
        )

        # Items eaten each day (top N by nutrient if N given, else all ranked)
        eaten: Dict[str, set] = {}
        options: Dict[str, str] = {}
        counts: Dict[str, int] = {}
        for day in days:
            picked = day.items if limit is None else day.items[:limit]
            eaten[day.date] = {i.code for i in picked}
            for item in picked:
                options.setdefault(item.code, item.option)
                counts[item.code] = counts.get(item.code, 0) + 1

        if not counts:
            scope = f" in {meal.lower()}" if meal else ""
            matching = f" matching '{match_expr}'" if match_expr else ""
            print(f"\nNo food items{matching} found{scope} between {start_date} and {end_date}.\n")
            return None

        codes = sorted(counts, key=_natural_key)
        headers = _grid_headers(codes)
        widths = [max(len(h), len(str(counts[c]))) for c, h in zip(codes, headers)]

        scope = f", {meal}" if meal else ""
        which = "all items" if limit is None else f"top {limit} by {nutrient}"
        out = [f"=== Rotation grid, {which} per day "
               f"({start_date} to {end_date}{scope}) ==="]
        if match_expr:
            out.append(f"Match: {match_expr}")
        out.append("")

        def row(label, cells):
            return f"{label:<10}  " + "  ".join(f"{c:^{w}}" for c, w in zip(cells, widths)).rstrip()

        out.append(row("Date", headers))
        for day in days:
            present = eaten.get(day.date, set())
            out.append(row(day.date, ["X" if c in present else "." for c in codes]))
        out.append(row("Count", [str(counts[c]) for c in codes]))

        status_counts: Dict[str, int] = {}
        for day in days:
            if day.status != DAY_RANKED:
                status_counts[day.status] = status_counts.get(day.status, 0) + 1

        hw = max(len(h) for h in headers)
        cw = max(len(c) for c in codes)
        out.append("")
        for code, header in zip(codes, headers):
            code_col = f"{code:<{cw}}  " if header != code else ""
            out.append(f"  {header:<{hw}}  {code_col}{counts[code]:>3}  {self._trim(options[code])}")
        where = meal.lower() if meal else "day"
        notes = {
            DAY_NO_MATCH: "no match" if match_expr else f"no {nutrient}",
            DAY_NO_ITEMS: f"no {where} logged",
            DAY_NOT_LOGGED: "not logged",
        }
        extra = [f"{notes[s]} {status_counts[s]}"
                 for s in (DAY_NO_MATCH, DAY_NO_ITEMS, DAY_NOT_LOGGED) if status_counts.get(s)]
        if extra:
            out.append(f"  Days with no item: {', '.join(extra)}")
        return out

    @staticmethod
    def _trim(text: str) -> str:
        text = str(text)
        return text if len(text) <= _ITEM_WIDTH else text[:_ITEM_WIDTH - 1] + "…"

    def _item_text(self, item) -> str:
        """Item description with the day's serving multiplier when not 1."""
        suffix = ""
        if abs(item.servings - 1.0) > 1e-9:
            suffix = f"  x{round(item.servings, 3):g}"
        return self._trim(item.option) + suffix

    # ------------------------------------------------------------------
    # --stage
    # ------------------------------------------------------------------

    def _stage(self, lines, nutrient, limit, meal, by_mode, match_expr,
               range_key, start_date, end_date) -> None:
        """Stage output; the ID encodes the query so a re-run replaces it."""
        if not self.ctx.staging_buffer:
            print("Warning: Staging buffer not configured, cannot stage.\n")
            return

        mode = by_mode or "item"
        n_key = "all" if limit is None else limit
        item_id = (f"top:{nutrient}:{meal or 'all'}:{mode}:{n_key}:"
                   f"{(match_expr or '').lower()}:{range_key}")

        parts = [f"Top {limit} {nutrient}" if limit is not None else f"{nutrient}"]
        if meal:
            parts.append(meal.lower())
        if by_mode == "day":
            parts.append("by day")
        elif by_mode == "section":
            parts.append("by section")
        elif by_mode == "grid":
            parts.append("rotation grid")
        if match_expr:
            parts.append(f"match '{match_expr}'")
        label = f"{', '.join(parts)} ({start_date} to {end_date})"

        is_new = self.ctx.staging_buffer.add(item_id, label, lines)
        if is_new:
            print(f"✓ Staged: {label}\n")
        else:
            print(f"✓ Replaced staged item: {label}\n")


def _natural_key(code: str):
    """Sort key so MT.5 < MT.20 < MT.20B."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", code.upper())]


def _grid_headers(codes: List[str]) -> List[str]:
    """
    Column headers for the rotation grid: when every code shares the same
    section prefix (e.g. 'MT.'), drop it (MT.20B -> 20B); otherwise use
    the full code.
    """
    prefixes = {c.split(".", 1)[0] for c in codes if "." in c}
    if len(prefixes) == 1 and all("." in c for c in codes):
        return [c.split(".", 1)[1] or c for c in codes]
    return list(codes)
