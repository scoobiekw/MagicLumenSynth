"""Ways to support MagicLumenSynth, which is free: Help > About shows LINE and a link to each of
links(), and the page opens one through POST /api/support/open {"which"}, which opens only url(which)
in the system's browser, never a URL the page sends (app.py), from the app window and --browser alike.

    links() -> [{"which", "label", "url"}]    the ones About shows, Buy Me a Coffee first
    url(which) -> str or None                  a shown link's URL; None for any other

**Turning GitHub Sponsors on**, once GitHub approves the profile (scoobiekw/MagicLumenSynth#606),
is three lines, all of them marked "Sponsors":
  1. here, GITHUB_SPONSORS_LIVE = True (About then shows its link; the tests follow the flag);
  2. .github/FUNDING.yml, uncomment `github: scoobiekw` (GitHub's Sponsor button lists it);
  3. README.md's Support section, uncomment the GitHub Sponsors line.
"""

BUY_ME_A_COFFEE = "https://buymeacoffee.com/unclemagic"
GITHUB_SPONSORS = "https://github.com/sponsors/scoobiekw"
GITHUB_SPONSORS_LIVE = False        # Sponsors: True once GitHub approves the profile (see above)

LINE = "MagicLumenSynth is free. If it's part of your show, you can support it."


def links():
    shown = [{"which": "coffee", "label": "Buy Me a Coffee", "url": BUY_ME_A_COFFEE}]
    if GITHUB_SPONSORS_LIVE:
        shown.append({"which": "sponsors", "label": "GitHub Sponsors", "url": GITHUB_SPONSORS})
    return shown


def url(which):
    return next((link["url"] for link in links() if link["which"] == which), None)
