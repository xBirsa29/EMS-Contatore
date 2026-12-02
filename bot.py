import os
import sqlite3
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands

TOKEN = os.getenv("DISCORD_TOKEN")
DB_PATH = os.getenv("DB_PATH", "ems.sqlite3")
LOCAL_TZ = ZoneInfo("Europe/Berlin")

if not TOKEN:
    raise RuntimeError("Variabile DISCORD_TOKEN mancante.")

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def week_key():
    now = datetime.now(LOCAL_TZ)
    iso = now.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def init_db():
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                guild_id INTEGER PRIMARY KEY,
                channel_id INTEGER NOT NULL,
                message_id INTEGER NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT NOT NULL,
                action_type TEXT NOT NULL,
                week TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)


def get_settings(guild_id):
    with db() as conn:
        return conn.execute(
            "SELECT channel_id, message_id FROM settings WHERE guild_id = ?",
            (guild_id,)
        ).fetchone()


def save_settings(guild_id, channel_id, message_id):
    with db() as conn:
        conn.execute("""
            INSERT INTO settings (guild_id, channel_id, message_id)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                channel_id=excluded.channel_id,
                message_id=excluded.message_id
        """, (guild_id, channel_id, message_id))


def add_action(guild_id, user, action_type):
    with db() as conn:
        conn.execute("""
            INSERT INTO actions
            (guild_id, user_id, username, action_type, week, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            guild_id, user.id, user.display_name, action_type,
            week_key(), datetime.now(timezone.utc).isoformat()
        ))


def get_counts(guild_id):
    wk = week_key()
    with db() as conn:
        general = conn.execute("""
            SELECT
                SUM(CASE WHEN action_type='kit' THEN 1 ELSE 0 END) AS kits,
                SUM(CASE WHEN action_type='cura' THEN 1 ELSE 0 END) AS cures
            FROM actions WHERE guild_id=? AND week=?
        """, (guild_id, wk)).fetchone()

        people = conn.execute("""
            SELECT user_id, username,
                SUM(CASE WHEN action_type='kit' THEN 1 ELSE 0 END) AS kits,
                SUM(CASE WHEN action_type='cura' THEN 1 ELSE 0 END) AS cures,
                COUNT(*) AS total
            FROM actions
            WHERE guild_id=? AND week=?
            GROUP BY user_id, username
            ORDER BY total DESC, username COLLATE NOCASE ASC
            LIMIT 15
        """, (guild_id, wk)).fetchall()

        recent = conn.execute("""
            SELECT username, action_type, created_at
            FROM actions WHERE guild_id=? AND week=?
            ORDER BY id DESC LIMIT 5
        """, (guild_id, wk)).fetchall()

    return (general["kits"] or 0, general["cures"] or 0), people, recent


def make_embed(guild_id):
    (kits, cures), people, recent = get_counts(guild_id)
    embed = discord.Embed(
        title="🚑 EMS – Registro Rianimazioni",
        description=f"**Settimana:** {week_key()} · I conteggi ripartono automaticamente ogni lunedì; lo storico resta salvato.",
        color=discord.Color.green()
    )
    embed.add_field(name="📦 Kit generali", value=f"**{kits}**", inline=True)
    embed.add_field(name="❤️ Cure generali", value=f"**{cures}**", inline=True)

    if people:
        lines = []
        for i, row in enumerate(people, start=1):
            medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(i, f"`{i}.`")
            lines.append(
                f"{medal} **{discord.utils.escape_markdown(row['username'])}** — "
                f"Kit: {row['kits'] or 0} · Cure: {row['cures'] or 0} · "
                f"Totale: **{row['total']}**"
            )
        embed.add_field(name="🏆 Classifica settimanale", value="\n".join(lines), inline=False)
    else:
        embed.add_field(name="🏆 Classifica settimanale", value="Nessun intervento registrato questa settimana.", inline=False)

    if recent:
        log_lines = []
        for row in recent:
            try:
                dt = datetime.fromisoformat(row["created_at"]).astimezone(LOCAL_TZ)
                stamp = dt.strftime("%d/%m %H:%M")
            except Exception:
                stamp = "ora non disponibile"
            label = "+1 Kit" if row["action_type"] == "kit" else "+1 Cura"
            log_lines.append(f"`{stamp}` · **{discord.utils.escape_markdown(row['username'])}** — {label}")
        embed.add_field(name="🧾 Ultime registrazioni", value="\n".join(log_lines), inline=False)

    embed.set_footer(text="Usa i pulsanti qui sotto. Ogni registrazione viene attribuita al tuo account Discord.")
    return embed


class EMSView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def record(self, interaction: discord.Interaction, action_type: str):
        if interaction.guild is None:
            await interaction.response.send_message("Questo pannello funziona solo in un server.", ephemeral=True)
            return
        add_action(interaction.guild.id, interaction.user, action_type)
        await interaction.response.edit_message(
            embed=make_embed(interaction.guild.id),
            view=self
        )

    @discord.ui.button(label="+1 Kit", style=discord.ButtonStyle.success, custom_id="ems:add_kit", emoji="📦")
    async def add_kit(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.record(interaction, "kit")

    @discord.ui.button(label="+1 Cura", style=discord.ButtonStyle.success, custom_id="ems:add_cura", emoji="❤️")
    async def add_cura(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.record(interaction, "cura")


@bot.event
async def on_ready():
    print(f"Bot connesso come {bot.user} (ID: {bot.user.id})")


@bot.event
async def on_connect():
    # Persistent buttons and database initialization are set up once per process.
    if not getattr(bot, "_ems_initialized", False):
        init_db()
        bot.add_view(EMSView())
        await bot.tree.sync()
        bot._ems_initialized = True


@bot.tree.command(name="setup_ems", description="Crea o aggiorna il pannello EMS in questo canale.")
@app_commands.checks.has_permissions(manage_guild=True)
async def setup_ems(interaction: discord.Interaction):
    if interaction.guild is None or interaction.channel is None:
        await interaction.response.send_message("Usa questo comando in un canale del server.", ephemeral=True)
        return

    settings = get_settings(interaction.guild.id)
    if settings:
        try:
            channel = await bot.fetch_channel(settings["channel_id"])
            message = await channel.fetch_message(settings["message_id"])
            await message.edit(embed=make_embed(interaction.guild.id), view=EMSView())
            await interaction.response.send_message("Pannello EMS aggiornato. Ho riutilizzato il messaggio esistente.", ephemeral=True)
            return
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            pass

    message = await interaction.channel.send(embed=make_embed(interaction.guild.id), view=EMSView())
    save_settings(interaction.guild.id, interaction.channel.id, message.id)
    await interaction.response.send_message("Pannello EMS creato! Puoi fissare il messaggio in alto.", ephemeral=True)


@bot.tree.command(name="annulla_ems", description="Annulla l'ultima registrazione EMS del server.")
@app_commands.checks.has_permissions(manage_guild=True)
async def annulla_ems(interaction: discord.Interaction):
    if interaction.guild is None:
        await interaction.response.send_message("Usa questo comando in un server.", ephemeral=True)
        return

    with db() as conn:
        row = conn.execute("""
            SELECT id, username, action_type FROM actions
            WHERE guild_id=? ORDER BY id DESC LIMIT 1
        """, (interaction.guild.id,)).fetchone()
        if row:
            conn.execute("DELETE FROM actions WHERE id=?", (row["id"],))

    if not row:
        await interaction.response.send_message("Non ci sono registrazioni da annullare.", ephemeral=True)
        return

    settings = get_settings(interaction.guild.id)
    if settings:
        try:
            channel = await bot.fetch_channel(settings["channel_id"])
            message = await channel.fetch_message(settings["message_id"])
            await message.edit(embed=make_embed(interaction.guild.id), view=EMSView())
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            pass

    what = "Kit" if row["action_type"] == "kit" else "Cura"
    await interaction.response.send_message(
        f"Annullata l'ultima registrazione: **{what}** di **{row['username']}**.",
        ephemeral=True
    )


@setup_ems.error
@annulla_ems.error
async def admin_command_error(interaction: discord.Interaction, error):
    if isinstance(error, app_commands.MissingPermissions):
        message = "Serve il permesso **Gestisci server** per usare questo comando."
    else:
        message = "Si è verificato un errore. Controlla i permessi del bot e riprova."
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


bot.run(TOKEN)
