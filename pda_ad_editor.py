import discord
from discord.ext import commands, tasks
from datetime import datetime, timedelta
import os
import asyncio
import json
try:
    from zoneinfo import ZoneInfo
except ImportError:
    from backports.zoneinfo import ZoneInfo  # pip install backports.zoneinfo on Python <3.9


# ─────────────────────────────────────────────
#  CONFIGURATION
# ─────────────────────────────────────────────

BOT_TOKEN = os.environ.get("BOT_TOKEN", "MTQ4ODQxOTc3NTM5MzY5NzgwMg.GW_Pci.k0IFrqsHJTJoNUrzDE8NAmZkr5OEve9KMXGcGA")

HANDLER_ROLE_ID  = 1476257193090089051   # Normal High Command
TOP_HC_ROLE_ID   = 1475877201390997597   # Top High Command
SENIOR_HC_ROLE_ID = 1475877201390997597  # Senior HC — same as Top HC, change if different

RECRUIT_LOG_CHANNEL = 1475877284492873769
RANK_LOG_CHANNEL    = 1478369741625098352
STRIKE_LOG_CHANNEL  = 1475877288687173692
MAIN_DB_CHANNEL_ID = 1488818187184242750
BACKUP_DB_CHANNEL_ID = 1488834910021226516 # Persistent storage channel

ROLE_STRIKE_1 = 1484879309645811853
ROLE_STRIKE_2 = 1484879385046683820
ROLE_STRIKE_3 = 1484879433889480846
ROLE_WARNING  = 1484879480320299100

STRIKE_ROLES = {1: ROLE_STRIKE_1, 2: ROLE_STRIKE_2, 3: ROLE_STRIKE_3}

FOOTER_TEXT = "Made by Aaradhya Legend ^^"

LONDON_TZ = ZoneInfo("Europe/London")

def london_now():
    """Return current datetime in London timezone (handles BST/GMT automatically)."""
    return datetime.now(tz=LONDON_TZ)

def footer():
    return f"{FOOTER_TEXT} • {london_now().strftime('%H:%M')}"

# ─────────────────────────────────────────────
#  ROLE IDS
# ─────────────────────────────────────────────

ROLE_OVERLORD      = 1475877204398440600
ROLE_WARLORD       = 1475877205266530551
ROLE_TURFER        = 1475877206344335390
ROLE_OUTLAW        = 1475877207258955940
ROLE_SYNDICATE     = 1475877207925588011
ROLE_TRIGGER       = 1475877208726835354
ROLE_SCOUT         = 1475877209515233383
ROLE_CITIZEN       = 1476251208237846649
ROLE_SUSPENDED     = 1475877210526318624
ROLE_FAMILY_MEMBER = 1476207702337388657
ROLE_ALLIANCE      = 1478165018230128742
ROLE_HIGH_COMMAND  = 1476257193090089051

# ─────────────────────────────────────────────
#  RANK BUNDLES
#  NOTE: Rank 5 (Outlaw) does NOT get High Command
# ─────────────────────────────────────────────

RANK_BUNDLES = {
    1: {"name": "Citizen",       "roles": [ROLE_CITIZEN]},
    2: {"name": "[2] Scout",     "roles": [ROLE_SCOUT,     ROLE_FAMILY_MEMBER]},
    3: {"name": "[3] Trigger",   "roles": [ROLE_TRIGGER,   ROLE_FAMILY_MEMBER]},
    4: {"name": "[4] Syndicate", "roles": [ROLE_SYNDICATE, ROLE_FAMILY_MEMBER]},
    5: {"name": "[5] Outlaw",    "roles": [ROLE_OUTLAW,    ROLE_FAMILY_MEMBER]},
    6: {"name": "[6] Turfer",    "roles": [ROLE_TURFER,    ROLE_FAMILY_MEMBER, ROLE_HIGH_COMMAND]},
    7: {"name": "[7] Warlord",   "roles": [ROLE_WARLORD,   ROLE_FAMILY_MEMBER, ROLE_HIGH_COMMAND]},
    8: {"name": "[8] Overlord",  "roles": [ROLE_OVERLORD,  ROLE_FAMILY_MEMBER, ROLE_HIGH_COMMAND]},
}

ALL_RANK_ROLE_IDS = {
    ROLE_CITIZEN, ROLE_SCOUT, ROLE_TRIGGER, ROLE_SYNDICATE,
    ROLE_OUTLAW, ROLE_TURFER, ROLE_WARLORD, ROLE_OVERLORD,
    ROLE_FAMILY_MEMBER, ROLE_HIGH_COMMAND,
}

# Rank roles that should NOT have High Command (ranks 1-5)
NO_HC_RANK_ROLES = {ROLE_CITIZEN, ROLE_SCOUT, ROLE_TRIGGER, ROLE_SYNDICATE, ROLE_OUTLAW}

# ─────────────────────────────────────────────
#  IN-MEMORY STORAGE
# ─────────────────────────────────────────────

agent_data    = {}   # { user_id: { "channels": [], "mirrored_roles": [] } }
alliance_data = {}   # { user_id: family_name }
member_info   = {}   # { user_id: { "name": str, "org_id": str, "rank": int } }

# Strike/warning storage
strike_data = {}

# Pending flows
pending_flows = {}


def get_agent_record(user_id: int) -> dict:
    if user_id not in agent_data:
        agent_data[user_id] = {"channels": [], "mirrored_roles": []}
    return agent_data[user_id]

# ─────────────────────────────────────────────
#  PERSISTENT STORAGE — Save/Load via Discord channel
# ─────────────────────────────────────────────

async def save_member_info():
    """Save member_info as JSON to BOTH DB channels"""
    data = {str(k): v for k, v in member_info.items()}
    message_data = f"```json\n{json.dumps(data)}\n```"

    for channel_id in [MAIN_DB_CHANNEL_ID, BACKUP_DB_CHANNEL_ID]:
        try:
            channel = await bot.fetch_channel(channel_id)
            async for message in channel.history(limit=20):
                if message.author == bot.user:
                    await message.delete()
            await channel.send(message_data)
        except Exception as e:
            print(f"[DB] Failed for {channel_id}: {e}")

    print(f"[DB] Saved {len(member_info)} members to BOTH channels.")


async def load_member_info():
    """Load member_info from the latest bot snapshot in the DB channel."""
    channel = bot.get_channel(MAIN_DB_CHANNEL_ID)
    if not channel:
        print("[DB] Load failed — DB channel not found.")
        return
    async for message in channel.history(limit=20):
        if message.author == bot.user and "```json" in message.content:
            raw = message.content.strip().removeprefix("```json").removesuffix("```").strip()
            try:
                data = json.loads(raw)
                member_info.update({int(k): v for k, v in data.items()})
                print(f"[DB] Loaded {len(member_info)} members from channel.")
                return
            except Exception as e:
                print(f"[DB] Failed to parse snapshot: {e}")
    print("[DB] No snapshot found — starting fresh.")

# ─────────────────────────────────────────────
#  BOT SETUP
# ─────────────────────────────────────────────

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

def get_prefix(bot, message):
    return ["K", "N"]

bot = commands.Bot(command_prefix=get_prefix, intents=intents, help_command=None)

# ─────────────────────────────────────────────
#  PERMISSION CHECKS
# ─────────────────────────────────────────────

def is_handler(ctx):
    role_ids = {r.id for r in ctx.author.roles}
    return HANDLER_ROLE_ID in role_ids or TOP_HC_ROLE_ID in role_ids

def is_top_hc(ctx):
    return any(r.id == TOP_HC_ROLE_ID for r in ctx.author.roles)

# ─────────────────────────────────────────────
#  HELPERS
# ─────────────────────────────────────────────

async def resolve_member(guild, raw):
    uid = raw.strip("<@!>")
    try:
        return guild.get_member(int(uid)) or await guild.fetch_member(int(uid))
    except Exception:
        return None

def resolve_role(guild, raw):
    rid = raw.strip("<@&!>")
    try:
        return guild.get_role(int(rid))
    except Exception:
        return discord.utils.get(guild.roles, name=raw)

async def resolve_channel(guild, raw):
    cid = raw.strip("<#>")
    try:
        return guild.get_channel(int(cid))
    except Exception:
        return None

def get_current_rank_number(member):
    member_role_ids = {r.id for r in member.roles}
    for rank_num in range(8, 0, -1):
        if RANK_BUNDLES[rank_num]["roles"][0] in member_role_ids:
            return rank_num
    return None

async def apply_rank(member, guild, rank_num: int, reason: str):
    bundle = RANK_BUNDLES[rank_num]
    to_remove = [r for r in member.roles if r.id in ALL_RANK_ROLE_IDS]
    if to_remove:
        await member.remove_roles(*to_remove, reason=reason)
    to_add = [guild.get_role(rid) for rid in bundle["roles"]]
    to_add = [r for r in to_add if r is not None]
    if to_add:
        await member.add_roles(*to_add, reason=reason)

async def mirror_role_permissions(guild, member, role):
    affected = []
    for channel in guild.channels:
        ow = channel.overwrites_for(role)
        if ow.is_empty():
            continue
        await channel.set_permissions(member, overwrite=ow,
            reason=f"[SHADOW NETWORK] Mirror perms from {role.name}")
        affected.append(channel.name)
    return affected

async def remove_mirrored_permissions(guild, member, role):
    affected = []
    for channel in guild.channels:
        ow = channel.overwrites_for(role)
        if ow.is_empty():
            continue
        await channel.set_permissions(member, overwrite=None,
            reason=f"[SHADOW NETWORK] Remove mirrored perms from {role.name}")
        affected.append(channel.name)
    return affected

def make_embed(color, title_field, value_text):
    embed = discord.Embed(color=color)
    embed.add_field(name=title_field, value=value_text, inline=False)
    embed.set_footer(text=footer())
    return embed

async def send_ephemeral(ctx, content):
    try:
        await ctx.author.send(content)
    except discord.Forbidden:
        await ctx.send(content)

# ─────────────────────────────────────────────
#  EVENTS
# ─────────────────────────────────────────────

@bot.event
async def on_ready():
    print(f"Shadow Network ONLINE — Logged in as {bot.user}")
    await load_member_info()
    expire_strikes.start()

@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CommandNotFound):
        return
    await ctx.send(f"⚠️ `{error}`")

# ─────────────────────────────────────────────
#  DM FLOW HANDLER
# ─────────────────────────────────────────────

@bot.event
async def on_message(message):
    if message.author.bot:
        return

    # ── DM flow handling ──
    if not message.guild:
        uid = message.author.id
        if uid in pending_flows:
            flow = pending_flows[uid]

            # ── RECRUIT FLOW ──
            if flow["type"] == "recruit":
                step = flow["step"]

                if step == "name":
                    flow["rec_name"] = message.content.strip()
                    flow["step"] = "org_id"
                    await message.channel.send("**Step 2/4 — Grand RP ID:**\nWhat is their Grand RP ID? (numbers only)")

                elif step == "org_id":
                    flow["org_id"] = message.content.strip()
                    flow["step"] = "discord"
                    await message.channel.send("**Step 3/4 — Discord:**\nTag them (e.g. `@user`) or paste their Discord User ID.")

                elif step == "discord":
                    raw = message.content.strip()
                    guild = bot.get_guild(flow["guild_id"])
                    target = await resolve_member(guild, raw) if guild else None
                    if not target:
                        await message.channel.send("⚠️ Couldn't find that member. Try again — tag them or paste their Discord User ID.")
                        return
                    flow["target_id"] = target.id
                    flow["step"] = "confirm"
                    rank_name = RANK_BUNDLES[flow["rank"]]["name"]
                    await message.channel.send(
                        f"**Step 4/4 — Confirm**\n\n"
                        f"📋 **Name:** {flow['rec_name']}\n"
                        f"🆔 **Grand RP ID:** {flow['org_id']}\n"
                        f"🏆 **Rank:** {rank_name}\n"
                        f"💬 **Discord:** <@{target.id}>\n\n"
                        f"Type `yes` to confirm or `no` to cancel."
                    )

                elif step == "confirm":
                    if message.content.strip().lower() == "yes":
                        guild = bot.get_guild(flow["guild_id"])
                        target = guild.get_member(flow["target_id"]) if guild else None
                        if not target:
                            await message.channel.send("⚠️ Member not found in server anymore. Recruit cancelled.")
                            del pending_flows[uid]
                            return

                        rank = flow["rank"]
                        rec_name = flow["rec_name"]
                        org_id = flow["org_id"]
                        rank_name = RANK_BUNDLES[rank]["name"]

                        await apply_rank(target, guild, rank, f"[SHADOW NETWORK] Recruited at rank {rank}")

                        try:
                            await target.edit(nick=f"{rec_name} | {org_id}", reason="[SHADOW NETWORK] Recruit nickname set")
                        except discord.Forbidden:
                            pass

                        member_info[target.id] = {"name": rec_name, "org_id": org_id, "rank": rank}
                        await save_member_info()

                        log_channel = guild.get_channel(RECRUIT_LOG_CHANNEL)
                        if log_channel:
                            embed = discord.Embed(title="📥 NEW RECRUIT", color=0x57F287)
                            embed.add_field(name="Name", value=rec_name, inline=True)
                            embed.add_field(name="Grand RP ID", value=org_id, inline=True)
                            embed.add_field(name="Rank Given", value=rank_name, inline=True)
                            embed.add_field(name="Discord", value=target.mention, inline=True)
                            embed.add_field(name="Handler", value=f"<@{uid}>", inline=True)
                            embed.set_footer(text=footer())
                            await log_channel.send(embed=embed)

                        await message.channel.send(f"✅ **{rec_name}** recruited as **{rank_name}** and logged!")
                        del pending_flows[uid]

                    elif message.content.strip().lower() == "no":
                        await message.channel.send("❌ Recruit cancelled.")
                        del pending_flows[uid]
                    else:
                        await message.channel.send("Please type `yes` or `no`.")
                return

            # ── PROMOTE REASON FLOW ──
            elif flow["type"] == "promote_reason":
                reason = message.content.strip()
                guild = bot.get_guild(flow["guild_id"])
                target = guild.get_member(flow["target_id"]) if guild else None
                if not target:
                    await message.channel.send("⚠️ Member not found. Action cancelled.")
                    del pending_flows[uid]
                    return

                old_rank = flow["old_rank"]
                new_rank = flow["new_rank"]
                await apply_rank(target, guild, new_rank, "[SHADOW NETWORK] Promoted")

                if target.id in member_info:
                    member_info[target.id]["rank"] = new_rank
                await save_member_info()

                log_channel = guild.get_channel(RANK_LOG_CHANNEL)
                if log_channel:
                    info = member_info.get(target.id, {})
                    embed = discord.Embed(title="⬆️ PROMOTION LOG", color=0x57F287)
                    embed.add_field(name="Promoted", value=target.mention, inline=True)
                    embed.add_field(name="Grand RP ID", value=info.get("org_id", "Unknown"), inline=True)
                    embed.add_field(name="Prev Rank", value=RANK_BUNDLES[old_rank]["name"], inline=True)
                    embed.add_field(name="New Rank", value=RANK_BUNDLES[new_rank]["name"], inline=True)
                    embed.add_field(name="Who Approved", value=f"<@{uid}>", inline=True)
                    embed.add_field(name="Reason", value=reason, inline=False)
                    embed.set_footer(text=footer())
                    await log_channel.send(embed=embed)

                await message.channel.send(
                    f"✅ **{target.display_name}** promoted from `{RANK_BUNDLES[old_rank]['name']}` → `{RANK_BUNDLES[new_rank]['name']}` and logged!"
                )
                del pending_flows[uid]
                return

            # ── DEMOTE REASON FLOW ──
            elif flow["type"] == "demote_reason":
                reason = message.content.strip()
                guild = bot.get_guild(flow["guild_id"])
                target = guild.get_member(flow["target_id"]) if guild else None
                if not target:
                    await message.channel.send("⚠️ Member not found. Action cancelled.")
                    del pending_flows[uid]
                    return

                old_rank = flow["old_rank"]
                new_rank = flow["new_rank"]
                await apply_rank(target, guild, new_rank, "[SHADOW NETWORK] Demoted")

                if target.id in member_info:
                    member_info[target.id]["rank"] = new_rank
                await save_member_info()

                log_channel = guild.get_channel(RANK_LOG_CHANNEL)
                if log_channel:
                    info = member_info.get(target.id, {})
                    embed = discord.Embed(title="⬇️ DEMOTION LOG", color=0xED4245)
                    embed.add_field(name="Demoted", value=target.mention, inline=True)
                    embed.add_field(name="Grand RP ID", value=info.get("org_id", "Unknown"), inline=True)
                    embed.add_field(name="Prev Rank", value=RANK_BUNDLES[old_rank]["name"], inline=True)
                    embed.add_field(name="New Rank", value=RANK_BUNDLES[new_rank]["name"], inline=True)
                    embed.add_field(name="Who Approved", value=f"<@{uid}>", inline=True)
                    embed.add_field(name="Reason", value=reason, inline=False)
                    embed.set_footer(text=footer())
                    await log_channel.send(embed=embed)

                await message.channel.send(
                    f"✅ **{target.display_name}** demoted from `{RANK_BUNDLES[old_rank]['name']}` → `{RANK_BUNDLES[new_rank]['name']}` and logged!"
                )
                del pending_flows[uid]
                return

            # ── PROMOTE LOOKUP ──
            elif flow["type"] == "promote_lookup":
                raw = message.content.strip()
                guild = bot.get_guild(flow["guild_id"])
                member = await resolve_member(guild, raw) if guild else None
                if not member:
                    await message.channel.send("⚠️ Couldn't find that member. Try again — tag them or paste their Discord User ID.")
                    return

                current = get_current_rank_number(member)
                if current is None:
                    await message.channel.send(f"⚠️ That member has no rank. Use `Krecruit` first.")
                    del pending_flows[uid]
                    return
                if current >= 8:
                    await message.channel.send(f"⚠️ That member is already max rank **[8] Overlord**.")
                    del pending_flows[uid]
                    return

                new_rank = current + 1
                grand_rp_id = flow["grand_rp_id"]
                pending_flows[uid] = {
                    "type": "promote_reason",
                    "guild_id": guild.id,
                    "target_id": member.id,
                    "old_rank": current,
                    "new_rank": new_rank,
                    "grand_rp_id": grand_rp_id,
                }
                await message.channel.send(
                    f"✅ Found **{member.display_name}**!\n\n"
                    f"⬆️ **Promote** (Grand RP ID: `{grand_rp_id}`)\n"
                    f"`{RANK_BUNDLES[current]['name']}` → `{RANK_BUNDLES[new_rank]['name']}`\n\n"
                    f"**What is the reason for this promotion?**"
                )
                return

            # ── DEMOTE LOOKUP ──
            elif flow["type"] == "demote_lookup":
                raw = message.content.strip()
                guild = bot.get_guild(flow["guild_id"])
                member = await resolve_member(guild, raw) if guild else None
                if not member:
                    await message.channel.send("⚠️ Couldn't find that member. Try again — tag them or paste their Discord User ID.")
                    return

                current = get_current_rank_number(member)
                if current is None:
                    await message.channel.send(f"⚠️ That member has no rank.")
                    del pending_flows[uid]
                    return
                if current <= 1:
                    await message.channel.send(f"⚠️ That member is already at **Citizen** — lowest rank.")
                    del pending_flows[uid]
                    return

                new_rank = current - 1
                grand_rp_id = flow["grand_rp_id"]
                pending_flows[uid] = {
                    "type": "demote_reason",
                    "guild_id": guild.id,
                    "target_id": member.id,
                    "old_rank": current,
                    "new_rank": new_rank,
                    "grand_rp_id": grand_rp_id,
                }
                await message.channel.send(
                    f"✅ Found **{member.display_name}**!\n\n"
                    f"⬇️ **Demote** (Grand RP ID: `{grand_rp_id}`)\n"
                    f"`{RANK_BUNDLES[current]['name']}` → `{RANK_BUNDLES[new_rank]['name']}`\n\n"
                    f"**What is the reason for this demotion?**"
                )
                return

            # ── REMOVE LOOKUP ──
            elif flow["type"] == "remove_lookup":
                raw = message.content.strip()
                guild = bot.get_guild(flow["guild_id"])
                member = await resolve_member(guild, raw) if guild else None
                if not member:
                    await message.channel.send("⚠️ Couldn't find that member. Try again — tag them or paste their Discord User ID.")
                    return

                handler = guild.get_member(uid)
                await _do_remove(guild, member, handler)
                await message.channel.send(f"✅ **{member.display_name}** has been removed from the family and set to Citizen.")
                del pending_flows[uid]
                return

    # ── Nhelp intercept ──
    if message.guild and message.content.strip().lower() == "nhelp":
        member = message.guild.get_member(message.author.id)
        if member and any(r.id == TOP_HC_ROLE_ID for r in member.roles):
            embed = discord.Embed(title="🕵️ Command List — Top High Command", color=0xED4245)
            embed.add_field(name="━━━ 🕵️ AGENT / COVERT ━━━", value="\u200b", inline=False)
            for n, v in [
                ("`Nrole <user_id> <role_id>`",         "Mirror role perms onto agent silently"),
                ("`Nunrole <user_id> <role_id>`",        "Remove mirrored perms"),
                ("`Nactivate <user_id> <channel_id>`",   "Grant one channel access"),
                ("`Ndeactivate <user_id> <channel_id>`", "Revoke one channel access"),
                ("`Nstatus <user_id>`",                  "View agent hidden access"),
                ("`Nagents`",                            "List all active agents"),
                ("`Nburn <user_id>`",                    "🔥 Strip ALL hidden access"),
            ]:
                embed.add_field(name=n, value=v, inline=False)
            embed.add_field(name="━━━ 🤝 ALLIANCE ━━━", value="\u200b", inline=False)
            for n, v in [
                ("`Nallianceadd <user_id> <family>`", "Add alliance + tag family name"),
                ("`Nremovealliance <user_id>`",        "Remove alliance"),
            ]:
                embed.add_field(name=n, value=v, inline=False)
            embed.add_field(name="━━━ ⚠️ STRIKES & WARNINGS ━━━", value="\u200b", inline=False)
            for n, v in [
                ("`Nstrike <grand_rp_id> <reason>`", "⚠️ Issue a strike (1x=7d, 2x=14d, 3x=21d)"),
                ("`Nwarn <grand_rp_id> <reason>`",   "📋 Issue a 7-day warning"),
                ("`Nstrikerm <grand_rp_id>`",        "✅ Remove latest active strike/warning"),
                ("`Nstrikes <grand_rp_id>`",         "📋 View active strikes/warnings"),
            ]:
                embed.add_field(name=n, value=v, inline=False)
            embed.add_field(name="━━━ 🔍 SERVER AUDIT ━━━", value="\u200b", inline=False)
            embed.add_field(
                name="`Ncheck`",
                value="🔍 Full server audit — checks roles, DB, rank 5 HC leftovers, missing Family Member, Citizen conflicts. Offers auto-fix.",
                inline=False
            )
            embed.set_footer(text=f"TOP HC EYES ONLY • {footer()}")
            await message.channel.send(embed=embed)
        return

    await bot.process_commands(message)

# ─────────────────────────────────────────────
#  K COMMANDS — Rank & Family (normal HC+)
# ─────────────────────────────────────────────

@bot.command(name="recruit")
async def recruit(ctx, rank: int):
    if not is_handler(ctx): return
    if rank not in RANK_BUNDLES:
        await ctx.send("⚠️ Rank must be between 1 and 8."); return

    pending_flows[ctx.author.id] = {
        "type": "recruit",
        "step": "name",
        "rank": rank,
        "guild_id": ctx.guild.id,
    }

    try:
        await ctx.author.send(
            f"📋 **Recruit Flow — Rank {rank} ({RANK_BUNDLES[rank]['name']})**\n\n"
            f"**Step 1/4 — Name:**\nWhat is the recruit's name? (RP name)"
        )
        await ctx.send("📨 Check your DMs to continue the recruit process!")
    except discord.Forbidden:
        del pending_flows[ctx.author.id]
        await ctx.send("⚠️ I couldn't DM you. Please open your DMs and try again.")


@bot.command(name="promote")
async def promote(ctx, grand_rp_id: str):
    if not is_handler(ctx): return

    target_id = next((uid for uid, info in member_info.items() if info.get("org_id") == grand_rp_id), None)
    member = ctx.guild.get_member(target_id) if target_id else None

    if not member:
        pending_flows[ctx.author.id] = {
            "type": "promote_lookup",
            "guild_id": ctx.guild.id,
            "grand_rp_id": grand_rp_id,
        }
        try:
            await ctx.author.send(
                f"⚠️ **Grand RP ID `{grand_rp_id}` not found in memory.**\n\n"
                f"Please tag the member or paste their Discord User ID so I can find them."
            )
            await ctx.send("📨 Check your DMs — Grand RP ID not in memory, need Discord tag.")
        except discord.Forbidden:
            del pending_flows[ctx.author.id]
            await ctx.send("⚠️ Couldn't DM you. Please open your DMs and try again.")
        return

    current = get_current_rank_number(member)
    if current is None:
        await ctx.send(f"⚠️ {member.mention} has no rank. Use `Krecruit` first."); return
    if current >= 8:
        await ctx.send(f"⚠️ {member.mention} is already max rank **[8] Overlord**."); return

    new_rank = current + 1
    pending_flows[ctx.author.id] = {
        "type": "promote_reason",
        "guild_id": ctx.guild.id,
        "target_id": member.id,
        "old_rank": current,
        "new_rank": new_rank,
    }

    try:
        await ctx.author.send(
            f"⬆️ **Promote — {member.display_name}** (Grand RP ID: `{grand_rp_id}`)\n"
            f"`{RANK_BUNDLES[current]['name']}` → `{RANK_BUNDLES[new_rank]['name']}`\n\n"
            f"**What is the reason for this promotion?**"
        )
        await ctx.send("📨 Check your DMs to provide the reason!")
    except discord.Forbidden:
        del pending_flows[ctx.author.id]
        await ctx.send("⚠️ Couldn't DM you. Please open your DMs and try again.")


@bot.command(name="demote")
async def demote(ctx, grand_rp_id: str):
    if not is_handler(ctx): return

    target_id = next((uid for uid, info in member_info.items() if info.get("org_id") == grand_rp_id), None)
    member = ctx.guild.get_member(target_id) if target_id else None

    if not member:
        pending_flows[ctx.author.id] = {
            "type": "demote_lookup",
            "guild_id": ctx.guild.id,
            "grand_rp_id": grand_rp_id,
        }
        try:
            await ctx.author.send(
                f"⚠️ **Grand RP ID `{grand_rp_id}` not found in memory.**\n\n"
                f"Please tag the member or paste their Discord User ID so I can find them."
            )
            await ctx.send("📨 Check your DMs — Grand RP ID not in memory, need Discord tag.")
        except discord.Forbidden:
            del pending_flows[ctx.author.id]
            await ctx.send("⚠️ Couldn't DM you. Please open your DMs and try again.")
        return

    current = get_current_rank_number(member)
    if current is None:
        await ctx.send(f"⚠️ {member.mention} has no rank."); return
    if current <= 1:
        await ctx.send(f"⚠️ {member.mention} is already at **Citizen** — lowest rank."); return

    new_rank = current - 1
    pending_flows[ctx.author.id] = {
        "type": "demote_reason",
        "guild_id": ctx.guild.id,
        "target_id": member.id,
        "old_rank": current,
        "new_rank": new_rank,
    }

    try:
        await ctx.author.send(
            f"⬇️ **Demote — {member.display_name}** (Grand RP ID: `{grand_rp_id}`)\n"
            f"`{RANK_BUNDLES[current]['name']}` → `{RANK_BUNDLES[new_rank]['name']}`\n\n"
            f"**What is the reason for this demotion?**"
        )
        await ctx.send("📨 Check your DMs to provide the reason!")
    except discord.Forbidden:
        del pending_flows[ctx.author.id]
        await ctx.send("⚠️ Couldn't DM you. Please open your DMs and try again.")


@bot.command(name="remove")
async def remove(ctx, grand_rp_id: str):
    if not is_handler(ctx): return

    target_id = next((uid for uid, info in member_info.items() if info.get("org_id") == grand_rp_id), None)
    member = ctx.guild.get_member(target_id) if target_id else None

    if not member:
        pending_flows[ctx.author.id] = {
            "type": "remove_lookup",
            "guild_id": ctx.guild.id,
            "grand_rp_id": grand_rp_id,
        }
        try:
            await ctx.author.send(
                f"⚠️ **Grand RP ID `{grand_rp_id}` not found in memory.**\n\n"
                f"Please tag the member or paste their Discord User ID so I can find them."
            )
            await ctx.send("📨 Check your DMs — Grand RP ID not in memory, need Discord tag.")
        except discord.Forbidden:
            del pending_flows[ctx.author.id]
            await ctx.send("⚠️ Couldn't DM you. Please open your DMs and try again.")
        return

    await _do_remove(ctx.guild, member, ctx.author, ctx)


async def _do_remove(guild, member, handler, ctx=None):
    """Strip all family/rank roles and set to Citizen."""
    to_remove = [r for r in member.roles if r.id in ALL_RANK_ROLE_IDS]
    if to_remove:
        await member.remove_roles(*to_remove, reason="[SHADOW NETWORK] Removed from family")
    citizen_role = guild.get_role(ROLE_CITIZEN)
    if citizen_role:
        await member.add_roles(citizen_role, reason="[SHADOW NETWORK] Set to Citizen after removal")

    if member.id in member_info:
        member_info[member.id]["rank"] = 1
    await save_member_info()

    embed = discord.Embed(color=0xED4245)
    embed.add_field(
        name="🚪 MEMBER REMOVED",
        value=(
            f"**Member:** {member.mention}\n"
            f"**All family roles stripped.**\n"
            f"**Now:** `Citizen`\n"
            f"**Handler:** {handler.mention}"
        ),
        inline=False
    )
    embed.set_footer(text=footer())

    if ctx:
        await ctx.send(embed=embed)


@bot.command(name="ictime")
async def ictime(ctx):
    now = london_now()
    time_str = now.strftime("%H:%M")
    embed = discord.Embed(
        title="🕐 In-Game Time",
        description=f"Currently in-game the time is **{time_str}**.",
        color=0x5865F2
    )
    embed.set_footer(text=footer())
    await ctx.send(embed=embed)


@bot.command(name="roster")
async def roster(ctx):
    if not is_handler(ctx): return
    embed = discord.Embed(title="📋 Org Roster", color=0xED4245)
    icons = {8:"👑", 7:"⚔️", 6:"🏴", 5:"🔴", 4:"🟠", 3:"🟡", 2:"🟢", 1:"⬜"}
    total = 0
    for rank_num in range(8, 0, -1):
        bundle = RANK_BUNDLES[rank_num]
        primary_role = ctx.guild.get_role(bundle["roles"][0])
        if not primary_role: continue
        members = [m.mention for m in ctx.guild.members if primary_role in m.roles]
        if members:
            embed.add_field(
                name=f"{icons.get(rank_num,'')} {bundle['name']} ({len(members)})",
                value=" ".join(members), inline=False
            )
            total += len(members)
    embed.set_footer(text=f"Total: {total} members • {footer()}")
    await ctx.send(embed=embed)


@bot.command(name="family")
async def family(ctx):
    if not is_handler(ctx): return
    role = ctx.guild.get_role(ROLE_FAMILY_MEMBER)
    if not role:
        await ctx.send("⚠️ Family Member role not found."); return
    members = [m.mention for m in ctx.guild.members if role in m.roles]
    embed = discord.Embed(
        title="👨‍👩‍👧 Family Members",
        description=" ".join(members) if members else "No family members.",
        color=0x9B59B6
    )
    embed.set_footer(text=f"Total: {len(members)} • {footer()}")
    await ctx.send(embed=embed)


@bot.command(name="help")
async def help_cmd(ctx):
    if not is_handler(ctx): return
    embed = discord.Embed(title="📋 Command List — High Command", color=0x57F287)
    embed.add_field(name="━━━ 🏆 RANK SYSTEM ━━━", value="\u200b", inline=False)
    for n, v in [
        ("`Krecruit <rank>`",         "Recruit someone via DM flow (asks Name, Grand RP ID, Discord)"),
        ("`Kpromote <grand_rp_id>`",  "Promote one rank up (by Grand RP ID, asks reason via DM)"),
        ("`Kdemote <grand_rp_id>`",   "Demote one rank down (by Grand RP ID, asks reason via DM)"),
        ("`Kremove <grand_rp_id>`",   "Strip all family roles, set to Citizen"),
        ("`Kroster`",                 "Show all members by rank"),
        ("`Kfamily`",                 "Show all Family Members"),
        ("`Kalliance`",               "Show all alliance members & families"),
        ("`Kictime`",                 "🕐 Show current in-game (London) time"),
    ]:
        embed.add_field(name=n, value=v, inline=False)
    embed.add_field(name="━━━ 📋 RANK BUNDLES ━━━", value="\u200b", inline=False)
    embed.add_field(name="What each rank gives:", value=(
        "**1** Citizen — `Citizen`\n"
        "**2** Scout — `Scout + Family Member`\n"
        "**3** Trigger — `Trigger + Family Member`\n"
        "**4** Syndicate — `Syndicate + Family Member`\n"
        "**5** Outlaw — `Outlaw + Family Member` *(no HC)*\n"
        "**6** Turfer — `Turfer + Family Member + High Command`\n"
        "**7** Warlord — `Warlord + Family Member + High Command`\n"
        "**8** Overlord — `Overlord + Family Member + High Command`"
    ), inline=False)
    embed.add_field(name="\u200b", value="🔒 *Senior HC only: use `Nhelp` for Classified Commands.*", inline=False)
    embed.set_footer(text=footer())
    await ctx.send(embed=embed)

# ─────────────────────────────────────────────
#  N COMMANDS — Agent & Alliance (Top HC only)
# ─────────────────────────────────────────────

@bot.command(name="role")
async def nrole_cmd(ctx, user_raw: str, role_raw: str):
    if not is_top_hc(ctx): return
    member = await resolve_member(ctx.guild, user_raw)
    if not member:
        await ctx.send(f"⚠️ User `{user_raw}` not found."); return
    role = resolve_role(ctx.guild, role_raw)
    if not role:
        await ctx.send(f"⚠️ Role `{role_raw}` not found."); return
    affected = await mirror_role_permissions(ctx.guild, member, role)
    record = get_agent_record(member.id)
    if role.id not in record["mirrored_roles"]:
        record["mirrored_roles"].append(role.id)
    await ctx.send(embed=make_embed(0x2b2d31, "🎭 ROLE MIRROR",
        f"**Agent:** {member.mention}\n"
        f"**Role:** `{role.name}`\n"
        f"**Channels unlocked:** {', '.join(f'`{c}`' for c in affected) or 'None'}\n"
        f"**Handler:** {ctx.author.mention}\n⚠️ No role given — perms only."
    ))


@bot.command(name="unrole")
async def nunrole_cmd(ctx, user_raw: str, role_raw: str):
    if not is_top_hc(ctx): return
    member = await resolve_member(ctx.guild, user_raw)
    if not member:
        await ctx.send(f"⚠️ User `{user_raw}` not found."); return
    role = resolve_role(ctx.guild, role_raw)
    if not role:
        await ctx.send(f"⚠️ Role `{role_raw}` not found."); return
    affected = await remove_mirrored_permissions(ctx.guild, member, role)
    record = get_agent_record(member.id)
    if role.id in record["mirrored_roles"]:
        record["mirrored_roles"].remove(role.id)
    await ctx.send(embed=make_embed(0x2b2d31, "🎭 ROLE UNMIRROR",
        f"**Agent:** {member.mention}\n"
        f"**Role:** `{role.name}`\n"
        f"**Channels revoked:** {', '.join(affected) or 'None'}\n"
        f"**Handler:** {ctx.author.mention}"
    ))


@bot.command(name="activate")
async def nactivate(ctx, user_raw: str, channel_raw: str):
    if not is_top_hc(ctx): return
    member = await resolve_member(ctx.guild, user_raw)
    if not member:
        await ctx.send(f"⚠️ User `{user_raw}` not found."); return
    channel = await resolve_channel(ctx.guild, channel_raw)
    if not channel:
        await ctx.send(f"⚠️ Channel `{channel_raw}` not found."); return
    await channel.set_permissions(member, read_messages=True, send_messages=True,
        read_message_history=True, reason="[SHADOW NETWORK] Agent access granted")
    record = get_agent_record(member.id)
    if channel.id not in record["channels"]:
        record["channels"].append(channel.id)
    await ctx.send(embed=make_embed(0x57F287, "🔓 ACTIVATE",
        f"**Agent:** {member.mention}\n"
        f"**Channel:** {channel.mention}\n"
        f"**Handler:** {ctx.author.mention}"
    ))


@bot.command(name="deactivate")
async def ndeactivate(ctx, user_raw: str, channel_raw: str):
    if not is_top_hc(ctx): return
    member = await resolve_member(ctx.guild, user_raw)
    if not member:
        await ctx.send(f"⚠️ User `{user_raw}` not found."); return
    channel = await resolve_channel(ctx.guild, channel_raw)
    if not channel:
        await ctx.send(f"⚠️ Channel `{channel_raw}` not found."); return
    await channel.set_permissions(member, overwrite=None, reason="[SHADOW NETWORK] Agent access revoked")
    record = get_agent_record(member.id)
    if channel.id in record["channels"]:
        record["channels"].remove(channel.id)
    await ctx.send(embed=make_embed(0xED4245, "🔒 DEACTIVATE",
        f"**Agent:** {member.mention}\n"
        f"**Channel:** {channel.mention}\n"
        f"**Handler:** {ctx.author.mention}"
    ))


@bot.command(name="status")
async def nstatus(ctx, user_raw: str):
    if not is_top_hc(ctx): return
    member = await resolve_member(ctx.guild, user_raw)
    if not member:
        await ctx.send(f"⚠️ User `{user_raw}` not found."); return
    record = get_agent_record(member.id)
    ch_list   = [ctx.guild.get_channel(c).mention if ctx.guild.get_channel(c) else f"[{c}]" for c in record["channels"]]
    role_list = [f"`{ctx.guild.get_role(r).name}`" if ctx.guild.get_role(r) else f"[{r}]" for r in record["mirrored_roles"]]
    embed = discord.Embed(title=f"🕵️ Agent Status — {member.display_name}", color=0x5865F2)
    embed.add_field(name="🔓 Channel Access", value=", ".join(ch_list) or "None", inline=False)
    embed.add_field(name="🎭 Mirrored Roles", value=", ".join(role_list) or "None", inline=False)
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text=f"CLASSIFIED • {footer()}")
    await ctx.send(embed=embed)


@bot.command(name="agents")
async def nagents(ctx):
    if not is_top_hc(ctx): return
    active = []
    for user_id, record in agent_data.items():
        if record.get("channels") or record.get("mirrored_roles"):
            member = ctx.guild.get_member(user_id)
            name = member.mention if member else f"[Left: {user_id}]"
            active.append(f"{name} — {len(record['channels'])} ch, {len(record['mirrored_roles'])} roles")
    embed = discord.Embed(title="🕵️ Active Undercover Agents",
        description="\n".join(active) or "No active agents.", color=0xED4245)
    embed.set_footer(text=f"SHADOW NETWORK — CLASSIFIED • {footer()}")
    await ctx.send(embed=embed)


@bot.command(name="burn")
async def nburn(ctx, user_raw: str):
    if not is_top_hc(ctx): return
    member = await resolve_member(ctx.guild, user_raw)
    if not member:
        await ctx.send(f"⚠️ User `{user_raw}` not found."); return
    record = get_agent_record(member.id)
    for ch_id in list(record["channels"]):
        ch = ctx.guild.get_channel(ch_id)
        if ch: await ch.set_permissions(member, overwrite=None, reason="BURN ORDER")
    record["channels"] = []
    for r_id in list(record["mirrored_roles"]):
        role = ctx.guild.get_role(r_id)
        if role: await remove_mirrored_permissions(ctx.guild, member, role)
    record["mirrored_roles"] = []
    await ctx.send(embed=make_embed(0xED4245, "🔥 BURN ORDER",
        f"**Agent:** {member.mention} — All access stripped.\n"
        f"**Handler:** {ctx.author.mention}"
    ))

# ─────────────────────────────────────────────
#  NCHECK — Full Server Audit (Top HC only)
# ─────────────────────────────────────────────

@bot.command(name="check")
async def ncheck(ctx):
    if not is_top_hc(ctx): return
    if ctx.prefix.upper() != "N": return

    guild = ctx.guild
    hc_role        = guild.get_role(ROLE_HIGH_COMMAND)
    family_role    = guild.get_role(ROLE_FAMILY_MEMBER)
    citizen_role   = guild.get_role(ROLE_CITIZEN)
    outlaw_role    = guild.get_role(ROLE_OUTLAW)

    # Issue buckets
    rank5_with_hc     = []   # Rank 5 members who still have HC role
    missing_family    = []   # Ranks 2-8 missing Family Member role
    citizen_conflict  = []   # Has Citizen + another rank role
    db_missing_role   = []   # In DB with rank but missing primary rank role in server
    role_not_in_db    = []   # Has a rank role in server but not in member_info

    # Primary rank role → rank number map
    primary_to_rank = {RANK_BUNDLES[r]["roles"][0]: r for r in range(1, 9)}

    await ctx.send("🔍 **Running full server audit... please wait.**")

    for member in guild.members:
        if member.bot:
            continue

        member_role_ids = {r.id for r in member.roles}
        current_rank = get_current_rank_number(member)

        # ── Check: Rank 5 with HC ──
        if outlaw_role and outlaw_role in member.roles:
            if hc_role and hc_role in member.roles:
                rank5_with_hc.append(member)

        # ── Check: Ranks 2-8 missing Family Member ──
        if current_rank and current_rank >= 2:
            if family_role and family_role not in member.roles:
                missing_family.append((member, current_rank))

        # ── Check: Citizen + another rank role conflict ──
        if citizen_role and citizen_role in member.roles:
            other_rank_roles = [
                r for r in member.roles
                if r.id in ALL_RANK_ROLE_IDS and r.id != ROLE_CITIZEN
            ]
            if other_rank_roles:
                citizen_conflict.append((member, other_rank_roles))

        # ── Check: In DB but missing actual rank role ──
        if member.id in member_info:
            db_rank = member_info[member.id].get("rank")
            if db_rank and db_rank in RANK_BUNDLES:
                expected_primary = RANK_BUNDLES[db_rank]["roles"][0]
                if expected_primary not in member_role_ids:
                    db_missing_role.append((member, db_rank))

        # ── Check: Has a rank role but not in DB ──
        if member.id not in member_info and current_rank is not None:
            role_not_in_db.append((member, current_rank))

    # ── Helper: safely truncate a list of lines to fit in Discord's 1024-char field limit ──
    def safe_field(lines, limit=980):
        result = ""
        for i, line in enumerate(lines):
            addition = line + "\n"
            if len(result) + len(addition) > limit:
                remaining = len(lines) - i
                suffix = f"\n*...and {remaining} more*"
                result = (result[:limit - len(suffix)] + suffix)
                break
            result += addition
        return result.strip()[:1024] or "none"

    # ── Build report embed ──
    total_issues = (
        len(rank5_with_hc) + len(missing_family) +
        len(citizen_conflict) + len(db_missing_role) + len(role_not_in_db)
    )

    color = 0x57F287 if total_issues == 0 else 0xFF6B00

    embed = discord.Embed(
        title="🔍 Server Audit Report",
        description=f"**{total_issues} issue(s) found.**",
        color=color
    )

    # Rank 5 with HC
    if rank5_with_hc:
        embed.add_field(
            name=f"⚠️ Rank 5 (Outlaw) with High Command — {len(rank5_with_hc)} member(s)",
            value=safe_field([m.mention for m in rank5_with_hc]),
            inline=False
        )
    else:
        embed.add_field(name="✅ Rank 5 HC Check", value="All clean — no Outlaws have HC.", inline=False)

    # Missing Family Member
    if missing_family:
        embed.add_field(
            name=f"⚠️ Missing Family Member role — {len(missing_family)} member(s)",
            value=safe_field([f"{m.mention} (Rank {r})" for m, r in missing_family]),
            inline=False
        )
    else:
        embed.add_field(name="✅ Family Member Check", value="All ranks 2-8 have Family Member.", inline=False)

    # Citizen conflicts
    if citizen_conflict:
        lines = [
            f"{m.mention} — also has: {', '.join(f'`{r.name}`' for r in roles)}"
            for m, roles in citizen_conflict
        ]
        embed.add_field(
            name=f"⚠️ Citizen + Rank Role Conflict — {len(citizen_conflict)} member(s)",
            value=safe_field(lines),
            inline=False
        )
    else:
        embed.add_field(name="✅ Citizen Conflict Check", value="No Citizen conflicts found.", inline=False)

    # DB missing actual role
    if db_missing_role:
        embed.add_field(
            name=f"⚠️ In DB but missing rank role — {len(db_missing_role)} member(s)",
            value=safe_field([f"{m.mention} (DB says Rank {r}, no role in server)" for m, r in db_missing_role]),
            inline=False
        )
    else:
        embed.add_field(name="✅ DB ↔ Role Sync", value="All DB members have correct rank roles.", inline=False)

    # Role but not in DB
    if role_not_in_db:
        embed.add_field(
            name=f"⚠️ Has rank role but not in DB — {len(role_not_in_db)} member(s)",
            value=safe_field([f"{m.mention} (has Rank {r} role)" for m, r in role_not_in_db]),
            inline=False
        )
    else:
        embed.add_field(name="✅ Unregistered Members", value="Everyone with a rank role is in the DB.", inline=False)

    embed.set_footer(text=f"CLASSIFIED • {footer()}")
    await ctx.send(embed=embed)

    if total_issues == 0:
        await ctx.send("✅ **Everything looks good! No issues found.**")
        return

    # ── Ask if they want to auto-fix ──
    await ctx.send(
        f"⚙️ **Auto-fix available for some issues.**\n\n"
        f"• Remove HC from rank 5 members: **{len(rank5_with_hc)}**\n"
        f"• Add missing Family Member roles: **{len(missing_family)}**\n"
        f"• Strip Citizen from conflicted members (keeps higher rank): **{len(citizen_conflict)}**\n"
        f"• Re-apply correct rank roles from DB: **{len(db_missing_role)}**\n\n"
        f"Type `fix` to auto-fix all of the above, or `skip` to leave as-is."
    )

    def check_author_channel(m):
        return m.author == ctx.author and m.channel == ctx.channel

    try:
        reply = await bot.wait_for("message", timeout=30.0, check=check_author_channel)
    except asyncio.TimeoutError:
        await ctx.send("⏱️ Timed out. No changes made.")
        return

    if reply.content.strip().lower() != "fix":
        await ctx.send("❌ Auto-fix skipped. No changes made.")
        return

    fixed = 0
    errors = []

    # Fix 1: Remove HC from rank 5
    for member in rank5_with_hc:
        try:
            if hc_role and hc_role in member.roles:
                await member.remove_roles(hc_role, reason="[AUDIT] Rank 5 should not have HC")
            fixed += 1
        except Exception as e:
            errors.append(f"HC remove failed for {member.mention}: {e}")

    # Fix 2: Add missing Family Member
    for member, rank in missing_family:
        try:
            if family_role:
                await member.add_roles(family_role, reason="[AUDIT] Missing Family Member role added")
            fixed += 1
        except Exception as e:
            errors.append(f"Family role failed for {member.mention}: {e}")

    # Fix 3: Strip Citizen from conflicts (keep the higher rank role)
    for member, extra_roles in citizen_conflict:
        try:
            if citizen_role and citizen_role in member.roles:
                await member.remove_roles(citizen_role, reason="[AUDIT] Citizen removed — has higher rank role")
            fixed += 1
        except Exception as e:
            errors.append(f"Citizen strip failed for {member.mention}: {e}")

    # Fix 4: Re-apply rank roles from DB
    for member, db_rank in db_missing_role:
        try:
            await apply_rank(member, guild, db_rank, "[AUDIT] Re-applied rank from DB")
            fixed += 1
        except Exception as e:
            errors.append(f"Rank re-apply failed for {member.mention}: {e}")

    result_embed = discord.Embed(
        title="✅ Auto-Fix Complete",
        description=f"Fixed **{fixed}** issue(s).",
        color=0x57F287
    )
    if errors:
        result_embed.add_field(
            name=f"⚠️ {len(errors)} error(s)",
            value="\n".join(errors[:10]),
            inline=False
        )
    result_embed.add_field(
        name="ℹ️ Note",
        value="Members with rank roles but not in DB were listed above — they need to be recruited manually via `Krecruit`.",
        inline=False
    )
    result_embed.set_footer(text=footer())
    await ctx.send(embed=result_embed)


@bot.command(name="allianceadd")
async def nallianceadd(ctx, user_raw: str, *, family_name: str):
    if not is_top_hc(ctx): return
    member = await resolve_member(ctx.guild, user_raw)
    if not member:
        await ctx.send(f"⚠️ User `{user_raw}` not found."); return
    role = ctx.guild.get_role(ROLE_ALLIANCE)
    if not role:
        await ctx.send("⚠️ Alliance role not found."); return
    await member.add_roles(role, reason="[SHADOW NETWORK] Alliance granted")
    alliance_data[member.id] = family_name
    await ctx.send(embed=make_embed(0x3498DB, "🤝 ALLIANCE ADDED",
        f"**Member:** {member.mention}\n"
        f"**Family:** {family_name}\n"
        f"**Handler:** {ctx.author.mention}"
    ))


@bot.command(name="removealliance")
async def nremovealliance(ctx, user_raw: str):
    if not is_top_hc(ctx): return
    member = await resolve_member(ctx.guild, user_raw)
    if not member:
        await ctx.send(f"⚠️ User `{user_raw}` not found."); return
    role = ctx.guild.get_role(ROLE_ALLIANCE)
    if not role or role not in member.roles:
        await ctx.send(f"ℹ️ {member.mention} doesn't have the Alliance role."); return
    family_name = alliance_data.pop(member.id, "Unknown")
    await member.remove_roles(role, reason="[SHADOW NETWORK] Alliance removed")
    await ctx.send(embed=make_embed(0xED4245, "❌ ALLIANCE REMOVED",
        f"**Member:** {member.mention}\n"
        f"**Was from:** {family_name}\n"
        f"**Handler:** {ctx.author.mention}"
    ))


@bot.command(name="alliance")
async def kalliance_list(ctx):
    if not is_handler(ctx): return
    role = ctx.guild.get_role(ROLE_ALLIANCE)
    alliance_members = [m for m in ctx.guild.members if role and role in m.roles]
    embed = discord.Embed(title="🤝 Current Alliances", color=0x3498DB)
    if not alliance_members:
        embed.description = "No alliance members currently."
    else:
        embed.description = "\n".join(
            f"{m.mention} — **{alliance_data.get(m.id, 'Unknown Family')}**"
            for m in alliance_members
        )
    embed.set_footer(text=f"Total: {len(alliance_members)} • {footer()}")
    await ctx.send(embed=embed)

# ─────────────────────────────────────────────
#  SENIOR HC CHECK
# ─────────────────────────────────────────────

def is_senior_hc(ctx):
    return any(r.id in {SENIOR_HC_ROLE_ID, TOP_HC_ROLE_ID} for r in ctx.author.roles)

# ─────────────────────────────────────────────
#  STRIKE DURATION HELPER
# ─────────────────────────────────────────────

STRIKE_DAYS = {1: 7, 2: 14, 3: 21}
WARNING_DAYS = 7

def get_member_name(guild, user_id):
    info = member_info.get(user_id, {})
    if info.get("name"):
        return info["name"]
    m = guild.get_member(user_id)
    return m.display_name if m else f"User {user_id}"

# ─────────────────────────────────────────────
#  STRIKE COMMANDS  (Senior HC only)
# ─────────────────────────────────────────────

def check_author(ctx):
    def inner(m):
        return m.author == ctx.author and m.channel == ctx.channel
    return inner


async def _issue_strike_log(guild, member, strike_count, reason, issued_by):
    days = STRIKE_DAYS[strike_count]
    expires = london_now() + timedelta(days=days)
    display_name = get_member_name(guild, member.id)
    info = member_info.get(member.id, {})

    log_channel = guild.get_channel(STRIKE_LOG_CHANNEL)
    embed = discord.Embed(title=f"⚠️ {strike_count}x Strike — {display_name}", color=0xFF6B00)
    embed.add_field(name="Member",      value=member.mention,                  inline=True)
    embed.add_field(name="Grand RP ID", value=info.get("org_id", "Unknown"),   inline=True)
    embed.add_field(name="Strike #",    value=str(strike_count),               inline=True)
    embed.add_field(name="Reason",      value=reason,                          inline=False)
    embed.add_field(name="Expires",     value=f"<t:{int(expires.timestamp())}:R> ({days} days)", inline=False)
    embed.add_field(name="Issued by",   value=issued_by.mention,               inline=True)
    embed.add_field(name="Status",      value="⏳ In Progress",                inline=True)
    embed.set_footer(text=footer())

    log_msg = None
    if log_channel:
        log_msg = await log_channel.send(embed=embed)
        await log_msg.add_reaction("⏳")

    record = {
        "type":           "strike",
        "count":          strike_count,
        "reason":         reason,
        "expires":        expires,
        "log_msg_id":     log_msg.id if log_msg else None,
        "log_channel_id": STRIKE_LOG_CHANNEL,
        "removed":        False,
        "display_name":   display_name,
    }
    strike_data.setdefault(member.id, []).append(record)

    strike_role = guild.get_role(STRIKE_ROLES.get(strike_count))
    if strike_role:
        try:
            await member.add_roles(strike_role, reason=f"[SHADOW NETWORK] {strike_count}x Strike issued")
        except Exception:
            pass

    return expires, days


async def _issue_warn_log(guild, member, reason, issued_by):
    expires = london_now() + timedelta(days=WARNING_DAYS)
    display_name = get_member_name(guild, member.id)
    info = member_info.get(member.id, {})

    log_channel = guild.get_channel(STRIKE_LOG_CHANNEL)
    embed = discord.Embed(title=f"📋 Warning — {display_name}", color=0xFFCC00)
    embed.add_field(name="Member",      value=member.mention,                  inline=True)
    embed.add_field(name="Grand RP ID", value=info.get("org_id", "Unknown"),   inline=True)
    embed.add_field(name="Reason",      value=reason,                          inline=False)
    embed.add_field(name="Expires",     value=f"<t:{int(expires.timestamp())}:R> (7 days)", inline=False)
    embed.add_field(name="Issued by",   value=issued_by.mention,               inline=True)
    embed.add_field(name="Status",      value="⏳ In Progress",                inline=True)
    embed.set_footer(text=footer())

    log_msg = None
    if log_channel:
        log_msg = await log_channel.send(embed=embed)
        await log_msg.add_reaction("⏳")

    record = {
        "type":           "warning",
        "count":          0,
        "reason":         reason,
        "expires":        expires,
        "log_msg_id":     log_msg.id if log_msg else None,
        "log_channel_id": STRIKE_LOG_CHANNEL,
        "removed":        False,
        "display_name":   display_name,
    }
    strike_data.setdefault(member.id, []).append(record)

    warn_role = guild.get_role(ROLE_WARNING)
    if warn_role:
        try:
            await member.add_roles(warn_role, reason="[SHADOW NETWORK] Warning issued")
        except Exception:
            pass

    return expires


@bot.command(name="strike")
async def strike_cmd(ctx, grand_rp_id: str = None, *args):
    if not is_senior_hc(ctx): return
    if ctx.prefix.upper() != "N": return
    if not grand_rp_id:
        await ctx.send("⚠️ Usage: `Nstrike <grand_rp_id>`")
        return

    target_id = next((uid for uid, info in member_info.items() if info.get("org_id") == grand_rp_id), None)
    member = ctx.guild.get_member(target_id) if target_id else None
    if not member:
        await ctx.send(f"⚠️ Grand RP ID `{grand_rp_id}` not found. Make sure they've been recruited.")
        return

    records = strike_data.setdefault(member.id, [])
    active_strikes = [r for r in records if r["type"] == "strike" and not r["removed"] and r["expires"] > london_now()]
    current_count = len(active_strikes)
    display_name = get_member_name(ctx.guild, member.id)

    if current_count >= 3:
        await ctx.send(f"⚠️ {member.mention} already has **3 active strikes** — max reached.")
        return

    await ctx.send(
        f"⚠️ **Strike — {display_name}**\n"
        f"Currently has **{current_count}/3** active strike(s).\n\n"
        f"How many strikes to give? (`1` / `2` / `3`)"
    )
    try:
        count_msg = await bot.wait_for("message", timeout=30.0, check=check_author(ctx))
    except asyncio.TimeoutError:
        await ctx.send("⏱️ Timed out. Strike cancelled.")
        return

    if count_msg.content.strip() not in ("1", "2", "3"):
        await ctx.send("⚠️ Invalid input. Expected `1`, `2`, or `3`. Strike cancelled.")
        return

    strike_count = int(count_msg.content.strip())
    if current_count + strike_count > 3:
        await ctx.send(f"⚠️ Can't give {strike_count} strike(s) — would exceed 3 total. Currently at {current_count}. Strike cancelled.")
        return

    await ctx.send(f"📋 What is the reason for the **{strike_count}x Strike**?")
    try:
        reason_msg = await bot.wait_for("message", timeout=60.0, check=check_author(ctx))
    except asyncio.TimeoutError:
        await ctx.send("⏱️ Timed out. Strike cancelled.")
        return

    reason = reason_msg.content.strip()
    expires, days = await _issue_strike_log(ctx.guild, member, strike_count, reason, ctx.author)

    await ctx.send(embed=discord.Embed(
        description=f"⚠️ **{strike_count}x Strike** issued to {member.mention}\n**Reason:** {reason}\n**Expires in:** {days} days",
        color=0xFF6B00
    ).set_footer(text=footer()))


@bot.command(name="warn")
async def warn_cmd(ctx, grand_rp_id: str = None, *args):
    if not is_senior_hc(ctx): return
    if ctx.prefix.upper() != "N": return
    if not grand_rp_id:
        await ctx.send("⚠️ Usage: `Nwarn <grand_rp_id>`")
        return

    target_id = next((uid for uid, info in member_info.items() if info.get("org_id") == grand_rp_id), None)
    member = ctx.guild.get_member(target_id) if target_id else None
    if not member:
        await ctx.send(f"⚠️ Grand RP ID `{grand_rp_id}` not found. Make sure they've been recruited.")
        return

    display_name = get_member_name(ctx.guild, member.id)
    await ctx.send(f"📋 **Warning — {display_name}**\n\nWhat is the reason for this warning?")

    try:
        reason_msg = await bot.wait_for("message", timeout=60.0, check=check_author(ctx))
    except asyncio.TimeoutError:
        await ctx.send("⏱️ Timed out. Warning cancelled.")
        return

    reason = reason_msg.content.strip()
    expires = await _issue_warn_log(ctx.guild, member, reason, ctx.author)

    await ctx.send(embed=discord.Embed(
        description=f"📋 **Warning** issued to {member.mention}\n**Reason:** {reason}\n**Expires in:** 7 days",
        color=0xFFCC00
    ).set_footer(text=footer()))


@bot.command(name="strikerm")
async def strikerm_cmd(ctx, grand_rp_id: str = None, *args):
    if not is_senior_hc(ctx): return
    if ctx.prefix.upper() != "N": return
    if not grand_rp_id:
        await ctx.send("⚠️ Usage: `Nstrikerm <grand_rp_id>`")
        return

    target_id = next((uid for uid, info in member_info.items() if info.get("org_id") == grand_rp_id), None)
    member = ctx.guild.get_member(target_id) if target_id else None
    if not member:
        await ctx.send(f"⚠️ Grand RP ID `{grand_rp_id}` not found.")
        return

    records = strike_data.get(member.id, [])
    active = [r for r in records if not r["removed"] and r["expires"] > london_now()]
    if not active:
        await ctx.send(f"ℹ️ {member.mention} has no active strikes or warnings.")
        return

    display_name = get_member_name(ctx.guild, member.id)
    lines = []
    for i, r in enumerate(active, 1):
        label = f"{r['count']}x Strike" if r["type"] == "strike" else "Warning"
        lines.append(f"`{i}` — {label} | Reason: {r['reason']} | Expires: <t:{int(r['expires'].timestamp())}:R>")

    await ctx.send(
        f"📋 **Active strikes/warnings for {display_name}:**\n" +
        "\n".join(lines) +
        f"\n\nWhich one to remove? (type the number, e.g. `1`)"
    )

    try:
        choice_msg = await bot.wait_for("message", timeout=30.0, check=check_author(ctx))
    except asyncio.TimeoutError:
        await ctx.send("⏱️ Timed out. No strike removed.")
        return

    try:
        choice = int(choice_msg.content.strip())
        assert 1 <= choice <= len(active)
    except (ValueError, AssertionError):
        await ctx.send(f"⚠️ Invalid choice. Expected a number between 1 and {len(active)}.")
        return

    record = active[choice - 1]
    record["removed"] = True
    rtype = record["type"]
    count = record["count"]

    if rtype == "strike":
        role_to_remove = ctx.guild.get_role(STRIKE_ROLES.get(count))
    else:
        role_to_remove = ctx.guild.get_role(ROLE_WARNING)
    if role_to_remove and role_to_remove in member.roles:
        try:
            await member.remove_roles(role_to_remove, reason="[SHADOW NETWORK] Strike/Warning removed manually")
        except Exception:
            pass

    log_channel = ctx.guild.get_channel(record["log_channel_id"])
    if log_channel and record["log_msg_id"]:
        try:
            log_msg = await log_channel.fetch_message(record["log_msg_id"])
            old_embed = log_msg.embeds[0] if log_msg.embeds else None
            if old_embed:
                new_title = (
                    f"~~{count}x Strike to {display_name}~~ — Strike Taken Back"
                    if rtype == "strike"
                    else f"~~Warning to {display_name}~~ — Warning Removed"
                )
                edited = discord.Embed(title=new_title, color=0x57F287)
                for field in old_embed.fields:
                    edited.add_field(
                        name=field.name,
                        value="✅ Removed" if field.name == "Status" else field.value,
                        inline=field.inline
                    )
                edited.set_footer(text=footer())
                await log_msg.edit(embed=edited)
                try:
                    await log_msg.clear_reactions()
                except Exception:
                    pass
                await log_msg.add_reaction("✅")
        except Exception:
            pass

    label = f"{count}x Strike" if rtype == "strike" else "Warning"
    await ctx.send(embed=discord.Embed(
        description=f"✅ **{label}** removed from {member.mention}.\nLog updated with strikethrough.",
        color=0x57F287
    ).set_footer(text=footer()))


@bot.command(name="strikes")
async def strikes_cmd(ctx, grand_rp_id: str = None, *args):
    if not is_senior_hc(ctx): return
    if ctx.prefix.upper() != "N": return
    if not grand_rp_id:
        await ctx.send("⚠️ Usage: `Nstrikes <grand_rp_id>`")
        return

    target_id = next((uid for uid, info in member_info.items() if info.get("org_id") == grand_rp_id), None)
    member = ctx.guild.get_member(target_id) if target_id else None
    if not member:
        await ctx.send(f"⚠️ Grand RP ID `{grand_rp_id}` not found.")
        return

    records = strike_data.get(member.id, [])
    active = [r for r in records if not r["removed"] and r["expires"] > london_now()]

    embed = discord.Embed(title=f"📋 Strikes & Warnings — {member.display_name}", color=0xFF6B00)
    if not active:
        embed.description = "No active strikes or warnings."
    else:
        for r in active:
            label = f"⚠️ {r['count']}x Strike" if r["type"] == "strike" else "📋 Warning"
            embed.add_field(
                name=label,
                value=f"**Reason:** {r['reason']}\n**Expires:** <t:{int(r['expires'].timestamp())}:R>",
                inline=False
            )
    embed.set_footer(text=footer())
    await ctx.send(embed=embed)

# ─────────────────────────────────────────────
#  AUTO-EXPIRY LOOP — checks every hour
# ─────────────────────────────────────────────

@tasks.loop(hours=1)
async def expire_strikes():
    now = london_now()
    for user_id, records in strike_data.items():
        for record in records:
            if record["removed"] or record["expires"] > now:
                continue
            record["removed"] = True
            display_name = record["display_name"]
            rtype = record["type"]
            count = record["count"]

            for guild in bot.guilds:
                log_channel = guild.get_channel(record["log_channel_id"])
                if not log_channel:
                    continue
                try:
                    log_msg = await log_channel.fetch_message(record["log_msg_id"])
                    old_embed = log_msg.embeds[0] if log_msg.embeds else None
                    if old_embed:
                        if rtype == "strike":
                            new_title = f"~~{count}x Strike to {display_name}~~ — Expired"
                        else:
                            new_title = f"~~Warning to {display_name}~~ — Expired"
                        edited = discord.Embed(title=new_title, color=0x95A5A6)
                        for field in old_embed.fields:
                            if field.name == "Status":
                                edited.add_field(name="Status", value="🍕 Punishment Complete", inline=True)
                            else:
                                edited.add_field(name=field.name, value=field.value, inline=field.inline)
                        edited.set_footer(text=footer())
                        await log_msg.edit(embed=edited)
                        try:
                            await log_msg.clear_reactions()
                        except Exception:
                            pass
                        await log_msg.add_reaction("🍕")
                except Exception:
                    pass
                break

@expire_strikes.before_loop
async def before_expire():
    await bot.wait_until_ready()


if __name__ == "__main__":
    bot.run(BOT_TOKEN)