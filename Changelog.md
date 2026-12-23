# Changelog

LifeGenes releases, newest first.

The page shows the version from `backend/lifegenes/VERSION` beside the logo and in About. `/api/info` returns it too. For a new release, add a section here and update `VERSION`. The `test_changelog_matches_version` test checks that they agree. Before 0.3.0, LifeGenes was a port of a Delphi program.

## [0.3.15] — 2026-12-23

### Current Cell Info

- **Details takes a snapshot when you open it.** The title shows the iteration. All five tabs keep the same cell and values even if the cell moves, divides, becomes infected or dies. The simulation and Current Cell panel continue as usual. Reopen Details for a new snapshot or, if the cell has died, its last saved state.
- Fixed black squares in **Current condition** and **Modules** when opening Details after death or visiting a tab for the first time after the cell died.
- Large cells now fit inside both Details pictures, with room for eyes, spikes, tentacles and weapons. The labels in Modules follow the scaled drawing.

## [0.3.14] — 2026-10-26

### Decisions and sensors

- **A decision that references only disabled sensors never fires**, even with NOT, Memory or a message. Previously, a disabled sensor returned false, so `NOT(SENSOR3)` was always true with sensor 3 disabled. Decisions with at least one referenced sensor enabled and those with no sensor inputs at all (Memory or messages alone) work as before. This affects both decisions wherever they control movement and direction (genes 17 and 18), communication (19), the emergency module (12) or Memory (16). Current Cell marks the affected gene 10 or 11 with “never: its sensors are disabled”.
- Removed unused sensor codes 188–190. They always returned false but cost 2 energy per turn. Neighbor sensors (Biology around, Friendly, Collective and Predators around) moved from 191–203 to 188–200. Sensor genes now range from 0 to 200.

### Current Cell Info

- **Details now has five tabs.**
  - **Current condition** shows a close-up of the cell as it appears in the zoom view, bars for health, energy (up to Mass × StoreEn), age and maturity, plus the cell's age, mass, energy, health, evolution tree height, family and life stage. It records movement, blocked moves, messages sent and received with their strength, attacks, infection, Memory, old age and low health in the last iteration. The local substances, light and temperature include warnings for concentrations above the cell's defenses and temperatures below its minimum.
  - **Global parameters** shows metabolism, food and base lifespan by metabolism, with individual modifiers (all-time 1–20 and adult 6, 7, 17, 18, 30, 42, 43 and 8) and the total. Defenses match the colors on the cell (yellow for CO, blue for O, purple for BIOD, bone for predators, turquoise for viruses and green for poison). It also shows minimum temperature, shock absorption, current shock and its causes, health per turn, reproduction type, mass at maturity, each adjustment to the energy required for birth, the cost and the offspring's energy.
  - **Energy balance** lists income above expenses, with gene numbers. Regular entries at the current location appear in the normal text color and add up to “Balance per turn now”. Gray entries are excluded. They cover events (moving, looking for space, messaging, giving birth, maturing, attacks, emergency responses and random effects) and unmet conditions such as missing food, immaturity or a lack of neighbors.
  - **Modules** shows a full-size, upright cell with stationary parts. Labels identify the body (food), secondary food region of an omnivore, membrane, spikes, tentacles, child, adult and all-time modules, Memory nucleus, eyes and weapons. Lines connect the labels to the parts. Narrow screens use a numbered list below the image. Each module (child, two adult, two all-time and emergency) has a color, short name and description. Inactive ones appear dimmed, including child modules in adults, adult modules in young cells and duplicate all-time modules.
  - **Logic and movement** covers sensors and their costs, Decisions 1 and 2, memory, movement conditions, direction, preferred directions, base and discounted move costs by mass, and communication (channel, condition, strength, sent and received messages).
- `cellform.py` follows the calculations in `Iteration`. A test compares recurring energy balance with actual changes in energy across 400 randomly generated lone-cell scenarios.
- Widened the window to 900 px. Energy balance replaces the old Unconditional Energy consumption fields. Max. Age now applies adult modules only to adults and includes modules 17, 18, 30 and 42.
- **Current Cell and Details follow the selected cell.** Previously the selection stayed at the original coordinates and could show an empty spot or a neighbor. After each iteration, `track.py` updates it.
  - After a move, the selection follows the cell and ignores any new occupant of its old spot.
  - After division, it follows the child with more energy (the first in a 60/40, 70/30 or 80/20 split) and reports “Divided at iteration N”.
  - Infection keeps the same cell selected and reports “Infected at iteration N: a virus now”.
  - After death, both views keep the last state with a still, gray image and “Died at iteration N” or “Killed by another cell at iteration N”. Click again to select another cell.
  - Selecting an empty spot still selects a fixed location.
- **Details refreshes automatically** at most once per second, preserving the tab, scroll position and pictures. Removed the Refresh button.
- **Follow** (the arrow beside Full screen) moves the zoom window with the selected cell. When the cell enters the outer fifth of the window, the view centers it on that axis. This avoids shifting on every step, as transitions cannot animate across a shift. Panning manually turns Follow off. The dashed selection outline arrives with the frame and moves in sync with the cell.

### Messages

- **Settings → Biology (3) → Disable messages** lets you test whether cells rely on communication. Cells still send according to gene 19 and pay 1 energy, but delivery stops. Sensors 71–80, decisions involving messages, the “If Message received” condition and collective module 63 all see no incoming message. The switch defaults to off and randomized restarts always turn it off. When enabled, the footer shows “No messages” and Current Cell annotates gene 19 with “messages are disabled in this world: not delivered”. The graphs still count senders while the recipient share falls to zero.

### World

- **Settings → Biology (3) → Restart the world after** offers Never (default), 100,000, 500,000 or 1,000,000 iterations. At the limit the world restarts with random parameters, as with Restart, and displays “World restarted after N iterations”. The limit persists across randomized worlds. The footer shows “Restart at 100k”, “500k” or “1M”.
- **Doomsday starts 2,000 iterations before a scheduled restart.** As with the button, the simulator picks 5,000 random locations and turns living cells there into Doomsday viruses. The message reads “DOOMSDAY”. The epidemic runs through the world's final iterations.
- **Cooling starts 1,000 iterations before restart.** Every 100 iterations, from 1,000 to 100 remaining, light and temperature at both the top and bottom drop by 1, down to a minimum of 0. The total drop can reach 10. Settings shows the new values and the message reads “The world is cooling down”.
- **The Doomsday button also triggers cooling.** Starting 1,000 iterations after the click, light and temperature drop by 1 every 100 iterations, ten times. The world continues in the cold and dark. Restarting cancels cooling.

### Web interface

- **Increased contrast in Evolution tree.** Blue intensity previously ranged from 100 to 255 relative to the tallest branch. At iteration 3,000, 98% of cells had heights of 9–30 with a maximum of 43, leaving most of the world just a few dozen shades. Older to newer branches now run from blue through turquoise, green and yellow to orange (the middle 80% of Turbo). The scale spans the current 1st to 99th percentiles among living cells, clamping outliers to the end colors. The height represented by a color can change over time.

### Balance

- **Stronger Doomsday virus.** The immediate death roll (`BIOVirusVictimDeathChance`) no longer applies. Unless defenses or resistance stop infection, the victim becomes a Doomsday virus. Free feeding (+200 energy and full health) now lasts while evolution tree height is below 5, up from 3, prolonging outbreaks. Details shows the same condition.
- **All-time modules 46–50** now discount moves by 10, 20, 30, 40 and 50%, rounding the discount down. The old 1–5 energy discount saved only 1–13% at a cost of 20 + 3 per Mass, so modules 48–50 paid off only for cells moving almost every iteration. Per-turn costs stay at 0 for 46 and 1–4 for 47–50. Child modules 11–13, 16, 18 and 19 still subtract fixed amounts after the percentage discount.
- **Omnivores** get 70% energy from their main food (down from 75%). Extra food yields 80% for types 9 and 10 (up from 75%) and still yields 50% for 7, 8, 11 and 12.
- **Gravity** now records the actual downward move. Keeping the intended direction made the zoom animation and movement 10 (“keep going in the previous direction”) point the wrong way.

## [0.3.13] — 2026-10-17

### Omnivores

- **New food types 7–12** have a main and an extra food. When Memory (gene 16) is set, the cell eats the extra food. Otherwise it eats the main food. If the chosen food is missing, it skips the meal without trying the other. Both yield less energy than a specialist receives. Main food yields 75%, extra food 50% for types 7, 8, 11 and 12 and 75% for 9 and 10 (`OMNI_MAIN_PCT` and `OMNI_EXTRA_PCT` in `constants.py`). The percentage applies to all food energy, including the adult module 11 bonus. Mass still increases by 1. This rewards using Memory, since an omnivore without it always eats its main food and loses out to specialists.
  - Type 7 converts CO → O or BIOD → O. Type 8 converts O → CO or BIOD → CO.
  - Type 9 converts BIOD → CO or BIOD → O. Type 10 converts BIOD → O or BIOD → CO.
  - Type 11 converts BIOD → CO or O → CO. Type 12 converts BIOD → O or CO → O (requires light).
- Gene 2 now ranges from 0 to 12. Mutations and random starts choose uniformly among enabled types.
- **Settings → Biology (3) → Food types → Omnivores** toggles all six. Each type also needs both its foods enabled. Randomized restarts always enable omnivores.
- **Colors.** Food type+mass shifts the hue of the main food by 20° (in the opposite direction for 11 and 12 to distinguish them from 9 and 10). In zoom, the main food colors the body. The extra food colors roughly the lower-right third, separated by a thin line.
- **Statistics.** The Food type graph groups all six under Omnivores. Omnivore types shows their relative shares and Omnivore food breaks down the current diet by the Memory flag at sampling time. Global Info adds Omnivores, Omnivores on main food and Omnivores on extra food.
- Current Cell describes both foods under gene 2 and shows the current choice under “Omnivore eats now”. `/dna.html` includes omnivores in the food filter.
- **Balance trials.** Six worlds ran for 6,000 iterations with and without omnivores. These trials preceded the final percentages, using 90% for main food, 75% for extra food in types 7–10 and 50% in 11 and 12. Omnivores reached 30% of cells by iteration 1,000 and 47% by 6,000. Types 7 and 8 split almost all of that evenly, with 9–12 making up about 1% of omnivores. Extra food use rose from 20% at 1,000 to about 36% from 4,000 onward. By 6,000, 99.5% of omnivores had Memory. Across the world, 91% of cells had it versus 81% without omnivores. They mainly remembered “no food” (gene 16 = 7 in 54–80% of types 7 and 8 versus 5–11% of plants 0 and 1). Random or sensor-triggered updates often kept the extra diet active for several turns. Total cell counts rose 22% by iteration 1,000 and 3–5% after 3,000. Predator counts rose 35–90%. By 6,000 there were a third fewer plants of types 0 and 1 and only a quarter as many BIOD eaters (2 and 5), displaced by types 7 and 8 eating BIOD as extra food.

### Balance

- **Child module 14** makes upkeep free for mass up to 3 before maturity, then costs 3 energy per iteration for larger cells (including with all-time modules 54–58). Previously it cost 1 energy in the first iteration of life and 2 thereafter.

### Web interface

- **Only the admin sets Refresh**, now for every page. Others see a disabled selector in the footer. Previously each page chose its own interval.
- **SYNC now applies to everyone.** The world runs at the selected rate and each page receives every zoom iteration with “SYNC n fps” in Refresh. It lasts until the admin disables it or the server restarts. Previously it ended when the admin closed the page.
- **Move price and Messages graphs.** Move price shows the cost of successful moves before discounts (Price = `BIOMoveEn` + average mass of movers × `BIOMoveEnForMass`) and after discounts (Paid). Messages shows the shares of cells that sent and received messages that iteration (Sent and Received). A moving cell now retains `MoveCost` until its next turn so the simulator can count the actual price.
- **DNA statistics is admin-only.** Only admins see the menu item. Unauthenticated requests to `/api/dna-stats` return 401.

## [0.3.12] — 2026-10-16

### World map

- **Biology view (genome) replaces Biology view (simple).** Color depends on food, metabolism, reproduction, all-time, child and adult modules (genes 2–4, 8, 9 and 13–15). Genes 5–7 (minimum temperature, chemical protection and preferred direction), other genes, mass, energy and age have no effect. Identical combinations share a color, making species form patches and mutants stand out. Swapping the two slots in a module pair (8 and 9 or 14 and 15) preserves both effect and color.
  - A hash gives any hue, at least 55% saturation and at least 75% brightness. The brightest channel is at least 191, avoiding dark or gray cells.
  - The old simple view used age and energy and revealed little structure.
- **Removed fading trails.** Each picture shows one iteration. Vacated spots immediately return to the background. Previously all modes except Environment view retained 80% of the previous color, leaving trails for 10–20 frames.

### Web interface

- **Global Info graphs now fold into a Graphs section** below the numbers. It starts closed and the browser remembers the choice. While closed, only figures arrive, the page skips drawing graphs and fetching 100,000- and 1,000,000-iteration histories. Opening it loads the complete first history (up to about 100 KB), then new points. This saves downloads and canvas redraws on page load and reconnection.
- **World picture quality** is an admin setting beside Refresh in the footer. Medium keeps WebP q80 (about 50 KB per frame). High uses q95 (about 100 KB), reducing block artifacts but still blending adjacent colors because lossy WebP stores color at half resolution at any quality. Best is lossless (about 400 KB) with exact colors at roughly eight times the traffic. All pages share one encoding and quality until server restart, which restores Medium. Zoom quality is unchanged.

### Movement

- **Blocked moves cost one quarter.** Cells used to pay in full even when another cell took the spot or the destination was outside the world. This affected a third to two fifths of attempts and about half for fixed directions. The simulator charges on decision and refunds three quarters on failure, leaving a cost of 7 for a move priced at 30. The 3 energy search fee is nonrefundable.
- **Adult module 41 (free moves)** no longer requires reserves for a paid move. Energy must exceed the move price by more than 10. A free move needs over 10 energy (previously over 40). Discounts exceeding the price also leave the threshold at 10.
- **Direction 10 (gene 18) keeps going until blocked.** Cells repeat the last successful direction if free. When blocked or without a previous move, they search from their preferred direction for 3 energy. Previously they cycled up, down, left and right every four iterations of life, barely going anywhere.
- **Gene 7 holds two preferred directions.** The high half guides movement, child placement and Look sensors. The low half chooses prey, bite, attack and infection targets and mating partners. Previously one direction served both purposes. Each half has 16 values covering random, four cardinal directions, a random choice of two or three, and 15 (reuse the other half's exact choice so a cell can move toward its prey). Removed the old values 15–26 that favored one direction two to one. Gene 7 now ranges from 0 to 255. `/dna.html` shows each half separately.
- **Movement now plots Moved and Blocked separately.** “Cells perform movement” used to include failed attempts. Global Info now shows “Cells moved” and “Cells blocked moving”. Current Cell sets Movement performed only after a successful move.
- Moving clears the attack flag and actions at the old location.
- **Move cost now depends on mass.** Discounts apply after `BIOMoveEn + mass × BIOMoveEnForMass`. Adult module 41 still makes moves free. Settings → Biology (2) → Movement adds `BIOMoveEnForMass` (0–5, default 3). Random restarts draw 0–5 last to preserve other parameters for the same seed. The default `BIOMoveEn` fell from 30 to 20. Mass 2 now costs 26 instead of 30, a typical mass of 7 costs 41, and mass 40 costs 140. Module discounts are unchanged.
  - Sensors 38–42 (“Energy > N × Move price”, “Energy < 5 × Move price”) use the cell's own undiscounted price in place of `BIOMoveEn`. Current Cell shows Move price under Movement.
  - Six 6,000-iteration trials included the other movement changes and used `BIOMoveEn` 30. The default pairing of 20 and 3 was untested. At iteration 6,000, 51% of cells moved at multiplier 0, 41% at 1 and 23% at 3. At 1,000, cell counts fell 16% at 1 and 27% at 3. By 6,000 they rose 15% and 31%, respectively, with 15–25% and 65–85% more predators and parasites. A multiplier of 3 nearly restored the previous late-world balance. Movers still averaged 1 mass above the population mean.
- **Combined movement trials** (six worlds, 6,000 iterations each) found 51% moving at 6,000 versus 16% before, and 12% blocked versus 6%. Cell counts rose 10–17% through iteration 4,000, then fell 14% by 5,000 and 30% by 6,000. Predators, parasites and small predators halved by 6,000. The individual cause of the decline was never isolated.

### Balance

- **Increased the share of prey energy** in `EAT_SHARE` for predators, small predators, parasites, scavengers and module 57. At metabolism ×0.5, ×0.75, ×1, ×1.5, ×2 and ×2.5 the shares are now 40%, 50%, 60%, 70%, 85% and 100% (previously 30%, 40%, 50%, 65%, 80% and 100%).
- **Removed `BIOEX` (Predator (for 1 Mass))** from Settings → Biology and random restarts. Since 0.3.11 predators take a share of prey energy. Only consuming one's own mass still used this parameter. Yields are now fixed at the former default of `BIOEX` 25. Adult module 25 gives 8 + ModEnergy, adult 65 gives 12 + ModEnergy, and emergency gene 12 (1–3) gives 8. Default worlds are unchanged. Random worlds lose one draw, so the same seed gives different values for other parameters.

## [0.3.11] — 2026-10-15

### Balance for predators, parasites and scavengers

- **Prey can repel predators** (food type 3). Each point of health above the predator's reduces the chance of being eaten by 10 percentage points. A lead of 10 grants immunity. Weakened prey below half its mass in health cannot resist. Repelled predators gain nothing and take +1 Shock, masked at full health by 1 health recovered per iteration.
  - Subtract 1 from the predator's health for this comparison so the point just recovered at turn start gives no advantage. Equal health as shown in Current Cell means no resistance. One extra point gives prey a 1 in 10 chance.
  - Using health lets a small healthy predator eat large old or sick cells while protecting large healthy cells. Comparing mass in trials left a third as many predators by iteration 6,000 because small newborns could barely feed. Subtracting 1 health alone cut predator counts by a factor of 3–5. Together with the new parasites below, counts at 5,000–6,000 were about 40% below pre-resistance levels. More parasites may help predators by providing easy prey, both bitten cells and small parasites themselves.
- **Predators attack with probability 1/2**, up from 1/3. Adult module 9 still guarantees an attack each iteration.
- **Parasites (food type 4) take smaller bites.** At metabolism up to ×1 they take 1 mass. At ×1.5, ×2 and ×2.5 they take 1, 2 and 3 instead of 2, 3 and 4. Any neighbor at least as large as the bite qualifies, including smaller cells now. Trials with the old food energy rules found about 2.5 times as many parasites and little change in total population.
- **Consumers now take a share of prey energy.** At ×0.5, ×0.75, ×1, ×1.5, ×2 and ×2.5 they receive 30%, 40%, 50%, 65%, 80% and 100% (`EAT_SHARE` in `life.py`). They still take prey mass, except module 56 sends it to BIOD. Previously a predator received 25 × metabolism per mass regardless of reserves, averaging 1.5–3 times the prey's actual energy.
  - **Predators and small predators** (3 and 6) take their share of all prey energy. Adult module 11 adds 2 × BIOModEnergy (8) per mass eaten, up from 4. Module 9 adds 30 percentage points for small predators (formerly 16 energy per mass) and still lets predators attack every iteration.
  - **Parasites** (4) and **parasitic module 57** drain energy proportional to the bite (`energy × bite / mass`) and keep their share. Module 9 adds 30 percentage points and module 11 adds 8 energy per mass bitten off. Previously the parasite received 25 × metabolism per bite (16 for module 57) while prey lost almost no energy.
  - **Scavengers** (adult 55 and 56) take a share of a dying cell's energy, replacing 16 and 12 energy per mass respectively.
  - The share including module 9 cannot exceed 100%. Vampire 48, killer 35 and energy poison 19 are unchanged.
  - In six 6,000-iteration trials, predators fell by a factor of 10–24 to 70–160 per world at 5,000–6,000, down from hundreds or thousands. Small predators and parasites roughly halved. Cells with 55, 56 or 57 grew 2–4 times, possibly because predators were scarce and well-fed dying cells gave more energy. Total population barely changed.
  - The trials used earlier shares of 40% per ×1 (20%, 30%, 40% and 60% at ×0.5 through ×1.5). Raising those shares to the values above left predator counts unchanged and increased module 57 usage another 1.5 times. Most predators may have had ×2 metabolism, whose share stayed the same.
- **Scavengers (adult 55 and 56) eat weak cells** with health below half their mass, the same threshold for failing to resist predators. Previously any cell below 4 health qualified. Large cells become prey sooner (mass 20 at health 9), small ones only near death (mass 2–3 at health 0, mass 1 never).
  - By iteration 6,000, module 56 fell from 33,000 cells to 825 (8,000 before energy sharing) and module 55 from 3,800 to 660 (previously 1,700). Predator, parasite and overall counts barely changed.

### World

- **Restored `BIOVirusVictimLifeDec` to 3**, the Delphi value, after using 2 since 0.3.1. Conversion into a virus costs the victim 3 health. New viruses start weaker and infection kills cells with 3 health or less.

## [0.3.10] — 2026-10-14

### Cells in zoom

- **Cells keep their orientation** after moving, attacking or giving birth. Idle cells used to turn downward. They now turn only for a new move or target.
- **Newborns face away from the parent** as they emerge. They previously faced down.
- **Spikes indicate defenses.** Bone-colored spikes around the membrane protect against predators and poison, turquoise ones against viruses. Both defenses produce alternating colors. Spikes dim with energy. Child modules 1 or 2 protect young cells, adult modules 3 or 26 protect adults. Spikes disappear at maturity if only a child module provided protection.
- **Tentacles identify collective cells.** Thin white tentacles wave slowly around the membrane and dim with energy. They correspond to the same modules counted in the world, child 15 and 16 or adult 37, 38, 39, 42, 63, 64, 70 and 71. Child tentacles also disappear at maturity.
- **Mass changes smoothly** over the entire interval between frames, keeping growth continuous across frames. The body, modules, eyes and weapons change size together. Eyes appear at mass 4.
- `/v2-lab.html` now alternates two states per frame to demonstrate growth, stopping after moves and attacks, and newborns. Fixed the last row with the selected cell falling outside the window.
- **Zoom playback smooths out network jitter.** Each frame plays at its server capture time plus a shared delay based on recent arrival variation, usually tens of milliseconds. Zoom trails the world picture and Global Info by that amount. Moving or resizing the window shows the new frame immediately for responsive dragging.

### SYNC video mode for admins

- **Refresh now offers SYNC 2 fps, SYNC 4 fps and SYNC 8 fps.** The world runs at most that many iterations per second. The admin page gets every iteration in zoom, showing each move, hit and birth separately at an even pace. Slower iterations reduce the actual rate.
- All viewers share that world speed, while their zoom windows retain their own Refresh intervals. With several admins using SYNC the slowest rate wins.
- SYNC ends when the admin page closes or disconnects. Reloading restores it if still selected.
- Added admin-only `PUT /api/sync {fps}` (0 disables), a `sync` status field with the current rate or 0, and `at` in zoom headers for server capture time.
- Navigating away closes the connection immediately, even when the browser caches the page for Back navigation. Such connections could previously stay open for a long time.

## [0.3.9] — 2026-10-07

### Performance for admins

- **Traffic** shows incoming KB/s for the world picture, zoom, Global Info, status, other WebSocket traffic and HTTP, plus the total since page load. WebSocket counts use uncompressed sizes as in DevTools. On the wire, zoom, Global Info and status are 3–5 times smaller and pictures about the same. HTTP uses transferred sizes.
- **Response time** pings the WebSocket every 2 seconds and plots the median and maximum per point. Replies wait behind anything currently being sent. It also measures the delay from sending a picture to drawing it, estimating the server clock from pings.
- The admin page samples both graphs every 5 seconds and keeps 30 minutes, including time in full screen. Reloading starts both over.

## [0.3.8] — 2026-10-07

### Traffic

- **Restored q80 world pictures** after q60 in 0.3.7 noticeably reduced quality. Method 4 keeps the earlier appearance at about 16% less data than before 0.3.7.

### Web interface

- **Removed Motion blur** and its footer switch. Blending with the previous picture smeared the image. Each picture now replaces the previous one.

## [0.3.7] — 2026-10-07

### Traffic

- **Full-screen zoom skips world pictures and Global Info.** Hidden content cost about 200 KB/s. Leaving full screen immediately loads the latest picture and graphs. When nobody watches the world, the server skips drawing it. The admin page also stops polling Performance in full screen.
- **Global Info sends incremental updates.** The full 400-point history arrives on the first message, after a world reset or when the page falls behind by more than a full history. Otherwise only new points arrive every 50 iterations (about 1 KB versus 100 KB on the wire).
- **Graph values use four significant digits** in place of four decimal places, shrinking the full history from about 100 KB to 30 KB on the wire.
- **HTTP responses use gzip** for long histories (`/api/stats/history/{k}`), scripts and styles.
- **Start, Pause, Step, Auto restart and Apply settings** responses omit Global Info (about 260 KB per click). The WebSocket already supplies it.
- **World pictures use WebP q60, method 4**, replacing q80, method 0 and saving a third to half the size.

## [0.3.6] — 2026-10-06

### World views

- **Added a background to all modes except Environment view.** Three components each contribute up to 10% brightness at unoccupied locations. Substances use the Environment view scale (red BIOD, green CO, blue O), light is yellow at full strength at 20, and temperature white at 40. Fixed light and temperature scales based on the settings limits reveal vertical gradients and seasonal changes. Trails fade into the background.
- **Brighter cells** stand out against the background. The brightest channel reaches at least 100, preserving hue. Food type+mass runs from 40% to 100% (previous minimum 20%). Simple starts at 40% (previously 10%) and still peaks at age 45. Evolution tree runs from 100 to 255 (previous minimum 25). Sensor usage starts at 100 (previously 50).

## [0.3.5] — 2026-10-05

### Global Info graphs

- **Clicking any graph cycles the period for all graphs** (20k → 100k → 1M). The browser remembers the choice. Previously each graph had its own period.
- **Metabolism replaces All mass.** Stacked shares by metabolism (gene 3) use the Food type layout and range from dark gray ×0.5 to yellow ×2.5. All mass stayed flat because the world conserves mass. There are still 20 graphs.

### Balance

- **Child module 14 (cheap mass upkeep)** costs 1 energy for the first iteration of life and 2 thereafter until maturity. Previously it always cost 1.
- **Adult module 43 (longer life at slow metabolism)** adds 40 to lifespan at ×0.5 instead of 100 (80 total, down from 140). At ×0.75 it still adds 20.
- **All-time module 63 (free sensors)** costs 4 energy per iteration, down from 8 because its benefit was unclear.
- **New child modules 18 and 19** help small hungry cells search for food. Module 18 reduces move cost by 30 below mass 3 (free at the default `BIOMoveEn` of 30). Module 19 reduces it by 20 below mass 5. Neither module has an upkeep cost. Gene 13 now goes up to 19.

## [0.3.4] — 2026-10-05

### Global Info graphs

- **Three periods per graph** cover 20,000, 100,000 and 1,000,000 iterations with 400 points each. The first takes one sample every 50 iterations, up from 369 points (about 18,000 iterations). Longer periods average samples over 250 or 2,500 iterations per point. **Click a graph to cycle its period.** The browser remembers each choice separately. The title shows `20k it`, `100k it` or `1M it`, with a tooltip giving iterations per point. The page fetches longer histories separately (`GET /api/stats/history/{k}`) only when displayed. Resetting the world clears all three.
- **The X axis labels iterations.** The latest point sits on the right with its iteration number. Round numbers (`5k`, `10k`, `250k`…) appear to the left, with empty space for young worlds.
- **Hovering** shows the iteration and value in the title. Mass, Food type and Predator types show layer shares in the legend.
- **New graphs** include Average Mass, Average Energy per 1 Mass, Average Health, Max evo. tree height (alongside the mean), Rescued attacks (survivors, whom World cruelty counts alongside fatalities), All mass (CO, O, BIOD and biomass to check conservation) and Born / died ratio (births per death in the iteration, with gaps when no cells died). The ratio graph is green above a dashed line at 1 and red below it. Average Age now plots living cells and those that died that iteration on a common scale, with latest values in the legend. Split the dual-scale Energy and adults into Average Energy and Adult cells, bringing the total to 20.
- **Line graphs share a consistent style** with area fill, labels and an axis, each in its own color.

### World picture

- **Removed Messages, Memory and Wars**, leaving eight views. Zoom shows individual messages and attacks. Pages restoring a removed view fall back to Environment view.
- **Rendering is four times faster.** All views take 5 ms, down from 21 ms for 180,000 cells. Images use the world's column order, keeping reads and writes contiguous where each pixel once touched a new cache line. Parallel brightness normalization takes 1.6 ms instead of 6. Removing two fields from the snapshot reduced the simulation pause from 6 to 4.5 ms. Remaining views look identical.

### Chemical protection

CO and O protection increased and BIOD protection decreased. The table shows how much of each substance above `BioDef` (default 35) a cell tolerates without shock.

| Source | CO | O | BIOD | Previous |
|---|---|---|---|---|
| Gene 6 = 3 (Partially O,CO) | +3 | +3 | — | +2, +2 |
| Gene 6 = 4 (Partially BIOD) | — | — | +3 | +2 |
| Gene 6 = 5 (Partially O,CO,BIOD) | +2 | +2 | +1 | +1, +1, +1 |
| Adult 5, from birth | +3 | +3 | +2 | BIOD +3 |
| Adult 5, additional at maturity | +35 (`BioDef`) | +35 | +5 | BIOD +35 |
| Adult 17 (cold) | +10 | +10 | +5 | BIOD +10 |
| Child 3 / 4 | +8 for 3 | +8 for 4 | — | +5 |
| Child 6 | +10 | +10 | +5 | BIOD +10 |
| Child 13 | +5 | +5 | +3 | BIOD +5 |

Gene 6 descriptions in the cell window now give the actual values alongside “Partially”.

### Emergency module balance

- **Emergency modules 1–3 (consume own mass for energy)** trigger only above twice the maturity mass (`BIOMatureAge × 2`, default 12, previously above 6).

## [0.3.3] — 2026-10-01

Fixes following a review of `life.py`.

### Web interface

- **Removed corner coordinates** in zoom and full screen, leaving just the buttons.
- **Leaving full screen restores the previous zoom window state.** If the window beside the map was closed, full screen opens it and exiting closes it again. It used to stay open. The browser remembers the state across page reloads.
- **Current Cell overlays the upper-right corner** in full screen. The close button clears the selection and closes the panel.
- **Phones and tablets** support a long press for right-click (move zoom on the map, toggle double cell size in the zoom window, center on a point in full screen). Pinching changes cell size like the mouse wheel in full screen or right-click in windowed zoom. Dragging pans the zoom without scrolling the page. Touch hints now describe gestures.

### Attacking and helping neighbors

- **Interactions with another cell now apply immediately, including limits.** Previously limits waited until the target's next turn, sometimes in the next iteration. Until then a cell could live with no health or hold excess energy.
  - Damage kills a neighbor as soon as its health runs out, returning its mass to the environment. This covers poison 20, guard 71, prion 46 and defense 66 against it, plus virus infection, failed attempts and defense 66.
  - Energy gifts (modules 32, 63 and 64) cannot exceed the recipient's storage limit (`mass × BIOStoreEn`).
  - When a parasite (food type or module 57) takes mass, the victim's health and energy capacity drop immediately.
- **Every kill leaves an attack flag** at the vacated location, shown in red in view 7 (Wars). Previously only predators and small predators set it. Killer 35, scavengers 55 and 56, module 58 and lethal viruses now do too.
- **Prion 46 skips cells already carrying 46 in the second adult slot (gene 15).** Checking only gene 14 previously allowed repeat infections.

### Modules

- **Child modules 11, 12 and 13 add their movement discount to all-time 46–50**, as child 16 does. They used to replace it, sometimes reducing it with 13. At `BIOMoveEn` = 30, all-time 50 with child 11 now costs 20 per move, down from 25.
- **Child 9 (full healing for 20 energy)** considers the cell's available energy, including reserves. Previously it checked only this turn's income and hungry young cells with savings went untreated.
- **Adult 8 (indefinite life for energy)** runs after the other adult module, taking lifespan changes from 6, 7, 17, 18, 30, 42 and 43 into account in either slot. Previously 8 in gene 14 could charge for old age before 6 in gene 15 extended life.
- **Emergency modules 13–15 (full healing)** require 25 + mass in energy. They used to heal on credit and the negative balance immediately reduced health.
- **Reproduction 2 and 8 (+1 child mass)** charge the child 20 energy only when it gets the extra mass. A parent short of mass or energy could previously produce a child with negative energy.

### Balance

- **Metabolism has a greater effect on minimum temperature.** ×0.5 (code 0) lowers it by 6 instead of 5. ×2.5 (code 5) raises it by 4 instead of 3. Other shifts stay at −2 for ×0.75, +1 for ×1.5 and +2 for ×2.

### Sensors

- **Sensors 194–196 (Friendly Biology around)** count only relatives for family 0. The mark 0 used to mean any family, so these cells (about 5% of living cells) treated every neighbor as kin.
- **Sensor 81 (Can't perform movement)** is true only when the cell wanted to move and the destination was occupied. It used to fire for cells with no intention of moving.

### Other changes

- **Mutations skip gene 1** (family mark). Recalculating it from genes 3, 4, 14 and 15 immediately erased 1 in 24 mutations while still incrementing EvoTree.
- **A moving cell sends its message once.** Moving ahead of the scan previously caused a second delivery to neighbors at the destination.
- **Admin Performance card** below Global Info after signing in at `/admin`. The first graph stacks milliseconds per iteration by reset, life, movement, diffusion, statistics, zoom events, handing the world to the renderer, lock wait and other work. Its title shows the latest milliseconds and iterations per second. The second graph shows render time for all views and the share of iterations drawn. It keeps 369 points sampled every 50 iterations across world restarts. Data comes from admin-only `GET /api/perf`.
- **Life phase time fell by a quarter** (28 to 21 ms for 65,000 cells). Sensors that inspect only the cell or local substances no longer receive world arrays. Numba's atomic reference counting on array arguments had made sensors consume 40% of this phase. The same seed produces the same world.

## [0.3.2] — 2026-09-30

### World initialization

- **Starting cells randomize every gene except temperature.** Genes 8–11 (all-time modules and decisions) and 16–24 (memory, movement, communication and sensors) previously took zeros from the DNA constructor and needed mutations to evolve. Cells can now use all of them from the first iteration. Each of four sensors has a 1/2 chance of being empty because sensors cost energy, averaging two per cell.
- **More starting cells.** One in five spots is occupied on average, up from one in seven.
- **The DNA constructor (Start random bio off) copies all genes 1–24.** It copied only 1–21 before, leaving sensors 2–4 (genes 22–24) empty.

### Lifespan

- **Narrowed the lifespan gap by metabolism (gene 3).** Slower cells live shorter lives and faster cells live longer than before. Extra Lifetime (`BIOLifeAdd`) still adds to each value.

  | Metabolism | ×0.5 | ×0.75 | ×1 | ×1.5 | ×2 | ×2.5 |
  |---|---|---|---|---|---|---|
  | Before | 64 | 32 | 16 | 8 | 4 | 2 |
  | After | 40 | 24 | 16 | 12 | 8 | 4 |

  Module 43 still adds 100 at ×0.5 and 20 at ×0.75.

- **All-time modules 1–20 (Extra Lifetime) give twice as much.** Module N adds 2N lifespan for the same N energy per iteration. It used to give N and saw little use.

### Module balance

- **Movement discounts apply once.** Removing the double subtraction halves all discounts. At the default `BIOMoveEn` of 30, move costs are now as follows.
  - All-time 46–50 cost 29…25 (previously 28…20).
  - Child 11 costs 25 (previously 20), child 12 costs 20 (previously 10), child 13 costs 27 (previously 24).
  - Child 16 saves 3 per related neighbor (previously 6).

  Moving still requires 10 energy above the price.

- **Child movement modules 11 and 12 cost less.** Module 11 costs 1 energy per iteration instead of 2 and 12 costs 2 instead of 3. They now beat all-time 46–50 on upkeep. Child 11 gives a discount of 5 for 1 energy, while all-time 50 costs 4 for the same discount.
- **Poisonous cells (adult 68) poison attackers.** Previously this covered only the predator and parasite food types and parasite module 57.
  - Eating or killing the cell (predators, small predators, scavengers 55 and 56, killer 35) costs 2 health per unit of its mass.
  - Biting it (parasites, module 57, vampire 48) costs 3 health.

  Viral reproduction and prion 46 are unaffected. Module 68 still protects against poisons 19, 20 and 58 and guard 71, which leave the cell alone.

### New module

- **Child 17 enables hibernation.** With no food this iteration, health stays at least 1 for 5 energy. Hibernation stops once age exceeds lifespan. It cannot prevent outright removal by predators, scavengers, killers, module 58, a decision to die (gene 12) or division. A sleeping cell at 1 health is easy prey for scavengers 55 and 56 and small predators, and cannot move because movement requires more than 1 health.

There are now 18 child module values (0–17), making each slightly less likely in mutations.

### Other changes

- **Substance diffusion is five times faster.** Each spot gathers contributions from neighbors. The interior runs without branches in `float32`. Diffusing all three substances takes 2.6 ms, down from 13 ms, cutting about 10 ms per iteration. Relative differences stay within 5 × 10⁻⁷ over 1,000 steps. Total substance and balance are preserved, though small differences accumulate and change the course of a world with the same seed.

## [0.3.1] — 2026-09-29

### Module balance

- **Rebalanced mass upkeep for all-time modules 54–58** to favor different mass ranges. Per-iteration costs are now as follows.
  - **54** costs `0.8 × mass` (previously `1 + 0.8 × mass`), plus 1 from mass 12.
  - **55** costs `1 + 0.6 × mass` (previously `2 + …`), rising to `2 + 0.6 × mass` from mass 10.
  - **56** costs `2 + 0.4 × mass` (previously `3 + …`), rising to `3 + 0.4 × mass` from mass 8.
  - **57** stays at `4 + 0.2 × mass`.
  - **58** gets cheaper with mass. It costs 12 up to mass 10, 8 at 11–20 and 6 above 20. Previously it always cost 8.

  Module 54 wins up to mass 5, 56 at 6, and 55–57 are nearly tied at 7–9. Module 57 wins at 10–17 and ties 58 at 18–20. Module 58 wins from 21. Module 54 never costs more than having no module. Module 58 costs more than no module below mass 12 but heavy cells pay only 6. Young cells with child 14 still pay 1.

- **Collective modules 37, 38, 39 and 42 now count relatives.** Clusters include living neighbors with the same `DNA[1]` family mark, regardless of modules. Killer 35 uses this mark to spare relatives and modules 32, 33, 63 and 64 use it to help them. Previously clusters included any neighbor with a collective module (37, 38, 39, 42, 63 or 64), even from another family. Now unrelated collective cells give no benefit, while relatives without collective modules help. Sensors 197–199 (Collective Biology around) still count neighbors with collective modules to stay distinct from 194–196 (Friendly Biology around).

### New modules for cooperation and defense

The new collective modules count related neighbors by `DNA[1]`, like 37, 38, 39 and 42, and have no upkeep cost.

- **Child 15, collective defense**, reduces shock by 2 per related neighbor, up to 8.
- **Child 16, collective movement**, saves 6 energy per related neighbor. Moving requires an open spot, so at most three relatives can help, saving 18 for a move costing 12 instead of 30.
- **Adult 69, solitary reproduction**, halves energy required for birth when alone (125 instead of 250 by default). It complements solitary module 36, which gives energy while alone.
- **Adult 70, collective defense**, reduces shock by 2 per related neighbor, up to 8.
- **Adult 71, collective guard**, bites an unrelated neighbor each iteration when relatives are present. The victim loses 1 health per relative around the guard. With one relative, the guard deals 1 damage and takes 3 shock. Each additional relative reduces shock by 1, so three relatives mean 3 damage for 1 shock. Poison defenses (child 1, adult 3 and 68) grant immunity. As with poisons and the killer, the preferred direction comes first. Choosing a relative cancels the bite.
- **All-time 64, cuckoo**, costs 2 energy per iteration. Every cell sees the carrier as kin regardless of family. Its `DNA[1]` stays unchanged and it still recognizes only its own family and other cuckoos as relatives. Other cells treat it as follows.
  - Killer 35, vampire 48, scavengers 55 and 56, parasite module 57 and guard 71 spare it.
  - Modules 32, 33, 63 and 64 in other families help it.
  - It counts toward other families' collective clusters and sensors 194–196 (Friendly Biology around).

  Food-type predators and parasites, poisons 19 and 20 and viruses ignore kinship, so cuckoo offers no protection against them. The price is provisional.

There are now 17 child values (0–16), 72 adult values (0–71) and 65 all-time values (0–64). Each becomes slightly less likely in mutations. Sensors 197–199 (Collective Biology around) also recognize modules 70 and 71.

### Interface

- **Full-screen zoom** keeps only the zoom, top bar and status bar. Toggle it with Fullscreen in the top bar, ⛶ in the zoom window or F. Esc restores the normal view.
  - **The page opens in full-screen zoom on the LifeGenes lettering** made of cells, like the enlarged logo in Delphi. Resizing keeps the center fixed.
  - The mouse wheel switches between 24, 32, 48 and 64 px cells, anchoring the cell under the pointer. The view fits up to 6,000 cells (`ZOOM_MAX_CELLS`). Very large screens may show larger cells than requested.
  - Right-click to center the cell under the pointer.
- **Drag to pan** in either zoom mode. A click still selects a cell.
- The server now accepts zoom width in columns (`zoom {cols}`) as well as rows. Uvicorn's permessage-deflate compresses zoom packets roughly fivefold. A 107 × 56 window drops from 136 KB to about 24 KB.
- **Zoom events no longer flash in unison.** Births, blows, infections, deaths and red dots used to start together when a picture arrived, making the entire view blink several times a second at high refresh rates.
  - Each cell's event has a random delay of up to half the frame interval, with the upper bound clamped to 250–700 ms.
  - Red dots or death coincide with the attacker's strike. Dying cells appear alive until the fatal moment.
  - Events last at least about 0.6 seconds. At higher frame rates they continue across frames without restarting.
  - Red attack dots, turquoise infected membranes and message glows fade in and out. Continued hits or messages extend the effect. Each cell relocates its dots independently about once a second, previously every frame.
  - Message glows pulse about once every 3 seconds, down from about seven times a second. Hit flashes and death rings after kills are dimmer and less red.
- **Cell appearance in zoom** changed in several ways.
  - Frequent birth trails are paler and more transparent.
  - Curved translucent red-gray cracks replace straight black lines for partial health.
  - Modules drift slowly inside idle cells. They stay fixed while moving and gradually resume drifting after a stop.
  - Adult module mandibles and spikes grew from 0.7 to 0.9 times the size of food-type weapons.
- **Weapons appear beneath the front of the membrane.**
  - Large food-type weapons include paired red mandibles for predators and small predators and a single red spike for parasites.
  - Smaller adult weapons sit on the side of their module. Killer 35 has mandibles, parasite 57 and energy vampire 48 a red spike, poisons 19 and 20 and guard 71 a green spike, and scavengers 55 and 56 three small spikes.

  Weapons rotate with the cell and dim as energy falls.
- **Attack animation.** A stationary attacker turns to the target and strikes with the weapon it used. Mandibles open wide and snap shut. Spikes shoot out and retract. A food attack takes priority when both food and module attacks occur between frames. The server reports the weapon in `kind` (predator or parasite feeding, poison, killer, scavenger or parasite module).
- Added weapon and attack examples to `/v2-lab.html`.

### World

- **First world parameters** changed.
  - **`Sun_Down` is 0** (previously 4). Light falls linearly from 10 at the top to 0 at the bottom, with seasons adding ±2. In the dark season the bottom fifth receives no light, so CO → O plants cannot feed there.
  - **`BIOVirusVictimLifeDec` is 2** (previously 3). Converted cells lose 2 health instead of 3, making new viruses healthier and slightly more likely to spread.

  Random restarts still draw `Sun_Down` from 0–7 and take `BIOVirusVictimLifeDec` from Settings.

### Other changes

- Moved the mass share table for 54–57 from the world parameter `EnvP.ConstDNA13` (a Delphi name unrelated to gene 13) to `MASS_UPKEEP_SHARE` in `constants.py`.

## [0.3.0] — 2026-09-28

### Module balance

- **Weakened aggressive adult modules 19, 20 and 35.** Evolution favored these most often because poison was free and also protected its carrier.
  - **19 (energy poison)** has a 1 in 2 chance of draining `ModEnergy × 4` energy (16 by default) from a neighbor without damaging health. Previously it took `ModEnergy × 3` and 1 health.
  - **20 (strong poison)** fires with probability 1/2 instead of every iteration. The neighbor loses 3 health and no energy. The attacker takes +3 shock. Previously it cost +2 shock to drain `ModEnergy × 6` energy and 2 health.
  - Each poison protects only against itself. Previously either granted immunity to both.
  - **35 (killer)** fires with probability 1/2 at an income above 20 energy per iteration (previously 26). Shock starts at 2 and increases by 1 per 2 mass of the victim (previously always 2), making large targets risky.
- **All-time modules 1–20** (+1…+20 maximum age) cost 1 energy per extra unit of lifespan per iteration, down from 2. Module N costs N instead of 2N. Previously almost no cells used them.
- **All-time module 58 (free mass upkeep)** costs 8 energy per iteration, up from 5. Previously it beat 54–57 at every mass above 5. Now going without a module is cheaper up to mass 8 and 57 is better up to 20, leaving 58 for heavy cells.
- **New child module 14 reduces mass upkeep until maturity.** The module itself is free. Young cells of any mass pay 1 energy per iteration for upkeep, overriding the usual price of all-time modules 54–58. This saves 10–55 energy during youth at default settings (up to 77 with 58), more in worlds with high `BIOMatureEn`. Mass 1 cells already pay 1, and cells without adult modules mature immediately, so they gain little or nothing. There are now 15 child values (0–14), making each slightly less likely in mutations.

### Interface

- **The footer stays visible while scrolling.** It now carries the badges for season, substance flow, no viruses, gravity, no predators and errors (red), plus Run/Pause, view names after clicks, hints and errors. The world picture stays unobstructed. Long messages end in an ellipsis with the full text in a tooltip.
- **Current Cell shows a close-up** between the environment and cell readings. It updates with the panel and uses the zoom rendering for the body, membrane, modules, eyes, chemicals and light. The server includes `cell.view` (the cell and its eight neighbors in zoom format).
- **Tabbed windows keep their size.** Current Cell → Details and Settings use the largest tab's dimensions and scroll if space runs out.
- **Sunlight in zoom backgrounds.** The chemical background gains up to 30% white at light 12 or higher. At 0 it shows only chemicals. The zoom packet header includes `sun`, one value per row.
- **Smooth zoom animation.** Movement fills the interval between pictures (Frame interval or longer if simulation is slower). Both ends ease gently, with little slowdown for continuous moves. Turns, births, attacks, infections and deaths take bounded fractions of that time. An early frame continues movement from the drawn position without jumping.

### Other changes

- **LifeGenes became independent of the Delphi original** on 2026-09-28. This descendant of LifeUltraLite now has its own rules, logic and balance. Code and tests no longer read Delphi sources. Removed the `pascal_consts.py` table generator, tests comparing `constants.py` and Settings with Delphi, and Delphi control names in the settings schema. `constants.py` is now regular code. The port specifications, plans and `docs/delphi-bugs.md` remain as archives.
- The cell window now uses the simulation's energy costs for mass (including module 58 and child 14), all-time 45 and 46–50 and child 1 and 2. It previously showed Delphi prices.

## [0.2.0] — 2026-09-27

### Module balance changes from Delphi

- **Child modules 1 and 2** (predator and poison defense, virus defense) cost 1 energy per mass per iteration instead of a flat 10. Small cells pay very little and cells above mass 10 pay more than before.
- **Adult module 24** absorbs 6 shock per iteration, down from 25.
- **Adult module 25** yields 12 energy per unit of its own mass consumed (`BIOEX div 3 + ModEnergy`), down from 16. Module 65 (the same, only when hungry) still yields 16.
- **All-time modules 42–44** absorb 2, 4 and 6 shock, up from 1, 2 and 3. Costs remain 2, 4 and 6 energy per iteration.
- **All-time module 45** absorbs half the shock for 8 energy per iteration, down from 12.
- **All-time modules 46–50** (movement discounts) cost 1 less energy per iteration. Module 46 is free (a move costs 28 instead of 30). Modules 47–50 cost 1–4 instead of 2–5.

### World

- **Harsher first world than Delphi.** `Temp_Down` is 10 (previously 20), `Sun_Down` 4 (previously 6), seasons enabled (previously off), `SeasonTemp` and `SeasonSun` 2 (previously 1), and `SeasonIts` 2,000 (previously 1,000). The bottom is colder and darker. Temperature and light vary with the seasons. Changed on 2026-09-26 and recorded in this release.

### Interface

- Added the port version beside the logo and in About, and started this changelog.
- **DNA statistics** (`/dna.html`, Help → DNA statistics) shows how living cells use each gene for balance analysis.
  - Each gene value shows population share, mean energy, mass, age and adult share.
  - Counts group genes 8 and 9, 14 and 15, and sensors 21–24 by carrier. A cell with the same module in both slots counts once.
  - Genes 16–19 split into 4-bit halves, decision genes 10 and 11 show individual bits, and gene 1 shows the largest families.
  - Added food and life stage filters (young or adult), sorting and a table for each chart.
  - Data is a snapshot at page load or on Refresh (`/api/dna-stats`), with no automatic updates.

### Other changes

- The `test_life.py` scenario fixture keeps Delphi's mild environment (no seasons, a warm and bright bottom) to isolate cell behavior from world settings.
- Updated gene descriptions in the cell window to match the new module values.

## [0.1.0] — 2026-09-26

First port of Delphi LifeGenes 1.01 Beta. It includes a Python/Numba simulation, Settings, Global Info and graphs, and a multi-client web interface with a separate zoom window and v2 cells. See `spec.md` and `spec2.md` for the tasks, `docs/PLAN.md` and `docs/PLAN2.md` for the stages, and `docs/delphi-bugs.md` for Delphi fixes and intentional differences.
