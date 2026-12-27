"""
Release notes, newest first: the What's New window and Settings → Version history
both read these. For a new release, add an entry at the top and set VERSION in
__init__.py to match. A note can carry a third item, {"shot": name, "try": what}: a screenshot from
whatsnew/<name>.webp (and <name>_dark.webp) shown under it, and a "Try it" button. A note body
can be a list of strings to show as bullets, or (a sentence, that list).
"""

from __future__ import annotations

RELEASES = [
    {"version": '2.3.2', "date": 'December 2026', "notes": [
        ('Less storage space', "Elemental takes up less space, and you only download the wallpapers you want. "
                               "Pick them in Settings → Theme."),
        ('Memory and speed optimizations', ""),
        ('Bug fixes', ""),
    ]},
    {"version": '2.3', "date": 'December 2026', "notes": [
        ('Phone', ("Elemental now fits a phone in Kioku, including Settings and the Elemental Browser.", [
            "Tap the left side of a card for Again and the right side for Good.",
            "Swipe right to go back to your decks, and pull down to sync.",
            "Undo is at the top while you review. Tap a picture to enlarge it.",
        ])),
        ('Exam plans', "Link an exam to a deck or tag to see how many new cards to start each day, when you'd finish "
                       "at your current pace, and the topics with your lowest recall."),
        ('Sync between devices', "Keep your exams, journal, tag colors, settings and theme the same on all your devices. "
                                 "It uses AnkiWeb, like your cards. Turn it on in Settings → General on each device."),
        ('Languages', "Spanish, Simplified Chinese, German and Brazilian Portuguese. Elemental follows Anki's language, "
                      "or you can pick one in Settings → General. If a translation sounds off, tell me in Settings → Feedback."),
        ('Faster', [
            "The Elemental Browser opens faster and scrolls smoothly with thousands of cards.",
            "Settings opens faster, and there's less of a wait when you leave a review.",
        ]),
        ('Bug fixes', ""),
    ]},
    {"version": '2.2', "date": 'December 2026', "notes": [
        ('Aether', "A new look for the deck list, each deck's screen and review. New installs start with it. "
                   "To switch, go to Settings → General → Home layout and pick Aether or Classic. "
                   "Finishing a deck now shows your cards, time, retention and focus for the day."),
        ('Elemental Browser', [
            "Added more features from Anki's browser: moving cards between decks, adding and removing tags, "
            "flagging, setting due dates and more.",
            "Tag filtering now supports multiple tags with boolean operators.",
            "Built-in UWorld lookup for AnKing users: paste UWorld question IDs into the search to find their cards.",
            "Added search history and saved searches.",
        ]),
        ('Dynamic themes', ("Background photos that change through the day, from sunrise to daylight, sunset and night. "
                            "They follow the sunrise and sunset times for your time zone.", [
            "Earth: satellite photos, with city lights at night. It's an optional 34 MB download in Settings → Theme.",
            "From your Mac: use the dynamic wallpapers that come with macOS, like Catalina, Dome and Tahoe. Mac only.",
        ])),
        ('Exams', "A new window for adding exams and changing their dates. It also shows the cards due before each one. "
                  "Exams are marked on the graph under the heatmap."),
        ('Settings', "New look for the Settings page. Some items were reorganized."),
        ('Kioku optimizations', ""),
        ('Small feature improvements and optimizations', ""),
        ('Bug fixes', ""),
    ]},
    {"version": '2.1.1', "date": 'December 2026', "notes": [
        ('Elemental Browser tour', "A short tour the first time you open the Elemental Browser. It covers decks and "
                                   "tags, suspending cards and setting up AI search.",
         {"try": "browser_tour"}),
    ]},
    {"version": '2.1', "date": 'December 2026', "notes": [
        ('Search by file', "Open a PDF or PowerPoint, like lecture slides or class notes, in the Elemental Browser "
                           "to find the cards that relate to it. Pick a page to see the cards that cover it, and suspend "
                           "or tag them right there. Each card’s matching line is marked on the page. "
                           "The file is read on your computer with AI search."),
        ('Columns', "Show more about each card in the Elemental Browser list, like its deck, interval, recall "
                    "or difficulty. Pick them from the columns button, and click a column’s name to sort by it."),
    ]},
    {"version": '2.0', "date": 'December 2026', "notes": [
        ('Elemental Browser', "A new way to browse your cards, made for finding the ones you want to suspend or "
                              "unsuspend. You can turn it on in Settings → Elemental Browser."),
        ('AI search', "Search by meaning rather than keywords. Typing “drug that makes your gums grow” finds your "
                      "phenytoin, nifedipine and cyclosporine cards, even though they only say “gingival "
                      "hyperplasia.” It’s a free, optional download in the Elemental Browser that runs locally, "
                      "with models for medical decks, other English decks, and decks in other languages.",
         {"try": "elemental_browser"}),
        ('Tag suggestions', "If you add your own tags to a deck, like your school’s lecture tags, the Elemental "
                            "Browser can suggest one for each card. It learns from the tags you’ve added and gets "
                            "better as you go. Turn it on in Settings → Elemental Browser and pick where your tags are. "
                            "It uses AI search."),
        ('Journal', "A new heatmap view that shades each day by how much you wrote in your journal, so the days "
                    "you wrote the most stand out. Click any day to add to it."),
        ('Milestones', "You’ll see a small notification when you pass 100, 250, 500 or 1,000 cards in a day, when "
                       "you’re a quarter, half or three quarters of the way through a deck, and when you beat your "
                       "best day. You can turn them off in Settings → Heatmap."),
        ('Stats date range', "You can now pick your own start and end dates in Stats."),
        ('Works with Kioku', "Elemental is now optimized for smaller touchscreens, so it works much better in Kioku."),
        ('Bug fixes', ""),
    ]},
    {"version": '1.9.6', "date": 'November 13, 2026', "notes": [
        ('More themes', "New photo themes, and Elemental can switch to a different theme every day or each time "
                        "Anki opens."),
        ('More stats', "See your last week at a glance, and find out which hours you focus best."),
        ('Smarter reviewing', "Live Stats shows how far through today's cards you are, and the focus score handles "
                              "closely read cards better."),
        ('Tag colors', "Color your tags in the card browser so the ones you use stand out."),
        ('AnKing cards', "More customizability."),
        ('Bug fixes and improvements', ""),
    ]},
    {"version": '1.9.5', "date": 'November 9, 2026', "notes": [
        ('Heatmap improvements', "Visualize your future review load directly on the heatmap (turn it on in Settings → Heatmap), separate months, and scroll back through more of your history."),
        ('Performance improvements', ""),
        ('Bug fixes', ""),
    ]},
    {"version": '1.9.4', "date": 'November 4, 2026', "notes": [
        ('Pomodoro timer', "Adds a pomodoro timer to your daily reviews, in Live Stats. Turn it on in Settings → Pomodoro."),
        ('Bug fixes and improvements', ""),
    ]},
    {"version": '1.9.3', "date": 'November 2, 2026', "notes": [
        ('New name', "Interactive Heatmap is now Elemental."),
        ('More stats', "Look back on your reviews, when you study and how each of your topics is going. Click STATS next to the heatmap's views."),
        ('Reminders', "Short reminders under your decks, like your next exam or cards not synced. Pick them in Settings → Deck list."),
        ('Better heatmap tooltips', "Hover a day to see how it compares to your average."),
        ('Animations', "Small animations when you finish the day, come back to your decks, or reach a streak milestone."),
        ('Bug fixes', ""),
    ]},
    {"version": '1.9.2', "date": 'October 31, 2026', "notes": [
        ('Day details', "Click a day on the heatmap to see it up close."),
        ('Better forecast', "The forecast is more accurate and can show confidence intervals."),
        ('Bug fixes', ""),
    ]},
    {"version": '1.9.1', "date": 'October 31, 2026', "notes": [
        ('Focus score', "See how focused you were today, in Live Stats and as a heatmap view."),
        ('Themes and background photos', "19 themes, and photos behind your decks and reviews."),
        ('AnKing card styling', "A cleaner layout for AnKing cards."),
        ('New settings window', "A sidebar, search and live previews."),
        ('Send feedback', "Send a bug report or idea from Settings → Feedback."),
        ('Bug fixes', ""),
    ]},
    {"version": '1.9.0', "date": 'October 29, 2026', "notes": [
        ('Time Left', "See how long today's cards will take."),
        ('Live Stats', "Your retention and finish time while you review."),
    ]},
    {"version": '1.7.2', "date": 'July 3, 2026', "notes": [
        ('New and Time views', "Two more ways to color the heatmap."),
        ('Faster loading', ""),
        ('Bug fixes', ""),
    ]},
    {"version": '1.5.1', "date": 'February 24, 2026', "notes": [
        ('60-day graph', "30 days back and 30 days ahead, with an FSRS forecast."),
        ('Rolling averages', ""),
        ('Exam dates on the graph', ""),
    ]},
    {"version": '1.4.0', "date": 'February 6, 2026', "notes": [
        ('Deck filter', "Pick which decks the heatmap covers."),
        ('Heatmap on the overview screen', ""),
    ]},
    {"version": '1.3.4', "date": 'January 30, 2026', "notes": [
        ('Bug fixes', ""),
    ]},
    {"version": '1.3.2', "date": 'January 26, 2026', "notes": [
        ('Browser themes', "Color themes and custom colors for the card browser."),
        ('Browser row spacing', ""),
    ]},
]


def _key(version: str) -> tuple:
    try:
        return tuple(int(p) for p in version.split("."))
    except ValueError:
        return ()


def since(last_seen: str) -> list:
    """Releases newer than last_seen (all you missed), or just the latest on a first install.
    Empty after a small update that has no entry of its own (2.2.1, 2.3.1)."""
    if not last_seen or not _key(last_seen):
        return RELEASES[:1]
    return [r for r in RELEASES if _key(r["version"]) > _key(last_seen)]
