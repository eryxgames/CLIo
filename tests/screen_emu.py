"""A small screen for tests: what a terminal shows after the escape sequences CLIo's kept block uses."""
import re
SEQ = re.compile(r"\x1b\[([0-9;?]*)([A-Za-z])|\x1b([78])")


def render(text, cols, rows):
    grid = [[" "] * cols for _ in range(rows)]
    top, bot = 0, rows - 1
    x = y = 0
    saved = (0, 0)
    kept = None
    i = 0
    while i < len(text):
        m = SEQ.match(text, i)
        if m:
            i = m.end()
            if m.group(3):
                if m.group(3) == "7":
                    saved = (x, y)
                else:
                    x, y = saved
                continue
            args, cmd = m.group(1), m.group(2)
            nums = [int(n) if n.isdigit() else 0 for n in args.split(";")] if args else []
            if cmd == "H":
                y = (nums[0] if nums and nums[0] else 1) - 1
                x = (nums[1] if len(nums) > 1 and nums[1] else 1) - 1
            elif cmd == "J":
                grid = [[" "] * cols for _ in range(rows)]
            elif cmd == "K":
                for c in range(x if not nums or nums[0] == 0 else 0, cols):
                    grid[y][c] = " "
            elif cmd == "r":
                top, bot = ((nums[0] or 1) - 1, (nums[1] or rows) - 1) if len(nums) == 2 else (0, rows - 1)
                x, y = 0, 0
            elif cmd == "h" and args == "?1049":        # the other screen: this one waits as it is
                kept = ([row[:] for row in grid], x, y)
                grid = [[" "] * cols for _ in range(rows)]
            elif cmd == "l" and args == "?1049":
                if kept:
                    grid, x, y = kept
                    kept = None
            elif cmd == "A":
                y = max(0, y - (nums[0] if nums and nums[0] else 1))
            elif cmd == "G":
                x = (nums[0] if nums and nums[0] else 1) - 1
            continue                                    # colours and the rest: nothing to place
        ch = text[i]
        i += 1
        if ch == "\n":
            x = 0
            if y == bot:
                del grid[top]
                grid.insert(bot, [" "] * cols)
            else:
                y = min(rows - 1, y + 1)
        elif ch == "\r":
            x = 0
        elif ch >= " ":
            if x < cols:
                grid[y][x] = ch
            x += 1
    return ["".join(r).rstrip() for r in grid]
