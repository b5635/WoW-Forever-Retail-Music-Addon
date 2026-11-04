-- Retail Music: adds retail's music to Forever's zones without replacing Forever's.
--
-- Each place has a pool: retail's tracks for it (official), my theme picks
-- (suggested), its category's tracks (subzones that play the same Forever music share
-- a category) and Forever's own tracks. A shuffle plays from all of them, weighted
-- by the mix setting. Where there's nothing to add, the addon stops and the game
-- plays its music as usual.
--
-- PlayMusic loops its track, so the addon times each one and starts the next.
-- It takes a file path or, for the game's own music, a file ID. StopMusic hands
-- the music back to the game, which would start playing at once, so a silent
-- file plays during the gaps between tracks.

local ADDON, ns = ...

local PREFIX = "|cff66ccffRetail Music|r: "
local MUSIC_PATH = "Sound\\Music\\"  -- from the game's folder, not the addon's: _forever_\sound\music
local SILENCE = "Interface\\AddOns\\" .. ADDON .. "\\media\\silence.mp3"
local VOLUME = "Sound_MusicVolume"

local DEFAULTS = {
    enabled = true,
    mix = 50,            -- percent chance the next track is retail's, not Forever's
    suggestions = true,  -- use the theme picks from mapping/suggestions.csv
    suggestShare = 35,   -- of retail's turns, percent that go to a suggestion when both exist
    categories = true,   -- use the groups from mapping/categories.csv
    categoryShare = 30,  -- of retail's turns, percent that go to the category when others exist
    gap = "auto",        -- seconds of silence between tracks; auto follows the game's setting
    fade = 1.5,          -- seconds to fade out and in again; 0 = cut
    switchDelay = 4,     -- seconds in a new place before the music changes
    announce = false,    -- print each new track in chat
    zoneMusic = false,   -- subzones with music of their own also play their zone's
    uncategorized = true,  -- the same, for subzones outside any category
}
local AUTO_GAP_MIN, AUTO_GAP_MAX = 180, 300  -- retail's silence, when the game asks for one
local MANUAL_GAP = 60                        -- the gap set when it stops being automatic
local RECENT = 6                             -- how many tracks must pass before one repeats
local NATIVE_LENGTH = 180                    -- a Forever track of unknown length

local db

local function Print(msg)
    print(PREFIX .. msg)
end

-------------------------------------------------------------------------------
-- Secret values (Midnight's engine, also on Forever): tainted code may not test
-- one, but type() and issecretvalue() are legal on it.
-------------------------------------------------------------------------------
local issecret = issecretvalue or function() return false end

local function Text(fn)
    local value = fn and fn()
    if issecret(value) or type(value) ~= "string" then return "" end
    return value
end

local function Truthy(value)
    if issecret(value) then return false end
    return value and true or false
end

-------------------------------------------------------------------------------
-- Fading. PlayMusic and StopMusic cut at once, so a change turns the music volume
-- down, swaps at silence and turns it back up. The player's volume is kept in the
-- saved settings during a fade, so a crash midway can't leave it low; if they move
-- the slider during one, the fade gives way.
-------------------------------------------------------------------------------
local fader = CreateFrame("Frame")
fader:Hide()
local heard            -- what PlayMusic last started; nil while the game's music plays
local nextPlay         -- what to swap to at silence
local swapping = false
local level = 1
local direction        -- -1 out, 1 in
local userText, userLevel, lastSet

local function Apply(play)
    if play then PlayMusic(play) else StopMusic() end
    heard = play
end

local function SetVolume(text)
    local ok, result = pcall(C_CVar.SetCVar, VOLUME, text)
    return ok and result ~= false
end

local function RestoreVolume()
    if db and db.fadeVolume and not userText and SetVolume(db.fadeVolume) then db.fadeVolume = nil end
end

local function EndFade()
    if swapping then
        Apply(nextPlay)
        swapping = false
    end
    if userText and SetVolume(userText) then db.fadeVolume = nil end
    userText, userLevel, lastSet = nil, nil, nil
    level, direction = 1, nil
    fader:Hide()
end

local function SetLevel(value)
    level = value
    lastSet = userLevel * value
    if not SetVolume(("%.3f"):format(lastSet)) then EndFade() end
end

local function BeginFade()
    if userText then return true end
    RestoreVolume()
    if db.fadeVolume then return false end
    local text = C_CVar.GetCVar(VOLUME)
    local value = tonumber(text)
    if not value then return false end
    userText, userLevel = text, value
    db.fadeVolume = text
    level = 1
    fader:Show()
    return true
end

-- Changes to play (nil: the game's own music). restart: start it over even if it's
-- what plays now, as a loading screen can end the music.
local function FadeTo(play, restart)
    if (db.fade or 0) <= 0 or not BeginFade() then
        nextPlay, swapping = play, restart or play ~= heard
        EndFade()
        return
    end
    if restart then
        swapping = false
        SetLevel(0)
        Apply(play)
        if fader:IsShown() then direction = 1 end
    elseif play == heard then
        swapping, direction = false, 1
    else
        nextPlay, swapping, direction = play, true, -1
    end
end

fader:SetScript("OnUpdate", function(_, elapsed)
    local now = tonumber(C_CVar.GetCVar(VOLUME))
    if lastSet and now and math.abs(now - lastSet) > 0.015 then
        -- The player moved the slider, so the slider's value is theirs now.
        userText, userLevel = nil, nil
        db.fadeVolume = nil
        EndFade()
        return
    end
    local step = elapsed / db.fade
    if direction == -1 then
        if level - step > 0 then
            SetLevel(level - step)
        else
            SetLevel(0)
            if fader:IsShown() then
                if swapping then
                    Apply(nextPlay)
                    swapping = false
                end
                direction = 1
            end
        end
    elseif level + step < 1 then
        SetLevel(level + step)
    else
        EndFade()
    end
end)

-------------------------------------------------------------------------------
-- Where the player is, and what that place's pool holds
-------------------------------------------------------------------------------
local zone, sub, minimap = "", "", ""

local function ReadPlace()
    zone = Text(GetRealZoneText)
    if zone == "" then zone = Text(GetZoneText) end
    sub = Text(GetSubZoneText)
    minimap = Text(GetMinimapZoneText)
end

-- List numbers for the place: official, suggested, Forever's; and its category's number.
local function Resolve()
    local z = ns.Zones[zone]
    if not z then return 0, 0, 0, 0 end
    local o, s, n, c = z.o or 0, z.s or 0, z.n or 0, 0
    local here = z.subs and (z.subs[sub] or z.subs[minimap])
    if here then
        if db.zoneMusic or (db.uncategorized and not here.c) then
            -- It replaces only the lists it has, and official music of its own still
            -- doesn't take its zone's suggestions.
            if here.o ~= nil then o, s = here.o, 0 end
            if here.s then s = here.s end
            if here.n then n = here.n end
        elseif here.o ~= nil or here.s or here.n then
            -- A place with music of its own plays only that, as in the game.
            o, s, n = here.o or 0, here.s or 0, here.n or 0
        end
        -- A category adds to whichever it is.
        if here.c then c = here.c end
    end
    if not db.suggestions then s = 0 end
    if not db.categories then c = 0 end
    return o, s, n, c
end

-------------------------------------------------------------------------------
-- Names Data.lua doesn't know, kept once each in the saved settings to report back.
-- A name must hold for two ticks, as text can be stale across a loading screen.
-- A subzone can be absent simply because it has no music of its own.
-------------------------------------------------------------------------------
local lastUnknown

local function Number(fn, ...)
    if not fn then return nil end
    local ok, value = pcall(fn, ...)
    if ok and not issecret(value) and type(value) == "number" then return value end
    return nil
end

local function NoteUnknown()
    local z = ns.Zones[zone]
    local subKnown = z and z.subs and (z.subs[sub] or z.subs[minimap])
    local subNamed = (sub ~= "" and sub ~= zone) or (minimap ~= "" and minimap ~= zone)
    if z and (subKnown or not subNamed) then
        lastUnknown = nil
        return
    end
    local key = zone .. " | " .. sub .. " | " .. minimap
    if key ~= lastUnknown then
        lastUnknown = key
        return
    end
    if db.unknown[key] then return end
    local entry = {
        zone = zone, sub = sub, minimap = minimap,
        zoneKnown = z and true or false,
        zoneText = Text(GetZoneText), realZoneText = Text(GetRealZoneText),
        mapID = C_Map and Number(C_Map.GetBestMapForUnit, "player"),
        date = date("%Y-%m-%d %H:%M"),
    }
    if GetInstanceInfo then
        local ok, _, instanceType, _, _, _, _, _, instanceID = pcall(GetInstanceInfo)
        if ok then
            entry.instanceType = not issecret(instanceType) and instanceType or nil
            entry.instanceID = not issecret(instanceID) and instanceID or nil
        end
    end
    db.unknown[key] = entry
end

local function RetailEntry(index, kind)
    local track = ns.Tracks[index]
    return { id = track[1], play = MUSIC_PATH .. track[1]:gsub("/", "\\"), length = track[2],
             label = track[1]:gsub("^.*/", ""), kind = kind }
end

local function NativeEntry(fid)
    return { id = fid, play = fid, length = ns.Native[fid] or NATIVE_LENGTH,
             label = "Forever's track " .. fid, kind = "Forever" }
end

local function CategoryList(c)
    local category = ns.Categories[c]
    return category and ns.Lists[category.list] or {}
end

local function BuildPool(o, s, n, c)
    local pool = { official = {}, suggested = {}, category = {}, forever = {}, has = {} }
    local function add(into, entry)
        into[#into + 1] = entry
        pool.has[entry.id] = true
    end
    for _, index in ipairs(ns.Lists[o] or {}) do add(pool.official, RetailEntry(index, "official")) end
    for _, index in ipairs(ns.Lists[s] or {}) do add(pool.suggested, RetailEntry(index, "suggested")) end
    for _, index in ipairs(CategoryList(c)) do add(pool.category, RetailEntry(index, "category")) end
    for _, fid in ipairs(ns.NativeLists[n] or {}) do add(pool.forever, NativeEntry(fid)) end
    return pool
end

-------------------------------------------------------------------------------
-- Choosing and playing
-------------------------------------------------------------------------------
local pool             -- the pool playing from; nil while the game's music plays
local poolKey          -- the lists it's built from
local current          -- the track playing; nil during a gap
local phase            -- "track" or "gap"; nil while the game's music plays
local endsAt = 0
local recent = {}
local missing = {}     -- files the game can't find this session

local function WasRecent(id)
    for _, seen in ipairs(recent) do
        if seen == id then return true end
    end
    return false
end

local function Remember(id)
    table.insert(recent, 1, id)
    recent[RECENT + 1] = nil
end

local function Open(list)
    local out = {}
    for _, entry in ipairs(list) do
        if not db.banned[entry.id] and not missing[entry.id] then out[#out + 1] = entry end
    end
    return out
end

local function Roll(percent)
    return math.random(100) <= percent
end

-- The source is picked first, so that a small list having played recently can't
-- shift the mix: it repeats a track instead.
local function Choose()
    local official, suggested, category = Open(pool.official), Open(pool.suggested), Open(pool.category)
    local forever = Open(pool.forever)
    local retail = official
    if #suggested > 0 and (#official == 0 or Roll(db.suggestShare)) then retail = suggested end
    if #category > 0 and (#retail == 0 or Roll(db.categoryShare)) then retail = category end
    local list = retail
    if #retail == 0 or (#forever > 0 and not Roll(db.mix)) then list = forever end
    if #list == 0 then return nil end
    local fresh = {}
    for _, entry in ipairs(list) do
        if not WasRecent(entry.id) then fresh[#fresh + 1] = entry end
    end
    if #fresh > 0 then list = fresh end
    return list[math.random(#list)]
end

-- Whether the game finds the file. Starting it as a sound reports that, and it's
-- stopped before a frame plays. With all sound off nothing starts, so that says nothing.
local function CanFind(entry)
    if C_CVar.GetCVar("Sound_EnableAllSound") == "0" then return true end
    local ok, willPlay, handle = pcall(PlaySoundFile, entry.play, "Master")
    if ok and handle then StopSound(handle) end
    return ok and willPlay
end

local function HandBack()
    pool, current, phase = nil, nil, nil
    if heard then FadeTo(nil) end
end

local function Next()
    if not pool then return end
    for _ = 1, 8 do
        local entry = Choose()
        if not entry then break end
        if CanFind(entry) then
            current, phase = entry, "track"
            endsAt = GetTime() + math.max(entry.length, 10)
            Remember(entry.id)
            FadeTo(entry.play)
            if db.announce then Print(("%s (%s)"):format(entry.label, entry.kind)) end
            return
        end
        missing[entry.id] = true
        if type(entry.play) == "string" and not db.missingWarned then
            db.missingWarned = true
            Print("can't find a music file. WoW only sees new files after a full restart, not a /reload.")
        end
    end
    HandBack()
end

local function GapSeconds()
    if type(db.gap) == "number" then return db.gap end
    if C_CVar.GetCVar("Sound_ZoneMusicNoDelay") == "1" then return 0 end
    return math.random(AUTO_GAP_MIN, AUTO_GAP_MAX)
end

local function Advance()
    local gap = phase == "track" and GapSeconds() or 0
    if gap > 0 then
        current, phase = nil, "gap"
        endsAt = GetTime() + gap
        FadeTo(SILENCE)
    else
        Next()
    end
end

local function Activate(o, s, n, c, key)
    poolKey = key
    if o == 0 and s == 0 and c == 0 then
        HandBack()
        return
    end
    pool = BuildPool(o, s, n, c)
    -- The track playing stays if it belongs here too.
    if not (current and pool.has[current.id] and not db.banned[current.id]) then Next() end
end

-------------------------------------------------------------------------------
-- The clock
-------------------------------------------------------------------------------
local pendingKey, pendingSince
local switchNow = true

local function Tick()
    if not db then return end
    if not db.enabled then
        if phase or heard then
            HandBack()
            poolKey = nil
        end
        return
    end
    ReadPlace()
    if zone == "" then return end
    NoteUnknown()
    local o, s, n, c = Resolve()
    -- A ghost hears the game's own ghost music.
    if Truthy(UnitIsGhost("player")) then o, s, n, c = 0, 0, 0, 0 end
    local key = o .. ":" .. s .. ":" .. n .. ":" .. c
    local now = GetTime()
    if key ~= poolKey then
        if key ~= pendingKey then pendingKey, pendingSince = key, now end
        if switchNow or now - pendingSince >= db.switchDelay then
            switchNow = false
            pendingKey = nil
            Activate(o, s, n, c, key)
        end
    else
        pendingKey = nil
        switchNow = false
    end
    if phase and now >= endsAt then Advance() end
end

-------------------------------------------------------------------------------
-- The options panel: Options > AddOns > Retail Music
-------------------------------------------------------------------------------
local PANEL_NAME = "Retail Music"
local CHECK_X, SLIDER_X = 16, 340
local NOTE_WIDTH, SLIDER_WIDTH = 270, 240

local panel = CreateFrame("Frame")
panel:Hide()
local category
local refreshers = {}
local refreshing = false
local checkY, sliderY = -56, -60

local function RefreshPanel()
    refreshing = true
    for _, refresh in ipairs(refreshers) do refresh() end
    refreshing = false
end
panel:SetScript("OnShow", RefreshPanel)

-- A setting's getter and setter, by its name in the saved settings.
local function Field(key)
    return function() return db[key] end, function(value) db[key] = value end
end

local function AddCheck(label, note, get, set)
    local check = CreateFrame("CheckButton", nil, panel, "UICheckButtonTemplate")
    check:SetSize(26, 26)
    check:SetPoint("TOPLEFT", CHECK_X, checkY)
    local text = check.Text or check.text or check:CreateFontString(nil, "ARTWORK")
    text:SetFontObject("GameFontHighlight")
    text:ClearAllPoints()
    text:SetPoint("LEFT", check, "RIGHT", 2, 0)
    text:SetText(label)
    local noteText = panel:CreateFontString(nil, "ARTWORK", "GameFontHighlightSmall")
    noteText:SetPoint("TOPLEFT", check, "BOTTOMLEFT", 28, 2)
    noteText:SetWidth(NOTE_WIDTH)
    noteText:SetJustifyH("LEFT")
    noteText:SetText(note)
    check:SetScript("OnClick", function(self)
        set(self:GetChecked() and true or false)
        switchNow = true  -- a new pool plays at once, not after the delay for walking in
        RefreshPanel()
    end)
    refreshers[#refreshers + 1] = function() check:SetChecked(get()) end
    checkY = checkY - 56
end

local function AddSlider(label, low, high, step, show, get, set)
    local title = panel:CreateFontString(nil, "ARTWORK", "GameFontNormal")
    title:SetPoint("TOPLEFT", SLIDER_X, sliderY)
    title:SetText(label)
    local shown = panel:CreateFontString(nil, "ARTWORK", "GameFontHighlight")
    shown:SetPoint("LEFT", title, "RIGHT", 8, 0)
    local slider = CreateFrame("Slider", nil, panel, BackdropTemplateMixin and "BackdropTemplate" or nil)
    slider:SetOrientation("HORIZONTAL")
    slider:SetSize(SLIDER_WIDTH, 16)
    slider:SetPoint("TOPLEFT", title, "BOTTOMLEFT", 0, -6)
    slider:EnableMouse(true)
    slider:SetMinMaxValues(low, high)
    slider:SetValueStep(step)
    slider:SetObeyStepOnDrag(true)
    slider:SetThumbTexture("Interface\\Buttons\\UI-SliderBar-Button-Horizontal")
    if slider.SetBackdrop then
        slider:SetBackdrop({
            bgFile = "Interface\\Buttons\\UI-SliderBar-Background",
            edgeFile = "Interface\\Buttons\\UI-SliderBar-Border",
            tile = true, tileSize = 8, edgeSize = 8,
            insets = { left = 3, right = 3, top = 6, bottom = 6 },
        })
    end
    slider:SetScript("OnValueChanged", function(_, value)
        if refreshing then return end
        set(math.floor(value / step + 0.5) * step)
        RefreshPanel()
    end)
    refreshers[#refreshers + 1] = function()
        local value = get()
        slider:SetValue(type(value) == "number" and value or low)
        shown:SetText(show(value))
    end
    sliderY = sliderY - 56
end

local function Percent(value) return ("%d%%"):format(value) end

local function BuildPanel()
    local title = panel:CreateFontString(nil, "ARTWORK", "GameFontNormalLarge")
    title:SetPoint("TOPLEFT", 16, -16)
    title:SetText(PANEL_NAME)

    AddCheck("Enabled", "Off: the game's own music plays everywhere.", Field("enabled"))
    AddCheck("Subzones also play zone music",
        "Every subzone, even one in a category. Off: the next setting decides.", Field("zoneMusic"))
    AddCheck("Subzones without a category play zone music",
        "Off: a subzone with its own music plays only that, like a cave in the game.", Field("uncategorized"))
    AddCheck("Suggestions", "The theme picks, on top of Blizzard's mapping.", Field("suggestions"))
    AddCheck("Categories", "Music shared by places with the same Forever tracks.", Field("categories"))
    AddCheck("Announce tracks", "Print each new track in chat.", Field("announce"))
    AddCheck("Automatic gap", "Follow the game's setting for silence between tracks.",
        function() return db.gap == "auto" end,
        function(on) db.gap = on and "auto" or MANUAL_GAP end)

    AddSlider("Retail mix", 0, 100, 5, Percent, Field("mix"))
    AddSlider("Suggestion share", 0, 100, 5, Percent, Field("suggestShare"))
    AddSlider("Category share", 0, 100, 5, Percent, Field("categoryShare"))
    AddSlider("Fade", 0, 10, 0.5, function(value) return ("%.1fs"):format(value) end, Field("fade"))
    AddSlider("Gap", 0, 300, 5, function(value) return type(value) == "number" and ("%ds"):format(value) or "automatic" end,
        Field("gap"))

    if Settings and Settings.RegisterCanvasLayoutCategory then
        category = Settings.RegisterCanvasLayoutCategory(panel, PANEL_NAME)
        Settings.RegisterAddOnCategory(category)
    end
end

BuildPanel()

-------------------------------------------------------------------------------
-- The Places list: Options > AddOns > Retail Music > Places. Read-only.
-------------------------------------------------------------------------------
local PLACE_TABS = {
    { "dungeon", "Dungeons" }, { "raid", "Raids" }, { "capital", "Capitals" }, { "battleground", "Battlegrounds" }, { "zone", "Zones" },
}

local function BuildPlaces()
    if not (category and Settings.RegisterCanvasLayoutSubcategory) then return end
    local places = CreateFrame("Frame")
    places:Hide()

    local title = places:CreateFontString(nil, "ARTWORK", "GameFontNormalLarge")
    title:SetPoint("TOPLEFT", 16, -16)
    title:SetText("Places")
    local note = places:CreateFontString(nil, "ARTWORK", "GameFontHighlightSmall")
    note:SetPoint("LEFT", title, "RIGHT", 12, 0)
    note:SetText("Tracks: retail, suggested, Forever. Green is where you are.")

    local scroll = CreateFrame("ScrollFrame", nil, places, "UIPanelScrollFrameTemplate")
    scroll:SetPoint("TOPLEFT", 16, -80)
    scroll:SetPoint("BOTTOMRIGHT", -36, 16)
    local content = CreateFrame("Frame", nil, scroll)
    content:SetSize(560, 1)
    scroll:SetScrollChild(content)
    local text = content:CreateFontString(nil, "ARTWORK", "GameFontHighlight")
    text:SetPoint("TOPLEFT")
    text:SetWidth(560)
    text:SetJustifyH("LEFT")

    local shown = "zone"
    local count = function(lists, i) return i and lists[i] and #lists[i] or 0 end
    local function Fill()
        ReadPlace()
        local names = {}
        for name, entry in pairs(ns.Zones) do
            if (entry.type or "zone") == shown then names[#names + 1] = name end
        end
        table.sort(names, function(a, b) return a:lower() < b:lower() end)
        local lines = {}
        for _, name in ipairs(names) do
            local entry, subs = ns.Zones[name], 0
            for _ in pairs(entry.subs or {}) do subs = subs + 1 end
            local line = ("%s: %d, %d, %d; %d subzones"):format(name, count(ns.Lists, entry.o),
                count(ns.Lists, entry.s), count(ns.NativeLists, entry.n), subs)
            lines[#lines + 1] = name == zone and ("|cff40ff40%s|r"):format(line) or line
        end
        text:SetText(table.concat(lines, "\n"))
        content:SetHeight(math.max(text:GetStringHeight(), 1))
        scroll:SetVerticalScroll(0)
    end

    for at, tab in ipairs(PLACE_TABS) do
        local button = CreateFrame("Button", nil, places, "UIPanelButtonTemplate")
        button:SetSize(100, 24)
        button:SetPoint("TOPLEFT", 16 + (at - 1) * 104, -46)
        button:SetText(tab[2])
        button:SetScript("OnClick", function()
            shown = tab[1]
            Fill()
        end)
    end
    places:SetScript("OnShow", Fill)
    Settings.RegisterAddOnCategory(Settings.RegisterCanvasLayoutSubcategory(category, places, "Places"))
end

BuildPlaces()

-------------------------------------------------------------------------------
-- Commands
-------------------------------------------------------------------------------
local function Status()
    ReadPlace()
    local o, s, n, c = Resolve()
    local count = function(lists, i) return lists[i] and #lists[i] or 0 end
    local category = ns.Categories[c]
    Print(db.enabled and "on." or "off.")
    print(("  Place: %s%s"):format(zone, sub ~= "" and (" > " .. sub) or ""))
    if category then print("  Category: " .. category.name) end
    print(("  Pool: %d official, %d suggested, %d category, %d Forever"):format(
        count(ns.Lists, o), count(ns.Lists, s), #CategoryList(c), count(ns.NativeLists, n)))
    if current then
        print(("  Playing: %s (%s), %ds left"):format(current.label, current.kind, math.max(math.floor(endsAt - GetTime()), 0)))
    elseif phase == "gap" then
        print(("  Silence, %ds left"):format(math.max(math.floor(endsAt - GetTime()), 0)))
    else
        print("  Playing: the game's own music")
    end
    print(("  Mix %d%% retail, suggestions %s, categories %s, zone music in subzones %s, in those without a category %s, gap %s, fade %.1fs"):format(
        db.mix, db.suggestions and "on" or "off", db.categories and "on" or "off",
        db.zoneMusic and "on" or "off", db.uncategorized and "on" or "off", tostring(db.gap), db.fade))
    if C_CVar.GetCVar("Sound_EnableMusic") == "0" then print("  Music is off in the game's sound settings.") end
end

local function Help()
    Print("commands:")
    print("  /rm - where you are and what's playing")
    print("  /rm options - open the settings (Options > AddOns > Retail Music)")
    print("  /rm on | off - turn the addon on or off")
    print("  /rm next - skip this track")
    print("  /rm ban - never play this track again; /rm unban allows them all again")
    print("  /rm mix 0-100 - how often retail's tracks play instead of Forever's")
    print("  /rm suggestions on | off - the theme picks, or Blizzard's mapping only")
    print("  /rm categories on | off - music shared by places with the same Forever tracks")
    print("  /rm zonemusic on | off - whether every subzone with its own music also plays its zone's")
    print("  /rm uncategorized on | off - the same, only for subzones without a category")
    print("  /rm gap auto | seconds - silence between tracks")
    print("  /rm fade seconds - fade length, 0 to cut")
    print("  /rm announce - print each new track in chat")
    print("  /rm unknown - places the addon has no entry for; /rm unknown clear empties the list")
end

local COMMANDS = {
    on = function()
        db.enabled = true
        switchNow = true
        Print("on.")
    end,
    off = function()
        db.enabled = false
        Print("off: the game's own music plays.")
    end,
    next = function()
        if pool then Next() else Print("nothing of mine is playing here.") end
    end,
    ban = function()
        if not current then
            Print("no track of mine is playing.")
            return
        end
        db.banned[current.id] = true
        Print("won't play " .. current.label .. " again.")
        current = nil
        Next()
    end,
    unban = function()
        wipe(db.banned)
        Print("all tracks allowed again.")
    end,
    mix = function(arg)
        local value = tonumber(arg)
        if not value or value < 0 or value > 100 then
            Print("/rm mix takes 0 to 100. 0: Forever's only, 100: retail's only.")
            return
        end
        db.mix = value
        Print(("%d%% of tracks will be retail's."):format(value))
    end,
    suggestions = function(arg)
        if arg ~= "on" and arg ~= "off" then
            Print("/rm suggestions on or off.")
            return
        end
        db.suggestions = arg == "on"
        Print("suggestions " .. arg .. ".")
    end,
    categories = function(arg)
        if arg ~= "on" and arg ~= "off" then
            Print("/rm categories on or off.")
            return
        end
        db.categories = arg == "on"
        Print("categories " .. arg .. ".")
    end,
    zonemusic = function(arg)
        if arg ~= "on" and arg ~= "off" then
            Print("/rm zonemusic on or off.")
            return
        end
        db.zoneMusic = arg == "on"
        switchNow = true
        Print("zone music in subzones " .. arg .. ".")
    end,
    uncategorized = function(arg)
        if arg ~= "on" and arg ~= "off" then
            Print("/rm uncategorized on or off.")
            return
        end
        db.uncategorized = arg == "on"
        switchNow = true
        Print("zone music in subzones without a category " .. arg .. ".")
    end,
    options = function()
        if not category then
            Print("the game's AddOns options aren't available here.")
        elseif InCombatLockdown() then
            Print("the options can't open in combat.")
        else
            Settings.OpenToCategory(category:GetID())
        end
    end,
    gap = function(arg)
        local value = tonumber(arg)
        if arg == "auto" then
            db.gap = "auto"
        elseif value and value >= 0 then
            db.gap = value
        else
            Print("/rm gap auto, or a number of seconds.")
            return
        end
        Print("gap: " .. tostring(db.gap) .. ".")
    end,
    fade = function(arg)
        local value = tonumber(arg)
        if not value or value < 0 then
            Print("/rm fade takes a number of seconds.")
            return
        end
        db.fade = value
        Print(("fade: %.1f seconds."):format(value))
    end,
    announce = function()
        db.announce = not db.announce
        Print("announce " .. (db.announce and "on." or "off."))
    end,
    unknown = function(arg)
        if arg == "clear" then
            wipe(db.unknown)
            lastUnknown = nil
            Print("unknown places cleared.")
            return
        end
        local keys = {}
        for key in pairs(db.unknown) do keys[#keys + 1] = key end
        table.sort(keys)
        Print(("%d unknown places. The full list is saved at /reload or logout."):format(#keys))
        for _, key in ipairs(keys) do
            local entry = db.unknown[key]
            print(("  %s (map %s, instance %s)"):format(key, tostring(entry.mapID), tostring(entry.instanceID)))
        end
    end,
    help = Help,
}

SLASH_RETAILMUSIC1 = "/rm"
SLASH_RETAILMUSIC2 = "/retailmusic"
SlashCmdList.RETAILMUSIC = function(input)
    local command, arg = strtrim(input or ""):lower():match("^(%S*)%s*(.-)$")
    if command == "" then
        Status()
    elseif COMMANDS[command] then
        COMMANDS[command](arg)
    else
        Help()
    end
end

-------------------------------------------------------------------------------
-- Events
-------------------------------------------------------------------------------
local events = CreateFrame("Frame")
events:RegisterEvent("ADDON_LOADED")
events:RegisterEvent("PLAYER_LOGIN")
events:RegisterEvent("PLAYER_LOGOUT")
events:RegisterEvent("PLAYER_ENTERING_WORLD")
events:RegisterEvent("PLAYER_REGEN_ENABLED")
events:RegisterEvent("ZONE_CHANGED")
events:RegisterEvent("ZONE_CHANGED_INDOORS")
events:RegisterEvent("ZONE_CHANGED_NEW_AREA")

events:SetScript("OnEvent", function(_, event, name)
    if event == "ADDON_LOADED" then
        if name ~= ADDON then return end
        RetailMusicDB = RetailMusicDB or {}
        db = RetailMusicDB
        for key, value in pairs(DEFAULTS) do
            if db[key] == nil then db[key] = value end
        end
        db.banned = db.banned or {}
        db.unknown = db.unknown or {}
        RestoreVolume()  -- the last session ended mid-fade
        events:UnregisterEvent("ADDON_LOADED")
    elseif not db then
        return
    elseif event == "PLAYER_LOGIN" then
        C_Timer.NewTicker(0.5, Tick)
    elseif event == "PLAYER_LOGOUT" then
        if userText then EndFade() end
    elseif event == "PLAYER_ENTERING_WORLD" then
        -- A loading screen can end the music: what was playing starts over.
        switchNow = true
        if current then
            endsAt = GetTime() + math.max(current.length, 10)
            FadeTo(current.play, true)
        elseif phase == "gap" then
            FadeTo(SILENCE, true)
        end
    elseif event == "PLAYER_REGEN_ENABLED" then
        RestoreVolume()  -- in case the game refused the volume in combat
    end
end)
