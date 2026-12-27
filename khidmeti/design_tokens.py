TOKENS = {
    "green": "#0B5D3B",
    "green-dark": "#08452C",
    "gold": "#F4C542",
    "red": "#B8322C",
    "indigo": "#23305C",
    "sand": "#EFE6D3",
    "background": "#FBFAF7",
    "surface": "#FFFFFF",
    "ink": "#1C2333",
    "muted": "#4A5066",
    "line": "#E3D9C2",
    "input-line": "#8C826B",
}

ICONS = [
    "home",
    "requests",
    "messages",
    "user",
    "search",
    "pin",
    "star",
    "check",
    "shield",
    "globe",
    "water",
    "bolt",
    "hammer",
    "brush",
    "snowflake",
    "wrench",
    "broom",
    "scissors",
    "code",
    "plus",
]


def get_design_tokens():
    return list(TOKENS.items())


def get_design_icons():
    return list(ICONS)
