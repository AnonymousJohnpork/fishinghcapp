# CH Trucking: user guide

Follows the in-game GPS route line on the minimap and drives with W/A/S/D.
It reads whatever route the game draws, so every contract works and it
adjusts when the GPS re-routes. No per-route programming is needed.

## Install (one time)
Double-click **CH Trucking.app**. The first time, right-click it and choose **Open**. Or run from source:
```
cd app
pip3 install -r requirements.txt
python3 hc_driver.py
```
macOS will ask for permissions. Give your Terminal app both of these in
System Settings → Privacy & Security, then restart Terminal:
- **Screen Recording** (to see the minimap)
- **Accessibility** (to press keys)

## Setup
It's already set up for Harrison County **fullscreen** on your Mac: the minimap
is in the bottom-left and the contract route is orange. If the preview shows
your minimap, you can skip this. On a Mac laptop, hold **fn** with the F-keys.
1. Only if the preview isn't your minimap: hover over the **top-left** corner of the minimap and press **F8**, then the **bottom-right** corner and press **F9**.
2. **Purple waypoints:** set *Follow route colour* to *Purple*, place a waypoint, then hover exactly over the purple line and press **F7**. Choose *Both* to follow whichever line is showing.
3. Only if needed: hover over your player arrow and press **F6**. Default is the minimap centre.
4. In the preview, the route should show up **pink**. The green line is where the app is steering.
   - If the route isn't pink: raise *Line colour tolerance*.
   - If roads or buildings also turn pink: lower it.

## Driving
- Load the contract and drive out until the truck is **on the road facing along the orange line**, then press **F10** to start or pause. If the route is behind you, it won't start and tells you why.
- **F12** = emergency stop. Moving the mouse to the **top-left corner of the screen** also stops it.
- If the route line disappears (you arrived, or went off route), it brakes and
  stops after the set time and plays a sound.

## Road rules (to avoid getting pulled over)
- **Keeps right:** the default lane setting keeps the truck in the right-hand lane.
- **Real speed limits:** it reads the speedometer and holds each profile's *Speed limit (MPH)*: Default 35, Highway 55, Town 25, Mountain 35. Change these in Tuning.
- **Curves:** it looks further ahead on the minimap and slows down to *Speed in sharp curves* before a bend, not in the middle of it.
- **Stop signs:** when a stop sign gets close on the right, it comes to a **full stop**, waits 2.5 s, then goes.
- **Yellow warning signs** (curves, railroad crossings and so on): it slows down for about 5 seconds.
- Both can be switched off on the Drive tab. The Drive tab also shows what it's seeing (speed, signs).
- It still can't see traffic lights, other cars or police. Keep an eye on it.

## Map detection
- The app finds the minimap by itself at start, when you start driving, and whenever the map goes missing.
  If it still can't, press **Find minimap** on the Drive tab, or mark the corners with F8 / F9.
- A red hint under the preview says what's wrong:
  - **Screen Recording isn't allowed:** System Settings → Privacy & Security → Screen Recording → turn on
    *CH Trucking*, then quit and reopen the app.
  - **Roblox isn't visible:** the game must be on the screen you're looking at. A fullscreen Roblox in another
    Space can't be seen while you're on a different one, so use the hotkeys from inside Roblox.

## Grey roads first, dirt paths last
With **Prefer grey roads, avoid dirt** on (Drive tab):
- If the GPS route runs onto a brown dirt path and a grey road heads roughly the same way (within 60°), the
  truck takes the grey road.
- If there's no grey road, it follows the dirt path at the *Speed on dirt paths* limit (Tuning, default 20 mph).
- The preview shows grey roads in cyan and dirt in brown.

## Lights, railroad, trees and gears
- **Traffic lights:** on the Drive tab, choose *Obey* (stops at red, goes on green) or *Run red lights*. It only looks at lights on the right side, the ones facing your lane.
- **Railroad crossings:** it slows down near a crossing. When the red lights flash, it stops and waits until they've stopped flashing for 4 s. This works even with *Run red lights* on, because of the trains.
- **Speed limits:** it reads SPEED LIMIT signs and keeps 2 mph under. If the speedometer turns **red** (the game's speeding warning), it slows down straight away.
- **Trees:** it sees trees on the minimap and nudges the truck a few degrees away when one is close to its path.
- **Gears:** it reads the gear display. To reverse it shifts down with **F** to R. To drive again it shifts up with **R**. If the game drops into R or N by itself, it shifts back up. It never holds S when stopped, because in automatic that puts the truck into reverse.
- **Stuck** (gas on but not moving for 4 s): it backs up for 2 s and tries again, up to 3 times, then sends a phone alert.
- **Route behind you** (e.g. leaving the loading bay): it reverses with the wheels turned, then pulls forward until it faces the route. If you press any key during the 2 s countdown, you keep control.
- In game, set the camera to follow the vehicle.

## Works fullscreen or windowed
HUD positions are measured from the bottom of the Roblox window, so they stay right if the window moves or changes size. If something isn't found, hover over it and press F1 (fuel), F2 (money), F3 (trailer) or F8/F9 (minimap corners).

## Stick to road (on by default)
The yellow/orange automatic GPS isn't precise. With **Stick to road** ticked,
the GPS line only decides *which way* to go (which road at a junction). The
truck then steers along the real grey road on the minimap.
- In the preview, the road shows **cyan**, the route **pink**, and the steering aim **green**.
- **Lane** slider: 0 = middle of the road, 0.3 (default) = keep right, negative = keep left.
- If roads aren't turning cyan: hover over a plain stretch of road on the minimap and press **F5**.
- In big open areas (lots, depots, wide junctions) it falls back to the GPS line.
- Blue on the minimap is water. It's never treated as road.

## Trip mode (on by default)
1. Accept a contract. The app reads the **price and distance** from the contract window. Press **F4** to read it manually.
2. While the trailer loads, the app waits. When the icon is fully **blue** it beeps and starts a session if one isn't running.
3. Drive out of the loading bay yourself. Once you're on the road facing along the route, **let go of the keys**. It takes over after 1.5 s.
4. When the route line ends it holds still. If needed, park in the unload spot yourself. As the icon **drains to grey**, it logs the delivery: time taken, distance, and money earned (wallet + bank before vs after).
- Fuel: you get an alert below 20%, and it stops driving below 8%. Both are set in Tuning.
- If the trailer, fuel bar or money aren't detected, hover over them and press **F3** (trailer), **F1** (fuel) or **F2** (money).

## Session code + phone dashboard
- **Session & stats** tab → **Start session** gives you a code like `K7P3Q-X9MRT`. It works until you end the session. The next session gets a new code.
- **At home (same Wi-Fi):** scan the QR code in the app. The dashboard opens on your phone with live earnings, $/hour, trips, load, fuel and activity. On iPhone: Share → *Add to Home Screen*. On Android: ⋮ → *Add to Home screen*. Either way it then works like an app.
- **Push notifications anywhere:** install the free **ntfy** app (App Store / Google Play) and subscribe to the topic shown in the app (it starts with `hcp-`). You'll get alerts for Loaded, Delivered +$, Fuel low, Stopped and Waiting at stop.
- **Dashboard away from home:** host the `web/` folder on your panel or any static host, using HTTPS. Open it and type the code. See the main README.
- Every trip is also saved to `trips.csv` (button: *Open trips spreadsheet*).
- Privacy: see PRIVACY.md. Session data is end-to-end encrypted with the code, and codes expire when the session ends.

## Route profiles
Profiles hold the tuning: speed cap, how much to slow down in turns, steering, and look-ahead.
- Choose one from the dropdown. **New route** copies the current one under a new name.
- Changes save automatically to `routes.json`.
- **Import routes…** loads a JSON file in this format:
```json
{ "Jamestown → Kaslo": { "max_throttle": 55, "turn_slow": 60, "steer_gain": 1.2,
  "steer_damp": 0.4, "look_min": 7, "look_max": 20, "brake_angle": 65, "lost_time": 2.5 } }
```

## Tuning tips
- Weaves side to side → lower *Steering strength* or raise *damping*.
- Turns too late or runs wide → raise *Steering strength*, lower the speed cap, or raise *Slow down in turns*.
- Cuts corners → lower *Look-ahead*. Twitchy on straights → raise it.

## Limits
- It needs a minimap that **rotates with your truck** (forward = up).
- The speed cap controls throttle, not true km/h. On hills, lower the cap.
- It can't see traffic or players. Check on it now and then.
- AFK automation may break Harrison County's rules or Roblox's Terms. Your account is at risk.

## New in vA1.1.04
- **Guide tab** in the app explains every feature; hover any option for a one-line tip.
- **Speed readout**: `30 / 60 mph` = your speed / the posted limit (or the speed it's aiming for).
- **Learning** (Tuning → Learn from driving): drive yourself with the app open and it picks up your corner speeds, steering, braking and shift points; it also adjusts from its own driving. Tuning → Reset learning clears it.
- **Manual gears** (Tuning → Gearbox): shifts up with R and down with F, works with any number of gears, goes back to 1st when stopping.
- **Police check**: every 5 s on straight road it drags the camera with the right mouse button to look behind. Red and blue lights seen twice → pulls over, stops, hazards on, phone alert. Use **Test look-back** to set the drag distance so the camera ends up facing backwards and comes back.
- **Stops, cones, checkpoints**: brakes early for stop signs and stop lines, slows for cones, and stops and alerts your phone when the road is blocked.
- **Installer**: open the app from Downloads once and it offers to install itself in Applications; updates then replace that copy.
