#!/usr/bin/env python3
import curses
import sqlite3
import sys
import textwrap


def load_urls(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT url, first_seen, last_seen, hit_count, blocked, status_code, "
        "robots_txt, content_md FROM urls ORDER BY hit_count DESC, last_seen DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def draw_list(stdscr, urls, scroll, selected, max_y, max_x):
    stdscr.clear()

    header = f" {'URL':<45} {'Hits':>4} {'St':>3} {'Blk':>3}  {'Last Seen'}"
    stdscr.addstr(0, 0, header, curses.A_BOLD)
    stdscr.addstr(1, 0, " " + "-" * (max_x - 2), curses.A_DIM)

    visible = max_y - 3
    for i in range(visible):
        idx = scroll + i
        if idx >= len(urls):
            break
        u = urls[idx]
        blk = "Y" if u["blocked"] else ""
        st = str(u["status_code"] or "?")
        hits = str(u["hit_count"])
        last = (u["last_seen"] or "")[:16]
        display_url = u["url"][:45]
        line = f" {display_url:<45} {hits:>4} {st:>3} {blk:>3}  {last}"

        if idx == selected:
            stdscr.addstr(i + 2, 0, line[:max_x], curses.A_REVERSE)
        else:
            stdscr.addstr(i + 2, 0, line[:max_x])

    footer = f" [{selected + 1}/{len(urls)}] Enter=view  q=quit  j/k or arrows=scroll"
    stdscr.addstr(max_y - 1, 0, footer[:max_x], curses.A_DIM)
    stdscr.refresh()


def draw_detail(stdscr, url_data, scroll, max_y, max_x):
    stdscr.clear()

    blocked = "YES" if url_data["blocked"] else "no"
    lines = [
        f"URL:         {url_data['url']}",
        f"First seen:  {url_data['first_seen'][:19]}",
        f"Last seen:   {url_data['last_seen'][:19]}",
        f"Hit count:   {url_data['hit_count']}",
        f"Status:      {url_data['status_code'] or '?'}",
        f"Blocked:     {blocked}",
        "",
        "--- robots.txt " + "-" * (max_x - 17),
    ]

    robots = url_data.get("robots_txt") or "(none)"
    lines.extend(robots.splitlines())

    lines.append("")
    lines.append("--- page content (markdown) " + "-" * max(0, max_x - 30))

    content = url_data.get("content_md") or "(not available)"
    for raw_line in content.splitlines():
        wrapped = textwrap.wrap(raw_line, width=max_x - 2) if raw_line.strip() else [""]
        lines.extend(wrapped)

    visible = max_y - 2
    for i in range(visible):
        row = scroll + i
        if row >= len(lines):
            break
        text = lines[row][:max_x]
        try:
            stdscr.addstr(i, 0, text)
        except curses.error:
            pass

    footer = f" [line {min(scroll + visible, len(lines))}/{len(lines)}] Esc/b=back  j/k=scroll  g=top  G=bottom"
    stdscr.addstr(max_y - 1, 0, footer[:max_x], curses.A_DIM)
    stdscr.refresh()


def clamp(val, lo, hi):
    return max(lo, min(val, hi))


def main(stdscr):
    if len(sys.argv) > 1:
        db_path = sys.argv[1]
    else:
        db_path = "urls.db"

    urls = load_urls(db_path)
    if not urls:
        print(f"No URLs found in {db_path}")
        return

    curses.curs_set(0)
    stdscr.keypad(True)
    max_y, max_x = stdscr.getmaxyx()

    view = "list"
    selected = 0
    scroll = 0
    detail_scroll = 0

    while True:
        max_y, max_x = stdscr.getmaxyx()
        visible = max_y - 3

        if view == "list":
            scroll = clamp(scroll, 0, max(0, len(urls) - visible))
            draw_list(stdscr, urls, scroll, selected, max_y, max_x)
        else:
            draw_detail(stdscr, urls[selected], detail_scroll, max_y, max_x)

        key = stdscr.getch()

        if key == ord("q") and view == "list":
            break

        if view == "list":
            if key in (curses.KEY_DOWN, ord("j")):
                selected = min(selected + 1, len(urls) - 1)
                if selected >= scroll + visible:
                    scroll = selected - visible + 1
            elif key in (curses.KEY_UP, ord("k")):
                selected = max(selected - 1, 0)
                if selected < scroll:
                    scroll = selected
            elif key in (curses.KEY_NPAGE, ord("J")):
                selected = min(selected + visible, len(urls) - 1)
                scroll = min(scroll + visible, max(0, len(urls) - visible))
            elif key in (curses.KEY_PPAGE, ord("K")):
                selected = max(selected - visible, 0)
                scroll = max(scroll - visible, 0)
            elif key in (curses.KEY_ENTER, 10, 13):
                view = "detail"
                detail_scroll = 0
            elif key == ord("G"):
                selected = len(urls) - 1
                scroll = max(0, len(urls) - visible)
            elif key == ord("g"):
                selected = 0
                scroll = 0
        else:
            if key in (curses.KEY_DOWN, ord("j")):
                detail_scroll += 1
            elif key in (curses.KEY_UP, ord("k")):
                detail_scroll = max(0, detail_scroll - 1)
            elif key in (curses.KEY_NPAGE, ord("J"), ord(" ")):
                detail_scroll += max_y - 2
            elif key in (curses.KEY_PPAGE, ord("K"), ord("b")):
                detail_scroll = max(0, detail_scroll - (max_y - 2))
            elif key in (27, ord("q")):
                view = "list"
            elif key == ord("G"):
                detail_scroll = 999999
            elif key == ord("g"):
                detail_scroll = 0


if __name__ == "__main__":
    curses.wrapper(main)
