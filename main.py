import os
import re
import asyncio
import json
import discord
from discord.ext import commands
from aiohttp import web
import aiohttp

# =========================
# SETTINGS — EDIT IF NEEDED
# =========================
COMMAND_PREFIX = "!"
PDC_RECEIVE_CHANNEL = "pdc-receive"        # pilots can read, not write
CONTROLLER_LOG_CHANNEL = "controller-log"  # staff-only log/notifications (optional)
ELLIOT_ID = 1019025453786345625            # your Discord User ID (Elliot)

# =========================
# DATABASE REPLACEMENT (JSON FILE)
# =========================
DB_FILE = "bot_data.json"

def load_db():
    """Load data from JSON file"""
    try:
        with open(DB_FILE, 'r') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}

def save_db(data):
    """Save data to JSON file"""
    with open(DB_FILE, 'w') as f:
        json.dump(data, f, indent=2)

class SimpleDB:
    """Simple database replacement for Replit DB"""
    def __init__(self):
        self.data = load_db()
    
    def __contains__(self, key):
        return key in self.data
    
    def __getitem__(self, key):
        return self.data[key]
    
    def __setitem__(self, key, value):
        self.data[key] = value
        save_db(self.data)
    
    def __delitem__(self, key):
        if key in self.data:
            del self.data[key]
            save_db(self.data)
    
    def get(self, key, default=None):
        return self.data.get(key, default)
    
    def keys(self):
        return self.data.keys()

# Initialize our simple database
db = SimpleDB()

# =========================
# INTENTS / BOT SETUP
# =========================
intents = discord.Intents.default()
intents.message_content = True
intents.members = True

# Disable default help so we can define our own
bot = commands.Bot(command_prefix=COMMAND_PREFIX, intents=intents, help_command=None)

# =========================
# KEEP-ALIVE WEBSERVER (for UptimeRobot)
# =========================
_web_started = False

async def _alive(_):
    # Health check endpoint
    print("📡 Ping received — keeping alive")
    return web.Response(text="OK")

async def _home(_):
    # Homepage with bot information
    html = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Callsign PDC Bot</title>
        <style>
            body { font-family: Arial, sans-serif; margin: 40px; background: #f5f5f5; }
            .container { max-width: 800px; background: white; padding: 30px; border-radius: 8px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }
            h1 { color: #2c3e50; }
            .feature { margin: 20px 0; padding: 15px; background: #ecf0f1; border-radius: 5px; }
            .command { font-family: monospace; background: #34495e; color: white; padding: 2px 6px; border-radius: 3px; }
            ul { line-height: 1.6; }
        </style>
    </head>
    <body>
        <div class="container">
            <h1>🛩️ Callsign PDC Bot</h1>
            <p>This bot helps pilots and controllers manage callsigns and flight plans with PDC (Pre-Departure Clearance) functionality.</p>
            
            <div class="feature">
                <h3>✈️ For Pilots</h3>
                <ul>
                    <li><span class="command">!setcallsign &lt;CALLSIGN&gt;</span> - Set your Discord nickname to your callsign</li>
                    <li><span class="command">!resetcallsign</span> - Reset your nickname back to original</li>
                    <li><span class="command">!filefp &lt;CALLSIGN&gt; &lt;DETAILS&gt;</span> - File a flight plan (add "PDC REQUEST" to request clearance)</li>
                </ul>
            </div>
            
            <div class="feature">
                <h3>🎯 For Controllers</h3>
                <ul>
                    <li><span class="command">!getfp &lt;CALLSIGN&gt;</span> - View a filed flight plan</li>
                    <li><span class="command">!approve &lt;CALLSIGN&gt; [SID &lt;NAME&gt;]</span> - Approve and send PDC to pilots</li>
                    <li><span class="command">!pdc &lt;CALLSIGN&gt; &lt;TEXT&gt;</span> - Send manual PDC override</li>
                    <li><span class="command">!clearfp &lt;CALLSIGN&gt;</span> - Remove a stored flight plan</li>
                </ul>
            </div>
            
            <div class="feature">
                <h3>📊 Status & Help</h3>
                <ul>
                    <li><span class="command">!hello</span> - Quick bot status check</li>
                    <li><span class="command">!help</span> - Show all commands</li>
                    <li><span class="command">!bottest</span> - Admin status check (admins only)</li>
                </ul>
            </div>
            
            <div class="feature">
                <h3>🔧 API Endpoints</h3>
                <ul>
                    <li><a href="/health">/health</a> - Health check endpoint</li>
                    <li><a href="/api/stats">/api/stats</a> - Bot statistics (JSON)</li>
                </ul>
            </div>
        </div>
    </body>
    </html>
    """
    return web.Response(text=html, content_type='text/html')

async def _api_stats(_):
    # Return safe bot statistics as JSON (no sensitive data)
    import json
    
    # Count different types of data without exposing details
    flight_plans = len([k for k in db.keys() if k.startswith("fp_")])
    pilots = len([k for k in db.keys() if k.startswith("pilot_")])
    nicknames = len([k for k in db.keys() if k.startswith("nick_")])
    
    stats = {
        "bot_status": "online",
        "flight_plans_count": flight_plans,
        "registered_pilots": pilots,
        "saved_nicknames": nicknames
    }
    
    return web.Response(
        text=json.dumps(stats, indent=2),
        content_type='application/json'
    )

async def _start_web():
    global _web_started
    if _web_started:
        return
    app = web.Application()
    
    # Add all routes
    app.add_routes([
        web.get("/", _home),
        web.get("/health", _alive),
        web.get("/api/stats", _api_stats)
    ])
    
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", 5000)  # Fixed to port 5000
    await site.start()
    _web_started = True
    print("🌐 Webserver started on port 5000")

async def keep_alive():
    """Self-ping to keep the bot awake on free hosting"""
    await bot.wait_until_ready()
    
    # Get the domain from environment variables (works for Render and Replit)
    domain = os.environ.get("RENDER_EXTERNAL_URL") or os.environ.get("REPLIT_DOMAINS")
    if not domain:
        print("⚠️ No hosting domain found, self-ping disabled")
        return
    
    # Clean up the domain URL if needed
    if domain.startswith("https://"):
        url = f"{domain}/health"
    else:
        url = f"https://{domain}/health"
    print(f"🔄 Self-ping enabled: {url}")
    
    while not bot.is_closed():
        try:
            timeout = aiohttp.ClientTimeout(total=10)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(url) as resp:
                    if resp.status == 200:
                        print(f"✅ Self-ping successful ({resp.status})")
                    else:
                        print(f"⚠️ Self-ping returned {resp.status}")
        except Exception as e:
            print(f"❌ Self-ping failed: {e}")
        
        # Wait 30 seconds before pinging again
        await asyncio.sleep(30)

@bot.event
async def on_ready():
    print(f"✅ Logged in as {bot.user}")
    # Start web server and self-ping
    bot.loop.create_task(_start_web())
    bot.loop.create_task(keep_alive())

# =========================
# UTILITIES
# =========================
def find_channel(guild: discord.Guild, name: str) -> discord.TextChannel | None:
    return discord.utils.get(guild.text_channels, name=name)

def looks_strict(plan_text: str) -> bool:
    # Minimal “strictness” check: has key sections
    up = plan_text.upper()
    return ("DEPARTURE" in up and "ARRIVAL" in up and "ROUTE" in up)

def has_pdc_request(plan_text: str) -> bool:
    return "PDC REQUEST" in plan_text.upper()

def extract_field(plan_text: str, label: str) -> str | None:
    # Matches: "LABEL: value" (case-insensitive)
    pattern = rf"^{label}\s*:?\s*(.+)$"
    for line in plan_text.splitlines():
        m = re.match(pattern, line.strip(), flags=re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return None

def build_pdc_text(callsign: str,
                   dep: str | None,
                   arr: str | None,
                   route: str | None,
                   cruise: str | None,
                   sid: str | None,
                   squawk: str | None) -> str:
    lines = [f"**PDC CLEARANCE — {callsign}**"]
    if arr:    lines.append(f"CLEARED TO: {arr}")
    if dep:    lines.append(f"DEPARTURE: {dep}")
    if sid:    lines.append(f"SID: {sid}")
    if route:  lines.append(f"ROUTE: {route}")
    if cruise: lines.append(f"CRUISE: {cruise}")
    if squawk: lines.append(f"SQUAWK: {squawk}")
    return "\n".join(lines)

def _nick_key(user_id: int) -> str:
    return f"nick_{user_id}"

def _fp_key(callsign: str) -> str:
    return f"fp_{callsign.upper()}"

def _pilot_key(callsign: str) -> str:
    return f"pilot_{callsign.upper()}"

# =========================
# BASIC / DIAGNOSTICS
# =========================
@bot.command()
async def hello(ctx):
    await ctx.send("Hello! Callsign system is online.")

@bot.command()
async def bottest(ctx):
    """Admin or Elliot-only confirmation."""
    if ctx.author.guild_permissions.administrator or ctx.author.id == ELLIOT_ID:
        embed = discord.Embed(
            title="✅ Admin Server Bot Test Complete",
            description="The bot is online, responding, and fully operational.",
            color=0x00FF00
        )
        embed.set_footer(text="Callsign Bot • Powered for ATC & Pilots")
        await ctx.send(embed=embed)
    else:
        await ctx.send("❌ You don’t have permission to run this command.")

# =========================
# CALLSIGNS — PERSISTENT
# =========================
@bot.command()
async def setcallsign(ctx, *, callsign: str):
    """Pilot sets their callsign (nickname). Saves original name persistently."""
    member = ctx.author
    key = _nick_key(member.id)
    if key not in db:
        db[key] = member.nick if member.nick else member.name
    try:
        await member.edit(nick=callsign)
        await ctx.send(f"{ctx.author.mention} → Callsign set to **{callsign}**")
    except Exception as e:
        await ctx.send(f"❌ Failed to change nickname: {e}")

@bot.command()
async def resetcallsign(ctx):
    """Pilot resets nickname back to original (even after bot restarts)."""
    member = ctx.author
    key = _nick_key(member.id)
    if key in db:
        try:
            await member.edit(nick=db[key])
            await ctx.send(f"{ctx.author.mention} → Nickname reset.")
            del db[key]
        except Exception as e:
            await ctx.send(f"❌ Failed to reset nickname: {e}")
    else:
        await ctx.send("❌ No original nickname saved for you.")

# =========================
# FLIGHT PLANS — STORE/GET/CLEAR
# =========================
@bot.command()
async def filefp(ctx, callsign: str, *, details: str):
    """
    Pilot files a flight plan. Add 'PDC REQUEST' to the text if they want a PDC.
    We also map CALLSIGN -> PILOT USER ID so we can @mention later.
    """
    key = _fp_key(callsign)
    db[key] = details
    db[_pilot_key(callsign)] = ctx.author.id
    await ctx.send(f"📝 Flight plan filed for **{callsign.upper()}**.")

@bot.command()
async def getfp(ctx, callsign: str):
    """Controller retrieves a flight plan by callsign (exact text)."""
    key = _fp_key(callsign)
    if key in db:
        await ctx.send(f"📋 Flight plan for **{callsign.upper()}**:\n{db[key]}")
    else:
        await ctx.send(f"❌ No flight plan found for **{callsign.upper()}**.")

@bot.command()
@commands.has_permissions(manage_guild=True)
async def clearfp(ctx, callsign: str):
    """(Controllers/Admins) remove a stored plan and pilot link."""
    kf = _fp_key(callsign)
    kp = _pilot_key(callsign)
    removed = False
    if kf in db:
        del db[kf]; removed = True
    if kp in db:
        del db[kp]
    await ctx.send(
        f"🗑️ Cleared flight plan for **{callsign.upper()}**."
        if removed else f"❌ No flight plan found for **{callsign.upper()}**."
    )

# =========================
# APPROVE — AUTO/RAW PDC FLOW
# =========================
@bot.command()
@commands.has_permissions(manage_guild=True)
async def approve(ctx, callsign: str, *, tail: str = ""):
    """
    Controller approves a PDC for <callsign>.
    Usage: !approve AC123 [SID IMEBA9]
    If the plan included 'PDC REQUEST', we send a PDC to #pdc-receive and ping the pilot.
    If strict format: prettified PDC. If not strict: still PDC (raw) so nothing blocks.
    """
    guild = ctx.guild
    fp_key = _fp_key(callsign)
    pdc_ch = find_channel(guild, PDC_RECEIVE_CHANNEL)
    log_ch = find_channel(guild, CONTROLLER_LOG_CHANNEL)

    if pdc_ch is None:
        await ctx.send(f"❌ Missing channel **#{PDC_RECEIVE_CHANNEL}**.")
        return

    if fp_key not in db:
        await ctx.send(f"❌ No flight plan found for **{callsign.upper()}**.")
        return

    text = str(db[fp_key])
    wants_pdc = has_pdc_request(text)

    if not wants_pdc:
        await ctx.send(f"ℹ️ No 'PDC REQUEST' in **{callsign.upper()}**. Sending normal flight plan instead.")
        await pdc_ch.send(f"**FLIGHT PLAN — {callsign.upper()}**\n{text}")
        return

    # Optional SID parameter in approve command: "SID IMEBA9"
    sid = None
    if tail.strip():
        parts = tail.strip().split(None, 1)
        if len(parts) == 2 and parts[0].upper() == "SID":
            sid = parts[1].strip()

    pilot_id = db.get(_pilot_key(callsign))
    mention = f"<@{pilot_id}>" if pilot_id else ""

    if looks_strict(text):
        dep = extract_field(text, "DEPARTURE")
        arr = extract_field(text, "ARRIVAL")
        route = extract_field(text, "ROUTE")
        cruise = extract_field(text, "CRUISE") or extract_field(text, "CRUISING ALT")
        squawk = None  # optional; add assignment logic later if desired

        body = build_pdc_text(callsign.upper(), dep, arr, route, cruise, sid, squawk)
        await pdc_ch.send(f"{mention}\n{body}")
        await ctx.send(f"✅ PDC for **{callsign.upper()}** sent to **#{PDC_RECEIVE_CHANNEL}**.")
        if log_ch:
            await log_ch.send(f"✅ PDC sent for **{callsign.upper()}** {mention}")
    else:
        # Not strict? Still treat as PDC (raw), never block workflow.
        header = f"**PDC — {callsign.upper()}**"
        extra = f"\n**SID:** {sid}" if sid else ""
        await pdc_ch.send(f"{mention}\n{header}{extra}\n{text}")
        await ctx.send(f"✅ PDC (raw) for **{callsign.upper()}** sent to **#{PDC_RECEIVE_CHANNEL}**.")
        if log_ch:
            await log_ch.send(f"✅ PDC (raw) sent for **{callsign.upper()}** {mention}")

# =========================
# MANUAL PDC — FULL OVERRIDE
# =========================
@bot.command()
@commands.has_permissions(manage_guild=True)
async def pdc(ctx, callsign: str, *, text: str):
    """
    Manual PDC override: controller writes whatever; bot posts to #pdc-receive and pings pilot if known.
    Usage: !pdc AC123 CLEARED TO CYYZ VIA IMEBA9 DEP RWY 23 ... SQUAWK 3456
    """
    guild = ctx.guild
    pdc_ch = find_channel(guild, PDC_RECEIVE_CHANNEL)
    log_ch = find_channel(guild, CONTROLLER_LOG_CHANNEL)

    if pdc_ch is None:
        await ctx.send(f"❌ Missing channel **#{PDC_RECEIVE_CHANNEL}**.")
        return

    pilot_id = db.get(_pilot_key(callsign))
    mention = f"<@{pilot_id}>" if pilot_id else ""
    await pdc_ch.send(f"{mention}\n**MANUAL PDC — {callsign.upper()}**\n{text}")
    await ctx.send(f"✅ Manual PDC for **{callsign.upper()}** sent to **#{PDC_RECEIVE_CHANNEL}**.")
    if log_ch:
        await log_ch.send(f"✅ Manual PDC sent for **{callsign.upper()}** {mention}")

# =========================
# HELP
# =========================
@bot.command()
async def help(ctx):
    txt = (
        "**CALLSIGN & FLIGHT PLAN BOT — COMMANDS**\n\n"
        "**Pilots**\n"
        f"`{COMMAND_PREFIX}setcallsign <CALLSIGN>` – set your nickname to your callsign.\n"
        f"`{COMMAND_PREFIX}resetcallsign` – restore your original nickname after flight.\n"
        f"`{COMMAND_PREFIX}filefp <CALLSIGN> <DETAILS>` – file plan (add 'PDC REQUEST' to request a PDC).\n"
        "\n**Controllers**\n"
        f"`{COMMAND_PREFIX}getfp <CALLSIGN>` – show the filed plan.\n"
        f"`{COMMAND_PREFIX}approve <CALLSIGN> [SID <NAME>]` – send PDC to #{PDC_RECEIVE_CHANNEL} (pretty if strict; raw otherwise).\n"
        f"`{COMMAND_PREFIX}pdc <CALLSIGN> <TEXT>` – manual PDC override.\n"
        f"`{COMMAND_PREFIX}clearfp <CALLSIGN>` – remove a stored plan.\n"
        "\n**Status**\n"
        f"`{COMMAND_PREFIX}hello` – quick ping.\n"
        f"`{COMMAND_PREFIX}bottest` – admin/Elliot only status embed.\n"
    )
    await ctx.send(txt)

# =========================
# RUN
# =========================
bot.run(os.environ["DISCORD_TOKEN"])
