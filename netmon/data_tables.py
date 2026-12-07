"""
netmon.data_tables
────────────────────
Static reference data: speed-test servers, known game executables
(for Game Boost auto-detection), game server targets (for the live
ping panel) and the well-known services table (for the port scanner).
"""
from netmon._base import *

# ─── Speed test servers ───────────────────────────────────────────────────
SPEED_SERVERS: dict[str, dict] = {
    "Auto (Cloudflare Edge)": {
        "ping_host": "1.1.1.1",
        "dl_url": "https://speed.cloudflare.com/__down?bytes=10000000",
    },
    "Europe (CacheFly Mirror)": {
        "ping_host": "cachefly.cachefly.net",
        "dl_url": "http://cachefly.cachefly.net/10mb.test",
    },
    "United States Edge": {
        "ping_host": "8.8.8.8",
        "dl_url": "https://speed.cloudflare.com/__down?bytes=10000000",
    },
}

AUTOMATION_RULES_FILE = "automation_rules.json"
CUSTOM_GAME_SERVERS_FILE = "custom_game_servers.json"
CUSTOM_SERVERS_CATEGORY = "⭐ My Servers"
SETTINGS_FILE = "netmon_settings.json"

# ─── Known game executables for Game Boost auto-detection ─────────────────
# When one of these processes starts running, the app recognizes it as a game
# and adds it to the managed list automatically, so the user can enable boost
# with a single click. Key = exe name (lowercase), value = nice display name.
KNOWN_GAME_PROCESSES: dict[str, str] = {
    "cs2.exe": "Counter-Strike 2",
    "csgo.exe": "Counter-Strike: GO",
    "valorant.exe": "Valorant",
    "valorant-win64-shipping.exe": "Valorant",
    "league of legends.exe": "League of Legends",
    "leagueclient.exe": "League of Legends (Client)",
    "dota2.exe": "Dota 2",
    "fortniteclient-win64-shipping.exe": "Fortnite",
    "fortnite.exe": "Fortnite",
    "gta5.exe": "GTA V",
    "gtav.exe": "GTA V",
    "redprec.exe": "Red Dead Redemption 2",
    "eldenring.exe": "Elden Ring",
    "eldenring_dx12.exe": "Elden Ring",
    "witcher3.exe": "The Witcher 3",
    "cyberpunk2077.exe": "Cyberpunk 2077",
    "skyrim.exe": "Skyrim",
    "fallout4.exe": "Fallout 4",
    "minecraft.exe": "Minecraft",
    "r5apex.exe": "Apex Legends",
    "apex legends.exe": "Apex Legends",
    "rocketleague.exe": "Rocket League",
    "rust.exe": "Rust",
    "pubg.exe": "PUBG",
    "tslgame.exe": "PUBG",
    "overwatch.exe": "Overwatch",
    "overwatch2.exe": "Overwatch 2",
    "cod.exe": "Call of Duty",
    "codwarfare.exe": "Call of Duty",
    "warzone.exe": "CoD Warzone",
    "bf2042.exe": "Battlefield 2042",
    "battlefield 2042.exe": "Battlefield 2042",
    "rainbowsix.exe": "Rainbow Six Siege",
    "rainbow six.exe": "Rainbow Six Siege",
    "rainbowsix_ge.exe": "Rainbow Six Siege",
    "destiny2.exe": "Destiny 2",
    "destiny 2.exe": "Destiny 2",
    "warframe.x64.exe": "Warframe",
    "warframe.exe": "Warframe",
    "wow.exe": "World of Warcraft",
    "diablo iv.exe": "Diablo IV",
    "diablo4.exe": "Diablo IV",
    "path of exile.exe": "Path of Exile",
    "pathofexile.exe": "Path of Exile",
    "eso.exe": "Elder Scrolls Online",
    "ffxiv_dx11.exe": "Final Fantasy XIV",
    "guild wars 2.exe": "Guild Wars 2",
    "lost ark.exe": "Lost Ark",
    "new world.exe": "New World",
    "starfield.exe": "Starfield",
    "hogwarts legacy.exe": "Hogwarts Legacy",
    "baldur's gate 3.exe": "Baldur's Gate 3",
    "bg3.exe": "Baldur's Gate 3",
    "forza horizon 5.exe": "Forza Horizon 5",
    "forza horizon 4.exe": "Forza Horizon 4",
    "f1 23.exe": "F1 23",
    "f12022.exe": "F1 22",
    "assettocorsa.exe": "Assetto Corsa",
    "beamng.drive.exe": "BeamNG.drive",
    "iracing.exe": "iRacing",
    "war thunder.exe": "War Thunder",
    "world of tanks.exe": "World of Tanks",
    "world of warships.exe": "World of Warships",
    "wotblitz.exe": "World of Tanks Blitz",
    "terraria.exe": "Terraria",
    "stardew valley.exe": "Stardew Valley",
    "factorio.exe": "Factorio",
    "civilizationvi.exe": "Civilization VI",
    "ageofempiresiv.exe": "Age of Empires IV",
    "fifa.exe": "EA FC / FIFA",
    "eafc24.exe": "EA FC 24",
    "pes2021.exe": "eFootball PES",
    "efootball.exe": "eFootball",
    "nba2k24.exe": "NBA 2K24",
    "tekken8.exe": "Tekken 8",
    "streetfighter6.exe": "Street Fighter 6",
    "mk1.exe": "Mortal Kombat 1",
    "doom.exe": "DOOM",
    "doometernal.exe": "DOOM Eternal",
    "left4dead2.exe": "Left 4 Dead 2",
    "payday2_win32_release.exe": "Payday 2",
    "deep rock galactic.exe": "Deep Rock Galactic",
    "valheim.exe": "Valheim",
    "arksurvivalevolved.exe": "ARK: Survival Evolved",
    "fall guys.exe": "Fall Guys",
    "fallguys_client.exe": "Fall Guys",
    "among us.exe": "Among Us",
    "dead by daylight.exe": "Dead by Daylight",
    "sea of thieves.exe": "Sea of Thieves",
    "seaofthieves.exe": "Sea of Thieves",
}

# ─── Game server targets for live ping panel ──────────────────────────────
# Format: (host/ip, display_name, region)
GAME_SERVERS: dict[str, list[tuple[str, str, str]]] = {
    "🌍 Global / CDN": [
        ("1.1.1.1", "Cloudflare", "Global"),
        ("8.8.8.8", "Google DNS", "Global"),
        ("208.67.222.222", "OpenDNS", "US"),
    ],
    "🎮 Steam / Valve": [
        ("162.254.192.1", "Steam CM US-East", "US"),
        ("155.133.252.69", "Steam CM EU-West", "EU"),
        ("103.10.124.96", "Steam CM Asia", "SG"),
    ],
    "🎮 Riot / Valorant": [
        ("104.160.131.3", "Riot Games NA", "NA"),
        ("104.160.159.7", "Riot Games EU", "EU"),
        ("104.160.141.3", "Riot Games APAC", "APAC"),
    ],
    "🎮 Blizzard / Battle.net": [
        ("24.105.30.129", "Battle.net US", "US"),
        ("185.60.112.153", "Battle.net EU", "EU"),
    ],
    "🇮🇷 Iran Gaming": [
        ("10.202.10.10", "Radar Game DNS", "IR"),
        ("178.22.122.100", "Shecan DNS", "IR"),
        ("78.157.42.100", "Electro DNS", "IR"),
        ("aparat.com", "Aparat (Iran CDN)", "IR"),
    ],
}

POWER_PLAN_GUIDS = {
    "Balanced": "381b4222-f694-41f0-9685-ff5bb260df2e",
    "High Performance": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
    "Ultimate Performance": "e9a42b02-d5df-448d-aa00-03f14749eb61",
}

DEFAULT_AUTOMATION_DATA = {
    "profiles": [
        {
            "id": "gaming_boost",
            "name": "Gaming Boost",
            "description": "High performance power plan + gaming DNS + RAM trim",
            "actions": [
                {"type": "power_plan", "plan": "High Performance"},
                {"type": "set_dns", "primary": "1.1.1.1", "secondary": "1.0.0.1"},
                {"type": "ram_trim"},
            ],
            "revert_actions": [
                {"type": "power_plan", "plan": "Balanced"},
            ],
        },
        {
            "id": "iran_gaming",
            "name": "Iran Gaming DNS",
            "description": "Switch to Iran anti-sanction gaming DNS servers",
            "actions": [
                {"type": "set_dns", "primary": "10.202.10.10", "secondary": "10.202.10.11"},
            ],
            "revert_actions": [
                {"type": "set_dns", "primary": "1.1.1.1", "secondary": "1.0.0.1"},
            ],
        },
        {
            "id": "block_risky_ports",
            "name": "Block Risky Ports",
            "description": "Block common attack ports (445 SMB, 3389 RDP, 4444) outbound",
            "actions": [
                {"type": "fw_add_rule", "rule_name": "NetMon_Block_445", "port": "445", "protocol": "tcp", "direction": "out", "action": "block"},
                {"type": "fw_add_rule", "rule_name": "NetMon_Block_3389", "port": "3389", "protocol": "tcp", "direction": "out", "action": "block"},
                {"type": "fw_add_rule", "rule_name": "NetMon_Block_4444", "port": "4444", "protocol": "tcp", "direction": "out", "action": "block"},
            ],
            "revert_actions": [
                {"type": "fw_remove_rule", "rule_name": "NetMon_Block_445"},
                {"type": "fw_remove_rule", "rule_name": "NetMon_Block_3389"},
                {"type": "fw_remove_rule", "rule_name": "NetMon_Block_4444"},
            ],
        },
        {
            "id": "gaming_firewall",
            "name": "Gaming Firewall",
            "description": "Block non-gaming traffic ports while gaming",
            "actions": [
                {"type": "fw_add_rule", "rule_name": "NetMon_Block_25", "port": "25", "protocol": "tcp", "direction": "out", "action": "block"},
                {"type": "fw_add_rule", "rule_name": "NetMon_Block_110", "port": "110", "protocol": "tcp", "direction": "out", "action": "block"},
                {"type": "fw_add_rule", "rule_name": "NetMon_Block_143", "port": "143", "protocol": "tcp", "direction": "out", "action": "block"},
            ],
            "revert_actions": [
                {"type": "fw_remove_rule", "rule_name": "NetMon_Block_25"},
                {"type": "fw_remove_rule", "rule_name": "NetMon_Block_110"},
                {"type": "fw_remove_rule", "rule_name": "NetMon_Block_143"},
            ],
        },
    ],
    "rules": [
        {
            "id": "high_ping_alert",
            "name": "High Ping Alert",
            "enabled": False,
            "trigger": {
                "type": "ping_above",
                "host": "1.1.1.1",
                "threshold_ms": 120,
                "hold_sec": 15,
            },
            "actions": [
                {"type": "notify", "message": "High ping detected on {host} ({ping_ms} ms)"},
            ],
        },
        {
            "id": "high_ping_gaming_dns",
            "name": "High Ping → Gaming DNS",
            "enabled": False,
            "trigger": {
                "type": "ping_above",
                "host": "8.8.8.8",
                "threshold_ms": 150,
                "hold_sec": 20,
            },
            "actions": [
                {"type": "activate_profile", "profile_id": "iran_gaming"},
            ],
        },
        {
            "id": "block_port_on_schedule",
            "name": "Block Port at Night",
            "enabled": False,
            "trigger": {
                "type": "time_range",
                "start": "23:00",
                "end": "06:00",
            },
            "actions": [
                {"type": "fw_add_rule", "rule_name": "NetMon_NightBlock_3389", "port": "3389", "protocol": "tcp", "direction": "in", "action": "block"},
                {"type": "notify", "message": "Night firewall rule activated: RDP port 3389 blocked"},
            ],
            "cooldown_sec": 3600,
        },
    ],
}

# ─── Well-known services ──────────────────────────────────────────────────
SERVICE_NAMES: dict[int, str] = {
    21: "FTP",
    22: "SSH",
    23: "Telnet",
    25: "SMTP",
    53: "DNS",
    80: "HTTP",
    110: "POP3",
    135: "RPC",
    139: "NetBIOS",
    143: "IMAP",
    443: "HTTPS",
    445: "SMB",
    1433: "MSSQL",
    3306: "MySQL",
    3389: "RDP",
    5432: "PostgreSQL",
    6379: "Redis",
    8080: "HTTP-ALT",
    8443: "HTTPS-ALT",
    27017: "MongoDB",
}

SUSPICIOUS_PORTS = {445, 3389, 4444, 139, 135, 593}

# --- Windows System Process Filter ---
# A more precise set of system processes to filter from the list,
# which is less aggressive than filtering by path or username. This helps
# detect background user apps like TeamSpeak.
WIN_SYSTEM_PROCS = {
    "svchost.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "winlogon.exe",
    "spoolsv.exe",
    "smss.exe",
    "conhost.exe",
    "taskhostw.exe",
    "dwm.exe",
    "rundll32.exe",
    "ctfmon.exe",
    "fontdrvhost.exe",
    "sihost.exe",
    "audiodg.exe",
    "System",
    "Registry",
    "Secure System",
    "Memory Compression",
}


__all__ = [n for n in list(globals()) if not n.startswith("__")]
