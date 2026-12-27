<p align="center"><img src="promo/Rounded/16-banner-photo.png" alt="Elemental" width="100%"></p>

# Elemental

*Break your studying down to its elements.* (Formerly Interactive Heatmap.)

**Install:** in Anki, go to Tools → Add-ons → Get Add-ons and enter code **1782362167**
([AnkiWeb page](https://ankiweb.net/shared/info/1782362167)), or download the `.ankiaddon` in [`releases/`](releases/).

<p align="center"><img src="promo/Rounded/10-cover.png" alt="Elemental on Anki's main screen" width="100%"></p>

See your studying at a glance. Elemental puts a calendar of your reviews right on Anki's main screen, along with a few simple stats and graphs, so you can tell how you're doing without opening the Stats window.

It works in light and dark mode, and everything is optional. Turn on what you like in **Tools → Elemental Settings**.

## The heatmap

- A calendar of the past months, one square per day, on your deck list and on each deck's overview.
- Switch between views with one click:
  - **Volume**: how many cards you reviewed
  - **Retention**: how many you got right
  - **Speed**: how fast you answered
  - **Time**: how long you studied
  - **New**: how many new cards you learned
  - **Focus**: how steady your answers were (needs Time Left, below)
- Hover over a day to see its numbers. Click a day to see its cards, focus and study sessions, or to add a note or mark an exam date.
- Upcoming days show your forecast, so you can see busy days coming.
- Show every deck, or only the ones you pick.

## Stats and graphs

- A stats bar with cards due, done today, speed, time studied, retention, your daily average and your streak.
- Graphs of reviews, time per card, time studied, retention and the forecast, covering 30 days back and 30 days ahead.
- An optional FSRS forecast that simulates the coming weeks, plus rolling averages and exam markers on the graph.
- Tell the forecast which days you add new cards on (like M, T, Th, F), or let it match your last 4 weeks.
- An optional confidence band around the forecast shows the range your reviews will likely land in, based on how much your own days vary.

## Time Left (optional)

- Shows how long today's cards will take: a Time column in your deck list, today's finish time, and the time on each deck's overview.
- Learns from your own review history and gets better every day.
- **Tools → Time Estimate Accuracy** shows how close it has been.

## Live Stats (optional)

- A small box in a corner of the review screen showing your retention and when you'll finish.
- Hover it for the details, including today's **focus score**: how many cards you answered in about your usual time for that card. Cards where you stopped to look something up are left out.
- A soft ring around it after each answer shows whether it was a focused one.

## Make it yours

- **Themes**: 19 color themes for the heatmap, graphs and deck pills. Six of them come with a matching background photo. Each theme has a light and a dark version.
- **Background photo**: a photo behind your main screens. Pick a built-in one, or use your own photos and get a new one every day.
- **Deck list**: a cleaner look with count pills and an activity ring. Filtered decks get their own color.
- Square, rounded or circle cells, and control over how faint quiet days look.

## A nicer card browser

- Clozes are colored by number, so you can read them at a glance.
- Suspended, buried, marked and flagged cards each get their own tint and symbol.
- Shorter tags if you want them (show just the last part, or `A › B › C`).
- Choose your row spacing, a matching theme for the note editor, and right-click any tag in the sidebar to give it a color.

## AnKing card styling (optional)

If you use the AnKing deck, **Settings → AnKing Cards** can add two styling changes to your AnKingOverhaul cards:

- **Clean Reading Theme**: a calmer layout, with the Extra field under the answer and clozes shown as soft pills.
- **Beautify Text Dashes**: lines starting with "- " become bullet points.

You can preview both on one of your own cards before applying. A backup is saved first, Remove takes them out again, and AnKing updates keep them. The page only shows up if you have AnKing cards.

## Settings

Everything lives in one window with a sidebar and a search box. Type what you're looking for and it takes you there. Most pages show a live preview, so you can see a change before you save it.

## Privacy

Your review history and cards are read on your own computer. Elemental only changes your cards when you ask it to, like suspending or tagging them in the Elemental Browser, or applying AnKing styling.

AI search, the Earth theme and most background photos are optional downloads. AI search runs on your computer, so your cards and files aren't sent anywhere. If you turn on syncing between devices, your exams, journal, tag colors, settings and theme go through your own AnkiWeb account.

If you send feedback from **Settings → Feedback**, it includes your message, your email if you add it, and a random ID for your install. If you leave the box ticked, it also includes version info, which features are on, and your list of add-ons. It never includes your cards or reviews.

## Feedback

Found a bug or have an idea? Send it from **Settings → Feedback**, no account needed. I read every message.

## What's new in 2.3.2

- **Less storage space**: Elemental takes up less space, and you only download the wallpapers you want. Pick them in Settings → Theme.
- **Memory and speed optimizations**
- **Bug fixes**

In 2.3.1:

- Bug fixes.

In 2.3:

- **Phone**: Elemental now fits a phone in Kioku, including Settings and the Elemental Browser.
  - Tap the left side of a card for Again and the right side for Good.
  - Swipe right to go back to your decks, and pull down to sync.
  - Undo is at the top while you review. Tap a picture to enlarge it.
- **Exam plans**: Link an exam to a deck or tag to see how many new cards to start each day, when you'd finish at your current pace, and the topics with your lowest recall.
- **Sync between devices**: Keep your exams, journal, tag colors, settings and theme the same on all your devices. It uses AnkiWeb, like your cards. Turn it on in Settings → General on each device.
- **Languages**: Spanish, Simplified Chinese, German and Brazilian Portuguese. Elemental follows Anki's language, or you can pick one in Settings → General. If a translation sounds off, tell me in Settings → Feedback.
- **Faster**
  - The Elemental Browser opens faster and scrolls smoothly with thousands of cards.
  - Settings opens faster, and there's less of a wait when you leave a review.
- **Bug fixes**

In 2.2:

- **Aether**: A new look for the deck list, each deck's screen and review. New installs start with it. To switch, go to Settings → General → Home layout and pick Aether or Classic. Finishing a deck now shows your cards, time, retention and focus for the day.
- **Elemental Browser**
  - Added more features from Anki's browser: moving cards between decks, adding and removing tags, flagging, setting due dates and more.
  - Tag filtering now supports multiple tags with boolean operators.
  - Built-in UWorld lookup for AnKing users: paste UWorld question IDs into the search to find their cards.
  - Added search history and saved searches.
- **Dynamic themes**: Background photos that change through the day, from sunrise to daylight, sunset and night. They follow the sunrise and sunset times for your time zone.
  - Earth: satellite photos, with city lights at night. It's an optional 34 MB download in Settings → Theme.
  - From your Mac: use the dynamic wallpapers that come with macOS, like Catalina, Dome and Tahoe. Mac only.
- **Exams**: A new window for adding exams and changing their dates. It also shows the cards due before each one. Exams are marked on the graph under the heatmap.
- **Settings**: New look for the Settings page. Some items were reorganized.
- **Kioku optimizations**
- **Small feature improvements and optimizations**
- **Bug fixes**

In 2.1.1:

- **Elemental Browser tour**: A short tour the first time you open the Elemental Browser. It covers decks and tags, suspending cards and setting up AI search.

In 2.1:

- **Search by file**: Open a PDF or PowerPoint, like lecture slides or class notes, in the Elemental Browser to find the cards that relate to it. Pick a page to see the cards that cover it, and suspend or tag them right there. Each card’s matching line is marked on the page. The file is read on your computer with AI search.
- **Columns**: Show more about each card in the Elemental Browser list, like its deck, interval, recall or difficulty. Pick them from the columns button, and click a column’s name to sort by it.

In 2.0:

- **Elemental Browser**: A new way to browse your cards, made for finding the ones you want to suspend or unsuspend. You can turn it on in Settings → Elemental Browser.
- **AI search**: Search by meaning rather than keywords. Typing “drug that makes your gums grow” finds your phenytoin, nifedipine and cyclosporine cards, even though they only say “gingival hyperplasia.” It’s a free, optional download in the Elemental Browser that runs locally, with models for medical decks, other English decks, and decks in other languages.
- **Tag suggestions**: If you add your own tags to a deck, like your school’s lecture tags, the Elemental Browser can suggest one for each card. It learns from the tags you’ve added and gets better as you go. Turn it on in Settings → Elemental Browser and pick where your tags are. It uses AI search.
- **Journal**: A new heatmap view that shades each day by how much you wrote in your journal, so the days you wrote the most stand out. Click any day to add to it.
- **Milestones**: You’ll see a small notification when you pass 100, 250, 500 or 1,000 cards in a day, when you’re a quarter, half or three quarters of the way through a deck, and when you beat your best day. You can turn them off in Settings → Heatmap.
- **Stats date range**: You can now pick your own start and end dates in Stats.
- **Works with Kioku**: Elemental is now optimized for smaller touchscreens, so it works much better in Kioku.
- **Bug fixes**

In 1.9.6:

- **More themes**: New photo themes, and Elemental can switch to a different theme every day or each time Anki opens.
- **More stats**: See your last week at a glance, and find out which hours you focus best.
- **Smarter reviewing**: Live Stats shows how far through today's cards you are, and the focus score handles closely read cards better.
- **Tag colors**: Color your tags in the card browser so the ones you use stand out.
- **AnKing cards**: More customizability.
- **Bug fixes and improvements**

In 1.9.5:

- Heatmap improvements: visualize your future review load directly on the heatmap (turn it on in **Settings → General**), separate months, and scroll back through more of your history.
- Performance improvements.
- Bug fixes.

In 1.9.4:

- Adds a pomodoro timer to your daily reviews, in Live Stats. Turn it on in **Settings → Live Stats**.

In 1.9.3:

- New name: Interactive Heatmap is now Elemental.
- Click STATS next to the heatmap's views to see the last month, three months, year or all time: your reviews each week, when you study, your topics and the cards you forget most.
- Fixed error windows saying "no cards to simulate" or "database is locked".

In 1.9.2:

- Click any day on the heatmap to see it up close: your focus, when you studied, your weakest topics and every card you answered.
- The forecast now lines up with your actual reviews, and today shows what you have left.
- You can tell the forecast which days you add new cards, or match your last 4 weeks.
- You can turn on a confidence band around the forecast.
- The New, Learn and Due counts are brighter in every theme.
- Fixed a "database is locked" error on Windows. Time Left now works on Windows too.

In 1.9.1:

- 19 themes, six of them with a matching background photo
- A focus score in Live Stats, and a FOCUS view on the heatmap
- A new settings window with search and live previews
- AnKing card styling, with a preview and one-click removal
- Background photos: a built-in one, or your own with a new one each day
- Views switch instantly, and Anki no longer freezes after it starts
- Browser fixes on Windows, filtered deck colors, and easier-to-read clozes in light mode

See every past update in **Settings → Version History**.

---

*Built-in background photos are from [Unsplash](https://unsplash.com) (Unsplash License). Photographer credits are in the add-on's `builtin_backgrounds/CREDITS.txt`.*


## In this repo

- `addon/`: the add-on source, exactly as it ships in the package
- `releases/`: the installable `.ankiaddon` file
- `promo/`: posters and banners (`promo/Rounded/` has white rounded corners for the web), plus the scripts that made them in `promo/source/`

## License

The code is under the [MIT License](LICENSE). The background photos in `addon/builtin_backgrounds/` are by their photographers and used under the [Unsplash License](https://unsplash.com/license); see [CREDITS.txt](addon/builtin_backgrounds/CREDITS.txt).
