// d311be6f1cbc37a3bac86e23f65a24f240d2ef4b
/**
 * Pure NPC schedules for the living Lane (Pack 1).
 *
 * Three-free on purpose: hours and places in, decisions out, so the whole
 * schedule is unit-testable without a renderer. The 3D layer
 * (laneNpcs.ts) only walks figures toward the place this module names.
 * Friendship levels and "remembers what you wore" arrive with Pack 3;
 * these neighbours deliberately carry no relationship state yet.
 */

export const LANE_PLACES = {
  studio: {
    x: 1.9,
    z: -24,
    label: 'Studio 12'
  },
  cafe: {
    x: 6.9,
    z: -12,
    label: 'the Lane café'
  },
  laneNorth: {
    x: -4.6,
    z: -18,
    label: 'the north Lane'
  },
  laneMid: {
    x: 4.6,
    z: -6,
    label: 'mid-Lane'
  },
  laneSouth: {
    x: -4.6,
    z: 0,
    label: 'by your front door'
  },
  eastHome: {
    x: 6.9,
    z: 1,
    label: 'the east house'
  },
  westHome: {
    x: -6.9,
    z: -8,
    label: 'the west house'
  },
  // Inside the Lane Boutique (west lot), just past the counter greeting point.
  boutique: {
    x: -9.8,
    z: -1.4,
    label: 'the Lane Boutique',
    door: {
      x: -8.0,
      z: -2
    }
  },
  // Inside Café Mara (east lot), among the tables.
  cafeTables: {
    x: 11.4,
    z: -12.4,
    label: 'Café Mara’s tables',
    door: {
      x: 8.2,
      z: -12
    }
  },
  // Weekend market stalls by Theo’s north-Lane planters.
  market: {
    x: -6.8,
    z: -19.8,
    label: 'the north-Lane market stalls'
  }
};

/** One worn piece for a neighbour figure (Pack 2: dressed, not bare rigs). */

const piece = (slot, kind, color, name) => ({
  slot,
  kind,
  color,
  name
});
const seg = (from, to, place, activity) => ({
  from,
  to,
  place,
  activity
});
export const LANE_NPCS = [{
  id: 'ines',
  name: 'Ines',
  role: 'Studio 12 keeper',
  primary: 0x8d3f3a,
  secondary: 0xd8b98a,
  avatarType: 'human',
  outfit: [piece('dress', 'dress', '#8D3F3A', 'Burgundy wrap dress'), piece('shoes', 'shoes', '#2A2320', 'Dark loafers'), piece('bag', 'bag', '#D8B98A', 'Champagne tote')],
  schedule: [seg(0, 9, 'eastHome', 'at home, asleep'), seg(9, 18, 'studio', 'welcoming visitors at Studio 12'), seg(18, 21, 'cafe', 'having tea at the café'), seg(21, 24, 'eastHome', 'at home, asleep')],
  bondNotes: {
    mara: 'Mara keeps my studio mornings fuelled — she leaves a cup by the door before I’ve even unlocked.',
    petra: 'Petra at the boutique borrows my display rail every launch week. I pretend to mind.',
    suki: 'Suki shoots my Studio 12 launches. Her eye is the reason my windows look half as good as they do.'
  },
  lines: {
    morning: 'Studio 12 opens at nine. Come down the Lane and say hello.',
    day: 'Warm neutrals, smart casual — that is the brief for a first impression.',
    evening: 'The Lane looks its best at dusk. Mind the lamps.',
    night: 'Studio hours are over, but the Lane never quite sleeps.'
  }
}, {
  id: 'mara',
  name: 'Mara',
  role: 'Café keeper',
  primary: 0x3f6b56,
  secondary: 0xf1e6d4,
  avatarType: 'human',
  outfit: [piece('top', 'top', '#3F6B56', 'Sage café smock'), piece('bottom', 'bottom', '#5A3E2B', 'Espresso trousers'), piece('shoes', 'shoes', '#8B5E3C', 'Tan work shoes')],
  schedule: [seg(0, 7, 'westHome', 'at home, asleep'), seg(7, 15, 'cafe', 'running the café counter'), seg(15, 20, 'laneMid', 'doing the afternoon errands'), seg(20, 24, 'westHome', 'at home, asleep')],
  bondNotes: {
    ines: 'Ines orders tea by the potful for Studio 12 crits. I keep a pot with her name on it.',
    omar: 'Omar’s market honey is the only sweetener I’ll put in the house blend — don’t tell him I said so.',
    jun: 'Jun writes at my corner table and pays in perfect posture and poems I’m not allowed to read aloud.'
  },
  lines: {
    morning: 'First pot is on. You can smell it from the north end.',
    day: 'Everyone on this Lane has an outfit they wear for coffee. I notice.',
    evening: 'Errands done — nearly. The Lane keeps me honest.',
    night: 'Shutters down. See you at the counter in the morning.'
  }
}, {
  id: 'theo',
  name: 'Theo',
  role: 'Florist neighbour',
  primary: 0x4a6b8a,
  secondary: 0xa8c686,
  avatarType: 'elf',
  outfit: [piece('top', 'top', '#4A6B8A', 'Slate-blue florist shirt'), piece('bottom', 'bottom', '#2E3B33', 'Deep-green trousers'), piece('shoes', 'shoes', '#4A3428', 'Brown boots'), piece('accessory', 'accessory', '#A8C686', 'Leaf-green scarf')],
  schedule: [seg(0, 8, 'westHome', 'at home, asleep'), seg(8, 12, 'laneNorth', 'tending the planters'), seg(12, 17, 'laneMid', 'arranging flowers mid-Lane'), seg(17, 22, 'studio', 'teaching the evening class at Studio 12'), seg(22, 24, 'westHome', 'at home, asleep')],
  bondNotes: {
    suki: 'Suki photographs my planters every spring. Half the Lane thinks the winters are mine alone.',
    omar: 'Omar trades me seedlings for market-morning coffee. Fairest deal on the Lane.',
    ines: 'Ines lets me teach the evening class at Studio 12 — my students bring the bravest colour stories.'
  },
  lines: {
    morning: 'Planters first, opinions second. That is the order of the Lane.',
    day: 'Colour harmony starts with what grows, honestly.',
    evening: 'Evening class at Studio 12 — bring something you are unsure about.',
    night: 'The planters sleep. So should I.'
  }
}, {
  id: 'jun',
  name: 'Jun',
  role: 'Early runner',
  primary: 0x23202a,
  secondary: 0xc9a24a,
  avatarType: 'human',
  outfit: [piece('top', 'top', '#23202A', 'Black running tee'), piece('bottom', 'bottom', '#6B6F78', 'Grey running shorts'), piece('shoes', 'shoes', '#F1E6D4', 'Pale trainers')],
  schedule: [seg(0, 6, 'westHome', 'at home, asleep'), seg(6, 8, 'laneNorth', 'on the dawn run'), seg(8, 18, 'eastHome', 'working from home'), seg(18, 20, 'laneSouth', 'on the evening jog'), seg(20, 24, 'westHome', 'at home, asleep')],
  bondNotes: {
    mara: 'Mara’s corner table is my second office. She pretends not to notice the laptop.',
    otto: 'Otto walks his night round past my window. On good nights we time each other’s loops.'
  },
  lines: {
    morning: 'Six o\'clock run beats every alarm I own.',
    day: 'Working from home, watching the Lane go by. Best office.',
    evening: 'One more loop before dinner. The light is worth it.',
    night: 'Early bed, early run. That is the whole system.'
  }
}, {
  id: 'suki',
  name: 'Suki',
  role: 'Student stylist',
  primary: 0xe08aa8,
  secondary: 0x6c5ce7,
  avatarType: 'cat',
  outfit: [piece('top', 'top', '#E08AA8', 'Rose knit top'), piece('bottom', 'skirt', '#6C5CE7', 'Violet skirt'), piece('shoes', 'shoes', '#F4E8E0', 'Cream flats')],
  schedule: [seg(0, 8, 'eastHome', 'at home, asleep'), seg(8, 13, 'laneMid', 'walking to class'), seg(13, 18, 'cafe', 'studying at the café'), seg(18, 22, 'studio', 'at Studio 12 for the evening critique'), seg(22, 24, 'eastHome', 'at home, asleep')],
  weekend: [seg(0, 9, 'eastHome', 'at home, asleep'), seg(9, 15, 'market', 'sketching the market stalls for class'), seg(15, 20, 'cafeTables', 'marking sketches over hot chocolate'), seg(20, 24, 'eastHome', 'at home, asleep')],
  bondNotes: {
    theo: 'Theo lets me shoot his planters at dawn. The light there is unfairly good.',
    bea: 'Bea and I critique each other’s outfits every Friday. She is merciless and usually right.',
    ines: 'Ines runs the critique I live for. Bring the brave look, she says. I do.'
  },
  lines: {
    morning: 'Walk with me mid-Lane — I will talk your ears off about hemlines.',
    day: 'The café corner table is my second studio, unofficially.',
    evening: 'Critique night. Bring the look you almost wore and defend it.',
    night: 'Notes down, lights low. Tomorrow we look again.'
  }
}, {
  id: 'petra',
  name: 'Petra',
  role: 'Lane Boutique shopkeeper',
  primary: 0x6e2b35,
  secondary: 0xe9dcc6,
  avatarType: 'human',
  outfit: [piece('dress', 'dress', '#6E2B35', 'Burgundy boutique dress'), piece('shoes', 'shoes', '#2A2320', 'Black heeled boots'), piece('accessory', 'accessory', '#D8B98A', 'Gold pendant')],
  schedule: [seg(0, 9, 'eastHome', 'at home, asleep'), seg(9, 18, 'boutique', 'running the Lane Boutique floor'), seg(18, 21, 'cafe', 'debriefing over tea at the café'), seg(21, 24, 'eastHome', 'at home, asleep')],
  weekend: [seg(0, 10, 'eastHome', 'at home, asleep'), seg(10, 16, 'boutique', 'Saturday rail — new-season fittings'), seg(16, 21, 'cafeTables', 'people-watching from the café tables'), seg(21, 24, 'eastHome', 'at home, asleep')],
  bondNotes: {
    ines: 'Ines launches her season at my boutique window. We argue happily about everything except the colour burgundy.',
    bea: 'Bea tries on half the rail every Saturday. She buys the brave things and makes the right call.',
    mara: 'Mara sends me her overflow of gift-buyers with a wink. The Lane looks after its own.'
  },
  lines: {
    morning: 'Rails dressed, lights up. The boutique opens at nine — come and be tempted.',
    day: 'Try the brave silhouette. The fitting room forgives everything.',
    evening: 'Floor swept, till counted. Tea at Mara’s, then home.',
    night: 'The boutique sleeps behind glass. I dream in new-season colours.'
  }
}, {
  id: 'omar',
  name: 'Omar',
  role: 'Market vendor & delivery rider',
  primary: 0xa9522f,
  secondary: 0xf1e6d4,
  avatarType: 'human',
  outfit: [piece('top', 'top', '#A9522F', 'Rust market jacket'), piece('bottom', 'bottom', '#3B332A', 'Work trousers'), piece('shoes', 'shoes', '#F1E6D4', 'Canvas sneakers'), piece('bag', 'bag', '#8B5E3C', 'Delivery satchel')],
  schedule: [seg(0, 7, 'westHome', 'at home, asleep'), seg(7, 13, 'market', 'stalling at the north-Lane market'), seg(13, 17, 'laneMid', 'delivering parcels mid-Lane'), seg(17, 21, 'cafe', 'coffee and the market ledger at the café'), seg(21, 24, 'westHome', 'at home, asleep')],
  weekend: [seg(0, 8, 'westHome', 'at home, asleep'), seg(8, 18, 'market', 'market day — every stall on the Lane is his cousin'), seg(18, 22, 'laneSouth', 'walking the evening rounds'), seg(22, 24, 'westHome', 'at home, asleep')],
  bondNotes: {
    theo: 'Theo grows half my stall. His planters get the sunny end and the credit.',
    mara: 'Mara’s coffee runs my market mornings. I pay in honey and gossip — both fairly priced.',
    otto: 'Otto checks my stall locks on his night round. The Lane is safer for his lantern.'
  },
  lines: {
    morning: 'Stall up by seven, honey out, kettle on. The market finds its own crowd.',
    day: 'Parcels to mid-Lane, then back. Speed is a kindness.',
    evening: 'Ledger balanced over coffee. Mara pretends not to listen to my prices.',
    night: 'Satchel hung up. Even the Lane’s busiest cousin sleeps eventually.'
  }
}, {
  id: 'bea',
  name: 'Bea',
  role: 'Jewellery apprentice & boutique regular',
  primary: 0x35604a,
  secondary: 0xd8b98a,
  avatarType: 'elf',
  outfit: [piece('top', 'top', '#35604A', 'Deep-green apprentice smock'), piece('bottom', 'skirt', '#5B4C63', 'Plum skirt'), piece('shoes', 'shoes', '#2A2320', 'Black flats'), piece('necklace', 'accessory', '#D8B98A', 'Practice gold necklace')],
  schedule: [seg(0, 8, 'eastHome', 'at home, asleep'), seg(8, 12, 'cafeTables', 'bench experiments over breakfast at the café'), seg(12, 17, 'boutique', 'browsing the boutique rails for inspiration'), seg(17, 20, 'laneSouth', 'evening walk by the front doors'), seg(20, 24, 'eastHome', 'at home, asleep')],
  weekend: [seg(0, 10, 'eastHome', 'at home, asleep'), seg(10, 15, 'boutique', 'Saturday fitting marathon with Petra'), seg(15, 20, 'market', 'hunting vintage silver at the market stalls'), seg(20, 24, 'eastHome', 'at home, asleep')],
  bondNotes: {
    petra: 'Petra lets me raid the returns rail for “study”. My bench is full of her cast-offs and gratitude.',
    suki: 'Suki critiques my outfits every Friday — merciless, precise, and annoyingly right about hemlines.',
    mara: 'Mara’s corner table is my second bench. She checks my clasps like a master jeweller.'
  },
  lines: {
    morning: 'Bench first, breakfast second. A clasp that survives morning tea survives anything.',
    day: 'The boutique rails are a mood board you can wear. I take notes with my hands.',
    evening: 'One walk down the Lane and the day’s design resolves itself. Usually.',
    night: 'Tools down, necklace on its stand. Tomorrow I file something braver.'
  }
}, {
  id: 'otto',
  name: 'Otto',
  role: 'Night watch of the Lane',
  primary: 0x23202a,
  secondary: 0x8a939e,
  avatarType: 'human',
  outfit: [piece('outer', 'outer', '#23202A', 'Night-watch coat'), piece('top', 'top', '#3B3F4A', 'Grey watch sweater'), piece('bottom', 'bottom', '#2E2E35', 'Dark trousers'), piece('shoes', 'shoes', '#2A2320', 'Quiet-soled shoes')],
  schedule: [seg(0, 6, 'laneNorth', 'on the night round, north Lane'), seg(6, 9, 'laneSouth', 'finishing the round by the front doors'), seg(9, 17, 'eastHome', 'asleep behind drawn curtains'), seg(17, 21, 'cafe', 'evening coffee, off duty'), seg(21, 24, 'laneMid', 'starting the night round')],
  weekend: [seg(0, 6, 'laneNorth', 'on the night round, north Lane'), seg(6, 10, 'laneSouth', 'finishing the round by the front doors'), seg(10, 18, 'westHome', 'weekend sleep, blinds down'), seg(18, 22, 'cafeTables', 'weekend coffee among the market crowd'), seg(22, 24, 'laneMid', 'starting the night round')],
  bondNotes: {
    jun: 'Jun runs his dawn loop as I finish mine. We nod like two clocks agreeing.',
    omar: 'I check Omar’s stall locks last on the round. His kettle is always left warm for me.'
  },
  lines: {
    morning: 'Round done. Locks checked, lamps counted, Lane dreaming. Now I sleep.',
    day: 'Curtains drawn, watch asleep. The Lane looks after itself till dusk.',
    evening: 'Off duty, one coffee, no lantern. Ordinary hours feel luxurious.',
    night: 'Lantern lit. North Lane first — Omar’s locks, Theo’s planters, then home.'
  }
}, {
  id: 'rhea',
  name: 'Rhea',
  role: 'Studio 12 tutor & maker',
  primary: 0x4a6b8a,
  secondary: 0xf4dfb8,
  avatarType: 'human',
  outfit: [piece('top', 'top', '#4A6B8A', 'Slate-blue tutor shirt'), piece('bottom', 'bottom', '#F1E6D4', 'Cream trousers'), piece('shoes', 'shoes', '#8B5E3C', 'Tan boots'), piece('bag', 'bag', '#6E2B35', 'Pattern-book tote')],
  schedule: [seg(0, 8, 'eastHome', 'at home, asleep'), seg(8, 12, 'market', 'morning sketching at the market stalls'), seg(12, 18, 'studio', 'teaching at Studio 12'), seg(18, 21, 'laneSouth', 'evening walk, marking patterns in her head'), seg(21, 24, 'eastHome', 'at home, asleep')],
  weekend: [seg(0, 9, 'eastHome', 'at home, asleep'), seg(9, 14, 'studio', 'Saturday open-studio class'), seg(14, 19, 'market', 'market sketching club'), seg(19, 24, 'eastHome', 'at home, asleep')],
  bondNotes: {
    ines: 'Ines keeps Studio 12 like a lighthouse. I teach in her light gladly.',
    theo: 'Theo’s planters are my colour theory final exam. I set it every spring.',
    suki: 'Suki photographs my students’ best work. Her portraits make the bold ones braver.'
  },
  lines: {
    morning: 'Sketch first, opinions second — Theo said it, I stole it, we both benefit.',
    day: 'Studio 12, brushes out. Bring the look you almost wore; we start there.',
    evening: 'Marking patterns on the walk home. The Lane is my notebook.',
    night: 'Books shut. Tomorrow the brave looks come back for revision.'
  }
}, {
  id: 'lumi',
  name: 'Lumi',
  role: 'Lane gardener',
  primary: 0x7a9b6d,
  secondary: 0xc9a86a,
  avatarType: 'elf',
  outfit: [piece('top', 'top', '#7A9B6D', 'Moss-green gardening smock'), piece('bottom', 'bottom', '#6B5B45', 'Canvas work trousers'), piece('shoes', 'shoes', '#4A3B2A', 'Mud boots'), piece('bag', 'bag', '#C9A86A', 'Herb basket')],
  schedule: [seg(0, 6, 'westHome', 'at home, asleep'), seg(6, 12, 'market', 'watering the north-Lane planters'), seg(12, 17, 'laneSouth', 'tending the gardens by the front doors'), seg(17, 20, 'cafeTables', 'herbal tea among the quiet corners'), seg(20, 24, 'westHome', 'at home, asleep')],
  weekend: [seg(0, 8, 'westHome', 'at home, asleep'), seg(8, 18, 'market', 'Saturday seedlings at the market stalls'), seg(18, 21, 'laneSouth', 'evening bench by the planters'), seg(21, 24, 'westHome', 'at home, asleep')],
  bondNotes: {
    orin: 'Orin reads by my planters on rainy days and never steps on a shoot. A true friend.',
    mia: 'Mia brings me fabric offcuts for tie-backs. Her scraps become my garden ribbons.',
    noor: 'Noor’s counter herbs come straight from my pots. She pays in pastries.'
  },
  lines: {
    morning: 'Water first, then opinions. The planters have waited all night.',
    day: 'Theo’s sunny end is thriving. Mine is catching up by Friday.',
    evening: 'Quiet corners and warm tea after the stalls close. My favourite hour.',
    night: 'Pots covered, seedlings tucked in. The garden dreams in green.'
  }
}, {
  id: 'orin',
  name: 'Orin',
  role: 'Reader & record collector',
  primary: 0x8a8378,
  secondary: 0xe8e2d5,
  avatarType: 'human',
  outfit: [piece('outer', 'outer', '#8A8378', 'Taupe reading coat'), piece('top', 'top', '#E8E2D5', 'Cream roll-neck'), piece('bottom', 'bottom', '#4A4640', 'Charcoal trousers'), piece('shoes', 'shoes', '#2A2320', 'Soft leather shoes')],
  schedule: [seg(0, 8, 'eastHome', 'at home, asleep'), seg(8, 12, 'cafeTables', 'reading at the café tables'), seg(12, 16, 'laneMid', 'walking off chapter breaks mid-Lane'), seg(16, 20, 'studio', 'browsing art books at Studio 12'), seg(20, 24, 'eastHome', 'at home, asleep')],
  weekend: [seg(0, 9, 'eastHome', 'at home, asleep'), seg(9, 17, 'cafeTables', 'a whole rainy-day read at the café'), seg(17, 20, 'laneMid', 'vinyl errands, late light'), seg(20, 24, 'eastHome', 'at home, asleep')],
  bondNotes: {
    lumi: 'Lumi’s planters are my reading room in summer. She tolerates my mug rings.',
    mia: 'Mia borrows my art books and returns them with sketches in the margins. Fair trade.',
    juno: 'Juno saves me the art-section arrivals. She notices what I notice first.'
  },
  lines: {
    morning: 'Corner table, strong tea, one chapter before the Lane wakes up properly.',
    day: 'Rain on the awning and a good spy novel — the café is my library annex.',
    evening: 'Studio windows, late light, a book I shouldn’t have started at eight.',
    night: 'One more page. Then sleep, and the Lane keeps the story warm.'
  }
}, {
  id: 'mia',
  name: 'Mia',
  role: 'Maker & small-batch designer',
  primary: 0xd96c4a,
  secondary: 0x35486b,
  avatarType: 'human',
  outfit: [piece('top', 'top', '#D96C4A', 'Terracotta maker top'), piece('bottom', 'bottom', '#35486B', 'Indigo work trousers'), piece('shoes', 'shoes', '#2A2320', 'Black flats'), piece('accessory', 'accessory', '#E9C46A', 'Brass pin cluster')],
  schedule: [seg(0, 9, 'westHome', 'at home, asleep'), seg(9, 15, 'studio', 'making samples at Studio 12'), seg(15, 19, 'market', 'selling small-batch pieces at the stalls'), seg(19, 21, 'cafe', 'sketching over Mara’s counter'), seg(21, 24, 'westHome', 'at home, asleep')],
  weekend: [seg(0, 10, 'westHome', 'at home, asleep'), seg(10, 18, 'market', 'market day — every new piece on the rail'), seg(18, 21, 'studio', 'finishing Saturday’s orders'), seg(21, 24, 'westHome', 'at home, asleep')],
  bondNotes: {
    juno: 'Juno trades materials with me more often than stories — and both fairly.',
    sora: 'Sora models my new pieces when I finish them. She makes canvas look couture.',
    lumi: 'Lumi turns my fabric offcuts into garden ribbons. Nothing wasted, nothing dull.'
  },
  lines: {
    morning: 'Studio table cleared, samples pinned. Today we make the brave version.',
    day: 'Small batch, big colour. If it survives the market rail, it ships.',
    evening: 'Sketchbook out at Mara’s. Tomorrow’s palette is arguing with itself.',
    night: 'Pins in the cushion, lights out. The mannequin keeps watch.'
  }
}, {
  id: 'sora',
  name: 'Sora',
  role: 'Boutique assistant',
  primary: 0xd94f70,
  secondary: 0x2e2a4a,
  avatarType: 'elf',
  outfit: [piece('top', 'top', '#D94F70', 'Rose boutique blouse'), piece('bottom', 'skirt', '#2E2A4A', 'Plum A-line skirt'), piece('shoes', 'shoes', '#F1E6D4', 'Cream heeled sandals'), piece('bag', 'bag', '#E9C46A', 'Mustard handbag')],
  schedule: [seg(0, 9, 'eastHome', 'at home, asleep'), seg(9, 18, 'boutique', 'assisting on the Lane Boutique floor'), seg(18, 20, 'market', 'checking new arrivals at the stalls'), seg(20, 24, 'eastHome', 'at home, asleep')],
  weekend: [seg(0, 10, 'eastHome', 'at home, asleep'), seg(10, 17, 'boutique', 'Saturday fittings and fresh rails'), seg(17, 20, 'cafeTables', 'people-watching with the weekend crowd'), seg(20, 24, 'eastHome', 'at home, asleep')],
  bondNotes: {
    juno: 'Juno runs the shop and keeps us all in order — windows, rails, and my lunch breaks.',
    noor: 'Noor knows the exact hour the lunch rush ends. Strategy, not gossip. Mostly.',
    petra: 'Petra trusts me with the Saturday rail. I intend to keep earning that.'
  },
  lines: {
    morning: 'Rails steamed, sandals on. The boutique floor is my runway by nine.',
    day: 'That silhouette? Brave is the house style. Try it.',
    evening: 'New arrivals checked, till sung for. The market still owes me a scarf.',
    night: 'Heels off, feet up. Tomorrow the window gets treated better.'
  }
}, {
  id: 'noor',
  name: 'Noor',
  role: 'Café barista',
  primary: 0x8b5e3c,
  secondary: 0xc97b4a,
  avatarType: 'human',
  outfit: [piece('top', 'top', '#8B5E3C', 'Copper barista apron top'), piece('bottom', 'bottom', '#3B332A', 'Dark café trousers'), piece('shoes', 'shoes', '#F1E6D4', 'Canvas work shoes'), piece('accessory', 'accessory', '#C97B4A', 'Copper cuff')],
  schedule: [seg(0, 10, 'westHome', 'at home, asleep'), seg(10, 18, 'cafe', 'on the café counter for the afternoon rush'), seg(18, 21, 'cafeTables', 'off-shift tea in the quiet corner'), seg(21, 24, 'westHome', 'at home, asleep')],
  weekend: [seg(0, 11, 'westHome', 'at home, asleep'), seg(11, 19, 'cafe', 'weekend counter, market crowd coffee'), seg(19, 22, 'cafeTables', 'rainy-afternoon pastries, off shift'), seg(22, 24, 'westHome', 'at home, asleep')],
  bondNotes: {
    lumi: 'Lumi grows the herbs I use behind the counter. Fresh beats everything.',
    theo: 'Theo orders the same thing every visit. I have it ready before he sits.',
    sora: 'Sora knows the exact hour the lunch rush ends — she times her breaks around mine.'
  },
  lines: {
    morning: 'Quiet corner by eleven, tray ready. The rush can bring its weather.',
    day: 'Coffee-house tones and a steady hand — the rush is a kind of music.',
    evening: 'Off shift, same corner. Best seat in the café is the one you pay for last.',
    night: 'Counter wiped, herbs watered by memory. Tomorrow, same warmth.'
  }
}, {
  id: 'juno',
  name: 'Juno',
  role: 'Shop keeper & window stylist',
  primary: 0x2e2a4a,
  secondary: 0xc9a24a,
  avatarType: 'human',
  outfit: [piece('outer', 'outer', '#2E2A4A', 'Sharp plum shop coat'), piece('top', 'top', '#F1E6D4', 'Ivory window-stylist shirt'), piece('bottom', 'bottom', '#23202A', 'Black tailored trousers'), piece('shoes', 'shoes', '#2A2320', 'Polished loafers'), piece('accessory', 'accessory', '#C9A24A', 'Gold window key')],
  schedule: [seg(0, 7, 'eastHome', 'at home, asleep'), seg(7, 13, 'boutique', 'opening the boutique, dressing the windows'), seg(13, 17, 'laneNorth', 'visiting collectors up the north Lane'), seg(17, 20, 'cafe', 'pricing notes over evening coffee'), seg(20, 24, 'eastHome', 'at home, asleep')],
  weekend: [seg(0, 8, 'eastHome', 'at home, asleep'), seg(8, 14, 'boutique', 'Saturday windows and collectors’ morning'), seg(14, 19, 'market', 'sourcing pieces at the market stalls'), seg(19, 24, 'eastHome', 'at home, asleep')],
  bondNotes: {
    mia: 'Mia is my favourite local maker. Her rails sell before the windows do.',
    sora: 'Sora is my best shop assistant — she runs the floor like she owns the lease.',
    orin: 'Orin notices every window change first. I dress them for critics like him.'
  },
  lines: {
    morning: 'Windows first. Seven a.m. light is the honest critic.',
    day: 'Displays, pricing, collectors — order is a kind of hospitality.',
    evening: 'Ledger and espresso. Mara pretends not to read over my shoulder.',
    night: 'Shutters down, key safe. The Lane’s shops dream in order.'
  }
}];
const normaliseHour = hour => {
  if (!Number.isFinite(hour)) return 0;
  return (hour % 24 + 24) % 24;
};
export function npcById(id) {
  return LANE_NPCS.find(npc => npc.id === id);
}

/** Lane weekends (Priority 5): day index 5, 6, 12, 13, … of each 7-day cycle. */
export function isWeekendDay(dayIndex) {
  if (!Number.isFinite(dayIndex)) return false;
  const day = Math.floor(dayIndex) % 7;
  return day >= 5;
}

/** The schedule segment covering a world hour (0..24), honouring the
 * weekend table when a day index is supplied and the neighbour has one. */
export function segmentAt(npc, hour, dayIndex) {
  const h = normaliseHour(hour);
  const table = dayIndex !== undefined && isWeekendDay(dayIndex) && npc.weekend ? npc.weekend : npc.schedule;
  const found = table.find(segment => h >= segment.from && h < segment.to);
  // A complete schedule always matches; fall back to the first segment
  // rather than crashing the render loop on malformed data.
  return found !== null && found !== void 0 ? found : table[0];
}
export function placeAt(npc, hour, dayIndex) {
  return LANE_PLACES[segmentAt(npc, hour, dayIndex).place];
}

/**
 * Door-aware pedestrian steering (Priority 5): where should a walker at
 * `pos` head next on the way to `place`? Interior places (inside the
 * boutique/café, |x| beyond the shopfront line) are entered via their
 * street-side door; leaving an interior to a street place exits via that
 * building's door. Pure geometry — the 3D layer just walks the returned
 * point, so shopfront walls are never crossed.
 */

const INTERIOR_DOORS = [{
  door: {
    x: -8.0,
    z: -2
  },
  contains: p => p.x < -8.5 && p.z > -6.8 && p.z < 2.8
},
// west boutique
{
  door: {
    x: 8.2,
    z: -12
  },
  contains: p => p.x > 8.5 && p.z > -16.2 && p.z < -7.8
} // east café
];
export function waypointFor(place, pos) {
  if (place.door) {
    const inside = place.x < 0 ? pos.x < -8.5 : pos.x > 8.5;
    const doorDistance = Math.hypot(pos.x - place.door.x, pos.z - place.door.z);
    if (!inside && doorDistance > 0.7) return place.door;
    return place;
  }
  // Heading for the street from inside a building: exit via its door first.
  for (const {
    door,
    contains
  } of INTERIOR_DOORS) {
    if (contains(pos) && Math.hypot(pos.x - door.x, pos.z - door.z) > 0.7) return door;
  }
  return place;
}

/** Relationship note `npc` has about `otherId`, if any (Priority 5). */
export function bondLineAt(npc, otherId) {
  var _npc$bondNotes$otherI, _npc$bondNotes;
  return (_npc$bondNotes$otherI = (_npc$bondNotes = npc.bondNotes) === null || _npc$bondNotes === void 0 ? void 0 : _npc$bondNotes[otherId]) !== null && _npc$bondNotes$otherI !== void 0 ? _npc$bondNotes$otherI : null;
}

/** Neighbour line for the hour band: morning 6-12, day 12-18, evening 18-22, night else. */
export function lineAt(npc, hour) {
  const h = normaliseHour(hour);
  if (h >= 6 && h < 12) return npc.lines.morning;
  if (h >= 12 && h < 18) return npc.lines.day;
  if (h >= 18 && h < 22) return npc.lines.evening;
  return npc.lines.night;
}

/** Hour at which this neighbour next changes place (for HUD/debug hints). */
export function nextChangeHour(npc, hour) {
  const h = normaliseHour(hour);
  const segment = segmentAt(npc, h);
  return segment.to >= 24 ? 0 : segment.to;
}
function tableTiles24(table) {
  const sorted = [...table].sort((a, b) => a.from - b.from);
  if (sorted.length === 0) return false;
  let cursor = 0;
  for (const segment of sorted) {
    if (segment.from !== cursor || segment.to <= segment.from) return false;
    if (!(segment.place in LANE_PLACES)) return false;
    cursor = segment.to;
  }
  return cursor === 24;
}

/** True when the weekday (and weekend, if any) segments tile 0..24 cleanly. */
export function scheduleIsComplete(npc) {
  return tableTiles24(npc.schedule) && (!npc.weekend || tableTiles24(npc.weekend));
}
//# sourceMappingURL=data:application/json;charset=utf-8;base64,eyJ2ZXJzaW9uIjozLCJuYW1lcyI6WyJMQU5FX1BMQUNFUyIsInN0dWRpbyIsIngiLCJ6IiwibGFiZWwiLCJjYWZlIiwibGFuZU5vcnRoIiwibGFuZU1pZCIsImxhbmVTb3V0aCIsImVhc3RIb21lIiwid2VzdEhvbWUiLCJib3V0aXF1ZSIsImRvb3IiLCJjYWZlVGFibGVzIiwibWFya2V0IiwicGllY2UiLCJzbG90Iiwia2luZCIsImNvbG9yIiwibmFtZSIsInNlZyIsImZyb20iLCJ0byIsInBsYWNlIiwiYWN0aXZpdHkiLCJMQU5FX05QQ1MiLCJpZCIsInJvbGUiLCJwcmltYXJ5Iiwic2Vjb25kYXJ5IiwiYXZhdGFyVHlwZSIsIm91dGZpdCIsInNjaGVkdWxlIiwiYm9uZE5vdGVzIiwibWFyYSIsInBldHJhIiwic3VraSIsImxpbmVzIiwibW9ybmluZyIsImRheSIsImV2ZW5pbmciLCJuaWdodCIsImluZXMiLCJvbWFyIiwianVuIiwib3R0byIsIndlZWtlbmQiLCJ0aGVvIiwiYmVhIiwib3JpbiIsIm1pYSIsIm5vb3IiLCJsdW1pIiwianVubyIsInNvcmEiLCJub3JtYWxpc2VIb3VyIiwiaG91ciIsIk51bWJlciIsImlzRmluaXRlIiwibnBjQnlJZCIsImZpbmQiLCJucGMiLCJpc1dlZWtlbmREYXkiLCJkYXlJbmRleCIsIk1hdGgiLCJmbG9vciIsInNlZ21lbnRBdCIsImgiLCJ0YWJsZSIsInVuZGVmaW5lZCIsImZvdW5kIiwic2VnbWVudCIsInBsYWNlQXQiLCJJTlRFUklPUl9ET09SUyIsImNvbnRhaW5zIiwicCIsIndheXBvaW50Rm9yIiwicG9zIiwiaW5zaWRlIiwiZG9vckRpc3RhbmNlIiwiaHlwb3QiLCJib25kTGluZUF0Iiwib3RoZXJJZCIsIl9ucGMkYm9uZE5vdGVzJG90aGVySSIsIl9ucGMkYm9uZE5vdGVzIiwibGluZUF0IiwibmV4dENoYW5nZUhvdXIiLCJ0YWJsZVRpbGVzMjQiLCJzb3J0ZWQiLCJzb3J0IiwiYSIsImIiLCJsZW5ndGgiLCJjdXJzb3IiLCJzY2hlZHVsZUlzQ29tcGxldGUiXSwic291cmNlcyI6WyJucGNTY2hlZHVsZS50cyJdLCJzb3VyY2VzQ29udGVudCI6WyIvKipcbiAqIFB1cmUgTlBDIHNjaGVkdWxlcyBmb3IgdGhlIGxpdmluZyBMYW5lIChQYWNrIDEpLlxuICpcbiAqIFRocmVlLWZyZWUgb24gcHVycG9zZTogaG91cnMgYW5kIHBsYWNlcyBpbiwgZGVjaXNpb25zIG91dCwgc28gdGhlIHdob2xlXG4gKiBzY2hlZHVsZSBpcyB1bml0LXRlc3RhYmxlIHdpdGhvdXQgYSByZW5kZXJlci4gVGhlIDNEIGxheWVyXG4gKiAobGFuZU5wY3MudHMpIG9ubHkgd2Fsa3MgZmlndXJlcyB0b3dhcmQgdGhlIHBsYWNlIHRoaXMgbW9kdWxlIG5hbWVzLlxuICogRnJpZW5kc2hpcCBsZXZlbHMgYW5kIFwicmVtZW1iZXJzIHdoYXQgeW91IHdvcmVcIiBhcnJpdmUgd2l0aCBQYWNrIDM7XG4gKiB0aGVzZSBuZWlnaGJvdXJzIGRlbGliZXJhdGVseSBjYXJyeSBubyByZWxhdGlvbnNoaXAgc3RhdGUgeWV0LlxuICovXG5cbmltcG9ydCB0eXBlIHsgR2FybWVudEtpbmQgfSBmcm9tICcuLi8uLi9saWIvZ2FybWVudCdcbmltcG9ydCB0eXBlIHsgQXZhdGFyVHlwZSB9IGZyb20gJy4uL2F2YXRhci90eXBlcydcblxuZXhwb3J0IHR5cGUgUGxhY2VJZCA9XG4gIHwgJ3N0dWRpbycgfCAnY2FmZScgfCAnbGFuZU5vcnRoJyB8ICdsYW5lTWlkJyB8ICdsYW5lU291dGgnIHwgJ2Vhc3RIb21lJyB8ICd3ZXN0SG9tZSdcbiAgfCAnYm91dGlxdWUnIHwgJ2NhZmVUYWJsZXMnIHwgJ21hcmtldCdcblxuZXhwb3J0IGludGVyZmFjZSBMYW5lUGxhY2Uge1xuICB4OiBudW1iZXJcbiAgejogbnVtYmVyXG4gIGxhYmVsOiBzdHJpbmdcbiAgLyoqXG4gICAqIFN0cmVldC1zaWRlIHRocmVzaG9sZCBmb3IgaW50ZXJpb3IgcGxhY2VzIChQcmlvcml0eSA1KTogcGVkZXN0cmlhbnNcbiAgICogcm91dGUgdmlhIHRoZSBkb29yIGluc3RlYWQgb2Ygd2Fsa2luZyB0aHJvdWdoIHNob3Bmcm9udCB3YWxscy5cbiAgICovXG4gIGRvb3I/OiB7IHg6IG51bWJlcjsgejogbnVtYmVyIH1cbn1cblxuZXhwb3J0IGNvbnN0IExBTkVfUExBQ0VTOiBSZWNvcmQ8UGxhY2VJZCwgTGFuZVBsYWNlPiA9IHtcbiAgc3R1ZGlvOiB7IHg6IDEuOSwgejogLTI0LCBsYWJlbDogJ1N0dWRpbyAxMicgfSxcbiAgY2FmZTogeyB4OiA2LjksIHo6IC0xMiwgbGFiZWw6ICd0aGUgTGFuZSBjYWbDqScgfSxcbiAgbGFuZU5vcnRoOiB7IHg6IC00LjYsIHo6IC0xOCwgbGFiZWw6ICd0aGUgbm9ydGggTGFuZScgfSxcbiAgbGFuZU1pZDogeyB4OiA0LjYsIHo6IC02LCBsYWJlbDogJ21pZC1MYW5lJyB9LFxuICBsYW5lU291dGg6IHsgeDogLTQuNiwgejogMCwgbGFiZWw6ICdieSB5b3VyIGZyb250IGRvb3InIH0sXG4gIGVhc3RIb21lOiB7IHg6IDYuOSwgejogMSwgbGFiZWw6ICd0aGUgZWFzdCBob3VzZScgfSxcbiAgd2VzdEhvbWU6IHsgeDogLTYuOSwgejogLTgsIGxhYmVsOiAndGhlIHdlc3QgaG91c2UnIH0sXG4gIC8vIEluc2lkZSB0aGUgTGFuZSBCb3V0aXF1ZSAod2VzdCBsb3QpLCBqdXN0IHBhc3QgdGhlIGNvdW50ZXIgZ3JlZXRpbmcgcG9pbnQuXG4gIGJvdXRpcXVlOiB7IHg6IC05LjgsIHo6IC0xLjQsIGxhYmVsOiAndGhlIExhbmUgQm91dGlxdWUnLCBkb29yOiB7IHg6IC04LjAsIHo6IC0yIH0gfSxcbiAgLy8gSW5zaWRlIENhZsOpIE1hcmEgKGVhc3QgbG90KSwgYW1vbmcgdGhlIHRhYmxlcy5cbiAgY2FmZVRhYmxlczogeyB4OiAxMS40LCB6OiAtMTIuNCwgbGFiZWw6ICdDYWbDqSBNYXJh4oCZcyB0YWJsZXMnLCBkb29yOiB7IHg6IDguMiwgejogLTEyIH0gfSxcbiAgLy8gV2Vla2VuZCBtYXJrZXQgc3RhbGxzIGJ5IFRoZW/igJlzIG5vcnRoLUxhbmUgcGxhbnRlcnMuXG4gIG1hcmtldDogeyB4OiAtNi44LCB6OiAtMTkuOCwgbGFiZWw6ICd0aGUgbm9ydGgtTGFuZSBtYXJrZXQgc3RhbGxzJyB9LFxufVxuXG5leHBvcnQgaW50ZXJmYWNlIFNjaGVkdWxlU2VnbWVudCB7XG4gIGZyb206IG51bWJlclxuICB0bzogbnVtYmVyXG4gIHBsYWNlOiBQbGFjZUlkXG4gIGFjdGl2aXR5OiBzdHJpbmdcbn1cblxuLyoqIE9uZSB3b3JuIHBpZWNlIGZvciBhIG5laWdoYm91ciBmaWd1cmUgKFBhY2sgMjogZHJlc3NlZCwgbm90IGJhcmUgcmlncykuICovXG5leHBvcnQgaW50ZXJmYWNlIE5wY091dGZpdFBpZWNlIHtcbiAgc2xvdDogc3RyaW5nXG4gIGtpbmQ6IEdhcm1lbnRLaW5kXG4gIGNvbG9yOiBzdHJpbmdcbiAgbmFtZTogc3RyaW5nXG59XG5cbmV4cG9ydCBpbnRlcmZhY2UgTGFuZU5wYyB7XG4gIGlkOiBzdHJpbmdcbiAgbmFtZTogc3RyaW5nXG4gIHJvbGU6IHN0cmluZ1xuICBwcmltYXJ5OiBudW1iZXJcbiAgc2Vjb25kYXJ5OiBudW1iZXJcbiAgLyoqIFJpZyBmb3JtIGRyYXduIGJ5IGxpYi9hdmF0YXIuY3JlYXRlQXZhdGFyIChQYWNrIDIgdmFyaWV0eSkuICovXG4gIGF2YXRhclR5cGU6IEF2YXRhclR5cGVcbiAgLyoqIEdhcm1lbnRzIHdvcm4gb24gdGhlIHJpZywgZmVkIHRvIGNyZWF0ZUF2YXRhciBhcyBvdXRmaXQgcGllY2VzLiAqL1xuICBvdXRmaXQ6IE5wY091dGZpdFBpZWNlW11cbiAgc2NoZWR1bGU6IFNjaGVkdWxlU2VnbWVudFtdXG4gIC8qKiBXZWVrZW5kIHJvdXRpbmUgKFByaW9yaXR5IDUpOiB3aGVuIHNldCwgU2F0dXJkYXlzL1N1bmRheXMgKExhbmUgZGF5XG4gICAqIGluZGV4ICUgNyA+PSA1KSBmb2xsb3cgdGhpcyB0YWJsZSBpbnN0ZWFkIG9mIHRoZSB3ZWVrZGF5IG9uZS4gKi9cbiAgd2Vla2VuZD86IFNjaGVkdWxlU2VnbWVudFtdXG4gIC8qKiBSZWxhdGlvbnNoaXAgbm90ZXMga2V5ZWQgYnkgbmVpZ2hib3VyIGlkLCBzdXJmYWNlZCB3aGVuIHRoZSB0d28gYXJlXG4gICAqIHN0YW5kaW5nIHRvZ2V0aGVyIG5lYXIgdGhlIHBsYXllciAoUHJpb3JpdHkgNSkuICovXG4gIGJvbmROb3Rlcz86IFJlY29yZDxzdHJpbmcsIHN0cmluZz5cbiAgbGluZXM6IHsgbW9ybmluZzogc3RyaW5nOyBkYXk6IHN0cmluZzsgZXZlbmluZzogc3RyaW5nOyBuaWdodDogc3RyaW5nIH1cbn1cblxuY29uc3QgcGllY2UgPSAoc2xvdDogc3RyaW5nLCBraW5kOiBHYXJtZW50S2luZCwgY29sb3I6IHN0cmluZywgbmFtZTogc3RyaW5nKTogTnBjT3V0Zml0UGllY2UgPT5cbiAgKHsgc2xvdCwga2luZCwgY29sb3IsIG5hbWUgfSlcblxuY29uc3Qgc2VnID0gKGZyb206IG51bWJlciwgdG86IG51bWJlciwgcGxhY2U6IFBsYWNlSWQsIGFjdGl2aXR5OiBzdHJpbmcpOiBTY2hlZHVsZVNlZ21lbnQgPT5cbiAgKHsgZnJvbSwgdG8sIHBsYWNlLCBhY3Rpdml0eSB9KVxuXG5leHBvcnQgY29uc3QgTEFORV9OUENTOiBMYW5lTnBjW10gPSBbXG4gIHtcbiAgICBpZDogJ2luZXMnLFxuICAgIG5hbWU6ICdJbmVzJyxcbiAgICByb2xlOiAnU3R1ZGlvIDEyIGtlZXBlcicsXG4gICAgcHJpbWFyeTogMHg4ZDNmM2EsXG4gICAgc2Vjb25kYXJ5OiAweGQ4Yjk4YSxcbiAgICBhdmF0YXJUeXBlOiAnaHVtYW4nLFxuICAgIG91dGZpdDogW1xuICAgICAgcGllY2UoJ2RyZXNzJywgJ2RyZXNzJywgJyM4RDNGM0EnLCAnQnVyZ3VuZHkgd3JhcCBkcmVzcycpLFxuICAgICAgcGllY2UoJ3Nob2VzJywgJ3Nob2VzJywgJyMyQTIzMjAnLCAnRGFyayBsb2FmZXJzJyksXG4gICAgICBwaWVjZSgnYmFnJywgJ2JhZycsICcjRDhCOThBJywgJ0NoYW1wYWduZSB0b3RlJyksXG4gICAgXSxcbiAgICBzY2hlZHVsZTogW1xuICAgICAgc2VnKDAsIDksICdlYXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICAgIHNlZyg5LCAxOCwgJ3N0dWRpbycsICd3ZWxjb21pbmcgdmlzaXRvcnMgYXQgU3R1ZGlvIDEyJyksXG4gICAgICBzZWcoMTgsIDIxLCAnY2FmZScsICdoYXZpbmcgdGVhIGF0IHRoZSBjYWbDqScpLFxuICAgICAgc2VnKDIxLCAyNCwgJ2Vhc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgIF0sXG4gICAgYm9uZE5vdGVzOiB7XG4gICAgICBtYXJhOiAnTWFyYSBrZWVwcyBteSBzdHVkaW8gbW9ybmluZ3MgZnVlbGxlZCDigJQgc2hlIGxlYXZlcyBhIGN1cCBieSB0aGUgZG9vciBiZWZvcmUgSeKAmXZlIGV2ZW4gdW5sb2NrZWQuJyxcbiAgICAgIHBldHJhOiAnUGV0cmEgYXQgdGhlIGJvdXRpcXVlIGJvcnJvd3MgbXkgZGlzcGxheSByYWlsIGV2ZXJ5IGxhdW5jaCB3ZWVrLiBJIHByZXRlbmQgdG8gbWluZC4nLFxuICAgICAgc3VraTogJ1N1a2kgc2hvb3RzIG15IFN0dWRpbyAxMiBsYXVuY2hlcy4gSGVyIGV5ZSBpcyB0aGUgcmVhc29uIG15IHdpbmRvd3MgbG9vayBoYWxmIGFzIGdvb2QgYXMgdGhleSBkby4nLFxuICAgIH0sXG4gICAgbGluZXM6IHtcbiAgICAgIG1vcm5pbmc6ICdTdHVkaW8gMTIgb3BlbnMgYXQgbmluZS4gQ29tZSBkb3duIHRoZSBMYW5lIGFuZCBzYXkgaGVsbG8uJyxcbiAgICAgIGRheTogJ1dhcm0gbmV1dHJhbHMsIHNtYXJ0IGNhc3VhbCDigJQgdGhhdCBpcyB0aGUgYnJpZWYgZm9yIGEgZmlyc3QgaW1wcmVzc2lvbi4nLFxuICAgICAgZXZlbmluZzogJ1RoZSBMYW5lIGxvb2tzIGl0cyBiZXN0IGF0IGR1c2suIE1pbmQgdGhlIGxhbXBzLicsXG4gICAgICBuaWdodDogJ1N0dWRpbyBob3VycyBhcmUgb3ZlciwgYnV0IHRoZSBMYW5lIG5ldmVyIHF1aXRlIHNsZWVwcy4nLFxuICAgIH0sXG4gIH0sXG4gIHtcbiAgICBpZDogJ21hcmEnLFxuICAgIG5hbWU6ICdNYXJhJyxcbiAgICByb2xlOiAnQ2Fmw6kga2VlcGVyJyxcbiAgICBwcmltYXJ5OiAweDNmNmI1NixcbiAgICBzZWNvbmRhcnk6IDB4ZjFlNmQ0LFxuICAgIGF2YXRhclR5cGU6ICdodW1hbicsXG4gICAgb3V0Zml0OiBbXG4gICAgICBwaWVjZSgndG9wJywgJ3RvcCcsICcjM0Y2QjU2JywgJ1NhZ2UgY2Fmw6kgc21vY2snKSxcbiAgICAgIHBpZWNlKCdib3R0b20nLCAnYm90dG9tJywgJyM1QTNFMkInLCAnRXNwcmVzc28gdHJvdXNlcnMnKSxcbiAgICAgIHBpZWNlKCdzaG9lcycsICdzaG9lcycsICcjOEI1RTNDJywgJ1RhbiB3b3JrIHNob2VzJyksXG4gICAgXSxcbiAgICBzY2hlZHVsZTogW1xuICAgICAgc2VnKDAsIDcsICd3ZXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICAgIHNlZyg3LCAxNSwgJ2NhZmUnLCAncnVubmluZyB0aGUgY2Fmw6kgY291bnRlcicpLFxuICAgICAgc2VnKDE1LCAyMCwgJ2xhbmVNaWQnLCAnZG9pbmcgdGhlIGFmdGVybm9vbiBlcnJhbmRzJyksXG4gICAgICBzZWcoMjAsIDI0LCAnd2VzdEhvbWUnLCAnYXQgaG9tZSwgYXNsZWVwJyksXG4gICAgXSxcbiAgICBib25kTm90ZXM6IHtcbiAgICAgIGluZXM6ICdJbmVzIG9yZGVycyB0ZWEgYnkgdGhlIHBvdGZ1bCBmb3IgU3R1ZGlvIDEyIGNyaXRzLiBJIGtlZXAgYSBwb3Qgd2l0aCBoZXIgbmFtZSBvbiBpdC4nLFxuICAgICAgb21hcjogJ09tYXLigJlzIG1hcmtldCBob25leSBpcyB0aGUgb25seSBzd2VldGVuZXIgSeKAmWxsIHB1dCBpbiB0aGUgaG91c2UgYmxlbmQg4oCUIGRvbuKAmXQgdGVsbCBoaW0gSSBzYWlkIHNvLicsXG4gICAgICBqdW46ICdKdW4gd3JpdGVzIGF0IG15IGNvcm5lciB0YWJsZSBhbmQgcGF5cyBpbiBwZXJmZWN0IHBvc3R1cmUgYW5kIHBvZW1zIEnigJltIG5vdCBhbGxvd2VkIHRvIHJlYWQgYWxvdWQuJyxcbiAgICB9LFxuICAgIGxpbmVzOiB7XG4gICAgICBtb3JuaW5nOiAnRmlyc3QgcG90IGlzIG9uLiBZb3UgY2FuIHNtZWxsIGl0IGZyb20gdGhlIG5vcnRoIGVuZC4nLFxuICAgICAgZGF5OiAnRXZlcnlvbmUgb24gdGhpcyBMYW5lIGhhcyBhbiBvdXRmaXQgdGhleSB3ZWFyIGZvciBjb2ZmZWUuIEkgbm90aWNlLicsXG4gICAgICBldmVuaW5nOiAnRXJyYW5kcyBkb25lIOKAlCBuZWFybHkuIFRoZSBMYW5lIGtlZXBzIG1lIGhvbmVzdC4nLFxuICAgICAgbmlnaHQ6ICdTaHV0dGVycyBkb3duLiBTZWUgeW91IGF0IHRoZSBjb3VudGVyIGluIHRoZSBtb3JuaW5nLicsXG4gICAgfSxcbiAgfSxcbiAge1xuICAgIGlkOiAndGhlbycsXG4gICAgbmFtZTogJ1RoZW8nLFxuICAgIHJvbGU6ICdGbG9yaXN0IG5laWdoYm91cicsXG4gICAgcHJpbWFyeTogMHg0YTZiOGEsXG4gICAgc2Vjb25kYXJ5OiAweGE4YzY4NixcbiAgICBhdmF0YXJUeXBlOiAnZWxmJyxcbiAgICBvdXRmaXQ6IFtcbiAgICAgIHBpZWNlKCd0b3AnLCAndG9wJywgJyM0QTZCOEEnLCAnU2xhdGUtYmx1ZSBmbG9yaXN0IHNoaXJ0JyksXG4gICAgICBwaWVjZSgnYm90dG9tJywgJ2JvdHRvbScsICcjMkUzQjMzJywgJ0RlZXAtZ3JlZW4gdHJvdXNlcnMnKSxcbiAgICAgIHBpZWNlKCdzaG9lcycsICdzaG9lcycsICcjNEEzNDI4JywgJ0Jyb3duIGJvb3RzJyksXG4gICAgICBwaWVjZSgnYWNjZXNzb3J5JywgJ2FjY2Vzc29yeScsICcjQThDNjg2JywgJ0xlYWYtZ3JlZW4gc2NhcmYnKSxcbiAgICBdLFxuICAgIHNjaGVkdWxlOiBbXG4gICAgICBzZWcoMCwgOCwgJ3dlc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgICAgc2VnKDgsIDEyLCAnbGFuZU5vcnRoJywgJ3RlbmRpbmcgdGhlIHBsYW50ZXJzJyksXG4gICAgICBzZWcoMTIsIDE3LCAnbGFuZU1pZCcsICdhcnJhbmdpbmcgZmxvd2VycyBtaWQtTGFuZScpLFxuICAgICAgc2VnKDE3LCAyMiwgJ3N0dWRpbycsICd0ZWFjaGluZyB0aGUgZXZlbmluZyBjbGFzcyBhdCBTdHVkaW8gMTInKSxcbiAgICAgIHNlZygyMiwgMjQsICd3ZXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICBdLFxuICAgIGJvbmROb3Rlczoge1xuICAgICAgc3VraTogJ1N1a2kgcGhvdG9ncmFwaHMgbXkgcGxhbnRlcnMgZXZlcnkgc3ByaW5nLiBIYWxmIHRoZSBMYW5lIHRoaW5rcyB0aGUgd2ludGVycyBhcmUgbWluZSBhbG9uZS4nLFxuICAgICAgb21hcjogJ09tYXIgdHJhZGVzIG1lIHNlZWRsaW5ncyBmb3IgbWFya2V0LW1vcm5pbmcgY29mZmVlLiBGYWlyZXN0IGRlYWwgb24gdGhlIExhbmUuJyxcbiAgICAgIGluZXM6ICdJbmVzIGxldHMgbWUgdGVhY2ggdGhlIGV2ZW5pbmcgY2xhc3MgYXQgU3R1ZGlvIDEyIOKAlCBteSBzdHVkZW50cyBicmluZyB0aGUgYnJhdmVzdCBjb2xvdXIgc3Rvcmllcy4nLFxuICAgIH0sXG4gICAgbGluZXM6IHtcbiAgICAgIG1vcm5pbmc6ICdQbGFudGVycyBmaXJzdCwgb3BpbmlvbnMgc2Vjb25kLiBUaGF0IGlzIHRoZSBvcmRlciBvZiB0aGUgTGFuZS4nLFxuICAgICAgZGF5OiAnQ29sb3VyIGhhcm1vbnkgc3RhcnRzIHdpdGggd2hhdCBncm93cywgaG9uZXN0bHkuJyxcbiAgICAgIGV2ZW5pbmc6ICdFdmVuaW5nIGNsYXNzIGF0IFN0dWRpbyAxMiDigJQgYnJpbmcgc29tZXRoaW5nIHlvdSBhcmUgdW5zdXJlIGFib3V0LicsXG4gICAgICBuaWdodDogJ1RoZSBwbGFudGVycyBzbGVlcC4gU28gc2hvdWxkIEkuJyxcbiAgICB9LFxuICB9LFxuICB7XG4gICAgaWQ6ICdqdW4nLFxuICAgIG5hbWU6ICdKdW4nLFxuICAgIHJvbGU6ICdFYXJseSBydW5uZXInLFxuICAgIHByaW1hcnk6IDB4MjMyMDJhLFxuICAgIHNlY29uZGFyeTogMHhjOWEyNGEsXG4gICAgYXZhdGFyVHlwZTogJ2h1bWFuJyxcbiAgICBvdXRmaXQ6IFtcbiAgICAgIHBpZWNlKCd0b3AnLCAndG9wJywgJyMyMzIwMkEnLCAnQmxhY2sgcnVubmluZyB0ZWUnKSxcbiAgICAgIHBpZWNlKCdib3R0b20nLCAnYm90dG9tJywgJyM2QjZGNzgnLCAnR3JleSBydW5uaW5nIHNob3J0cycpLFxuICAgICAgcGllY2UoJ3Nob2VzJywgJ3Nob2VzJywgJyNGMUU2RDQnLCAnUGFsZSB0cmFpbmVycycpLFxuICAgIF0sXG4gICAgc2NoZWR1bGU6IFtcbiAgICAgIHNlZygwLCA2LCAnd2VzdEhvbWUnLCAnYXQgaG9tZSwgYXNsZWVwJyksXG4gICAgICBzZWcoNiwgOCwgJ2xhbmVOb3J0aCcsICdvbiB0aGUgZGF3biBydW4nKSxcbiAgICAgIHNlZyg4LCAxOCwgJ2Vhc3RIb21lJywgJ3dvcmtpbmcgZnJvbSBob21lJyksXG4gICAgICBzZWcoMTgsIDIwLCAnbGFuZVNvdXRoJywgJ29uIHRoZSBldmVuaW5nIGpvZycpLFxuICAgICAgc2VnKDIwLCAyNCwgJ3dlc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgIF0sXG4gICAgYm9uZE5vdGVzOiB7XG4gICAgICBtYXJhOiAnTWFyYeKAmXMgY29ybmVyIHRhYmxlIGlzIG15IHNlY29uZCBvZmZpY2UuIFNoZSBwcmV0ZW5kcyBub3QgdG8gbm90aWNlIHRoZSBsYXB0b3AuJyxcbiAgICAgIG90dG86ICdPdHRvIHdhbGtzIGhpcyBuaWdodCByb3VuZCBwYXN0IG15IHdpbmRvdy4gT24gZ29vZCBuaWdodHMgd2UgdGltZSBlYWNoIG90aGVy4oCZcyBsb29wcy4nLFxuICAgIH0sXG4gICAgbGluZXM6IHtcbiAgICAgIG1vcm5pbmc6ICdTaXggb1xcJ2Nsb2NrIHJ1biBiZWF0cyBldmVyeSBhbGFybSBJIG93bi4nLFxuICAgICAgZGF5OiAnV29ya2luZyBmcm9tIGhvbWUsIHdhdGNoaW5nIHRoZSBMYW5lIGdvIGJ5LiBCZXN0IG9mZmljZS4nLFxuICAgICAgZXZlbmluZzogJ09uZSBtb3JlIGxvb3AgYmVmb3JlIGRpbm5lci4gVGhlIGxpZ2h0IGlzIHdvcnRoIGl0LicsXG4gICAgICBuaWdodDogJ0Vhcmx5IGJlZCwgZWFybHkgcnVuLiBUaGF0IGlzIHRoZSB3aG9sZSBzeXN0ZW0uJyxcbiAgICB9LFxuICB9LFxuICB7XG4gICAgaWQ6ICdzdWtpJyxcbiAgICBuYW1lOiAnU3VraScsXG4gICAgcm9sZTogJ1N0dWRlbnQgc3R5bGlzdCcsXG4gICAgcHJpbWFyeTogMHhlMDhhYTgsXG4gICAgc2Vjb25kYXJ5OiAweDZjNWNlNyxcbiAgICBhdmF0YXJUeXBlOiAnY2F0JyxcbiAgICBvdXRmaXQ6IFtcbiAgICAgIHBpZWNlKCd0b3AnLCAndG9wJywgJyNFMDhBQTgnLCAnUm9zZSBrbml0IHRvcCcpLFxuICAgICAgcGllY2UoJ2JvdHRvbScsICdza2lydCcsICcjNkM1Q0U3JywgJ1Zpb2xldCBza2lydCcpLFxuICAgICAgcGllY2UoJ3Nob2VzJywgJ3Nob2VzJywgJyNGNEU4RTAnLCAnQ3JlYW0gZmxhdHMnKSxcbiAgICBdLFxuICAgIHNjaGVkdWxlOiBbXG4gICAgICBzZWcoMCwgOCwgJ2Vhc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgICAgc2VnKDgsIDEzLCAnbGFuZU1pZCcsICd3YWxraW5nIHRvIGNsYXNzJyksXG4gICAgICBzZWcoMTMsIDE4LCAnY2FmZScsICdzdHVkeWluZyBhdCB0aGUgY2Fmw6knKSxcbiAgICAgIHNlZygxOCwgMjIsICdzdHVkaW8nLCAnYXQgU3R1ZGlvIDEyIGZvciB0aGUgZXZlbmluZyBjcml0aXF1ZScpLFxuICAgICAgc2VnKDIyLCAyNCwgJ2Vhc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgIF0sXG4gICAgd2Vla2VuZDogW1xuICAgICAgc2VnKDAsIDksICdlYXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICAgIHNlZyg5LCAxNSwgJ21hcmtldCcsICdza2V0Y2hpbmcgdGhlIG1hcmtldCBzdGFsbHMgZm9yIGNsYXNzJyksXG4gICAgICBzZWcoMTUsIDIwLCAnY2FmZVRhYmxlcycsICdtYXJraW5nIHNrZXRjaGVzIG92ZXIgaG90IGNob2NvbGF0ZScpLFxuICAgICAgc2VnKDIwLCAyNCwgJ2Vhc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgIF0sXG4gICAgYm9uZE5vdGVzOiB7XG4gICAgICB0aGVvOiAnVGhlbyBsZXRzIG1lIHNob290IGhpcyBwbGFudGVycyBhdCBkYXduLiBUaGUgbGlnaHQgdGhlcmUgaXMgdW5mYWlybHkgZ29vZC4nLFxuICAgICAgYmVhOiAnQmVhIGFuZCBJIGNyaXRpcXVlIGVhY2ggb3RoZXLigJlzIG91dGZpdHMgZXZlcnkgRnJpZGF5LiBTaGUgaXMgbWVyY2lsZXNzIGFuZCB1c3VhbGx5IHJpZ2h0LicsXG4gICAgICBpbmVzOiAnSW5lcyBydW5zIHRoZSBjcml0aXF1ZSBJIGxpdmUgZm9yLiBCcmluZyB0aGUgYnJhdmUgbG9vaywgc2hlIHNheXMuIEkgZG8uJyxcbiAgICB9LFxuICAgIGxpbmVzOiB7XG4gICAgICBtb3JuaW5nOiAnV2FsayB3aXRoIG1lIG1pZC1MYW5lIOKAlCBJIHdpbGwgdGFsayB5b3VyIGVhcnMgb2ZmIGFib3V0IGhlbWxpbmVzLicsXG4gICAgICBkYXk6ICdUaGUgY2Fmw6kgY29ybmVyIHRhYmxlIGlzIG15IHNlY29uZCBzdHVkaW8sIHVub2ZmaWNpYWxseS4nLFxuICAgICAgZXZlbmluZzogJ0NyaXRpcXVlIG5pZ2h0LiBCcmluZyB0aGUgbG9vayB5b3UgYWxtb3N0IHdvcmUgYW5kIGRlZmVuZCBpdC4nLFxuICAgICAgbmlnaHQ6ICdOb3RlcyBkb3duLCBsaWdodHMgbG93LiBUb21vcnJvdyB3ZSBsb29rIGFnYWluLicsXG4gICAgfSxcbiAgfSxcbiAge1xuICAgIGlkOiAncGV0cmEnLFxuICAgIG5hbWU6ICdQZXRyYScsXG4gICAgcm9sZTogJ0xhbmUgQm91dGlxdWUgc2hvcGtlZXBlcicsXG4gICAgcHJpbWFyeTogMHg2ZTJiMzUsXG4gICAgc2Vjb25kYXJ5OiAweGU5ZGNjNixcbiAgICBhdmF0YXJUeXBlOiAnaHVtYW4nLFxuICAgIG91dGZpdDogW1xuICAgICAgcGllY2UoJ2RyZXNzJywgJ2RyZXNzJywgJyM2RTJCMzUnLCAnQnVyZ3VuZHkgYm91dGlxdWUgZHJlc3MnKSxcbiAgICAgIHBpZWNlKCdzaG9lcycsICdzaG9lcycsICcjMkEyMzIwJywgJ0JsYWNrIGhlZWxlZCBib290cycpLFxuICAgICAgcGllY2UoJ2FjY2Vzc29yeScsICdhY2Nlc3NvcnknLCAnI0Q4Qjk4QScsICdHb2xkIHBlbmRhbnQnKSxcbiAgICBdLFxuICAgIHNjaGVkdWxlOiBbXG4gICAgICBzZWcoMCwgOSwgJ2Vhc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgICAgc2VnKDksIDE4LCAnYm91dGlxdWUnLCAncnVubmluZyB0aGUgTGFuZSBCb3V0aXF1ZSBmbG9vcicpLFxuICAgICAgc2VnKDE4LCAyMSwgJ2NhZmUnLCAnZGVicmllZmluZyBvdmVyIHRlYSBhdCB0aGUgY2Fmw6knKSxcbiAgICAgIHNlZygyMSwgMjQsICdlYXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICBdLFxuICAgIHdlZWtlbmQ6IFtcbiAgICAgIHNlZygwLCAxMCwgJ2Vhc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgICAgc2VnKDEwLCAxNiwgJ2JvdXRpcXVlJywgJ1NhdHVyZGF5IHJhaWwg4oCUIG5ldy1zZWFzb24gZml0dGluZ3MnKSxcbiAgICAgIHNlZygxNiwgMjEsICdjYWZlVGFibGVzJywgJ3Blb3BsZS13YXRjaGluZyBmcm9tIHRoZSBjYWbDqSB0YWJsZXMnKSxcbiAgICAgIHNlZygyMSwgMjQsICdlYXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICBdLFxuICAgIGJvbmROb3Rlczoge1xuICAgICAgaW5lczogJ0luZXMgbGF1bmNoZXMgaGVyIHNlYXNvbiBhdCBteSBib3V0aXF1ZSB3aW5kb3cuIFdlIGFyZ3VlIGhhcHBpbHkgYWJvdXQgZXZlcnl0aGluZyBleGNlcHQgdGhlIGNvbG91ciBidXJndW5keS4nLFxuICAgICAgYmVhOiAnQmVhIHRyaWVzIG9uIGhhbGYgdGhlIHJhaWwgZXZlcnkgU2F0dXJkYXkuIFNoZSBidXlzIHRoZSBicmF2ZSB0aGluZ3MgYW5kIG1ha2VzIHRoZSByaWdodCBjYWxsLicsXG4gICAgICBtYXJhOiAnTWFyYSBzZW5kcyBtZSBoZXIgb3ZlcmZsb3cgb2YgZ2lmdC1idXllcnMgd2l0aCBhIHdpbmsuIFRoZSBMYW5lIGxvb2tzIGFmdGVyIGl0cyBvd24uJyxcbiAgICB9LFxuICAgIGxpbmVzOiB7XG4gICAgICBtb3JuaW5nOiAnUmFpbHMgZHJlc3NlZCwgbGlnaHRzIHVwLiBUaGUgYm91dGlxdWUgb3BlbnMgYXQgbmluZSDigJQgY29tZSBhbmQgYmUgdGVtcHRlZC4nLFxuICAgICAgZGF5OiAnVHJ5IHRoZSBicmF2ZSBzaWxob3VldHRlLiBUaGUgZml0dGluZyByb29tIGZvcmdpdmVzIGV2ZXJ5dGhpbmcuJyxcbiAgICAgIGV2ZW5pbmc6ICdGbG9vciBzd2VwdCwgdGlsbCBjb3VudGVkLiBUZWEgYXQgTWFyYeKAmXMsIHRoZW4gaG9tZS4nLFxuICAgICAgbmlnaHQ6ICdUaGUgYm91dGlxdWUgc2xlZXBzIGJlaGluZCBnbGFzcy4gSSBkcmVhbSBpbiBuZXctc2Vhc29uIGNvbG91cnMuJyxcbiAgICB9LFxuICB9LFxuICB7XG4gICAgaWQ6ICdvbWFyJyxcbiAgICBuYW1lOiAnT21hcicsXG4gICAgcm9sZTogJ01hcmtldCB2ZW5kb3IgJiBkZWxpdmVyeSByaWRlcicsXG4gICAgcHJpbWFyeTogMHhhOTUyMmYsXG4gICAgc2Vjb25kYXJ5OiAweGYxZTZkNCxcbiAgICBhdmF0YXJUeXBlOiAnaHVtYW4nLFxuICAgIG91dGZpdDogW1xuICAgICAgcGllY2UoJ3RvcCcsICd0b3AnLCAnI0E5NTIyRicsICdSdXN0IG1hcmtldCBqYWNrZXQnKSxcbiAgICAgIHBpZWNlKCdib3R0b20nLCAnYm90dG9tJywgJyMzQjMzMkEnLCAnV29yayB0cm91c2VycycpLFxuICAgICAgcGllY2UoJ3Nob2VzJywgJ3Nob2VzJywgJyNGMUU2RDQnLCAnQ2FudmFzIHNuZWFrZXJzJyksXG4gICAgICBwaWVjZSgnYmFnJywgJ2JhZycsICcjOEI1RTNDJywgJ0RlbGl2ZXJ5IHNhdGNoZWwnKSxcbiAgICBdLFxuICAgIHNjaGVkdWxlOiBbXG4gICAgICBzZWcoMCwgNywgJ3dlc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgICAgc2VnKDcsIDEzLCAnbWFya2V0JywgJ3N0YWxsaW5nIGF0IHRoZSBub3J0aC1MYW5lIG1hcmtldCcpLFxuICAgICAgc2VnKDEzLCAxNywgJ2xhbmVNaWQnLCAnZGVsaXZlcmluZyBwYXJjZWxzIG1pZC1MYW5lJyksXG4gICAgICBzZWcoMTcsIDIxLCAnY2FmZScsICdjb2ZmZWUgYW5kIHRoZSBtYXJrZXQgbGVkZ2VyIGF0IHRoZSBjYWbDqScpLFxuICAgICAgc2VnKDIxLCAyNCwgJ3dlc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgIF0sXG4gICAgd2Vla2VuZDogW1xuICAgICAgc2VnKDAsIDgsICd3ZXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICAgIHNlZyg4LCAxOCwgJ21hcmtldCcsICdtYXJrZXQgZGF5IOKAlCBldmVyeSBzdGFsbCBvbiB0aGUgTGFuZSBpcyBoaXMgY291c2luJyksXG4gICAgICBzZWcoMTgsIDIyLCAnbGFuZVNvdXRoJywgJ3dhbGtpbmcgdGhlIGV2ZW5pbmcgcm91bmRzJyksXG4gICAgICBzZWcoMjIsIDI0LCAnd2VzdEhvbWUnLCAnYXQgaG9tZSwgYXNsZWVwJyksXG4gICAgXSxcbiAgICBib25kTm90ZXM6IHtcbiAgICAgIHRoZW86ICdUaGVvIGdyb3dzIGhhbGYgbXkgc3RhbGwuIEhpcyBwbGFudGVycyBnZXQgdGhlIHN1bm55IGVuZCBhbmQgdGhlIGNyZWRpdC4nLFxuICAgICAgbWFyYTogJ01hcmHigJlzIGNvZmZlZSBydW5zIG15IG1hcmtldCBtb3JuaW5ncy4gSSBwYXkgaW4gaG9uZXkgYW5kIGdvc3NpcCDigJQgYm90aCBmYWlybHkgcHJpY2VkLicsXG4gICAgICBvdHRvOiAnT3R0byBjaGVja3MgbXkgc3RhbGwgbG9ja3Mgb24gaGlzIG5pZ2h0IHJvdW5kLiBUaGUgTGFuZSBpcyBzYWZlciBmb3IgaGlzIGxhbnRlcm4uJyxcbiAgICB9LFxuICAgIGxpbmVzOiB7XG4gICAgICBtb3JuaW5nOiAnU3RhbGwgdXAgYnkgc2V2ZW4sIGhvbmV5IG91dCwga2V0dGxlIG9uLiBUaGUgbWFya2V0IGZpbmRzIGl0cyBvd24gY3Jvd2QuJyxcbiAgICAgIGRheTogJ1BhcmNlbHMgdG8gbWlkLUxhbmUsIHRoZW4gYmFjay4gU3BlZWQgaXMgYSBraW5kbmVzcy4nLFxuICAgICAgZXZlbmluZzogJ0xlZGdlciBiYWxhbmNlZCBvdmVyIGNvZmZlZS4gTWFyYSBwcmV0ZW5kcyBub3QgdG8gbGlzdGVuIHRvIG15IHByaWNlcy4nLFxuICAgICAgbmlnaHQ6ICdTYXRjaGVsIGh1bmcgdXAuIEV2ZW4gdGhlIExhbmXigJlzIGJ1c2llc3QgY291c2luIHNsZWVwcyBldmVudHVhbGx5LicsXG4gICAgfSxcbiAgfSxcbiAge1xuICAgIGlkOiAnYmVhJyxcbiAgICBuYW1lOiAnQmVhJyxcbiAgICByb2xlOiAnSmV3ZWxsZXJ5IGFwcHJlbnRpY2UgJiBib3V0aXF1ZSByZWd1bGFyJyxcbiAgICBwcmltYXJ5OiAweDM1NjA0YSxcbiAgICBzZWNvbmRhcnk6IDB4ZDhiOThhLFxuICAgIGF2YXRhclR5cGU6ICdlbGYnLFxuICAgIG91dGZpdDogW1xuICAgICAgcGllY2UoJ3RvcCcsICd0b3AnLCAnIzM1NjA0QScsICdEZWVwLWdyZWVuIGFwcHJlbnRpY2Ugc21vY2snKSxcbiAgICAgIHBpZWNlKCdib3R0b20nLCAnc2tpcnQnLCAnIzVCNEM2MycsICdQbHVtIHNraXJ0JyksXG4gICAgICBwaWVjZSgnc2hvZXMnLCAnc2hvZXMnLCAnIzJBMjMyMCcsICdCbGFjayBmbGF0cycpLFxuICAgICAgcGllY2UoJ25lY2tsYWNlJywgJ2FjY2Vzc29yeScsICcjRDhCOThBJywgJ1ByYWN0aWNlIGdvbGQgbmVja2xhY2UnKSxcbiAgICBdLFxuICAgIHNjaGVkdWxlOiBbXG4gICAgICBzZWcoMCwgOCwgJ2Vhc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgICAgc2VnKDgsIDEyLCAnY2FmZVRhYmxlcycsICdiZW5jaCBleHBlcmltZW50cyBvdmVyIGJyZWFrZmFzdCBhdCB0aGUgY2Fmw6knKSxcbiAgICAgIHNlZygxMiwgMTcsICdib3V0aXF1ZScsICdicm93c2luZyB0aGUgYm91dGlxdWUgcmFpbHMgZm9yIGluc3BpcmF0aW9uJyksXG4gICAgICBzZWcoMTcsIDIwLCAnbGFuZVNvdXRoJywgJ2V2ZW5pbmcgd2FsayBieSB0aGUgZnJvbnQgZG9vcnMnKSxcbiAgICAgIHNlZygyMCwgMjQsICdlYXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICBdLFxuICAgIHdlZWtlbmQ6IFtcbiAgICAgIHNlZygwLCAxMCwgJ2Vhc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgICAgc2VnKDEwLCAxNSwgJ2JvdXRpcXVlJywgJ1NhdHVyZGF5IGZpdHRpbmcgbWFyYXRob24gd2l0aCBQZXRyYScpLFxuICAgICAgc2VnKDE1LCAyMCwgJ21hcmtldCcsICdodW50aW5nIHZpbnRhZ2Ugc2lsdmVyIGF0IHRoZSBtYXJrZXQgc3RhbGxzJyksXG4gICAgICBzZWcoMjAsIDI0LCAnZWFzdEhvbWUnLCAnYXQgaG9tZSwgYXNsZWVwJyksXG4gICAgXSxcbiAgICBib25kTm90ZXM6IHtcbiAgICAgIHBldHJhOiAnUGV0cmEgbGV0cyBtZSByYWlkIHRoZSByZXR1cm5zIHJhaWwgZm9yIOKAnHN0dWR54oCdLiBNeSBiZW5jaCBpcyBmdWxsIG9mIGhlciBjYXN0LW9mZnMgYW5kIGdyYXRpdHVkZS4nLFxuICAgICAgc3VraTogJ1N1a2kgY3JpdGlxdWVzIG15IG91dGZpdHMgZXZlcnkgRnJpZGF5IOKAlCBtZXJjaWxlc3MsIHByZWNpc2UsIGFuZCBhbm5veWluZ2x5IHJpZ2h0IGFib3V0IGhlbWxpbmVzLicsXG4gICAgICBtYXJhOiAnTWFyYeKAmXMgY29ybmVyIHRhYmxlIGlzIG15IHNlY29uZCBiZW5jaC4gU2hlIGNoZWNrcyBteSBjbGFzcHMgbGlrZSBhIG1hc3RlciBqZXdlbGxlci4nLFxuICAgIH0sXG4gICAgbGluZXM6IHtcbiAgICAgIG1vcm5pbmc6ICdCZW5jaCBmaXJzdCwgYnJlYWtmYXN0IHNlY29uZC4gQSBjbGFzcCB0aGF0IHN1cnZpdmVzIG1vcm5pbmcgdGVhIHN1cnZpdmVzIGFueXRoaW5nLicsXG4gICAgICBkYXk6ICdUaGUgYm91dGlxdWUgcmFpbHMgYXJlIGEgbW9vZCBib2FyZCB5b3UgY2FuIHdlYXIuIEkgdGFrZSBub3RlcyB3aXRoIG15IGhhbmRzLicsXG4gICAgICBldmVuaW5nOiAnT25lIHdhbGsgZG93biB0aGUgTGFuZSBhbmQgdGhlIGRheeKAmXMgZGVzaWduIHJlc29sdmVzIGl0c2VsZi4gVXN1YWxseS4nLFxuICAgICAgbmlnaHQ6ICdUb29scyBkb3duLCBuZWNrbGFjZSBvbiBpdHMgc3RhbmQuIFRvbW9ycm93IEkgZmlsZSBzb21ldGhpbmcgYnJhdmVyLicsXG4gICAgfSxcbiAgfSxcbiAge1xuICAgIGlkOiAnb3R0bycsXG4gICAgbmFtZTogJ090dG8nLFxuICAgIHJvbGU6ICdOaWdodCB3YXRjaCBvZiB0aGUgTGFuZScsXG4gICAgcHJpbWFyeTogMHgyMzIwMmEsXG4gICAgc2Vjb25kYXJ5OiAweDhhOTM5ZSxcbiAgICBhdmF0YXJUeXBlOiAnaHVtYW4nLFxuICAgIG91dGZpdDogW1xuICAgICAgcGllY2UoJ291dGVyJywgJ291dGVyJywgJyMyMzIwMkEnLCAnTmlnaHQtd2F0Y2ggY29hdCcpLFxuICAgICAgcGllY2UoJ3RvcCcsICd0b3AnLCAnIzNCM0Y0QScsICdHcmV5IHdhdGNoIHN3ZWF0ZXInKSxcbiAgICAgIHBpZWNlKCdib3R0b20nLCAnYm90dG9tJywgJyMyRTJFMzUnLCAnRGFyayB0cm91c2VycycpLFxuICAgICAgcGllY2UoJ3Nob2VzJywgJ3Nob2VzJywgJyMyQTIzMjAnLCAnUXVpZXQtc29sZWQgc2hvZXMnKSxcbiAgICBdLFxuICAgIHNjaGVkdWxlOiBbXG4gICAgICBzZWcoMCwgNiwgJ2xhbmVOb3J0aCcsICdvbiB0aGUgbmlnaHQgcm91bmQsIG5vcnRoIExhbmUnKSxcbiAgICAgIHNlZyg2LCA5LCAnbGFuZVNvdXRoJywgJ2ZpbmlzaGluZyB0aGUgcm91bmQgYnkgdGhlIGZyb250IGRvb3JzJyksXG4gICAgICBzZWcoOSwgMTcsICdlYXN0SG9tZScsICdhc2xlZXAgYmVoaW5kIGRyYXduIGN1cnRhaW5zJyksXG4gICAgICBzZWcoMTcsIDIxLCAnY2FmZScsICdldmVuaW5nIGNvZmZlZSwgb2ZmIGR1dHknKSxcbiAgICAgIHNlZygyMSwgMjQsICdsYW5lTWlkJywgJ3N0YXJ0aW5nIHRoZSBuaWdodCByb3VuZCcpLFxuICAgIF0sXG4gICAgd2Vla2VuZDogW1xuICAgICAgc2VnKDAsIDYsICdsYW5lTm9ydGgnLCAnb24gdGhlIG5pZ2h0IHJvdW5kLCBub3J0aCBMYW5lJyksXG4gICAgICBzZWcoNiwgMTAsICdsYW5lU291dGgnLCAnZmluaXNoaW5nIHRoZSByb3VuZCBieSB0aGUgZnJvbnQgZG9vcnMnKSxcbiAgICAgIHNlZygxMCwgMTgsICd3ZXN0SG9tZScsICd3ZWVrZW5kIHNsZWVwLCBibGluZHMgZG93bicpLFxuICAgICAgc2VnKDE4LCAyMiwgJ2NhZmVUYWJsZXMnLCAnd2Vla2VuZCBjb2ZmZWUgYW1vbmcgdGhlIG1hcmtldCBjcm93ZCcpLFxuICAgICAgc2VnKDIyLCAyNCwgJ2xhbmVNaWQnLCAnc3RhcnRpbmcgdGhlIG5pZ2h0IHJvdW5kJyksXG4gICAgXSxcbiAgICBib25kTm90ZXM6IHtcbiAgICAgIGp1bjogJ0p1biBydW5zIGhpcyBkYXduIGxvb3AgYXMgSSBmaW5pc2ggbWluZS4gV2Ugbm9kIGxpa2UgdHdvIGNsb2NrcyBhZ3JlZWluZy4nLFxuICAgICAgb21hcjogJ0kgY2hlY2sgT21hcuKAmXMgc3RhbGwgbG9ja3MgbGFzdCBvbiB0aGUgcm91bmQuIEhpcyBrZXR0bGUgaXMgYWx3YXlzIGxlZnQgd2FybSBmb3IgbWUuJyxcbiAgICB9LFxuICAgIGxpbmVzOiB7XG4gICAgICBtb3JuaW5nOiAnUm91bmQgZG9uZS4gTG9ja3MgY2hlY2tlZCwgbGFtcHMgY291bnRlZCwgTGFuZSBkcmVhbWluZy4gTm93IEkgc2xlZXAuJyxcbiAgICAgIGRheTogJ0N1cnRhaW5zIGRyYXduLCB3YXRjaCBhc2xlZXAuIFRoZSBMYW5lIGxvb2tzIGFmdGVyIGl0c2VsZiB0aWxsIGR1c2suJyxcbiAgICAgIGV2ZW5pbmc6ICdPZmYgZHV0eSwgb25lIGNvZmZlZSwgbm8gbGFudGVybi4gT3JkaW5hcnkgaG91cnMgZmVlbCBsdXh1cmlvdXMuJyxcbiAgICAgIG5pZ2h0OiAnTGFudGVybiBsaXQuIE5vcnRoIExhbmUgZmlyc3Qg4oCUIE9tYXLigJlzIGxvY2tzLCBUaGVv4oCZcyBwbGFudGVycywgdGhlbiBob21lLicsXG4gICAgfSxcbiAgfSxcbiAge1xuICAgIGlkOiAncmhlYScsXG4gICAgbmFtZTogJ1JoZWEnLFxuICAgIHJvbGU6ICdTdHVkaW8gMTIgdHV0b3IgJiBtYWtlcicsXG4gICAgcHJpbWFyeTogMHg0YTZiOGEsXG4gICAgc2Vjb25kYXJ5OiAweGY0ZGZiOCxcbiAgICBhdmF0YXJUeXBlOiAnaHVtYW4nLFxuICAgIG91dGZpdDogW1xuICAgICAgcGllY2UoJ3RvcCcsICd0b3AnLCAnIzRBNkI4QScsICdTbGF0ZS1ibHVlIHR1dG9yIHNoaXJ0JyksXG4gICAgICBwaWVjZSgnYm90dG9tJywgJ2JvdHRvbScsICcjRjFFNkQ0JywgJ0NyZWFtIHRyb3VzZXJzJyksXG4gICAgICBwaWVjZSgnc2hvZXMnLCAnc2hvZXMnLCAnIzhCNUUzQycsICdUYW4gYm9vdHMnKSxcbiAgICAgIHBpZWNlKCdiYWcnLCAnYmFnJywgJyM2RTJCMzUnLCAnUGF0dGVybi1ib29rIHRvdGUnKSxcbiAgICBdLFxuICAgIHNjaGVkdWxlOiBbXG4gICAgICBzZWcoMCwgOCwgJ2Vhc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgICAgc2VnKDgsIDEyLCAnbWFya2V0JywgJ21vcm5pbmcgc2tldGNoaW5nIGF0IHRoZSBtYXJrZXQgc3RhbGxzJyksXG4gICAgICBzZWcoMTIsIDE4LCAnc3R1ZGlvJywgJ3RlYWNoaW5nIGF0IFN0dWRpbyAxMicpLFxuICAgICAgc2VnKDE4LCAyMSwgJ2xhbmVTb3V0aCcsICdldmVuaW5nIHdhbGssIG1hcmtpbmcgcGF0dGVybnMgaW4gaGVyIGhlYWQnKSxcbiAgICAgIHNlZygyMSwgMjQsICdlYXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICBdLFxuICAgIHdlZWtlbmQ6IFtcbiAgICAgIHNlZygwLCA5LCAnZWFzdEhvbWUnLCAnYXQgaG9tZSwgYXNsZWVwJyksXG4gICAgICBzZWcoOSwgMTQsICdzdHVkaW8nLCAnU2F0dXJkYXkgb3Blbi1zdHVkaW8gY2xhc3MnKSxcbiAgICAgIHNlZygxNCwgMTksICdtYXJrZXQnLCAnbWFya2V0IHNrZXRjaGluZyBjbHViJyksXG4gICAgICBzZWcoMTksIDI0LCAnZWFzdEhvbWUnLCAnYXQgaG9tZSwgYXNsZWVwJyksXG4gICAgXSxcbiAgICBib25kTm90ZXM6IHtcbiAgICAgIGluZXM6ICdJbmVzIGtlZXBzIFN0dWRpbyAxMiBsaWtlIGEgbGlnaHRob3VzZS4gSSB0ZWFjaCBpbiBoZXIgbGlnaHQgZ2xhZGx5LicsXG4gICAgICB0aGVvOiAnVGhlb+KAmXMgcGxhbnRlcnMgYXJlIG15IGNvbG91ciB0aGVvcnkgZmluYWwgZXhhbS4gSSBzZXQgaXQgZXZlcnkgc3ByaW5nLicsXG4gICAgICBzdWtpOiAnU3VraSBwaG90b2dyYXBocyBteSBzdHVkZW50c+KAmSBiZXN0IHdvcmsuIEhlciBwb3J0cmFpdHMgbWFrZSB0aGUgYm9sZCBvbmVzIGJyYXZlci4nLFxuICAgIH0sXG4gICAgbGluZXM6IHtcbiAgICAgIG1vcm5pbmc6ICdTa2V0Y2ggZmlyc3QsIG9waW5pb25zIHNlY29uZCDigJQgVGhlbyBzYWlkIGl0LCBJIHN0b2xlIGl0LCB3ZSBib3RoIGJlbmVmaXQuJyxcbiAgICAgIGRheTogJ1N0dWRpbyAxMiwgYnJ1c2hlcyBvdXQuIEJyaW5nIHRoZSBsb29rIHlvdSBhbG1vc3Qgd29yZTsgd2Ugc3RhcnQgdGhlcmUuJyxcbiAgICAgIGV2ZW5pbmc6ICdNYXJraW5nIHBhdHRlcm5zIG9uIHRoZSB3YWxrIGhvbWUuIFRoZSBMYW5lIGlzIG15IG5vdGVib29rLicsXG4gICAgICBuaWdodDogJ0Jvb2tzIHNodXQuIFRvbW9ycm93IHRoZSBicmF2ZSBsb29rcyBjb21lIGJhY2sgZm9yIHJldmlzaW9uLicsXG4gICAgfSxcbiAgfSxcbiAge1xuICAgIGlkOiAnbHVtaScsXG4gICAgbmFtZTogJ0x1bWknLFxuICAgIHJvbGU6ICdMYW5lIGdhcmRlbmVyJyxcbiAgICBwcmltYXJ5OiAweDdhOWI2ZCxcbiAgICBzZWNvbmRhcnk6IDB4YzlhODZhLFxuICAgIGF2YXRhclR5cGU6ICdlbGYnLFxuICAgIG91dGZpdDogW1xuICAgICAgcGllY2UoJ3RvcCcsICd0b3AnLCAnIzdBOUI2RCcsICdNb3NzLWdyZWVuIGdhcmRlbmluZyBzbW9jaycpLFxuICAgICAgcGllY2UoJ2JvdHRvbScsICdib3R0b20nLCAnIzZCNUI0NScsICdDYW52YXMgd29yayB0cm91c2VycycpLFxuICAgICAgcGllY2UoJ3Nob2VzJywgJ3Nob2VzJywgJyM0QTNCMkEnLCAnTXVkIGJvb3RzJyksXG4gICAgICBwaWVjZSgnYmFnJywgJ2JhZycsICcjQzlBODZBJywgJ0hlcmIgYmFza2V0JyksXG4gICAgXSxcbiAgICBzY2hlZHVsZTogW1xuICAgICAgc2VnKDAsIDYsICd3ZXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICAgIHNlZyg2LCAxMiwgJ21hcmtldCcsICd3YXRlcmluZyB0aGUgbm9ydGgtTGFuZSBwbGFudGVycycpLFxuICAgICAgc2VnKDEyLCAxNywgJ2xhbmVTb3V0aCcsICd0ZW5kaW5nIHRoZSBnYXJkZW5zIGJ5IHRoZSBmcm9udCBkb29ycycpLFxuICAgICAgc2VnKDE3LCAyMCwgJ2NhZmVUYWJsZXMnLCAnaGVyYmFsIHRlYSBhbW9uZyB0aGUgcXVpZXQgY29ybmVycycpLFxuICAgICAgc2VnKDIwLCAyNCwgJ3dlc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgIF0sXG4gICAgd2Vla2VuZDogW1xuICAgICAgc2VnKDAsIDgsICd3ZXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICAgIHNlZyg4LCAxOCwgJ21hcmtldCcsICdTYXR1cmRheSBzZWVkbGluZ3MgYXQgdGhlIG1hcmtldCBzdGFsbHMnKSxcbiAgICAgIHNlZygxOCwgMjEsICdsYW5lU291dGgnLCAnZXZlbmluZyBiZW5jaCBieSB0aGUgcGxhbnRlcnMnKSxcbiAgICAgIHNlZygyMSwgMjQsICd3ZXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICBdLFxuICAgIGJvbmROb3Rlczoge1xuICAgICAgb3JpbjogJ09yaW4gcmVhZHMgYnkgbXkgcGxhbnRlcnMgb24gcmFpbnkgZGF5cyBhbmQgbmV2ZXIgc3RlcHMgb24gYSBzaG9vdC4gQSB0cnVlIGZyaWVuZC4nLFxuICAgICAgbWlhOiAnTWlhIGJyaW5ncyBtZSBmYWJyaWMgb2ZmY3V0cyBmb3IgdGllLWJhY2tzLiBIZXIgc2NyYXBzIGJlY29tZSBteSBnYXJkZW4gcmliYm9ucy4nLFxuICAgICAgbm9vcjogJ05vb3LigJlzIGNvdW50ZXIgaGVyYnMgY29tZSBzdHJhaWdodCBmcm9tIG15IHBvdHMuIFNoZSBwYXlzIGluIHBhc3RyaWVzLicsXG4gICAgfSxcbiAgICBsaW5lczoge1xuICAgICAgbW9ybmluZzogJ1dhdGVyIGZpcnN0LCB0aGVuIG9waW5pb25zLiBUaGUgcGxhbnRlcnMgaGF2ZSB3YWl0ZWQgYWxsIG5pZ2h0LicsXG4gICAgICBkYXk6ICdUaGVv4oCZcyBzdW5ueSBlbmQgaXMgdGhyaXZpbmcuIE1pbmUgaXMgY2F0Y2hpbmcgdXAgYnkgRnJpZGF5LicsXG4gICAgICBldmVuaW5nOiAnUXVpZXQgY29ybmVycyBhbmQgd2FybSB0ZWEgYWZ0ZXIgdGhlIHN0YWxscyBjbG9zZS4gTXkgZmF2b3VyaXRlIGhvdXIuJyxcbiAgICAgIG5pZ2h0OiAnUG90cyBjb3ZlcmVkLCBzZWVkbGluZ3MgdHVja2VkIGluLiBUaGUgZ2FyZGVuIGRyZWFtcyBpbiBncmVlbi4nLFxuICAgIH0sXG4gIH0sXG4gIHtcbiAgICBpZDogJ29yaW4nLFxuICAgIG5hbWU6ICdPcmluJyxcbiAgICByb2xlOiAnUmVhZGVyICYgcmVjb3JkIGNvbGxlY3RvcicsXG4gICAgcHJpbWFyeTogMHg4YTgzNzgsXG4gICAgc2Vjb25kYXJ5OiAweGU4ZTJkNSxcbiAgICBhdmF0YXJUeXBlOiAnaHVtYW4nLFxuICAgIG91dGZpdDogW1xuICAgICAgcGllY2UoJ291dGVyJywgJ291dGVyJywgJyM4QTgzNzgnLCAnVGF1cGUgcmVhZGluZyBjb2F0JyksXG4gICAgICBwaWVjZSgndG9wJywgJ3RvcCcsICcjRThFMkQ1JywgJ0NyZWFtIHJvbGwtbmVjaycpLFxuICAgICAgcGllY2UoJ2JvdHRvbScsICdib3R0b20nLCAnIzRBNDY0MCcsICdDaGFyY29hbCB0cm91c2VycycpLFxuICAgICAgcGllY2UoJ3Nob2VzJywgJ3Nob2VzJywgJyMyQTIzMjAnLCAnU29mdCBsZWF0aGVyIHNob2VzJyksXG4gICAgXSxcbiAgICBzY2hlZHVsZTogW1xuICAgICAgc2VnKDAsIDgsICdlYXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICAgIHNlZyg4LCAxMiwgJ2NhZmVUYWJsZXMnLCAncmVhZGluZyBhdCB0aGUgY2Fmw6kgdGFibGVzJyksXG4gICAgICBzZWcoMTIsIDE2LCAnbGFuZU1pZCcsICd3YWxraW5nIG9mZiBjaGFwdGVyIGJyZWFrcyBtaWQtTGFuZScpLFxuICAgICAgc2VnKDE2LCAyMCwgJ3N0dWRpbycsICdicm93c2luZyBhcnQgYm9va3MgYXQgU3R1ZGlvIDEyJyksXG4gICAgICBzZWcoMjAsIDI0LCAnZWFzdEhvbWUnLCAnYXQgaG9tZSwgYXNsZWVwJyksXG4gICAgXSxcbiAgICB3ZWVrZW5kOiBbXG4gICAgICBzZWcoMCwgOSwgJ2Vhc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgICAgc2VnKDksIDE3LCAnY2FmZVRhYmxlcycsICdhIHdob2xlIHJhaW55LWRheSByZWFkIGF0IHRoZSBjYWbDqScpLFxuICAgICAgc2VnKDE3LCAyMCwgJ2xhbmVNaWQnLCAndmlueWwgZXJyYW5kcywgbGF0ZSBsaWdodCcpLFxuICAgICAgc2VnKDIwLCAyNCwgJ2Vhc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgIF0sXG4gICAgYm9uZE5vdGVzOiB7XG4gICAgICBsdW1pOiAnTHVtaeKAmXMgcGxhbnRlcnMgYXJlIG15IHJlYWRpbmcgcm9vbSBpbiBzdW1tZXIuIFNoZSB0b2xlcmF0ZXMgbXkgbXVnIHJpbmdzLicsXG4gICAgICBtaWE6ICdNaWEgYm9ycm93cyBteSBhcnQgYm9va3MgYW5kIHJldHVybnMgdGhlbSB3aXRoIHNrZXRjaGVzIGluIHRoZSBtYXJnaW5zLiBGYWlyIHRyYWRlLicsXG4gICAgICBqdW5vOiAnSnVubyBzYXZlcyBtZSB0aGUgYXJ0LXNlY3Rpb24gYXJyaXZhbHMuIFNoZSBub3RpY2VzIHdoYXQgSSBub3RpY2UgZmlyc3QuJyxcbiAgICB9LFxuICAgIGxpbmVzOiB7XG4gICAgICBtb3JuaW5nOiAnQ29ybmVyIHRhYmxlLCBzdHJvbmcgdGVhLCBvbmUgY2hhcHRlciBiZWZvcmUgdGhlIExhbmUgd2FrZXMgdXAgcHJvcGVybHkuJyxcbiAgICAgIGRheTogJ1JhaW4gb24gdGhlIGF3bmluZyBhbmQgYSBnb29kIHNweSBub3ZlbCDigJQgdGhlIGNhZsOpIGlzIG15IGxpYnJhcnkgYW5uZXguJyxcbiAgICAgIGV2ZW5pbmc6ICdTdHVkaW8gd2luZG93cywgbGF0ZSBsaWdodCwgYSBib29rIEkgc2hvdWxkbuKAmXQgaGF2ZSBzdGFydGVkIGF0IGVpZ2h0LicsXG4gICAgICBuaWdodDogJ09uZSBtb3JlIHBhZ2UuIFRoZW4gc2xlZXAsIGFuZCB0aGUgTGFuZSBrZWVwcyB0aGUgc3Rvcnkgd2FybS4nLFxuICAgIH0sXG4gIH0sXG4gIHtcbiAgICBpZDogJ21pYScsXG4gICAgbmFtZTogJ01pYScsXG4gICAgcm9sZTogJ01ha2VyICYgc21hbGwtYmF0Y2ggZGVzaWduZXInLFxuICAgIHByaW1hcnk6IDB4ZDk2YzRhLFxuICAgIHNlY29uZGFyeTogMHgzNTQ4NmIsXG4gICAgYXZhdGFyVHlwZTogJ2h1bWFuJyxcbiAgICBvdXRmaXQ6IFtcbiAgICAgIHBpZWNlKCd0b3AnLCAndG9wJywgJyNEOTZDNEEnLCAnVGVycmFjb3R0YSBtYWtlciB0b3AnKSxcbiAgICAgIHBpZWNlKCdib3R0b20nLCAnYm90dG9tJywgJyMzNTQ4NkInLCAnSW5kaWdvIHdvcmsgdHJvdXNlcnMnKSxcbiAgICAgIHBpZWNlKCdzaG9lcycsICdzaG9lcycsICcjMkEyMzIwJywgJ0JsYWNrIGZsYXRzJyksXG4gICAgICBwaWVjZSgnYWNjZXNzb3J5JywgJ2FjY2Vzc29yeScsICcjRTlDNDZBJywgJ0JyYXNzIHBpbiBjbHVzdGVyJyksXG4gICAgXSxcbiAgICBzY2hlZHVsZTogW1xuICAgICAgc2VnKDAsIDksICd3ZXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICAgIHNlZyg5LCAxNSwgJ3N0dWRpbycsICdtYWtpbmcgc2FtcGxlcyBhdCBTdHVkaW8gMTInKSxcbiAgICAgIHNlZygxNSwgMTksICdtYXJrZXQnLCAnc2VsbGluZyBzbWFsbC1iYXRjaCBwaWVjZXMgYXQgdGhlIHN0YWxscycpLFxuICAgICAgc2VnKDE5LCAyMSwgJ2NhZmUnLCAnc2tldGNoaW5nIG92ZXIgTWFyYeKAmXMgY291bnRlcicpLFxuICAgICAgc2VnKDIxLCAyNCwgJ3dlc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgIF0sXG4gICAgd2Vla2VuZDogW1xuICAgICAgc2VnKDAsIDEwLCAnd2VzdEhvbWUnLCAnYXQgaG9tZSwgYXNsZWVwJyksXG4gICAgICBzZWcoMTAsIDE4LCAnbWFya2V0JywgJ21hcmtldCBkYXkg4oCUIGV2ZXJ5IG5ldyBwaWVjZSBvbiB0aGUgcmFpbCcpLFxuICAgICAgc2VnKDE4LCAyMSwgJ3N0dWRpbycsICdmaW5pc2hpbmcgU2F0dXJkYXnigJlzIG9yZGVycycpLFxuICAgICAgc2VnKDIxLCAyNCwgJ3dlc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgIF0sXG4gICAgYm9uZE5vdGVzOiB7XG4gICAgICBqdW5vOiAnSnVubyB0cmFkZXMgbWF0ZXJpYWxzIHdpdGggbWUgbW9yZSBvZnRlbiB0aGFuIHN0b3JpZXMg4oCUIGFuZCBib3RoIGZhaXJseS4nLFxuICAgICAgc29yYTogJ1NvcmEgbW9kZWxzIG15IG5ldyBwaWVjZXMgd2hlbiBJIGZpbmlzaCB0aGVtLiBTaGUgbWFrZXMgY2FudmFzIGxvb2sgY291dHVyZS4nLFxuICAgICAgbHVtaTogJ0x1bWkgdHVybnMgbXkgZmFicmljIG9mZmN1dHMgaW50byBnYXJkZW4gcmliYm9ucy4gTm90aGluZyB3YXN0ZWQsIG5vdGhpbmcgZHVsbC4nLFxuICAgIH0sXG4gICAgbGluZXM6IHtcbiAgICAgIG1vcm5pbmc6ICdTdHVkaW8gdGFibGUgY2xlYXJlZCwgc2FtcGxlcyBwaW5uZWQuIFRvZGF5IHdlIG1ha2UgdGhlIGJyYXZlIHZlcnNpb24uJyxcbiAgICAgIGRheTogJ1NtYWxsIGJhdGNoLCBiaWcgY29sb3VyLiBJZiBpdCBzdXJ2aXZlcyB0aGUgbWFya2V0IHJhaWwsIGl0IHNoaXBzLicsXG4gICAgICBldmVuaW5nOiAnU2tldGNoYm9vayBvdXQgYXQgTWFyYeKAmXMuIFRvbW9ycm934oCZcyBwYWxldHRlIGlzIGFyZ3Vpbmcgd2l0aCBpdHNlbGYuJyxcbiAgICAgIG5pZ2h0OiAnUGlucyBpbiB0aGUgY3VzaGlvbiwgbGlnaHRzIG91dC4gVGhlIG1hbm5lcXVpbiBrZWVwcyB3YXRjaC4nLFxuICAgIH0sXG4gIH0sXG4gIHtcbiAgICBpZDogJ3NvcmEnLFxuICAgIG5hbWU6ICdTb3JhJyxcbiAgICByb2xlOiAnQm91dGlxdWUgYXNzaXN0YW50JyxcbiAgICBwcmltYXJ5OiAweGQ5NGY3MCxcbiAgICBzZWNvbmRhcnk6IDB4MmUyYTRhLFxuICAgIGF2YXRhclR5cGU6ICdlbGYnLFxuICAgIG91dGZpdDogW1xuICAgICAgcGllY2UoJ3RvcCcsICd0b3AnLCAnI0Q5NEY3MCcsICdSb3NlIGJvdXRpcXVlIGJsb3VzZScpLFxuICAgICAgcGllY2UoJ2JvdHRvbScsICdza2lydCcsICcjMkUyQTRBJywgJ1BsdW0gQS1saW5lIHNraXJ0JyksXG4gICAgICBwaWVjZSgnc2hvZXMnLCAnc2hvZXMnLCAnI0YxRTZENCcsICdDcmVhbSBoZWVsZWQgc2FuZGFscycpLFxuICAgICAgcGllY2UoJ2JhZycsICdiYWcnLCAnI0U5QzQ2QScsICdNdXN0YXJkIGhhbmRiYWcnKSxcbiAgICBdLFxuICAgIHNjaGVkdWxlOiBbXG4gICAgICBzZWcoMCwgOSwgJ2Vhc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgICAgc2VnKDksIDE4LCAnYm91dGlxdWUnLCAnYXNzaXN0aW5nIG9uIHRoZSBMYW5lIEJvdXRpcXVlIGZsb29yJyksXG4gICAgICBzZWcoMTgsIDIwLCAnbWFya2V0JywgJ2NoZWNraW5nIG5ldyBhcnJpdmFscyBhdCB0aGUgc3RhbGxzJyksXG4gICAgICBzZWcoMjAsIDI0LCAnZWFzdEhvbWUnLCAnYXQgaG9tZSwgYXNsZWVwJyksXG4gICAgXSxcbiAgICB3ZWVrZW5kOiBbXG4gICAgICBzZWcoMCwgMTAsICdlYXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICAgIHNlZygxMCwgMTcsICdib3V0aXF1ZScsICdTYXR1cmRheSBmaXR0aW5ncyBhbmQgZnJlc2ggcmFpbHMnKSxcbiAgICAgIHNlZygxNywgMjAsICdjYWZlVGFibGVzJywgJ3Blb3BsZS13YXRjaGluZyB3aXRoIHRoZSB3ZWVrZW5kIGNyb3dkJyksXG4gICAgICBzZWcoMjAsIDI0LCAnZWFzdEhvbWUnLCAnYXQgaG9tZSwgYXNsZWVwJyksXG4gICAgXSxcbiAgICBib25kTm90ZXM6IHtcbiAgICAgIGp1bm86ICdKdW5vIHJ1bnMgdGhlIHNob3AgYW5kIGtlZXBzIHVzIGFsbCBpbiBvcmRlciDigJQgd2luZG93cywgcmFpbHMsIGFuZCBteSBsdW5jaCBicmVha3MuJyxcbiAgICAgIG5vb3I6ICdOb29yIGtub3dzIHRoZSBleGFjdCBob3VyIHRoZSBsdW5jaCBydXNoIGVuZHMuIFN0cmF0ZWd5LCBub3QgZ29zc2lwLiBNb3N0bHkuJyxcbiAgICAgIHBldHJhOiAnUGV0cmEgdHJ1c3RzIG1lIHdpdGggdGhlIFNhdHVyZGF5IHJhaWwuIEkgaW50ZW5kIHRvIGtlZXAgZWFybmluZyB0aGF0LicsXG4gICAgfSxcbiAgICBsaW5lczoge1xuICAgICAgbW9ybmluZzogJ1JhaWxzIHN0ZWFtZWQsIHNhbmRhbHMgb24uIFRoZSBib3V0aXF1ZSBmbG9vciBpcyBteSBydW53YXkgYnkgbmluZS4nLFxuICAgICAgZGF5OiAnVGhhdCBzaWxob3VldHRlPyBCcmF2ZSBpcyB0aGUgaG91c2Ugc3R5bGUuIFRyeSBpdC4nLFxuICAgICAgZXZlbmluZzogJ05ldyBhcnJpdmFscyBjaGVja2VkLCB0aWxsIHN1bmcgZm9yLiBUaGUgbWFya2V0IHN0aWxsIG93ZXMgbWUgYSBzY2FyZi4nLFxuICAgICAgbmlnaHQ6ICdIZWVscyBvZmYsIGZlZXQgdXAuIFRvbW9ycm93IHRoZSB3aW5kb3cgZ2V0cyB0cmVhdGVkIGJldHRlci4nLFxuICAgIH0sXG4gIH0sXG4gIHtcbiAgICBpZDogJ25vb3InLFxuICAgIG5hbWU6ICdOb29yJyxcbiAgICByb2xlOiAnQ2Fmw6kgYmFyaXN0YScsXG4gICAgcHJpbWFyeTogMHg4YjVlM2MsXG4gICAgc2Vjb25kYXJ5OiAweGM5N2I0YSxcbiAgICBhdmF0YXJUeXBlOiAnaHVtYW4nLFxuICAgIG91dGZpdDogW1xuICAgICAgcGllY2UoJ3RvcCcsICd0b3AnLCAnIzhCNUUzQycsICdDb3BwZXIgYmFyaXN0YSBhcHJvbiB0b3AnKSxcbiAgICAgIHBpZWNlKCdib3R0b20nLCAnYm90dG9tJywgJyMzQjMzMkEnLCAnRGFyayBjYWbDqSB0cm91c2VycycpLFxuICAgICAgcGllY2UoJ3Nob2VzJywgJ3Nob2VzJywgJyNGMUU2RDQnLCAnQ2FudmFzIHdvcmsgc2hvZXMnKSxcbiAgICAgIHBpZWNlKCdhY2Nlc3NvcnknLCAnYWNjZXNzb3J5JywgJyNDOTdCNEEnLCAnQ29wcGVyIGN1ZmYnKSxcbiAgICBdLFxuICAgIHNjaGVkdWxlOiBbXG4gICAgICBzZWcoMCwgMTAsICd3ZXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICAgIHNlZygxMCwgMTgsICdjYWZlJywgJ29uIHRoZSBjYWbDqSBjb3VudGVyIGZvciB0aGUgYWZ0ZXJub29uIHJ1c2gnKSxcbiAgICAgIHNlZygxOCwgMjEsICdjYWZlVGFibGVzJywgJ29mZi1zaGlmdCB0ZWEgaW4gdGhlIHF1aWV0IGNvcm5lcicpLFxuICAgICAgc2VnKDIxLCAyNCwgJ3dlc3RIb21lJywgJ2F0IGhvbWUsIGFzbGVlcCcpLFxuICAgIF0sXG4gICAgd2Vla2VuZDogW1xuICAgICAgc2VnKDAsIDExLCAnd2VzdEhvbWUnLCAnYXQgaG9tZSwgYXNsZWVwJyksXG4gICAgICBzZWcoMTEsIDE5LCAnY2FmZScsICd3ZWVrZW5kIGNvdW50ZXIsIG1hcmtldCBjcm93ZCBjb2ZmZWUnKSxcbiAgICAgIHNlZygxOSwgMjIsICdjYWZlVGFibGVzJywgJ3JhaW55LWFmdGVybm9vbiBwYXN0cmllcywgb2ZmIHNoaWZ0JyksXG4gICAgICBzZWcoMjIsIDI0LCAnd2VzdEhvbWUnLCAnYXQgaG9tZSwgYXNsZWVwJyksXG4gICAgXSxcbiAgICBib25kTm90ZXM6IHtcbiAgICAgIGx1bWk6ICdMdW1pIGdyb3dzIHRoZSBoZXJicyBJIHVzZSBiZWhpbmQgdGhlIGNvdW50ZXIuIEZyZXNoIGJlYXRzIGV2ZXJ5dGhpbmcuJyxcbiAgICAgIHRoZW86ICdUaGVvIG9yZGVycyB0aGUgc2FtZSB0aGluZyBldmVyeSB2aXNpdC4gSSBoYXZlIGl0IHJlYWR5IGJlZm9yZSBoZSBzaXRzLicsXG4gICAgICBzb3JhOiAnU29yYSBrbm93cyB0aGUgZXhhY3QgaG91ciB0aGUgbHVuY2ggcnVzaCBlbmRzIOKAlCBzaGUgdGltZXMgaGVyIGJyZWFrcyBhcm91bmQgbWluZS4nLFxuICAgIH0sXG4gICAgbGluZXM6IHtcbiAgICAgIG1vcm5pbmc6ICdRdWlldCBjb3JuZXIgYnkgZWxldmVuLCB0cmF5IHJlYWR5LiBUaGUgcnVzaCBjYW4gYnJpbmcgaXRzIHdlYXRoZXIuJyxcbiAgICAgIGRheTogJ0NvZmZlZS1ob3VzZSB0b25lcyBhbmQgYSBzdGVhZHkgaGFuZCDigJQgdGhlIHJ1c2ggaXMgYSBraW5kIG9mIG11c2ljLicsXG4gICAgICBldmVuaW5nOiAnT2ZmIHNoaWZ0LCBzYW1lIGNvcm5lci4gQmVzdCBzZWF0IGluIHRoZSBjYWbDqSBpcyB0aGUgb25lIHlvdSBwYXkgZm9yIGxhc3QuJyxcbiAgICAgIG5pZ2h0OiAnQ291bnRlciB3aXBlZCwgaGVyYnMgd2F0ZXJlZCBieSBtZW1vcnkuIFRvbW9ycm93LCBzYW1lIHdhcm10aC4nLFxuICAgIH0sXG4gIH0sXG4gIHtcbiAgICBpZDogJ2p1bm8nLFxuICAgIG5hbWU6ICdKdW5vJyxcbiAgICByb2xlOiAnU2hvcCBrZWVwZXIgJiB3aW5kb3cgc3R5bGlzdCcsXG4gICAgcHJpbWFyeTogMHgyZTJhNGEsXG4gICAgc2Vjb25kYXJ5OiAweGM5YTI0YSxcbiAgICBhdmF0YXJUeXBlOiAnaHVtYW4nLFxuICAgIG91dGZpdDogW1xuICAgICAgcGllY2UoJ291dGVyJywgJ291dGVyJywgJyMyRTJBNEEnLCAnU2hhcnAgcGx1bSBzaG9wIGNvYXQnKSxcbiAgICAgIHBpZWNlKCd0b3AnLCAndG9wJywgJyNGMUU2RDQnLCAnSXZvcnkgd2luZG93LXN0eWxpc3Qgc2hpcnQnKSxcbiAgICAgIHBpZWNlKCdib3R0b20nLCAnYm90dG9tJywgJyMyMzIwMkEnLCAnQmxhY2sgdGFpbG9yZWQgdHJvdXNlcnMnKSxcbiAgICAgIHBpZWNlKCdzaG9lcycsICdzaG9lcycsICcjMkEyMzIwJywgJ1BvbGlzaGVkIGxvYWZlcnMnKSxcbiAgICAgIHBpZWNlKCdhY2Nlc3NvcnknLCAnYWNjZXNzb3J5JywgJyNDOUEyNEEnLCAnR29sZCB3aW5kb3cga2V5JyksXG4gICAgXSxcbiAgICBzY2hlZHVsZTogW1xuICAgICAgc2VnKDAsIDcsICdlYXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICAgIHNlZyg3LCAxMywgJ2JvdXRpcXVlJywgJ29wZW5pbmcgdGhlIGJvdXRpcXVlLCBkcmVzc2luZyB0aGUgd2luZG93cycpLFxuICAgICAgc2VnKDEzLCAxNywgJ2xhbmVOb3J0aCcsICd2aXNpdGluZyBjb2xsZWN0b3JzIHVwIHRoZSBub3J0aCBMYW5lJyksXG4gICAgICBzZWcoMTcsIDIwLCAnY2FmZScsICdwcmljaW5nIG5vdGVzIG92ZXIgZXZlbmluZyBjb2ZmZWUnKSxcbiAgICAgIHNlZygyMCwgMjQsICdlYXN0SG9tZScsICdhdCBob21lLCBhc2xlZXAnKSxcbiAgICBdLFxuICAgIHdlZWtlbmQ6IFtcbiAgICAgIHNlZygwLCA4LCAnZWFzdEhvbWUnLCAnYXQgaG9tZSwgYXNsZWVwJyksXG4gICAgICBzZWcoOCwgMTQsICdib3V0aXF1ZScsICdTYXR1cmRheSB3aW5kb3dzIGFuZCBjb2xsZWN0b3Jz4oCZIG1vcm5pbmcnKSxcbiAgICAgIHNlZygxNCwgMTksICdtYXJrZXQnLCAnc291cmNpbmcgcGllY2VzIGF0IHRoZSBtYXJrZXQgc3RhbGxzJyksXG4gICAgICBzZWcoMTksIDI0LCAnZWFzdEhvbWUnLCAnYXQgaG9tZSwgYXNsZWVwJyksXG4gICAgXSxcbiAgICBib25kTm90ZXM6IHtcbiAgICAgIG1pYTogJ01pYSBpcyBteSBmYXZvdXJpdGUgbG9jYWwgbWFrZXIuIEhlciByYWlscyBzZWxsIGJlZm9yZSB0aGUgd2luZG93cyBkby4nLFxuICAgICAgc29yYTogJ1NvcmEgaXMgbXkgYmVzdCBzaG9wIGFzc2lzdGFudCDigJQgc2hlIHJ1bnMgdGhlIGZsb29yIGxpa2Ugc2hlIG93bnMgdGhlIGxlYXNlLicsXG4gICAgICBvcmluOiAnT3JpbiBub3RpY2VzIGV2ZXJ5IHdpbmRvdyBjaGFuZ2UgZmlyc3QuIEkgZHJlc3MgdGhlbSBmb3IgY3JpdGljcyBsaWtlIGhpbS4nLFxuICAgIH0sXG4gICAgbGluZXM6IHtcbiAgICAgIG1vcm5pbmc6ICdXaW5kb3dzIGZpcnN0LiBTZXZlbiBhLm0uIGxpZ2h0IGlzIHRoZSBob25lc3QgY3JpdGljLicsXG4gICAgICBkYXk6ICdEaXNwbGF5cywgcHJpY2luZywgY29sbGVjdG9ycyDigJQgb3JkZXIgaXMgYSBraW5kIG9mIGhvc3BpdGFsaXR5LicsXG4gICAgICBldmVuaW5nOiAnTGVkZ2VyIGFuZCBlc3ByZXNzby4gTWFyYSBwcmV0ZW5kcyBub3QgdG8gcmVhZCBvdmVyIG15IHNob3VsZGVyLicsXG4gICAgICBuaWdodDogJ1NodXR0ZXJzIGRvd24sIGtleSBzYWZlLiBUaGUgTGFuZeKAmXMgc2hvcHMgZHJlYW0gaW4gb3JkZXIuJyxcbiAgICB9LFxuICB9LFxuXVxuXG5jb25zdCBub3JtYWxpc2VIb3VyID0gKGhvdXI6IG51bWJlcik6IG51bWJlciA9PiB7XG4gIGlmICghTnVtYmVyLmlzRmluaXRlKGhvdXIpKSByZXR1cm4gMFxuICByZXR1cm4gKChob3VyICUgMjQpICsgMjQpICUgMjRcbn1cblxuZXhwb3J0IGZ1bmN0aW9uIG5wY0J5SWQoaWQ6IHN0cmluZyk6IExhbmVOcGMgfCB1bmRlZmluZWQge1xuICByZXR1cm4gTEFORV9OUENTLmZpbmQobnBjID0+IG5wYy5pZCA9PT0gaWQpXG59XG5cbi8qKiBMYW5lIHdlZWtlbmRzIChQcmlvcml0eSA1KTogZGF5IGluZGV4IDUsIDYsIDEyLCAxMywg4oCmIG9mIGVhY2ggNy1kYXkgY3ljbGUuICovXG5leHBvcnQgZnVuY3Rpb24gaXNXZWVrZW5kRGF5KGRheUluZGV4OiBudW1iZXIpOiBib29sZWFuIHtcbiAgaWYgKCFOdW1iZXIuaXNGaW5pdGUoZGF5SW5kZXgpKSByZXR1cm4gZmFsc2VcbiAgY29uc3QgZGF5ID0gTWF0aC5mbG9vcihkYXlJbmRleCkgJSA3XG4gIHJldHVybiBkYXkgPj0gNVxufVxuXG4vKiogVGhlIHNjaGVkdWxlIHNlZ21lbnQgY292ZXJpbmcgYSB3b3JsZCBob3VyICgwLi4yNCksIGhvbm91cmluZyB0aGVcbiAqIHdlZWtlbmQgdGFibGUgd2hlbiBhIGRheSBpbmRleCBpcyBzdXBwbGllZCBhbmQgdGhlIG5laWdoYm91ciBoYXMgb25lLiAqL1xuZXhwb3J0IGZ1bmN0aW9uIHNlZ21lbnRBdChucGM6IExhbmVOcGMsIGhvdXI6IG51bWJlciwgZGF5SW5kZXg/OiBudW1iZXIpOiBTY2hlZHVsZVNlZ21lbnQge1xuICBjb25zdCBoID0gbm9ybWFsaXNlSG91cihob3VyKVxuICBjb25zdCB0YWJsZSA9IGRheUluZGV4ICE9PSB1bmRlZmluZWQgJiYgaXNXZWVrZW5kRGF5KGRheUluZGV4KSAmJiBucGMud2Vla2VuZCA/IG5wYy53ZWVrZW5kIDogbnBjLnNjaGVkdWxlXG4gIGNvbnN0IGZvdW5kID0gdGFibGUuZmluZChzZWdtZW50ID0+IGggPj0gc2VnbWVudC5mcm9tICYmIGggPCBzZWdtZW50LnRvKVxuICAvLyBBIGNvbXBsZXRlIHNjaGVkdWxlIGFsd2F5cyBtYXRjaGVzOyBmYWxsIGJhY2sgdG8gdGhlIGZpcnN0IHNlZ21lbnRcbiAgLy8gcmF0aGVyIHRoYW4gY3Jhc2hpbmcgdGhlIHJlbmRlciBsb29wIG9uIG1hbGZvcm1lZCBkYXRhLlxuICByZXR1cm4gZm91bmQgPz8gdGFibGVbMF1cbn1cblxuZXhwb3J0IGZ1bmN0aW9uIHBsYWNlQXQobnBjOiBMYW5lTnBjLCBob3VyOiBudW1iZXIsIGRheUluZGV4PzogbnVtYmVyKTogTGFuZVBsYWNlIHtcbiAgcmV0dXJuIExBTkVfUExBQ0VTW3NlZ21lbnRBdChucGMsIGhvdXIsIGRheUluZGV4KS5wbGFjZV1cbn1cblxuLyoqXG4gKiBEb29yLWF3YXJlIHBlZGVzdHJpYW4gc3RlZXJpbmcgKFByaW9yaXR5IDUpOiB3aGVyZSBzaG91bGQgYSB3YWxrZXIgYXRcbiAqIGBwb3NgIGhlYWQgbmV4dCBvbiB0aGUgd2F5IHRvIGBwbGFjZWA/IEludGVyaW9yIHBsYWNlcyAoaW5zaWRlIHRoZVxuICogYm91dGlxdWUvY2Fmw6ksIHx4fCBiZXlvbmQgdGhlIHNob3Bmcm9udCBsaW5lKSBhcmUgZW50ZXJlZCB2aWEgdGhlaXJcbiAqIHN0cmVldC1zaWRlIGRvb3I7IGxlYXZpbmcgYW4gaW50ZXJpb3IgdG8gYSBzdHJlZXQgcGxhY2UgZXhpdHMgdmlhIHRoYXRcbiAqIGJ1aWxkaW5nJ3MgZG9vci4gUHVyZSBnZW9tZXRyeSDigJQgdGhlIDNEIGxheWVyIGp1c3Qgd2Fsa3MgdGhlIHJldHVybmVkXG4gKiBwb2ludCwgc28gc2hvcGZyb250IHdhbGxzIGFyZSBuZXZlciBjcm9zc2VkLlxuICovXG5leHBvcnQgaW50ZXJmYWNlIExhbmVQb2ludCB7IHg6IG51bWJlcjsgejogbnVtYmVyIH1cblxuY29uc3QgSU5URVJJT1JfRE9PUlM6IHsgZG9vcjogTGFuZVBvaW50OyBjb250YWluczogKHA6IExhbmVQb2ludCkgPT4gYm9vbGVhbiB9W10gPSBbXG4gIHsgZG9vcjogeyB4OiAtOC4wLCB6OiAtMiB9LCBjb250YWluczogcCA9PiBwLnggPCAtOC41ICYmIHAueiA+IC02LjggJiYgcC56IDwgMi44IH0sICAgLy8gd2VzdCBib3V0aXF1ZVxuICB7IGRvb3I6IHsgeDogOC4yLCB6OiAtMTIgfSwgY29udGFpbnM6IHAgPT4gcC54ID4gOC41ICYmIHAueiA+IC0xNi4yICYmIHAueiA8IC03LjggfSwgIC8vIGVhc3QgY2Fmw6lcbl1cblxuZXhwb3J0IGZ1bmN0aW9uIHdheXBvaW50Rm9yKHBsYWNlOiBMYW5lUGxhY2UsIHBvczogTGFuZVBvaW50KTogTGFuZVBvaW50IHtcbiAgaWYgKHBsYWNlLmRvb3IpIHtcbiAgICBjb25zdCBpbnNpZGUgPSBwbGFjZS54IDwgMCA/IHBvcy54IDwgLTguNSA6IHBvcy54ID4gOC41XG4gICAgY29uc3QgZG9vckRpc3RhbmNlID0gTWF0aC5oeXBvdChwb3MueCAtIHBsYWNlLmRvb3IueCwgcG9zLnogLSBwbGFjZS5kb29yLnopXG4gICAgaWYgKCFpbnNpZGUgJiYgZG9vckRpc3RhbmNlID4gMC43KSByZXR1cm4gcGxhY2UuZG9vclxuICAgIHJldHVybiBwbGFjZVxuICB9XG4gIC8vIEhlYWRpbmcgZm9yIHRoZSBzdHJlZXQgZnJvbSBpbnNpZGUgYSBidWlsZGluZzogZXhpdCB2aWEgaXRzIGRvb3IgZmlyc3QuXG4gIGZvciAoY29uc3QgeyBkb29yLCBjb250YWlucyB9IG9mIElOVEVSSU9SX0RPT1JTKSB7XG4gICAgaWYgKGNvbnRhaW5zKHBvcykgJiYgTWF0aC5oeXBvdChwb3MueCAtIGRvb3IueCwgcG9zLnogLSBkb29yLnopID4gMC43KSByZXR1cm4gZG9vclxuICB9XG4gIHJldHVybiBwbGFjZVxufVxuXG4vKiogUmVsYXRpb25zaGlwIG5vdGUgYG5wY2AgaGFzIGFib3V0IGBvdGhlcklkYCwgaWYgYW55IChQcmlvcml0eSA1KS4gKi9cbmV4cG9ydCBmdW5jdGlvbiBib25kTGluZUF0KG5wYzogTGFuZU5wYywgb3RoZXJJZDogc3RyaW5nKTogc3RyaW5nIHwgbnVsbCB7XG4gIHJldHVybiBucGMuYm9uZE5vdGVzPy5bb3RoZXJJZF0gPz8gbnVsbFxufVxuXG4vKiogTmVpZ2hib3VyIGxpbmUgZm9yIHRoZSBob3VyIGJhbmQ6IG1vcm5pbmcgNi0xMiwgZGF5IDEyLTE4LCBldmVuaW5nIDE4LTIyLCBuaWdodCBlbHNlLiAqL1xuZXhwb3J0IGZ1bmN0aW9uIGxpbmVBdChucGM6IExhbmVOcGMsIGhvdXI6IG51bWJlcik6IHN0cmluZyB7XG4gIGNvbnN0IGggPSBub3JtYWxpc2VIb3VyKGhvdXIpXG4gIGlmIChoID49IDYgJiYgaCA8IDEyKSByZXR1cm4gbnBjLmxpbmVzLm1vcm5pbmdcbiAgaWYgKGggPj0gMTIgJiYgaCA8IDE4KSByZXR1cm4gbnBjLmxpbmVzLmRheVxuICBpZiAoaCA+PSAxOCAmJiBoIDwgMjIpIHJldHVybiBucGMubGluZXMuZXZlbmluZ1xuICByZXR1cm4gbnBjLmxpbmVzLm5pZ2h0XG59XG5cbi8qKiBIb3VyIGF0IHdoaWNoIHRoaXMgbmVpZ2hib3VyIG5leHQgY2hhbmdlcyBwbGFjZSAoZm9yIEhVRC9kZWJ1ZyBoaW50cykuICovXG5leHBvcnQgZnVuY3Rpb24gbmV4dENoYW5nZUhvdXIobnBjOiBMYW5lTnBjLCBob3VyOiBudW1iZXIpOiBudW1iZXIge1xuICBjb25zdCBoID0gbm9ybWFsaXNlSG91cihob3VyKVxuICBjb25zdCBzZWdtZW50ID0gc2VnbWVudEF0KG5wYywgaClcbiAgcmV0dXJuIHNlZ21lbnQudG8gPj0gMjQgPyAwIDogc2VnbWVudC50b1xufVxuXG5mdW5jdGlvbiB0YWJsZVRpbGVzMjQodGFibGU6IFNjaGVkdWxlU2VnbWVudFtdKTogYm9vbGVhbiB7XG4gIGNvbnN0IHNvcnRlZCA9IFsuLi50YWJsZV0uc29ydCgoYSwgYikgPT4gYS5mcm9tIC0gYi5mcm9tKVxuICBpZiAoc29ydGVkLmxlbmd0aCA9PT0gMCkgcmV0dXJuIGZhbHNlXG4gIGxldCBjdXJzb3IgPSAwXG4gIGZvciAoY29uc3Qgc2VnbWVudCBvZiBzb3J0ZWQpIHtcbiAgICBpZiAoc2VnbWVudC5mcm9tICE9PSBjdXJzb3IgfHwgc2VnbWVudC50byA8PSBzZWdtZW50LmZyb20pIHJldHVybiBmYWxzZVxuICAgIGlmICghKHNlZ21lbnQucGxhY2UgaW4gTEFORV9QTEFDRVMpKSByZXR1cm4gZmFsc2VcbiAgICBjdXJzb3IgPSBzZWdtZW50LnRvXG4gIH1cbiAgcmV0dXJuIGN1cnNvciA9PT0gMjRcbn1cblxuLyoqIFRydWUgd2hlbiB0aGUgd2Vla2RheSAoYW5kIHdlZWtlbmQsIGlmIGFueSkgc2VnbWVudHMgdGlsZSAwLi4yNCBjbGVhbmx5LiAqL1xuZXhwb3J0IGZ1bmN0aW9uIHNjaGVkdWxlSXNDb21wbGV0ZShucGM6IExhbmVOcGMpOiBib29sZWFuIHtcbiAgcmV0dXJuIHRhYmxlVGlsZXMyNChucGMuc2NoZWR1bGUpICYmICghbnBjLndlZWtlbmQgfHwgdGFibGVUaWxlczI0KG5wYy53ZWVrZW5kKSlcbn1cbiJdLCJtYXBwaW5ncyI6IkFBQUE7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBOztBQW9CQSxPQUFPLE1BQU1BLFdBQXVDLEdBQUc7RUFDckRDLE1BQU0sRUFBRTtJQUFFQyxDQUFDLEVBQUUsR0FBRztJQUFFQyxDQUFDLEVBQUUsQ0FBQyxFQUFFO0lBQUVDLEtBQUssRUFBRTtFQUFZLENBQUM7RUFDOUNDLElBQUksRUFBRTtJQUFFSCxDQUFDLEVBQUUsR0FBRztJQUFFQyxDQUFDLEVBQUUsQ0FBQyxFQUFFO0lBQUVDLEtBQUssRUFBRTtFQUFnQixDQUFDO0VBQ2hERSxTQUFTLEVBQUU7SUFBRUosQ0FBQyxFQUFFLENBQUMsR0FBRztJQUFFQyxDQUFDLEVBQUUsQ0FBQyxFQUFFO0lBQUVDLEtBQUssRUFBRTtFQUFpQixDQUFDO0VBQ3ZERyxPQUFPLEVBQUU7SUFBRUwsQ0FBQyxFQUFFLEdBQUc7SUFBRUMsQ0FBQyxFQUFFLENBQUMsQ0FBQztJQUFFQyxLQUFLLEVBQUU7RUFBVyxDQUFDO0VBQzdDSSxTQUFTLEVBQUU7SUFBRU4sQ0FBQyxFQUFFLENBQUMsR0FBRztJQUFFQyxDQUFDLEVBQUUsQ0FBQztJQUFFQyxLQUFLLEVBQUU7RUFBcUIsQ0FBQztFQUN6REssUUFBUSxFQUFFO0lBQUVQLENBQUMsRUFBRSxHQUFHO0lBQUVDLENBQUMsRUFBRSxDQUFDO0lBQUVDLEtBQUssRUFBRTtFQUFpQixDQUFDO0VBQ25ETSxRQUFRLEVBQUU7SUFBRVIsQ0FBQyxFQUFFLENBQUMsR0FBRztJQUFFQyxDQUFDLEVBQUUsQ0FBQyxDQUFDO0lBQUVDLEtBQUssRUFBRTtFQUFpQixDQUFDO0VBQ3JEO0VBQ0FPLFFBQVEsRUFBRTtJQUFFVCxDQUFDLEVBQUUsQ0FBQyxHQUFHO0lBQUVDLENBQUMsRUFBRSxDQUFDLEdBQUc7SUFBRUMsS0FBSyxFQUFFLG1CQUFtQjtJQUFFUSxJQUFJLEVBQUU7TUFBRVYsQ0FBQyxFQUFFLENBQUMsR0FBRztNQUFFQyxDQUFDLEVBQUUsQ0FBQztJQUFFO0VBQUUsQ0FBQztFQUNwRjtFQUNBVSxVQUFVLEVBQUU7SUFBRVgsQ0FBQyxFQUFFLElBQUk7SUFBRUMsQ0FBQyxFQUFFLENBQUMsSUFBSTtJQUFFQyxLQUFLLEVBQUUsb0JBQW9CO0lBQUVRLElBQUksRUFBRTtNQUFFVixDQUFDLEVBQUUsR0FBRztNQUFFQyxDQUFDLEVBQUUsQ0FBQztJQUFHO0VBQUUsQ0FBQztFQUN4RjtFQUNBVyxNQUFNLEVBQUU7SUFBRVosQ0FBQyxFQUFFLENBQUMsR0FBRztJQUFFQyxDQUFDLEVBQUUsQ0FBQyxJQUFJO0lBQUVDLEtBQUssRUFBRTtFQUErQjtBQUNyRSxDQUFDOztBQVNEOztBQTRCQSxNQUFNVyxLQUFLLEdBQUdBLENBQUNDLElBQVksRUFBRUMsSUFBaUIsRUFBRUMsS0FBYSxFQUFFQyxJQUFZLE1BQ3hFO0VBQUVILElBQUk7RUFBRUMsSUFBSTtFQUFFQyxLQUFLO0VBQUVDO0FBQUssQ0FBQyxDQUFDO0FBRS9CLE1BQU1DLEdBQUcsR0FBR0EsQ0FBQ0MsSUFBWSxFQUFFQyxFQUFVLEVBQUVDLEtBQWMsRUFBRUMsUUFBZ0IsTUFDcEU7RUFBRUgsSUFBSTtFQUFFQyxFQUFFO0VBQUVDLEtBQUs7RUFBRUM7QUFBUyxDQUFDLENBQUM7QUFFakMsT0FBTyxNQUFNQyxTQUFvQixHQUFHLENBQ2xDO0VBQ0VDLEVBQUUsRUFBRSxNQUFNO0VBQ1ZQLElBQUksRUFBRSxNQUFNO0VBQ1pRLElBQUksRUFBRSxrQkFBa0I7RUFDeEJDLE9BQU8sRUFBRSxRQUFRO0VBQ2pCQyxTQUFTLEVBQUUsUUFBUTtFQUNuQkMsVUFBVSxFQUFFLE9BQU87RUFDbkJDLE1BQU0sRUFBRSxDQUNOaEIsS0FBSyxDQUFDLE9BQU8sRUFBRSxPQUFPLEVBQUUsU0FBUyxFQUFFLHFCQUFxQixDQUFDLEVBQ3pEQSxLQUFLLENBQUMsT0FBTyxFQUFFLE9BQU8sRUFBRSxTQUFTLEVBQUUsY0FBYyxDQUFDLEVBQ2xEQSxLQUFLLENBQUMsS0FBSyxFQUFFLEtBQUssRUFBRSxTQUFTLEVBQUUsZ0JBQWdCLENBQUMsQ0FDakQ7RUFDRGlCLFFBQVEsRUFBRSxDQUNSWixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLFFBQVEsRUFBRSxpQ0FBaUMsQ0FBQyxFQUN2REEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsTUFBTSxFQUFFLHdCQUF3QixDQUFDLEVBQzdDQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsQ0FDM0M7RUFDRGEsU0FBUyxFQUFFO0lBQ1RDLElBQUksRUFBRSxpR0FBaUc7SUFDdkdDLEtBQUssRUFBRSxxRkFBcUY7SUFDNUZDLElBQUksRUFBRTtFQUNSLENBQUM7RUFDREMsS0FBSyxFQUFFO0lBQ0xDLE9BQU8sRUFBRSw0REFBNEQ7SUFDckVDLEdBQUcsRUFBRSx5RUFBeUU7SUFDOUVDLE9BQU8sRUFBRSxrREFBa0Q7SUFDM0RDLEtBQUssRUFBRTtFQUNUO0FBQ0YsQ0FBQyxFQUNEO0VBQ0VmLEVBQUUsRUFBRSxNQUFNO0VBQ1ZQLElBQUksRUFBRSxNQUFNO0VBQ1pRLElBQUksRUFBRSxhQUFhO0VBQ25CQyxPQUFPLEVBQUUsUUFBUTtFQUNqQkMsU0FBUyxFQUFFLFFBQVE7RUFDbkJDLFVBQVUsRUFBRSxPQUFPO0VBQ25CQyxNQUFNLEVBQUUsQ0FDTmhCLEtBQUssQ0FBQyxLQUFLLEVBQUUsS0FBSyxFQUFFLFNBQVMsRUFBRSxpQkFBaUIsQ0FBQyxFQUNqREEsS0FBSyxDQUFDLFFBQVEsRUFBRSxRQUFRLEVBQUUsU0FBUyxFQUFFLG1CQUFtQixDQUFDLEVBQ3pEQSxLQUFLLENBQUMsT0FBTyxFQUFFLE9BQU8sRUFBRSxTQUFTLEVBQUUsZ0JBQWdCLENBQUMsQ0FDckQ7RUFDRGlCLFFBQVEsRUFBRSxDQUNSWixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLE1BQU0sRUFBRSwwQkFBMEIsQ0FBQyxFQUM5Q0EsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsU0FBUyxFQUFFLDZCQUE2QixDQUFDLEVBQ3JEQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsQ0FDM0M7RUFDRGEsU0FBUyxFQUFFO0lBQ1RTLElBQUksRUFBRSxzRkFBc0Y7SUFDNUZDLElBQUksRUFBRSxtR0FBbUc7SUFDekdDLEdBQUcsRUFBRTtFQUNQLENBQUM7RUFDRFAsS0FBSyxFQUFFO0lBQ0xDLE9BQU8sRUFBRSx1REFBdUQ7SUFDaEVDLEdBQUcsRUFBRSxxRUFBcUU7SUFDMUVDLE9BQU8sRUFBRSxrREFBa0Q7SUFDM0RDLEtBQUssRUFBRTtFQUNUO0FBQ0YsQ0FBQyxFQUNEO0VBQ0VmLEVBQUUsRUFBRSxNQUFNO0VBQ1ZQLElBQUksRUFBRSxNQUFNO0VBQ1pRLElBQUksRUFBRSxtQkFBbUI7RUFDekJDLE9BQU8sRUFBRSxRQUFRO0VBQ2pCQyxTQUFTLEVBQUUsUUFBUTtFQUNuQkMsVUFBVSxFQUFFLEtBQUs7RUFDakJDLE1BQU0sRUFBRSxDQUNOaEIsS0FBSyxDQUFDLEtBQUssRUFBRSxLQUFLLEVBQUUsU0FBUyxFQUFFLDBCQUEwQixDQUFDLEVBQzFEQSxLQUFLLENBQUMsUUFBUSxFQUFFLFFBQVEsRUFBRSxTQUFTLEVBQUUscUJBQXFCLENBQUMsRUFDM0RBLEtBQUssQ0FBQyxPQUFPLEVBQUUsT0FBTyxFQUFFLFNBQVMsRUFBRSxhQUFhLENBQUMsRUFDakRBLEtBQUssQ0FBQyxXQUFXLEVBQUUsV0FBVyxFQUFFLFNBQVMsRUFBRSxrQkFBa0IsQ0FBQyxDQUMvRDtFQUNEaUIsUUFBUSxFQUFFLENBQ1JaLEdBQUcsQ0FBQyxDQUFDLEVBQUUsQ0FBQyxFQUFFLFVBQVUsRUFBRSxpQkFBaUIsQ0FBQyxFQUN4Q0EsR0FBRyxDQUFDLENBQUMsRUFBRSxFQUFFLEVBQUUsV0FBVyxFQUFFLHNCQUFzQixDQUFDLEVBQy9DQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxTQUFTLEVBQUUsNEJBQTRCLENBQUMsRUFDcERBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFFBQVEsRUFBRSx5Q0FBeUMsQ0FBQyxFQUNoRUEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsVUFBVSxFQUFFLGlCQUFpQixDQUFDLENBQzNDO0VBQ0RhLFNBQVMsRUFBRTtJQUNURyxJQUFJLEVBQUUsNkZBQTZGO0lBQ25HTyxJQUFJLEVBQUUsK0VBQStFO0lBQ3JGRCxJQUFJLEVBQUU7RUFDUixDQUFDO0VBQ0RMLEtBQUssRUFBRTtJQUNMQyxPQUFPLEVBQUUsaUVBQWlFO0lBQzFFQyxHQUFHLEVBQUUsa0RBQWtEO0lBQ3ZEQyxPQUFPLEVBQUUsb0VBQW9FO0lBQzdFQyxLQUFLLEVBQUU7RUFDVDtBQUNGLENBQUMsRUFDRDtFQUNFZixFQUFFLEVBQUUsS0FBSztFQUNUUCxJQUFJLEVBQUUsS0FBSztFQUNYUSxJQUFJLEVBQUUsY0FBYztFQUNwQkMsT0FBTyxFQUFFLFFBQVE7RUFDakJDLFNBQVMsRUFBRSxRQUFRO0VBQ25CQyxVQUFVLEVBQUUsT0FBTztFQUNuQkMsTUFBTSxFQUFFLENBQ05oQixLQUFLLENBQUMsS0FBSyxFQUFFLEtBQUssRUFBRSxTQUFTLEVBQUUsbUJBQW1CLENBQUMsRUFDbkRBLEtBQUssQ0FBQyxRQUFRLEVBQUUsUUFBUSxFQUFFLFNBQVMsRUFBRSxxQkFBcUIsQ0FBQyxFQUMzREEsS0FBSyxDQUFDLE9BQU8sRUFBRSxPQUFPLEVBQUUsU0FBUyxFQUFFLGVBQWUsQ0FBQyxDQUNwRDtFQUNEaUIsUUFBUSxFQUFFLENBQ1JaLEdBQUcsQ0FBQyxDQUFDLEVBQUUsQ0FBQyxFQUFFLFVBQVUsRUFBRSxpQkFBaUIsQ0FBQyxFQUN4Q0EsR0FBRyxDQUFDLENBQUMsRUFBRSxDQUFDLEVBQUUsV0FBVyxFQUFFLGlCQUFpQixDQUFDLEVBQ3pDQSxHQUFHLENBQUMsQ0FBQyxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsbUJBQW1CLENBQUMsRUFDM0NBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFdBQVcsRUFBRSxvQkFBb0IsQ0FBQyxFQUM5Q0EsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsVUFBVSxFQUFFLGlCQUFpQixDQUFDLENBQzNDO0VBQ0RhLFNBQVMsRUFBRTtJQUNUQyxJQUFJLEVBQUUsaUZBQWlGO0lBQ3ZGVyxJQUFJLEVBQUU7RUFDUixDQUFDO0VBQ0RSLEtBQUssRUFBRTtJQUNMQyxPQUFPLEVBQUUsMkNBQTJDO0lBQ3BEQyxHQUFHLEVBQUUsMERBQTBEO0lBQy9EQyxPQUFPLEVBQUUscURBQXFEO0lBQzlEQyxLQUFLLEVBQUU7RUFDVDtBQUNGLENBQUMsRUFDRDtFQUNFZixFQUFFLEVBQUUsTUFBTTtFQUNWUCxJQUFJLEVBQUUsTUFBTTtFQUNaUSxJQUFJLEVBQUUsaUJBQWlCO0VBQ3ZCQyxPQUFPLEVBQUUsUUFBUTtFQUNqQkMsU0FBUyxFQUFFLFFBQVE7RUFDbkJDLFVBQVUsRUFBRSxLQUFLO0VBQ2pCQyxNQUFNLEVBQUUsQ0FDTmhCLEtBQUssQ0FBQyxLQUFLLEVBQUUsS0FBSyxFQUFFLFNBQVMsRUFBRSxlQUFlLENBQUMsRUFDL0NBLEtBQUssQ0FBQyxRQUFRLEVBQUUsT0FBTyxFQUFFLFNBQVMsRUFBRSxjQUFjLENBQUMsRUFDbkRBLEtBQUssQ0FBQyxPQUFPLEVBQUUsT0FBTyxFQUFFLFNBQVMsRUFBRSxhQUFhLENBQUMsQ0FDbEQ7RUFDRGlCLFFBQVEsRUFBRSxDQUNSWixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLFNBQVMsRUFBRSxrQkFBa0IsQ0FBQyxFQUN6Q0EsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsTUFBTSxFQUFFLHNCQUFzQixDQUFDLEVBQzNDQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxRQUFRLEVBQUUsdUNBQXVDLENBQUMsRUFDOURBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFVBQVUsRUFBRSxpQkFBaUIsQ0FBQyxDQUMzQztFQUNEMEIsT0FBTyxFQUFFLENBQ1AxQixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLFFBQVEsRUFBRSx1Q0FBdUMsQ0FBQyxFQUM3REEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsWUFBWSxFQUFFLHFDQUFxQyxDQUFDLEVBQ2hFQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsQ0FDM0M7RUFDRGEsU0FBUyxFQUFFO0lBQ1RjLElBQUksRUFBRSw0RUFBNEU7SUFDbEZDLEdBQUcsRUFBRSwyRkFBMkY7SUFDaEdOLElBQUksRUFBRTtFQUNSLENBQUM7RUFDREwsS0FBSyxFQUFFO0lBQ0xDLE9BQU8sRUFBRSxtRUFBbUU7SUFDNUVDLEdBQUcsRUFBRSwwREFBMEQ7SUFDL0RDLE9BQU8sRUFBRSwrREFBK0Q7SUFDeEVDLEtBQUssRUFBRTtFQUNUO0FBQ0YsQ0FBQyxFQUNEO0VBQ0VmLEVBQUUsRUFBRSxPQUFPO0VBQ1hQLElBQUksRUFBRSxPQUFPO0VBQ2JRLElBQUksRUFBRSwwQkFBMEI7RUFDaENDLE9BQU8sRUFBRSxRQUFRO0VBQ2pCQyxTQUFTLEVBQUUsUUFBUTtFQUNuQkMsVUFBVSxFQUFFLE9BQU87RUFDbkJDLE1BQU0sRUFBRSxDQUNOaEIsS0FBSyxDQUFDLE9BQU8sRUFBRSxPQUFPLEVBQUUsU0FBUyxFQUFFLHlCQUF5QixDQUFDLEVBQzdEQSxLQUFLLENBQUMsT0FBTyxFQUFFLE9BQU8sRUFBRSxTQUFTLEVBQUUsb0JBQW9CLENBQUMsRUFDeERBLEtBQUssQ0FBQyxXQUFXLEVBQUUsV0FBVyxFQUFFLFNBQVMsRUFBRSxjQUFjLENBQUMsQ0FDM0Q7RUFDRGlCLFFBQVEsRUFBRSxDQUNSWixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLFVBQVUsRUFBRSxpQ0FBaUMsQ0FBQyxFQUN6REEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsTUFBTSxFQUFFLGlDQUFpQyxDQUFDLEVBQ3REQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsQ0FDM0M7RUFDRDBCLE9BQU8sRUFBRSxDQUNQMUIsR0FBRyxDQUFDLENBQUMsRUFBRSxFQUFFLEVBQUUsVUFBVSxFQUFFLGlCQUFpQixDQUFDLEVBQ3pDQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUscUNBQXFDLENBQUMsRUFDOURBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFlBQVksRUFBRSxzQ0FBc0MsQ0FBQyxFQUNqRUEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsVUFBVSxFQUFFLGlCQUFpQixDQUFDLENBQzNDO0VBQ0RhLFNBQVMsRUFBRTtJQUNUUyxJQUFJLEVBQUUsK0dBQStHO0lBQ3JITSxHQUFHLEVBQUUsZ0dBQWdHO0lBQ3JHZCxJQUFJLEVBQUU7RUFDUixDQUFDO0VBQ0RHLEtBQUssRUFBRTtJQUNMQyxPQUFPLEVBQUUsNkVBQTZFO0lBQ3RGQyxHQUFHLEVBQUUsaUVBQWlFO0lBQ3RFQyxPQUFPLEVBQUUsc0RBQXNEO0lBQy9EQyxLQUFLLEVBQUU7RUFDVDtBQUNGLENBQUMsRUFDRDtFQUNFZixFQUFFLEVBQUUsTUFBTTtFQUNWUCxJQUFJLEVBQUUsTUFBTTtFQUNaUSxJQUFJLEVBQUUsZ0NBQWdDO0VBQ3RDQyxPQUFPLEVBQUUsUUFBUTtFQUNqQkMsU0FBUyxFQUFFLFFBQVE7RUFDbkJDLFVBQVUsRUFBRSxPQUFPO0VBQ25CQyxNQUFNLEVBQUUsQ0FDTmhCLEtBQUssQ0FBQyxLQUFLLEVBQUUsS0FBSyxFQUFFLFNBQVMsRUFBRSxvQkFBb0IsQ0FBQyxFQUNwREEsS0FBSyxDQUFDLFFBQVEsRUFBRSxRQUFRLEVBQUUsU0FBUyxFQUFFLGVBQWUsQ0FBQyxFQUNyREEsS0FBSyxDQUFDLE9BQU8sRUFBRSxPQUFPLEVBQUUsU0FBUyxFQUFFLGlCQUFpQixDQUFDLEVBQ3JEQSxLQUFLLENBQUMsS0FBSyxFQUFFLEtBQUssRUFBRSxTQUFTLEVBQUUsa0JBQWtCLENBQUMsQ0FDbkQ7RUFDRGlCLFFBQVEsRUFBRSxDQUNSWixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLFFBQVEsRUFBRSxtQ0FBbUMsQ0FBQyxFQUN6REEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsU0FBUyxFQUFFLDZCQUE2QixDQUFDLEVBQ3JEQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxNQUFNLEVBQUUsMENBQTBDLENBQUMsRUFDL0RBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFVBQVUsRUFBRSxpQkFBaUIsQ0FBQyxDQUMzQztFQUNEMEIsT0FBTyxFQUFFLENBQ1AxQixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLFFBQVEsRUFBRSxvREFBb0QsQ0FBQyxFQUMxRUEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsV0FBVyxFQUFFLDRCQUE0QixDQUFDLEVBQ3REQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsQ0FDM0M7RUFDRGEsU0FBUyxFQUFFO0lBQ1RjLElBQUksRUFBRSwwRUFBMEU7SUFDaEZiLElBQUksRUFBRSx3RkFBd0Y7SUFDOUZXLElBQUksRUFBRTtFQUNSLENBQUM7RUFDRFIsS0FBSyxFQUFFO0lBQ0xDLE9BQU8sRUFBRSwwRUFBMEU7SUFDbkZDLEdBQUcsRUFBRSxzREFBc0Q7SUFDM0RDLE9BQU8sRUFBRSx3RUFBd0U7SUFDakZDLEtBQUssRUFBRTtFQUNUO0FBQ0YsQ0FBQyxFQUNEO0VBQ0VmLEVBQUUsRUFBRSxLQUFLO0VBQ1RQLElBQUksRUFBRSxLQUFLO0VBQ1hRLElBQUksRUFBRSx5Q0FBeUM7RUFDL0NDLE9BQU8sRUFBRSxRQUFRO0VBQ2pCQyxTQUFTLEVBQUUsUUFBUTtFQUNuQkMsVUFBVSxFQUFFLEtBQUs7RUFDakJDLE1BQU0sRUFBRSxDQUNOaEIsS0FBSyxDQUFDLEtBQUssRUFBRSxLQUFLLEVBQUUsU0FBUyxFQUFFLDZCQUE2QixDQUFDLEVBQzdEQSxLQUFLLENBQUMsUUFBUSxFQUFFLE9BQU8sRUFBRSxTQUFTLEVBQUUsWUFBWSxDQUFDLEVBQ2pEQSxLQUFLLENBQUMsT0FBTyxFQUFFLE9BQU8sRUFBRSxTQUFTLEVBQUUsYUFBYSxDQUFDLEVBQ2pEQSxLQUFLLENBQUMsVUFBVSxFQUFFLFdBQVcsRUFBRSxTQUFTLEVBQUUsd0JBQXdCLENBQUMsQ0FDcEU7RUFDRGlCLFFBQVEsRUFBRSxDQUNSWixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLFlBQVksRUFBRSw4Q0FBOEMsQ0FBQyxFQUN4RUEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsVUFBVSxFQUFFLDZDQUE2QyxDQUFDLEVBQ3RFQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxXQUFXLEVBQUUsaUNBQWlDLENBQUMsRUFDM0RBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFVBQVUsRUFBRSxpQkFBaUIsQ0FBQyxDQUMzQztFQUNEMEIsT0FBTyxFQUFFLENBQ1AxQixHQUFHLENBQUMsQ0FBQyxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDekNBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFVBQVUsRUFBRSxzQ0FBc0MsQ0FBQyxFQUMvREEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsUUFBUSxFQUFFLDZDQUE2QyxDQUFDLEVBQ3BFQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsQ0FDM0M7RUFDRGEsU0FBUyxFQUFFO0lBQ1RFLEtBQUssRUFBRSxtR0FBbUc7SUFDMUdDLElBQUksRUFBRSxtR0FBbUc7SUFDekdGLElBQUksRUFBRTtFQUNSLENBQUM7RUFDREcsS0FBSyxFQUFFO0lBQ0xDLE9BQU8sRUFBRSxxRkFBcUY7SUFDOUZDLEdBQUcsRUFBRSwrRUFBK0U7SUFDcEZDLE9BQU8sRUFBRSx1RUFBdUU7SUFDaEZDLEtBQUssRUFBRTtFQUNUO0FBQ0YsQ0FBQyxFQUNEO0VBQ0VmLEVBQUUsRUFBRSxNQUFNO0VBQ1ZQLElBQUksRUFBRSxNQUFNO0VBQ1pRLElBQUksRUFBRSx5QkFBeUI7RUFDL0JDLE9BQU8sRUFBRSxRQUFRO0VBQ2pCQyxTQUFTLEVBQUUsUUFBUTtFQUNuQkMsVUFBVSxFQUFFLE9BQU87RUFDbkJDLE1BQU0sRUFBRSxDQUNOaEIsS0FBSyxDQUFDLE9BQU8sRUFBRSxPQUFPLEVBQUUsU0FBUyxFQUFFLGtCQUFrQixDQUFDLEVBQ3REQSxLQUFLLENBQUMsS0FBSyxFQUFFLEtBQUssRUFBRSxTQUFTLEVBQUUsb0JBQW9CLENBQUMsRUFDcERBLEtBQUssQ0FBQyxRQUFRLEVBQUUsUUFBUSxFQUFFLFNBQVMsRUFBRSxlQUFlLENBQUMsRUFDckRBLEtBQUssQ0FBQyxPQUFPLEVBQUUsT0FBTyxFQUFFLFNBQVMsRUFBRSxtQkFBbUIsQ0FBQyxDQUN4RDtFQUNEaUIsUUFBUSxFQUFFLENBQ1JaLEdBQUcsQ0FBQyxDQUFDLEVBQUUsQ0FBQyxFQUFFLFdBQVcsRUFBRSxnQ0FBZ0MsQ0FBQyxFQUN4REEsR0FBRyxDQUFDLENBQUMsRUFBRSxDQUFDLEVBQUUsV0FBVyxFQUFFLHdDQUF3QyxDQUFDLEVBQ2hFQSxHQUFHLENBQUMsQ0FBQyxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsOEJBQThCLENBQUMsRUFDdERBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLE1BQU0sRUFBRSwwQkFBMEIsQ0FBQyxFQUMvQ0EsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsU0FBUyxFQUFFLDBCQUEwQixDQUFDLENBQ25EO0VBQ0QwQixPQUFPLEVBQUUsQ0FDUDFCLEdBQUcsQ0FBQyxDQUFDLEVBQUUsQ0FBQyxFQUFFLFdBQVcsRUFBRSxnQ0FBZ0MsQ0FBQyxFQUN4REEsR0FBRyxDQUFDLENBQUMsRUFBRSxFQUFFLEVBQUUsV0FBVyxFQUFFLHdDQUF3QyxDQUFDLEVBQ2pFQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsNEJBQTRCLENBQUMsRUFDckRBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFlBQVksRUFBRSx1Q0FBdUMsQ0FBQyxFQUNsRUEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsU0FBUyxFQUFFLDBCQUEwQixDQUFDLENBQ25EO0VBQ0RhLFNBQVMsRUFBRTtJQUNUVyxHQUFHLEVBQUUsMkVBQTJFO0lBQ2hGRCxJQUFJLEVBQUU7RUFDUixDQUFDO0VBQ0ROLEtBQUssRUFBRTtJQUNMQyxPQUFPLEVBQUUsdUVBQXVFO0lBQ2hGQyxHQUFHLEVBQUUsc0VBQXNFO0lBQzNFQyxPQUFPLEVBQUUsa0VBQWtFO0lBQzNFQyxLQUFLLEVBQUU7RUFDVDtBQUNGLENBQUMsRUFDRDtFQUNFZixFQUFFLEVBQUUsTUFBTTtFQUNWUCxJQUFJLEVBQUUsTUFBTTtFQUNaUSxJQUFJLEVBQUUseUJBQXlCO0VBQy9CQyxPQUFPLEVBQUUsUUFBUTtFQUNqQkMsU0FBUyxFQUFFLFFBQVE7RUFDbkJDLFVBQVUsRUFBRSxPQUFPO0VBQ25CQyxNQUFNLEVBQUUsQ0FDTmhCLEtBQUssQ0FBQyxLQUFLLEVBQUUsS0FBSyxFQUFFLFNBQVMsRUFBRSx3QkFBd0IsQ0FBQyxFQUN4REEsS0FBSyxDQUFDLFFBQVEsRUFBRSxRQUFRLEVBQUUsU0FBUyxFQUFFLGdCQUFnQixDQUFDLEVBQ3REQSxLQUFLLENBQUMsT0FBTyxFQUFFLE9BQU8sRUFBRSxTQUFTLEVBQUUsV0FBVyxDQUFDLEVBQy9DQSxLQUFLLENBQUMsS0FBSyxFQUFFLEtBQUssRUFBRSxTQUFTLEVBQUUsbUJBQW1CLENBQUMsQ0FDcEQ7RUFDRGlCLFFBQVEsRUFBRSxDQUNSWixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLFFBQVEsRUFBRSx3Q0FBd0MsQ0FBQyxFQUM5REEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsUUFBUSxFQUFFLHVCQUF1QixDQUFDLEVBQzlDQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxXQUFXLEVBQUUsNENBQTRDLENBQUMsRUFDdEVBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFVBQVUsRUFBRSxpQkFBaUIsQ0FBQyxDQUMzQztFQUNEMEIsT0FBTyxFQUFFLENBQ1AxQixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLFFBQVEsRUFBRSw0QkFBNEIsQ0FBQyxFQUNsREEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsUUFBUSxFQUFFLHVCQUF1QixDQUFDLEVBQzlDQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsQ0FDM0M7RUFDRGEsU0FBUyxFQUFFO0lBQ1RTLElBQUksRUFBRSxzRUFBc0U7SUFDNUVLLElBQUksRUFBRSx5RUFBeUU7SUFDL0VYLElBQUksRUFBRTtFQUNSLENBQUM7RUFDREMsS0FBSyxFQUFFO0lBQ0xDLE9BQU8sRUFBRSw0RUFBNEU7SUFDckZDLEdBQUcsRUFBRSx5RUFBeUU7SUFDOUVDLE9BQU8sRUFBRSw2REFBNkQ7SUFDdEVDLEtBQUssRUFBRTtFQUNUO0FBQ0YsQ0FBQyxFQUNEO0VBQ0VmLEVBQUUsRUFBRSxNQUFNO0VBQ1ZQLElBQUksRUFBRSxNQUFNO0VBQ1pRLElBQUksRUFBRSxlQUFlO0VBQ3JCQyxPQUFPLEVBQUUsUUFBUTtFQUNqQkMsU0FBUyxFQUFFLFFBQVE7RUFDbkJDLFVBQVUsRUFBRSxLQUFLO0VBQ2pCQyxNQUFNLEVBQUUsQ0FDTmhCLEtBQUssQ0FBQyxLQUFLLEVBQUUsS0FBSyxFQUFFLFNBQVMsRUFBRSw0QkFBNEIsQ0FBQyxFQUM1REEsS0FBSyxDQUFDLFFBQVEsRUFBRSxRQUFRLEVBQUUsU0FBUyxFQUFFLHNCQUFzQixDQUFDLEVBQzVEQSxLQUFLLENBQUMsT0FBTyxFQUFFLE9BQU8sRUFBRSxTQUFTLEVBQUUsV0FBVyxDQUFDLEVBQy9DQSxLQUFLLENBQUMsS0FBSyxFQUFFLEtBQUssRUFBRSxTQUFTLEVBQUUsYUFBYSxDQUFDLENBQzlDO0VBQ0RpQixRQUFRLEVBQUUsQ0FDUlosR0FBRyxDQUFDLENBQUMsRUFBRSxDQUFDLEVBQUUsVUFBVSxFQUFFLGlCQUFpQixDQUFDLEVBQ3hDQSxHQUFHLENBQUMsQ0FBQyxFQUFFLEVBQUUsRUFBRSxRQUFRLEVBQUUsa0NBQWtDLENBQUMsRUFDeERBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFdBQVcsRUFBRSx3Q0FBd0MsQ0FBQyxFQUNsRUEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsWUFBWSxFQUFFLG9DQUFvQyxDQUFDLEVBQy9EQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsQ0FDM0M7RUFDRDBCLE9BQU8sRUFBRSxDQUNQMUIsR0FBRyxDQUFDLENBQUMsRUFBRSxDQUFDLEVBQUUsVUFBVSxFQUFFLGlCQUFpQixDQUFDLEVBQ3hDQSxHQUFHLENBQUMsQ0FBQyxFQUFFLEVBQUUsRUFBRSxRQUFRLEVBQUUseUNBQXlDLENBQUMsRUFDL0RBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFdBQVcsRUFBRSwrQkFBK0IsQ0FBQyxFQUN6REEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsVUFBVSxFQUFFLGlCQUFpQixDQUFDLENBQzNDO0VBQ0RhLFNBQVMsRUFBRTtJQUNUZ0IsSUFBSSxFQUFFLG9GQUFvRjtJQUMxRkMsR0FBRyxFQUFFLGtGQUFrRjtJQUN2RkMsSUFBSSxFQUFFO0VBQ1IsQ0FBQztFQUNEZCxLQUFLLEVBQUU7SUFDTEMsT0FBTyxFQUFFLGlFQUFpRTtJQUMxRUMsR0FBRyxFQUFFLDhEQUE4RDtJQUNuRUMsT0FBTyxFQUFFLHVFQUF1RTtJQUNoRkMsS0FBSyxFQUFFO0VBQ1Q7QUFDRixDQUFDLEVBQ0Q7RUFDRWYsRUFBRSxFQUFFLE1BQU07RUFDVlAsSUFBSSxFQUFFLE1BQU07RUFDWlEsSUFBSSxFQUFFLDJCQUEyQjtFQUNqQ0MsT0FBTyxFQUFFLFFBQVE7RUFDakJDLFNBQVMsRUFBRSxRQUFRO0VBQ25CQyxVQUFVLEVBQUUsT0FBTztFQUNuQkMsTUFBTSxFQUFFLENBQ05oQixLQUFLLENBQUMsT0FBTyxFQUFFLE9BQU8sRUFBRSxTQUFTLEVBQUUsb0JBQW9CLENBQUMsRUFDeERBLEtBQUssQ0FBQyxLQUFLLEVBQUUsS0FBSyxFQUFFLFNBQVMsRUFBRSxpQkFBaUIsQ0FBQyxFQUNqREEsS0FBSyxDQUFDLFFBQVEsRUFBRSxRQUFRLEVBQUUsU0FBUyxFQUFFLG1CQUFtQixDQUFDLEVBQ3pEQSxLQUFLLENBQUMsT0FBTyxFQUFFLE9BQU8sRUFBRSxTQUFTLEVBQUUsb0JBQW9CLENBQUMsQ0FDekQ7RUFDRGlCLFFBQVEsRUFBRSxDQUNSWixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLFlBQVksRUFBRSw0QkFBNEIsQ0FBQyxFQUN0REEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsU0FBUyxFQUFFLHFDQUFxQyxDQUFDLEVBQzdEQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxRQUFRLEVBQUUsaUNBQWlDLENBQUMsRUFDeERBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFVBQVUsRUFBRSxpQkFBaUIsQ0FBQyxDQUMzQztFQUNEMEIsT0FBTyxFQUFFLENBQ1AxQixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLFlBQVksRUFBRSxvQ0FBb0MsQ0FBQyxFQUM5REEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsU0FBUyxFQUFFLDJCQUEyQixDQUFDLEVBQ25EQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsQ0FDM0M7RUFDRGEsU0FBUyxFQUFFO0lBQ1RtQixJQUFJLEVBQUUsNEVBQTRFO0lBQ2xGRixHQUFHLEVBQUUscUZBQXFGO0lBQzFGRyxJQUFJLEVBQUU7RUFDUixDQUFDO0VBQ0RoQixLQUFLLEVBQUU7SUFDTEMsT0FBTyxFQUFFLDBFQUEwRTtJQUNuRkMsR0FBRyxFQUFFLHlFQUF5RTtJQUM5RUMsT0FBTyxFQUFFLHVFQUF1RTtJQUNoRkMsS0FBSyxFQUFFO0VBQ1Q7QUFDRixDQUFDLEVBQ0Q7RUFDRWYsRUFBRSxFQUFFLEtBQUs7RUFDVFAsSUFBSSxFQUFFLEtBQUs7RUFDWFEsSUFBSSxFQUFFLDhCQUE4QjtFQUNwQ0MsT0FBTyxFQUFFLFFBQVE7RUFDakJDLFNBQVMsRUFBRSxRQUFRO0VBQ25CQyxVQUFVLEVBQUUsT0FBTztFQUNuQkMsTUFBTSxFQUFFLENBQ05oQixLQUFLLENBQUMsS0FBSyxFQUFFLEtBQUssRUFBRSxTQUFTLEVBQUUsc0JBQXNCLENBQUMsRUFDdERBLEtBQUssQ0FBQyxRQUFRLEVBQUUsUUFBUSxFQUFFLFNBQVMsRUFBRSxzQkFBc0IsQ0FBQyxFQUM1REEsS0FBSyxDQUFDLE9BQU8sRUFBRSxPQUFPLEVBQUUsU0FBUyxFQUFFLGFBQWEsQ0FBQyxFQUNqREEsS0FBSyxDQUFDLFdBQVcsRUFBRSxXQUFXLEVBQUUsU0FBUyxFQUFFLG1CQUFtQixDQUFDLENBQ2hFO0VBQ0RpQixRQUFRLEVBQUUsQ0FDUlosR0FBRyxDQUFDLENBQUMsRUFBRSxDQUFDLEVBQUUsVUFBVSxFQUFFLGlCQUFpQixDQUFDLEVBQ3hDQSxHQUFHLENBQUMsQ0FBQyxFQUFFLEVBQUUsRUFBRSxRQUFRLEVBQUUsNkJBQTZCLENBQUMsRUFDbkRBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFFBQVEsRUFBRSwwQ0FBMEMsQ0FBQyxFQUNqRUEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsTUFBTSxFQUFFLCtCQUErQixDQUFDLEVBQ3BEQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsQ0FDM0M7RUFDRDBCLE9BQU8sRUFBRSxDQUNQMUIsR0FBRyxDQUFDLENBQUMsRUFBRSxFQUFFLEVBQUUsVUFBVSxFQUFFLGlCQUFpQixDQUFDLEVBQ3pDQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxRQUFRLEVBQUUsMENBQTBDLENBQUMsRUFDakVBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFFBQVEsRUFBRSw2QkFBNkIsQ0FBQyxFQUNwREEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsVUFBVSxFQUFFLGlCQUFpQixDQUFDLENBQzNDO0VBQ0RhLFNBQVMsRUFBRTtJQUNUb0IsSUFBSSxFQUFFLDBFQUEwRTtJQUNoRkMsSUFBSSxFQUFFLDhFQUE4RTtJQUNwRkYsSUFBSSxFQUFFO0VBQ1IsQ0FBQztFQUNEZixLQUFLLEVBQUU7SUFDTEMsT0FBTyxFQUFFLHdFQUF3RTtJQUNqRkMsR0FBRyxFQUFFLG9FQUFvRTtJQUN6RUMsT0FBTyxFQUFFLHNFQUFzRTtJQUMvRUMsS0FBSyxFQUFFO0VBQ1Q7QUFDRixDQUFDLEVBQ0Q7RUFDRWYsRUFBRSxFQUFFLE1BQU07RUFDVlAsSUFBSSxFQUFFLE1BQU07RUFDWlEsSUFBSSxFQUFFLG9CQUFvQjtFQUMxQkMsT0FBTyxFQUFFLFFBQVE7RUFDakJDLFNBQVMsRUFBRSxRQUFRO0VBQ25CQyxVQUFVLEVBQUUsS0FBSztFQUNqQkMsTUFBTSxFQUFFLENBQ05oQixLQUFLLENBQUMsS0FBSyxFQUFFLEtBQUssRUFBRSxTQUFTLEVBQUUsc0JBQXNCLENBQUMsRUFDdERBLEtBQUssQ0FBQyxRQUFRLEVBQUUsT0FBTyxFQUFFLFNBQVMsRUFBRSxtQkFBbUIsQ0FBQyxFQUN4REEsS0FBSyxDQUFDLE9BQU8sRUFBRSxPQUFPLEVBQUUsU0FBUyxFQUFFLHNCQUFzQixDQUFDLEVBQzFEQSxLQUFLLENBQUMsS0FBSyxFQUFFLEtBQUssRUFBRSxTQUFTLEVBQUUsaUJBQWlCLENBQUMsQ0FDbEQ7RUFDRGlCLFFBQVEsRUFBRSxDQUNSWixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLFVBQVUsRUFBRSxzQ0FBc0MsQ0FBQyxFQUM5REEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsUUFBUSxFQUFFLHFDQUFxQyxDQUFDLEVBQzVEQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsQ0FDM0M7RUFDRDBCLE9BQU8sRUFBRSxDQUNQMUIsR0FBRyxDQUFDLENBQUMsRUFBRSxFQUFFLEVBQUUsVUFBVSxFQUFFLGlCQUFpQixDQUFDLEVBQ3pDQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsbUNBQW1DLENBQUMsRUFDNURBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFlBQVksRUFBRSx3Q0FBd0MsQ0FBQyxFQUNuRUEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsVUFBVSxFQUFFLGlCQUFpQixDQUFDLENBQzNDO0VBQ0RhLFNBQVMsRUFBRTtJQUNUb0IsSUFBSSxFQUFFLHFGQUFxRjtJQUMzRkYsSUFBSSxFQUFFLDhFQUE4RTtJQUNwRmhCLEtBQUssRUFBRTtFQUNULENBQUM7RUFDREUsS0FBSyxFQUFFO0lBQ0xDLE9BQU8sRUFBRSxxRUFBcUU7SUFDOUVDLEdBQUcsRUFBRSxvREFBb0Q7SUFDekRDLE9BQU8sRUFBRSx3RUFBd0U7SUFDakZDLEtBQUssRUFBRTtFQUNUO0FBQ0YsQ0FBQyxFQUNEO0VBQ0VmLEVBQUUsRUFBRSxNQUFNO0VBQ1ZQLElBQUksRUFBRSxNQUFNO0VBQ1pRLElBQUksRUFBRSxjQUFjO0VBQ3BCQyxPQUFPLEVBQUUsUUFBUTtFQUNqQkMsU0FBUyxFQUFFLFFBQVE7RUFDbkJDLFVBQVUsRUFBRSxPQUFPO0VBQ25CQyxNQUFNLEVBQUUsQ0FDTmhCLEtBQUssQ0FBQyxLQUFLLEVBQUUsS0FBSyxFQUFFLFNBQVMsRUFBRSwwQkFBMEIsQ0FBQyxFQUMxREEsS0FBSyxDQUFDLFFBQVEsRUFBRSxRQUFRLEVBQUUsU0FBUyxFQUFFLG9CQUFvQixDQUFDLEVBQzFEQSxLQUFLLENBQUMsT0FBTyxFQUFFLE9BQU8sRUFBRSxTQUFTLEVBQUUsbUJBQW1CLENBQUMsRUFDdkRBLEtBQUssQ0FBQyxXQUFXLEVBQUUsV0FBVyxFQUFFLFNBQVMsRUFBRSxhQUFhLENBQUMsQ0FDMUQ7RUFDRGlCLFFBQVEsRUFBRSxDQUNSWixHQUFHLENBQUMsQ0FBQyxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDekNBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLE1BQU0sRUFBRSw0Q0FBNEMsQ0FBQyxFQUNqRUEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsWUFBWSxFQUFFLG1DQUFtQyxDQUFDLEVBQzlEQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsQ0FDM0M7RUFDRDBCLE9BQU8sRUFBRSxDQUNQMUIsR0FBRyxDQUFDLENBQUMsRUFBRSxFQUFFLEVBQUUsVUFBVSxFQUFFLGlCQUFpQixDQUFDLEVBQ3pDQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxNQUFNLEVBQUUsc0NBQXNDLENBQUMsRUFDM0RBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFlBQVksRUFBRSxxQ0FBcUMsQ0FBQyxFQUNoRUEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsVUFBVSxFQUFFLGlCQUFpQixDQUFDLENBQzNDO0VBQ0RhLFNBQVMsRUFBRTtJQUNUbUIsSUFBSSxFQUFFLHdFQUF3RTtJQUM5RUwsSUFBSSxFQUFFLHlFQUF5RTtJQUMvRU8sSUFBSSxFQUFFO0VBQ1IsQ0FBQztFQUNEakIsS0FBSyxFQUFFO0lBQ0xDLE9BQU8sRUFBRSxxRUFBcUU7SUFDOUVDLEdBQUcsRUFBRSxxRUFBcUU7SUFDMUVDLE9BQU8sRUFBRSw0RUFBNEU7SUFDckZDLEtBQUssRUFBRTtFQUNUO0FBQ0YsQ0FBQyxFQUNEO0VBQ0VmLEVBQUUsRUFBRSxNQUFNO0VBQ1ZQLElBQUksRUFBRSxNQUFNO0VBQ1pRLElBQUksRUFBRSw4QkFBOEI7RUFDcENDLE9BQU8sRUFBRSxRQUFRO0VBQ2pCQyxTQUFTLEVBQUUsUUFBUTtFQUNuQkMsVUFBVSxFQUFFLE9BQU87RUFDbkJDLE1BQU0sRUFBRSxDQUNOaEIsS0FBSyxDQUFDLE9BQU8sRUFBRSxPQUFPLEVBQUUsU0FBUyxFQUFFLHNCQUFzQixDQUFDLEVBQzFEQSxLQUFLLENBQUMsS0FBSyxFQUFFLEtBQUssRUFBRSxTQUFTLEVBQUUsNEJBQTRCLENBQUMsRUFDNURBLEtBQUssQ0FBQyxRQUFRLEVBQUUsUUFBUSxFQUFFLFNBQVMsRUFBRSx5QkFBeUIsQ0FBQyxFQUMvREEsS0FBSyxDQUFDLE9BQU8sRUFBRSxPQUFPLEVBQUUsU0FBUyxFQUFFLGtCQUFrQixDQUFDLEVBQ3REQSxLQUFLLENBQUMsV0FBVyxFQUFFLFdBQVcsRUFBRSxTQUFTLEVBQUUsaUJBQWlCLENBQUMsQ0FDOUQ7RUFDRGlCLFFBQVEsRUFBRSxDQUNSWixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLFVBQVUsRUFBRSw0Q0FBNEMsQ0FBQyxFQUNwRUEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsV0FBVyxFQUFFLHVDQUF1QyxDQUFDLEVBQ2pFQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxNQUFNLEVBQUUsbUNBQW1DLENBQUMsRUFDeERBLEdBQUcsQ0FBQyxFQUFFLEVBQUUsRUFBRSxFQUFFLFVBQVUsRUFBRSxpQkFBaUIsQ0FBQyxDQUMzQztFQUNEMEIsT0FBTyxFQUFFLENBQ1AxQixHQUFHLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsRUFDeENBLEdBQUcsQ0FBQyxDQUFDLEVBQUUsRUFBRSxFQUFFLFVBQVUsRUFBRSwwQ0FBMEMsQ0FBQyxFQUNsRUEsR0FBRyxDQUFDLEVBQUUsRUFBRSxFQUFFLEVBQUUsUUFBUSxFQUFFLHNDQUFzQyxDQUFDLEVBQzdEQSxHQUFHLENBQUMsRUFBRSxFQUFFLEVBQUUsRUFBRSxVQUFVLEVBQUUsaUJBQWlCLENBQUMsQ0FDM0M7RUFDRGEsU0FBUyxFQUFFO0lBQ1RpQixHQUFHLEVBQUUsd0VBQXdFO0lBQzdFSSxJQUFJLEVBQUUsOEVBQThFO0lBQ3BGTCxJQUFJLEVBQUU7RUFDUixDQUFDO0VBQ0RaLEtBQUssRUFBRTtJQUNMQyxPQUFPLEVBQUUsdURBQXVEO0lBQ2hFQyxHQUFHLEVBQUUsaUVBQWlFO0lBQ3RFQyxPQUFPLEVBQUUsa0VBQWtFO0lBQzNFQyxLQUFLLEVBQUU7RUFDVDtBQUNGLENBQUMsQ0FDRjtBQUVELE1BQU1jLGFBQWEsR0FBSUMsSUFBWSxJQUFhO0VBQzlDLElBQUksQ0FBQ0MsTUFBTSxDQUFDQyxRQUFRLENBQUNGLElBQUksQ0FBQyxFQUFFLE9BQU8sQ0FBQztFQUNwQyxPQUFPLENBQUVBLElBQUksR0FBRyxFQUFFLEdBQUksRUFBRSxJQUFJLEVBQUU7QUFDaEMsQ0FBQztBQUVELE9BQU8sU0FBU0csT0FBT0EsQ0FBQ2pDLEVBQVUsRUFBdUI7RUFDdkQsT0FBT0QsU0FBUyxDQUFDbUMsSUFBSSxDQUFDQyxHQUFHLElBQUlBLEdBQUcsQ0FBQ25DLEVBQUUsS0FBS0EsRUFBRSxDQUFDO0FBQzdDOztBQUVBO0FBQ0EsT0FBTyxTQUFTb0MsWUFBWUEsQ0FBQ0MsUUFBZ0IsRUFBVztFQUN0RCxJQUFJLENBQUNOLE1BQU0sQ0FBQ0MsUUFBUSxDQUFDSyxRQUFRLENBQUMsRUFBRSxPQUFPLEtBQUs7RUFDNUMsTUFBTXhCLEdBQUcsR0FBR3lCLElBQUksQ0FBQ0MsS0FBSyxDQUFDRixRQUFRLENBQUMsR0FBRyxDQUFDO0VBQ3BDLE9BQU94QixHQUFHLElBQUksQ0FBQztBQUNqQjs7QUFFQTtBQUNBO0FBQ0EsT0FBTyxTQUFTMkIsU0FBU0EsQ0FBQ0wsR0FBWSxFQUFFTCxJQUFZLEVBQUVPLFFBQWlCLEVBQW1CO0VBQ3hGLE1BQU1JLENBQUMsR0FBR1osYUFBYSxDQUFDQyxJQUFJLENBQUM7RUFDN0IsTUFBTVksS0FBSyxHQUFHTCxRQUFRLEtBQUtNLFNBQVMsSUFBSVAsWUFBWSxDQUFDQyxRQUFRLENBQUMsSUFBSUYsR0FBRyxDQUFDZixPQUFPLEdBQUdlLEdBQUcsQ0FBQ2YsT0FBTyxHQUFHZSxHQUFHLENBQUM3QixRQUFRO0VBQzFHLE1BQU1zQyxLQUFLLEdBQUdGLEtBQUssQ0FBQ1IsSUFBSSxDQUFDVyxPQUFPLElBQUlKLENBQUMsSUFBSUksT0FBTyxDQUFDbEQsSUFBSSxJQUFJOEMsQ0FBQyxHQUFHSSxPQUFPLENBQUNqRCxFQUFFLENBQUM7RUFDeEU7RUFDQTtFQUNBLE9BQU9nRCxLQUFLLGFBQUxBLEtBQUssY0FBTEEsS0FBSyxHQUFJRixLQUFLLENBQUMsQ0FBQyxDQUFDO0FBQzFCO0FBRUEsT0FBTyxTQUFTSSxPQUFPQSxDQUFDWCxHQUFZLEVBQUVMLElBQVksRUFBRU8sUUFBaUIsRUFBYTtFQUNoRixPQUFPL0QsV0FBVyxDQUFDa0UsU0FBUyxDQUFDTCxHQUFHLEVBQUVMLElBQUksRUFBRU8sUUFBUSxDQUFDLENBQUN4QyxLQUFLLENBQUM7QUFDMUQ7O0FBRUE7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTs7QUFHQSxNQUFNa0QsY0FBMEUsR0FBRyxDQUNqRjtFQUFFN0QsSUFBSSxFQUFFO0lBQUVWLENBQUMsRUFBRSxDQUFDLEdBQUc7SUFBRUMsQ0FBQyxFQUFFLENBQUM7RUFBRSxDQUFDO0VBQUV1RSxRQUFRLEVBQUVDLENBQUMsSUFBSUEsQ0FBQyxDQUFDekUsQ0FBQyxHQUFHLENBQUMsR0FBRyxJQUFJeUUsQ0FBQyxDQUFDeEUsQ0FBQyxHQUFHLENBQUMsR0FBRyxJQUFJd0UsQ0FBQyxDQUFDeEUsQ0FBQyxHQUFHO0FBQUksQ0FBQztBQUFJO0FBQ3RGO0VBQUVTLElBQUksRUFBRTtJQUFFVixDQUFDLEVBQUUsR0FBRztJQUFFQyxDQUFDLEVBQUUsQ0FBQztFQUFHLENBQUM7RUFBRXVFLFFBQVEsRUFBRUMsQ0FBQyxJQUFJQSxDQUFDLENBQUN6RSxDQUFDLEdBQUcsR0FBRyxJQUFJeUUsQ0FBQyxDQUFDeEUsQ0FBQyxHQUFHLENBQUMsSUFBSSxJQUFJd0UsQ0FBQyxDQUFDeEUsQ0FBQyxHQUFHLENBQUM7QUFBSSxDQUFDLENBQUc7QUFBQSxDQUN2RjtBQUVELE9BQU8sU0FBU3lFLFdBQVdBLENBQUNyRCxLQUFnQixFQUFFc0QsR0FBYyxFQUFhO0VBQ3ZFLElBQUl0RCxLQUFLLENBQUNYLElBQUksRUFBRTtJQUNkLE1BQU1rRSxNQUFNLEdBQUd2RCxLQUFLLENBQUNyQixDQUFDLEdBQUcsQ0FBQyxHQUFHMkUsR0FBRyxDQUFDM0UsQ0FBQyxHQUFHLENBQUMsR0FBRyxHQUFHMkUsR0FBRyxDQUFDM0UsQ0FBQyxHQUFHLEdBQUc7SUFDdkQsTUFBTTZFLFlBQVksR0FBR2YsSUFBSSxDQUFDZ0IsS0FBSyxDQUFDSCxHQUFHLENBQUMzRSxDQUFDLEdBQUdxQixLQUFLLENBQUNYLElBQUksQ0FBQ1YsQ0FBQyxFQUFFMkUsR0FBRyxDQUFDMUUsQ0FBQyxHQUFHb0IsS0FBSyxDQUFDWCxJQUFJLENBQUNULENBQUMsQ0FBQztJQUMzRSxJQUFJLENBQUMyRSxNQUFNLElBQUlDLFlBQVksR0FBRyxHQUFHLEVBQUUsT0FBT3hELEtBQUssQ0FBQ1gsSUFBSTtJQUNwRCxPQUFPVyxLQUFLO0VBQ2Q7RUFDQTtFQUNBLEtBQUssTUFBTTtJQUFFWCxJQUFJO0lBQUU4RDtFQUFTLENBQUMsSUFBSUQsY0FBYyxFQUFFO0lBQy9DLElBQUlDLFFBQVEsQ0FBQ0csR0FBRyxDQUFDLElBQUliLElBQUksQ0FBQ2dCLEtBQUssQ0FBQ0gsR0FBRyxDQUFDM0UsQ0FBQyxHQUFHVSxJQUFJLENBQUNWLENBQUMsRUFBRTJFLEdBQUcsQ0FBQzFFLENBQUMsR0FBR1MsSUFBSSxDQUFDVCxDQUFDLENBQUMsR0FBRyxHQUFHLEVBQUUsT0FBT1MsSUFBSTtFQUNwRjtFQUNBLE9BQU9XLEtBQUs7QUFDZDs7QUFFQTtBQUNBLE9BQU8sU0FBUzBELFVBQVVBLENBQUNwQixHQUFZLEVBQUVxQixPQUFlLEVBQWlCO0VBQUEsSUFBQUMscUJBQUEsRUFBQUMsY0FBQTtFQUN2RSxRQUFBRCxxQkFBQSxJQUFBQyxjQUFBLEdBQU92QixHQUFHLENBQUM1QixTQUFTLGNBQUFtRCxjQUFBLHVCQUFiQSxjQUFBLENBQWdCRixPQUFPLENBQUMsY0FBQUMscUJBQUEsY0FBQUEscUJBQUEsR0FBSSxJQUFJO0FBQ3pDOztBQUVBO0FBQ0EsT0FBTyxTQUFTRSxNQUFNQSxDQUFDeEIsR0FBWSxFQUFFTCxJQUFZLEVBQVU7RUFDekQsTUFBTVcsQ0FBQyxHQUFHWixhQUFhLENBQUNDLElBQUksQ0FBQztFQUM3QixJQUFJVyxDQUFDLElBQUksQ0FBQyxJQUFJQSxDQUFDLEdBQUcsRUFBRSxFQUFFLE9BQU9OLEdBQUcsQ0FBQ3hCLEtBQUssQ0FBQ0MsT0FBTztFQUM5QyxJQUFJNkIsQ0FBQyxJQUFJLEVBQUUsSUFBSUEsQ0FBQyxHQUFHLEVBQUUsRUFBRSxPQUFPTixHQUFHLENBQUN4QixLQUFLLENBQUNFLEdBQUc7RUFDM0MsSUFBSTRCLENBQUMsSUFBSSxFQUFFLElBQUlBLENBQUMsR0FBRyxFQUFFLEVBQUUsT0FBT04sR0FBRyxDQUFDeEIsS0FBSyxDQUFDRyxPQUFPO0VBQy9DLE9BQU9xQixHQUFHLENBQUN4QixLQUFLLENBQUNJLEtBQUs7QUFDeEI7O0FBRUE7QUFDQSxPQUFPLFNBQVM2QyxjQUFjQSxDQUFDekIsR0FBWSxFQUFFTCxJQUFZLEVBQVU7RUFDakUsTUFBTVcsQ0FBQyxHQUFHWixhQUFhLENBQUNDLElBQUksQ0FBQztFQUM3QixNQUFNZSxPQUFPLEdBQUdMLFNBQVMsQ0FBQ0wsR0FBRyxFQUFFTSxDQUFDLENBQUM7RUFDakMsT0FBT0ksT0FBTyxDQUFDakQsRUFBRSxJQUFJLEVBQUUsR0FBRyxDQUFDLEdBQUdpRCxPQUFPLENBQUNqRCxFQUFFO0FBQzFDO0FBRUEsU0FBU2lFLFlBQVlBLENBQUNuQixLQUF3QixFQUFXO0VBQ3ZELE1BQU1vQixNQUFNLEdBQUcsQ0FBQyxHQUFHcEIsS0FBSyxDQUFDLENBQUNxQixJQUFJLENBQUMsQ0FBQ0MsQ0FBQyxFQUFFQyxDQUFDLEtBQUtELENBQUMsQ0FBQ3JFLElBQUksR0FBR3NFLENBQUMsQ0FBQ3RFLElBQUksQ0FBQztFQUN6RCxJQUFJbUUsTUFBTSxDQUFDSSxNQUFNLEtBQUssQ0FBQyxFQUFFLE9BQU8sS0FBSztFQUNyQyxJQUFJQyxNQUFNLEdBQUcsQ0FBQztFQUNkLEtBQUssTUFBTXRCLE9BQU8sSUFBSWlCLE1BQU0sRUFBRTtJQUM1QixJQUFJakIsT0FBTyxDQUFDbEQsSUFBSSxLQUFLd0UsTUFBTSxJQUFJdEIsT0FBTyxDQUFDakQsRUFBRSxJQUFJaUQsT0FBTyxDQUFDbEQsSUFBSSxFQUFFLE9BQU8sS0FBSztJQUN2RSxJQUFJLEVBQUVrRCxPQUFPLENBQUNoRCxLQUFLLElBQUl2QixXQUFXLENBQUMsRUFBRSxPQUFPLEtBQUs7SUFDakQ2RixNQUFNLEdBQUd0QixPQUFPLENBQUNqRCxFQUFFO0VBQ3JCO0VBQ0EsT0FBT3VFLE1BQU0sS0FBSyxFQUFFO0FBQ3RCOztBQUVBO0FBQ0EsT0FBTyxTQUFTQyxrQkFBa0JBLENBQUNqQyxHQUFZLEVBQVc7RUFDeEQsT0FBTzBCLFlBQVksQ0FBQzFCLEdBQUcsQ0FBQzdCLFFBQVEsQ0FBQyxLQUFLLENBQUM2QixHQUFHLENBQUNmLE9BQU8sSUFBSXlDLFlBQVksQ0FBQzFCLEdBQUcsQ0FBQ2YsT0FBTyxDQUFDLENBQUM7QUFDbEYiLCJpZ25vcmVMaXN0IjpbXX0=