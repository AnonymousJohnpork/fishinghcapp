# Changelog

The website shows this from `changelog.json`, which is the source of truth.

## Mac app Beta (native, vB)

### vB1.0.01.1 (2026-11-28): Drops the right fish, faster sorting, smooth reeling
- Fish not on your keep list are dropped again: keep words match whole words ('tuna' no longer keeps Little Tunny)
- inventory.log shows which keep word kept a fish
- Faster sorting: small spots are read instead of the whole inventory
- Tension: a thin bar near 0% is read right (no more false 'running')
- Reels firmly back up after a fish runs - no more stuttering at 0%
- Fish that run a lot are no longer treated like sharks

### vB1.0.01 (2026-11-28): Fixes from your logs, logs folder, loading screen
- Boat storage always closes: it no longer opens again and stays open
- The inventory no longer gets left open, so unwanted fish drop again
- Game keys always go to Roblox
- Fights: the bar dropping while a fish runs no longer counts as slack line
- New logs folder: fights, inventory, alerts, updates, crashes and the engine
- Crash log: crashes are written to logs/crash.log
- Loading screen while the app starts, saves and updates, with a Quit button that always works
- Updates no longer get stuck: an old engine is closed before the new app starts
- Shorter, simpler texts

### vB1.0.00.1 (2026-11-28): Smooth tension bar, reliable keys, no more Alpha pop-ups
- The tension bar moves smoothly: every reading as it's taken (up to 60 a second) instead of 10 a second, gliding like the Alpha's bar
- Smarter tension reading: the bar leads by how fast the tension is moving, so it shows where it is now instead of trailing behind
- Hotkeys (F10 start/pause, F12 stop, F9 hide, F8 stop recording) are registered with macOS: every press works, even a quick tap with Roblox in front
- F9 now always shows the small panel again, also after hiding it with the Hide button
- The fishing engine no longer gets slowed down by App Nap while Roblox is in front
- The panel says when Accessibility isn't allowed for CH Fishing Beta (needed for keys and reeling)
- With the Alpha open, the Beta waits for you to quit it instead of popping the Alpha window up
- The full window shows the Beta's version

### vB1.0.00 (2026-11-28): First native Mac app (Beta)
- A native Mac app (Swift) instead of Python + Qt for the windows: lighter, starts quicker, and the small panel is a real macOS floating panel that's allowed on top of a full-screen Roblox - clicking it doesn't take you out of the game
- On-screen statistics drawn natively, click-through, on top of the game
- Dock icon with its 'open' dot, Dock click opens the full window; a fish in the menu bar (show/hide the panel, start, stop, settings, updates, quit)
- Your Telegram bot token is kept in the macOS Keychain instead of a settings file (moved there automatically)
- Native settings for the small panel and the statistics; everything else in the full window (All settings…)
- Fishing, inventory, boat storage, alerts and statistics run on the same tested engine as vA1.6.18.7, bundled inside - same data, nothing to set up again
- Its own updates from the website's Beta channel (checked: size, SHA-256, signature, version) - runs next to the stable app, not at the same time

## Mac app

### vA1.6.18.7 (2026-11-27): Patch Note #7: storage opens, no wrong drops, sharper statistics
- Fixed: right after pressing F the 'View Inventory' prompt itself was taken for the storage window, so the trip 'finished' before the window opened and nothing was transferred - it now waits for the real window (YOUR INVENTORY / units used)
- Fixed: other text on screen ('Search', 'Stop', 'Session code', 'Fish caught!', notifications) could be read as a fish's name and that fish dropped - a name now has to be a real fish name (known species or 'Size Rarity Species'), otherwise it's read again and, if still unclear, the fish is KEPT
- The app's own small panel and on-screen statistics are never read as game text
- Statistics per catch: the chance of each fish is now worked out from its RARITY first (Common / Uncommon / Rare / Epic... - many catches each, so measured precisely), then the fish within that rarity - rare fish get much steadier numbers; all chances add up to 100%
- New: chance per catch for each rarity with a 95% range, and how many catches until it's 50% / 90% likely
- New after every catch: the chance that fish had (1 in N), how its weight compares with all your others of that fish (record or percentile), and this session's luck for Rare-or-better vs what the odds expected
- Fights: the bar dropping to 0 when the fish is landed no longer counts as 'slack line' - fights.log showed almost every catch wrongly learning 'reel again sooner'; slack now has to happen mid-fight, and when tension stayed well below the top of its zone the fight also gets a little bolder (faster catches)

### vA1.6.18.6 (2026-11-27): Patch Note #6: wait for 'View Inventory' before opening anything
- With the boat storage in reach, the app waits until 'View Inventory [F]' shows before pressing the inventory key (G) - the game is only ready for the next window then - including right after the storage or inventory closed
- G or F swallowed anyway: pressed once more only while 'View Inventory' is showing again (= nothing is open), so a late-opening window is never closed by a second press
- If 'View Inventory' can't be seen from where you stand, it stops waiting for it after two tries (no slow-down)

### vA1.6.18.5 (2026-11-27): Patch Note #5: storage waits for 'View Inventory', quicker moves
- After the inventory closes the app waits for 'View Inventory [F]' to show again before pressing F (looking only - F is never pressed early, and in reach you're never moved); it learns how long the game takes
- The inventory key (G) waits out the game's short delay after a window closes; if G is still swallowed it's pressed once more after 2 s
- Faster: the storage window's text is read once instead of twice, closing the storage and waiting for windows is checked every 0.1 s instead of fixed waits

### vA1.6.18.4 (2026-11-27): Patch Note #4: floating panel, rod equip, faster storage and drops
- The small panel is now a floating panel that macOS allows over a full-screen game, and clicking its buttons doesn't switch you away from Roblox (same for the on-screen statistics)
- Drag-to-move and resize removed from the small panel: Settings > Small panel picks its corner (top/bottom, left/right) and size (Small / Medium / Large)
- Rod put away: the app presses the rod's own hotbar number once to take it out again - never any other slot, never twice; alerts if that doesn't work (Settings > Fishing rod)
- The hotbar is never clicked any more (clicking a hotbar slot equips that item - a fish in your hand instead of the rod); drops and storage only use the inventory grid
- Faster dropping: all unwanted fish are selected and dropped with one press of E, then checked once; anything left is done one at a time
- Faster boat storage: all keepers are selected and moved with one press of T
- Safer: nothing is dropped if something else was already selected, fish you keep are never clicked, and the app checks afterwards that every kept fish is still there

### vA1.6.18.3 (2026-11-27): Patch Note #3: panel on top, Moderation! alerts
- The small panel and the on-screen statistics stay on top of Roblox when you click into the game (windowed or full screen), also after dragging or resizing the panel
- Minimising the full window, then going back to Roblox, shows the small panel instead of leaving it stuck in the Dock
- The small panel is checked every 0.8 s while you play and put back in front if macOS hides it - without taking focus from Roblox
- While Roblox is in front with the panel or stats showing, the app steps out of the Dock (macOS needs that to keep them on top); the Dock icon and its dot come back as soon as you switch to anything else
- Watches the game's notification cards (bottom left) for 'Moderation!' - e.g. 'ReversedDuk has been banned indefinitely for "Rule 4 (Exploitative Game Actions)"' - and alerts your phone with who, what and why (staff are active in your server), beeps and pauses fishing; each card alerts once
- If a Moderation! card names you (your Roblox name is read from the top bar) the alert says so
- Player Joined / Left / Died and Caught Fish cards never trigger a moderation alert

### vA1.6.18.2 (2026-11-27): Patch Note #2: boat storage in reach
- Boat storage in reach (no walking): waits for 'View Inventory [F]' without stepping, then presses F
- Moves each kept fish by clicking it in YOUR INVENTORY and pressing T (transfer) - drag / double-click are only fallbacks; the way that works is remembered
- Closes the storage window with its X (found at the right end of the Search bar even when too small to read)
- New key in Settings > Keys: 'Game: transfer the selected item' (T)
- Patch notes now show as 'Patch Note #N' next to the version in the app and update messages

### vA1.6.18.1 (2026-11-27): Patch Note #1
- Dock: the app keeps its Dock icon and white 'open' dot (it only steps out of the Dock while Roblox is full screen and in front)
- Clicking the Dock icon (or opening the app again) brings back the window that's already open - un-minimised, un-hidden, same small panel - instead of a new or full window
- On-screen statistics stay visible when you click into Roblox
- The small top-right panel can be dragged anywhere and resized from its edges/corner, and remembers its spot and size
- Start/Stop on the small panel never open the full window - only the Full button does
- Patch notes (vA1.6.18.1) are now real versions: offered on the download page and as in-app updates

### vA1.6.18 (2026-11-27): Smarter inventory, rod, players, overlay
- Memory checked and repaired on every start (damaged memory restored from backup, no crash on a damaged database); settings saved all-or-nothing
- Tension colour read from the bar's left end - works in dim light; readings about 4x faster
- Keep-list fish are never dropped by a guessed name (shared weight labels, stale pop-ups, 'Rare' on the list)
- Keep one Box of Batteries / PVC Pipe / Tape / Fertilizer: items recognised by their picture, the best copy kept
- Rod: durability read from the rod's own slot (misreads ignored); won't cast without the rod in hand, alert if it's unequipped
- Smart boat storage, smarter nearby-player alerts (team-coloured name tags, scenery ignored), overboard watch tuned on real screens
- On-screen statistics while fishing; 'next likely in' times for every fish and your keep list; lower CPU use

### vA1.6.17 (2026-11-22): Telegram finds you reliably
- Connect opens your bot with a personal Start link and listens for up to 2 minutes - no second Connect needed
- Any message you send the bot counts; a webhook blocking it is removed; says what Telegram returned if it can't find you
- Optional Chat ID box as a backup (get it from @userinfobot)

### vA1.6.16 (2026-11-22): Telegram and test alert fixes
- Send a test alert reports the real result of that test for each service (delivered, or why it failed)
- Test alert works without starting fishing
- Telegram Connect confirms its message arrived, fixes bots with a webhook, clearer errors
- push.log records each alert as sent or failed (never the message or token)

### vA1.6.15 (2026-11-22): Telegram alerts
- Phone alerts through your own Telegram bot: free, no daily limit (Settings > Phone notifications: ntfy, Telegram or both)
- The bot token stays on this Mac; alerts go straight to Telegram

### vA1.6.14 (2026-11-22): Phone alerts fixed, smooth bars
- Phone alerts (ntfy) no longer stop after a couple of hours: background backup copies only go to ntfy when your website can't be reached, so they don't use up ntfy's free daily limit
- Side panel shows whether phone alerts are working, and 'Send a test alert' tells you if it got through
- Smooth progress and tension bars: 60 frames a second, glide between readings, game-like colours and the red line

### vA1.6.13 (2026-11-22): Chance of each fish
- Stats page: new 'Chance of each fish' table - the chance your next catch is each fish, about 1 in N, all-time share and biggest; keep-list fish in green
- The chances are sent to your website

### vA1.6.12 (2026-11-22): Overboard watch, nearby players, smarter predictions
- Overboard watch: notices if you fall in the water with any boat, stops fishing and alerts you
- Nearby players: alerts your phone and Mac when another player's name tag shows up near you (optional pause, friends list)
- Smarter next-shark / keeper prediction on the Stats page, sent to your website

### vA1.6.11 (2026-11-22): New look + one copy only
- New look: sidebar with the app name, version and a live status card; a coloured status pill (stopped, casting, reeling, orange, red, manual); the tension bar turns the game's colour (green, orange, red); 'This session' as four number tiles; larger checkboxes; no sideways scrolling
- Corner window: two rows (Start / Stop, then Manual / Full / Hide) so nothing is cut off
- Fixed: clicking CH Fishing in the Dock while it was running opened a second copy - now it brings the running one to the front

### vA1.6.10 (2026-11-22): Updates install properly
- Fixed: updates didn't install - an old copy left in Applications (owned by the system after the installer package) blocked every update, and the password step meant to clear it had a quoting bug
- Each update now uses a new backup name, so a stuck old copy can never block it; old copies are removed after a successful update (one password prompt)
- If you cancel the password prompt, your current app stays in place and working, and the app tells you the update didn't install

### vA1.6.09 (2026-11-22): Manual mode + update fix
- New Manual mode (Fishing page / 'Manual' in the corner window): a session runs - code, phone dashboard, alerts, stats - but you do everything and the app presses nothing; it learns from how you cast (hold, aim, how fast you get a bite) and how you reel (where you ease off, let go and press again), and how hard each fish pulls
- Updates can't be fooled by a cache any more: the app asks for the version list and the update file with a unique address, so an old cached copy (it was offering vA1.4.09) can never be used

### vA1.6.08 (2026-11-22): Tension colours: normal, orange, red
- Reads the tension bar's colours: normal green-led bars are reeled with fast clicks (easing off past ~50-60%, never past 74%); orange 'It's about to run. Get ready!' (can come at only ~40% tension) is reeled slowly and carefully
- Red 'Ease off, it's running!': lets go completely - no clicks at all, even at low tension - until the bar is green again and at 40% or lower, then reels gently
- Fixed: while a fish was running, the 'never let the tension sink' rule made it reel hard again, which dragged the bar into the red line and lost the fish
- The corner window's numbers keep up while reeling
- Each fight's record also counts how many times the fish ran

### vA1.6.07 (2026-11-22): Fix: fishing stopped after each catch
- Fixed: fishing stopped after every catch with 'Object of type bool is not JSON serializable' (a fight-record value couldn't be saved)
- Learning and logging after a catch can no longer stop fishing - if one ever fails, it's noted and fishing carries on
- Reads the orange 'It's about to run. Get ready!' tension bar from its colours (it can come at only ~40% tension) and reels slowly and carefully through it, instead of treating it as normal reeling
- The corner window's numbers keep up while reeling (they lagged about a second behind)

### vA1.6.06 (2026-11-22): Stats page fix
- Stats page: the table and the species list show in full

### vA1.6.05 (2026-11-22): Rare fish statistics
- New Stats page: how often and when you catch rare-or-better fish, sharks, orcas, anglerfish, jellyfish and everything on your keep list - count, share, about every N catches / M minutes of fishing, the last one, catches since, 'due', and your best hours of the day
- Keeper alerts now say how long it's been, e.g. 'first shark in 23 catches (18 min of fishing)'
- Every catch is logged with its time, rarity and weight (saved with your memory and in the database)

### vA1.6.04 (2026-11-22): Big-fish fighting + update fix
- Big fish (sharks, orcas) that pull harder are recognised from the first clicks and fought more carefully: quicker, shorter clicks, easing off and letting go earlier, looking further ahead; big-fish escapes make it extra careful next time
- Predicts the real tension from its own clicks (the screen always shows it a split second late), so a fast-rising bar is caught before it shows
- Fixed: the click rhythm could freeze for a moment and let the tension sink
- Starts each fight gently until it knows how hard the fish pulls, and after letting go starts reeling again lightly
- Fixed: updates could fail when CH Fishing was installed with the installer package (the old copy couldn't be deleted, and the retry undid the update). The 'update didn't install' message now shows the reason and a website download button

### vA1.6.03 (2026-11-22): Smarter tension fighting + learning
- Keeps the tension in a safe middle band until the catch: eases off (lighter clicks) past about 50-60%, lets go completely before the red end, and reels again around 45% so the tension never sinks to 0 or reaches the red line
- Reads the bar as fast as your Mac allows when the tension is high or red, reacts to how fast it's rising over a shorter window, and looks further ahead on slower Macs
- Learns from every fight per rod - escapes, red-line hits, slack line, close calls and clean catches - and shows the latest lesson; every fight is written to fights.log
- Learns from your manual fishing: records your whole fight (mouse or your reel key) and moves towards where you ease off, let go and press again when you land the fish

### vA1.6.02 (2026-11-22): Website live fix + better boat storage
- Live session now goes to your own website every few seconds (the ntfy relay is only a fallback every 30 s); the Session page and the 'Looking out for' panel show whether the website is getting it
- Boat storage: moves fish by dragging them into the boat's side, like you do (falls back to click and remembers what works)
- Boat storage: presses F only when 'View Inventory' shows - if 'Pick Up ...' (a dropped fish) or another prompt is in the way it steps a little and looks again
- Boat storage: brings Roblox to the front before walking, turns back to face the sea after walking back, and closes the storage with its X
- New Stop recording button (for Macs where F8 is a media key)

### vA1.6.01 (2026-11-22): Safer reeling + 5x faster inventory
- Reeling: when the tension reaches the red end (about 72-74%) or the fish is about to run, it lets go completely - no clicks at all - until the tension is back to a safe level (55% or lower) and has stopped rising, then reels again
- Fixed: when the red fill touched the red line the app lost sight of the fishing panel; it now keeps reading it
- Fixed: fast clicks kept pressing about 40% of the time even while the app meant to let go
- Inventory: checks every fish each time (not just the newest), so fish caught earlier and the one just caught are all sorted
- About 5x faster: fish it already knows are recognised by their weight without pointing at them (the new catch is known from the 'You landed' notification), and the name pop-up is read from just the spot where it shows

### vA1.6.00 (2026-11-22): Boat storage, settings, side panel
- Boat storage: add your boats, choose the one you fish from, and teach the app the walk to each boat's storage. It takes your keepers there ('View Inventory [F]'), moves them into the boat and walks back
- Alerts when the boat storage is nearly full or full, like the inventory
- New 'Looking out for' panel on the Fishing page: everything the app is watching right now
- Keep / drop now shows two lists: Keeping and Not keeping
- Your session code shows above Fishing (stopped), in the full window and the corner window
- New Settings page: change your keys and choose which phone notifications you get
- Updates and the database now use fishing.certifiedhomies.org

### vA1.5.05 (2026-11-22): Memory controls + drop fix
- Fixed: fish that aren't on your keep list weren't dropped - caught fish land in the hotbar, which the app wasn't looking at, and Mac text recognition reads '3.3lb' as '3.31b'. It now checks the hotbar and the inventory, understands those misreads, reads the name more reliably, and checks each drop worked
- Every drop step is written to inventory.log, and you get an alert if a fish couldn't be dropped
- Learn page: Send to database now, Retrieve from database now (warns you if this Mac has changes that haven't been sent), Clear Mac memory files, and Show files
- Shows what's on this Mac, when it was last sent and retrieved, and whether the database is up to date
- Clearer update error: names the website and says whether it's the site's address or your internet

### vA1.5.04 (2026-11-21): Borderless corner window + hide
- The corner window has no title bar (no close/minimise buttons) and sits flush in the very top-right of the screen
- New Hide button: hides the window completely while fishing and your session keep going
- Bring it back with F9 or the fish icon in the menu bar (which also has Start, Stop and Quit)

### vA1.5.03 (2026-11-21): Database sync
- Every 5 minutes everything stored - fishing memory, what it learned and adapted (reeling, casting, timings, rods, catches) and your fishing settings - is sent to the database (MySQL through your website, encrypted with your session code)
- When you close the app, a screen shows it saving and sending your data to the database before it quits; quitting from the Dock, logging out or being told to quit still sends it
- When the app starts, it downloads your data from the database into a temporary file, reads it and uses it if it's newer than this Mac's copy (including your keep list and settings)

### vA1.5.02 (2026-11-21): Update fix
- Fixed: after updating from an older version the app could close instead of reopening while it renamed itself to CH Fishing

### vA1.5.01 (2026-11-21): Loading screen + memory sync
- New loading screen: shows what it's doing (loading your memory, syncing from the website) with a progress bar
- Everything the app learns is saved to your website too (encrypted with your session code) and pulled back in when the app starts - on this Mac or another one; the newer memory wins
- Sliders and dropdowns no longer change when you scroll the page with the mouse wheel
- Uses less CPU while idle or waiting for a bite, and refreshes the window less often when it's in the background

### vA1.5.00 (2026-11-21): CH Fishing
- Renamed to CH Fishing with a new icon; the app is fishing-only now (trucking removed)
- All-time stats: total fish, every species with its biggest catch, time spent fishing and your sessions - saved to your website for your session code, encrypted so only someone with the code can read them
- Your session code stays the same until you press New code; making a new code moves your all-time stats to it
- Tracks your rod's uses left (e.g. 80/100) from the hotbar for each type of rod, learns how many uses a catch costs, alerts your phone when it's low and stops when it's worn out
- Your phone dashboard shows fishing: catches this session, got away, dropped, progress and tension, inventory, and a list of this session's catches
- Installed copies rename themselves to CH Fishing.app automatically; your settings and memory carry over

### vA1.4.09 (2026-11-21): Faster sorting + memory database
- After a catch, the inventory is opened, read and closed much faster: quick text reading for the grid, careful reading only for the fish's name, and it only checks the fish just caught (matched by its weight) - a full check every 10th catch
- Learns how long the inventory takes to open and the name pop-up takes to appear, and waits only as long as needed
- Fishing memory now lives in a database on your Mac (memory.db), saved after every cast, fight and catch, and loaded before the window opens (the start-up screen shows what was loaded)
- Nothing learned is lost when the app closes or updates

### vA1.4.08 (2026-11-21): Corner mode
- While Roblox is in front, the window shrinks to a small card in the top-right corner (status, fish count or speed, tension/fuel bar, Start and Stop)
- Click the app (or the expand button) to get the full window back; it shrinks again next time you go back to Roblox
- Can be turned off on the Session page

### vA1.4.07 (2026-11-21): Reeling fix
- Fixed: when the fishing panel first appears with empty bars, the app mistook the scenery behind the panel for tension and thought the fish was running, so it never started reeling. Empty bars now read as zero tension and it starts reeling right away
- Recognises the red line when the panel dims while a fish runs
- If the bars don't move after reeling starts, it moves the cursor back over the game and tries again, then alerts you if the game still isn't reacting
- Real screenshots of the panel (day, night, running, empty, inventory) are now checked in every build

### vA1.4.06 (2026-11-21): Permanent session code + moderation alerts
- Your session code stays the same until you press New code (Session page)
- Codes are checked with your website so nobody else can get the same code; a code someone is using is never handed out again
- Moderation watch: while fishing or driving it reads game notifications, pop-ups and chat for activity checks and staff/moderation messages, alerts your phone and Mac at once, and pauses so you can answer it yourself
- Double-checks every catch with the game's 'Caught Fish' notification

### vA1.4.05 (2026-11-21): Keep / drop fish
- Keep / drop: only keep the fish you want (shark, orca, jellyfish, anglerfish by default). After each catch it opens the inventory (G), points at each fish to read its name, and drops the rest (click, E)
- Edit the keep list on the Fishing page (add, edit, remove). A name only needs to contain the word, so 'shark' keeps every shark
- Adapts to what it sees: misread names are matched to fish it already knows, unreadable names are always kept, and every fish it has seen is listed so you can keep it with one click
- Phone alert when a fish on your keep list is caught

### vA1.4.04 (2026-11-21): Fishing that learns
- Fishing memory: learns how far the tension overshoots after letting go and lets go early by exactly that much, remembered per fishing rod
- Gets bolder after a streak of clean catches and more careful after an escape, and remembers it between sessions
- Learns the best cast: tries different cast strengths and aims and keeps the ones that get bites fastest
- Learns how long bites usually take and casts again at the right time
- Learns from you: reel by hand with the app open and it picks up the tension where you let go and press again
- Learn page shows what it has learned and every species caught (count and biggest)

### vA1.4.03 (2026-11-21): Fishing: reels as soon as the panel shows
- Fixed: reeling didn't start when the fishing panel popped up. The red line is now recognised in every lighting, and reel clicks go to the game: the cursor moves over the water first so they can't land on another window
- Holds each press longer (about 3 presses a second, each held a good while) instead of quick taps
- Fishing page shows live whether the fishing panel is seen, with its tension and progress

### vA1.4.02 (2026-11-21): Fishing fixes
- Fixed: the app didn't notice the fishing panel when it first appears (empty bars, night lighting), so it never started reeling. It now starts reeling the moment the panel shows
- Reels with fast clicks (about 7 a second) and adjusts each click to keep the tension rising just slightly while the bar is green/yellow; barely reels on orange (about to run) and stops on red (running)
- New setting: Reel style - Fast clicks or Hold

### vA1.4.01 (2026-11-21): Smarter tension + inventory alerts
- Tension control watches how fast the tension is rising (it speeds up as the bar gets redder) and lets go early enough, 45 readings a second
- Phone alert for every fish caught; a session starts by itself when you start fishing so alerts always arrive
- Checks inventory space after each catch (opens and closes the inventory with G): phone alert when it's nearly full, stops fishing when it's full
- Fishing page shows your inventory units and has settings for the inventory check

### vA1.4.00 (2026-11-21): Fishing
- New Fishing mode (now the main page): casts towards the sea, waits for a bite, reels the fish in and casts again
- Reads the fishing panel 30 times a second: holds reel while the tension is safe, lets go before the red line, eases off when the fish is about to run and lets go completely while it runs
- Fish caught pop-up in the app plus a phone alert with the fish's name and weight
- Counts catches, escapes and fish per hour; reels more carefully after an escape
- Fishing settings: reel button (left mouse, Space or E), cast hold time, pause after a catch, recast if no bite
- F10 starts/stops fishing (or trucking - choose on the Fishing page), F12 stops everything

### vA1.3.05 (2026-11-21): Updates that always install
- Fixed: pressing Update could restart into the same old version when the app was opened from Downloads. Updates now install into Applications in that case
- If the app's folder needs permission, macOS asks for your password instead of silently failing
- After updating, the app checks the new version really installed, and tells you if it didn't (with what to do)
- Update now button appears on the Drive page and Session page as soon as a new version is found
- Offers to move into Applications every time it's opened from Downloads (updates can't install otherwise)

### vA1.3.04 (2026-11-21): Update announcements + fullscreen Roblox
- New version announcement: a window with what's new and an Install now button, plus a macOS notification (waits until you're not driving)
- Checks for updates every 3 minutes (was every 6 hours) - each check is only a few hundred bytes
- Works with fullscreen Roblox: the app's window floats on top of the game on every Space, so clicking it doesn't switch you away (option on the Session page)
- Tells you when Roblox is fullscreen in another Space instead of saying it can't find it

### vA1.3.03 (2026-11-21): Faster update alerts
- Checks your website for a new version every 3 minutes (was every 6 hours), so new versions show up within minutes
- The update bar appears again for each new version, and the Dock icon bounces if the window is in the background

### vA1.3.02 (2026-11-21): Speed limit and gear fixes
- Remembers the last speed-limit sign until it reads a new one (it used to forget after 5 minutes)
- Speed limit setting on the Drive page: Read signs, Manual (your own number) or Off (uses the profile's top speed)
- Fixed: going over the limit could slow the truck all the way to a stop. It now slows to just under the limit and keeps driving
- Fixed: no more shifting down while accelerating, which made the truck hit that gear's top speed and slow down. It only shifts down when coasting, braking or stopping
- Learned shift points are checked so each gear always reaches further than the one below it

### vA1.3.01 (2026-11-21): Clearer minimap preview
- Preview shows the road in dark grey and sidewalks in light grey, like the game (sidewalks are never treated as road)
- Darker scrollbars that match the rest of the window

### vA1.3.00 (2026-11-21): Route memory + teach with clips
- Route memory: every contract is remembered; from the second run it slows down before known bends, stops, railroad crossings and tricky spots
- Learn page: add gameplay clips, screenshots and links (or drag them onto the window); the app learns bend speeds, braking, road colours and lane width from them
- Route memory and references are stored in small databases on your Mac (about 5-10 KB per km of road); nothing is uploaded
- Shows which route it's remembering and your best/last time for each contract

### vA1.2.00 (2026-11-21): New interface
- New modern window (Qt): sidebar with Drive, Session, Tuning and Guide pages, styled like the website
- Drive page shows your speed / limit in big numbers with trailer load and fuel bars
- Option to keep the window on top (Session page)
- Falls back to the classic window if the new one can't be installed
- Built automatically on GitHub: every build is tested (driving simulation + the window opens) and comes with a .dmg and a .pkg installer, ad-hoc signed so macOS remembers its permissions
- First launch after this update downloads the new interface once (about 80 MB)

### vA1.1.05 (2026-11-21): Update check fix
- Fixed 'Couldn't check for updates (URLError)': HTTPS now uses your Mac's trusted certificates (certificates are still checked)
- Same fix for live phone alerts and the dashboard relay, which could fail the same way
- Network errors now say what went wrong (certificate problem, no internet, site down…)

### vA1.1.04 (2026-11-21): Learns your driving, pull-over alerts, manual gears
- Learns fast from you and from itself: corner speeds, steering strength, how early to brake, and each car's shift points
- Shows your speed against the limit, e.g. 30 / 60 mph, and reads speed-limit signs from a sharp close-up (needs two matching reads)
- Spots stop signs and white stop lines early and starts braking in time
- Police check: glances back every 5 s on straight road. Red and blue lights seen twice: pulls over, stops, hazards on, phone alert
- Truck-style sharp turns: swings a little wide, turns in late, then turns tight
- Slows for cones and checkpoints, stops and alerts your phone if the road is blocked, and slows when the road ahead ends
- Stronger lane keeping, also in bends and on highways without an edge line
- Manual gearbox: shifts up (R) and down (F) by itself, any number of gears, knows when it's in top gear, back to 1st when stopping
- Reads speed and gear about 100x faster (shape matching instead of text recognition) and uses less CPU on Retina screens
- New Guide tab with short explanations, hover tips on every option, app icon, and a built-in installer that offers to move the app into Applications

### vA1.1.03 (2026-11-21): Smarter driving
- Holds W to speed up and slows for every bend: a little for slight bends, a lot for sharp ones
- Taps the steering for small corrections and holds it for real turns; 30 inputs a second (was 20)
- Watches the game view: keeps between the yellow centre line and the white edge line, and eases away from guardrails and concrete
- GPS decides the way and the road only fine-tunes it, so it no longer veers into parking lots or side roads
- Preview shows roads in grey (not blue) with a colour legend underneath
- No more false 'allow Screen Recording' warning when the screen can be read
- New option: Watch the road (lanes, rails)

### vA1.1.02 (2026-11-21): Map detection fix + grey roads first
- Finds the minimap automatically (start, when driving starts, and whenever it's lost), on any window size or position
- Clear hints when Screen Recording isn't allowed or Roblox isn't visible, with a Find minimap / Open settings button
- Prefers grey roads: leaves a dirt path for a nearby grey road going the same way; slows to the dirt speed when there's no choice
- Shows 'Alpha' next to the version in the window title and settings

### vA1.1.01 (2026-11-21): No Python install needed
- First launch sets up its own Python automatically (self-contained, checked with its SHA-256 fingerprint, no installer or password)
- No more 'install developer tools' popup on Macs without Xcode tools
- Python from python.org still works and is used if it's already installed

### vA1.1.00 (2026-11-21): Renamed to CH Trucking
- HC Driver is now CH Trucking (app name, window, installer); your settings and trip history carry over
- Updates and announcements now come from trucking.certifiedhomies.org
- Downloads updates with the app's built-in update key, so updates work while the Download page needs an access code

### vA1.0.02 (2026-11-21): Smoother driving
- Much smoother, steadier driving: filtered steering, gradual steering changes, even key presses (about a third as many)
- Stays closer to the lane centre on curves (about 45% less drift in testing)
- Throttle eases in and learns the right cruise level; holds the speed limit within about half a mph
- Progressive braking, and stops at signs and lights without gas/brake flapping
- Shows announcements from your website, and pauses update offers during maintenance
- Optional anonymous usage counts for your website's admin stats (version only, no personal data; can be turned off)

### vA1.0.01 (2026-11-21): Faster start + in-app updates
- Fixed the blank window on launch: the app now only uses a Python with a modern window toolkit (Tk 8.6+)
- Much faster start: the window appears right away with a loading screen while everything loads
- Later launches skip setup checks entirely
- Uses far less CPU: about 9% of one core while driving, near zero when idle, and it pauses completely when Roblox isn't open
- Runs at lower priority than the game, only draws the minimap preview when it's visible, and reads text only when needed
- In-app updates: the app checks for new versions, shows an Update banner, and installs and restarts with one click
- Updates are checked before installing (size, SHA-256 fingerprint, safe file list, optional signature)
- New .dmg installer: open it and drag HC Driver to Applications, no unzipping
- Screen reading can no longer slow the app down when a very colourful screen is showing

### vA1.0.00 (2026-11-21): First release
- Follows the in-game GPS route on the minimap, sticks to the real road and keeps right
- Purple waypoint support, and Both mode to follow either line
- Reads the speedometer: holds speed limits, reads SPEED LIMIT signs and slows down when the speedometer turns red
- Slows before curves, chevrons and yellow warning signs
- Stops at stop signs, at red lights (or set it to run reds) and at flashing railroad crossings
- Nudges away from trees next to the path
- Reads gears: reverses with F, drives with R, backs up when stuck and turns around at loading bays
- Trip mode: waits for the trailer to load, takes over, logs the delivery and earnings when unloaded
- Reads the contract price and distance, the wallet and bank, and the fuel level, with low-fuel alerts
- Temporary session codes, end-to-end encrypted dashboard and optional push alerts (ntfy)
- Finds the HUD in fullscreen or windowed mode; route profiles with per-route tuning

## Website

### Web.1.3.06 (2026-11-28): Beta channel for the native Mac app
- The download page offers the new native CH Fishing Beta (vB) next to the stable app, with its own version, size, fingerprint and what's new
- Server: a separate Beta release channel (downloads_beta.json and its own download files) - stable apps are never offered the Beta
- Admin: releases can be published as vB (Beta) as well as vA

### Web.1.3.05 (2026-11-27): Patch-note versions
- The download page, home page, admin release form and server accept patch-note versions like vA1.6.18.1 (Patch Note 1 for vA1.6.18)

### Web.1.3.04 (2026-11-27): Dark dashboard
- New dark statistics dashboard with a sidebar; live readings and session catches kept
- Statistics update after every catch; next keeper / next shark / best hour; 'Next likely' column
- New low-key logo; lighter page (about 3 MB of memory, slower polling in the background)

### Web.1.3.03 (2026-11-22): Fish chances, cleaner home page
- All-time fish table: Chance next, 1 in and All-time share columns
- Home page: removed the 'Fishes for you' and 'Private by design' lines
- Home page: 'Install steps & requirements' only shows once you've entered an access code

### Web.1.3.02 (2026-11-22): Rare fish panel
- New 'Rare fish & big catches' panel with the next-catch prediction

### Web.1.3.01 (2026-11-22): Never served stale
- The version list, changelog, live data, every API answer and the app downloads are marked 'never store' for Cloudflare and other caches (Cache-Control, CDN-Cache-Control, Cloudflare-CDN-Cache-Control), so the app can't be offered an old version again

### Web.1.3.00 (2026-11-22): Live sessions through your website
- The dashboard now gets your live session straight from your website (the app sends it every few seconds, encrypted with your code) - no longer depends on the ntfy.sh relay, which stays as a fallback
- Clear status: 'Connected - waiting for the app' until data arrives, and a message if nothing comes from the app
- Separate App and Website changelogs

### Web.1.2.02 (2026-11-21): Separate changelogs
- The dashboard shows the app's changelog and the website's changelog separately

### Web.1.2.01 (2026-11-21): Memory sync + MySQL
- Stores the app's learned memory for each session code (encrypted - the server can't read it), so the app pulls it back in when it starts
- Optional MySQL storage: set MYSQL_* in .env (see SETUP); otherwise files in server/data

### Web.1.2.00 (2026-11-21): CH Fishing website
- The website is now CH Fishing: new name, icon and favicon; trucking removed
- Dashboard for fishing: this session's catches and per hour, got away, dropped, live progress and tension, inventory, catch list
- All time: total fish, time fishing, sessions and every species with its biggest catch - stored encrypted for your session code (the server can't read it)
- Downloads are now CH_Fishing.dmg / CH_Fishing_mac.zip (old links still work)

### Web.1.1.06 (2026-11-21): Session code registry
- Session codes are registered (as fingerprints only - the code itself never reaches the server), so two people can never get the same code; a code in use can't be given out again until it's released or unused for 30 days

### Web.1.1.05 (2026-11-21): Automatic publishing
- New: GitHub builds can publish new app versions to the site by themselves (set DEPLOY_KEY in .env and in the app repo's secrets; off until you do)

### Web.1.1.04 (2026-11-21): Easier release upload
- Release upload accepts zips made with Finder's Compress and the zip from a GitHub build (extra files are removed automatically)
- Upload box explains what to do when Safari has already unzipped the download

### Web.1.1.03 (2026-11-21): Desktop fixes
- Desktop browsers always load the latest page files (old cached copies could hide the app version and break pages)
- Home page lines up with the header on wide screens

### Web.1.1.02 (2026-11-21): Cleaner home page
- Fixed: entering a session code on the website works again (broken since Web.1.1.00)
- Removed the tagline from the home page
- The changelog now shows inside an active session (dashboard), not on the start page
- An Alpha badge shows next to every version

### Web.1.1.01 (2026-11-21): Whitelisted downloads
- Access codes are always randomly generated by the server (12 characters); custom codes removed
- Replace: issue a new random code with the same settings; the old code and its unlocks stop working at once
- Optional expiry restarts from the day a code is replaced

### Web.1.1.00 (2026-11-21): CH Trucking + access codes
- Renamed to CH Trucking
- The Download page and app files now need an access code; admins create, limit, expire and revoke codes
- Admin button in the navigation on every page
- The app file is no longer stored in the public GitHub repo; releases are published from the admin page

### Web.1.0.03 (2026-11-21): Server settings + tunnel
- Optional .env settings file for the server (git-ignored, never served, owner-only permissions)
- Cloudflare Tunnel support: only trusts the tunnel's visitor header (TRUSTED_PROXIES), so the admin lockout can't be dodged
- HOST setting and a one-time console hint showing where the tunnel connects from
- Version tools: only the part that changed (website or app) gets a new version

### Web.1.0.02 (2026-11-21): Home page + admin
- Home page shows the session code box and the Mac app download side by side
- Secure admin area: password + authenticator code, lockout after failed tries, auto logout
- Admin tools: announcements, maintenance mode, publish releases, edit the changelog, anonymous stats
- Runs on a Pterodactyl Node.js egg with no outside packages

### Web.1.0.01 (2026-11-21): Installer download
- Download page offers the .dmg installer (no unzipping) when available
- Install steps for macOS 15 Sequoia (Open Anyway in Privacy & Security)

### Web.1.0.00 (2026-11-21): First release
- Live session dashboard: earnings, $/hour, trips, load, fuel, speed and activity
- Download page for the Mac app, with version, size, install steps, release notes and a SHA-256 fingerprint
- Works on computer, phone and tablet; add it to your Home Screen to use it like an app
- End-to-end encrypted with your session code; no tracking, no IP logging, no third-party requests
